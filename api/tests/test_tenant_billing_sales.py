import uuid

from sqlalchemy import text

from services.tenant_sales import monthly_sales, month_bounds
from datetime import date

import pytest


def add_record(db, *, stamp, goods=None, discount=None, currency="VND", status="SHIPPED",
               order_type="sale", parent=None):
    return db.execute(text("""
        INSERT INTO sales_orders (so_number, external_id, warehouse_id, status, shipped_at, order_type,
                                  parent_so_id, goods_subtotal, sales_discount_amount, sales_currency,
                                  order_total, customer_shipping_paid)
        VALUES (:number,:uid,1,:status,CAST(:stamp AS timestamptz),:kind,:parent,:goods,:discount,:currency,
                999000,18000)
        RETURNING so_id
    """), {"number": str(uuid.uuid4()), "uid": uuid.uuid4(), "status": status, "stamp": stamp,
           "kind": order_type, "parent": parent, "goods": goods, "discount": discount, "currency": currency}).scalar_one()


def test_vietnam_month_billed_goods_discounts_and_refunds(_db_transaction):
    db = _db_transaction
    original = add_record(db, stamp="2026-10-31T17:00:00Z", goods=340000000,
                          discount=20000000, status="REFUNDED")
    add_record(db, stamp="2026-11-30T16:59:59Z", goods=-40000000, order_type="refund", parent=original)
    add_record(db, stamp="2026-11-10T13:00:00Z", goods=10000000, status="OPEN")
    add_record(db, stamp="2026-11-11T13:00:00Z", goods=20000000, status="CANCELLED")
    add_record(db, stamp="2026-11-12T13:00:00Z", order_type="return", parent=original)
    add_record(db, stamp="2026-10-31T16:59:59Z", goods=777)
    add_record(db, stamp="2026-11-30T17:00:00Z", goods=888)
    assert monthly_sales(db, "2026-11", date(2026, 12, 1)) == {
        "period": "2026-11", "net_sales_vnd": 280000000, "records": 2, "excluded": 0,
    }


def test_missing_or_foreign_currency_never_returns_partial_billing_amount(_db_transaction):
    db = _db_transaction
    add_record(db, stamp="2026-11-07T07:00:00Z", goods=400, currency="USD")
    add_record(db, stamp="2026-11-08T07:00:00Z", order_type="refund")
    add_record(db, stamp="2026-11-21T07:00:00Z", goods=250)
    result = monthly_sales(db, "2026-11", date(2026, 12, 1))
    assert result == {"period": "2026-11", "net_sales_vnd": None, "records": 3, "excluded": 2}
    for period in ("2026-12", "2026-1", "../demo", None):
        with pytest.raises(ValueError):
            month_bounds(period, date(2026, 12, 1))
