"""Tenant self-service reads the local runtime, including its quota and policy."""
from datetime import date
import json
from unittest.mock import patch

import pytest
from sqlalchemy import text

import models.database
from app import create_app
from version import __version__


OVERVIEW = "/api/admin/service-overview"
SYSTEM_INFO = "/api/admin/system-info"
WAREHOUSES = "/api/admin/warehouses"


@pytest.fixture
def tenant(monkeypatch):
    def client(*, managed=True, policy=None, limit=2):
        monkeypatch.setenv("WMS_PILOT_MANAGED", "1" if managed else "0")
        monkeypatch.setenv("WMS_PILOT_TENANT", "alpha")
        monkeypatch.setenv("WMS_SERVICE_PLAN", "warehouse")
        monkeypatch.setenv("WMS_SUBSCRIPTION_POLICY", json.dumps(policy) if policy else "")
        monkeypatch.setenv("WMS_ACTIVE_WAREHOUSE_LIMIT", str(limit))
        monkeypatch.delenv("WMS_SAAS_DATABASE", raising=False)
        monkeypatch.delenv("WMS_SAAS_OPERATOR_IDS", raising=False)
        monkeypatch.setattr("app.subscription_today", lambda: date(2027, 1, 10))

        # Generic CI databases have a different name. Simulate only their
        # startup identity check. All requests use the real test transaction.
        if managed and models.database.engine.url.database != "wms_pilot_alpha":
            with monkeypatch.context() as env, patch.object(models.database, "engine") as engine:
                env.setenv("DATABASE_URL", "postgresql://127.0.0.1/wms_pilot_alpha")
                engine.connect.return_value.__enter__.return_value.scalar.return_value = "wms_pilot_alpha"
                app = create_app()
        else:
            app = create_app()
        app.testing = True
        return app.test_client()

    return client


def test_managed_admin_only_and_system_info_contract(tenant, auth_headers, _db_transaction):
    client = tenant()
    assert client.get(OVERVIEW).status_code == 401
    assert client.get(SYSTEM_INFO, headers=auth_headers).get_json() == {
        "version": __version__, "proxy_fix_active": client.application.config["PROXY_FIX_ACTIVE"],
        "service_plan": {"tenant": "alpha", "managed": True, "code": "warehouse", "active_warehouse_limit": 2},
    }
    # A stale admin token and a warehouse-page grant are insufficient.
    uid = _db_transaction.execute(text(
        "UPDATE users SET role='USER' WHERE username='admin' RETURNING user_id"
    )).scalar_one()
    _db_transaction.execute(text(
        "INSERT INTO user_page_permissions (user_id, page_key) VALUES (:uid, 'warehouses')"
    ), {"uid": uid})
    for path in (OVERVIEW, SYSTEM_INFO):
        assert client.get(path, headers=auth_headers).status_code == 403


def test_unmanaged_even_with_plan(tenant, auth_headers):
    client = tenant(managed=False)
    assert client.get(OVERVIEW + "?tenant=alpha", headers=auth_headers).status_code == 404
    assert client.get(SYSTEM_INFO, headers=auth_headers).get_json()["service_plan"] == {
        "tenant": None, "managed": False, "code": "warehouse", "active_warehouse_limit": 2,
    }


def test_local_usage_matches_quota_and_no_policy(tenant, auth_headers, _db_transaction):
    client = tenant()
    _db_transaction.execute(text("UPDATE warehouses SET is_active = (warehouse_id = 1)"))
    expected = {
        "tenant": "alpha", "plan": {"code": "warehouse", "name": "WMS Kho"},
        "usage": {"active_warehouses": 1, "active_warehouse_limit": 2}, "subscription": None,
    }
    for path in (OVERVIEW, OVERVIEW + "?tenant=beta&tenant=other&warehouse_id=2"):
        result = client.get(path, headers=auth_headers)
        assert result.status_code == 200
        assert result.headers["Cache-Control"] == "no-store"
        assert result.get_json() == expected
    assert client.put(WAREHOUSES + "/2", headers=auth_headers, json={"is_active": True}).status_code == 200
    usage = client.get(OVERVIEW, headers=auth_headers).get_json()["usage"]
    assert usage == {"active_warehouses": 2, "active_warehouse_limit": 2}
    denied = client.post(WAREHOUSES, headers=auth_headers, json={"warehouse_code": "EXTRA", "warehouse_name": "Extra"})
    assert denied.status_code == 409 and denied.get_json()["code"] == "warehouse_limit_reached"
    _db_transaction.execute(text("UPDATE warehouses SET is_active = FALSE"))
    assert client.get(OVERVIEW, headers=auth_headers).get_json()["usage"]["active_warehouses"] == 0


@pytest.mark.parametrize(("renewal", "grace_days", "state"), [
    ("2027-02-01", 3, "active"),
    ("2027-01-17", 3, "renewal_due"),
    ("2027-01-07", 3, "grace"),
    ("2027-01-06", None, "overdue"),
    ("2027-01-06", 3, "read_only"),
])
def test_lifecycle(tenant, auth_headers, renewal, grace_days, state):
    client = tenant(policy={"renewal_date": renewal, "grace_days": grace_days, "service_ended": False})
    result = client.get(OVERVIEW, headers=auth_headers)
    assert result.status_code == 200
    assert result.get_json()["subscription"] == {"renewal_date": renewal, "state": state}
    if state == "read_only":
        denied = client.put(WAREHOUSES + "/2", headers=auth_headers, json={"is_active": False})
        assert denied.status_code == 403 and denied.get_json()["code"] == "subscription_read_only"


def test_renewal_state_rolls_over_without_restart(tenant, auth_headers, monkeypatch):
    client = tenant(policy={"renewal_date": "2027-01-10", "grace_days": 0, "service_ended": False})
    assert client.get(OVERVIEW, headers=auth_headers).get_json()["subscription"]["state"] == "renewal_due"
    monkeypatch.setattr("app.subscription_today", lambda: date(2027, 1, 11))
    assert client.get(OVERVIEW, headers=auth_headers).get_json()["subscription"]["state"] == "read_only"


def test_ended_still_blocked_by_runtime(tenant, auth_headers):
    client = tenant(policy={"renewal_date": "2027-02-01", "grace_days": 3, "service_ended": True})
    for path in (OVERVIEW, SYSTEM_INFO):
        result = client.get(path, headers=auth_headers)
        assert result.status_code == 403
        assert result.get_json()["code"] == "subscription_ended"
