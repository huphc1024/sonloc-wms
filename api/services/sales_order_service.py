"""Sales-order shared service.

v1.9.0 introduces one shared cancel handler. Two callers converge here:

- Admin operator path: POST /api/admin/sales-orders/<id>/cancel
  (and /cancel-backorder, which delegates here after stamping
  cancellation_reason).
- Inbound path: an ERP-pushed update on an existing SO whose
  canonical status field has flipped to CANCELLED.

The cancel transition is the only state-changing SO operation that
historically did NOT write audit_log; routing both paths through this
service closes that hole and gives the inventory unwind one source of
truth.

Backorders add two things on top:

- Parent-cancel cascade: after the per-status unwind, any non-terminal
  child backorder (order_type='backorder') is recursively cancelled
  with cancellation_reason='parent_cancelled'. Keeps Sentry from
  stranding a BO when the parent is cancelled.
- backorder.cancelled emit: when the SO being cancelled is itself a
  BO (order_type='backorder'), emit on the integration_events outbox
  so the Teams adapter / future marketplace adapter see the event.
  The operator-initiated path and the cascade both emit; no consumer
  needs to know which.

The emit relies on the Flask request context for source_txn_id /
user_external_id, mirroring complete_batch's pattern. Outside a
request (unit tests that call cancel_sales_order directly) the emit
is skipped.
"""

import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from flask import g, has_request_context
from sqlalchemy import text

from constants import (
    ACTION_CANCEL,
    ACTION_PICK,
    ACTION_SO_PICK_RELEASED,
    ACTION_SO_STATUS_REVERTED,
    ACTION_SO_UNPACKED,
    ACTION_SO_UNSHIPPED,
    BATCH_COMPLETED,
    CANCEL_REASON_PARENT_CANCELLED,
    ORDER_TYPE_BACKORDER,
    ORDER_TYPE_RETURN,
    ORDER_TYPE_SO_SUFFIX,
    order_type_allows_fulfillment_ops,
    ACTION_RETURN_RECEIVE,
    ACTION_RETURN_VOID,
    RMA_STATUS_PARTIALLY_RECEIVED,
    RMA_STATUS_CLOSED,
    RMA_STATUS_RECEIVED,
    SO_CANCELLED,
    SO_OPEN,
    SO_PACKED,
    SO_PICKED,
    SO_SHIPPED,
    TASK_PENDING,
    TASK_PICKED,
    TASK_RELEASED,
)
from services.audit_service import write_audit_log
from services.events_service import emit_event, get_user_external_id
from services.inventory_service import add_inventory


# Allowed source values for the audit_log.details.source field. Both
# admin and inbound flows must pass one of these so an audit reader can
# distinguish operator-initiated cancels from ERP-initiated cancels.
ALLOWED_SOURCES = ("admin", "inbound")


class CancelNotAllowed(Exception):
    """Raised when the SO cannot be cancelled (typically because it is
    already SHIPPED). The caller surfaces this as a 4xx response with
    an error_kind that maps to the current_status."""

    def __init__(self, message: str, current_status: str):
        super().__init__(message)
        self.current_status = current_status


def mint_child_so_number(
    db, *, parent_so_id: int, parent_so_number: str, order_type: str
) -> str:
    """Build a readable child so_number off the ORIGINAL's number.

    Post-fulfillment children (replacement / exchange / return / refund) carry a
    human-readable suffix on the original's so_number rather than their own
    POS-<id>: the first child of a given (parent, order_type) is
    "<parent>-<SUFFIX>"; a subsequent one (a rare partial replacement or second
    refund) is "<parent>-<SUFFIX>-N", where N is the existing-child count + 1.

    The sales_orders.so_number UNIQUE constraint is the integrity backstop: a
    rare concurrent mint that races the COUNT collides on the so_number UNIQUE
    at INSERT and surfaces as an IntegrityError, rather than silently issuing a
    duplicate number. The refund path serializes on a FOR UPDATE lock of the
    original; the checkout / create_rma paths do not, so a same-parent race
    there surfaces the IntegrityError to the operator (rare at a single-register
    POS; a true retry loop is the durable fix -- tracked separately).
    """
    try:
        suffix = ORDER_TYPE_SO_SUFFIX[order_type]
    except KeyError:
        raise ValueError(
            f"order_type {order_type!r} has no so_number suffix"
        ) from None
    existing = db.execute(
        text(
            "SELECT COUNT(*) FROM sales_orders "
            "WHERE parent_so_id = :pid AND order_type = :ot"
        ),
        {"pid": parent_so_id, "ot": order_type},
    ).scalar()
    if not existing:
        return f"{parent_so_number}-{suffix}"
    return f"{parent_so_number}-{suffix}-{existing + 1}"


def create_rma(db, *, original_so_id: int, lines, created_by: str, memo=None) -> dict:
    """Create the goods-in RMA SO (order_type='return') for a set of return
    lines, inheriting the warehouse + order_source from the original order.

    lines: an iterable of dicts {item_id, quantity, original_so_line_id}. The
    RMA's so_number is "<original>-RMA" (via mint_child_so_number); each return
    line records the expected quantity and points back to the original line.
    Returns {"so_id": ..., "so_number": ...}.

    Operational only: creating an RMA moves no money and no goods (goods move
    at receiving), so no financial event is emitted here.
    """
    orig = db.execute(
        text(
            "SELECT so_number, warehouse_id, order_source "
            "FROM sales_orders WHERE so_id = :sid"
        ),
        {"sid": original_so_id},
    ).fetchone()
    if orig is None:
        raise ValueError(f"original SO {original_so_id} not found")

    so_number = mint_child_so_number(
        db,
        parent_so_id=original_so_id,
        parent_so_number=orig.so_number,
        order_type=ORDER_TYPE_RETURN,
    )
    # Empty / whitespace-only memo stores as NULL, matching the SO memo PATCH.
    clean_memo = (memo or "").strip() or None
    row = db.execute(
        text(
            """
            INSERT INTO sales_orders (
                so_number, so_barcode, status, warehouse_id,
                order_source, order_type, parent_so_id, created_by, external_id,
                memo
            ) VALUES (
                :so_number, :so_number, 'OPEN', :wh_id,
                :order_source, :order_type, :parent_so_id, :created_by,
                :external_id, :memo
            )
            RETURNING so_id
            """
        ),
        {
            "so_number":    so_number,
            "wh_id":        orig.warehouse_id,
            "order_source": orig.order_source,
            "order_type":   ORDER_TYPE_RETURN,
            "parent_so_id": original_so_id,
            "created_by":   created_by,
            "external_id":  str(uuid.uuid4()),
            "memo":         clean_memo,
        },
    ).fetchone()
    rma_so_id = row.so_id

    for idx, ln in enumerate(lines):
        db.execute(
            text(
                """
                INSERT INTO sales_order_lines (
                    so_id, item_id, quantity_ordered, quantity_allocated,
                    quantity_picked, quantity_packed, quantity_shipped,
                    line_number, status, original_so_line_id
                ) VALUES (
                    :so_id, :item_id, :qty, 0,
                    0, 0, 0,
                    :line_number, 'OPEN', :original_so_line_id
                )
                """
            ),
            {
                "so_id":               rma_so_id,
                "item_id":             ln["item_id"],
                "qty":                 ln["quantity"],
                "line_number":         idx + 1,
                "original_so_line_id": ln.get("original_so_line_id"),
            },
        )
    return {"so_id": rma_so_id, "so_number": so_number}


class RmaConflict(ValueError):
    """A stale receipt or an idempotency conflict requires a refresh."""


def rma_receiving_detail(db, so, allowed_warehouse_ids):
    bins = db.execute(text("""
        SELECT b.bin_id, b.bin_code, b.bin_type
          FROM bins b JOIN warehouses w USING (warehouse_id)
         WHERE b.warehouse_id = :wid AND w.is_active AND b.is_active
           AND b.bin_type IN ('Staging', 'Quarantine')
         ORDER BY b.bin_code, b.bin_id
    """), {"wid": so.warehouse_id}).all()
    # Legacy receipts could be booked at another warehouse. Scope those
    # individually, while all new destinations stay on the order's warehouse.
    history = db.execute(text("""
        SELECT r.receipt_id, r.so_line_id, coalesce(r.rma_bin_code, b.bin_code) AS bin_code,
               r.quantity_received AS quantity, r.rma_disposition AS disposition,
               CASE WHEN r.rma_disposition = 'quarantine' THEN r.notes END AS reason,
               r.received_by, r.received_at
          FROM item_receipts r JOIN bins b USING (bin_id)
         WHERE r.so_id = :sid AND (:unrestricted OR r.warehouse_id = ANY(:scope))
         ORDER BY r.receipt_id
    """), {"sid": so.so_id, "unrestricted": allowed_warehouse_ids is None,
           "scope": allowed_warehouse_ids or []}).mappings()
    return {
        "rma_receiving": {
            "warehouse_id": so.warehouse_id,
            "can_receive": bool(bins) and not so.voided_at and so.status in (SO_OPEN, RMA_STATUS_PARTIALLY_RECEIVED),
            "good_bins": [{"bin_id": b.bin_id, "bin_code": b.bin_code} for b in bins if b.bin_type == "Staging"],
            "quarantine_bins": [{"bin_id": b.bin_id, "bin_code": b.bin_code} for b in bins if b.bin_type == "Quarantine"],
        },
        "rma_receipts": [
            {**row, "received_at": row["received_at"].isoformat() if row["received_at"] else None}
            for row in history
        ],
    }


def _receipt_result(ids, status):
    return {"receipt_id": ids[0], "receipt_ids": ids, "status": status}


def _rma_replay(db, key, so_id, payload, request, username, allowed_warehouse_ids):
    # Serialize even when a key is reused across unrelated orders.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})
    prior = db.execute(text("""
        SELECT so_id, payload, result_status FROM rma_receipt_requests WHERE receipt_key = :key
    """), {"key": key}).first()
    if prior:
        if prior.so_id != so_id or prior.payload != payload:
            raise RmaConflict("Receipt key already used with a different request")
        ids = db.execute(text("""
            SELECT receipt_id FROM item_receipts WHERE rma_receipt_key = :key ORDER BY receipt_id
        """), {"key": key}).scalars().all()
        return _receipt_result(ids, prior.result_status)

    # Older clients used the UUID directly as item_receipts.external_id.
    old = db.execute(text("""
        SELECT r.*, s.status FROM item_receipts r LEFT JOIN sales_orders s USING (so_id)
         WHERE r.external_id = :key
    """), {"key": key}).first()
    if old:
        if (request.receipt_key or old.rma_receipt_key or old.so_id != so_id
                or (allowed_warehouse_ids is not None and old.warehouse_id not in allowed_warehouse_ids)
                or old.item_id != request.item_id or old.bin_id != request.bin_id
                or old.quantity_received != request.quantity or old.warehouse_id != request.warehouse_id
                or old.notes != request.notes or old.received_by != username
                or (request.so_line_id and old.so_line_id != request.so_line_id)):
            raise RmaConflict("Receipt key already used with a different request")
        status = db.execute(text("""
            SELECT details->>'rma_status' FROM audit_log
             WHERE entity_type = 'SO' AND entity_id = :sid AND action_type = 'RETURN_RECEIVE'
               AND details->>'receipt_id' = :rid LIMIT 1
        """), {"sid": so_id, "rid": str(old.receipt_id)}).scalar()
        return _receipt_result([old.receipt_id], status or old.status)
    return None


def _rma_groups(db, warehouse_id, request):
    """Validate every physical destination before any receipt or stock write."""
    if request.receipt_key:
        groups = [
            ("good", request.good_bin_id, request.good_qty, None),
            ("quarantine", request.quarantine_bin_id, request.received_qty - request.good_qty,
             (request.quarantine_reason or "").strip()),
        ]
    else:
        groups = [(None, request.bin_id, request.quantity, request.notes)]
    bins = db.execute(text("""
        SELECT b.bin_id, b.bin_type, b.bin_code, w.warehouse_code
          FROM bins b JOIN warehouses w USING (warehouse_id)
         WHERE b.bin_id = ANY(:ids) AND b.warehouse_id = :wid AND b.is_active AND w.is_active
         ORDER BY b.bin_id FOR SHARE OF b, w
    """), {"ids": [bid for _, bid, qty, _ in groups if qty], "wid": warehouse_id})
    by_id = {b.bin_id: b for b in bins}
    result = []
    for disposition, bid, qty, notes in groups:
        if not qty:
            continue
        dest = by_id.get(bid)
        if not dest:
            raise ValueError("Receipt requires an active bin in the RMA warehouse")
        actual = {"Staging": "good", "Quarantine": "quarantine"}.get(dest.bin_type)
        if not actual or (disposition and disposition != actual):
            raise ValueError("Invalid bin type for this return disposition")
        if actual == "quarantine" and not (notes or "").strip():
            raise ValueError("Quarantine reason required")
        result.append((actual, dest, qty, notes))
    return result


def receive_rma(
    db, *, rma_so_id: int, received_by: str, received_by_external_id: str, source_txn_id,
    request=None, allowed_warehouse_ids=None, **legacy_fields,
) -> dict:
    """Receive one line atomically. Direct callers may still pass the single-bin fields."""
    from schemas.sales_orders import ReceiveRmaRequest

    if request is None:
        request = ReceiveRmaRequest(**legacy_fields)
    rma = db.execute(text("""
        SELECT so_id, warehouse_id, external_id, parent_so_id, status, voided_at
          FROM sales_orders WHERE so_id = :sid AND order_type = :ot FOR UPDATE
    """), {"sid": rma_so_id, "ot": ORDER_TYPE_RETURN}).first()
    if rma is None:
        raise ValueError(f"RMA {rma_so_id} not found or not a return SO")
    if allowed_warehouse_ids is not None and rma.warehouse_id not in allowed_warehouse_ids:
        raise PermissionError("Access denied for this warehouse")

    key = str(request.receipt_key or request.idempotency_key or uuid.uuid4())
    payload = request.model_dump(mode="json", exclude_none=True, exclude={"receipt_key", "idempotency_key"})
    payload["receiver"] = str(received_by_external_id)
    replay = _rma_replay(db, key, rma_so_id, payload, request, received_by, allowed_warehouse_ids)
    if replay:
        return replay
    if request.warehouse_id is not None and request.warehouse_id != rma.warehouse_id:
        raise ValueError("Destination must be in the RMA warehouse")
    if rma.voided_at is not None or rma.status not in (SO_OPEN, RMA_STATUS_PARTIALLY_RECEIVED):
        raise RmaConflict("Return is not open for receiving")

    lines = db.execute(text("""
        SELECT so_line_id, item_id, quantity_ordered, quantity_received, rma_short_closed_qty
          FROM sales_order_lines WHERE so_id = :sid
           AND (:lid IS NULL OR so_line_id = :lid) AND (:iid IS NULL OR item_id = :iid)
         ORDER BY so_line_id FOR UPDATE
    """), {"sid": rma_so_id, "lid": request.so_line_id, "iid": request.item_id}).all()
    if len(lines) != 1:
        raise ValueError("Select one matching RMA line by so_line_id")
    line = lines[0]
    total = request.received_qty or request.quantity
    remaining = line.quantity_ordered - line.quantity_received - line.rma_short_closed_qty
    if total > remaining:
        raise RmaConflict(f"Cannot receive {total}: only {remaining} of {line.quantity_ordered} remain")
    groups = _rma_groups(db, rma.warehouse_id, request)
    db.execute(text("""
        UPDATE sales_order_lines SET quantity_received = quantity_received + :total WHERE so_line_id = :lid
    """), {"total": total, "lid": line.so_line_id})
    status = rma_receipt_status(db, rma_so_id)
    db.execute(text("UPDATE sales_orders SET status = :status WHERE so_id = :sid"),
               {"status": status, "sid": rma_so_id})
    db.execute(text("""
        INSERT INTO rma_receipt_requests (receipt_key, so_id, payload, result_status)
        VALUES (:key, :sid, CAST(:payload AS jsonb), :status)
    """), {"key": key, "sid": rma_so_id, "payload": json.dumps(payload), "status": status})
    ids = []
    for disposition, dest, qty, notes in groups:
        ids.append(_record_rma_receipt(
            db, rma, line, dest, qty, disposition, notes, key, status,
            received_by, received_by_external_id, source_txn_id,
            external_id=key if not ids else str(uuid.uuid4()),
        ))
    return _receipt_result(ids, status)


def rma_receipt_status(db, so_id):
    progress = db.execute(text("""
        SELECT bool_or(quantity_received + rma_short_closed_qty < quantity_ordered) AS remaining,
               bool_or(rma_short_closed_qty > 0) AS closed_short
        FROM sales_order_lines WHERE so_id=:so_id
    """), {"so_id": so_id}).one()
    if progress.remaining:
        return RMA_STATUS_PARTIALLY_RECEIVED
    return RMA_STATUS_CLOSED if progress.closed_short else RMA_STATUS_RECEIVED


def _record_rma_receipt(db, rma, line, dest, quantity, disposition, notes, key, new_status,
                        received_by, received_by_external_id, source_txn_id, *, external_id):
    from services.events_service import resolve_source_external_id

    warehouse_id, item_id, bin_id = rma.warehouse_id, line.item_id, dest.bin_id
    receipt = db.execute(text("""
        INSERT INTO item_receipts (
            so_id, so_line_id, item_id, quantity_received, bin_id, warehouse_id, received_by,
            notes, external_id, rma_receipt_key, rma_disposition, rma_bin_code
        ) VALUES (:sid, :lid, :item, :qty, :bid, :wid, :user, :notes, :ext, :key, :kind, :code)
        RETURNING receipt_id, external_id, received_at
    """), {"sid": rma.so_id, "lid": line.so_line_id, "item": item_id, "qty": quantity, "bid": bin_id,
           "wid": warehouse_id, "user": received_by, "notes": notes, "ext": external_id,
           "key": key, "kind": disposition, "code": dest.bin_code}).one()
    after = add_inventory(db, item_id, bin_id, warehouse_id, quantity, None)
    write_audit_log(
        db, action_type=ACTION_RETURN_RECEIVE, entity_type="SO", entity_id=rma.so_id,
        user_id=received_by, warehouse_id=warehouse_id,
        details={
            "item_id": item_id, "quantity": quantity, "bin_id": bin_id, "bin_code": dest.bin_code,
            "receipt_id": receipt.receipt_id, "so_line_id": line.so_line_id, "rma_status": new_status,
            "receipt_key": key, "disposition": disposition, "before": after - quantity, "after": after,
            "reason": notes if disposition == "quarantine" else None,
        },
    )
    item_row = db.execute(
        text("SELECT external_id FROM items WHERE item_id = :i"),
        {"i": item_id},
    ).fetchone()
    item_external_id = (
        resolve_source_external_id(db, "item", item_row.external_id)
        or (str(item_row.external_id) if item_row else None)
    )
    parent_external_id = None
    if rma.parent_so_id:
        parent = db.execute(
            text("SELECT external_id FROM sales_orders WHERE so_id = :p"),
            {"p": rma.parent_so_id},
        ).fetchone()
        parent_external_id = str(parent.external_id) if parent else None

    emit_event(
        db,
        event_type="return.received",
        event_version=1,
        aggregate_type="item_receipt",
        aggregate_id=receipt.receipt_id,
        aggregate_external_id=receipt.external_id,
        warehouse_id=warehouse_id,
        source_txn_id=source_txn_id,
        payload={
            "receipt_external_id": str(receipt.external_id),
            "so_external_id": str(rma.external_id),
            "parent_so_external_id": parent_external_id,
            "warehouse_code": dest.warehouse_code,
            "bin_code": dest.bin_code,
            "lines": [
                {"item_external_id": item_external_id, "quantity_received": quantity}
            ],
            "received_by_user_external_id": received_by_external_id,
            "received_at": receipt.received_at.astimezone(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
        },
    )
    return receipt.receipt_id


def _get_default_receiving_bin(db) -> int:
    """Read the default_receiving_bin app_setting. Raises RuntimeError
    if the setting is missing; the seed always provisions it. A
    misconfigured deployment surfaces as a 500 by design rather than
    silently dropping inventory restoration."""
    row = db.execute(
        text(
            "SELECT value FROM app_settings WHERE key = 'default_receiving_bin'"
        )
    ).fetchone()
    if not row or not row.value:
        raise RuntimeError(
            "default_receiving_bin app_setting is missing; cannot unwind "
            "PICKED/PACKED cancellation"
        )
    return int(row.value)


class ReturnVoidNotAllowed(Exception):
    """Raised when a return SO (RMA) cannot be voided. The caller surfaces
    this as a 4xx whose `reason` code the UI can message on, optionally with
    the current_status for context."""

    def __init__(self, message: str, reason: str, current_status: Optional[str] = None):
        super().__init__(message)
        self.reason = reason
        self.current_status = current_status


def void_return_order(db, *, so_id: int, username: str) -> Dict[str, Any]:
    """Soft-delete (void) a return SO an operator created by mistake.

    Reversible and inventory-safe. Stamps sales_orders.voided_at /
    voided_by and writes a RETURN_VOID audit_log entry; the row and its
    history persist, and list_sales_orders hides voided rows so the RMA
    drops off the page. Touches no inventory, no item_receipts, and
    neither the parent sale nor any refund link.

    Distinct from cancel_sales_order on purpose: the generic cancel
    unwinds outbound allocation / picking, which is wrong for a goods-in
    return (see the standing note in admin/src/pages/RMA.jsx).

    Guards (each raises ReturnVoidNotAllowed with a distinct reason):
      - not_found      : so_id does not exist
      - not_a_return   : order_type != 'return' (no universal SO delete)
      - not_open       : status != OPEN (a received RMA advances past OPEN)
      - has_receipts   : an item_receipts row books against this so_id
                         (goods already came back; voiding would strand them)
      - has_refund     : refund_so_id is set (a credit memo links to it)
    An already-voided return is an idempotent no-op (no new audit row).

    Locks the row FOR UPDATE so a concurrent return-receive cannot land
    mid-void. Does NOT commit; the caller owns the transaction. Returns a
    dict with so_number, audit_log_id (None on the idempotent path), and
    already_voided.

    Raises:
        ReturnVoidNotAllowed on any guard violation.
    """
    so = db.execute(
        text(
            "SELECT so_id, so_number, status, order_type, warehouse_id, "
            "       refund_so_id, voided_at "
            "  FROM sales_orders "
            " WHERE so_id = :sid "
            " FOR UPDATE"
        ),
        {"sid": so_id},
    ).fetchone()
    if so is None:
        raise ReturnVoidNotAllowed(
            "sales order not found", reason="not_found",
        )
    if so.voided_at is not None:
        # Idempotent: already voided (only returns ever are). No new audit row.
        return {
            "so_number": so.so_number,
            "audit_log_id": None,
            "already_voided": True,
        }
    if so.order_type != ORDER_TYPE_RETURN:
        raise ReturnVoidNotAllowed(
            "only return orders (RMAs) can be voided here",
            reason="not_a_return", current_status=so.status,
        )
    if so.status != SO_OPEN:
        raise ReturnVoidNotAllowed(
            "only an un-received (OPEN) return can be voided; this one has "
            "advanced past OPEN",
            reason="not_open", current_status=so.status,
        )
    received = db.execute(
        text("SELECT 1 FROM item_receipts WHERE so_id = :sid LIMIT 1"),
        {"sid": so_id},
    ).fetchone()
    if received is not None:
        raise ReturnVoidNotAllowed(
            "this return has received goods; voiding would strand the "
            "received inventory",
            reason="has_receipts", current_status=so.status,
        )
    if so.refund_so_id is not None:
        raise ReturnVoidNotAllowed(
            "this return is linked to a refund; resolve the refund first",
            reason="has_refund", current_status=so.status,
        )

    db.execute(
        text(
            "UPDATE sales_orders "
            "   SET voided_at = :ts, voided_by = :user "
            " WHERE so_id = :sid"
        ),
        {"ts": datetime.now(timezone.utc), "user": username, "sid": so_id},
    )

    audit_log_id = write_audit_log(
        db,
        action_type=ACTION_RETURN_VOID,
        entity_type="SO",
        entity_id=so_id,
        user_id=username,
        warehouse_id=so.warehouse_id,
        details={
            "so_number": so.so_number,
            "order_type": so.order_type,
            "pre_status": so.status,
        },
    )

    return {
        "so_number": so.so_number,
        "audit_log_id": audit_log_id,
        "already_voided": False,
    }


def cancel_sales_order(
    db,
    *,
    so_id: int,
    source: str,
    username: str,
) -> Dict[str, Any]:
    """Cancel a sales order. Idempotent on already-cancelled.

    Locks the sales_orders row against concurrent status updates.
    Per-status unwind:

    - OPEN: release standing and pending-pick reservations, clear
      line allocation, and remove the order from its pick batches.
    - PICKED / PACKED: increment inventory.quantity_on_hand at the
      default receiving bin by each line's quantity_picked, reset
      sales_order_lines.quantity_picked / quantity_packed = 0 and
      status = 'PENDING'. Pre-existing PICKED pick_tasks rows stay in
      place as the audit trail of what happened. Operators move items
      physically; the inventory record reflects the ERP-mandated state.
    - SHIPPED: raises CancelNotAllowed; caller returns 4xx. The dockd
      void-ship route is the path for SHIPPED reversal.

    Args:
        so_id: sales_orders.so_id.
        source: "admin" or "inbound" (lands in audit_log.details.source).
        username: actor for audit_log.user_id.

    Returns dict with pre_status, so_number, audit_log_id (None on the
    idempotent already-cancelled path), and deferred_notifications: a
    list of (event_type, payload, warehouse_id) tuples the caller must
    fire AFTER its own commit (each entry typically maps to a
    fire-and-forget Teams card). The list aggregates across the
    cascade so a single top-level cancel returns every BO-side
    notification the recursive walk produced.

    Raises:
        CancelNotAllowed when the SO is SHIPPED or not found.
    """
    if source not in ALLOWED_SOURCES:
        raise ValueError(
            f"source must be one of {ALLOWED_SOURCES}; got {source!r}"
        )

    # Allow wave task reassignments to take FK key-share locks on other
    # orders while cancellations serialize on the shared inventory.
    so = db.execute(
        text(
            "SELECT so_id, so_number, external_id, status, warehouse_id, "
            "       parent_so_id, order_type, cancellation_reason "
            "  FROM sales_orders "
            " WHERE so_id = :sid "
            " FOR NO KEY UPDATE"
        ),
        {"sid": so_id},
    ).fetchone()
    if so is None:
        raise CancelNotAllowed(
            "sales order not found", current_status="UNKNOWN"
        )
    if so.status == SO_SHIPPED:
        raise CancelNotAllowed(
            "cannot cancel a SHIPPED order; void the ship via "
            "/api/v1/dockd/orders/<so>/void-ship first",
            current_status=so.status,
        )
    if so.status == SO_CANCELLED:
        # Idempotent no-op. Audit was already written at original cancel.
        return {
            "pre_status": SO_CANCELLED,
            "so_number": so.so_number,
            "audit_log_id": None,
            "deferred_notifications": [],
        }

    pre_status = so.status
    warehouse_id = so.warehouse_id

    if pre_status == SO_OPEN:
        _unwind_allocated(db, so_id, warehouse_id)
    elif pre_status in (SO_PICKED, SO_PACKED):
        _unwind_picked_or_packed(db, so_id, warehouse_id)
    # WAITING_STOCK (mig 067) is BO-only and inventory-free; no
    # per-status unwind beyond the status flip below.

    db.execute(
        text(
            "UPDATE sales_orders SET status = :status WHERE so_id = :sid"
        ),
        {"status": SO_CANCELLED, "sid": so_id},
    )

    audit_log_id = write_audit_log(
        db,
        action_type=ACTION_CANCEL,
        entity_type="SO",
        entity_id=so_id,
        user_id=username,
        warehouse_id=warehouse_id,
        details={
            "so_number": so.so_number,
            "pre_status": pre_status,
            "source": source,
        },
    )

    # If this SO is a backorder, emit backorder.cancelled on the
    # integration_events outbox and collect the payload so the caller
    # can fire-and-forget a Teams card after commit. Both the operator
    # path (/cancel-backorder) and the parent-cancel cascade reach this
    # branch, so the consumer always sees the event regardless of
    # initiator. Emit is skipped outside a Flask request context (unit
    # tests that call cancel_sales_order directly); the
    # deferred-notifications list then stays empty for those callers.
    deferred_notifications = []
    if so.order_type == ORDER_TYPE_BACKORDER and has_request_context():
        parent_so_number = db.execute(
            text("SELECT so_number FROM sales_orders WHERE so_id = :sid"),
            {"sid": so.parent_so_id},
        ).scalar() if so.parent_so_id is not None else None

        # cancellation_reason may have been stamped by the caller
        # (/cancel-backorder) or by the cascade below. Re-read so the
        # emit reflects the latest value.
        reason_row = db.execute(
            text(
                "SELECT cancellation_reason FROM sales_orders "
                " WHERE so_id = :sid"
            ),
            {"sid": so_id},
        ).fetchone()
        reason = (reason_row.cancellation_reason if reason_row else None) or "other"

        cancelled_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        user_external_id = get_user_external_id(db, username)
        cancelled_payload = {
            "backorder_so_external_id": str(so.external_id),
            "backorder_so_number": so.so_number,
            "parent_so_number": parent_so_number or "",
            "warehouse_id": warehouse_id,
            "cancellation_reason": reason,
            "cancelled_by_user_external_id": user_external_id,
            "cancelled_at": cancelled_at,
        }
        emit_event(
            db,
            event_type="backorder.cancelled",
            event_version=1,
            aggregate_type="sales_order",
            aggregate_id=so_id,
            aggregate_external_id=so.external_id,
            warehouse_id=warehouse_id,
            source_txn_id=g.source_txn_id,
            payload=cancelled_payload,
        )
        deferred_notifications.append(
            ("backorder.cancelled", cancelled_payload, warehouse_id)
        )

    # Parent-cancel cascade. Walk any non-terminal child
    # backorder, stamp 'parent_cancelled' as its reason, and
    # recursively cancel. The recursive call re-enters this function
    # on the child's so_id (a different row, so FOR UPDATE does not
    # deadlock); the child path's own emit handles backorder.cancelled.
    # cancel_sales_order is idempotent on already-CANCELLED so a child
    # that is already CANCELLED is a no-op.
    if so.order_type != ORDER_TYPE_BACKORDER:
        children = db.execute(
            text(
                "SELECT so_id FROM sales_orders "
                " WHERE parent_so_id = :sid "
                "   AND order_type = :backorder "
                "   AND status NOT IN (:cancelled, :shipped)"
            ),
            {
                "sid": so_id,
                "backorder": ORDER_TYPE_BACKORDER,
                "cancelled": SO_CANCELLED,
                "shipped": SO_SHIPPED,
            },
        ).fetchall()
        for child in children:
            db.execute(
                text(
                    "UPDATE sales_orders "
                    "   SET cancellation_reason = :reason "
                    " WHERE so_id = :cid"
                ),
                {"reason": CANCEL_REASON_PARENT_CANCELLED, "cid": child.so_id},
            )
            child_result = cancel_sales_order(
                db, so_id=child.so_id, source=source, username=username,
            )
            deferred_notifications.extend(
                child_result.get("deferred_notifications", [])
            )

    return {
        "pre_status": pre_status,
        "so_number": so.so_number,
        "audit_log_id": audit_log_id,
        "deferred_notifications": deferred_notifications,
    }


def _unwind_allocated(db, so_id: int, warehouse_id: int) -> None:
    reservations = db.execute(
        text(
            "SELECT item_id, SUM(quantity_allocated - quantity_picked) AS quantity "
            "  FROM sales_order_lines "
            " WHERE so_id = :sid AND quantity_allocated > quantity_picked "
            " GROUP BY item_id ORDER BY item_id"
        ),
        {"sid": so_id},
    ).fetchall()

    for reservation in reservations:
        params = {"iid": reservation.item_id, "wid": warehouse_id,
                  "sid": so_id, "pending": TASK_PENDING}
        inventory = db.execute(
            text("""
                SELECT inventory_id, bin_id, pallet_id, quantity_allocated
                  FROM inventory
                 WHERE item_id = :iid AND warehouse_id = :wid
                   AND quantity_allocated > 0
                 ORDER BY inventory_id FOR UPDATE
            """), params,
        ).fetchall()
        tasks = db.execute(
            text("""
                SELECT pt.bin_id, pt.pallet_id, COALESCE(wb.so_id, pt.so_id) AS so_id,
                       SUM(COALESCE(wb.quantity, pt.quantity_to_pick)) AS quantity
                  FROM pick_tasks pt JOIN pick_batches pb USING (batch_id)
                  LEFT JOIN wave_pick_breakdown wb USING (pick_task_id)
                 WHERE pt.item_id = :iid AND pb.warehouse_id = :wid
                   AND pt.status = :pending
                 GROUP BY pt.bin_id, pt.pallet_id, COALESCE(wb.so_id, pt.so_id)
            """), params,
        ).fetchall()
        own_tasks = defaultdict(int)
        protected = defaultdict(int)
        for task in tasks:
            quantities = own_tasks if task.so_id == so_id else protected
            quantities[task.bin_id, task.pallet_id] += task.quantity

        # Standing reservations have only item/warehouse attribution. Use
        # the unassigned balance and keep other orders' pending picks funded.
        standing = max(0, reservation.quantity - sum(own_tasks.values()))
        remaining = reservation.quantity
        for row in inventory:
            key = (row.bin_id, row.pallet_id)
            retained = min(row.quantity_allocated, protected[key])
            protected[key] -= retained
            available = row.quantity_allocated - retained
            task_release = min(available, own_tasks[key], remaining)
            own_tasks[key] -= task_release
            standing_release = min(available - task_release, standing, remaining - task_release)
            standing -= standing_release
            release = task_release + standing_release
            if not release:
                continue
            db.execute(
                text(
                    "UPDATE inventory "
                    "   SET quantity_allocated = quantity_allocated - :qty, updated_at = NOW() "
                    " WHERE inventory_id = :iid"
                ),
                {"qty": release, "iid": row.inventory_id},
            )
            remaining -= release

    db.execute(
        text("UPDATE sales_order_lines SET quantity_allocated = 0 "
             "WHERE so_id = :sid AND quantity_allocated > 0"),
        {"sid": so_id},
    )
    _remove_pending_wave_contributions(db, so_id)
    db.execute(
        text("""
            DELETE FROM pick_tasks pt WHERE pt.so_id = :sid
               AND NOT EXISTS (
                   SELECT 1 FROM wave_pick_breakdown wb
                    WHERE wb.pick_task_id = pt.pick_task_id
               )
        """),
        {"sid": so_id},
    )
    db.execute(
        text("DELETE FROM pick_batch_orders WHERE so_id = :sid"),
        {"sid": so_id},
    )


def _remove_pending_wave_contributions(db, so_id: int) -> None:
    # A wave task may reference the first SO for the SKU even in bins
    # where only later contributors have a reservation.
    tasks = db.execute(
        text("""
            SELECT DISTINCT pt.pick_task_id, pt.batch_id
              FROM pick_tasks pt JOIN wave_pick_breakdown wb USING (pick_task_id)
             WHERE pt.status = :pending AND (pt.so_id = :sid OR wb.so_id = :sid)
             ORDER BY pt.pick_task_id
        """),
        {"sid": so_id, "pending": TASK_PENDING},
    ).fetchall()
    if not tasks:
        return

    removed_by_batch = defaultdict(int)
    for task in tasks:
        params = {"tid": task.pick_task_id, "sid": so_id}
        removed = db.execute(
            text("""
                DELETE FROM wave_pick_breakdown
                 WHERE pick_task_id = :tid AND so_id = :sid
                RETURNING quantity
            """),
            params,
        ).scalars().all()
        removed_by_batch[task.batch_id] += sum(removed)

        survivor = db.execute(
            text("""
                SELECT so_id, so_line_id, SUM(quantity) OVER () AS quantity
                  FROM wave_pick_breakdown WHERE pick_task_id = :tid
                 ORDER BY id LIMIT 1
            """),
            params,
        ).fetchone()
        if survivor is None:
            db.execute(text("DELETE FROM pick_tasks WHERE pick_task_id = :tid"), params)
        else:
            db.execute(
                text("""
                    UPDATE pick_tasks
                       SET so_id = :sid, so_line_id = :line, quantity_to_pick = :qty
                     WHERE pick_task_id = :tid
                """),
                {"tid": task.pick_task_id, "sid": survivor.so_id,
                 "line": survivor.so_line_id, "qty": survivor.quantity},
            )

    batches = db.execute(
        text("""
            DELETE FROM wave_pick_orders WHERE so_id = :sid AND batch_id = ANY(:bids)
            RETURNING batch_id
        """),
        {"sid": so_id, "bids": list(removed_by_batch)},
    ).scalars().all()
    for batch_id in sorted(batches):
        db.execute(
            text("""
                UPDATE pick_batches SET total_orders = total_orders - 1,
                       total_items = total_items - :qty
                 WHERE batch_id = :bid
            """),
            {"bid": batch_id, "qty": removed_by_batch[batch_id]},
        )


def _unwind_picked_or_packed(db, so_id: int, warehouse_id: int) -> None:
    """Post-pick state unwind. Items have already left their source
    bins (decremented at pick-confirm time). Restore them to the
    default receiving bin so an operator can physically move them back
    or redirect the inventory however the ERP-mandated cancel
    workflow requires.

    PICKED pick_tasks rows stay in place: they are the audit trail of
    what physically happened. Only the SO-line state resets so a future
    re-pick attempt (rare; cancellation is terminal in v1.9) would
    re-allocate cleanly. pick_batch_orders is dropped so the SO does
    not show in batch listings.
    """
    receiving_bin_id = _get_default_receiving_bin(db)

    lines = db.execute(
        text(
            "SELECT so_line_id, item_id, quantity_picked "
            "  FROM sales_order_lines "
            " WHERE so_id = :sid AND quantity_picked > 0"
        ),
        {"sid": so_id},
    ).fetchall()

    for line in lines:
        # add_inventory handles both new-row and existing-row cases via
        # the V-030 advisory-lock + SELECT-then-INSERT-or-UPDATE pattern.
        # lot_number stays NULL; per-lot tracking is not part of the
        # cancel-restore semantic.
        add_inventory(
            db,
            item_id=line.item_id,
            bin_id=receiving_bin_id,
            warehouse_id=warehouse_id,
            quantity=line.quantity_picked,
            lot_number=None,
        )
        db.execute(
            text(
                "UPDATE sales_order_lines "
                "   SET quantity_picked = 0, "
                "       quantity_packed = 0, "
                "       status          = 'PENDING' "
                " WHERE so_line_id = :sol_id"
            ),
            {"sol_id": line.so_line_id},
        )

    db.execute(
        text("DELETE FROM pick_batch_orders WHERE so_id = :sid"),
        {"sid": so_id},
    )


# so-refinement: forward-flow ordering used by the revert-status path.
# PICKING / PACKING / ALLOCATED were retired in v1.13.0 (mig 058); the
# live flow is OPEN -> PICKED -> PACKED -> SHIPPED. Any target status
# with a strictly-lower index than current is a "backward" transition
# and must go through revert_sales_order_status() so the operator
# decides what happens to picked / packed / shipped state.
_STATUS_ORDER = {
    SO_OPEN: 0,
    SO_PICKED: 1,
    SO_PACKED: 2,
    SO_SHIPPED: 3,
}


class RevertNotAllowed(Exception):
    """The revert request is invalid for a structural reason (target
    status not lower than current, partial release would leave the SO
    in an inconsistent state, etc.). Caller maps to a 4xx with the
    `kind` discriminator so the frontend can show the right error."""

    def __init__(self, message: str, kind: str, **context):
        super().__init__(message)
        self.kind = kind
        self.context = context


def revert_sales_order_status(
    db,
    *,
    so_id: int,
    new_status: str,
    release_pick_task_ids: list,
    username: str,
) -> Dict[str, Any]:
    """Demote an SO from PICKED/PACKED/SHIPPED back to an earlier
    status, unwinding the side effects the operator selected.

    Effects, computed from (current, target):
      * unship: SHIPPED to anything. Clears tracking_number, carrier,
        shipped_at on the header. No physical inventory move (the
        goods left the building); operators reconcile externally.
      * unpack: current >= PACKED and target < PACKED. Zeros
        quantity_packed on every line. No inventory move (pack does
        not touch inventory; only labels units as packed).
      * release: each pick_task_id in release_pick_task_ids restores
        its quantity_picked to the bin it came from, decrements the
        line's quantity_picked by the same amount, and marks the
        pick_task as RELEASED so a subsequent revert prompt does not
        re-offer it.

    Guards:
      * Target must be strictly lower than current (forward only by
        the normal status flow).
      * SO must exist and not be CANCELLED.
      * Every release_pick_task_id must belong to this SO and still
        be in TASK_PICKED state.
      * If target < PICKED and any line ends with quantity_picked > 0
        after releases, raises with kind='picked_qty_remaining' so the
        operator can either release more or pick a higher target.

    Audit: one ACTION_SO_STATUS_REVERTED row per request (from/to),
    plus one ACTION_SO_PICK_RELEASED per released pick_task, plus a
    single ACTION_SO_UNPACKED row when unpack runs and a single
    ACTION_SO_UNSHIPPED row when unship runs.
    """
    if new_status not in _STATUS_ORDER:
        raise RevertNotAllowed(
            f"unknown target status: {new_status!r}",
            kind="invalid_status",
        )

    so = db.execute(
        text(
            "SELECT so_id, so_number, status, warehouse_id, order_type, "
            "       tracking_number, carrier, shipped_at "
            "  FROM sales_orders WHERE so_id = :sid FOR UPDATE"
        ),
        {"sid": so_id},
    ).fetchone()
    if so is None:
        raise RevertNotAllowed(
            "sales order not found", kind="not_found",
        )
    # A return SO runs the inbound RMA lifecycle, not the outbound
    # OPEN/PICKED/PACKED/SHIPPED ladder this revert unwinds; releasing
    # picked qty against it is never valid. Belt-and-suspenders (returns
    # never reach PICKED/PACKED/SHIPPED), but keeps the rule server-side.
    if not order_type_allows_fulfillment_ops(so.order_type):
        raise RevertNotAllowed(
            "cannot release picked quantity on a return SO",
            kind="not_eligible",
            order_type=so.order_type,
        )
    if so.status == SO_CANCELLED:
        raise RevertNotAllowed(
            "cannot revert a cancelled order; reopen via the cancel-undo workflow",
            kind="cancelled",
            current_status=so.status,
        )

    cur_idx = _STATUS_ORDER.get(so.status)
    new_idx = _STATUS_ORDER[new_status]
    if cur_idx is None or new_idx > cur_idx:
        raise RevertNotAllowed(
            "target status must not be higher than current status",
            kind="not_backward",
            current_status=so.status,
            target_status=new_status,
        )

    # so-refinement: new_status == current_status is the "release-only"
    # path. The operator wants to release picks without flipping status,
    # which is valid when releasing a subset that does not zero out
    # quantity_picked. need_unship/need_unpack guard against firing on
    # a same-status request so a release-only call on a SHIPPED order
    # does not also clear its shipment fields.
    need_unship = so.status == SO_SHIPPED and new_status != SO_SHIPPED
    need_unpack = cur_idx >= _STATUS_ORDER[SO_PACKED] and new_idx < _STATUS_ORDER[SO_PACKED]
    target_below_picked = new_idx < _STATUS_ORDER[SO_PICKED]

    pick_ids = list({int(x) for x in release_pick_task_ids or []})
    released_details = []

    if pick_ids:
        tasks = db.execute(
            text(
                "SELECT pick_task_id, so_line_id, item_id, bin_id, "
                "       quantity_to_pick, quantity_picked, status "
                "  FROM pick_tasks "
                " WHERE pick_task_id = ANY(:ids) AND so_id = :sid "
                " FOR UPDATE"
            ),
            {"ids": pick_ids, "sid": so_id},
        ).fetchall()
        found_ids = {t.pick_task_id for t in tasks}
        missing = [pid for pid in pick_ids if pid not in found_ids]
        if missing:
            raise RevertNotAllowed(
                f"pick_task(s) not found on this SO: {missing}",
                kind="pick_task_missing",
                missing_ids=missing,
            )
        wrong_state = [t.pick_task_id for t in tasks if t.status != TASK_PICKED]
        if wrong_state:
            raise RevertNotAllowed(
                f"pick_task(s) not in PICKED state: {wrong_state}",
                kind="pick_task_wrong_state",
                wrong_state_ids=wrong_state,
            )
        for t in tasks:
            qty_picked = int(t.quantity_picked or 0)
            # quantity_to_pick is what create_pick_batch / wave_create
            # bumped sol.quantity_allocated by; releasing the task must
            # undo that allocation so a re-scan sees the line as still
            # needing coverage. quantity_picked is what physically moved
            # out of the bin and goes back via add_inventory; for a
            # normal PICKED task the two values are equal, but the split
            # keeps the partial-pick path (qty_picked < qty_to_pick)
            # correct rather than under-restoring the allocation.
            qty_allocated = int(t.quantity_to_pick or 0)
            if qty_picked > 0:
                add_inventory(
                    db,
                    item_id=t.item_id,
                    bin_id=t.bin_id,
                    warehouse_id=so.warehouse_id,
                    quantity=qty_picked,
                    lot_number=None,
                )
            db.execute(
                text(
                    "UPDATE sales_order_lines "
                    "   SET quantity_picked = GREATEST(quantity_picked - :picked_qty, 0), "
                    "       quantity_allocated = GREATEST(quantity_allocated - :alloc_qty, 0) "
                    " WHERE so_line_id = :sol_id"
                ),
                {"picked_qty": qty_picked, "alloc_qty": qty_allocated, "sol_id": t.so_line_id},
            )
            db.execute(
                text(
                    "UPDATE pick_tasks SET status = :released "
                    " WHERE pick_task_id = :ptid"
                ),
                {"released": TASK_RELEASED, "ptid": t.pick_task_id},
            )
            # Audit row only when units actually moved. A qty_picked=0
            # release still flips the task to RELEASED and undoes the
            # allocation, but there is no physical inventory event to
            # narrate so SO_PICK_RELEASED is skipped.
            if qty_picked > 0:
                released_details.append({
                    "pick_task_id": t.pick_task_id,
                    "so_line_id": t.so_line_id,
                    "item_id": t.item_id,
                    "bin_id": t.bin_id,
                    "quantity": qty_picked,
                })

    if target_below_picked:
        # Reject mid-flight: if releases were partial, the SO would
        # have picked qty on lines but a status that claims no picks.
        # Operator must either release more pick_tasks or pick a
        # target that still permits picks (PICKED or higher).
        remaining = db.execute(
            text(
                "SELECT COALESCE(SUM(quantity_picked), 0) AS total "
                "  FROM sales_order_lines WHERE so_id = :sid"
            ),
            {"sid": so_id},
        ).scalar()
        if remaining and int(remaining) > 0:
            raise RevertNotAllowed(
                "cannot demote below PICKED while quantity_picked remains; "
                "release the remaining pick_tasks or pick a higher target status",
                kind="picked_qty_remaining",
                remaining_picked=int(remaining),
                target_status=new_status,
            )

    if need_unpack:
        db.execute(
            text(
                "UPDATE sales_order_lines SET quantity_packed = 0 "
                " WHERE so_id = :sid AND quantity_packed > 0"
            ),
            {"sid": so_id},
        )
        db.execute(
            text("UPDATE sales_orders SET packed_at = NULL WHERE so_id = :sid"),
            {"sid": so_id},
        )
        write_audit_log(
            db,
            action_type=ACTION_SO_UNPACKED,
            entity_type="SO",
            entity_id=so_id,
            user_id=username,
            warehouse_id=so.warehouse_id,
            details={"from_status": so.status, "to_status": new_status},
        )

    if need_unship:
        db.execute(
            text(
                "UPDATE sales_orders "
                "   SET tracking_number = NULL, carrier = NULL, shipped_at = NULL "
                " WHERE so_id = :sid"
            ),
            {"sid": so_id},
        )
        write_audit_log(
            db,
            action_type=ACTION_SO_UNSHIPPED,
            entity_type="SO",
            entity_id=so_id,
            user_id=username,
            warehouse_id=so.warehouse_id,
            details={
                "prev_tracking_number": so.tracking_number,
                "prev_carrier": so.carrier,
                "prev_shipped_at": so.shipped_at.isoformat() if so.shipped_at else None,
            },
        )

    for d in released_details:
        write_audit_log(
            db,
            action_type=ACTION_SO_PICK_RELEASED,
            entity_type="SO",
            entity_id=so_id,
            user_id=username,
            warehouse_id=so.warehouse_id,
            details=d,
        )

    status_changed = new_status != so.status
    if status_changed:
        db.execute(
            text("UPDATE sales_orders SET status = :status WHERE so_id = :sid"),
            {"status": new_status, "sid": so_id},
        )
        write_audit_log(
            db,
            action_type=ACTION_SO_STATUS_REVERTED,
            entity_type="SO",
            entity_id=so_id,
            user_id=username,
            warehouse_id=so.warehouse_id,
            details={
                "from_status": so.status,
                "to_status": new_status,
                "released_pick_tasks": [d["pick_task_id"] for d in released_details],
                "unpacked": bool(need_unpack),
                "unshipped": bool(need_unship),
            },
        )

    return {
        "so_id": so_id,
        "so_number": so.so_number,
        "from_status": so.status,
        "to_status": new_status,
        "released_pick_tasks": released_details,
        "unpacked": bool(need_unpack),
        "unshipped": bool(need_unship),
    }


# ---------------------------------------------------------------------------
# Admin virtual pick
# ---------------------------------------------------------------------------
#
# Operator-driven shortcut: an admin marks a sales order picked through the
# admin UI without the handheld going out on the floor. Used when the floor
# work already happened but the digital pick never landed -- e.g. legacy
# ShipRush bridge, a stuck batch, or an SO that arrived already-fulfilled.
#
# The end state must be indistinguishable from a real pick:
#   * sales_order_lines.quantity_picked carries the picked qty per line
#   * inventory.quantity_on_hand decrements at the chosen bin per pick
#   * audit log carries one ACTION_PICK row per pick (entity_type='SO')
#   * pick.confirmed integration event fires when the SO flips to PICKED
#
# Symmetry with handheld picks comes from synthesising a one-shot
# pick_batch (status COMPLETED at insert) and one pick_task per pick
# entry. The existing _revert_so_status path takes pick_task_ids as input
# and walks the same release SQL regardless of how the task was created,
# so a virtual pick can be undone through the same "Release Picked
# Quantities" UI as a real pick. No second undo path needed.


class AdminPickError(Exception):
    """Operator submitted an admin-pick request that cannot be applied.

    kind distinguishes the four shapes the route layer maps to HTTP
    status codes:

      * 'so_not_open'           422 -- SO must be OPEN to virtual-pick
      * 'line_not_on_so'        422 -- so_line_id does not belong to so_id
      * 'bin_wrong_warehouse'   422 -- bin is in a different warehouse
      * 'over_pick'             422 -- summed pick qty > unpicked remaining
      * 'insufficient_available' 409 -- bin has less available than asked
    """

    def __init__(self, message: str, kind: str, **context):
        super().__init__(message)
        self.kind = kind
        self.context = context


def record_admin_pick(db, *, so_id: int, picks, username: str) -> dict:
    """Apply a batch of admin virtual picks atomically.

    picks: iterable of {so_line_id, bin_id, quantity} entries. Multiple
    entries with the same so_line_id are allowed (split-bin: line N
    drawn from bin A and bin B in one submit) and sum into the line's
    quantity_picked.

    Caller owns the transaction boundary. This function performs no
    commit; the route handler commits after also running
    maybe_promote_so_to_picked. Raises AdminPickError on validation
    failure; the caller does not need to roll back because no writes
    happen ahead of the validation pass.

    Implementation notes:
      * One synthetic pick_batch row per call (status COMPLETED, marked
        ADMIN-PICK-<so_id>-<microsecond timestamp>) so subsequent
        release flows see one batch per admin action.
      * One pick_task row per pick entry (status TASK_PICKED,
        scan_confirmed=true, picked_by=username) so the existing
        release-pick-tasks endpoint can undo individual entries.
      * Inventory side: decrement quantity_on_hand at the bin by the
        picked qty. quantity_allocated is NOT changed because the
        bin was never pre-allocated against this SO -- the available
        check (on_hand - allocated >= qty) is the safety against
        stealing inventory promised to a different SO.
      * Line side: bump quantity_picked. Bump quantity_allocated to
        max(current, quantity_picked) to preserve the picked-floor
        invariant that the handheld path's _normalize_so_reservations
        enforces.
    """
    so = db.execute(
        text(
            "SELECT so_id, so_number, external_id, status, warehouse_id, "
            "       order_type "
            "  FROM sales_orders WHERE so_id = :sid FOR UPDATE"
        ),
        {"sid": so_id},
    ).fetchone()
    if so is None:
        raise AdminPickError(
            f"sales order {so_id} not found",
            kind="so_not_found",
        )
    # A return SO is inbound RMA goods-in (separate status lifecycle); the
    # outbound admin pick never applies to it. Defense-in-depth: returns
    # are also held out of the sales-orders ledger the button lives on.
    if not order_type_allows_fulfillment_ops(so.order_type):
        raise AdminPickError(
            "cannot admin-pick a return SO",
            kind="not_eligible",
            order_type=so.order_type,
        )
    if so.status != SO_OPEN:
        raise AdminPickError(
            f"sales order must be OPEN to admin-pick (current: {so.status})",
            kind="so_not_open",
            current_status=so.status,
        )

    pick_entries = list(picks)
    if not pick_entries:
        raise AdminPickError("no picks supplied", kind="empty")

    # Group by so_line_id so we can validate the over-pick guard against
    # the line's remaining capacity in a single sum check per line.
    by_line: dict[int, int] = {}
    for p in pick_entries:
        by_line[p["so_line_id"]] = by_line.get(p["so_line_id"], 0) + p["quantity"]

    # Lock + load every involved line. ANY(:ids) keeps it one round trip
    # whether the operator picks 1 or 50 lines.
    line_rows = db.execute(
        text(
            "SELECT so_line_id, item_id, quantity_ordered, quantity_picked, "
            "       quantity_allocated "
            "  FROM sales_order_lines "
            " WHERE so_line_id = ANY(:ids) AND so_id = :sid "
            " FOR UPDATE"
        ),
        {"ids": list(by_line.keys()), "sid": so_id},
    ).fetchall()
    line_by_id = {ln.so_line_id: ln for ln in line_rows}
    missing = [lid for lid in by_line if lid not in line_by_id]
    if missing:
        raise AdminPickError(
            f"so_line_id(s) not on SO {so_id}: {missing}",
            kind="line_not_on_so",
            missing_line_ids=missing,
        )
    for lid, total in by_line.items():
        ln = line_by_id[lid]
        remaining = ln.quantity_ordered - ln.quantity_picked
        if total > remaining:
            raise AdminPickError(
                f"line {lid} over-pick: requested {total}, remaining {remaining}",
                kind="over_pick",
                so_line_id=lid,
                requested=total,
                remaining=remaining,
            )

    # Bin-warehouse sanity. Loads every distinct bin in one query.
    bin_ids = sorted({p["bin_id"] for p in pick_entries})
    bin_rows = db.execute(
        text(
            "SELECT bin_id, warehouse_id FROM bins WHERE bin_id = ANY(:ids) "
            "AND bin_type IN ('Pickable', 'PickableStaging') ORDER BY bin_id FOR SHARE"
        ),
        {"ids": bin_ids},
    ).fetchall()
    bin_warehouse = {b.bin_id: b.warehouse_id for b in bin_rows}
    for bid in bin_ids:
        if bid not in bin_warehouse:
            raise AdminPickError(
                f"bin {bid} not found", kind="bin_not_found", bin_id=bid,
            )
        if bin_warehouse[bid] != so.warehouse_id:
            raise AdminPickError(
                f"bin {bid} is in warehouse {bin_warehouse[bid]}, "
                f"SO {so_id} is in warehouse {so.warehouse_id}",
                kind="bin_wrong_warehouse",
                bin_id=bid,
                bin_warehouse=bin_warehouse[bid],
                so_warehouse=so.warehouse_id,
            )

    # Synthesise the wrapper batch. Microsecond timestamp keeps the
    # batch_number UNIQUE clean even when an operator double-submits.
    batch_number = (
        f"ADMIN-PICK-{so_id}-"
        f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
    )
    batch_id = db.execute(
        text(
            "INSERT INTO pick_batches "
            "  (batch_number, warehouse_id, assigned_to, status, "
            "   started_at, completed_at) "
            "VALUES (:bn, :wh, :user, :st, NOW(), NOW()) "
            "RETURNING batch_id"
        ),
        {
            "bn": batch_number,
            "wh": so.warehouse_id,
            "user": username,
            "st": BATCH_COMPLETED,
        },
    ).scalar()
    db.execute(
        text(
            "INSERT INTO pick_batch_orders (batch_id, so_id) "
            "VALUES (:bid, :sid)"
        ),
        {"bid": batch_id, "sid": so_id},
    )

    created_task_ids: list[int] = []
    for seq, pick in enumerate(pick_entries, start=1):
        line = line_by_id[pick["so_line_id"]]

        # Atomic available check + on_hand decrement. The WHERE clause
        # is the safety: if available drops below the requested qty
        # between the validation read and the write, the UPDATE
        # matches zero rows and RETURNING is empty. Treat that as
        # insufficient_available and raise -- the caller's transaction
        # rolls back any prior writes (batch row, prior picks).
        updated = db.execute(
            text(
                "UPDATE inventory "
                "   SET quantity_on_hand = quantity_on_hand - :qty, "
                "       updated_at = NOW() "
                " WHERE item_id = :iid AND bin_id = :bid "
                "   AND quantity_on_hand - quantity_allocated >= :qty "
                "RETURNING inventory_id"
            ),
            {
                "qty": pick["quantity"],
                "iid": line.item_id,
                "bid": pick["bin_id"],
            },
        ).fetchone()
        if updated is None:
            raise AdminPickError(
                f"bin {pick['bin_id']} has insufficient available stock "
                f"for line {pick['so_line_id']} (requested {pick['quantity']})",
                kind="insufficient_available",
                so_line_id=pick["so_line_id"],
                bin_id=pick["bin_id"],
                requested=pick["quantity"],
            )

        # Bump line counters. GREATEST keeps quantity_allocated >= the
        # new picked floor without overriding a higher standing
        # reservation (matching the handheld path's invariant).
        db.execute(
            text(
                "UPDATE sales_order_lines "
                "   SET quantity_picked = quantity_picked + :qty, "
                "       quantity_allocated = GREATEST( "
                "           quantity_allocated, quantity_picked + :qty "
                "       ) "
                " WHERE so_line_id = :sol_id"
            ),
            {"qty": pick["quantity"], "sol_id": pick["so_line_id"]},
        )

        # Synthetic pick_task. status=PICKED, scan_confirmed=true,
        # tote_number NULL (admin picks have no tote). pick_sequence
        # 1..N within the batch keeps the (batch_id, pick_sequence)
        # index dense.
        task_id = db.execute(
            text(
                "INSERT INTO pick_tasks "
                "  (batch_id, so_id, so_line_id, item_id, bin_id, "
                "   quantity_to_pick, quantity_picked, pick_sequence, "
                "   status, picked_by, picked_at, scan_confirmed) "
                "VALUES (:bid, :sid, :sol, :iid, :bin, "
                "        :qty, :qty, :seq, "
                "        :st, :user, NOW(), TRUE) "
                "RETURNING pick_task_id"
            ),
            {
                "bid": batch_id,
                "sid": so_id,
                "sol": pick["so_line_id"],
                "iid": line.item_id,
                "bin": pick["bin_id"],
                "qty": pick["quantity"],
                "seq": seq,
                "st": TASK_PICKED,
                "user": username,
            },
        ).scalar()
        created_task_ids.append(task_id)

        # Audit row per pick. details.source='admin_virtual' is the
        # discriminator that lets dashboards and post-incident readers
        # separate operator shortcuts from handheld floor work.
        item_sku = db.execute(
            text("SELECT sku FROM items WHERE item_id = :iid"),
            {"iid": line.item_id},
        ).scalar()
        write_audit_log(
            db,
            action_type=ACTION_PICK,
            entity_type="SO",
            entity_id=so_id,
            user_id=username,
            warehouse_id=so.warehouse_id,
            details={
                "source": "admin_virtual",
                "sku": item_sku,
                "quantity_to_pick": pick["quantity"],
                "quantity_picked": pick["quantity"],
                "pick_task_id": task_id,
                "item_id": line.item_id,
                "bin_id": pick["bin_id"],
                "batch_id": batch_id,
                "so_line_id": pick["so_line_id"],
            },
        )

    return {
        "batch_id": batch_id,
        "batch_number": batch_number,
        "pick_task_ids": created_task_ids,
        "picks_applied": len(created_task_ids),
    }


def maybe_promote_so_to_picked(db, *, so_id: int, username: str) -> bool:
    """If every line on the SO is fully picked, flip status to PICKED.

    Mirrors complete_batch's status flip + pick.confirmed emit, but
    only fires when the SO is the one being completed. Returns True
    when the flip happened, False when at least one line is still
    under-picked.

    Caller owns the transaction boundary; this function performs no
    commit. Skipped emission outside a Flask request context matches
    complete_batch's pattern -- unit tests can call this directly and
    get the status flip without the event side effect.
    """
    short = db.execute(
        text(
            "SELECT 1 FROM sales_order_lines "
            " WHERE so_id = :sid AND quantity_picked < quantity_ordered "
            " LIMIT 1"
        ),
        {"sid": so_id},
    ).fetchone()
    if short is not None:
        return False

    so = db.execute(
        text(
            "SELECT so_id, so_number, external_id, status, warehouse_id "
            "  FROM sales_orders WHERE so_id = :sid FOR UPDATE"
        ),
        {"sid": so_id},
    ).fetchone()
    if so is None:
        return False
    if so.status != SO_OPEN:
        # Some other request already promoted it; nothing to do.
        return False

    db.execute(
        text(
            "UPDATE sales_orders SET status = :st, picked_at = NOW() "
            " WHERE so_id = :sid"
        ),
        {"sid": so_id, "st": SO_PICKED},
    )

    if not has_request_context():
        return True

    line_rows = db.execute(
        text(
            """
            SELECT i.external_id AS item_external_id, sol.quantity_picked
              FROM sales_order_lines sol
              JOIN items i ON i.item_id = sol.item_id
             WHERE sol.so_id = :sid
             ORDER BY sol.line_number
            """
        ),
        {"sid": so_id},
    ).fetchall()
    completed_at = (
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    emit_event(
        db,
        event_type="pick.confirmed",
        event_version=1,
        aggregate_type="sales_order",
        aggregate_id=so.so_id,
        aggregate_external_id=so.external_id,
        warehouse_id=so.warehouse_id,
        source_txn_id=g.source_txn_id,
        payload={
            "sales_order_external_id": str(so.external_id),
            "lines": [
                {
                    "item_external_id": str(line.item_external_id),
                    "quantity_picked": line.quantity_picked,
                    "lot_number": None,
                    "serial_number": None,
                }
                for line in line_rows
            ],
            "completed_by_user_external_id": get_user_external_id(db, username),
            "completed_at": completed_at,
        },
    )
    return True
