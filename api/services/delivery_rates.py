"""Customer rate versions and integer VND estimates for a completed trip."""
from sqlalchemy import text


MAX_VND = 2**53 - 1


def rate_quotes(db, trip_id):
    rows = db.execute(text("""
        WITH basis AS (
            SELECT min(s.freight_customer_code) AS customer_code,
                   sum(s.delivered_packages) AS packages,
                   bool_or(EXISTS (
                       SELECT 1 FROM delivery_attempts a
                       WHERE a.stop_id=s.stop_id AND a.delivered_packages>0 AND a.pod_reference IS NOT NULL
                         AND EXISTS (SELECT 1 FROM delivery_attempts older
                                     WHERE older.stop_id=s.stop_id AND older.attempt_id<a.attempt_id)
                   )) AS redelivery_eligible
            FROM delivery_stops s WHERE s.trip_id=:trip
            HAVING count(*)=count(s.freight_customer_code) AND count(DISTINCT s.freight_customer_code)=1
        ), versions AS (
            SELECT DISTINCT ON (r.route_code) r.rate_card_id, r.rate_card_code, r.customer_code,
                   r.route_code, r.effective_from, r.effective_to,
                   r.package_receivable_vnd, r.package_payable_vnd, r.redelivery_receivable_vnd,
                   r.redelivery_payable_vnd, b.packages, b.redelivery_eligible,
                   timezone('Asia/Ho_Chi_Minh', t.dispatched_at)::date AS dispatch_date
            FROM basis b CROSS JOIN delivery_trips t
            JOIN delivery_rate_cards r ON r.warehouse_id=t.warehouse_id
                                      AND lower(r.carrier_name)=lower(t.carrier_name)
            WHERE t.trip_id=:trip AND r.customer_code=b.customer_code
              AND r.effective_from<=timezone('Asia/Ho_Chi_Minh', t.dispatched_at)::date
            ORDER BY r.route_code, r.effective_from DESC
        )
        SELECT * FROM versions WHERE effective_to IS NULL OR effective_to>=dispatch_date ORDER BY route_code
    """), {"trip": trip_id}).mappings()
    quotes = []
    for row in rows:
        packages = row["packages"]
        receivable = packages * row["package_receivable_vnd"]
        payable = packages * row["package_payable_vnd"]
        if max(receivable, payable) > MAX_VND:
            continue
        surcharge = row["redelivery_eligible"] and (
            row["redelivery_receivable_vnd"] > 0 or row["redelivery_payable_vnd"] > 0
        ) and max(receivable + row["redelivery_receivable_vnd"], payable + row["redelivery_payable_vnd"]) <= MAX_VND
        quotes.append({
            **row, "dispatch_date": row["dispatch_date"].isoformat(), "effective_from": row["effective_from"].isoformat(),
            "effective_to": row["effective_to"].isoformat() if row["effective_to"] else None,
            "base_receivable_vnd": receivable, "base_payable_vnd": payable, "can_add_redelivery": surcharge,
        })
    return quotes
