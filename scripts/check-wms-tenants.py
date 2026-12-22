"""Check the managed tenant APIs on this Ops host and update the operator's registry."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from services.tenant_operations import record_probe


def monitor_token(root, tenant, port):
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", tenant) or not isinstance(port, int) or not 1024 <= port <= 65535:
        return None
    path = root / tenant / ".env"
    try:
        if not path.is_file() or path.resolve() != path:
            return None
        config = dotenv_values(path, interpolate=False)
    except (OSError, UnicodeError):
        return None
    if config.get("WMS_PILOT_TENANT") != tenant or config.get("FLASK_PORT") != str(port):
        return None
    return config.get("WMS_TENANT_MONITOR_TOKEN")


def ready_tenants(db):
    return db.execute("""
        SELECT e.tenant, o.api_port FROM tenant_environments e
        JOIN tenant_onboarding o USING (tenant)
        WHERE e.status='ready' AND o.status='ready' ORDER BY e.tenant
    """).fetchall()


def run_checks(db, root):
    results = {}
    for tenant, port in ready_tenants(db):
        token = monitor_token(root, tenant, port)
        results[tenant] = record_probe(db, tenant, port, token, scheduled=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--check-config", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_dir() or root == ROOT or ROOT in root.parents:
        parser.error("Use an existing private provisioning directory outside the repository.")
    try:
        with closing(sqlite3.connect(args.registry.resolve().as_uri() + "?mode=rw", uri=True)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("SELECT scheduled_checked_at, scheduled_probe_status FROM tenant_operations LIMIT 0")
            if args.check_config:
                print(f"Registry ready. Tenants eligible for monitoring: {len(ready_tenants(db))}.")
                return
            for tenant, status in run_checks(db, root).items():
                print(f"{tenant}: {status}")
    except sqlite3.Error as error:
        parser.error(f"Monitoring registry unavailable ({type(error).__name__}). Start the updated operator API first.")


if __name__ == "__main__":
    main()
