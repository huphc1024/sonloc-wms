"""Start a provisioned pilot API using its own configuration and assigned plan."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"DATABASE_URL", "JWT_SECRET", "SENTRY_TOKEN_PEPPER", "SENTRY_ENCRYPTION_KEY"}


def resolve_subscription(config, subscriptions_db):
    sys.path.insert(0, str(ROOT / "api"))
    from services.saas_plans import MAX_ACTIVE_WAREHOUSE_LIMIT, SERVICE_PLANS, validate_pilot_tenant

    tenant = config.get("WMS_PILOT_TENANT") or ""
    validate_pilot_tenant(tenant, config["DATABASE_URL"])
    if config.get("WMS_SAAS_DATABASE") or config.get("WMS_SAAS_OPERATOR_IDS"):
        raise ValueError("Managed tenant API cannot also run the shared SaaS operator console.")

    try:
        uri = subscriptions_db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(subscriptions)")}
            quota_column = "active_warehouse_limit" if "active_warehouse_limit" in columns else "NULL"
            renewal_column = "renewal_date" if "renewal_date" in columns else "NULL"
            grace_column = "grace_days" if "grace_days" in columns else "NULL"
            ended_column = "service_ended" if "service_ended" in columns else "0"
            row = db.execute(
                f"SELECT plan_code, revision, {quota_column}, {renewal_column}, {grace_column}, {ended_column} "
                "FROM subscriptions WHERE tenant = ?", (tenant,)
            ).fetchone()
    except (OSError, sqlite3.Error):
        raise ValueError("Cannot read the subscription registry. Check the path and operator schema.") from None
    if not row or not row[0]:
        raise ValueError(f"Tenant {tenant} has no assigned subscription plan.")
    plan = SERVICE_PLANS.get(row[0])
    if plan is None:
        raise ValueError(f"Tenant {tenant} has an unsupported subscription plan.")
    quota = row[2]
    if quota is None:
        quota = plan.default_active_warehouse_limit
    if type(quota) is not int or not 1 <= quota <= MAX_ACTIVE_WAREHOUSE_LIMIT:
        raise ValueError(f"Tenant {tenant} has an invalid warehouse limit.")
    lifecycle = {
        "WMS_SUBSCRIPTION_POLICY": json.dumps(
            {"renewal_date": row[3], "grace_days": row[4], "service_ended": bool(row[5])},
            separators=(",", ":"),
        ) if row[4] is not None or row[5] else "",
    } if row[3] is not None else {}
    return tenant, plan, row[1], quota, lifecycle


def compose_target(config_path, tenant):
    command = ["docker", "compose", "-p", f"wms-{tenant}", "-f", str(ROOT / "docker-compose.pilot.yml")]
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"COMPOSE_ENV_FILES", "COMPOSE_REMOVE_ORPHANS", "WMS_PILOT_VERIFY_TOKEN"}}
    env.update(COMPOSE_DISABLE_ENV_FILE="1", PILOT_ENV_FILE=str(config_path.resolve()))
    return command, env


def start_compose(config_path, tenant, entitlements):
    command, env = compose_target(config_path, tenant)
    overlay = {"services": {"api": {"environment": entitlements}}}
    return subprocess.run(
        [*command, "-f", "-", "up", "--build", "--wait", "--wait-timeout", "120"],
        cwd=ROOT, env=env, input=json.dumps(overlay), text=True, check=False,
    ).returncode


def verify_compose_plan(config_path, tenant, entitlements):
    token = os.getenv("WMS_PILOT_VERIFY_TOKEN", "").strip()
    if not token:
        raise ValueError("Set WMS_PILOT_VERIFY_TOKEN to a current tenant Admin token.")
    command, env = compose_target(config_path, tenant)
    expected = {
        "tenant": tenant,
        "managed": True,
        "code": entitlements["WMS_SERVICE_PLAN"],
        "active_warehouse_limit": int(entitlements["WMS_ACTIVE_WAREHOUSE_LIMIT"]),
    }
    probe = """import http.client
import json
import sys

headers = {"Authorization": "Bearer " + sys.stdin.read().strip()}
connection = http.client.HTTPConnection("127.0.0.1", 5000, timeout=3)
try:
    connection.request("GET", "/api/admin/system-info", headers=headers)
    response = connection.getresponse()
    if response.status != 200:
        sys.exit(1)
    print(json.dumps(json.load(response).get("service_plan")))
finally:
    connection.close()
"""
    try:
        result = subprocess.run(
            [*command, "exec", "-T", "api", "python", "-c", probe],
            cwd=ROOT, env=env, input=token, capture_output=True, text=True, timeout=20, check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Timed out checking the Compose tenant API.") from None
    if result.returncode:
        raise ValueError("Cannot verify the Compose tenant API. Check API availability and the tenant Admin token.")
    try:
        active = json.loads(result.stdout)
    except ValueError:
        raise ValueError("Compose tenant API returned an invalid plan report.") from None
    if not isinstance(active, dict) or not expected.keys() <= active.keys():
        raise ValueError("Compose tenant API returned an invalid plan report.")
    differences = [key for key, value in expected.items() if active[key] != value]
    if differences:
        raise ValueError(
            "Running Compose API differs from the assigned plan ("
            + ", ".join(differences) + "). Run again without --verify-plan to synchronize."
        )
    print(f"Verified: running Compose API for {tenant} matches the assigned plan.", flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--subscriptions-db", type=Path, help="Read the tenant's plan from the operator SQLite registry.")
    parser.add_argument("--compose", action="store_true", help="Apply the assigned plan and start the Docker Compose pilot.")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--check-plan", action="store_true", help="Validate the assigned plan and exit without starting API.")
    checks.add_argument("--verify-plan", action="store_true", help="Check the running Compose API without restarting it.")
    args = parser.parse_args()
    if not args.config.is_file():
        parser.error("Pilot configuration file does not exist.")
    if args.verify_plan and not args.compose:
        parser.error("--verify-plan requires --compose.")
    if args.subscriptions_db is None and (args.check_plan or args.compose):
        parser.error("--check-plan and --compose require --subscriptions-db.")
    config = dotenv_values(args.config, interpolate=False)
    required = REQUIRED if args.compose else REQUIRED | {"FLASK_PORT"}
    if any(not config.get(key) for key in required):
        parser.error("Pilot configuration is incomplete.")

    if args.subscriptions_db is not None:
        try:
            tenant, plan, revision, quota, lifecycle = resolve_subscription(config, args.subscriptions_db)
        except ValueError as error:
            parser.error(str(error))
        entitlements = {
            "WMS_PILOT_TENANT": tenant,
            "WMS_PILOT_MANAGED": "1",
            "WMS_SERVICE_PLAN": plan.code,
            "WMS_ACTIVE_WAREHOUSE_LIMIT": str(quota),
            **lifecycle,
        }
        print(
            f"Tenant {tenant}: plan {plan.code}, subscription revision {revision}, "
            f"active warehouse limit {quota}.",
            flush=True,
        )
        if args.check_plan:
            return 0
        if args.compose:
            try:
                if args.verify_plan:
                    return verify_compose_plan(args.config, tenant, entitlements)
                return start_compose(args.config, tenant, entitlements)
            except FileNotFoundError:
                parser.error("Docker CLI is required for the Compose pilot.")
            except ValueError as error:
                parser.error(str(error))
        config.pop("WMS_SUBSCRIPTION_POLICY", None)
        config.update(entitlements)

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
