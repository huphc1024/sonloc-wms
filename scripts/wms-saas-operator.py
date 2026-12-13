"""Run the private WMS subscription console on loopback."""

import argparse
from contextlib import closing
from datetime import date, datetime, timezone
from getpass import getpass
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3

from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {"pending": "Chờ thanh toán", "paid": "Đã thanh toán", "failed": "Thanh toán thất bại"}


def create_app(database, operator, password, timezone_name="Asia/Bangkok"):
    from zoneinfo import ZoneInfo

    local_timezone = ZoneInfo(timezone_name)
    app = Flask(__name__, template_folder=str(ROOT / "api" / "templates"))
    app.config.update(
        SECRET_KEY=secrets.token_hex(32),
        MAX_CONTENT_LENGTH=16384,
        SESSION_COOKIE_NAME="sonloc_operator",
        SESSION_COOKIE_SAMESITE="Strict",
    )
    password_hash = generate_password_hash(password)

    def connect():
        db = sqlite3.connect(database)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    with closing(connect()) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                tenant TEXT PRIMARY KEY,
                renewal_date TEXT NOT NULL,
                payment_status TEXT NOT NULL CHECK (payment_status IN ('pending','paid','failed')),
                revision INTEGER NOT NULL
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
        """)

    @app.before_request
    def authenticate():
        credentials = request.authorization
        if (
            credentials is None
            or credentials.type != "basic"
            or credentials.username != operator
            or not check_password_hash(password_hash, credentials.password or "")
        ):
            return "Yêu cầu đăng nhập quản trị.", 401, {
                "WWW-Authenticate": 'Basic realm="Son Loc SaaS", charset="UTF-8"'
            }
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        if request.method == "POST" and not secrets.compare_digest(
            session["csrf"].encode(), request.form.get("csrf", "").encode()
        ):
            abort(403)

    @app.after_request
    def disable_cache(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def show(tenant=None, error=None, status=200):
        with closing(connect()) as db:
            subscriptions = db.execute("SELECT * FROM subscriptions ORDER BY renewal_date, tenant").fetchall()
            selected = next((row for row in subscriptions if row["tenant"] == tenant), None)
            history = [
                {**row, "previous": json.loads(row["previous"]) if row["previous"] else None,
                 "current": json.loads(row["current"])}
                for row in db.execute(
                    "SELECT * FROM subscription_history WHERE tenant = ? ORDER BY id DESC", (tenant,)
                )
            ]
        today = datetime.now(local_timezone).date().isoformat()
        return render_template(
            "saas_operator.html", subscriptions=subscriptions, selected=selected,
            history=history, statuses=STATUSES, today=today, error=error,
        ), status

    @app.get("/")
    def index():
        return show(request.args.get("tenant"))

    @app.post("/subscriptions")
    def save():
        tenant = request.form.get("tenant", "").strip()
        due = request.form.get("renewal_date", "")
        payment = request.form.get("payment_status", "")
        note = request.form.get("note", "").strip()
        try:
            renewal = date.fromisoformat(due)
            revision = int(request.form.get("revision", ""))
        except ValueError:
            return show(tenant, "Ngày gia hạn hoặc phiên bản không hợp lệ.", 400)
        if (
            not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", tenant)
            or payment not in STATUSES or len(note) > 500
        ):
            return show(tenant, "Kiểm tra mã doanh nghiệp, trạng thái và ghi chú.", 400)

        current = {"renewal_date": renewal.isoformat(), "payment_status": payment}
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM subscriptions WHERE tenant = ?", (tenant,)).fetchone()
            if revision != (row["revision"] if row else 0):
                return show(tenant, "Hồ sơ đã thay đổi. Xem lại dữ liệu mới trước khi lưu.", 409)
            previous = {key: row[key] for key in current} if row else None
            if previous != current:
                db.execute("""
                    INSERT INTO subscriptions (tenant, renewal_date, payment_status, revision)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (tenant) DO UPDATE SET renewal_date = excluded.renewal_date,
                        payment_status = excluded.payment_status, revision = excluded.revision
                """, (tenant, current["renewal_date"], payment, revision + 1))
                db.execute("""
                    INSERT INTO subscription_history (tenant, changed_at, operator, previous, current, note)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (tenant, datetime.now(timezone.utc).isoformat(timespec="seconds"), operator,
                      json.dumps(previous) if previous else None, json.dumps(current), note))
        return redirect(url_for("index", tenant=tenant), code=303)

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--operator", required=True)
    parser.add_argument("--port", type=int, default=5590)
    args = parser.parse_args()
    database = args.database.resolve()
    if ROOT in database.parents or not database.parent.is_dir():
        parser.error("Use an existing private directory outside the repository.")
    password = os.environ.get("WMS_OPERATOR_PASSWORD") or getpass("Operator password: ")
    if len(password) < 16:
        parser.error("Use a password of at least 16 characters.")
    fd = os.open(database, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    create_app(database, args.operator, password).run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
