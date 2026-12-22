import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from threading import Thread

import pytest
from flask import Flask, request
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from werkzeug.serving import make_server

import models.database
from routes.admin import admin_bp
from services.auth_service import generate_token
from services.saas_subscriptions import initialize_subscription_database
from services import subscription_plan_changes
from services import tenant_operations


@pytest.fixture
def console(tmp_path, monkeypatch):
    monkeypatch.setattr("services.saas_subscriptions.subscription_today", lambda: date(2027, 1, 1))
    path = tmp_path / "operator.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE subscriptions (
                tenant TEXT PRIMARY KEY,
                renewal_date TEXT NOT NULL,
                payment_status TEXT NOT NULL,
                revision INTEGER NOT NULL
            );
            INSERT INTO subscriptions VALUES ('alpha', '2027-01-10', 'paid', 1);
            CREATE TABLE tenant_operations (
                tenant TEXT PRIMARY KEY REFERENCES tenant_environments(tenant), checked_at TEXT, probe_status TEXT,
                runtime_version TEXT, runtime_plan TEXT, runtime_warehouse_limit INTEGER,
                backup_verified_at TEXT, backup_reference TEXT
            );
        """)
    initialize_subscription_database(path)
    initialize_subscription_database(path)

    staff_engine = create_engine("sqlite://")
    with staff_engine.begin() as db:
        db.execute(text("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY, external_id TEXT, role TEXT, is_active BOOLEAN,
                warehouse_ids TEXT, password_changed_at TEXT, must_change_password BOOLEAN
            )
        """))
        db.execute(text("INSERT INTO users VALUES (1, 'operator-id', 'ADMIN', 1, NULL, NULL, 0)"))
        db.execute(text("INSERT INTO users VALUES (2, 'customer-admin-id', 'ADMIN', 1, NULL, NULL, 0)"))
    monkeypatch.setattr(models.database, "SessionLocal", sessionmaker(bind=staff_engine))

    app = Flask(__name__)
    app.config.update(TESTING=True, WMS_SAAS_DATABASE=path, WMS_SAAS_OPERATOR_IDS={"operator-id"})
    app.register_blueprint(admin_bp, url_prefix="/api/admin")

    def auth(user_id):
        token = generate_token({
            "user_id": user_id, "username": "staff", "role": "ADMIN", "warehouse_id": None,
        })
        return {"Authorization": f"Bearer {token}"}

    with app.test_client() as client:
        yield client, auth(1), auth(2)
    staff_engine.dispose()


@pytest.mark.parametrize(("database", "plan", "operator_db", "message"), [
    ("wms_pilot_beta", "warehouse", "", "does not match WMS_PILOT_TENANT"),
    ("wms_pilot_alpha", "", "", "requires a supported service plan"),
    ("wms_pilot_alpha", "warehouse", "operator.sqlite3", "cannot also run the shared SaaS operator console"),
])
def test_managed_api_rejects_mismatched_or_incomplete_configuration(monkeypatch, database, plan, operator_db, message):
    from app import create_app

    monkeypatch.setenv("DATABASE_URL", f"postgresql://127.0.0.1/{database}")
    monkeypatch.setenv("WMS_PILOT_MANAGED", "1")
    monkeypatch.setenv("WMS_PILOT_TENANT", "alpha")
    monkeypatch.setenv("WMS_SERVICE_PLAN", plan)
    monkeypatch.setenv("WMS_SAAS_DATABASE", operator_db)
    monkeypatch.delenv("WMS_SAAS_OPERATOR_IDS", raising=False)

    with pytest.raises(RuntimeError, match=message):
        create_app()


def test_managed_api_checks_the_connected_database(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from app import create_app

    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/wms_pilot_alpha")
    monkeypatch.setenv("WMS_PILOT_MANAGED", "1")
    monkeypatch.setenv("WMS_PILOT_TENANT", "alpha")
    monkeypatch.setenv("WMS_SERVICE_PLAN", "warehouse")
    monkeypatch.delenv("WMS_SAAS_DATABASE", raising=False)
    monkeypatch.delenv("WMS_SAAS_OPERATOR_IDS", raising=False)
    statements = []

    def scalar(statement):
        statements.append(str(statement))
        return "wms_pilot_beta"

    monkeypatch.setattr(models.database.engine, "connect", lambda: nullcontext(SimpleNamespace(scalar=scalar)))
    with pytest.raises(RuntimeError, match="Connected database does not match"):
        create_app()
    assert statements == ["SELECT current_database()"]


def test_subscription_plan_catalog_requires_operator(console):
    client, operator, customer_admin = console
    endpoint = "/api/admin/subscriptions/plans"
    assert client.get(endpoint, headers=customer_admin).status_code == 403
    response = client.get(endpoint, headers=operator)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json()["plans"] == [{
        "code": "warehouse",
        "name": "WMS Kho",
        "default_active_warehouse_limit": 1,
        "excluded_api_blueprints": ["dockd", "inbound", "polling", "pos", "snapshot"],
        "delivery_trip_writes": False,
    }, {
        "code": "warehouse_transport",
        "name": "Kho + Vận tải",
        "default_active_warehouse_limit": 2,
        "excluded_api_blueprints": ["dockd", "inbound", "polling", "pos", "snapshot"],
        "delivery_trip_writes": True,
    }]


def test_subscription_lifecycle_preserves_legacy_access_and_tracks_reactivation(console, monkeypatch):
    client, operator, _ = console
    endpoint = "/api/admin/subscriptions"
    today = date(2027, 1, 3)
    monkeypatch.setattr("services.saas_subscriptions.subscription_today", lambda: today)

    def current():
        return client.get(f"{endpoint}?tenant=alpha", headers=operator).json["subscriptions"][0]

    def update(row, **fields):
        body = {key: value for key, value in row.items() if key != "lifecycle"}
        response = client.post(endpoint, headers=operator, json={**body, **fields})
        assert response.status_code == 200

    assert current()["lifecycle"] == "renewal_due"
    today = date(2027, 1, 11)
    assert current()["lifecycle"] == "overdue"
    update(current(), grace_days=2)
    assert current()["lifecycle"] == "grace"
    today = date(2027, 1, 12)
    assert current()["lifecycle"] == "grace"
    today = date(2027, 1, 13)
    assert current()["lifecycle"] == "read_only"
    update(current(), service_ended=True, note="End service")
    assert current()["lifecycle"] == "ended"
    update(current(), service_ended=False, renewal_date="2027-02-10", note="Renewed")
    assert current()["lifecycle"] == "active"
    history = client.get(f"{endpoint}?tenant=alpha", headers=operator).json["history"]
    assert history[0]["note"] == "Renewed"
    assert history[0]["previous"]["service_ended"] == 1
    assert history[0]["current"]["service_ended"] is False


ENDPOINT = "/api/admin/tenant-environments"
NEW_RECORD = {
    "tenant": "alpha", "company_name": "Alpha", "environment": "pilot", "status": "planned",
    "admin_url": "http://localhost:5611", "portal_url": "http://localhost:5711",
    "app_version": "1.0.0", "schema_version": "097", "revision": 0,
}


def test_assigns_plan_to_existing_and_new_subscriptions(console):
    client, operator, customer_admin = console
    endpoint = "/api/admin/subscriptions"
    alpha = {"tenant": "alpha", "renewal_date": "2027-01-10", "payment_status": "paid", "revision": 1}
    initial = client.get(endpoint, headers=operator).json["subscriptions"][0]
    assert initial == {
        **alpha, "plan_code": None, "active_warehouse_limit": None,
        "grace_days": None, "service_ended": False, "lifecycle": "active",
    }
    assignment = {**alpha, "plan_code": "warehouse", "note": "Pilot assignment"}

    assert client.post(endpoint, headers=customer_admin, json=assignment).status_code == 403
    assert client.post(endpoint, headers=operator, json={**assignment, "plan_code": "unknown"}).status_code == 400
    assert client.post(endpoint, headers=operator, json=assignment).status_code == 200
    assert client.post(endpoint, headers=operator, json=assignment).status_code == 409

    data = client.get(f"{endpoint}?tenant=alpha", headers=operator).json
    assert data["subscriptions"] == [{**initial, "revision": 2, "plan_code": "warehouse"}]
    assert data["plans"][0]["name"] == "WMS Kho"
    entry, = data["history"]
    assert entry["previous"]["plan_code"] is None
    assert entry["current"]["plan_code"] == "warehouse"
    assert entry["note"] == "Pilot assignment"

    assert client.post(endpoint, headers=operator, json={**alpha, "revision": 2}).status_code == 200
    assert client.get(f"{endpoint}?tenant=alpha", headers=operator).json["history"] == [entry]
    assert client.post(endpoint, headers=operator, json={
        **alpha, "tenant": "beta", "revision": 0, "plan_code": "warehouse",
    }).status_code == 200
    beta = client.get(f"{endpoint}?tenant=beta", headers=operator).json
    assert next(row for row in beta["subscriptions"] if row["tenant"] == "beta")["plan_code"] == "warehouse"
    assert beta["history"][0]["previous"] is None


def test_saves_and_resets_warehouse_quota_with_revision_history(console):
    client, operator, _ = console
    endpoint = "/api/admin/subscriptions"
    base = client.get(endpoint, headers=operator).json["subscriptions"][0]
    base.pop("lifecycle")
    unassigned = {**base, "active_warehouse_limit": 2}
    assert client.post(endpoint, headers=operator, json=unassigned).json["error"] == "warehouse_limit_requires_plan"

    assignment = {**unassigned, "plan_code": "warehouse"}
    for invalid in (0, -1, True, "2", 2**31):
        assert client.post(endpoint, headers=operator, json={**assignment, "active_warehouse_limit": invalid}).status_code == 400
    assert client.post(endpoint, headers=operator, json=assignment).status_code == 200
    assert client.post(endpoint, headers=operator, json=assignment).status_code == 409

    saved = client.get(endpoint, headers=operator).json["subscriptions"][0]
    assert saved["active_warehouse_limit"] == 2
    renewal = {key: value for key, value in saved.items() if key not in {"active_warehouse_limit", "lifecycle"}}
    assert client.post(endpoint, headers=operator, json={**renewal, "payment_status": "pending"}).status_code == 200
    retained = client.get(endpoint, headers=operator).json["subscriptions"][0]
    assert retained["active_warehouse_limit"] == 2
    retained.pop("lifecycle")

    response = client.post(endpoint, headers=operator, json={**retained, "active_warehouse_limit": None})
    assert response.status_code == 409
    assert response.json["error"] == "schedule_plan_change"
    result = client.get(endpoint + "?tenant=alpha", headers=operator).json
    assert result["subscriptions"][0]["active_warehouse_limit"] == 2


def test_plan_change_is_due_and_preflight_checked_then_records_one_application(console, monkeypatch):
    client, operator, customer_admin = console
    monkeypatch.setattr(subscription_plan_changes, "subscription_today", lambda: date(2027, 1, 1))
    endpoint = "/api/admin/subscriptions"
    for tenant, revision in (("alpha", 1), ("beta", 0)):
        assert client.post(endpoint, headers=operator, json={
            "tenant": tenant, "plan_code": "warehouse_transport", "renewal_date": "2027-01-10",
            "payment_status": "paid", "revision": revision,
        }).status_code == 200
    change_url = endpoint + "/alpha/plan-change"
    payload = {"plan_code": "warehouse", "revision": 2}
    assert client.post(change_url, headers=customer_admin, json=payload).status_code == 403
    assert client.post(change_url, headers=operator, json=payload).json["plan_change"]["effective_date"] == "2027-01-10"
    assert client.delete(change_url, headers=customer_admin).status_code == 403
    assert client.delete(change_url, headers=operator).json == {"plan_change": None}
    change = client.post(change_url, headers=operator, json=payload).json["plan_change"]
    assert client.post(change_url, headers=operator, json=payload).json["plan_change"] == change
    assert client.post(change_url, headers=operator, json={**payload, "active_warehouse_limit": 2}).status_code == 409

    def blocked(*_):
        raise subscription_plan_changes.PlanChangeError("open shipments")

    path = client.application.config["WMS_SAAS_DATABASE"]
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        apply = subscription_plan_changes.apply
        confirm = subscription_plan_changes.confirm
        with pytest.raises(subscription_plan_changes.PlanChangeError, match="due on"):
            apply(db, "alpha", blocked, date(2027, 1, 9))
        with pytest.raises(subscription_plan_changes.PlanChangeError, match="open shipments"):
            apply(db, "alpha", blocked, date(2027, 1, 10))
        assert apply(db, "alpha", lambda *_: None, date(2027, 1, 10)) == "awaiting_sync"
        assert apply(db, "alpha", blocked, date(2027, 1, 10)) == "awaiting_sync"
        assert client.delete(change_url, headers=operator).status_code == 409
        with pytest.raises(subscription_plan_changes.PlanChangeError):
            confirm(db, "alpha", blocked)
        assert subscription_plan_changes.get_change(db, "alpha")["status"] == "awaiting_sync"
        assert confirm(db, "alpha", lambda _: None) == "applied"
        assert confirm(db, "alpha", blocked) == "applied"

    result = client.get(endpoint + "?tenant=alpha", headers=operator).json
    alpha, beta = result["subscriptions"]
    assert (alpha["plan_code"], alpha["revision"]) == ("warehouse", 3)
    assert (beta["plan_code"], beta["revision"]) == ("warehouse_transport", 1)
    assert len(result["history"]) == 2
    assert result["plan_change"]["status"] == "applied"


def test_onboarding_creates_environment_and_subscription_once(console):
    client, operator, customer_admin = console
    root = "/api/admin/tenant-environments"
    request = {"tenant": "demo", "company_name": "Demo Company",
               "plan_code": "warehouse_transport", "renewal_date": "2027-01-10"}
    assert client.post(root + "/onboarding", json=request, headers=customer_admin).status_code == 403
    assert client.post(root + "/onboarding", json={**request, "tenant": "alpha"}, headers=operator).status_code == 409
    assert client.post(root + "/onboarding", json={**request, "plan_code": "invalid"}, headers=operator).status_code == 400
    for _ in range(2):
        assert client.post(root + "/onboarding", json=request, headers=operator).status_code == 200
    environment = client.get(root + "?tenant=demo", headers=operator).json
    row, = environment["environments"]
    assert row["status"] == "planned" and row["onboarding_status"] == "requested"
    assert len(environment["history"]) == 1
    assert client.post(root, json={
        "tenant": row["tenant"], "company_name": row["company_name"], "environment": row["environment"],
        "revision": row["revision"], "status": "ready",
    }, headers=operator).status_code == 409
    subscriptions = client.get("/api/admin/subscriptions?tenant=demo", headers=operator).json
    subscription = next(row for row in subscriptions["subscriptions"] if row["tenant"] == "demo")
    assert (subscription["payment_status"], subscription["plan_code"]) == ("pending", "warehouse_transport")
    assert len(subscriptions["history"]) == 1


def test_tracks_versions_without_changing_subscription(console):
    client, operator, _ = console
    assert client.post(ENDPOINT, headers=operator, json=NEW_RECORD).status_code == 200
    assert client.post(ENDPOINT, headers=operator, json=NEW_RECORD).status_code == 409
    update = {**NEW_RECORD, "status": "ready", "app_version": "1.0.1", "revision": 1, "note": "Smoke checks"}
    assert client.post(ENDPOINT, headers=operator, json=update).status_code == 200
    assert client.post(ENDPOINT, headers=operator, json={**update, "revision": 2}).status_code == 200

    response = client.get(f"{ENDPOINT}?tenant=alpha", headers=operator)
    assert response.headers["Cache-Control"] == "no-store"
    row, = response.json["environments"]
    assert (row["admin_url"], row["status"], row["revision"]) == ("http://localhost:5611/", "ready", 2)
    assert (row["renewal_date"], row["payment_status"]) == ("2027-01-10", "paid")
    updated, created = response.json["history"]
    assert updated["previous"]["app_version"] == "1.0.0"
    assert updated["current"]["app_version"] == "1.0.1"
    assert updated["note"] == "Smoke checks"
    assert created["previous"] is None
    assert client.get(f"{ENDPOINT}?tenant=beta", headers=operator).json["history"] == []


def test_requires_operator_and_rejects_addresses_with_private_components(console):
    client, operator, other_admin = console
    assert client.get(ENDPOINT).status_code == 401
    assert client.get(ENDPOINT, headers=other_admin).status_code == 403
    assert client.post(ENDPOINT, headers=other_admin, json=NEW_RECORD).status_code == 403
    for address in ("javascript:alert(1)", "https://user@pilot.example/", "https://pilot.example/?token=fixture"):
        payload = {**NEW_RECORD, "portal_url": address}
        assert client.post(ENDPOINT, headers=operator, json=payload).status_code == 400
    assert client.post(ENDPOINT, headers=operator, json=[NEW_RECORD]).status_code == 400
    assert client.get(ENDPOINT, headers=operator).json["environments"] == []


def test_rejects_subscription_array_without_changing_data_or_history(console):
    client, operator, _ = console
    endpoint = "/api/admin/subscriptions"
    subscription = {
        "tenant": "alpha", "renewal_date": "2027-02-10", "payment_status": "pending", "revision": 1,
    }
    assert client.post(endpoint, headers=operator, json=subscription).status_code == 200
    before = client.get(f"{endpoint}?tenant=alpha", headers=operator).json

    update = {**subscription, "revision": 2, "payment_status": "paid"}
    response = client.post(endpoint, headers=operator, json=[update])
    assert response.status_code == 400
    assert response.json["error"] == "validation_error"
    after = client.get(f"{endpoint}?tenant=alpha", headers=operator).json
    assert after["subscriptions"] == before["subscriptions"]
    assert after["history"] == before["history"]


def test_rejects_boolean_tenant_environment_revision_without_writing_data_or_history(console):
    client, operator, _ = console
    listing = f"{ENDPOINT}?tenant=alpha"
    before = client.get(listing, headers=operator).json

    response = client.post(ENDPOINT, headers=operator, json={**NEW_RECORD, "revision": False})
    assert response.status_code == 400
    assert response.json["error"] == "validation_error"
    assert client.get(listing, headers=operator).json == before


def test_operator_observes_runtime_and_verified_backups_per_tenant(console, monkeypatch):
    client, operator, customer_admin = console
    path = client.application.config["WMS_SAAS_DATABASE"]
    spec = spec_from_file_location("onboard_wms_tenant", Path(__file__).resolve().parents[2] / "scripts/onboard-wms-tenant.py")
    script = module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setenv("WMS_PILOT_VERIFY_TOKEN", "synthetic-session")
    for tenant in ("demo", "other"):
        payload = {"tenant": tenant, "company_name": tenant, "plan_code": "warehouse", "renewal_date": "2027-01-10"}
        assert client.post(ENDPOINT + "/onboarding", json=payload, headers=operator).status_code == 200

    def rows():
        assert client.get(ENDPOINT, headers=customer_admin).status_code == 403
        return {row["tenant"]: row for row in client.get(ENDPOINT, headers=operator).json["environments"]}

    assert rows()["demo"]["checked_at"] is None
    runtime = Flask("synthetic-runtime")
    plan = {"tenant": "demo", "managed": True, "code": "warehouse", "active_warehouse_limit": 1}

    @runtime.get("/api/admin/system-info")
    def system_info():
        assert request.headers["Authorization"] == "Bearer synthetic-session"
        return {"version": "1.2.3", "service_plan": plan}

    server = make_server("127.0.0.1", 0, runtime, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with pytest.raises(ValueError, match="Verify the onboarding"):
                script.check_runtime(db, "demo")
            with db:
                db.execute("UPDATE tenant_onboarding SET api_port=?, status='ready' WHERE tenant='demo'", (server.server_port,))
            assert script.check_runtime(db, "demo") == "reachable"
            assert script.record_backup(db, "demo", "2025-08-02T09:00:00+07:00", "BACKUP-1") == "backup recorded"
            assert script.record_backup(db, "demo", "2025-08-02T02:00:00Z", "BACKUP-1") == "backup recorded"
            with pytest.raises(ValueError, match="as recent or newer"):
                script.record_backup(db, "demo", "2025-08-01T02:00:00Z", "OLDER")
            with pytest.raises(ValueError, match="timezone"):
                script.record_backup(db, "demo", "2025-08-02T02:00:00", "BACKUP-2")
            demo = rows()["demo"]
            assert (demo["runtime_version"], demo["backup_reference"], demo["plan_in_sync"]) == ("1.2.3", "BACKUP-1", True)
            assert demo["backup_verified_at"] == "2025-08-02T02:00:00.000000+00:00"
            assert rows()["other"]["backup_reference"] is None
            with db:
                db.execute("UPDATE subscriptions SET active_warehouse_limit=2 WHERE tenant='demo'")
            assert rows()["demo"]["plan_in_sync"] is False
            plan["tenant"] = "other"
            assert script.check_runtime(db, "demo") == "unverified"
            assert rows()["demo"]["runtime_version"] is None
            assert rows()["demo"]["plan_in_sync"] is None
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
        assert script.check_runtime(db, "demo") == "unavailable"
        assert rows()["demo"]["backup_reference"] == "BACKUP-1"


def test_scheduled_monitor_opens_and_clears_tenant_alerts(console, monkeypatch, tmp_path):
    client, operator, customer_admin = console
    registry = client.application.config["WMS_SAAS_DATABASE"]
    spec = spec_from_file_location("wms_monitor", Path(__file__).resolve().parents[2] / "scripts/check-wms-tenants.py")
    monitor = module_from_spec(spec)
    spec.loader.exec_module(monitor)
    for tenant in ("demo", "other"):
        payload = {"tenant": tenant, "company_name": tenant, "plan_code": "warehouse", "renewal_date": "2027-01-10"}
        assert client.post(ENDPOINT + "/onboarding", json=payload, headers=operator).status_code == 200
    assert client.get(ENDPOINT, headers=customer_admin).status_code == 403

    def alerts(tenant="demo"):
        return next(row["alert_codes"] for row in client.get(ENDPOINT, headers=operator).json["environments"]
                    if row["tenant"] == tenant)

    token = "f" * 43
    plans = {"tenant": "demo", "managed": True, "code": "warehouse", "active_warehouse_limit": 1}
    status = "reachable"

    def probe(port, supplied, path):
        assert (port, supplied, path) == (5520, token, tenant_operations.MONITOR_PATH)
        return status, {"version": "1.2.3", "service_plan": plans}

    monkeypatch.setattr(tenant_operations, "read_runtime", probe)
    with closing(sqlite3.connect(registry)) as db:
        with db:
            db.execute("UPDATE tenant_onboarding SET status='ready', api_port=5520 WHERE tenant='demo'")
            db.execute("UPDATE tenant_environments SET status='ready' WHERE tenant='demo'")
        assert alerts() == ["monitor_stale", "backup_missing"] and alerts("other") == []
        assert monitor.run_checks(db, tmp_path) == {"demo": "unconfigured"}
        assert alerts() == ["unconfigured", "backup_missing"]
        folder = tmp_path / "demo"
        folder.mkdir()
        (folder / ".env").write_text(f"WMS_PILOT_TENANT=demo\nFLASK_PORT=5520\nWMS_TENANT_MONITOR_TOKEN={token}\n")
        assert monitor.run_checks(db, tmp_path) == {"demo": "reachable"}
        assert alerts() == ["backup_missing"]
        with db:
            now = datetime.now(timezone.utc)
            db.execute("UPDATE tenant_operations SET backup_verified_at=? WHERE tenant='demo'", ((now-timedelta(hours=25)).isoformat(),))
            db.execute("UPDATE subscriptions SET active_warehouse_limit=2 WHERE tenant='demo'")
        assert alerts() == ["plan_mismatch", "backup_overdue"]
        status = "unavailable"
        for _ in range(2):
            assert monitor.run_checks(db, tmp_path) == {"demo": "unavailable"}
            assert alerts() == ["unavailable", "backup_overdue"]
        status = "reachable"
        plans["tenant"] = "other"
        assert monitor.run_checks(db, tmp_path) == {"demo": "unverified"}
        assert alerts() == ["unverified", "backup_overdue"]
        plans.update(tenant="demo", active_warehouse_limit=2)
        assert monitor.run_checks(db, tmp_path) == {"demo": "reachable"}
        with db:
            db.execute("UPDATE tenant_operations SET backup_verified_at=? WHERE tenant='demo'", (now.isoformat(),))
        assert alerts() == []
        with db:
            db.execute("UPDATE tenant_operations SET scheduled_checked_at=? WHERE tenant='demo'",
                       ((now-timedelta(minutes=46)).isoformat(),))
        assert alerts() == ["monitor_stale"]
        with db:
            db.execute("UPDATE tenant_environments SET status='suspended' WHERE tenant='demo'")
        assert monitor.run_checks(db, tmp_path) == {} and alerts() == []
        assert token.encode() not in registry.read_bytes()
