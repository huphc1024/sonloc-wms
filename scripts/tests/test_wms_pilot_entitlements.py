"""Verify that pilot startup applies only the matching tenant subscription."""

from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sqlite3
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "start-wms-pilot.py"
spec = spec_from_file_location("start_wms_pilot", SCRIPT)
launcher = module_from_spec(spec)
spec.loader.exec_module(launcher)


@pytest.fixture
def registered(tmp_path):
    registry = tmp_path / "operator.sqlite3"
    with closing(sqlite3.connect(registry)) as db, db:
        db.executescript("""
            CREATE TABLE subscriptions (tenant TEXT PRIMARY KEY, plan_code TEXT, revision INTEGER);
            INSERT INTO subscriptions VALUES
                ('alpha', 'warehouse', 4),
                ('beta', NULL, 7),
                ('gamma', 'unknown', 2);
        """)
    return registry


def configuration(tmp_path, *, tenant="alpha", db_name=None, extra=""):
    path = tmp_path / "pilot.env"
    path.write_text(
        f"WMS_PILOT_TENANT={tenant}\n"
        f"DATABASE_URL=postgresql://127.0.0.1/{db_name or f'wms_pilot_{tenant}'}\n"
        "JWT_SECRET=fixture\nSENTRY_TOKEN_PEPPER=fixture\nSENTRY_ENCRYPTION_KEY=fixture\n"
        "FLASK_PORT=5511\nWMS_SERVICE_PLAN=\nWMS_ACTIVE_WAREHOUSE_LIMIT=9\n"
        + extra, encoding="utf-8",
    )
    return path


def launch(monkeypatch, path, *flags):
    calls = []
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), str(path), *map(str, flags)])
    monkeypatch.setattr(launcher.subprocess, "call", lambda command, **kwargs: calls.append((command, kwargs)) or 0)
    return calls


def test_managed_start_applies_catalog_limit_and_keeps_registry_private(tmp_path, registered, monkeypatch, capsys):
    path = configuration(tmp_path)
    source_before = path.read_bytes()
    registry_before = registered.read_bytes()
    monkeypatch.setenv("WMS_SAAS_DATABASE", str(registered))
    calls = launch(monkeypatch, path, "--subscriptions-db", registered)

    assert launcher.main() == 0
    (_, call), = calls
    assert call["env"]["WMS_SERVICE_PLAN"] == "warehouse"
    assert call["env"]["WMS_ACTIVE_WAREHOUSE_LIMIT"] == "1"
    assert "WMS_SAAS_DATABASE" not in call["env"]
    assert str(registered) not in call["env"].values()
    assert "subscription revision 4" in capsys.readouterr().out
    assert path.read_bytes() == source_before
    assert registered.read_bytes() == registry_before


@pytest.mark.parametrize(("tenant", "db_name", "message"), [
    ("beta", None, "no assigned subscription plan"),
    ("gamma", None, "unsupported subscription plan"),
    ("missing", None, "no assigned subscription plan"),
    ("alpha", "wms_pilot_beta", "does not match"),
    ("", None, "WMS_PILOT_TENANT"),
])
def test_managed_start_fails_closed(tmp_path, registered, monkeypatch, capsys, tenant, db_name, message):
    calls = launch(monkeypatch, configuration(tmp_path, tenant=tenant, db_name=db_name),
                   "--subscriptions-db", registered)
    with pytest.raises(SystemExit) as error:
        launcher.main()
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert not calls


def test_missing_registry_is_not_created(tmp_path, monkeypatch):
    missing = tmp_path / "absent.sqlite3"
    calls = launch(monkeypatch, configuration(tmp_path), "--subscriptions-db", missing)
    with pytest.raises(SystemExit):
        launcher.main()
    assert not missing.exists()
    assert not calls


def test_managed_start_rejects_operator_console_config(tmp_path, registered, monkeypatch, capsys):
    path = configuration(tmp_path, extra=f"WMS_SAAS_DATABASE={registered.as_posix()}\n")
    calls = launch(monkeypatch, path, "--subscriptions-db", registered)
    with pytest.raises(SystemExit):
        launcher.main()
    assert "cannot also run the shared SaaS operator console" in capsys.readouterr().err
    assert not calls


def test_preview_does_not_start_api(tmp_path, registered, monkeypatch, capsys):
    calls = launch(monkeypatch, configuration(tmp_path), "--subscriptions-db", registered, "--check-plan")
    assert launcher.main() == 0
    assert not calls
    assert "active warehouse limit 1" in capsys.readouterr().out


def test_legacy_start_preserves_static_config(tmp_path, monkeypatch):
    calls = launch(monkeypatch, configuration(tmp_path, tenant=""))
    assert launcher.main() == 0
    (_, call), = calls
    assert call["env"]["WMS_ACTIVE_WAREHOUSE_LIMIT"] == "9"
