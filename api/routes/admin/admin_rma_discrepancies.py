"""Warehouse staff report RMA discrepancies for independent review."""

from typing import Literal
from uuid import UUID

from flask import g, jsonify, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from constants import ORDER_TYPE_RETURN, OVERRIDE_RMA_RESOLVE
from middleware.auth_middleware import has_override, require_admin_or_page_permission, require_auth, warehouse_scope_clause
from middleware.db import with_db
from routes.admin import admin_bp
from services.audit_service import write_audit_log
from services.sales_order_service import rma_receipt_status

PREFIX = "/sales-orders/<int:so_id>/rma-discrepancies"
DECISIONS = {"short": "close_short", "over": "return_extra", "damaged": "keep_quarantined"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]+$")


class Report(Input):
    request_id: UUID
    so_line_id: int = Field(strict=True, gt=0, le=2**31 - 1)
    kind: Literal["short", "over", "damaged"]
    quantity: int = Field(strict=True, gt=0, le=1000000)


class Decision(Input):
    decision: Literal["close_short", "return_extra", "keep_quarantined", "dismiss"]


def _order(so_id, *, lock=False):
    scope, params = warehouse_scope_clause("warehouse_id")
    suffix = " FOR UPDATE" if lock else ""
    return g.db.execute(text(f"""
        SELECT warehouse_id, status FROM sales_orders
        WHERE so_id=:so_id AND order_type=:kind AND voided_at IS NULL
          AND status IN ('OPEN','PARTIALLY_RECEIVED','RECEIVED','CLOSED') {scope}{suffix}
    """), {**params, "so_id": so_id, "kind": ORDER_TYPE_RETURN}).mappings().first()


def _actor():
    return g.db.execute(text("SELECT external_id FROM users WHERE user_id=:id"),
                        {"id": g.current_user["user_id"]}).scalar_one()


def _line(so_id, line_id):
    return g.db.execute(text("""
        SELECT quantity_ordered - quantity_received - rma_short_closed_qty AS remaining
        FROM sales_order_lines WHERE so_id=:so AND so_line_id=:line FOR UPDATE
    """), {"so": so_id, "line": line_id}).scalar()


@admin_bp.get(PREFIX)
@require_auth
@require_admin_or_page_permission("sales-orders")
@with_db
def rma_discrepancies(so_id):
    if not _order(so_id):
        return jsonify(error="rma_not_found"), 404
    actor = _actor()
    can_review = has_override(OVERRIDE_RMA_RESOLVE)
    rows = g.db.execute(text("""
        SELECT d.discrepancy_id,d.so_line_id,d.kind,d.quantity,d.note,d.reported_name,d.created_at,
               d.decision,d.decision_note,d.reviewed_name,d.reported_by,i.sku
        FROM rma_discrepancies d JOIN sales_order_lines l USING (so_line_id)
        JOIN items i USING (item_id)
        WHERE d.so_id=:so ORDER BY d.discrepancy_id DESC
    """), {"so": so_id}).mappings()
    return jsonify(discrepancies=[
        {**{key: value for key, value in row.items() if key != "reported_by"},
         "created_at": row["created_at"].isoformat(),
         "can_review": can_review and actor != row["reported_by"] and row["decision"] is None,
         "approve_as": DECISIONS[row["kind"]]}
        for row in rows
    ])


@admin_bp.post(PREFIX)
@require_auth
@require_admin_or_page_permission("sales-orders")
@with_db
def report_rma_discrepancy(so_id):
    try:
        form = Report.model_validate(request.get_json(silent=True))
    except ValidationError:
        return jsonify(error="invalid_rma_discrepancy"), 400
    order = _order(so_id, lock=True)
    if not order:
        return jsonify(error="rma_not_found"), 404
    actor = _actor()
    data = {**form.model_dump(), "so": so_id, "actor": actor, "username": g.current_user["username"]}
    existing = g.db.execute(text("""
        SELECT discrepancy_id,so_line_id,kind,quantity,note,reported_by
        FROM rma_discrepancies WHERE so_id=:so AND request_id=:request_id
    """), data).mappings().first()
    if existing:
        if existing["reported_by"] != actor or any(existing[key] != data[key] for key in ("so_line_id","kind","quantity","note")):
            return jsonify(error="rma_discrepancy_conflict"), 409
        return jsonify(discrepancy_id=existing["discrepancy_id"])
    remaining = _line(so_id, form.so_line_id)
    if remaining is None:
        return jsonify(error="rma_line_not_found"), 404
    if form.kind == "short" and form.quantity > remaining:
        return jsonify(error="rma_discrepancy_quantity"), 409
    if form.kind == "damaged":
        available = g.db.execute(text("""
            SELECT coalesce((SELECT sum(quantity_received) FROM item_receipts
                WHERE so_id=:so AND so_line_id=:so_line_id AND rma_disposition='quarantine'),0)
                 - coalesce((SELECT sum(quantity) FROM rma_discrepancies WHERE so_id=:so AND so_line_id=:so_line_id
                    AND kind='damaged' AND decision IS DISTINCT FROM 'dismiss'),0)
        """), data).scalar_one()
        if form.quantity > available:
            return jsonify(error="rma_discrepancy_quantity"), 409
    discrepancy = g.db.execute(text("""
        INSERT INTO rma_discrepancies (so_id,so_line_id,request_id,kind,quantity,note,reported_by,reported_name)
        VALUES (:so,:so_line_id,:request_id,:kind,:quantity,:note,:actor,:username) RETURNING discrepancy_id
    """), data).scalar_one()
    write_audit_log(g.db, "RMA_DISCREPANCY_REPORTED", "SO", so_id, data["username"], order["warehouse_id"],
                    {"discrepancy_id": discrepancy, "kind": form.kind, "quantity": form.quantity})
    g.db.commit()
    return jsonify(discrepancy_id=discrepancy), 201


@admin_bp.post(PREFIX + "/<int:discrepancy_id>/review")
@require_auth
@require_admin_or_page_permission("sales-orders")
@with_db
def review_rma_discrepancy(so_id, discrepancy_id):
    if not has_override(OVERRIDE_RMA_RESOLVE):
        return jsonify(error="rma_review_forbidden"), 403
    try:
        form = Decision.model_validate(request.get_json(silent=True))
    except ValidationError:
        return jsonify(error="invalid_rma_discrepancy"), 400
    order = _order(so_id, lock=True)
    if not order:
        return jsonify(error="rma_not_found"), 404
    params = {"so": so_id, "id": discrepancy_id}
    row = g.db.execute(text("SELECT * FROM rma_discrepancies WHERE so_id=:so AND discrepancy_id=:id"),
                       params).mappings().first()
    if not row:
        return jsonify(error="rma_discrepancy_not_found"), 404
    actor = _actor()
    if row["reported_by"] == actor:
        return jsonify(error="rma_self_review"), 403
    if row["decision"] is not None:
        if row["reviewed_by"] == actor and (row["decision"], row["decision_note"]) == (form.decision, form.note):
            return jsonify(decision=form.decision)
        return jsonify(error="rma_discrepancy_conflict"), 409
    if form.decision not in (DECISIONS[row["kind"]], "dismiss"):
        return jsonify(error="invalid_rma_discrepancy"), 400
    if form.decision == "close_short":
        remaining = _line(so_id, row["so_line_id"])
        if remaining is None or row["quantity"] > remaining:
            return jsonify(error="rma_discrepancy_quantity"), 409
        g.db.execute(text("""
            UPDATE sales_order_lines SET rma_short_closed_qty=rma_short_closed_qty+:qty WHERE so_line_id=:line
        """), {"qty": row["quantity"], "line": row["so_line_id"]})
        g.db.execute(text("UPDATE sales_orders SET status=:status WHERE so_id=:so"),
                     {"status": rma_receipt_status(g.db, so_id), "so": so_id})
    username = g.current_user["username"]
    g.db.execute(text("""
        UPDATE rma_discrepancies SET decision=:decision,decision_note=:note,reviewed_by=:actor,
            reviewed_name=:username,reviewed_at=now() WHERE discrepancy_id=:id
    """), {**params, **form.model_dump(), "actor": actor, "username": username})
    write_audit_log(g.db, "RMA_DISCREPANCY_REVIEWED", "SO", so_id, username, order["warehouse_id"],
                    {"discrepancy_id": discrepancy_id, "decision": form.decision})
    g.db.commit()
    return jsonify(decision=form.decision)
