"""Operator SQLite payment ledger. No provider call is made inside a transaction."""

from contextlib import closing
from datetime import datetime, timezone
import json
import secrets
import time

from services import saas_subscriptions as subscriptions
from services.discounts import discount_vnd
from services.payos_checkout import LinkNotFound, PayOSError, checkout_url
from services.saas_plans import SERVICE_PLANS


class PaymentConflict(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _latest(db, tenant):
    return db.execute(
        "SELECT * FROM renewal_payments WHERE tenant=? ORDER BY id DESC LIMIT 1", (tenant,)
    ).fetchone()


def _policy(db, tenant):
    row = db.execute("SELECT discount_bps FROM renewal_discount_policies WHERE tenant=?", (tenant,)).fetchone()
    return row["discount_bps"] if row else 0


def save_discount_policy(tenant, rate):
    with closing(subscriptions.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM subscriptions WHERE tenant=?", (tenant,)).fetchone():
            return False
        db.execute("""
            INSERT INTO renewal_discount_policies (tenant, discount_bps) VALUES (?, ?)
            ON CONFLICT (tenant) DO UPDATE SET discount_bps=excluded.discount_bps
        """, (tenant, rate))
    return True


def overview(tenant, enabled):
    with closing(subscriptions.connect()) as db:
        row = _latest(db, tenant)
        policy = _policy(db, tenant)
    payment = None
    if row:
        payment = {key: row[key] for key in ("id", "amount_vnd", "next_renewal_date", "status")}
        if row["gross_vnd"] is not None:
            payment.update(gross_vnd=row["gross_vnd"], discount_bps=row["discount_bps"],
                           discount_vnd=row["gross_vnd"] - row["amount_vnd"])
        payment["checkout_url"] = row["checkout_url"] if enabled and row["status"] == "pending" else None
    return {"enabled": enabled, "payment": payment, **({"discount_policy_bps": policy} if policy else {})}


def _reserve(tenant, amount, renewal, revision, operator, rate, use_discount):
    # A short lease covers a process dying between reservation and POST.
    now = int(time.time())
    with closing(subscriptions.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        sub = db.execute("SELECT * FROM subscriptions WHERE tenant=?", (tenant,)).fetchone()
        if not sub or sub["revision"] != revision or sub["service_ended"] or sub["plan_code"] not in SERVICE_PLANS:
            raise PaymentConflict
        row = _latest(db, tenant)
        if row and row["status"] == "pending":
            gross = row["gross_vnd"] if row["gross_vnd"] is not None else row["amount_vnd"]
            if ((gross, row["next_renewal_date"], row["revision"]) != (amount, renewal, revision)
                    or (row["gross_vnd"] is not None) != use_discount
                    or rate is not None and rate != row["discount_bps"]):
                raise PaymentConflict
            if row["link_id"] or (row["create_until"] or 0) > now:
                return None, False
            db.execute("UPDATE renewal_payments SET create_until=? WHERE id=?", (now + 60, row["id"]))
            return row, False
        if renewal <= max(sub["renewal_date"], subscriptions.subscription_today().isoformat()):
            raise ValueError("invalid_renewal_date")
        gross = amount if use_discount else None
        rate = (_policy(db, tenant) if rate is None else rate) if use_discount else None
        if gross is not None:
            amount = gross - discount_vnd(gross, rate)
            if amount <= 0:
                raise ValueError("zero_renewal_payment")
        # Positive, JS-safe, unique across the entire operator ledger. Excludes payOS sample 123.
        while True:
            order = 10**14 + secrets.randbelow(9 * 10**14)
            if not db.execute("SELECT 1 FROM renewal_payments WHERE order_code=?", (order,)).fetchone():
                break
        db.execute("""
            INSERT INTO renewal_payments (tenant, order_code, amount_vnd, next_renewal_date,
                previous_renewal_date, revision, created_by, created_at, create_until, gross_vnd, discount_bps)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (tenant, order, amount, renewal, sub["renewal_date"], revision, operator, _now(), now + 60, gross, rate))
        return _latest(db, tenant), True


def _settle(db, row, now):
    sub = db.execute("SELECT * FROM subscriptions WHERE tenant=?", (row["tenant"],)).fetchone()
    if (not sub or sub["service_ended"] or sub["revision"] != row["revision"]
            or sub["renewal_date"] != row["previous_renewal_date"]):
        return "needs_review"
    before = {key: sub[key] for key in ("renewal_date", "payment_status", "plan_code",
                                        "active_warehouse_limit", "grace_days", "service_ended")}
    after = {**before, "renewal_date": row["next_renewal_date"], "payment_status": "paid",
             "service_ended": bool(sub["service_ended"])}
    db.execute("""
        UPDATE subscriptions SET renewal_date=?, payment_status='paid', revision=revision+1 WHERE tenant=?
    """, (row["next_renewal_date"], row["tenant"]))
    db.execute("""
        INSERT INTO subscription_history (tenant, changed_at, operator, previous, current, note)
        VALUES (?, ?, 'payOS', ?, ?, ?)
    """, (row["tenant"], now, json.dumps(before), json.dumps(after),
          f"payOS #{row['order_code']} · {row['amount_vnd']} VND"))
    return "paid"


def _apply(order, data, *, created=False, webhook_link=None):
    # payOS v2 GET uses id and may omit currency. Never infer currency from a missing field.
    link = data.get("paymentLinkId" if created else "id")
    url = checkout_url(link, data.get("checkoutUrl"))
    if (type(data.get("orderCode")) is not int or data["orderCode"] != order
            or type(data.get("amount")) is not int or ("currency" in data and data["currency"] != "VND")
            or (webhook_link is not None and webhook_link != link)):
        raise PayOSError("order_mismatch")
    state = data.get("status")
    if state not in ("PENDING", "PROCESSING", "UNDERPAID", "PAID", "EXPIRED", "CANCELLED", "FAILED"):
        raise PayOSError("unknown_status")
    with closing(subscriptions.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM renewal_payments WHERE order_code=?", (order,)).fetchone()
        if row["status"] != "pending":
            return
        if ((row["link_id"] and row["link_id"] != link) or row["amount_vnd"] != data["amount"]
                or db.execute("SELECT 1 FROM renewal_payments WHERE link_id=? AND id<>?",
                              (link, row["id"])).fetchone()):
            raise PayOSError("link_or_amount_mismatch")
        status, confirmed, received = "pending", None, None
        currency = "VND" if webhook_link else data.get("currency", row["currency"])
        if not created and state == "PAID":
            if currency != "VND":
                raise PayOSError("currency_unconfirmed")
            received = data.get("amountPaid")
            remaining = data.get("amountRemaining", 0)
            if (type(received) is not int or received != row["amount_vnd"]
                    or type(remaining) is not int or remaining != 0):
                raise PayOSError("payment_amount_mismatch")
            confirmed = _now()
            status = _settle(db, row, confirmed)
        elif not created and state in ("EXPIRED", "CANCELLED"):
            status = state.lower()
        db.execute("""
            UPDATE renewal_payments SET status=?, link_id=?, currency=?, checkout_url=?, last_error=NULL,
                create_until=NULL, confirmed_at=?, amount_paid=? WHERE id=?
        """, (status, link, currency, (row["checkout_url"] or url) if status == "pending" else None,
              confirmed, received, row["id"]))


def _sync(provider, row, *, create=False, retry=False, webhook_link=None):
    order = row["order_code"]
    try:
        if not create:
            try:
                data = provider.lookup(order)
            except LinkNotFound:
                if not retry or row["link_id"]:
                    raise
                # Only a definitive missing link may reattempt the same order.
                create = True
        if create:
            data = provider.create(order, row["amount_vnd"])
        _apply(order, data, created=create, webhook_link=webhook_link)
    except PayOSError as error:
        with closing(subscriptions.connect()) as db, db:
            db.execute("""
                UPDATE renewal_payments SET last_error=?,
                    create_until=CASE WHEN ? THEN NULL ELSE create_until END
                WHERE id=? AND status='pending' AND link_id IS ?
            """, (str(error), create or retry, row["id"], row["link_id"]))
        raise


def start(provider, tenant, amount, renewal, revision, operator, *, rate=None, use_discount=False):
    row, new = _reserve(tenant, amount, renewal, revision, operator, rate, use_discount)
    if row:
        _sync(provider, row, create=new, retry=not new)


def reconcile(provider, tenant):
    with closing(subscriptions.connect()) as db:
        row = _latest(db, tenant)
    if row and row["status"] == "pending":
        _sync(provider, row)


def notify(provider, data):
    order = data.get("orderCode")
    if type(order) is not int or not 10**14 <= order < 10**15:
        return
    with closing(subscriptions.connect()) as db:
        row = db.execute("SELECT * FROM renewal_payments WHERE order_code=?", (order,)).fetchone()
    if not row or row["status"] != "pending":
        return
    link = data.get("paymentLinkId")
    if (not isinstance(link, str) or not link or (row["link_id"] and row["link_id"] != link)
            or data.get("currency") != "VND" or type(data.get("amount")) is not int
            or data["amount"] != row["amount_vnd"]):
        return
    _sync(provider, row, webhook_link=link)
