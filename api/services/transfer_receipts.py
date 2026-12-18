"""Destination ledger. Callers hold a FOR UPDATE lock on the transfer header."""
import json
from collections import Counter
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy import text
from sqlalchemy.exc import DataError

from constants import ACTION_TO_CLOSED, ACTION_TO_RECEIVED, ACTION_TO_RESOLVED
from services.audit_service import write_audit_log
from services.events_service import emit_event
from services.inventory_service import add_inventory


class ReceiptLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to_line_id: StrictInt = Field(gt=0, le=2147483647)
    good_qty: StrictInt = Field(default=0, ge=0, le=2147483647)
    damaged_qty: StrictInt = Field(default=0, ge=0, le=2147483647)
    excess_qty: StrictInt = Field(default=0, ge=0, le=2147483647)


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt_key: UUID
    close_short: StrictBool = False
    lines: list[ReceiptLine] = Field(default_factory=list)


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    resolution: str
    reason: str = Field(min_length=1, max_length=1000)


RESOLUTIONS = {
    "short": ("keep_waiting", "write_off"),
    "damaged": ("keep_quarantined",),
    "over": ("accept_extra", "reject_extra"),
}


class ReceiptError(Exception):
    def __init__(self, code, status=409):
        self.code = code
        self.status = status


def lock_lines(db, to_id):
    return db.execute(text("""
        SELECT l.to_line_id, l.item_id, l.approved_qty, i.external_id AS item_external_id
          FROM transfer_order_lines l JOIN items i USING (item_id)
         WHERE l.to_id = :tid ORDER BY l.item_id, l.to_line_id FOR UPDATE OF l
    """), {"tid": to_id}).fetchall()


def event_line(line, **quantities):
    return {"to_line_id": line.to_line_id, "item_external_id": str(line.item_external_id), **quantities}


def publish(db, header, milestone, lines, *, receipt_id=None):
    event_type = f"inventorytransfer.{milestone}"
    operation = f"{header.external_id}/{event_type}"
    payload = {
        "to_number": header.to_number,
        "from_warehouse_id": header.source_warehouse_id,
        "to_warehouse_id": header.destination_warehouse_id,
        "occurred_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "lines": lines,
    }
    if receipt_id is not None:
        operation = f"{operation}/{receipt_id}"
        payload["receipt_id"] = receipt_id
    emit_event(
        db, event_type=event_type, event_version=1, aggregate_type="inventory_transfer",
        aggregate_id=header.to_id, aggregate_external_id=header.external_id,
        warehouse_id=header.destination_warehouse_id,
        source_txn_id=uuid5(NAMESPACE_URL, f"urn:tp-flow:transfer-order:{operation}"), payload=payload,
    )


def progress(db, header, lines):
    totals = {line.to_line_id: {
        "remaining_qty": line.approved_qty if header.dispatched_at else 0,
        "received_good_qty": 0, "received_damaged_qty": 0,
    } for line in lines}
    if not header.dispatched_at:
        return totals, []
    for row in db.execute(text("""
        SELECT l.to_line_id, sum(l.good_qty) AS good, sum(l.damaged_qty) AS damaged
          FROM transfer_receipts r JOIN transfer_receipt_lines l USING (receipt_id)
         WHERE r.to_id = :tid GROUP BY l.to_line_id
    """), {"tid": header.to_id}):
        total = totals[row.to_line_id]
        total["received_good_qty"] = row.good
        total["received_damaged_qty"] = row.damaged
        total["remaining_qty"] -= row.good + row.damaged
    exceptions = db.execute(text("""
        SELECT e.exception_id, e.to_line_id, e.kind, e.quantity, e.resolution,
               r.received_by, r.receipt_key
          FROM transfer_receipts r JOIN transfer_receipt_exceptions e USING (receipt_id)
         WHERE r.to_id = :tid ORDER BY e.exception_id
    """), {"tid": header.to_id}).fetchall()
    for exc in exceptions:
        if exc.resolution == "write_off":
            totals[exc.to_line_id]["remaining_qty"] -= exc.quantity
    return totals, exceptions


def _credit(db, warehouse_id, item_id, bin_type, qty):
    bin_id = db.execute(text("""
        SELECT bin_id FROM bins WHERE warehouse_id = :wid AND bin_type = :kind
           AND is_active IS TRUE ORDER BY bin_id LIMIT 1 FOR SHARE
    """), {"wid": warehouse_id, "kind": bin_type}).scalar()
    if not bin_id:
        raise ReceiptError("missing_" + bin_type.lower() + "_bin")
    try:
        after = add_inventory(db, item_id, bin_id, warehouse_id, qty)
    except DataError as exc:
        if exc.orig.pgcode == "22003":
            raise ReceiptError("inventory_overflow") from exc
        raise
    return {"bin_id": bin_id, "before": after - qty, "after": after}


def _finish(db, header, lines, user, action, details):
    totals, exceptions = progress(db, header, lines)
    closed = (all(t["remaining_qty"] == 0 for t in totals.values())
              and all(e.resolution for e in exceptions))
    status = "CLOSED" if closed else "APPROVED"
    db.execute(text("""
        UPDATE transfer_orders SET status = :status, updated_at = now() WHERE to_id = :tid
    """), {"status": status, "tid": header.to_id})
    audit = dict(db=db, entity_type="TO", entity_id=header.to_id, user_id=user["username"],
                 warehouse_id=header.destination_warehouse_id)
    write_audit_log(**audit, action_type=action, details=details)
    if closed:
        write_audit_log(**audit, action_type=ACTION_TO_CLOSED,
                        details={"to_number": header.to_number, "destination_receipt": True})
        written_off = Counter()
        accepted_excess = Counter()
        for exception in exceptions:
            if exception.resolution == "write_off":
                written_off[exception.to_line_id] += exception.quantity
            elif exception.resolution == "accept_extra":
                accepted_excess[exception.to_line_id] += exception.quantity
        publish(db, header, "closed", [
            event_line(
                line, dispatched_qty=line.approved_qty,
                received_good_qty=totals[line.to_line_id]["received_good_qty"],
                received_damaged_qty=totals[line.to_line_id]["received_damaged_qty"],
                written_off_qty=written_off[line.to_line_id],
                accepted_excess_qty=accepted_excess[line.to_line_id],
            ) for line in lines
        ])
    return status


def receive(db, header, user, body):
    key = str(body.receipt_key)
    params = {"tid": header.to_id, "key": key}
    payload = body.model_dump(mode="json", exclude={"receipt_key"})
    saved = db.execute(text("""
        SELECT payload, result_status FROM transfer_receipts
         WHERE to_id = :tid AND receipt_key = :key
    """), params).first()
    if saved:
        if saved.payload != payload:
            raise ReceiptError("receipt_key_conflict")
        return saved.result_status
    if header.status != "APPROVED" or not header.dispatched_at:
        raise ReceiptError("transfer_not_ready_to_receive")

    lines = lock_lines(db, header.to_id)
    totals, exceptions = progress(db, header, lines)
    if any(e.kind == "short" and not e.resolution for e in exceptions):
        raise ReceiptError("short_pending_resolution")
    entries = {entry.to_line_id: entry for entry in body.lines}
    if len(entries) != len(body.lines) or entries.keys() - totals.keys():
        raise ReceiptError("invalid_receipt_lines", 422)

    receipt_id = db.execute(text("""
        INSERT INTO transfer_receipts (to_id, receipt_key, received_by, payload, result_status)
        VALUES (:tid, :key, :uid, CAST(:payload AS jsonb), 'APPROVED') RETURNING receipt_id
    """), {**params, "uid": user["user_id"], "payload": json.dumps(payload)}).scalar_one()
    movements = []
    event_lines = []
    for line in lines:
        lid = line.to_line_id
        entry = entries.get(lid) or ReceiptLine(to_line_id=lid)
        good, damaged, excess = entry.good_qty, entry.damaged_qty, entry.excess_qty
        left = totals[lid]["remaining_qty"] - good - damaged
        if left < 0 or (excess and left > 0):
            raise ReceiptError("receipt_quantity_conflict")
        short = left if body.close_short else 0
        if not (good or damaged or excess or short):
            continue
        values = {"receipt_id": receipt_id, **entry.model_dump()}
        db.execute(text("""
            INSERT INTO transfer_receipt_lines (receipt_id, to_line_id, good_qty, damaged_qty, excess_qty)
            VALUES (:receipt_id, :to_line_id, :good_qty, :damaged_qty, :excess_qty)
        """), values)
        movement = {**values, "item_id": line.item_id, "remaining_qty": left, "exceptions": []}
        for kind, qty in (("Staging", good), ("Quarantine", damaged)):
            if qty:
                movement[kind] = _credit(db, header.destination_warehouse_id, line.item_id, kind, qty)
        for kind, qty in (("short", short), ("damaged", damaged), ("over", excess)):
            if qty:
                eid = db.execute(text("""
                    INSERT INTO transfer_receipt_exceptions (receipt_id, to_line_id, kind, quantity)
                    VALUES (:receipt_id, :to_line_id, :kind, :qty) RETURNING exception_id
                """), {**values, "kind": kind, "qty": qty}).scalar_one()
                movement["exceptions"].append({"exception_id": eid, "kind": kind, "quantity": qty})
        movements.append(movement)
        event_lines.append(event_line(line, good_qty=good, damaged_qty=damaged, excess_qty=excess, short_qty=short))
    if not movements:
        raise ReceiptError("empty_receipt", 422)
    publish(db, header, "received", event_lines, receipt_id=receipt_id)
    status = _finish(db, header, lines, user, ACTION_TO_RECEIVED,
                     {"receipt_key": key, "close_short": body.close_short, "lines": movements})
    db.execute(text("UPDATE transfer_receipts SET result_status = :status WHERE receipt_id = :rid"),
               {"status": status, "rid": receipt_id})
    return status


def resolve(db, header, user, exception_id, body):
    lines = lock_lines(db, header.to_id)
    exc = db.execute(text("""
        SELECT e.*, r.received_by, r.receipt_key FROM transfer_receipt_exceptions e
          JOIN transfer_receipts r USING (receipt_id)
         WHERE e.exception_id = :eid AND r.to_id = :tid FOR UPDATE OF e
    """), {"eid": exception_id, "tid": header.to_id}).first()
    if not exc:
        raise ReceiptError("receipt_exception_not_found", 404)
    if user["user_id"] == exc.received_by:
        raise ReceiptError("self_approval_blocked", 403)
    if exc.resolution or header.status != "APPROVED" or not header.dispatched_at:
        raise ReceiptError("exception_not_pending")
    if body.resolution not in RESOLUTIONS[exc.kind]:
        raise ReceiptError("invalid_resolution", 422)

    line = next(l for l in lines if l.to_line_id == exc.to_line_id)
    details = {"exception_id": exception_id, "receipt_key": str(exc.receipt_key),
               "to_line_id": exc.to_line_id, "item_id": line.item_id, "kind": exc.kind,
               "quantity": exc.quantity, **body.model_dump()}
    if body.resolution == "accept_extra":
        details["Staging"] = _credit(db, header.destination_warehouse_id, line.item_id,
                                     "Staging", exc.quantity)
    db.execute(text("""
        UPDATE transfer_receipt_exceptions
           SET resolution = :resolution, reason = :reason, resolved_by = :uid, resolved_at = now()
         WHERE exception_id = :eid
    """), {"eid": exception_id, "uid": user["user_id"], **body.model_dump()})
    return _finish(db, header, lines, user, ACTION_TO_RESOLVED, details)
