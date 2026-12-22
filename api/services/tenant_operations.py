"""Runtime observations and current warnings for the SaaS operator."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection, HTTPException
import json
import re


MONITOR_PATH = "/api/tenant-monitor"
CHECK_MAX_AGE = timedelta(minutes=45)
BACKUP_MAX_AGE = timedelta(hours=24)


def valid_monitor_token(token):
    return isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token) is not None


def read_runtime(port, token, path="/api/admin/system-info"):
    try:
        with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
            connection.request("GET", path, headers={"Authorization": f"Bearer {token}"})
            response = connection.getresponse()
            if response.status != 200:
                return ("unavailable" if response.status >= 500 else "unverified"), {}
            payload = response.read(8193)
            if len(payload) > 8192:
                return "unverified", {}
            report = json.loads(payload)
            return ("reachable", report) if isinstance(report, dict) else ("unverified", {})
    except (OSError, HTTPException):
        return "unavailable", {}
    except ValueError:
        return "unverified", {}


def runtime_version(report):
    version = report.get("version")
    return version if isinstance(version, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+~-]{0,79}", version) else None


def record_probe(db, tenant, port, token, *, scheduled=False):
    checked_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    if scheduled and not valid_monitor_token(token):
        status, report = "unconfigured", {}
    elif scheduled:
        status, report = read_runtime(port, token, MONITOR_PATH)
    else:
        status, report = read_runtime(port, token)

    plan = report.get("service_plan")
    code, limit, version = None, None, None
    if status == "reachable":
        if not isinstance(plan, dict) or plan.get("tenant") != tenant or plan.get("managed") is not True:
            status = "unverified"
        else:
            code, limit, version = plan.get("code"), plan.get("active_warehouse_limit"), runtime_version(report)
            if (not isinstance(code, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", code)
                    or type(limit) is not int or not 1 <= limit <= 2147483647 or not version):
                status = "unverified"
    if status != "reachable":
        code, limit, version = None, None, None
    with db:
        db.execute("""
            INSERT INTO tenant_operations (tenant, checked_at, probe_status, runtime_version, runtime_plan, runtime_warehouse_limit)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (tenant) DO UPDATE SET
                checked_at=excluded.checked_at, probe_status=excluded.probe_status,
                runtime_version=excluded.runtime_version, runtime_plan=excluded.runtime_plan,
                runtime_warehouse_limit=excluded.runtime_warehouse_limit
            WHERE tenant_operations.checked_at IS NULL OR excluded.checked_at > tenant_operations.checked_at
        """, (tenant, checked_at, status, version, code, limit))
        if scheduled:
            db.execute("""
                UPDATE tenant_operations SET scheduled_checked_at=?, scheduled_probe_status=?
                WHERE tenant=? AND (scheduled_checked_at IS NULL OR scheduled_checked_at<?)
            """, (checked_at, status, tenant, checked_at))
    return status


def current_alerts(environment, now):
    if environment["status"] != "ready" or environment["onboarding_status"] != "ready":
        return []
    alerts = []
    scheduled_at = environment["scheduled_checked_at"]
    if not scheduled_at or now - datetime.fromisoformat(scheduled_at) > CHECK_MAX_AGE:
        alerts.append("monitor_stale")
    elif environment["scheduled_probe_status"] in {"unconfigured", "unavailable", "unverified"}:
        alerts.append(environment["scheduled_probe_status"])
    elif environment["plan_in_sync"] is False:
        alerts.append("plan_mismatch")

    backup_at = environment["backup_verified_at"]
    if not backup_at:
        alerts.append("backup_missing")
    elif now - datetime.fromisoformat(backup_at) > BACKUP_MAX_AGE:
        alerts.append("backup_overdue")
    return alerts
