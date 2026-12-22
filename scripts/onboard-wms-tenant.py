"""Provision a queued tenant on the local host and verify its running API."""
import argparse
from contextlib import closing
from getpass import getpass
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys

from dotenv import dotenv_values


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "api"))
from services.saas_plans import validate_pilot_tenant
from services.saas_subscriptions import effective_warehouse_limit, record_environment_history
from services.tenant_operations import read_runtime, record_backup, record_probe, runtime_version


def provisioner():
    spec = spec_from_file_location("provision_wms_pilot", HERE / "provision-wms-pilot.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.provision


def provision_tenant(db, tenant, output, port, maintenance):
    if not 1024 <= port <= 65535:
        raise ValueError("API port must be between 1024 and 65535.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT status, api_port FROM tenant_onboarding WHERE tenant=?", (tenant,)).fetchone()
        if row is None:
            raise ValueError("Request onboarding in the operator console first.")
        if row["status"] != "requested":
            if row["api_port"] != port:
                raise ValueError("This tenant was provisioned on a different port.")
            return row["status"]
        if db.execute("SELECT 1 FROM tenant_onboarding WHERE api_port=?", (port,)).fetchone():
            raise ValueError("This API port belongs to another onboarding request.")
        receipt = f"{tenant}\n{port}\n"
        if output.exists():
            if not (output / "provisioned").is_file() or (output / "provisioned").read_text(encoding="ascii") != receipt:
                raise ValueError("The output exists without a matching receipt. Inspect it before retrying.")
            config = dotenv_values(output / ".env", interpolate=False)
            validate_pilot_tenant(tenant, config.get("DATABASE_URL", ""))
            if config.get("WMS_PILOT_TENANT") != tenant or config.get("FLASK_PORT") != str(port):
                raise ValueError("Provisioning receipt and configuration disagree.")
        else:
            settings = dotenv_values(maintenance, interpolate=False)
            password = settings.get("POSTGRES_SUPERUSER_PASSWORD") or getpass("PostgreSQL admin password: ")
            provisioner()(tenant, port, output, settings, password, secrets.token_urlsafe(24), onboarding=True)
        db.execute("UPDATE tenant_onboarding SET status='provisioned', api_port=? WHERE tenant=?", (port, tenant))
        return "provisioned"


def admin_token():
    token = os.getenv("WMS_PILOT_VERIFY_TOKEN", "").strip() or getpass("Tenant Admin token: ").strip()
    if not token:
        raise ValueError("An Admin token is required.")
    return token


def verify_tenant(db, tenant):
    row = db.execute("""
        SELECT o.status AS onboarding_status, o.api_port, o.requested_by, s.plan_code, s.active_warehouse_limit
          FROM tenant_onboarding o JOIN subscriptions s USING (tenant) WHERE o.tenant=?
    """, (tenant,)).fetchone()
    if not row or row["onboarding_status"] == "requested":
        raise ValueError("Provision this tenant before verifying.")
    if row["onboarding_status"] == "ready":
        return "ready"
    probe_status, report = read_runtime(row["api_port"], admin_token())
    if probe_status == "unavailable":
        raise ValueError("Cannot verify the running tenant API.") from None
    expected = {"tenant": tenant, "managed": True, "code": row["plan_code"],
                "active_warehouse_limit": effective_warehouse_limit(row)}
    if not isinstance(report, dict) or report.get("service_plan") != expected:
        raise ValueError("API did not confirm tenant, plan and quota. Check the Admin session and launcher.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT * FROM subscriptions WHERE tenant=?", (tenant,)).fetchone()
        if current["plan_code"] != row["plan_code"] or current["active_warehouse_limit"] != row["active_warehouse_limit"]:
            raise ValueError("The subscription changed during verification. Retry after synchronization.")
        if db.execute("UPDATE tenant_onboarding SET status='ready' WHERE tenant=? AND status='provisioned'", (tenant,)).rowcount:
            env = db.execute("SELECT * FROM tenant_environments WHERE tenant=?", (tenant,)).fetchone()
            fields = ("company_name", "environment", "status", "admin_url", "portal_url", "app_version", "schema_version")
            previous = {field: env[field] for field in fields}
            version = runtime_version(report)
            updated = {**previous, "status": "ready", "app_version": version}
            db.execute("UPDATE tenant_environments SET status='ready', app_version=?, revision=revision+1 WHERE tenant=?",
                       (version, tenant))
            record_environment_history(db, tenant, row["requested_by"], previous, updated, "Tenant API verified")
    return "ready"


def check_runtime(db, tenant):
    row = db.execute("SELECT api_port FROM tenant_onboarding WHERE tenant=? AND status='ready'", (tenant,)).fetchone()
    if not row:
        raise ValueError("Verify the onboarding before checking this tenant.")
    return record_probe(db, tenant, row["api_port"], admin_token())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant")
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    setup = actions.add_parser("provision")
    setup.add_argument("--api-port", type=int, required=True)
    setup.add_argument("--maintenance-env", type=Path, required=True)
    actions.add_parser("verify")
    actions.add_parser("check-runtime")
    backup = actions.add_parser("record-backup")
    backup.add_argument("--verified-at", required=True)
    backup.add_argument("--reference", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", args.tenant):
        parser.error("Invalid tenant code.")
    root = args.root.resolve()
    if not root.is_dir() or root == ROOT or ROOT in root.parents:
        parser.error("Use an existing private directory outside the repository.")
    output = root / args.tenant
    if output.resolve() != output:
        parser.error("Tenant directory must not point outside its expected location.")
    try:
        with closing(sqlite3.connect(args.registry.resolve().as_uri() + "?mode=rw", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if args.action == "provision":
                if not args.maintenance_env.is_file():
                    raise ValueError("PostgreSQL maintenance configuration does not exist.")
                status = provision_tenant(db, args.tenant, output, args.api_port, args.maintenance_env)
            elif args.action == "verify":
                status = verify_tenant(db, args.tenant)
            elif args.action == "check-runtime":
                status = check_runtime(db, args.tenant)
            else:
                status = record_backup(db, args.tenant, args.verified_at, args.reference)
    except (sqlite3.Error, OSError, UnicodeError) as error:
        parser.error(f"Onboarding failed ({type(error).__name__}).")
    except ValueError as error:
        parser.error(str(error))
    print(f"Tenant {args.tenant}: {status}.")
    if status in {"unavailable", "unverified"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
