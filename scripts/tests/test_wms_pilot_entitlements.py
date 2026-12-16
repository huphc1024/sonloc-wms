"""Verify that pilot startup applies only the matching tenant subscription."""

from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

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


@pytest.mark.parametrize("quota", [2, "invalid"])
def test_managed_start_validates_subscription_override(tmp_path, registered, monkeypatch, quota):
    with closing(sqlite3.connect(registered)) as db, db:
        db.execute("ALTER TABLE subscriptions ADD COLUMN active_warehouse_limit INTEGER")
        db.execute("UPDATE subscriptions SET active_warehouse_limit = ? WHERE tenant = 'alpha'", (quota,))
    calls = launch(monkeypatch, configuration(tmp_path), "--subscriptions-db", registered)
    if quota == 2:
        assert launcher.main() == 0
        assert calls[0][1]["env"]["WMS_ACTIVE_WAREHOUSE_LIMIT"] == "2"
    else:
        with pytest.raises(SystemExit):
            launcher.main()
        assert not calls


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


def test_managed_start_passes_only_the_matching_lifecycle(tmp_path, registered, monkeypatch):
    with closing(sqlite3.connect(registered)) as db, db:
        db.executescript("""
            ALTER TABLE subscriptions ADD COLUMN renewal_date TEXT;
            ALTER TABLE subscriptions ADD COLUMN grace_days INTEGER;
            ALTER TABLE subscriptions ADD COLUMN service_ended INTEGER DEFAULT 0;
            UPDATE subscriptions SET renewal_date = '2027-02-01', grace_days = 0 WHERE tenant = 'alpha';
            UPDATE subscriptions SET renewal_date = '2028-01-01', service_ended = 1 WHERE tenant = 'beta';
        """)
    calls = launch(monkeypatch, configuration(tmp_path), "--subscriptions-db", registered)
    assert launcher.main() == 0
    assert json.loads(calls[0][1]["env"]["WMS_SUBSCRIPTION_POLICY"]) == {
        "renewal_date": "2027-02-01", "grace_days": 0, "service_ended": False,
    }


@pytest.mark.parametrize("quota", [None, 2])
def test_compose_start_passes_api_only_overlay_and_waits(tmp_path, registered, monkeypatch, quota):
    if quota is not None:
        with closing(sqlite3.connect(registered)) as db, db:
            db.execute("ALTER TABLE subscriptions ADD COLUMN active_warehouse_limit INTEGER")
            db.execute("UPDATE subscriptions SET active_warehouse_limit = ? WHERE tenant = 'alpha'", (quota,))
    path = configuration(tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("FLASK_PORT=5511\n", ""), encoding="utf-8")
    local_calls = launch(monkeypatch, path, "--subscriptions-db", registered, "--compose")
    calls = []
    monkeypatch.setattr(launcher.subprocess, "run", lambda command, **kwargs:
                        calls.append((command, kwargs)) or SimpleNamespace(returncode=7))
    monkeypatch.setenv("COMPOSE_ENV_FILES", "unrelated.env")

    assert launcher.main() == 7
    assert not local_calls
    (command, kwargs), = calls
    assert command == ["docker", "compose", "-p", "wms-alpha",
                       "-f", str(SCRIPT.parents[1] / "docker-compose.pilot.yml"),
                       "-f", "-", "up", "--build", "--wait", "--wait-timeout", "120"]
    assert kwargs["env"]["PILOT_ENV_FILE"] == str(path.resolve())
    assert kwargs["env"]["COMPOSE_DISABLE_ENV_FILE"] == "1"
    assert "COMPOSE_ENV_FILES" not in kwargs["env"]
    assert json.loads(kwargs["input"]) == {"services": {"api": {"environment": {
        "WMS_PILOT_TENANT": "alpha", "WMS_PILOT_MANAGED": "1",
        "WMS_SERVICE_PLAN": "warehouse", "WMS_ACTIVE_WAREHOUSE_LIMIT": str(quota or 1),
    }}}}


def test_compose_unassigned_and_preview_never_call_docker(tmp_path, registered, monkeypatch):
    def unexpected_call(*args, **kwargs):
        pytest.fail("Docker called before validating the plan or during plan preview")
    monkeypatch.setattr(launcher.subprocess, "run", unexpected_call)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), str(configuration(tmp_path, tenant="beta")),
                                      "--subscriptions-db", str(registered), "--compose"])
    with pytest.raises(SystemExit) as error:
        launcher.main()
    assert error.value.code == 2

    monkeypatch.setattr(sys, "argv", [str(SCRIPT), str(configuration(tmp_path)),
                                      "--subscriptions-db", str(registered), "--compose", "--check-plan"])
    assert launcher.main() == 0


@pytest.mark.parametrize(("observed", "returncode", "message"), [
    ("expected", 0, "matches the assigned plan"),
    ("drift", 0, "active_warehouse_limit"),
    ("invalid", 0, "invalid plan report"),
    ("unavailable", 1, "tenant Admin token"),
])
def test_compose_verification_is_read_only(tmp_path, registered, monkeypatch, capsys,
                                         observed, returncode, message):
    env_file = configuration(tmp_path)
    launch(monkeypatch, env_file, "--subscriptions-db", registered, "--compose", "--verify-plan")
    monkeypatch.setenv("WMS_PILOT_VERIFY_TOKEN", "fixture-admin-token")
    expected = {"tenant": "alpha", "managed": True, "code": "warehouse", "active_warehouse_limit": 1}
    responses = {"expected": json.dumps(expected),
                 "drift": json.dumps({**expected, "active_warehouse_limit": 9}),
                 "invalid": "{}",
                 "unavailable": ""}

    def inspect(command, **kwargs):
        assert command == [
            "docker", "compose", "-p", "wms-alpha", "-f",
            str(SCRIPT.parents[1] / "docker-compose.pilot.yml"),
            "exec", "-T", "api", "python", "-c", command[11],
        ]
        assert "/api/admin/system-info" in command[11]
        assert "fixture-admin-token" not in command
        assert "WMS_PILOT_VERIFY_TOKEN" not in kwargs["env"]
        assert kwargs["input"] == "fixture-admin-token" and kwargs["timeout"] == 20
        assert kwargs["env"]["PILOT_ENV_FILE"] == str(env_file.resolve())
        return SimpleNamespace(stdout=responses[observed], returncode=returncode)

    monkeypatch.setattr(launcher.subprocess, "run", inspect)
    if observed == "expected":
        assert launcher.main() == 0
        assert message in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit) as error:
            launcher.main()
        assert error.value.code == 2
        assert message in capsys.readouterr().err


def test_compose_verification_requires_token_before_calling_docker(tmp_path, registered, monkeypatch, capsys):
    monkeypatch.delenv("WMS_PILOT_VERIFY_TOKEN", raising=False)
    launch(monkeypatch, configuration(tmp_path), "--subscriptions-db", registered, "--compose", "--verify-plan")
    def unexpected_call(*args, **kwargs):
        pytest.fail("Docker called without a token")
    monkeypatch.setattr(launcher.subprocess, "run", unexpected_call)
    with pytest.raises(SystemExit) as error:
        launcher.main()
    assert error.value.code == 2
    assert "WMS_PILOT_VERIFY_TOKEN" in capsys.readouterr().err
