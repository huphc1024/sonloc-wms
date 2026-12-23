"""Provision a new WMS pilot database and its first administrator."""

import argparse
import os
from contextlib import closing
from getpass import getpass
from pathlib import Path
import re
import secrets
from uuid import uuid4
from sqlalchemy.engine import URL

import bcrypt
import psycopg2
from dotenv import dotenv_values
from psycopg2 import sql
from psycopg2.extensions import make_dsn

ROOT = Path(__file__).resolve().parents[1]


def private_file(path, flags):
    return os.open(path, flags, 0o600)


def initialize_database(dsn, admin_password):
    with closing(psycopg2.connect(dsn)) as db, db, db.cursor() as cursor:
        cursor.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
        password_hash = bcrypt.hashpw(admin_password.encode(), bcrypt.gensalt()).decode()
        cursor.execute(
            """
            INSERT INTO users (username, password_hash, full_name, role,
                               must_change_password, external_id)
            VALUES ('admin', %s, 'WMS Administrator', 'ADMIN', true, %s)
            """,
            (password_hash, str(uuid4())),
        )


def provision(tenant, api_port, output, settings, db_password, admin_password, *, onboarding=False):
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", tenant):
        raise ValueError("Use 2–31 lowercase letters, digits or underscores, starting with a letter.")
    if not 1024 <= api_port <= 65535:
        raise ValueError("API port must be between 1024 and 65535.")
    output = output.resolve()
    if output == ROOT or ROOT in output.parents:
        raise ValueError("Store credentials outside the repository.")
    if output.exists():
        raise ValueError("Output directory already exists.")
    if not 12 <= len(admin_password.encode()) <= 72:
        raise ValueError("WMS admin password must be 12–72 UTF-8 bytes.")
    name = f"wms_pilot_{tenant}"
    password = secrets.token_hex(32)
    host = settings.get("POSTGRES_HOST") or "127.0.0.1"
    port = settings.get("POSTGRES_PORT") or "5432"
    user = settings.get("POSTGRES_SUPERUSER") or "postgres"
    dsn = make_dsn(host=host, port=port, dbname=name, user=name, password=password)
    created_role = created_db = created_output = False
    try:
        with closing(psycopg2.connect(host=host, port=port, dbname="postgres", user=user, password=db_password)) as control:
            control.autocommit = True
            with control.cursor() as cursor:
                try:
                    cursor.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(sql.Identifier(name)), (password,))
                    created_role = True
                    cursor.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(name), sql.Identifier(name)))
                    created_db = True
                    cursor.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
                    initialize_database(dsn, admin_password)
                    output.mkdir(mode=0o700)
                    created_output = True
                    with open(output / ".env", "x", encoding="utf-8", opener=private_file) as config:
                        for key, value in {
                            "DATABASE_URL": URL.create("postgresql", name, password, host, int(port), name).render_as_string(hide_password=False),
                            "API_BIND_HOST": "127.0.0.1",
                            "FLASK_PORT": api_port,
                            "JWT_SECRET": secrets.token_hex(32),
                            "SENTRY_TOKEN_PEPPER": secrets.token_hex(32),
                            "SENTRY_ENCRYPTION_KEY": secrets.token_urlsafe(32) + "=",
                            "DISPATCHER_ENABLED": "false",
                            "WMS_PILOT_TENANT": tenant,
                            "WMS_SERVICE_PLAN": "warehouse",
                            "WMS_ACTIVE_WAREHOUSE_LIMIT": "1",
                            **({
                                "WMS_DELIVERY_TRIPS_ENABLED": "1",
                                "WMS_TENANT_MONITOR_TOKEN": secrets.token_urlsafe(32),
                                "WMS_TENANT_BILLING_TOKEN": secrets.token_urlsafe(32),
                            } if onboarding else {}),
                            "CELERY_BROKER_URL": "",
                            "CELERY_RESULT_BACKEND": "",
                            "PYTHON_DOTENV_DISABLED": "1",
                        }.items():
                            config.write(f"{key}={value}\n")
                    if onboarding:
                        with open(output / "admin-initial.txt", "x", encoding="utf-8", opener=private_file) as credentials:
                            credentials.write(admin_password + "\n")
                        with open(output / "provisioned", "x", encoding="ascii", opener=private_file) as receipt:
                            receipt.write(f"{tenant}\n{api_port}\n")
                except (OSError, psycopg2.Error):
                    if created_output:
                        for filename in ("provisioned", "admin-initial.txt", ".env"):
                            (output / filename).unlink(missing_ok=True)
                        output.rmdir()
                    if created_db:
                        cursor.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
                    if created_role:
                        cursor.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))
                    raise
    except (OSError, psycopg2.Error) as error:
        raise ValueError(f"Pilot provisioning failed ({type(error).__name__}).") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant")
    parser.add_argument("--api-port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Private directory outside the repo")
    parser.add_argument("--maintenance-env", type=Path, help="Optional local PostgreSQL admin configuration")
    args = parser.parse_args()
    settings = dotenv_values(args.maintenance_env, interpolate=False) if args.maintenance_env else {}
    db_password = settings.get("POSTGRES_SUPERUSER_PASSWORD") or getpass("PostgreSQL admin password: ")
    admin_password = getpass("New WMS admin password: ")
    try:
        provision(args.tenant, args.api_port, args.output, settings, db_password, admin_password)
    except ValueError as error:
        parser.error(str(error))
    print(f"Created pilot {args.tenant} on API port {args.api_port}.")


if __name__ == "__main__":
    main()
