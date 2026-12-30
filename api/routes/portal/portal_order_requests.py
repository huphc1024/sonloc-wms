"""Customer order requests pending warehouse review."""

import json
from uuid import UUID

from flask import g, jsonify, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from constants import CUSTOMER_FEATURE_ORDERS
from middleware.auth_middleware import customer_scope_clause, require_customer_auth, require_customer_feature
from middleware.db import with_db
from routes.portal import paging, portal_bp


class RequestLine(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sku: str = Field(min_length=1, max_length=100)
    quantity: int = Field(strict=True, gt=0, le=1000000)


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    submission_id: UUID
    warehouse_id: int = Field(strict=True, gt=0, le=2**31 - 1)
    ship_address: str = Field(min_length=1, max_length=500)
    memo: str = Field(default="", max_length=1000)
    lines: list[RequestLine] = Field(min_length=1, max_length=50)


CUSTOMER_WAREHOUSES = """
    SELECT w.warehouse_id, w.warehouse_code, w.warehouse_name
    FROM warehouses w
    WHERE w.is_active AND (
        EXISTS (SELECT 1 FROM inventory inv JOIN items i USING (item_id)
                WHERE inv.warehouse_id=w.warehouse_id AND i.owner_customer_id=:_cscope)
        OR EXISTS (SELECT 1 FROM purchase_orders p
                   WHERE p.warehouse_id=w.warehouse_id AND p.owner_customer_id=:_cscope)
        OR EXISTS (SELECT 1 FROM sales_orders s
                   WHERE s.warehouse_id=w.warehouse_id AND s.customer_ref=:_cscope)
    )
"""


@portal_bp.get("/order-requests/warehouses")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_ORDERS)
@with_db
def request_warehouses():
    _, params = customer_scope_clause("i.owner_customer_id")
    rows = g.db.execute(text(CUSTOMER_WAREHOUSES + " ORDER BY w.warehouse_code"), params).mappings()
    return jsonify(warehouses=[dict(row) for row in rows])


@portal_bp.get("/order-requests")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_ORDERS)
@with_db
def order_requests():
    scope, params = customer_scope_clause("r.customer_id")
    page, size, offset = paging()
    rows = g.db.execute(text(f"""
        SELECT r.request_id, r.status, r.created_at, r.review_note, w.warehouse_code, so.so_number
        FROM portal_order_requests r
        JOIN warehouses w USING (warehouse_id)
        LEFT JOIN sales_orders so USING (so_id)
        WHERE TRUE {scope}
        ORDER BY r.request_id DESC LIMIT :size OFFSET :offset
    """), {**params, "size": size, "offset": offset}).mappings()
    total = g.db.execute(text(f"SELECT count(*) FROM portal_order_requests r WHERE TRUE {scope}"), params).scalar_one()
    return jsonify(page=page, page_size=size, total=total, requests=[
        {**row, "created_at": row["created_at"].isoformat()} for row in rows
    ])


@portal_bp.post("/order-requests")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_ORDERS)
@with_db
def submit_order_request():
    try:
        form = OrderRequest.model_validate(request.get_json(silent=True))
    except ValidationError:
        return jsonify(error="invalid_order_request"), 400
    skus = [line.sku for line in form.lines]
    if len(skus) != len(set(skus)) or any("\x00" in value for value in [form.ship_address, form.memo, *skus]):
        return jsonify(error="invalid_order_request"), 400

    scope, params = customer_scope_clause("i.owner_customer_id")
    if not g.db.execute(text(CUSTOMER_WAREHOUSES + " AND w.warehouse_id=:warehouse"),
                        {**params, "warehouse": form.warehouse_id}).first():
        return jsonify(error="order_request_warehouse_unavailable"), 400

    items = dict(g.db.execute(text(f"""
        SELECT i.sku, i.item_id FROM items i WHERE i.is_active AND i.sku=ANY(:skus) {scope}
    """), {**params, "skus": skus}).tuples().all())
    if len(items) != len(skus):
        return jsonify(error="order_request_unknown_sku"), 400
    lines = [{**line.model_dump(), "item_id": items[line.sku]} for line in form.lines]
    values = {**form.model_dump(exclude={"lines"}), **params, "lines": json.dumps(lines),
              "actor": g.current_customer["customer_user_id"]}
    created = g.db.execute(text("""
        INSERT INTO portal_order_requests
            (customer_id, requested_by, submission_id, warehouse_id, ship_address, memo, lines)
        VALUES (:_cscope, :actor, :submission_id, :warehouse_id, :ship_address, :memo, CAST(:lines AS JSONB))
        ON CONFLICT (customer_id, submission_id) DO NOTHING
        RETURNING request_id, status
    """), values).mappings().first()
    if created:
        g.db.commit()
        return jsonify(dict(created)), 201
    existing = g.db.execute(text("""
        SELECT request_id, status, warehouse_id, ship_address, memo, lines
        FROM portal_order_requests WHERE customer_id=:_cscope AND submission_id=:submission_id
    """), values).mappings().one()
    if (existing["warehouse_id"], existing["ship_address"], existing["memo"], existing["lines"]) != (
        form.warehouse_id, form.ship_address, form.memo, lines
    ):
        return jsonify(error="order_request_conflict"), 409
    return jsonify(request_id=existing["request_id"], status=existing["status"])
