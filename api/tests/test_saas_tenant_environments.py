import sqlite3
from contextlib import closing

import pytest
from flask import Flask
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import models.database
from routes.admin import admin_bp
from services.auth_service import generate_token
from services.saas_subscriptions import initialize_subscription_database


@pytest.fixture
def console(tmp_path, monkeypatch):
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
    assert response.get_json() == {"plans": [{
        "code": "warehouse",
        "name": "WMS Kho",
        "default_active_warehouse_limit": 1,
        "excluded_api_blueprints": ["dockd", "inbound", "polling", "pos", "snapshot"],
    }]}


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
    assert initial == {**alpha, "plan_code": None}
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
