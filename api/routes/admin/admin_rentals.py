"""Exclusive space and physical pallet rentals with contractual billing."""

import json
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from flask import g, jsonify, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import text

from middleware.auth_middleware import check_warehouse_access, require_admin_or_page_permission, require_auth, warehouse_scope_clause
from middleware.db import with_db
from routes.admin import admin_bp

PREFIX = "/billing/rentals"
LIMIT_VND = 999_999_999_999
LEASE_SQL = """
    SELECT r.*, w.warehouse_code, z.zone_code, p.pallet_code,
           cc.contract_number, cc.customer_id, c.customer_name,
           (SELECT coalesce(sum(CASE tx.kind WHEN 'collect' THEN tx.amount_vnd WHEN 'refund' THEN -tx.amount_vnd END),0)
            FROM billing_rental_transactions tx WHERE tx.rental_id=r.rental_id) AS deposit_balance_vnd
    FROM billing_rentals r
    JOIN warehouses w USING (warehouse_id)
    JOIN customer_contracts cc ON cc.contract_id=r.contract_id
    JOIN customers c ON c.canonical_id=cc.customer_id
    LEFT JOIN zones z ON z.zone_id=r.zone_id
    LEFT JOIN pallets p ON p.pallet_id=r.pallet_id
"""


class RentalTier(BaseModel, extra="forbid"):
    from_day: int = Field(strict=True, ge=2, le=3660)
    unit_price_vnd: int = Field(strict=True, gt=0, le=LIMIT_VND)


class RentalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["space", "pallet"]
    warehouse_id: int = Field(strict=True, gt=0, le=2**31 - 1)
    contract_id: int = Field(strict=True, gt=0, le=2**53 - 1)
    zone_id: int | None = Field(None, strict=True, gt=0, le=2**31 - 1)
    pallet_id: int | None = Field(None, strict=True, gt=0, le=2**53 - 1)
    starts_on: date
    ends_on: date | None = None
    unit: Literal["FIXED_DAY", "M2_DAY", "PALLET_DAY"]
    area_m2: Decimal | None = Field(None, gt=0, max_digits=10, decimal_places=2)
    unit_price_vnd: int = Field(strict=True, gt=0, le=LIMIT_VND)
    includes_storage: bool = Field(False, strict=True)
    pricing_mode: Literal["daily", "monthly", "tiered"] = "daily"
    price_tiers: list[RentalTier] = Field(default_factory=list, max_length=20)
    deposit_due_vnd: int = Field(default=0, strict=True, ge=0, le=LIMIT_VND)

    @model_validator(mode="after")
    def validate_pricing(self):
        days = [tier.from_day for tier in self.price_tiers]
        if ((self.pricing_mode == "tiered") != bool(days) or days != sorted(set(days))
                or (self.pricing_mode == "monthly" and self.area_m2 is not None)):
            raise ValueError("Invalid rental pricing")
        return self


class RentalTransaction(BaseModel, extra="forbid"):
    request_id: UUID
    kind: Literal["collect", "refund", "damage"]
    amount_vnd: int = Field(strict=True, gt=0, le=LIMIT_VND)
    note: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]+$")


class ReturnInput(BaseModel, extra="forbid"):
    returned_on: date


class BillInput(BaseModel, extra="forbid"):
    through: date


def _today():
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def _error(code, status=400):
    return jsonify(error=code), status


def _body(schema):
    return schema.model_validate(request.get_json(silent=True))


def _warehouse_filter(column):
    scope, params = warehouse_scope_clause(column)
    if "warehouse_id" in request.args:
        warehouse_id = request.args.get("warehouse_id", type=int)
        if warehouse_id is None or not 1 <= warehouse_id <= 2**31 - 1:
            raise ValueError
        scope += f" AND {column}=:rental_warehouse"
        params["rental_warehouse"] = warehouse_id
    return scope, params


def _rental(rental_id, lock=False):
    scope, params = warehouse_scope_clause("r.warehouse_id")
    lock_clause = " FOR UPDATE OF r" if lock else ""
    return g.db.execute(text(LEASE_SQL + " WHERE r.rental_id=:id " + scope + lock_clause),
                        {"id": rental_id, **params}).mappings().first()


def _serialize(row, today):
    result = {key: row[key] for key in (
        "rental_id", "kind", "warehouse_id", "warehouse_code", "zone_id", "zone_code", "pallet_id",
        "pallet_code", "contract_id", "contract_number", "customer_name", "unit", "area_m2",
        "unit_price_vnd", "includes_storage",
        "pricing_mode", "price_tiers", "deposit_due_vnd",
    )}
    for field in ("starts_on", "ends_on", "returned_on"):
        result[field] = row[field].isoformat() if row[field] is not None else None
    if row["returned_on"] == row["starts_on"]:
        status = "CANCELLED"
    elif row["returned_on"] is not None and row["returned_on"] <= today:
        status = "RETURNED"
    elif row["starts_on"] > today:
        status = "SCHEDULED"
    elif row["ends_on"] is not None and row["ends_on"] <= today:
        status = "ENDED"
    else:
        status = "ACTIVE"
    return {**result, "status": status, "deposit_balance_vnd": int(row["deposit_balance_vnd"])}


@admin_bp.get(PREFIX + "/options")
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def rental_options():
    try:
        scope, params = _warehouse_filter("w.warehouse_id")
    except ValueError:
        return _error("validation_error")
    warehouses = g.db.execute(text("""
        SELECT w.warehouse_id, w.warehouse_code, w.warehouse_name
        FROM warehouses w WHERE w.is_active
    """ + scope + " ORDER BY w.warehouse_code"), params).mappings().all()
    warehouse_ids = [row["warehouse_id"] for row in warehouses]
    zones, pallets, contracts = [], [], []
    if warehouse_ids and "warehouse_id" in request.args:
        attached = {"ids": warehouse_ids, "today": _today()}
        zones = g.db.execute(text("""
            SELECT zone_id, zone_code, zone_name FROM zones
            WHERE warehouse_id=ANY(:ids) AND is_active ORDER BY zone_code
        """), attached).mappings().all()
        pallets = g.db.execute(text("""
            SELECT pallet_id, pallet_code FROM pallets
            WHERE warehouse_id=ANY(:ids) ORDER BY pallet_code
        """), attached).mappings().all()
        contracts = g.db.execute(text("""
            SELECT contract_id, contract_number, contract_name FROM customer_contracts
            WHERE (warehouse_id=ANY(:ids) OR warehouse_id IS NULL) AND status='ACTIVE'
              AND currency='VND' AND (end_date IS NULL OR end_date >= :today)
            ORDER BY contract_number
        """), attached).mappings().all()
    return jsonify(warehouses=list(map(dict, warehouses)), zones=list(map(dict, zones)),
                   pallets=list(map(dict, pallets)), contracts=list(map(dict, contracts)))


@admin_bp.get(PREFIX)
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def list_rentals():
    try:
        scope, params = _warehouse_filter("r.warehouse_id")
    except ValueError:
        return _error("validation_error")
    rows = g.db.execute(text(LEASE_SQL + " WHERE TRUE " + scope + " ORDER BY r.rental_id DESC"), params).mappings().all()
    today = _today()
    return jsonify(rentals=[_serialize(row, today) for row in rows])


def _validate_resource(fields, params):
    if fields.kind == "space":
        if fields.pallet_id is not None or fields.unit not in ("FIXED_DAY", "M2_DAY"):
            return False
        if (fields.unit == "M2_DAY") != (fields.area_m2 is not None):
            return False
        return fields.zone_id is None or g.db.execute(text("""
            SELECT 1 FROM zones WHERE zone_id=:zone_id AND warehouse_id=:warehouse_id AND is_active
        """), params).scalar() is not None
    if (fields.pallet_id is None or fields.zone_id is not None or fields.unit != "PALLET_DAY"
            or fields.area_m2 is not None or fields.includes_storage):
        return False
    return g.db.execute(text("""
        SELECT 1 FROM pallets WHERE pallet_id=:pallet_id AND warehouse_id=:warehouse_id FOR UPDATE
    """), params).scalar() is not None


@admin_bp.post(PREFIX)
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def create_rental():
    try:
        fields = _body(RentalInput)
    except ValidationError:
        return _error("validation_error")
    today = _today()
    if (fields.starts_on < today or (fields.ends_on is not None and fields.ends_on <= fields.starts_on)
            or (fields.includes_storage and fields.starts_on == today)):
        return _error("rental_invalid_dates")
    allowed, response = check_warehouse_access(fields.warehouse_id)
    if not allowed:
        return response
    params = fields.model_dump()
    if not g.db.execute(text("""
        SELECT 1 FROM warehouses WHERE warehouse_id=:warehouse_id AND is_active FOR UPDATE
    """), params).scalar():
        return _error("rental_resource_unavailable", 404)
    if not _validate_resource(fields, params):
        return _error("rental_resource_unavailable")
    contract = g.db.execute(text("""
        SELECT start_date, end_date FROM customer_contracts
        WHERE contract_id=:contract_id AND status='ACTIVE' AND currency='VND'
          AND (warehouse_id IS NULL OR warehouse_id=:warehouse_id)
        FOR SHARE
    """), params).mappings().first()
    if (contract is None or fields.starts_on < contract["start_date"]
            or (contract["end_date"] is not None and (
                fields.ends_on is None or fields.ends_on - timedelta(days=1) > contract["end_date"]
            ))):
        return _error("rental_contract_unavailable", 409)
    overlap = g.db.execute(text("""
        SELECT 1 FROM billing_rentals
        WHERE kind=:kind AND (
            (kind='pallet' AND pallet_id=:pallet_id) OR
            (kind='space' AND warehouse_id=:warehouse_id
             AND (zone_id IS NULL OR CAST(:zone_id AS integer) IS NULL OR zone_id=:zone_id))
        )
          AND (LEAST(ends_on, returned_on) IS NULL OR LEAST(ends_on, returned_on) > starts_on)
          AND starts_on < COALESCE(CAST(:ends_on AS date), 'infinity'::date)
          AND :starts_on < COALESCE(LEAST(ends_on, returned_on), 'infinity'::date)
        LIMIT 1
    """), params).scalar()
    if overlap:
        return _error("rental_overlap", 409)

    for rate in [fields.unit_price_vnd, *(tier.unit_price_vnd for tier in fields.price_tiers)]:
        daily = (rate * (fields.area_m2 or Decimal(1))).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        if daily < 1 or daily > LIMIT_VND:
            return _error("rental_amount_out_of_range")
    params["price_tiers"] = json.dumps(params["price_tiers"])
    rental_id = g.db.execute(text("""
        INSERT INTO billing_rentals (kind, warehouse_id, zone_id, pallet_id, contract_id,
            starts_on, ends_on, unit, area_m2, unit_price_vnd, includes_storage, created_by,
            pricing_mode, price_tiers, deposit_due_vnd)
        VALUES (:kind, :warehouse_id, :zone_id, :pallet_id, :contract_id, :starts_on, :ends_on, :unit,
                :area_m2, :unit_price_vnd, :includes_storage, :actor,
                :pricing_mode, CAST(:price_tiers AS JSONB), :deposit_due_vnd)
        RETURNING rental_id
    """), {**params, "actor": g.current_user["username"]}).scalar_one()
    result = _serialize(_rental(rental_id), today)
    g.db.commit()
    return jsonify(rental=result), 201


@admin_bp.post(PREFIX + "/<int:rental_id>/return")
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def return_rental(rental_id):
    try:
        fields = _body(ReturnInput)
    except ValidationError:
        return _error("validation_error")
    row = _rental(rental_id, lock=True)
    if row is None:
        return _error("rental_not_found", 404)
    when = fields.returned_on
    today = _today()
    if row["returned_on"] == when:
        return jsonify(rental=_serialize(row, today))
    cancelling_future_booking = when == row["starts_on"] and when > today
    if (row["returned_on"] is not None or when < row["starts_on"] or (when > today and not cancelling_future_booking)
            or (row["ends_on"] is not None and when > row["ends_on"])):
        return _error("rental_invalid_dates")
    # A covered storage day must not be retroactively reinstated.
    if row["includes_storage"] and when < today:
        return _error("rental_return_conflict", 409)
    if row["includes_storage"]:
        g.db.execute(text("SELECT pg_advisory_xact_lock(hashtext('billing_storage_coverage'))"))
    if g.db.execute(text("""
        SELECT 1 FROM billing_events WHERE rental_id=:id AND reference_table='BILLING_RENTAL'
        AND service_date>=:day LIMIT 1
    """), {"id": rental_id, "day": when}).scalar():
        return _error("rental_return_conflict", 409)
    g.db.execute(text("UPDATE billing_rentals SET returned_on=:day, returned_by=:actor WHERE rental_id=:id"),
                 {"day": when, "id": rental_id, "actor": g.current_user["username"]})
    result = _serialize(_rental(rental_id), today)
    g.db.commit()
    return jsonify(rental=result)


@admin_bp.post(PREFIX + "/<int:rental_id>/bill")
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def bill_rental(rental_id):
    try:
        fields = _body(BillInput)
    except ValidationError:
        return _error("validation_error")
    row = _rental(rental_id, lock=True)
    if row is None:
        return _error("rental_not_found", 404)
    if fields.through >= _today():
        return _error("rental_billing_not_closed")
    bounds = [value - timedelta(days=1) for value in (row["returned_on"], row["ends_on"]) if value is not None]
    through = min([fields.through, *bounds])
    if (through - row["starts_on"]).days > 3659:
        return _error("rental_invalid_dates")
    quantity = row["area_m2"] or Decimal(1)
    result = g.db.execute(text("""
        WITH days AS (
            SELECT day::date AS service_date, extract(day FROM day) AS day_of_month,
                   extract(day FROM date_trunc('month', day) + interval '1 month - 1 day') AS month_days,
                   day::date - CAST(:starts AS date) + 1 AS rental_day
            FROM generate_series(CAST(:starts AS timestamp), CAST(:through AS timestamp), interval '1 day') day
        ), prices AS (
            SELECT service_date,
                   CASE WHEN :mode='monthly' THEN
                       round(CAST(:price AS numeric) * day_of_month / month_days)
                       - round(CAST(:price AS numeric) * (day_of_month-1) / month_days)
                   ELSE coalesce((
                     SELECT unit_price_vnd FROM jsonb_to_recordset(CAST(:tiers AS jsonb))
                         AS tier(from_day integer, unit_price_vnd bigint)
                     WHERE tier.from_day<=rental_day ORDER BY tier.from_day DESC LIMIT 1
                   ), CAST(:price AS numeric)) END AS price
            FROM days
        ), generated AS (
            INSERT INTO billing_events (
                customer_id, warehouse_id, event_type, reference_table, reference_id, service_date,
                quantity, unit_price, amount, rental_id
            )
            SELECT cc.customer_id, :warehouse, :type, 'BILLING_RENTAL', :rental, service_date,
                   :quantity, price, round(:quantity * price), :rental
            FROM customer_contracts cc
            CROSS JOIN prices
            WHERE cc.contract_id=:contract
            ON CONFLICT (event_type, reference_table, reference_id, service_date)
                WHERE reference_table IS NOT NULL AND reference_id IS NOT NULL
            DO NOTHING
            RETURNING amount
        )
        SELECT count(*) AS days, COALESCE(sum(amount),0) AS total FROM generated
    """), {
        "warehouse": row["warehouse_id"], "type": "SPACE_RENTAL_DAY" if row["kind"] == "space" else "PALLET_RENTAL_DAY",
        "rental": rental_id, "quantity": quantity, "price": row["unit_price_vnd"],
        "mode": row["pricing_mode"], "tiers": json.dumps(row["price_tiers"]),
        "starts": row["starts_on"], "through": through, "contract": row["contract_id"],
    }).mappings().one()
    if result["total"] > LIMIT_VND:
        return _error("rental_amount_out_of_range")
    g.db.commit()
    return jsonify(created_days=result["days"], amount_vnd=int(result["total"]))


@admin_bp.get(PREFIX + "/<int:rental_id>/transactions")
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def rental_transactions(rental_id):
    if _rental(rental_id) is None:
        return _error("rental_not_found", 404)
    rows = g.db.execute(text("""
        SELECT kind,amount_vnd,note,created_by,created_at FROM billing_rental_transactions
        WHERE rental_id=:id ORDER BY transaction_id DESC
    """), {"id": rental_id}).mappings()
    return jsonify(transactions=[{**row, "created_at": row["created_at"].isoformat()} for row in rows])


@admin_bp.post(PREFIX + "/<int:rental_id>/transactions")
@require_auth
@require_admin_or_page_permission("billing")
@with_db
def record_rental_transaction(rental_id):
    try:
        fields = _body(RentalTransaction)
    except ValidationError:
        return _error("validation_error")
    note = fields.note.strip()
    if not note:
        return _error("validation_error")
    row = _rental(rental_id, lock=True)
    if row is None:
        return _error("rental_not_found", 404)
    params = {**fields.model_dump(), "note": note, "id": rental_id, "actor": g.current_user["username"]}
    prior = g.db.execute(text("""
        SELECT kind, amount_vnd, note FROM billing_rental_transactions WHERE rental_id=:id AND request_id=:request_id
    """), params).mappings().first()
    if prior is not None:
        if any(prior[key] != params[key] for key in ("kind", "amount_vnd", "note")):
            return _error("rental_transaction_conflict", 409)
        return jsonify(rental=_serialize(row, _today()))
    # Read the ledger in a fresh statement after waiting for the rental lock.
    row = _rental(rental_id)
    balance = row["deposit_balance_vnd"]
    if ((fields.kind == "collect" and (balance + fields.amount_vnd > row["deposit_due_vnd"] or row["returned_on"]))
            or (fields.kind == "refund" and fields.amount_vnd > balance)):
        return _error("rental_deposit_balance", 409)
    today = _today()
    if fields.kind == "damage" and (row["starts_on"] > today or row["returned_on"] == row["starts_on"]):
        return _error("rental_invalid_dates", 409)
    tx = g.db.execute(text("""
        INSERT INTO billing_rental_transactions (rental_id,request_id,kind,amount_vnd,note,created_by)
        VALUES (:id,:request_id,:kind,:amount_vnd,:note,:actor) RETURNING transaction_id
    """), params).scalar_one()
    if fields.kind == "damage":
        g.db.execute(text("""
            INSERT INTO billing_events (customer_id,warehouse_id,event_type,reference_table,reference_id,
                                        service_date,quantity,unit_price,amount,rental_id)
            VALUES (:customer,:warehouse,'RENTAL_DAMAGE','BILLING_RENTAL_TRANSACTION',:tx,
                    :today,1,:amount_vnd,:amount_vnd,:id)
        """), {**params, "tx": tx, "today": today, "customer": row["customer_id"], "warehouse": row["warehouse_id"]})
    result = _serialize(_rental(rental_id), today)
    g.db.commit()
    return jsonify(rental=result), 201
