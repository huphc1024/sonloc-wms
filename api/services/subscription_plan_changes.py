"""Record a scheduled entitlement change and track its runtime confirmation."""
from contextlib import closing

from services.saas_subscriptions import connect, record_subscription_history
from services.subscription_lifecycle import subscription_today


class PlanChangeError(ValueError):
    pass


def schedule(tenant, revision, plan_code, limit, operator):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM subscriptions WHERE tenant = ?", (tenant,)).fetchone()
        if not row or revision != row["revision"]:
            raise PlanChangeError("subscription_conflict")
        if not row["plan_code"] or row["service_ended"]:
            raise PlanChangeError("plan_change_unavailable")
        existing = get_change(db, tenant)
        if existing and existing["status"] == "awaiting_sync":
            raise PlanChangeError("plan_change_awaiting_sync")
        if existing and existing["status"] == "scheduled":
            if (plan_code, limit) == (existing["plan_code"], existing["active_warehouse_limit"]):
                return dict(existing)
            raise PlanChangeError("plan_change_already_scheduled")
        if row["renewal_date"] < subscription_today().isoformat():
            raise PlanChangeError("plan_change_renewal_past")
        if (plan_code, limit) == (row["plan_code"], row["active_warehouse_limit"]):
            raise PlanChangeError("plan_change_no_difference")
        db.execute("""
            INSERT INTO subscription_plan_changes
                (tenant, plan_code, active_warehouse_limit, effective_date, status, requested_by)
            VALUES (?, ?, ?, ?, 'scheduled', ?)
            ON CONFLICT (tenant) DO UPDATE SET plan_code=excluded.plan_code,
                active_warehouse_limit=excluded.active_warehouse_limit, effective_date=excluded.effective_date,
                status='scheduled', requested_by=excluded.requested_by, applied_revision=NULL
        """, (tenant, plan_code, limit, row["renewal_date"], operator))
        return dict(get_change(db, tenant))


def cancel(tenant):
    with closing(connect()) as db, db:
        return bool(db.execute(
            "DELETE FROM subscription_plan_changes WHERE tenant=? AND status='scheduled'", (tenant,)
        ).rowcount)


def get_change(db, tenant):
    return db.execute("SELECT * FROM subscription_plan_changes WHERE tenant=?", (tenant,)).fetchone()


def apply(db, tenant, preflight, today):
    with db:
        db.execute("BEGIN IMMEDIATE")
        change = get_change(db, tenant)
        if not change:
            raise PlanChangeError("No plan change is scheduled for this tenant.")
        if change["status"] != "scheduled":
            return change["status"]
        if change["effective_date"] > today.isoformat():
            raise PlanChangeError(f"Plan change is due on {change['effective_date']} (Vietnam time).")
        row = db.execute("SELECT * FROM subscriptions WHERE tenant=?", (tenant,)).fetchone()
        if row["service_ended"]:
            raise PlanChangeError("The subscription has ended.")
        preflight(row, change)
        fields = ("plan_code", "active_warehouse_limit", "renewal_date", "payment_status", "grace_days", "service_ended")
        previous = {field: row[field] for field in fields}
        current = {
            **previous, "plan_code": change["plan_code"], "active_warehouse_limit": change["active_warehouse_limit"],
        }
        revision = row["revision"] + 1
        db.execute("""
            UPDATE subscriptions SET plan_code=?, active_warehouse_limit=?, revision=? WHERE tenant=?
        """, (current["plan_code"], current["active_warehouse_limit"], revision, tenant))
        record_subscription_history(db, tenant, change["requested_by"], previous, current,
                                    f"Scheduled plan change effective {change['effective_date']}")
        db.execute("""
            UPDATE subscription_plan_changes SET status='awaiting_sync', applied_revision=? WHERE tenant=?
        """, (revision, tenant))
        return "awaiting_sync"


def confirm(db, tenant, verify_runtime):
    with db:
        db.execute("BEGIN IMMEDIATE")
        change = get_change(db, tenant)
        if not change or change["status"] == "scheduled":
            raise PlanChangeError("Apply the scheduled change first.")
        if change["status"] == "awaiting_sync":
            verify_runtime(change)
            db.execute("UPDATE subscription_plan_changes SET status='applied' WHERE tenant=?", (tenant,))
        return "applied"
