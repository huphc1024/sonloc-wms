"""Daily storage billing Celery task.

Generates STORAGE_DAY billing_events for pallets in STORED status with
a customer_id. Duplicate prevention mirrors the admin manual trigger
(``POST /api/admin/billing/run_storage_billing``): one event per pallet
per service_date.
"""

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from jobs import celery_app

logger = logging.getLogger(__name__)

_COVERED_STORAGE = """
      EXISTS (
        SELECT 1 FROM billing_rentals r
        JOIN customer_contracts cc ON cc.contract_id=r.contract_id
        WHERE r.kind='space' AND r.includes_storage AND cc.customer_id=p.customer_id
          AND r.warehouse_id=p.warehouse_id AND (r.zone_id IS NULL OR r.zone_id=b.zone_id)
          AND r.starts_on <= CAST(:service_date AS date)
          AND COALESCE(LEAST(r.ends_on, r.returned_on), 'infinity'::date) > CAST(:service_date AS date)
      )
"""

_STORAGE_BILLING_SQL = text(f"""
    SELECT p.pallet_id, p.customer_id, p.warehouse_id
    FROM pallets p
    LEFT JOIN bins b ON b.bin_id=p.bin_id
    WHERE p.status = 'STORED' AND p.customer_id IS NOT NULL
      AND NOT {_COVERED_STORAGE}
      AND NOT EXISTS (
        SELECT 1 FROM billing_events be
        WHERE be.event_type = 'STORAGE_DAY'
          AND be.reference_table = 'PALLET'
          AND be.reference_id = p.pallet_id
          AND be.service_date = CAST(:service_date AS date)
      )
""")


def storage_today():
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def pallet_storage_covered(session, pallet_id, customer_id):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('billing_storage_coverage'))"))
    return session.execute(text(f"""
        SELECT {_COVERED_STORAGE} FROM pallets p LEFT JOIN bins b ON b.bin_id=p.bin_id
        WHERE p.pallet_id=:pallet_id AND p.customer_id=:customer_id
    """), {"pallet_id": pallet_id, "customer_id": customer_id, "service_date": storage_today()}).scalar()


def _run_storage_billing(session, service_date: str) -> int:
    from services.billing_service import _find_rate_card

    day = date.fromisoformat(service_date)
    today = storage_today()
    if day > today:
        raise ValueError("storage_date_in_future")
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('billing_storage_coverage'))"))
    if day < today and session.execute(text("""
        SELECT 1 FROM billing_rentals
        WHERE includes_storage AND starts_on <= :day
          AND COALESCE(LEAST(ends_on, returned_on), 'infinity'::date) > :day LIMIT 1
    """), {"day": day}).scalar():
        raise ValueError("storage_coverage_requires_daily_record")
    rows = session.execute(
        _STORAGE_BILLING_SQL, {"service_date": service_date},
    ).fetchall()
    created = 0
    for r in rows:
        rate = _find_rate_card(
            session, r.customer_id, "STORAGE",
            as_of=service_date, warehouse_id=r.warehouse_id, unit="PALLET_DAY",
        )
        unit_price = float(rate.unit_price) if rate else 0
        result = session.execute(
            text("""
                INSERT INTO billing_events (
                    customer_id, warehouse_id, event_type, reference_table,
                    reference_id, quantity, unit_price, amount, rate_card_id,
                    service_date, created_at
                ) VALUES (
                    :cid, :wid, 'STORAGE_DAY', 'PALLET', :rid, 1, :price,
                    :price, :rate_id, CAST(:service_date AS date), NOW()
                )
                ON CONFLICT (event_type, reference_table, reference_id, service_date)
                    WHERE reference_table IS NOT NULL AND reference_id IS NOT NULL
                DO NOTHING
            """),
            {
                "cid": r.customer_id,
                "wid": r.warehouse_id,
                "rid": r.pallet_id,
                "price": unit_price,
                "rate_id": rate.rate_card_id if rate else None,
                "service_date": service_date,
            },
        )
        created += result.rowcount
    return created


@celery_app.task(bind=True)
def daily_storage_billing(self, target_date=None) -> dict:
    """Generate STORAGE_DAY billing events for all stored pallets with customers."""
    if target_date is None:
        target_date = storage_today().isoformat()

    import models.database as db

    session = db.SessionLocal()
    try:
        created = _run_storage_billing(session, target_date)
        session.commit()
        logger.info(
            "daily_storage_billing created %d event(s) for %s",
            created, target_date,
        )
        return {"created": created, "date": target_date}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
