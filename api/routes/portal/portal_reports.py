"""Customer inventory movement and stock age reports."""

from datetime import date

from flask import g, jsonify
from sqlalchemy import text

from constants import CUSTOMER_FEATURE_REPORTS
from middleware.auth_middleware import customer_scope_clause, require_customer_auth, require_customer_feature
from middleware.db import with_db
from routes.portal import paging, portal_bp


def _report(query, params, order):
    page, size, offset = paging()
    total = g.db.execute(text(f"SELECT COUNT(*) FROM ({query}) AS report"), params).scalar_one()
    rows = g.db.execute(
        text(f"SELECT * FROM ({query}) AS report ORDER BY {order} LIMIT :limit OFFSET :offset"),
        {**params, "limit": size, "offset": offset},
    ).mappings()
    return jsonify(page=page, page_size=size, total=total, rows=[
        {key: value.isoformat() if isinstance(value, date) else value
         for key, value in row.items() if key != "sort_id"}
        for row in rows
    ])


@portal_bp.get("/reports/movements")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_REPORTS)
@with_db
def movements():
    item_scope, params = customer_scope_clause("i.owner_customer_id")
    po_scope, _ = customer_scope_clause("po.owner_customer_id")
    so_scope, _ = customer_scope_clause("so.customer_ref")
    return_scope, _ = customer_scope_clause("COALESCE(so.customer_ref, parent.customer_ref)")
    return _report(f"""
        SELECT r.receipt_id AS sort_id, r.received_at AS occurred_at,
               CASE WHEN r.so_id IS NULL THEN 'RECEIPT' ELSE 'RETURN' END AS kind,
               i.sku, i.item_name, w.warehouse_code,
               COALESCE(po.po_number, so.so_number) AS reference, r.quantity_received AS quantity
        FROM item_receipts r
        JOIN items i USING (item_id)
        JOIN warehouses w ON w.warehouse_id = r.warehouse_id
        LEFT JOIN purchase_orders po ON po.po_id = r.po_id
        LEFT JOIN sales_orders so ON so.so_id = r.so_id
        LEFT JOIN sales_orders parent ON parent.so_id = so.parent_so_id
        WHERE r.received_at IS NOT NULL {item_scope}
          AND ((po.po_id IS NOT NULL {po_scope}) OR (so.so_id IS NOT NULL {return_scope}))
        UNION ALL
        SELECT sl.so_line_id, so.shipped_at, 'SHIPMENT',
               i.sku, i.item_name, w.warehouse_code, so.so_number, sl.quantity_shipped
        FROM sales_order_lines sl
        JOIN items i USING (item_id)
        JOIN sales_orders so USING (so_id)
        JOIN warehouses w ON w.warehouse_id = so.warehouse_id
        WHERE sl.quantity_shipped > 0 AND so.shipped_at IS NOT NULL {item_scope} {so_scope}
    """, params, "occurred_at DESC, kind, sort_id DESC")


@portal_bp.get("/reports/aging")
@require_customer_auth
@require_customer_feature(CUSTOMER_FEATURE_REPORTS)
@with_db
def aging():
    item_scope, params = customer_scope_clause("i.owner_customer_id")
    po_scope, _ = customer_scope_clause("po.owner_customer_id")
    return_scope, _ = customer_scope_clause("COALESCE(so.customer_ref, parent.customer_ref)")
    return _report(f"""
        WITH first_receipt AS (
            SELECT r.pallet_id, r.item_id, min(r.received_at)::date AS first_received
            FROM item_receipts r
            JOIN items i USING (item_id)
            LEFT JOIN purchase_orders po ON po.po_id = r.po_id
            LEFT JOIN sales_orders so ON so.so_id = r.so_id
            LEFT JOIN sales_orders parent ON parent.so_id = so.parent_so_id
            WHERE r.pallet_id IS NOT NULL {item_scope}
              AND ((po.po_id IS NOT NULL {po_scope}) OR (so.so_id IS NOT NULL {return_scope}))
            GROUP BY r.pallet_id, r.item_id
        )
        SELECT i.sku, i.item_name, w.warehouse_code, inv.lot_number,
               r.first_received,
               CURRENT_DATE - r.first_received AS age_days,
               SUM(inv.quantity_on_hand) AS quantity
        FROM inventory inv
        JOIN items i USING (item_id)
        JOIN warehouses w ON w.warehouse_id = inv.warehouse_id
        LEFT JOIN first_receipt r ON r.pallet_id = inv.pallet_id AND r.item_id = inv.item_id
        WHERE inv.quantity_on_hand > 0 {item_scope}
        GROUP BY i.sku, i.item_name, w.warehouse_code, inv.lot_number, r.first_received
    """, params, "age_days DESC NULLS LAST, sku, warehouse_code, lot_number NULLS FIRST")
