"""SQLite operator ledger and fake signed payOS transport. No network calls."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
import hmac
import json
import sqlite3
from threading import Barrier, Event
from types import SimpleNamespace
import uuid

import pytest
import requests
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import create_app
from services.auth_service import generate_token
from services.cookie_auth import AUTH_COOKIE_NAME
from services.saas_subscriptions import initialize_subscription_database


ROOT = "/api/admin/subscriptions"
PAY = ROOT + "/alpha/renewal-payment"
CHECK = PAY + "/reconcile"
HOOK = "/api/saas/payments/payos/webhook"
ORDER = {"amount_vnd": 150000, "next_renewal_date": "2027-02-01", "revision": 1}
BACK = "https://admin.example.test/subscriptions"
KEY = "synthetic-checksum"


def envelope(data):
    def encode(value):
        if isinstance(value, list):
            return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return "" if value is None else str(value)

    message = "&".join(f"{k}={encode(v)}" for k, v in sorted(data.items()))
    return {"data": data, "code": "00", "success": True,
            "signature": hmac.digest(KEY.encode(), message.encode(), "sha256").hex()}


class FakePayOS:
    def __init__(self, path):
        self.path = path
        self.posts = []
        self.lookups = []
        self.create_changes = {}
        self.lookup_changes = {}
        self.timeout = False
        self.missing = False
        self.bad_signature = False
        self.barrier = None

    def __call__(self, method, url, *, headers, json, timeout, allow_redirects):
        assert headers == {"x-client-id": "test-client", "x-api-key": "test-api-key"}
        assert not allow_redirects and timeout
        base = "https://api-merchant.payos.vn/v2/payment-requests"
        order = json["orderCode"] if method == "POST" else int(url.split("/")[-1])
        with closing(sqlite3.connect(self.path, timeout=0.5)) as db:
            # Every outbound call must see committed data and be outside the SQLite write lock.
            db.execute("BEGIN IMMEDIATE")
            amount, = db.execute("SELECT amount_vnd FROM renewal_payments WHERE order_code=?", (order,)).fetchone()
        link = f"test-{order}"
        if method == "POST":
            assert url == base
            assert json["returnUrl"] == json["cancelUrl"] == BACK
            msg = f"amount={amount}&cancelUrl={BACK}&description=WMS&orderCode={order}&returnUrl={BACK}"
            assert json["signature"] == hmac.digest(KEY.encode(), msg.encode(), "sha256").hex()
            self.posts.append(order)
            if self.timeout:
                raise requests.Timeout("no sensitive details in ledger")
            data = {"orderCode": order, "currency": "VND", "amount": amount, "status": "PENDING",
                    "paymentLinkId": link, "checkoutUrl": f"https://pay.payos.vn/web/{link}", **self.create_changes}
        else:
            assert method == "GET" and url == f"{base}/{order}"
            self.lookups.append(order)
            if self.barrier:
                self.barrier.wait(timeout=5)
            if self.missing:
                return SimpleNamespace(status_code=404)
            data = {"orderCode": order, "id": link, "amount": amount, "amountPaid": amount,
                    "amountRemaining": 0, "status": "PAID", "createdAt": "2027-01-01T05:00:00Z",
                    "transactions": [{"reference": "Thu tiền", "amount": amount, "extra": None}],
                    "cancellationReason": None, **self.lookup_changes}
        result = envelope(data)
        if self.bad_signature:
            result["signature"] = "0" * 64
        return SimpleNamespace(status_code=200, json=lambda: result)

    def notice(self, **changes):
        order = self.posts[0]
        return envelope({"orderCode": order, "amount": ORDER["amount_vnd"], "paymentLinkId": f"test-{order}",
                         "currency": "VND", "code": "00", "desc": "Thành công", **changes})


@pytest.fixture
def setup(tmp_path, monkeypatch):
    path = tmp_path / "operator.sqlite3"
    initialize_subscription_database(path)
    initialize_subscription_database(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany("""
            INSERT INTO subscriptions (tenant, renewal_date, payment_status, plan_code, revision, grace_days)
            VALUES (?, '2027-01-10', 'pending', 'warehouse', 1, 5)
        """, [("alpha",), ("beta",)])
    operator_id = str(uuid.uuid4())
    staff = create_engine(f"sqlite:///{tmp_path / 'staff.sqlite3'}")
    with staff.begin() as db:
        db.execute(text("""CREATE TABLE users (user_id INTEGER PRIMARY KEY, external_id TEXT, role TEXT,
                     is_active BOOLEAN, warehouse_ids TEXT, password_changed_at TEXT, must_change_password BOOLEAN)"""))
        db.execute(text("INSERT INTO users VALUES (1, :id, 'ADMIN', 1, NULL, NULL, 0)"), {"id": operator_id})
        db.execute(text("INSERT INTO users VALUES (2, 'other', 'ADMIN', 1, NULL, NULL, 0)"))
    monkeypatch.setattr("models.database.SessionLocal", sessionmaker(bind=staff))
    monkeypatch.setattr("services.mapping_loader.boot_load", lambda *args: {})
    monkeypatch.setattr("services.token_cache.start_pg_listen_subscriber", lambda *args: None)
    monkeypatch.setattr("services.token_cache.start_invalidation_subscriber", lambda *args: None)
    monkeypatch.setattr("services.saas_subscriptions.subscription_today", lambda: date(2027, 1, 1))
    for name, value in {
        "WMS_SAAS_DATABASE": str(path), "WMS_SAAS_OPERATOR_IDS": operator_id,
        "WMS_PILOT_MANAGED": "0", "WMS_PAYOS_ENABLED": "1", "WMS_PAYOS_CLIENT_ID": "test-client",
        "WMS_PAYOS_API_KEY": "test-api-key", "WMS_PAYOS_CHECKSUM_KEY": KEY,
        "WMS_PAYOS_RETURN_URL": BACK, "WMS_PAYOS_CANCEL_URL": "",
    }.items():
        monkeypatch.setenv(name, value)
    fake = FakePayOS(path)
    monkeypatch.setattr("requests.request", fake)
    yield fake
    staff.dispose()


def auth(uid=1):
    token = generate_token({"user_id": uid, "username": "operator", "role": "ADMIN", "warehouse_id": None})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api(setup):
    app = create_app()
    app.testing = True
    return app.test_client(), setup


def start(client, path=PAY, **changes):
    return client.post(path, json={**ORDER, **changes}, headers=auth())


def record(client):
    return client.get(ROOT + "?tenant=alpha", headers=auth()).json


def test_disabled_and_unconfigured(setup, monkeypatch):
    monkeypatch.delenv("WMS_PAYOS_ENABLED")
    client = create_app().test_client()
    assert client.get(PAY, headers=auth()).json == {"enabled": False, "payment": None}
    assert start(client).status_code == client.post(HOOK, json={}).status_code == 404
    monkeypatch.setenv("WMS_PAYOS_ENABLED", "1")
    monkeypatch.setenv("WMS_PAYOS_RETURN_URL", "http://local.invalid")
    with pytest.raises(RuntimeError, match="payOS"):
        create_app()
    monkeypatch.delenv("WMS_SAAS_DATABASE")
    client = create_app().test_client()
    assert client.post(HOOK, json={}).status_code == 404
    assert client.get(PAY, headers=auth()).status_code == 403


def test_operator_gate_cookie_csrf_and_validation(api):
    client, fake = api
    for path, method in ((PAY, "GET"), (PAY, "POST"), (CHECK, "POST")):
        assert client.open(path, method=method).status_code == 401
        assert client.open(path, method=method, headers=auth(2)).status_code == 403
    client.set_cookie(AUTH_COOKIE_NAME, auth()["Authorization"].split()[1])
    for path in (PAY, CHECK):
        assert client.post(path, json={}).status_code == 403
    for invalid in ({"amount_vnd": True}, {"amount_vnd": 1.2}, {"amount_vnd": 0}, {"revision": True},
                    {"next_renewal_date": "2027-01-10"}, {"next_renewal_date": "2027-02-31"},
                    {"returnUrl": BACK}, {"tenant": "beta"}):
        assert start(client, **invalid).status_code == 400
    assert start(client, revision=0).status_code == 409
    assert client.post(CHECK, headers=auth(), json={"amount": 1}).status_code == 400
    for sql in ("plan_code=NULL", "plan_code='warehouse', service_ended=1"):
        with closing(sqlite3.connect(fake.path)) as db, db:
            db.execute("UPDATE subscriptions SET " + sql + " WHERE tenant='alpha'")
        assert start(client).status_code == 409
    assert not fake.posts and not fake.lookups


def test_discount_policy_is_tenant_scoped_and_existing_checkout_keeps_snapshot(api):
    client, fake = api
    policy = ROOT + "/alpha/renewal-discount"
    assert client.put(policy, headers=auth(), json={"discount_bps":10001}).status_code == 400
    assert client.put(policy, headers=auth(), json={"discount_bps":500}).status_code == 200
    payment = start(client, amount_vnd=1010, discount_bps=None).json["payment"]
    assert (payment["gross_vnd"], payment["discount_vnd"], payment["amount_vnd"]) == (1010, 51, 959)
    assert client.put(policy, headers=auth(), json={"discount_bps":1000}).status_code == 200
    assert start(client, amount_vnd=1010, discount_bps=None).json["payment"] == payment
    assert len(fake.posts) == 1
    beta = start(client, PAY.replace("alpha","beta"), amount_vnd=1010, discount_bps=None).json["payment"]
    assert (beta["discount_bps"], beta["amount_vnd"]) == (0, 1010)


def test_discount_override_wins_and_zero_checkout_is_rejected(api):
    client, fake = api
    assert client.put(ROOT + "/alpha/renewal-discount", headers=auth(), json={"discount_bps":1000}).status_code == 200
    assert start(client, discount_bps=10000).status_code == 400
    assert not fake.posts
    payment = start(client, discount_bps=0).json["payment"]
    assert payment["discount_bps"] == 0 and payment["amount_vnd"] == ORDER["amount_vnd"]


def test_pending_duplicate_settlement_and_tenant_isolation(api):
    client, fake = api
    first = start(client)
    assert first.status_code == 200
    payment = first.json["payment"]
    assert payment == {"id": payment["id"], "status": "pending", "amount_vnd": 150000,
                       "next_renewal_date": "2027-02-01", "checkout_url": f"https://pay.payos.vn/web/test-{fake.posts[0]}"}
    assert first.json["enabled"] and first.headers["Cache-Control"] == "no-store"
    assert start(client).json == first.json
    assert start(client, amount_vnd=2).status_code == 409
    assert client.get(PAY + "?status=PAID&tenant=beta", headers=auth()).json == first.json
    assert len(fake.posts) == 1 and not fake.lookups
    assert start(client, PAY.replace("alpha", "beta")).status_code == 200
    assert fake.posts[0] != fake.posts[1]
    for _ in range(2):
        assert client.post(HOOK, json=fake.notice()).status_code == 200
    assert fake.lookups == fake.posts[:1]
    assert client.post(CHECK, json={}, headers=auth()).json["payment"] == {
        **payment, "status": "paid", "checkout_url": None,
    }
    assert start(client).status_code == 409
    ledger = record(client)
    rows = {s["tenant"]: s for s in ledger["subscriptions"]}
    assert rows["alpha"]["renewal_date"] == ORDER["next_renewal_date"]
    assert rows["alpha"]["revision"] == 2 and rows["alpha"]["grace_days"] == 5
    assert rows["beta"]["revision"] == 1 and rows["beta"]["payment_status"] == "pending"
    assert len(ledger["history"]) == 1
    assert ledger["history"][0]["current"]["payment_status"] == "paid"
    assert ledger["history"][0]["previous"]["payment_status"] == "pending"


def test_webhook_authentication_and_mismatches(api):
    client, fake = api
    start(client)
    for body in ({}, {**fake.notice(), "signature": "f"*64}, {**fake.notice(), "data": {"orderCode": 1}}):
        assert client.post(HOOK, json=body).status_code == 400
    for delta in ({"orderCode": 123}, {"orderCode": fake.posts[0] + 1}, {"amount": 1}, {"currency": "USD"},
                  {"paymentLinkId": "another"}, {"code": "01"}):
        assert client.post(HOOK, json=fake.notice(**delta)).status_code == 200
    assert not fake.lookups
    fake.bad_signature = True
    assert client.post(HOOK, json=fake.notice()).status_code == 503
    fake.bad_signature = False
    for delta in ({"amount": 2}, {"amountPaid": 149999}, {"amountPaid": 150001}, {"amountRemaining": 5},
                  {"amountPaid": 150000.0}, {"id": "other"}, {"orderCode": 1}, {"currency": "USD"}):
        fake.lookup_changes = delta
        assert client.post(HOOK, json=fake.notice()).status_code == 503
    fake.lookup_changes = {"status": "UNDERPAID", "amountPaid": 100000}
    assert client.post(HOOK, json=fake.notice()).status_code == 200
    assert client.get(PAY, headers=auth()).json["payment"]["status"] == "pending"
    assert record(client)["history"] == []


@pytest.mark.parametrize("status", ["CANCELLED", "EXPIRED"])
def test_release_only_confirmed(api, status):
    client, fake = api
    start(client)
    fake.lookup_changes = {"status": "PROCESSING"}
    assert client.post(CHECK, json={}, headers=auth()).json["payment"]["status"] == "pending"
    assert start(client, amount_vnd=200000).status_code == 409
    fake.lookup_changes = {"status": status, "amountPaid": 0}
    assert client.post(CHECK, json={}, headers=auth()).json["payment"]["status"] == status.lower()
    assert start(client, amount_vnd=200000).json["payment"]["status"] == "pending"
    assert len(set(fake.posts)) == 2
    assert record(client)["history"] == []


def test_ambiguous_create_recovery_and_missed_callback(api):
    client, fake = api
    fake.timeout = True
    first = start(client).json["payment"]
    assert first["status"] == "pending" and first["checkout_url"] is None
    with closing(sqlite3.connect(fake.path)) as db:
        assert db.execute("SELECT last_error FROM renewal_payments").fetchone() == ("provider_unavailable",)
    assert start(client, amount_vnd=1).status_code == 409
    fake.lookup_changes = {"status": "PENDING", "amountPaid": 0, "currency": "VND"}
    recovered = start(client).json["payment"]
    assert recovered["id"] == first["id"] and recovered["checkout_url"].endswith(str(fake.posts[0]))
    assert fake.posts == fake.lookups and len(fake.posts) == 1
    fake.lookup_changes = {}
    assert client.post(CHECK, json={}, headers=auth()).json["payment"]["status"] == "paid"
    assert len(record(client)["history"]) == 1


def test_retry_missing_and_invalid_provider_url(api):
    client, fake = api
    fake.create_changes = {"checkoutUrl": "https://pay.payos.vn.evil.invalid/web/test"}
    assert start(client).json["payment"]["checkout_url"] is None
    fake.missing = True
    fake.create_changes = {}
    fake.bad_signature = True
    assert start(client).json["payment"]["checkout_url"] is None
    fake.bad_signature = False
    assert start(client).json["payment"]["checkout_url"].startswith("https://pay.payos.vn/")
    assert len(fake.posts) == 3 and len(set(fake.posts)) == 1


def test_signed_creation_checks_currency_order_amount_and_checkout(api):
    client, fake = api
    fake.missing = True
    for delta in ({"currency": "USD"}, {"orderCode": 123}, {"amount": 2},
                  {"checkoutUrl": "https://pay.payos.vn/web/different-link"}):
        fake.create_changes = delta
        assert start(client).json["payment"]["checkout_url"] is None
    assert len(set(fake.posts)) == 1
    assert not record(client)["history"]


@pytest.mark.parametrize("change", [{"grace_days": 10}, {"service_ended": True}, {"renewal_date": "2028-01-01"}])
def test_manual_change_prevents_auto_update(api, change):
    client, fake = api
    start(client)
    sub = record(client)["subscriptions"][0]
    del sub["lifecycle"]
    assert client.post(ROOT, headers=auth(), json={**sub, **change}).status_code == 200
    previous = record(client)
    assert client.post(HOOK, json=fake.notice()).status_code == 200
    assert client.post(CHECK, json={}, headers=auth()).json["payment"]["status"] == "needs_review"
    assert previous == record(client)
    with closing(sqlite3.connect(fake.path)) as db:
        total, at = db.execute("SELECT amount_paid, confirmed_at FROM renewal_payments").fetchone()
        assert total == 150000 and at


def test_changed_date_even_without_revision_needs_review(api):
    client, fake = api
    start(client)
    with closing(sqlite3.connect(fake.path)) as db, db:
        db.execute("UPDATE subscriptions SET renewal_date='2027-01-12' WHERE tenant='alpha'")
    assert client.post(CHECK, json={}, headers=auth()).json["payment"]["status"] == "needs_review"
    assert not record(client)["history"]


def test_concurrent_notification_and_reconcile(api):
    client, fake = api
    start(client)
    fake.barrier = Barrier(2)

    def run(webhook):
        with client.application.test_client() as other:
            if webhook:
                return other.post(HOOK, json=fake.notice()).status_code
            return other.post(CHECK, headers=auth(), json={}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(run, (True, False))) == [200, 200]
    assert len(record(client)["history"]) == 1
    assert client.get(PAY, headers=auth()).json["payment"]["status"] == "paid"


def test_missing_create_and_currency_needs_matching_signed_notice(api):
    client, fake = api
    fake.timeout = True
    assert start(client).json["payment"]["checkout_url"] is None
    assert client.post(CHECK, json={}, headers=auth()).status_code == 503
    assert client.post(HOOK, json=fake.notice(paymentLinkId="wrong")).status_code == 503
    assert not record(client)["history"]
    assert client.post(HOOK, json=fake.notice()).status_code == 200
    assert client.get(PAY, headers=auth()).json["payment"]["status"] == "paid"


def test_concurrent_create_keeps_one_order(api):
    client, fake = api
    barrier = Barrier(2)

    def create(_):
        with client.application.test_client() as other:
            barrier.wait(timeout=5)
            return start(other).json["payment"]["id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(create, range(2)))
    assert ids[0] == ids[1]
    assert len(fake.posts) == 1


def test_history_failure_rolls_back_all_writes(api):
    client, fake = api
    start(client)
    with closing(sqlite3.connect(fake.path)) as db, db:
        db.execute("""CREATE TRIGGER reject_history BEFORE INSERT ON subscription_history
                      BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="synthetic failure"):
        client.post(HOOK, json=fake.notice())
    assert client.get(PAY, headers=auth()).json["payment"]["status"] == "pending"
    assert record(client)["subscriptions"][0]["revision"] == 1
    assert not record(client)["history"]
    with closing(sqlite3.connect(fake.path)) as db, db:
        db.execute("DROP TRIGGER reject_history")
    assert client.post(HOOK, json=fake.notice()).status_code == 200
    assert len(record(client)["history"]) == 1


def test_reconcile_while_create_in_flight_does_not_release_lease(api, monkeypatch):
    client, fake = api
    entered, resume = Event(), Event()
    fake.missing = True

    def transport(method, *args, **kwargs):
        if method == "POST":
            entered.set()
            assert resume.wait(timeout=5)
        return fake(method, *args, **kwargs)

    monkeypatch.setattr("requests.request", transport)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(start, client.application.test_client())
        try:
            assert entered.wait(timeout=5)
            assert client.post(CHECK, json={}, headers=auth()).status_code == 503
            payment = start(client).json["payment"]
            assert payment["checkout_url"] is None
        finally:
            resume.set()
        assert future.result().json["payment"]["id"] == payment["id"]
    assert len(fake.posts) == 1



def pricing_path(tenant="alpha"):
    return ROOT + f"/{tenant}/renewal-pricing"


def save_pricing(client, mode, revision=0, tenant="alpha", **settings):
    return client.put(pricing_path(tenant), headers=auth(),
                      json={"mode": mode, "revision": revision, **settings})


def test_pricing_policy_can_be_configured_without_payos_and_is_operator_scoped(setup, monkeypatch):
    monkeypatch.delenv("WMS_PAYOS_ENABLED")
    client = create_app().test_client()
    config = {"mode": "fixed", "revision": 0, "fixed_vnd": 3000000}
    for uid, status in ((None, 401), (2, 403)):
        assert client.put(pricing_path(), headers=auth(uid) if uid else {}, json=config).status_code == status
    assert save_pricing(client, tenant="missing", **config).status_code == 404
    assert save_pricing(client, "fixed", fixed_vnd=0).status_code == 400
    assert save_pricing(client, "revenue", rate_bps=True).status_code == 400
    assert save_pricing(client, "revenue", rate_bps=10001).status_code == 400
    saved = save_pricing(client, **config)
    assert saved.status_code == 200, saved.json
    policy = saved.json["pricing_policy"]
    assert policy["mode"] == "fixed" and policy["fixed_vnd"] == 3000000
    assert policy["revision"] == 1 and policy["rate_bps"] is None
    assert save_pricing(client, **{**config, "fixed_vnd": 2}).status_code == 409
    result = client.get(PAY, headers=auth()).json
    assert result == {"enabled": False, "payment": None, "pricing_policy": policy}
    assert "pricing_policy" not in client.get(PAY.replace("alpha", "beta"), headers=auth()).json
    assert not setup.posts


def test_fixed_pricing_and_revenue_pricing_apply_existing_discount(api):
    client, fake = api
    assert save_pricing(client, "fixed", fixed_vnd=3000000).status_code == 200
    assert start(client, amount_vnd=3000000).status_code == 409
    assert start(client, amount_vnd=1, pricing={"revision": 1}).status_code == 409
    assert start(client, amount_vnd=3000000, pricing={"revision": 2}).status_code == 409
    payment = start(client, amount_vnd=3000000, pricing={"revision": 1}, discount_bps=1000)
    assert payment.status_code == 200, payment.json
    assert payment.json["payment"]["amount_vnd"] == 2700000
    assert payment.json["payment"]["pricing"] == {"revision": 1}

    beta = PAY.replace("alpha", "beta")
    assert save_pricing(client, "revenue", tenant="beta", rate_bps=100).status_code == 200
    missing_reference = {"revision": 1, "net_sales_vnd": 280000050}
    invalid = start(client, beta, amount_vnd=2800001, pricing=missing_reference)
    assert invalid.status_code == 400, invalid.json
    sales = {**missing_reference, "sales_reference": "2027-01 / BOOKS-001"}
    assert start(client, beta, amount_vnd=2800000, pricing=sales).status_code == 409
    payment = start(client, beta, amount_vnd=2800001, pricing=sales, discount_bps=1000)
    assert payment.status_code == 200, payment.json
    price = payment.json["payment"]
    assert price["pricing"] == sales and price["gross_vnd"] == 2800001
    assert price["discount_vnd"] == 280000 and price["amount_vnd"] == 2520001
    assert len(fake.posts) == 2 and len(set(fake.posts)) == 2


def test_revenue_quote_retry_uses_saved_basis_after_policy_change(api):
    client, fake = api
    assert save_pricing(client, "revenue", rate_bps=100).status_code == 200
    request_price = {"revision": 1, "net_sales_vnd": 15000000, "sales_reference": "2027-01 / SALES"}
    fake.timeout = True
    first = start(client, pricing=request_price)
    assert first.status_code == 200 and first.json["payment"]["checkout_url"] is None
    assert first.json["payment"]["pricing"] == request_price
    assert save_pricing(client, "fixed", revision=1, fixed_vnd=200000).status_code == 200
    changed = {**request_price, "sales_reference": "2027-01 / DIFFERENT"}
    assert start(client, pricing=changed).status_code == 409
    fake.timeout = False
    fake.missing = True
    retried = start(client, pricing=request_price)
    assert retried.status_code == 200, retried.json
    assert retried.json["payment"]["amount_vnd"] == 150000 and retried.json["payment"]["pricing"] == request_price
    assert len(fake.posts) == 2 and len(set(fake.posts)) == 1


def test_manual_pending_order_can_retry_after_configuration(api):
    client, fake = api
    fake.timeout = True
    manual = start(client)
    assert manual.status_code == 200 and "pricing" not in manual.json["payment"]
    assert save_pricing(client, "fixed", fixed_vnd=3000000).status_code == 200
    fake.timeout = False
    fake.missing = True
    retried = start(client)
    assert retried.status_code == 200 and retried.json["payment"]["amount_vnd"] == ORDER["amount_vnd"]
    assert retried.json["payment"]["checkout_url"]
    assert len(fake.posts) == 2 and len(set(fake.posts)) == 1



def test_automatic_sales_is_revalidated_and_saved_before_payos(api, monkeypatch):
    client, fake = api
    month = "2026-12"
    basis = {"period": month, "records": 2, "excluded": 0, "net_sales_vnd": 280000000}
    calls = []

    def fetch(tenant, period):
        calls.append((tenant, period))
        return dict(basis)

    monkeypatch.setattr("routes.admin.admin_subscriptions.read_sales", fetch)
    path = ROOT + f"/alpha/renewal-sales?period={month}"
    assert client.get(path, headers=auth(2)).status_code == 403 and not calls
    assert client.get(path, headers=auth()).json == basis
    assert save_pricing(client, "revenue", rate_bps=100).status_code == 200
    pricing = {"revision": 1, "period": month, "net_sales_vnd": 280000000, "sales_reference": f"WMS:{month}"}
    basis["net_sales_vnd"] = 270000000
    assert start(client, amount_vnd=2800000, pricing=pricing).status_code == 409
    assert not fake.posts
    basis["net_sales_vnd"] = None
    basis["excluded"] = 1
    assert start(client, amount_vnd=2800000, pricing=pricing).status_code == 409
    basis["net_sales_vnd"] = 280000000
    basis["excluded"] = 0
    registered = start(client, amount_vnd=2800000, discount_bps=1000, pricing=pricing)
    assert registered.status_code == 200, registered.json
    assert registered.json["payment"]["amount_vnd"] == 2520000
    assert registered.json["payment"]["pricing"] == pricing
    with closing(sqlite3.connect(fake.path)) as db:
        snapshot, = db.execute("SELECT pricing_snapshot FROM renewal_payments").fetchone()
    assert json.loads(snapshot)["tenant_sales"] == basis
    original_calls = len(calls)
    assert start(client, amount_vnd=2800000, discount_bps=1000, pricing=pricing).status_code == 200
    assert len(calls) == original_calls and len(fake.posts) == 1
    assert client.post(HOOK, json=fake.notice(amount=2520000)).status_code == 200
    repeat = start(client, next_renewal_date="2027-03-01", revision=2, amount_vnd=2800000,
                   discount_bps=1000, pricing=pricing)
    assert repeat.status_code == 409 and len(fake.posts) == 1
