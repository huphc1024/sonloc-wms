"""Customer-scoped, read-only Portal orders."""

from flask import g, jsonify
from sqlalchemy import text

from constants import CUSTOMER_FEATURE_ORDERS
from middleware.auth_middleware import (
    customer_scope_clause,
    require_customer_auth,
    require_customer_feature,
)
from middleware.db import with_db
from routes.portal import paging, portal_bp


@portal_bp.route("/orders")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_ORDERS)
@with_db
def orders():
    scope, params = customer_scope_clause("so.customer_ref")
    page, size, offset = paging()

    rows = g.db.execute(
        text(f"""
            SELECT so.so_number,
                   so.status,
                   so.order_date,
                   so.ship_by_date,
                   so.ship_method,
                   so.order_origin,
                   w.warehouse_code,
                   COUNT(sol.so_line_id)                  AS line_count,
                   COALESCE(SUM(sol.quantity_ordered), 0) AS qty_ordered,
                   COALESCE(SUM(sol.quantity_shipped), 0) AS qty_shipped
            FROM sales_orders so
            JOIN warehouses w ON w.warehouse_id = so.warehouse_id
            LEFT JOIN sales_order_lines sol ON sol.so_id = so.so_id
            WHERE 1 = 1
              {scope}
            GROUP BY so.so_id, so.so_number, so.status, so.order_date,
                     so.ship_by_date, so.ship_method, so.order_origin,
                     w.warehouse_code
            ORDER BY so.order_date DESC NULLS LAST, so.so_number DESC
            LIMIT :limit OFFSET :offset
        """),
        {**params, "limit": size, "offset": offset},
    ).fetchall()

    total = g.db.execute(
        text(f"SELECT COUNT(*) FROM sales_orders so WHERE 1 = 1 {scope}"),
        params,
    ).fetchone()[0]

    return jsonify({
        "page": page,
        "page_size": size,
        "total": total,
        "orders": [{
            "so_number": r.so_number,
            "status": r.status,
            "order_date": r.order_date.isoformat() if r.order_date else None,
            "ship_by_date": r.ship_by_date.isoformat() if r.ship_by_date else None,
            "ship_method": r.ship_method,
            "order_origin": r.order_origin,
            "warehouse_code": r.warehouse_code,
            "line_count": int(r.line_count),
            "quantity_ordered": int(r.qty_ordered),
            "quantity_shipped": int(r.qty_shipped),
        } for r in rows],
    })


@portal_bp.route("/orders/<so_number>")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_ORDERS)
@with_db
def order_detail(so_number):
    """404 covers both "no such order" and "another customer's order".

    The scope clause is part of the WHERE, so the two cases produce the
    same empty result and therefore the same response. Checking ownership
    after a successful fetch would instead answer "that order exists but
    is not yours", turning the endpoint into an existence oracle over
    other customers' order numbers.
    """
    scope, params = customer_scope_clause("so.customer_ref")
    params["so_number"] = so_number

    header = g.db.execute(
        text(f"""
            SELECT so.so_id, so.so_number, so.status, so.order_date,
                   so.ship_by_date, so.ship_method, so.ship_address,
                   so.memo, so.order_origin, w.warehouse_code,
                   so.goods_subtotal, so.sales_discount_percent, so.sales_discount_amount, so.sales_currency, so.order_total
            FROM sales_orders so
            JOIN warehouses w ON w.warehouse_id = so.warehouse_id
            WHERE so.so_number = :so_number
              {scope}
        """),
        params,
    ).fetchone()
    if not header:
        return jsonify({"error": "Order not found"}), 404

    pricing = None
    if header.goods_subtotal is not None:
        pricing = {
            "goods_subtotal": str(header.goods_subtotal),
            "discount_percent": str(header.sales_discount_percent),
            "discount_amount": str(header.sales_discount_amount),
            "goods_total": str(header.order_total),
            "currency": header.sales_currency,
        }

    lines = g.db.execute(
        text("""
            SELECT i.sku, i.item_name, sol.line_number, sol.quantity_ordered,
                   sol.quantity_picked, sol.quantity_shipped, sol.status
            FROM sales_order_lines sol
            JOIN items i ON i.item_id = sol.item_id
            WHERE sol.so_id = :so_id
            ORDER BY sol.line_number
        """),
        {"so_id": header.so_id},
    ).fetchall()

    return jsonify({
        "so_number": header.so_number,
        "status": header.status,
        "order_date": header.order_date.isoformat() if header.order_date else None,
        "ship_by_date": header.ship_by_date.isoformat() if header.ship_by_date else None,
        "ship_method": header.ship_method,
        "ship_address": header.ship_address,
        "memo": header.memo,
        "order_origin": header.order_origin,
        "warehouse_code": header.warehouse_code,
        "pricing": pricing,
        "lines": [{
            "line_number": r.line_number,
            "sku": r.sku,
            "item_name": r.item_name,
            "quantity_ordered": r.quantity_ordered,
            "quantity_picked": r.quantity_picked,
            "quantity_shipped": r.quantity_shipped,
            "status": r.status,
        } for r in lines],
    })


@portal_bp.route("/orders", methods=["POST"])
@require_customer_auth
def deny_order_creation():
    return jsonify({"error": "Portal orders are read-only"}), 403
