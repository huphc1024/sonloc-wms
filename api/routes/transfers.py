"""
Bin transfer endpoint: general-purpose bin-to-bin inventory moves.
"""

import uuid
from datetime import timezone

from flask import Blueprint, g, jsonify, request
from sqlalchemy import text

from constants import (
    ACTION_QUARANTINE_RELEASE, ACTION_TRANSFER, BIN_PICKABLE, BIN_QUARANTINE,
    OVERRIDE_QUARANTINE_RELEASE,
)
from middleware.auth_middleware import check_warehouse_access, has_override, require_auth
from middleware.db import with_db
from schemas.bin_transfer import MoveRequest
from services.audit_service import write_audit_log
from services.events_service import emit_event, resolve_source_external_id
from services.inventory_service import (
    RELEASE_SOURCE_TRANSFER, move_inventory, release_satisfiable_backorders,
)
from services.webhook_dispatcher.backorder_notifier import dispatch_backorder_notification
from utils.validation import validate_body

transfers_bp = Blueprint("transfers", __name__)


@transfers_bp.route("/quarantine-destinations", methods=["GET"])
@require_auth
@with_db
def quarantine_destinations():
    if not has_override(OVERRIDE_QUARANTINE_RELEASE):
        return jsonify({"error": "Quarantine release permission required"}), 403
    warehouse_id = request.args.get("warehouse_id", type=int)
    if not warehouse_id:
        return jsonify({"error": "warehouse_id is required"}), 400
    ok, denied = check_warehouse_access(warehouse_id)
    if not ok:
        return denied
    bins = g.db.execute(
        text("""
            SELECT bin_id, bin_code FROM bins
            WHERE warehouse_id = :wid AND bin_type = :pickable AND is_active IS TRUE
            ORDER BY bin_code
        """),
        {"wid": warehouse_id, "pickable": BIN_PICKABLE},
    ).mappings()
    return jsonify({"bins": [dict(row) for row in bins]})


@transfers_bp.route("/move", methods=["POST"])
@require_auth
@validate_body(MoveRequest)
@with_db
def move(validated):
    item_id = validated.item_id
    from_bin_id = validated.from_bin_id
    to_bin_id = validated.to_bin_id
    quantity = validated.quantity
    reason = validated.reason
    lot_number = validated.lot_number

    # Validate item
    item = g.db.execute(
        text("SELECT item_id, sku, item_name, external_id FROM items WHERE item_id = :iid"),
        {"iid": item_id},
    ).fetchone()
    if not item:
        return jsonify({"error": "Item not found"}), 404

    bins = g.db.execute(
        text("""
            SELECT bin_id, bin_code, warehouse_id, bin_type, is_active
            FROM bins WHERE bin_id IN (:source, :destination)
            ORDER BY bin_id FOR SHARE
        """),
        {"source": from_bin_id, "destination": to_bin_id},
    )
    bins_by_id = {row.bin_id: row for row in bins}
    from_bin = bins_by_id.get(from_bin_id)
    to_bin = bins_by_id.get(to_bin_id)
    if not from_bin:
        return jsonify({"error": "Source bin not found"}), 404
    if not to_bin:
        return jsonify({"error": "Destination bin not found"}), 404

    if to_bin.warehouse_id != from_bin.warehouse_id:
        return jsonify({"error": "Cross-warehouse moves are not allowed here. Use the admin inter-warehouse transfer."}), 400

    username = g.current_user["username"]
    warehouse_id = from_bin.warehouse_id

    ok, denied = check_warehouse_access(warehouse_id)
    if not ok:
        return denied

    is_release = from_bin.bin_type == BIN_QUARANTINE or validated.release_id is not None
    transfer_type = "MOVE"
    transfer_external_id = str(validated.release_id or uuid.uuid4())
    if is_release:
        if not has_override(OVERRIDE_QUARANTINE_RELEASE):
            return jsonify({"error": "Quarantine release permission required"}), 403
        reason = (reason or "").strip()
        if not validated.release_id or not reason or len(reason) > 200:
            return jsonify({"error": "Release ID and a reason of 1–200 characters are required"}), 400
        transfer_type = ACTION_QUARANTINE_RELEASE
        # Serialize retries of a release reference before changing stock.
        g.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:ref, 0))"),
            {"ref": transfer_external_id},
        )
        previous = g.db.execute(
            text("""
                SELECT transfer_id, transfer_type, warehouse_id, item_id, from_bin_id,
                       to_bin_id, quantity, lot_number, reason, transferred_by
                FROM bin_transfers WHERE external_id = :ref
            """),
            {"ref": transfer_external_id},
        ).fetchone()
        if previous:
            expected = (transfer_type, warehouse_id, item_id, from_bin_id, to_bin_id,
                        quantity, lot_number, reason, username)
            if tuple(previous)[1:] != expected:
                return jsonify({"error": "Release ID has already been used for a different transfer"}), 409
            return jsonify({"message": "Transfer completed", "transfer_id": previous.transfer_id,
                            "quantity_moved": quantity, "already_released": True})
        if from_bin.bin_type != BIN_QUARANTINE:
            return jsonify({"error": "Source bin must be a quarantine bin"}), 400
        if to_bin.bin_type != BIN_PICKABLE or not to_bin.is_active:
            return jsonify({"error": "Destination must be an active pickable bin"}), 400

    # 1 & 2. Move inventory (decrement source, upsert destination).
    # v1.5.0 #119: the bin_transfers aggregate is created by this
    # handler so there is no pre-existing row to lock. The
    # serialisation point for concurrent moves on the same item+bin
    # is move_inventory()'s V-030 FOR UPDATE on the source inventory
    # row; that is the lock that prevents two transactions from
    # interleaving their inventorytransfer.completed emits out of commit order
    # on the integration_events outbox. No additional lock needed here.
    try:
        new_source_qty, new_dest_qty = move_inventory(
            g.db, item_id, from_bin_id, to_bin_id, warehouse_id, quantity, lot_number,
            require_unallocated=is_release or to_bin.bin_type == BIN_QUARANTINE,
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    # 3. Create bin_transfers record
    result = g.db.execute(
        text(
            """
            INSERT INTO bin_transfers (item_id, from_bin_id, to_bin_id, warehouse_id, quantity,
                                       transfer_type, lot_number, reason, transferred_by, external_id)
            VALUES (:iid, :from_bid, :to_bid, :wh, :qty, :transfer_type, :lot, :reason, :user, :ext_id)
            RETURNING transfer_id, external_id, transferred_at
            """
        ),
        {
            "iid": item_id,
            "from_bid": from_bin_id,
            "to_bid": to_bin_id,
            "wh": warehouse_id,
            "qty": quantity,
            "lot": lot_number,
            "reason": reason,
            "user": username,
            "ext_id": transfer_external_id,
            "transfer_type": transfer_type,
        },
    )
    transfer_row = result.fetchone()
    transfer_id = transfer_row.transfer_id
    transfer_external_id = transfer_row.external_id
    transferred_at = transfer_row.transferred_at

    # 4. Audit log
    write_audit_log(
        g.db,
        action_type=ACTION_QUARANTINE_RELEASE if is_release else ACTION_TRANSFER,
        entity_type="ITEM",
        entity_id=item_id,
        user_id=username,
        warehouse_id=warehouse_id,
        details={
            "from_bin_id": from_bin_id,
            "from_bin_code": from_bin.bin_code,
            "to_bin_id": to_bin_id,
            "to_bin_code": to_bin.bin_code,
            "quantity": quantity,
            "reason": reason,
            "transfer_id": transfer_id,
            **({"lot_number": lot_number} if is_release else {}),
        },
    )

    # 5. v1.5.0 #115: emit inventorytransfer.completed on the integration_events
    # outbox. lines[] is array-shaped even though Sentry is single-line
    # per transfer today, so a future multi-line expansion does not
    # break consumer parsers. Decision K: putaway.confirm does NOT
    # emit, only transfers.move does.
    # Resolve item canonical UUID to source-system external_id (the SKU
    # the upstream pusher used at Pipe B time). transfer_external_id stays
    # canonical: transfers originate inside Sentry -- there's no upstream
    # source identity to resolve.
    item_source_external_id = (
        resolve_source_external_id(g.db, "item", item.external_id)
        or str(item.external_id)
    )
    emit_event(
        g.db,
        event_type="inventorytransfer.completed",
        event_version=1,
        aggregate_type="inventory_transfer",
        aggregate_id=transfer_id,
        aggregate_external_id=transfer_external_id,
        warehouse_id=warehouse_id,
        source_txn_id=g.source_txn_id,
        payload={
            "transfer_external_id": str(transfer_external_id),
            "from_warehouse_id": from_bin.warehouse_id,
            "to_warehouse_id": to_bin.warehouse_id,
            "lines": [
                {
                    "item_external_id": item_source_external_id,
                    "quantity": quantity,
                },
            ],
            "completed_at": transferred_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        },
    )

    deferred_notifications = []
    if is_release:
        release_satisfiable_backorders(
            g.db, warehouse_id=warehouse_id, item_id=item_id, source_txn_id=g.source_txn_id,
            deferred_notifications=deferred_notifications, source=RELEASE_SOURCE_TRANSFER,
        )
    g.db.commit()
    for event_type, payload, wid in deferred_notifications:
        dispatch_backorder_notification(event_type=event_type, payload=payload, warehouse_id=wid)

    return jsonify({
        "message": "Transfer completed",
        "transfer_id": transfer_id,
        "item": {
            "sku": item.sku,
            "item_name": item.item_name,
        },
        "from_bin": {
            "bin_code": from_bin.bin_code,
            "remaining_quantity": new_source_qty,
        },
        "to_bin": {
            "bin_code": to_bin.bin_code,
            "new_quantity": new_dest_qty,
        },
        "quantity_moved": quantity,
    })
