"""Delivery trip writes. The caller commits one transaction including audit and replay."""
import hashlib
import json

from sqlalchemy import text

from services.audit_service import write_audit_log
from services.delivery_consolidation import PLAN_COLUMNS, matches_confirmation, pick_suggestion, save_plan
from services.delivery_rates import rate_quotes
from services.discounts import FREIGHT_DISCOUNT_SETTING, discount_vnd


ELIGIBLE = """
    so.status='SHIPPED' AND so.voided_at IS NULL AND so.refunded_at IS NULL
    AND so.order_type IN ('sale','replacement','exchange','backorder')
"""
DESTINATION = """
    COALESCE(NULLIF(btrim(so.ship_address), ''),
             NULLIF(concat_ws(', ', NULLIF(so.shipping_address_line1, ''), NULLIF(so.shipping_address_line2, ''),
                              NULLIF(so.shipping_address_city, ''), NULLIF(so.shipping_address_state, ''),
                              NULLIF(so.shipping_address_postal_code, ''), NULLIF(so.shipping_address_country, '')), ''),
             so.customer_address) AS delivery_address
"""


class TripError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def _lock_orders(db, warehouse_id, ids):
    # Lock in a consistent order across competing multi-stop trips.
    rows = db.execute(text(f"""
        SELECT so.so_id, so.so_number, NULLIF(btrim(so.customer_id), '') AS freight_customer_code, {DESTINATION}
        FROM sales_orders so
        WHERE so.warehouse_id=:wid AND so.so_id = ANY(:ids) AND {ELIGIBLE}
        ORDER BY so.so_id FOR UPDATE OF so
    """), {"wid": warehouse_id, "ids": ids}).mappings().all()
    if len(rows) != len(ids):
        raise TripError("ineligible_order")
    return {row["so_id"]: row for row in rows}


def _require_active_warehouse(db, data):
    if not db.execute(text("""
        SELECT 1 FROM warehouses WHERE warehouse_id=:warehouse_id AND is_active FOR SHARE
    """), data).scalar():
        raise TripError("inactive_warehouse")


def _require_unassigned_orders(db, ids):
    # Separate statement after waiting for the SO lock sees the winner's commit.
    if db.execute(text("SELECT 1 FROM delivery_stops WHERE so_id=ANY(:ids) LIMIT 1"), {"ids": ids}).scalar():
        raise TripError("order_already_assigned")


def save_order_load_plan(db, so_id, data):
    _require_active_warehouse(db, data)
    _lock_orders(db, data["warehouse_id"], [so_id])
    _require_unassigned_orders(db, [so_id])
    plan = save_plan(db, so_id, data)
    if plan is None:
        raise TripError("load_plan_conflict")
    return plan


def suggest_load(db, data):
    rows = db.execute(text(f"""
        SELECT so.so_id, so.so_number, p.area_key, {PLAN_COLUMNS}
        FROM delivery_order_load_plans p JOIN sales_orders so USING (so_id)
        JOIN warehouses w USING (warehouse_id)
        WHERE w.is_active AND so.warehouse_id=:warehouse_id AND {ELIGIBLE}
          AND p.delivery_on=:delivery_on AND p.weight_kg<=:max_weight_kg AND p.volume_m3<=:max_volume_m3
          AND NOT EXISTS (SELECT 1 FROM delivery_stops s WHERE s.so_id=so.so_id)
        ORDER BY p.area_key, p.window_start, p.window_end, so.so_id LIMIT 250
    """), data).mappings()
    return pick_suggestion(rows, data)


def _create(db, data, username):
    _require_active_warehouse(db, data)
    ids = [s["so_id"] for s in data["stops"]]
    orders = _lock_orders(db, data["warehouse_id"], ids)
    _require_unassigned_orders(db, ids)
    confirmation = data.get("consolidation")
    if confirmation and not matches_confirmation(db, data["stops"], confirmation):
        raise TripError("consolidation_conflict")
    trip = db.execute(text("""
        INSERT INTO delivery_trips (warehouse_id, carrier_name, vehicle_plate, created_by,
                                    declared_receivable_vnd, declared_payable_vnd)
        VALUES (:warehouse_id, :carrier_name, :vehicle_plate, :username,
                :declared_receivable_vnd, :declared_payable_vnd)
        RETURNING trip_id, trip_number, warehouse_id, status
    """), {**data, "username": username}).mappings().one()
    db.execute(text("""
        INSERT INTO delivery_stops (trip_id, so_id, so_number, delivery_address, planned_packages,
                                    freight_customer_code, route_position)
        VALUES (:trip_id, :so_id, :so_number, :delivery_address, :planned_packages,
                :freight_customer_code, :position)
    """), [
        {**orders[s["so_id"]], **s, "trip_id": trip["trip_id"], "position": position}
        for position, s in enumerate(data["stops"], 1)
    ])
    details = {"so_ids": ids}
    if confirmation:
        details["consolidation"] = {
            "delivery_on": confirmation["delivery_on"].isoformat(),
            "max_weight_kg": float(confirmation["max_weight_kg"]),
            "max_volume_m3": float(confirmation["max_volume_m3"]),
            "versions": confirmation["versions"],
        }
    return trip, details


def _deliver(db, trip, stop_id, data, username):
    if trip["status"] != "dispatched":
        raise TripError("trip_not_dispatched")
    args = {**data, "trip": trip["trip_id"], "stop": stop_id, "username": username}
    left = db.execute(text("""
        SELECT planned_packages - delivered_packages FROM delivery_stops
        WHERE trip_id=:trip AND stop_id=:stop FOR UPDATE
    """), args).scalar()
    if left is None:
        raise TripError("stop_not_found", 404)
    qty = data["delivered_packages"]
    if not left or qty > left:
        raise TripError("delivery_exceeds_remaining")
    if qty and not data["pod_reference"]:
        raise TripError("pod_required", 400)
    if qty < left and not data["exception_reason"]:
        raise TripError("exception_reason_required", 400)
    attempt_id = db.execute(text("""
        INSERT INTO delivery_attempts (stop_id, delivered_packages, pod_reference, exception_reason, recorded_by)
        VALUES (:stop, :delivered_packages, :pod_reference, :exception_reason, :username)
        RETURNING attempt_id
    """), args).scalar_one()
    db.execute(text("""
        UPDATE delivery_stops SET delivered_packages=delivered_packages+:delivered_packages
        WHERE stop_id=:stop AND trip_id=:trip
    """), args)
    completed = db.execute(text("""
        UPDATE delivery_trips SET status='delivered' WHERE trip_id=:trip AND NOT EXISTS (
            SELECT 1 FROM delivery_stops WHERE trip_id=:trip AND planned_packages>delivered_packages
        )
    """), args)
    if completed.rowcount:
        db.execute(text("DELETE FROM delivery_trip_location WHERE trip_id=:trip"), args)
    return {"stop_id": stop_id, "attempt_id": attempt_id, "delivered_packages": qty}


def freight_discount_policy(db):
    value = db.execute(text("SELECT value FROM app_settings WHERE key=:key"),
                       {"key": FREIGHT_DISCOUNT_SETTING}).scalar()
    return int(value) if value is not None else 0


def _settle(db, trip, data, username):
    if trip["status"] != "delivered":
        raise TripError("trip_not_delivered")
    snapshot = None
    rate_card_id = data.get("rate_card_id")
    if rate_card_id is not None:
        quote = next((row for row in rate_quotes(db, trip["trip_id"]) if row["rate_card_id"] == rate_card_id), None)
        if not quote:
            raise TripError("rate_card_changed")
        surcharge = data.get("include_redelivery", False)
        if surcharge and not quote["can_add_redelivery"]:
            raise TripError("redelivery_surcharge_unavailable", 400)
        if data["declared_receivable_vnd"] is not None:
            raise TripError("automatic_declaration_required", 400)
        receivable = quote["base_receivable_vnd"] + surcharge * quote["redelivery_receivable_vnd"]
        payable = quote["base_payable_vnd"] + surcharge * quote["redelivery_payable_vnd"]
        if (data["final_receivable_vnd"], data["final_payable_vnd"]) != (receivable, payable):
            if not data["settlement_reason"]:
                raise TripError("settlement_reason_required", 400)
        elif not data["settlement_reason"]:
            data["settlement_reason"] = "Customer rate card with approved redelivery" if surcharge else "Customer rate card"
        if trip["declared_receivable_vnd"] is None:
            data["declared_receivable_vnd"] = quote["base_receivable_vnd"]
            data["declared_payable_vnd"] = quote["base_payable_vnd"]
        snapshot = {**quote, "redelivery_applied": surcharge, "quoted_receivable_vnd": receivable,
                    "quoted_payable_vnd": payable}
    if trip["declared_receivable_vnd"] is None:
        if data["declared_receivable_vnd"] is None:
            raise TripError("declaration_required", 400)
    else:
        if data["declared_receivable_vnd"] is not None:
            raise TripError("declaration_already_recorded")
        data["declared_receivable_vnd"] = trip["declared_receivable_vnd"]
        data["declared_payable_vnd"] = trip["declared_payable_vnd"]
    if (data["declared_receivable_vnd"] != data["final_receivable_vnd"]
            or data["declared_payable_vnd"] != data["final_payable_vnd"]) and not data["settlement_reason"]:
        raise TripError("settlement_reason_required", 400)
    gross = data["final_receivable_vnd"]
    rate = data["discount_bps"]
    if rate is None:
        rate = freight_discount_policy(db)
    discount = discount_vnd(gross, rate)
    if discount and not data["settlement_reason"]:
        data["settlement_reason"] = "Freight discount"
    db.execute(text("""
        UPDATE delivery_trips SET status='settled', settled_at=clock_timestamp(), settled_by=:username,
            declared_receivable_vnd=:declared_receivable_vnd, declared_payable_vnd=:declared_payable_vnd,
            final_receivable_vnd=:final_receivable_vnd, final_payable_vnd=:final_payable_vnd,
            settlement_reason=:settlement_reason, gross_receivable_vnd=:gross,
            freight_discount_bps=:rate, freight_discount_vnd=:discount, freight_rate_snapshot=CAST(:snapshot AS JSONB)
        WHERE trip_id=:trip
    """), {**data, "final_receivable_vnd": gross - discount, "gross": gross,
           "rate": rate, "discount": discount, "username": username, "trip": trip["trip_id"],
           "snapshot": json.dumps(snapshot) if snapshot is not None else None})
    return {"rate_card_id": rate_card_id} if rate_card_id is not None else {}


def _reorder(db, trip, data):
    if trip["status"] != "draft":
        raise TripError("trip_not_draft")
    args = {"trip": trip["trip_id"]}
    current = db.execute(text("""
        SELECT stop_id FROM delivery_stops WHERE trip_id=:trip ORDER BY route_position NULLS LAST, stop_id
    """), args).scalars().all()
    if current != data["previous_order"]:
        raise TripError("route_order_conflict")
    ordered = data["stop_order"]
    if sorted(current) != sorted(ordered):
        raise TripError("invalid_stop_order", 400)
    db.execute(text("""
        UPDATE delivery_stops AS s SET route_position=p.position
        FROM unnest(CAST(:ordered AS INT[])) WITH ORDINALITY AS p(stop_id, position)
        WHERE s.trip_id=:trip AND s.stop_id=p.stop_id
    """), {**args, "ordered": ordered})
    return {"stop_order": ordered}


def apply_action(db, user, action, data, trip_id=None, stop_id=None):
    """Authorize the warehouse before calling. Replays are scoped to actor, endpoint and payload."""
    username = user["username"]
    key = data.get("request_id")
    if key:
        encoded = json.dumps([user["user_id"], action, trip_id, stop_id, data], sort_keys=True, default=str)
        fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 102))"), {"key": key})
        saved = db.execute(text("""
            SELECT fingerprint, result FROM delivery_trip_requests WHERE request_id=:key
        """), {"key": key}).first()
        if saved:
            if saved.fingerprint != fingerprint:
                raise TripError("request_conflict")
            return saved.result

    details = {}
    if action == "create":
        trip, details = _create(db, data, username)
        trip_id = trip["trip_id"]
    else:
        trip = db.execute(text("""
            SELECT trip_id, trip_number, warehouse_id, status, declared_receivable_vnd, declared_payable_vnd
            FROM delivery_trips WHERE trip_id=:trip FOR UPDATE
        """), {"trip": trip_id}).mappings().one()
        if action == "dispatch":
            if trip["status"] != "draft":
                raise TripError("trip_not_draft")
            ids = db.execute(text("SELECT so_id FROM delivery_stops WHERE trip_id=:trip"),
                             {"trip": trip_id}).scalars().all()
            if not ids:
                raise TripError("empty_trip")
            _lock_orders(db, trip["warehouse_id"], ids)
            db.execute(text("""
                UPDATE delivery_trips SET status='dispatched', dispatched_by=:username,
                    dispatched_at=clock_timestamp() WHERE trip_id=:trip
            """), {"trip": trip_id, "username": username})
        elif action == "reorder":
            details = _reorder(db, trip, data)
        elif action == "deliver":
            details = _deliver(db, trip, stop_id, data, username)
        elif action == "settle":
            details = _settle(db, trip, data, username)
        else:
            raise ValueError("Invalid action")

    status = db.execute(text("SELECT status FROM delivery_trips WHERE trip_id=:trip"),
                        {"trip": trip_id}).scalar_one()
    result = {"trip_id": trip_id, "trip_number": trip["trip_number"], "status": status}
    # Never copy prices, reasons or addresses into general-purpose audit endpoints.
    write_audit_log(db, "DELIVERY_TRIP_" + action.upper(), "DELIVERY_TRIP", trip_id, username,
                    trip["warehouse_id"], {**details, "status": status, "request_id": key})
    if key:
        db.execute(text("""
            INSERT INTO delivery_trip_requests (request_id, fingerprint, trip_id, result)
            VALUES (:key, :hash, :trip, CAST(:result AS JSONB))
        """), {"key": key, "hash": fingerprint, "trip": trip_id, "result": json.dumps(result)})
    return result
