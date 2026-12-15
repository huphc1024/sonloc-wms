"""Start a provisioned pilot API using its own configuration and assigned plan."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from dotenv import dotenv_values
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"DATABASE_URL", "JWT_SECRET", "SENTRY_TOKEN_PEPPER", "SENTRY_ENCRYPTION_KEY", "FLASK_PORT"}


def resolve_subscription(config, subscriptions_db):
    sys.path.insert(0, str(ROOT / "api"))
    from services.saas_plans import SERVICE_PLANS

    tenant = config.get("WMS_PILOT_TENANT") or ""
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", tenant):
        raise ValueError("Set WMS_PILOT_TENANT to the provisioned tenant code.")
    try:
        database = make_url(config["DATABASE_URL"])
    except ArgumentError:
        raise ValueError("Pilot DATABASE_URL is invalid.") from None
    if database.get_backend_name() != "postgresql" or database.database != f"wms_pilot_{tenant}":
        raise ValueError("Pilot database name does not match WMS_PILOT_TENANT.")
    if config.get("WMS_SAAS_DATABASE") or config.get("WMS_SAAS_OPERATOR_IDS"):
        raise ValueError("Managed tenant API cannot also run the shared SaaS operator console.")

    try:
        uri = subscriptions_db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            row = db.execute(
                "SELECT plan_code, revision FROM subscriptions WHERE tenant = ?", (tenant,)
            ).fetchone()
    except (OSError, sqlite3.Error):
        raise ValueError("Cannot read the subscription registry. Check the path and operator schema.") from None
    if not row or not row[0]:
        raise ValueError(f"Tenant {tenant} has no assigned subscription plan.")
    plan = SERVICE_PLANS.get(row[0])
    if plan is None:
        raise ValueError(f"Tenant {tenant} has an unsupported subscription plan.")
    return tenant, plan, row[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--subscriptions-db", type=Path, help="Read the tenant's plan from the operator SQLite registry.")
    parser.add_argument("--check-plan", action="store_true", help="Validate the assigned plan and exit without starting API.")
    args = parser.parse_args()
    if not args.config.is_file():
        parser.error("Pilot configuration file does not exist.")
    if args.check_plan and args.subscriptions_db is None:
        parser.error("--check-plan requires --subscriptions-db.")
    config = dotenv_values(args.config, interpolate=False)
    if any(not config.get(key) for key in REQUIRED):
        parser.error("Pilot configuration is incomplete.")

    if args.subscriptions_db is not None:
        try:
            tenant, plan, revision = resolve_subscription(config, args.subscriptions_db)
        except ValueError as error:
            parser.error(str(error))
        config.update(
            WMS_SERVICE_PLAN=plan.code,
            WMS_ACTIVE_WAREHOUSE_LIMIT=str(plan.default_active_warehouse_limit),
        )
        print(
            f"Tenant {tenant}: plan {plan.code}, subscription revision {revision}, "
            f"active warehouse limit {plan.default_active_warehouse_limit}.",
            flush=True,
        )
        if args.check_plan:
            return 0

    environment = {
        key: value for key, value in os.environ.items()
        if key.lower() in {"path", "systemroot", "windir", "temp", "tmp"}
    }
    environment.update({key: value for key, value in config.items() if value is not None})
    environment.update(PYTHON_DOTENV_DISABLED="1", API_BIND_HOST="127.0.0.1")
    return subprocess.call(
        [sys.executable, "-m", "flask", "--app", "app:create_app", "run",
         "--host", "127.0.0.1", "--port", config["FLASK_PORT"]],
        cwd=ROOT / "api",
        env=environment,
    )


if __name__ == "__main__":
    raise SystemExit(main())
