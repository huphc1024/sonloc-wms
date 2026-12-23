"""Read the aggregate only from the registered tenant's local billing API."""
from contextlib import closing
from pathlib import Path
import re

from dotenv import dotenv_values
from flask import current_app

from services import saas_subscriptions as subscriptions
from services.tenant_operations import read_runtime, valid_monitor_token
from services.tenant_sales import SALES_PATH, month_bounds


class SalesUnavailable(Exception):
    pass


def read_sales(tenant, period):
    month_bounds(period, subscriptions.subscription_today())
    raw_root = current_app.config.get("WMS_SAAS_TENANT_ROOT")
    if not raw_root or not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", tenant):
        raise SalesUnavailable
    with closing(subscriptions.connect()) as registry:
        row = registry.execute("""
            SELECT o.api_port FROM tenant_onboarding o JOIN tenant_environments e USING (tenant)
            WHERE o.tenant=? AND o.status='ready' AND e.status='ready'
        """, (tenant,)).fetchone()
    port = row["api_port"] if row else None
    if type(port) is not int or not 1024 <= port <= 65535:
        raise SalesUnavailable
    path = Path(raw_root) / tenant / ".env"
    try:
        if not path.is_file() or path.resolve() != path:
            raise SalesUnavailable
        config = dotenv_values(path, interpolate=False)
    except (OSError, UnicodeError) as error:
        raise SalesUnavailable from error
    token = config.get("WMS_TENANT_BILLING_TOKEN")
    if (config.get("WMS_PILOT_TENANT") != tenant or config.get("FLASK_PORT") != str(port)
            or not valid_monitor_token(token)):
        raise SalesUnavailable
    status, report = read_runtime(port, token, f"{SALES_PATH}?period={period}")
    if (status != "reachable" or report.get("tenant") != tenant or report.get("period") != period
            or type(report.get("records")) is not int or type(report.get("excluded")) is not int
            or not 0 <= report["excluded"] <= report["records"]):
        raise SalesUnavailable
    amount = report.get("net_sales_vnd")
    if report["excluded"]:
        if amount is not None:
            raise SalesUnavailable
    elif type(amount) is not int or abs(amount) > 2**53 - 1:
        raise SalesUnavailable
    return {key: report[key] for key in ("period", "records", "excluded", "net_sales_vnd")}
