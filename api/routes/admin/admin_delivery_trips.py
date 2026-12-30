"""Tenant pilot for delivery trips, package attempts and final freight figures."""
import csv
from datetime import date, datetime, time, timedelta
from functools import wraps
import io
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from flask import current_app, g, jsonify, request, Response
from pydantic import Field, ValidationError
from sqlalchemy import text

from constants import ROLE_ADMIN
from middleware.auth_middleware import check_warehouse_access, require_auth, warehouse_scope_clause
from middleware.db import with_db
from routes.admin import admin_bp
from schemas.delivery_trips import CreateTrip, Delivery, Input, LoadPlan, LoadSuggestion, Positive, RateCard, Settlement, StopOrder
from services.audit_service import write_audit_log
from services.delivery_consolidation import read_plans, serialize_plan
from services.delivery_rates import rate_quotes
from services.route_preview import route_preview_response
from services.delivery_trips import (
    DESTINATION, ELIGIBLE, TripError, apply_action, freight_discount_policy, save_order_load_plan, suggest_load,
)


PREFIX = "/delivery-trips"
PUBLIC = """t.trip_id, t.trip_number, t.warehouse_id, w.warehouse_code,
            t.carrier_name, t.vehicle_plate, t.status, t.created_at"""
FREIGHT = """t.declared_receivable_vnd, t.declared_payable_vnd, t.final_receivable_vnd,
             t.final_payable_vnd, t.settlement_reason, t.settled_at, t.settled_by,
             t.gross_receivable_vnd, t.freight_discount_bps, t.freight_discount_vnd"""
TOTALS = """(SELECT sum(planned_packages) FROM delivery_stops WHERE trip_id=t.trip_id) AS planned_packages,
            (SELECT sum(delivered_packages) FROM delivery_stops WHERE trip_id=t.trip_id) AS delivered_packages"""


def _enabled():
    return current_app.config.get("WMS_DELIVERY_TRIPS_ENABLED", False)


def _can_write():
    return current_app.config.get("WMS_DELIVERY_TRIP_WRITES", True)


def _can(page):
    return g.current_user["role"] == ROLE_ADMIN or page in (g.current_user["allowed_pages"] or [])


@admin_bp.get(PREFIX + "/access")
@require_auth
def delivery_access():
    allowed = _enabled() and _can("delivery-trips")
    access = {"allowed": allowed, "can_settle": allowed and _can("billing")}
    if allowed and not _can_write():
        access["can_create"] = False
    return jsonify(access)


def _business(*, billing=False):
    def decorator(view):
        @wraps(view)
        @require_auth
        @with_db
        def wrapper(*args, **kwargs):
            if not _enabled():
                return jsonify(error="not_found"), 404
            if not _can("delivery-trips") or (billing and not _can("billing")):
                return jsonify(error="Permission denied"), 403
            writing = request.method in ("POST", "PUT")
            if writing and not _can_write():
                return jsonify(error="feature_not_in_plan"), 403
            try:
                result = view(*args, **kwargs)
            except TripError as exc:
                return jsonify(error=str(exc)), exc.status
            except ValidationError:
                return jsonify(error="validation_error"), 400
            if writing:
                g.db.commit()
            response = current_app.make_response(result)
            response.headers["Cache-Control"] = "no-store"
            return response
        return wrapper
    return decorator


def _scope(warehouse_id):
    if not check_warehouse_access(warehouse_id)[0]:
        raise TripError("Access denied for this warehouse", 403)


def _trip_scope(trip_id, *, read=False):
    sql = "SELECT warehouse_id FROM delivery_trips WHERE trip_id=:trip"
    if read:
        sql += " FOR SHARE"  # Writers lock the same trip before changing its stops.
    warehouse = g.db.execute(text(sql), {"trip": trip_id}).scalar()
    if warehouse is None:
        raise TripError("trip_not_found", 404)
    _scope(warehouse)


def _body(schema):
    return schema.model_validate(request.get_json(silent=True)).model_dump()


class Driver(Input):
    driver_user_id: Positive | None


class Position(Input):
    sharing_id: UUID
    action: Literal["start", "update", "stop"]
    latitude: float | None = Field(default=None, strict=True, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, strict=True, ge=-180, le=180, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, strict=True, ge=0, allow_inf_nan=False)


@admin_bp.get(PREFIX + "/<int:trip_id>/drivers")
@_business()
def available_drivers(trip_id):
    _trip_scope(trip_id)
    rows = g.db.execute(text("""
        SELECT u.user_id, u.full_name FROM users u
        JOIN delivery_trips t ON t.trip_id=:trip
        WHERE u.is_active AND (u.role='ADMIN' OR t.warehouse_id=ANY(u.warehouse_ids))
        ORDER BY u.full_name, u.user_id
    """), {"trip": trip_id}).mappings()
    return jsonify(drivers=[dict(row) for row in rows])


@admin_bp.post(PREFIX + "/<int:trip_id>/driver")
@_business()
def assign_driver(trip_id):
    _trip_scope(trip_id)
    data = _body(Driver)
    trip = g.db.execute(text("""
        SELECT warehouse_id, status FROM delivery_trips WHERE trip_id=:trip FOR UPDATE
    """), {"trip": trip_id}).mappings().one()
    if trip["status"] != "draft":
        raise TripError("trip_not_draft")
    driver = data["driver_user_id"]
    if driver is not None and not g.db.execute(text("""
        SELECT 1 FROM users WHERE user_id=:driver AND is_active
        AND (role='ADMIN' OR :warehouse=ANY(warehouse_ids))
    """), {"driver": driver, "warehouse": trip["warehouse_id"]}).scalar():
        raise TripError("driver_unavailable", 400)
    g.db.execute(text("UPDATE delivery_trips SET driver_user_id=:driver WHERE trip_id=:trip"),
                 {"driver": driver, "trip": trip_id})
    write_audit_log(g.db, "DELIVERY_TRIP_DRIVER", "DELIVERY_TRIP", trip_id, g.current_user["username"],
                    trip["warehouse_id"], {"driver_user_id": driver})
    return jsonify(driver_user_id=driver)


@admin_bp.get(PREFIX + "/my-gps")
@require_auth
@with_db
def driver_trips():
    if not _enabled():
        return jsonify(error="not_found"), 404
    scope, params = warehouse_scope_clause("warehouse_id")
    rows = g.db.execute(text(f"""
        SELECT trip_id, trip_number FROM delivery_trips
        WHERE driver_user_id=:driver AND status='dispatched' {scope}
        ORDER BY trip_id DESC
    """), {**params, "driver": g.current_user["user_id"]}).mappings()
    return jsonify(trips=[dict(row) for row in rows]), 200, {"Cache-Control": "no-store"}


@admin_bp.post(PREFIX + "/my-gps/<int:trip_id>")
@require_auth
@with_db
def driver_position(trip_id):
    if not _enabled() or not _can_write():
        return jsonify(error="not_found"), 404
    try:
        data = _body(Position)
    except ValidationError:
        return jsonify(error="validation_error"), 400
    scope, params = warehouse_scope_clause("warehouse_id")
    trip = g.db.execute(text(f"""
        SELECT trip_id FROM delivery_trips WHERE trip_id=:trip AND driver_user_id=:driver
        AND status='dispatched' {scope} FOR UPDATE
    """), {**params, "trip": trip_id, "driver": g.current_user["user_id"]}).scalar()
    if trip is None:
        return jsonify(error="trip_not_found"), 404
    values = {**data, "trip": trip_id}
    action = data["action"]
    if action == "start":
        g.db.execute(text("""
            INSERT INTO delivery_trip_location (trip_id, sharing_id) VALUES (:trip,:sharing_id)
            ON CONFLICT (trip_id) DO UPDATE SET sharing_id=EXCLUDED.sharing_id,
                latitude=NULL, longitude=NULL, accuracy_m=NULL, updated_at=NULL
            WHERE delivery_trip_location.sharing_id<>EXCLUDED.sharing_id
        """), values)
    elif action == "stop":
        g.db.execute(text("DELETE FROM delivery_trip_location WHERE trip_id=:trip AND sharing_id=:sharing_id"), values)
    else:
        if data["latitude"] is None or data["longitude"] is None:
            return jsonify(error="validation_error"), 400
        updated = g.db.execute(text("""
            UPDATE delivery_trip_location SET latitude=:latitude, longitude=:longitude,
                accuracy_m=:accuracy_m, updated_at=clock_timestamp()
            WHERE trip_id=:trip AND sharing_id=:sharing_id
        """), values)
        if updated.rowcount == 0:
            return jsonify(error="sharing_ended"), 409
    g.db.commit()
    return jsonify(ok=True), 200, {"Cache-Control": "no-store"}


@admin_bp.get(PREFIX + "/<int:trip_id>/location")
@_business()
def delivery_location(trip_id):
    _trip_scope(trip_id)
    position = g.db.execute(text("""
        SELECT p.latitude, p.longitude, p.accuracy_m, p.updated_at
        FROM delivery_trip_location p JOIN delivery_trips t USING (trip_id)
        WHERE p.trip_id=:trip AND t.status='dispatched' AND t.driver_user_id IS NOT NULL
          AND p.updated_at>clock_timestamp()-INTERVAL '2 minutes'
    """), {"trip": trip_id}).mappings().first()
    return jsonify(position=_serialize(position) if position else None)


@admin_bp.post(PREFIX + "/warehouses/<int:warehouse_id>/route-preview")
@_business()
def trip_route_preview(warehouse_id):
    _scope(warehouse_id)
    return route_preview_response()


def _search():
    q = request.args.get("q", "").strip()
    if "\x00" in q:
        raise TripError("invalid_search", 400)
    return "%" + q + "%"


@admin_bp.get(PREFIX + "/warehouses")
@_business()
def trip_warehouses():
    scope, args = warehouse_scope_clause()
    rows = g.db.execute(text(f"""
        SELECT warehouse_id, warehouse_code, warehouse_name FROM warehouses
        WHERE is_active {scope} ORDER BY warehouse_code
    """), args).mappings()
    return jsonify(warehouses=[dict(row) for row in rows])


@admin_bp.get(PREFIX + "/eligible-orders")
@_business()
def trip_orders():
    warehouse = request.args.get("warehouse_id", type=int)
    if not warehouse or not 0 < warehouse <= 2**31 - 1:
        raise TripError("warehouse_required", 400)
    _scope(warehouse)
    rows = g.db.execute(text(f"""
        SELECT so.so_id, so.so_number, so.customer_name, {DESTINATION}
        FROM sales_orders so JOIN warehouses w USING (warehouse_id)
        WHERE w.is_active AND so.warehouse_id=:wid AND {ELIGIBLE}
          AND (so.so_number ILIKE :q OR so.customer_name ILIKE :q)
          AND NOT EXISTS (SELECT 1 FROM delivery_stops s WHERE s.so_id=so.so_id)
        ORDER BY so.shipped_at DESC NULLS LAST, so.so_id DESC LIMIT 50
    """), {"wid": warehouse, "q": _search()}).mappings()
    orders = [dict(row) for row in rows]
    if orders:
        plans = {plan["so_id"]: serialize_plan(plan) for plan in read_plans(g.db, [row["so_id"] for row in orders])}
        for row in orders:
            if row["so_id"] in plans:
                row["load_plan"] = plans[row["so_id"]]
    return jsonify(orders=orders)


@admin_bp.put(PREFIX + "/eligible-orders/<int:so_id>/load-plan")
@_business()
def update_order_load_plan(so_id):
    if not 0 < so_id <= 2**31 - 1:
        raise TripError("invalid_order", 400)
    data = _body(LoadPlan)
    _scope(data["warehouse_id"])
    return jsonify(load_plan=serialize_plan(save_order_load_plan(g.db, so_id, data)))


@admin_bp.post(PREFIX + "/consolidation-suggestion")
@_business()
def consolidation_suggestion():
    data = _body(LoadSuggestion)
    _scope(data["warehouse_id"])
    return jsonify(suggestion=suggest_load(g.db, data))


def _serialize(row):
    return {key: val.isoformat() if isinstance(val, date) else val for key, val in row.items()}


@admin_bp.get(PREFIX + "/rate-cards")
@_business(billing=True)
def list_delivery_rate_cards():
    warehouse = request.args.get("warehouse_id", type=int)
    if not warehouse or not 0 < warehouse <= 2**31 - 1:
        raise TripError("warehouse_required", 400)
    _scope(warehouse)
    rows = g.db.execute(text("""
        SELECT * FROM delivery_rate_cards WHERE warehouse_id=:warehouse
        ORDER BY effective_from DESC, rate_card_id DESC
    """), {"warehouse": warehouse}).mappings()
    return jsonify(rate_cards=[_serialize(row) for row in rows])


@admin_bp.post(PREFIX + "/rate-cards")
@_business(billing=True)
def publish_delivery_rate_card():
    data = _body(RateCard)
    _scope(data["warehouse_id"])
    if not g.db.execute(text("""
        SELECT 1 FROM warehouses WHERE warehouse_id=:warehouse_id AND is_active FOR SHARE
    """), data).scalar():
        raise TripError("inactive_warehouse")
    card_id = g.db.execute(text("""
        INSERT INTO delivery_rate_cards (
            rate_card_code, warehouse_id, customer_code, carrier_name, route_code, effective_from, effective_to,
            package_receivable_vnd, package_payable_vnd, redelivery_receivable_vnd, redelivery_payable_vnd, created_by
        ) VALUES (
            :rate_card_code, :warehouse_id, :customer_code, :carrier_name, upper(:route_code), :effective_from, :effective_to,
            :package_receivable_vnd, :package_payable_vnd, :redelivery_receivable_vnd, :redelivery_payable_vnd, :username
        ) ON CONFLICT (warehouse_id, customer_code, lower(carrier_name), route_code, effective_from)
          DO NOTHING RETURNING rate_card_id
    """), {**data, "username": g.current_user["username"]}).scalar_one_or_none()
    if card_id is None:
        raise TripError("rate_card_version_exists")
    return jsonify(rate_card_id=card_id), 201


@admin_bp.get(PREFIX, strict_slashes=False)
@_business()
def list_delivery_trips():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)
    status = request.args.get("status") or None
    if not 1 <= page <= 2**31 - 1 or not 1 <= per_page <= 100 or status not in (
        None, "draft", "dispatched", "delivered", "settled"
    ):
        raise TripError("invalid_filter", 400)
    scope, args = warehouse_scope_clause("t.warehouse_id")
    args.update(q=_search(), status=status, size=per_page, offset=(page - 1) * per_page)
    source = f"""
        FROM delivery_trips t JOIN warehouses w USING (warehouse_id)
        WHERE (:status IS NULL OR t.status=:status) {scope}
          AND (t.trip_number ILIKE :q OR t.carrier_name ILIKE :q OR t.vehicle_plate ILIKE :q
               OR EXISTS (SELECT 1 FROM delivery_stops s WHERE s.trip_id=t.trip_id AND s.so_number ILIKE :q))
    """
    total = g.db.execute(text("SELECT count(*) " + source), args).scalar_one()
    rows = g.db.execute(text(f"""
        SELECT {PUBLIC}, {TOTALS} {source} ORDER BY t.trip_id DESC LIMIT :size OFFSET :offset
    """), args).mappings()
    return jsonify(trips=[_serialize(row) for row in rows], total=total, page=page, per_page=per_page)


@admin_bp.get(PREFIX + "/<int:trip_id>")
@_business()
def delivery_detail(trip_id):
    _trip_scope(trip_id, read=True)
    billing = _can("billing")
    prices = ", " + FREIGHT + ", t.freight_rate_snapshot" if billing else ""
    args = {"trip": trip_id}
    trip = g.db.execute(text(f"""
        SELECT {PUBLIC}, {TOTALS}, t.driver_user_id,
               (SELECT full_name FROM users WHERE user_id=t.driver_user_id) AS driver_name
               {prices} FROM delivery_trips t JOIN warehouses w USING (warehouse_id)
        WHERE t.trip_id=:trip
    """), args).mappings().one()
    stops = g.db.execute(text("""
        SELECT s.stop_id, s.so_id, s.so_number, s.delivery_address, s.planned_packages, s.delivered_packages,
            COALESCE((SELECT jsonb_agg(jsonb_build_object(
                    'delivered_packages', a.delivered_packages, 'pod_reference', a.pod_reference,
                    'exception_reason', a.exception_reason, 'created_at', a.created_at,
                    'recorded_by', a.recorded_by) ORDER BY a.attempt_id)
                FROM delivery_attempts a WHERE a.stop_id=s.stop_id), '[]'::jsonb) AS attempts
        FROM delivery_stops s WHERE s.trip_id=:trip ORDER BY s.route_position NULLS LAST, s.stop_id
    """), args).mappings()
    can_settle = _can_write() and billing and trip["status"] == "delivered"
    return jsonify(trip=_serialize(trip), stops=[dict(row) for row in stops],
                   **({"discount_policy_bps": freight_discount_policy(g.db)} if billing else {}),
                   **({"rate_quotes": rate_quotes(g.db, trip_id)} if can_settle else {}),
                   can_dispatch=_can_write() and trip["status"] == "draft",
                   can_record_delivery=_can_write() and trip["status"] == "dispatched",
                   can_settle=can_settle)


@admin_bp.post(PREFIX, strict_slashes=False)
@_business()
def create_delivery_trip():
    data = _body(CreateTrip)
    if data["consolidation"] is None:
        del data["consolidation"]
    _scope(data["warehouse_id"])
    if data["declared_receivable_vnd"] is not None and not _can("billing"):
        raise TripError("Permission denied", 403)
    return jsonify(apply_action(g.db, g.current_user, "create", data)), 201


@admin_bp.post(PREFIX + "/<int:trip_id>/dispatch")
@_business()
def dispatch_delivery_trip(trip_id):
    _trip_scope(trip_id)
    return jsonify(apply_action(g.db, g.current_user, "dispatch", _body(Input), trip_id))


@admin_bp.post(PREFIX + "/<int:trip_id>/stop-order")
@_business()
def update_delivery_stop_order(trip_id):
    _trip_scope(trip_id)
    return jsonify(apply_action(g.db, g.current_user, "reorder", _body(StopOrder), trip_id))


@admin_bp.post(PREFIX + "/<int:trip_id>/stops/<int:stop_id>/deliveries")
@_business()
def record_delivery(trip_id, stop_id):
    _trip_scope(trip_id)
    return jsonify(apply_action(g.db, g.current_user, "deliver", _body(Delivery), trip_id, stop_id))


@admin_bp.post(PREFIX + "/<int:trip_id>/settle")
@_business(billing=True)
def settle_delivery_trip(trip_id):
    _trip_scope(trip_id)
    data = _body(Settlement)
    if data["rate_card_id"] is None:
        # Preserve request fingerprints produced before rate cards were introduced.
        del data["rate_card_id"], data["include_redelivery"]
    return jsonify(apply_action(g.db, g.current_user, "settle", data, trip_id))


def _csv_value(value):
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or
                                   value.lstrip(" \t\n\r\v\f\ufeff").lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


@admin_bp.get(PREFIX + "/settlements.csv")
@_business(billing=True)
def export_trip_settlements():
    zone = ZoneInfo("Asia/Ho_Chi_Minh")
    scope, args = warehouse_scope_clause("t.warehouse_id")
    try:
        for key in ("from", "to"):
            raw = request.args.get("date_" + key)
            if raw:
                day = date.fromisoformat(raw) + timedelta(days=int(key == "to"))
                args[key] = datetime.combine(day, time.min, zone)
        if "from" in args and "to" in args and args["from"] >= args["to"]:
            raise ValueError
    except (ValueError, OverflowError):
        raise TripError("invalid_date_range", 400)
    if "from" in args:
        scope += " AND t.settled_at >= :from"
    if "to" in args:
        scope += " AND t.settled_at < :to"
    rows = g.db.execute(text(f"""
        SELECT t.trip_number, w.warehouse_code, t.carrier_name, t.vehicle_plate, {FREIGHT},
               t.freight_rate_snapshot->>'rate_card_code' AS rate_card_code,
               t.freight_rate_snapshot->>'route_code' AS route_code
        FROM delivery_trips t JOIN warehouses w USING (warehouse_id)
        WHERE t.status='settled' {scope} ORDER BY t.settled_at, t.trip_id
    """), args)
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(rows.keys())
    for row in rows:
        writer.writerow(v.astimezone(zone).isoformat() if isinstance(v, datetime) else _csv_value(v) for v in row)
    return Response("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=settlements.csv"})
