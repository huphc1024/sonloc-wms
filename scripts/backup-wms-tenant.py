"""Publish a verified PostgreSQL dump for one managed tenant."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from dotenv import dotenv_values
import psycopg2
from psycopg2.extensions import parse_dsn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from services.saas_plans import validate_pilot_tenant
from services.tenant_operations import record_backup


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def pg_tool(directory, name, args, env):
    path = directory / (name + (".exe" if os.name == "nt" else ""))
    result = subprocess.run([str(path), *map(str, args)], env=env, check=False,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3600)
    if result.returncode:
        raise ValueError(f"{name} failed with exit code {result.returncode}.")


def backup(db, tenant, dsn, destination, pg_bin):
    validate_pilot_tenant(tenant, dsn)
    if not db.execute("""
        SELECT 1 FROM tenant_environments e JOIN tenant_onboarding o USING (tenant)
        WHERE e.tenant=? AND e.status='ready' AND o.status='ready'
    """, (tenant,)).fetchone():
        raise ValueError("Tenant is not ready in the operations registry.")
    settings = parse_dsn(dsn)
    if (settings.get("host") != "127.0.0.1" or not settings.get("port", "").isdigit()
            or not settings.get("user") or not settings.get("password")
            or settings.keys() - {"host", "port", "user", "password", "dbname"}):
        raise ValueError("Use an explicit loopback PostgreSQL URL for the backup account.")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}
    env.update(PGPASSWORD=settings["password"], PGCONNECT_TIMEOUT="5")
    with closing(psycopg2.connect(**settings, connect_timeout=5)) as connection, connection.cursor() as cursor:
        connection.set_session(isolation_level="REPEATABLE READ", readonly=True)
        cursor.execute("SELECT current_database(), session_user, inet_server_port(), pg_export_snapshot()")
        database, user, port, snapshot = cursor.fetchone()
        if (database, user, str(port)) != (settings["dbname"], settings["user"], settings["port"]):
            raise ValueError("PostgreSQL source does not match the backup configuration.")
        cursor.execute("SELECT transaction_timestamp()")
        verification_time = cursor.fetchone()[0].astimezone(timezone.utc)
        reference = f"pg-{verification_time:%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
        tenant_directory = destination / tenant
        if tenant_directory.resolve() != tenant_directory:
            raise ValueError("Tenant backup directory must not redirect elsewhere.")
        tenant_directory.mkdir(exist_ok=True)
        # Keep an incomplete dump out of the set of published backups.
        with TemporaryDirectory(prefix=".pending-", dir=tenant_directory) as staging:
            staging_path = Path(staging)
            dump = staging_path / "tenant.dump"
            pg_tool(pg_bin, "pg_dump", [
                "--host", settings["host"], "--port", settings["port"], "--username", user,
                "--dbname", database, "--no-password", "--format=custom", "--snapshot", snapshot, "--file", dump,
            ], env)
            pg_tool(pg_bin, "pg_restore", ["--list", dump], env)
            manifest = {
                "tenant": tenant, "database": database,
                "recovery_point_utc": verification_time.isoformat(timespec="microseconds"),
                "reference": reference, "scope": "postgresql",
                "file": dump.name, "bytes": dump.stat().st_size, "sha256": digest(dump),
            }
            (staging_path / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            published = tenant_directory / reference
            staging_path.rename(published)
    if digest(published / dump.name) != manifest["sha256"]:
        raise ValueError("Published backup failed its checksum. The registry was not updated.")
    record_backup(db, tenant, manifest["recovery_point_utc"], reference)
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant")
    for option in ("registry", "config", "destination", "pg-bin"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    try:
        destination = args.destination.resolve(strict=True)
        config = args.config.resolve(strict=True)
        if (not destination.is_dir() or any(path == ROOT or ROOT in path.parents for path in (destination, config))):
            raise ValueError("Use private config and backup locations outside the repository.")
        dsn = dotenv_values(config, interpolate=False).get("DATABASE_URL") or ""
        with closing(sqlite3.connect(args.registry.resolve().as_uri() + "?mode=rw", uri=True)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            reference = backup(db, args.tenant, dsn, destination, args.pg_bin.resolve(strict=True))
        print(f"{args.tenant}: verified PostgreSQL backup {reference}")
    except (OSError, sqlite3.Error, psycopg2.Error, subprocess.TimeoutExpired) as error:
        parser.error(f"Backup failed ({type(error).__name__}).")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
