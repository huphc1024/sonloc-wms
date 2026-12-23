"""Storage and permissions for the Sơn Lộc service operator."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3

from flask import current_app, g
from sqlalchemy import text
from services.saas_plans import SERVICE_PLANS

from services.subscription_lifecycle import subscription_lifecycle, subscription_today
from services.tenant_operations import current_alerts


class SubscriptionQuotaRequiresPlan(ValueError):
    pass


class SubscriptionPlanChangeRequired(ValueError):
    pass


def can_manage_subscriptions():
    operators = current_app.config["WMS_SAAS_OPERATOR_IDS"]
    if not operators or g.current_user.get("role") != "ADMIN":
        return False
    row = g.db.execute(
        text("SELECT external_id FROM users WHERE user_id = :id AND is_active IS TRUE AND role = 'ADMIN'"),
        {"id": g.current_user["user_id"]},
    ).first()
    return row is not None and str(row.external_id) in operators


def initialize_subscription_database(path):
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS subscriptions (
                tenant TEXT PRIMARY KEY,
                renewal_date TEXT NOT NULL,
                payment_status TEXT NOT NULL CHECK (payment_status IN ('pending','paid','failed')),
                revision INTEGER NOT NULL,
                plan_code TEXT,
                active_warehouse_limit INTEGER CHECK (active_warehouse_limit BETWEEN 1 AND 2147483647)
            );
            CREATE TABLE IF NOT EXISTS subscription_history (
                id INTEGER PRIMARY KEY,
                tenant TEXT NOT NULL REFERENCES subscriptions(tenant),
                changed_at TEXT NOT NULL,
                operator TEXT NOT NULL,
                previous TEXT,
                current TEXT NOT NULL,
                note TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS subscription_history_tenant
                ON subscription_history(tenant, id DESC);
            CREATE TABLE IF NOT EXISTS subscription_plan_changes (
                tenant TEXT PRIMARY KEY REFERENCES subscriptions(tenant),
                plan_code TEXT NOT NULL,
                active_warehouse_limit INTEGER CHECK (active_warehouse_limit BETWEEN 1 AND 2147483647),
                effective_date TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('scheduled','awaiting_sync','applied')),
                requested_by TEXT NOT NULL,
                applied_revision INTEGER
            );
            CREATE TABLE IF NOT EXISTS renewal_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant TEXT NOT NULL REFERENCES subscriptions(tenant),
                order_code INTEGER NOT NULL UNIQUE,
                amount_vnd INTEGER NOT NULL CHECK (amount_vnd > 0),
                next_renewal_date TEXT NOT NULL,
                previous_renewal_date TEXT NOT NULL,
                revision INTEGER NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                link_id TEXT UNIQUE,
                currency TEXT CHECK (currency = 'VND'),
                checkout_url TEXT,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','paid','needs_review','expired','cancelled')),
                create_until INTEGER,
                last_error TEXT,
                confirmed_at TEXT,
                amount_paid INTEGER
            );
            CREATE UNIQUE INDEX IF NOT EXISTS renewal_payments_open
                ON renewal_payments(tenant) WHERE status = 'pending';
            CREATE INDEX IF NOT EXISTS renewal_payments_latest ON renewal_payments(tenant, id DESC);
            CREATE TABLE IF NOT EXISTS renewal_discount_policies (
                tenant TEXT PRIMARY KEY REFERENCES subscriptions(tenant),
                discount_bps INTEGER NOT NULL CHECK (discount_bps BETWEEN 0 AND 10000)
            );
            CREATE TABLE IF NOT EXISTS renewal_pricing_policies (
                tenant TEXT PRIMARY KEY REFERENCES subscriptions(tenant),
                mode TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK (revision > 0),
                fixed_vnd INTEGER,
                rate_bps INTEGER,
                CHECK ((mode = 'fixed' AND fixed_vnd IS NOT NULL
                        AND fixed_vnd BETWEEN 1 AND 9007199254740991 AND rate_bps IS NULL)
                    OR (mode = 'revenue' AND rate_bps IS NOT NULL
                        AND rate_bps BETWEEN 1 AND 10000 AND fixed_vnd IS NULL))
            );
            CREATE TABLE IF NOT EXISTS tenant_environments (
                tenant TEXT PRIMARY KEY,
                company_name TEXT NOT NULL,
                environment TEXT NOT NULL CHECK (environment IN ('pilot','staging','production')),
                status TEXT NOT NULL CHECK (status IN ('planned','ready','suspended','retired')),
                admin_url TEXT,
                portal_url TEXT,
                app_version TEXT,
                schema_version TEXT,
                revision INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tenant_environment_history (
                id INTEGER PRIMARY KEY,
                tenant TEXT NOT NULL REFERENCES tenant_environments(tenant),
                changed_at TEXT NOT NULL,
                operator TEXT NOT NULL,
                previous TEXT,
                current TEXT NOT NULL,
                note TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tenant_operations (
                tenant TEXT PRIMARY KEY REFERENCES tenant_environments(tenant),
                checked_at TEXT,
                probe_status TEXT,
                runtime_version TEXT,
                runtime_plan TEXT,
                runtime_warehouse_limit INTEGER,
                backup_verified_at TEXT,
                backup_reference TEXT,
                scheduled_checked_at TEXT,
                scheduled_probe_status TEXT
            );
            CREATE INDEX IF NOT EXISTS tenant_environment_history_tenant
                ON tenant_environment_history(tenant, id DESC);
            CREATE TABLE IF NOT EXISTS tenant_onboarding (
                tenant TEXT PRIMARY KEY REFERENCES tenant_environments(tenant),
                plan_code TEXT NOT NULL,
                renewal_date TEXT NOT NULL,
                requested_by TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('requested','provisioned','ready')),
                api_port INTEGER UNIQUE CHECK (api_port BETWEEN 1024 AND 65535)
            );
        """)
        columns = {row[1] for row in db.execute("PRAGMA table_info(subscriptions)")}
        if "plan_code" not in columns:
            db.execute("ALTER TABLE subscriptions ADD COLUMN plan_code TEXT")
        if "active_warehouse_limit" not in columns:
            db.execute("""
                ALTER TABLE subscriptions ADD COLUMN active_warehouse_limit INTEGER
                CHECK (active_warehouse_limit BETWEEN 1 AND 2147483647)
            """)
        if "grace_days" not in columns:
            db.execute("ALTER TABLE subscriptions ADD COLUMN grace_days INTEGER CHECK (grace_days BETWEEN 0 AND 90)")
        if "service_ended" not in columns:
            db.execute("ALTER TABLE subscriptions ADD COLUMN service_ended INTEGER NOT NULL DEFAULT 0 CHECK (service_ended IN (0, 1))")
        payment_columns = {row[1] for row in db.execute("PRAGMA table_info(renewal_payments)")}
        if "gross_vnd" not in payment_columns:
            db.execute("ALTER TABLE renewal_payments ADD COLUMN gross_vnd INTEGER")
        operations_columns = {row[1] for row in db.execute("PRAGMA table_info(tenant_operations)")}
        if "scheduled_checked_at" not in operations_columns:
            db.execute("ALTER TABLE tenant_operations ADD COLUMN scheduled_checked_at TEXT")
        if "scheduled_probe_status" not in operations_columns:
            db.execute("ALTER TABLE tenant_operations ADD COLUMN scheduled_probe_status TEXT")
        if "discount_bps" not in payment_columns:
            db.execute("ALTER TABLE renewal_payments ADD COLUMN discount_bps INTEGER CHECK (discount_bps BETWEEN 0 AND 10000)")
        if "pricing_snapshot" not in payment_columns:
            db.execute("ALTER TABLE renewal_payments ADD COLUMN pricing_snapshot TEXT")


def connect():
    path = Path(current_app.config["WMS_SAAS_DATABASE"])
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def list_subscriptions(tenant):
    today = subscription_today()
    with closing(connect()) as db:
        db.execute("BEGIN")
        subscriptions = [dict(row) for row in db.execute(
            "SELECT * FROM subscriptions ORDER BY renewal_date, tenant"
        )]
        history = [
            {**row, "previous": json.loads(row["previous"]) if row["previous"] else None,
             "current": json.loads(row["current"])}
            for row in db.execute(
                "SELECT * FROM subscription_history WHERE tenant = ? ORDER BY id DESC", (tenant,)
            )
        ]
        change = db.execute("SELECT * FROM subscription_plan_changes WHERE tenant = ?", (tenant,)).fetchone()
    return {
        "subscriptions": [
            {**row, "service_ended": bool(row["service_ended"]), "lifecycle": subscription_lifecycle(
                row["renewal_date"], row["grace_days"], row["service_ended"], today,
            )}
            for row in subscriptions
        ],
        "history": history,
        "plan_change": dict(change) if change else None,
        "today": today.isoformat(),
    }


def save_subscription(tenant, current, revision, note):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM subscriptions WHERE tenant = ?", (tenant,)).fetchone()
        if revision != (row["revision"] if row else 0):
            return False
        current = {
            "active_warehouse_limit": row["active_warehouse_limit"] if row else None,
            "grace_days": row["grace_days"] if row else None,
            "service_ended": bool(row["service_ended"]) if row else False,
            **current,
            "plan_code": current.get("plan_code") or (row["plan_code"] if row else None),
        }
        if current["active_warehouse_limit"] is not None and current["plan_code"] is None:
            raise SubscriptionQuotaRequiresPlan("Assign a plan before setting the warehouse limit.")
        if row and row["plan_code"] and (
            current["plan_code"], current["active_warehouse_limit"]
        ) != (row["plan_code"], row["active_warehouse_limit"]):
            change = db.execute(
                "SELECT status FROM subscription_plan_changes WHERE tenant = ?", (tenant,)
            ).fetchone()
            if (current["plan_code"] != row["plan_code"]
                    or effective_warehouse_limit(current) < effective_warehouse_limit(row)
                    or change and change["status"] != "applied"):
                raise SubscriptionPlanChangeRequired
        previous = {key: row[key] for key in current} if row else None
        if previous != current:
            db.execute("""
                INSERT INTO subscriptions (
                    tenant, renewal_date, payment_status, plan_code, active_warehouse_limit,
                    grace_days, service_ended, revision
                )
                VALUES (:tenant, :renewal_date, :payment_status, :plan_code, :active_warehouse_limit,
                        :grace_days, :service_ended, :revision)
                ON CONFLICT (tenant) DO UPDATE SET renewal_date = excluded.renewal_date,
                    payment_status = excluded.payment_status, plan_code = excluded.plan_code,
                    active_warehouse_limit = excluded.active_warehouse_limit, grace_days = excluded.grace_days,
                    service_ended = excluded.service_ended, revision = excluded.revision
            """, {**current, "tenant": tenant, "revision": revision + 1})
            record_subscription_history(db, tenant, g.current_user["username"], previous, current, note)
    return True


def effective_warehouse_limit(row):
    return row["active_warehouse_limit"] or SERVICE_PLANS[row["plan_code"]].default_active_warehouse_limit


def record_subscription_history(db, tenant, operator, previous, current, note):
    db.execute("""
        INSERT INTO subscription_history (tenant, changed_at, operator, previous, current, note)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (tenant, datetime.now(timezone.utc).isoformat(timespec="seconds"), operator,
          json.dumps(previous) if previous else None, json.dumps(current), note))


def list_tenant_environments(tenant):
    with closing(connect()) as db:
        db.execute("BEGIN")
        environments = [dict(row) for row in db.execute("""
            SELECT env.*, sub.renewal_date, sub.payment_status, onboarding.status AS onboarding_status,
                   sub.plan_code, sub.active_warehouse_limit,
                   ops.checked_at, ops.probe_status, ops.runtime_version, ops.runtime_plan,
                   ops.runtime_warehouse_limit, ops.backup_verified_at, ops.backup_reference,
                   ops.scheduled_checked_at, ops.scheduled_probe_status
            FROM tenant_environments env
            LEFT JOIN subscriptions sub ON sub.tenant = env.tenant
            LEFT JOIN tenant_onboarding onboarding ON onboarding.tenant = env.tenant
            LEFT JOIN tenant_operations ops ON ops.tenant = env.tenant
            ORDER BY env.tenant
        """)]
        now = datetime.now(timezone.utc)
        for environment in environments:
            plan = SERVICE_PLANS.get(environment["plan_code"])
            limit = effective_warehouse_limit(environment) if plan else None
            environment["active_warehouse_limit"] = limit
            environment["plan_in_sync"] = (
                (environment["runtime_plan"], environment["runtime_warehouse_limit"])
                == (environment["plan_code"], limit)
                if environment["probe_status"] == "reachable" and plan else None
            )
            environment["alert_codes"] = current_alerts(environment, now)
        history = [
            {**row, "previous": json.loads(row["previous"]) if row["previous"] else None,
             "current": json.loads(row["current"])}
            for row in db.execute(
                "SELECT * FROM tenant_environment_history WHERE tenant = ? ORDER BY id DESC LIMIT 100",
                (tenant,),
            )
        ]
    return {"environments": environments, "history": history}


def save_tenant_environment(tenant, current, revision, note):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tenant_environments WHERE tenant = ?", (tenant,)).fetchone()
        if revision != (row["revision"] if row else 0):
            return False
        onboarding = db.execute("SELECT status FROM tenant_onboarding WHERE tenant=?", (tenant,)).fetchone()
        if onboarding and onboarding["status"] != "ready" and (
            current["status"] != "planned" or current["environment"] != row["environment"]
        ):
            return False
        previous = {key: row[key] for key in current} if row else None
        if previous == current:
            return True
        db.execute("""
            INSERT INTO tenant_environments (
                tenant, company_name, environment, status, admin_url,
                portal_url, app_version, schema_version, revision
            ) VALUES (
                :tenant, :company_name, :environment, :status, :admin_url,
                :portal_url, :app_version, :schema_version, :revision
            )
            ON CONFLICT (tenant) DO UPDATE SET
                company_name = excluded.company_name,
                environment = excluded.environment,
                status = excluded.status,
                admin_url = excluded.admin_url,
                portal_url = excluded.portal_url,
                app_version = excluded.app_version,
                schema_version = excluded.schema_version,
                revision = excluded.revision
        """, {**current, "tenant": tenant, "revision": revision + 1})
        record_environment_history(db, tenant, g.current_user["username"], previous, current, note)
    return True


def request_tenant_onboarding(tenant, company_name, plan_code, renewal_date):
    operator = g.current_user["username"]
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("""
            SELECT o.tenant, o.status, o.plan_code, o.renewal_date, e.company_name
              FROM tenant_onboarding o JOIN tenant_environments e USING (tenant)
             WHERE o.tenant=?
        """, (tenant,)).fetchone()
        if existing:
            return dict(existing) if (
                existing["company_name"], existing["plan_code"], existing["renewal_date"]
            ) == (company_name, plan_code, renewal_date) else None
        if (db.execute("SELECT 1 FROM tenant_environments WHERE tenant=?", (tenant,)).fetchone()
                or db.execute("SELECT 1 FROM subscriptions WHERE tenant=?", (tenant,)).fetchone()):
            return None
        if renewal_date < subscription_today().isoformat():
            raise ValueError("onboarding_renewal_past")
        db.execute("""
            INSERT INTO tenant_environments (tenant, company_name, environment, status, revision)
            VALUES (?, ?, 'pilot', 'planned', 1)
        """, (tenant, company_name))
        db.execute("""
            INSERT INTO subscriptions (tenant, renewal_date, payment_status, plan_code, revision)
            VALUES (?, ?, 'pending', ?, 1)
        """, (tenant, renewal_date, plan_code))
        db.execute("""
            INSERT INTO tenant_onboarding (tenant, plan_code, renewal_date, requested_by, status)
            VALUES (?, ?, ?, ?, 'requested')
        """, (tenant, plan_code, renewal_date, operator))
        snapshot = {"company_name": company_name, "environment": "pilot", "status": "planned",
                    "admin_url": None, "portal_url": None, "app_version": None, "schema_version": None}
        record_environment_history(db, tenant, operator, None, snapshot, "Tenant onboarding requested")
        record_subscription_history(db, tenant, operator, None, {
            "plan_code": plan_code, "renewal_date": renewal_date, "payment_status": "pending",
            "active_warehouse_limit": None, "grace_days": None, "service_ended": False,
        }, "Tenant onboarding requested")
        return {"tenant": tenant, "status": "requested"}


def record_environment_history(db, tenant, operator, previous, current, note):
    db.execute("""
        INSERT INTO tenant_environment_history (tenant, changed_at, operator, previous, current, note)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (tenant, datetime.now(timezone.utc).isoformat(timespec="seconds"), operator,
          json.dumps(previous) if previous else None, json.dumps(current), note))
