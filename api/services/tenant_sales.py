"""Read the VND goods ledger for a closed Vietnam calendar month."""
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP
import re

from sqlalchemy import text

SALES_PATH = "/api/tenant-billing/sales"
VIETNAM_TIME = timezone(timedelta(hours=7))


def month_bounds(period, today):
    if not isinstance(period, str) or not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[0-2])", period):
        raise ValueError("invalid_sales_period")
    start = date.fromisoformat(period + "-01")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    if end > today:
        raise ValueError("sales_period_not_closed")
    return [datetime.combine(day, datetime.min.time(), VIETNAM_TIME) for day in (start, end)]


def monthly_sales(connection, period, today):
    start, end = month_bounds(period, today)
    result = connection.execute(text("""
        WITH posted AS (
            SELECT CASE
                WHEN sales_currency = 'VND' AND order_type = 'sale'
                     AND goods_subtotal >= COALESCE(sales_discount_amount, 0)
                    THEN goods_subtotal - COALESCE(sales_discount_amount, 0)
                WHEN sales_currency = 'VND' AND order_type = 'refund' AND goods_subtotal <= 0
                     AND COALESCE(sales_discount_amount, 0) = 0
                    THEN goods_subtotal
                ELSE NULL
            END AS goods
            FROM sales_orders
            WHERE order_type IN ('sale', 'refund')
              AND status IN ('SHIPPED', 'REFUNDED')
              AND voided_at IS NULL
              AND shipped_at >= :start AND shipped_at < :end
        )
        SELECT count(*) AS records, count(*) FILTER (WHERE goods IS NULL) AS excluded,
               COALESCE(sum(goods), 0) AS net_sales
        FROM posted
    """), {"start": start, "end": end}).mappings().one()
    net_sales = int(result["net_sales"].to_integral_value(rounding=ROUND_HALF_UP))
    if abs(net_sales) > 2**53 - 1:
        raise ValueError("sales_amount_out_of_range")
    return {"period": period, "records": result["records"], "excluded": result["excluded"],
            "net_sales_vnd": net_sales if not result["excluded"] else None}
