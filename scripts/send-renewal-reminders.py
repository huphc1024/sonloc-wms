"""Send email renewal reminders for the Alpha and Beta pilot subscriptions."""

import argparse
from contextlib import closing
from datetime import date
from email import policy
from email.headerregistry import Address, HeaderRegistry
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape
import os
from pathlib import Path
import smtplib
import sqlite3
import ssl
import sys
from string import Template
from urllib.parse import quote

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from services.subscription_lifecycle import subscription_today


TENANTS = ("alpha", "beta")
EMAIL_TEMPLATE = ROOT / "api" / "templates" / "renewal_reminder_email.html"
SCHEMA = """
CREATE TABLE IF NOT EXISTS subscription_reminders (
    tenant TEXT NOT NULL,
    renewal_date TEXT NOT NULL,
    milestone TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('sending', 'sent', 'retry', 'uncertain')),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant, renewal_date, milestone)
)
"""


def address(value):
    header = HeaderRegistry()("To", value)
    if (
        header.defects or len(header.addresses) != 1 or
        not header.addresses[0].username or not header.addresses[0].domain or
        any(group.display_name for group in header.groups)
    ):
        raise ValueError("Use one valid email address per setting.")
    result = header.addresses[0]
    return Address(username=result.username, domain=result.domain.encode("idna").decode("ascii"))


def smtp_sender(config):
    host = config.get("SMTP_HOST")
    user = config.get("SMTP_USERNAME")
    password = config.get("SMTP_PASSWORD")
    smtp_from = config.get("SMTP_FROM")
    if not all((host, user, password, smtp_from)):
        raise ValueError("Configure SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD and SMTP_FROM.")
    port = int(config.get("SMTP_PORT") or "465")
    if not 1 <= port <= 65535:
        raise ValueError("SMTP_PORT is invalid.")
    sender = address(smtp_from)
    recipients = {
        tenant: address(config.get(f"WMS_REMINDER_{tenant.upper()}_TO") or "")
        for tenant in TENANTS
    }
    context = ssl.create_default_context()
    template = Template(EMAIL_TEMPLATE.read_text(encoding="utf-8"))

    def send(tenant, renewal, milestone, *, sample=False):
        recipient = recipients[tenant]
        message = EmailMessage(policy=policy.SMTP)
        message["From"] = sender
        message["To"] = recipient
        prefix = "[MẪU] " if sample else ""
        message["Subject"] = f"{prefix}TP Flow | Nhắc gia hạn thuê bao {tenant.title()}"
        message["Message-ID"] = (
            make_msgid(domain=sender.domain) if sample
            else f"<tp-flow-renewal.{tenant}.{renewal}.{milestone}@{sender.domain}>"
        )
        due = date.fromisoformat(renewal).strftime("%d/%m/%Y")
        title = "Thuê bao đến hạn hôm nay" if milestone == "due" else "Thuê bao sắp đến hạn"
        summary = "Đã đến ngày gia hạn thuê bao TP Flow." if milestone == "due" else "Kỳ sử dụng TP Flow hiện tại sắp kết thúc."
        footer = "Email mẫu · TP Flow" if sample else "Đội vận hành TP Flow"
        message.set_content(
            f"{title}\n\n{summary}\n\nDoanh nghiệp: {tenant.title()}\n"
            f"Ngày đến hạn (giờ Việt Nam): {due}\n\n"
            f"Để xác nhận kỳ tiếp theo hoặc hỏi về gia hạn, hãy trả lời email này.\n\n{footer}\n"
        )
        message.add_alternative(
            template.substitute(
                title=escape(title), summary=escape(summary), tenant=escape(tenant.title()),
                due=escape(due), footer=escape(footer),
                reply_url=f"mailto:{quote(sender.addr_spec, safe='@')}",
            ),
            subtype="html",
        )

        try:
            smtp = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        except (OSError, smtplib.SMTPException):
            return "retry"
        try:
            try:
                smtp.login(user, password)
            except (OSError, smtplib.SMTPException):
                return "retry"
            try:
                smtp.send_message(message)
            except (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError):
                return "retry"
            except (OSError, smtplib.SMTPException):
                return "uncertain"
            return "sent"
        finally:
            smtp.close()

    return send


def run_reminders(path, today, send=None):
    mode = "rw" if send else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri() + f"?mode={mode}", uri=True)) as db:
        columns = {entry[1] for entry in db.execute("PRAGMA table_info(subscriptions)")}
        ended_column = "service_ended" if "service_ended" in columns else "0"
        if send:
            with db:
                db.execute(SCHEMA)
        results = []
        for tenant in TENANTS:
            with db:
                if send:
                    db.execute("BEGIN IMMEDIATE")
                subscription = db.execute(
                    f"SELECT renewal_date, {ended_column} FROM subscriptions WHERE tenant = ?", (tenant,)
                ).fetchone()
                if not subscription or subscription[1]:
                    results.append((tenant, "missing" if not subscription else "ended", None))
                    continue
                renewal = subscription[0]
                days_left = (date.fromisoformat(renewal) - today).days
                if not 0 <= days_left <= 7:
                    results.append((tenant, "outside_window", renewal))
                    continue
                milestone = "due" if days_left == 0 else "week"
                if not send:
                    results.append((tenant, f"eligible_{milestone}", renewal))
                    continue
                claimed = db.execute("""
                    INSERT INTO subscription_reminders (tenant, renewal_date, milestone, status)
                    VALUES (?, ?, ?, 'sending')
                    ON CONFLICT (tenant, renewal_date, milestone) DO UPDATE
                    SET status = 'sending', updated_at = CURRENT_TIMESTAMP
                    WHERE subscription_reminders.status = 'retry'
                """, (tenant, renewal, milestone)).rowcount
                if not claimed:
                    (status,) = db.execute("""
                        SELECT status FROM subscription_reminders
                        WHERE tenant = ? AND renewal_date = ? AND milestone = ?
                    """, (tenant, renewal, milestone)).fetchone()
                    results.append((tenant, "already_sent" if status == "sent" else status, renewal))
                    continue

            status = send(tenant, renewal, milestone)
            with db:
                db.execute("""
                    UPDATE subscription_reminders SET status = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE tenant = ? AND renewal_date = ? AND milestone = ?
                """, (status, tenant, renewal, milestone))
            results.append((tenant, status, renewal))
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("--config", type=Path, help="Private reminder SMTP configuration.")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--send", action="store_true", help="Send eligible emails. Default is preview.")
    action.add_argument("--check-config", action="store_true", help="Validate configuration with a read-only preview.")
    action.add_argument("--test-send", choices=TENANTS, help="Send one sample without recording a renewal reminder.")
    args = parser.parse_args()
    try:
        config = dict(os.environ)
        if args.config:
            if not args.config.is_file():
                parser.error("Reminder configuration file does not exist.")
            config.update(dotenv_values(args.config, interpolate=False))
        sender = smtp_sender(config) if args.send or args.check_config or args.test_send else None
        if args.test_send:
            status = sender(args.test_send, subscription_today().isoformat(), "due", sample=True)
            print(f"{args.test_send}: sample_{status}")
            return int(status != "sent")
        results = run_reminders(args.registry, subscription_today(), sender if args.send else None)
    except (OSError, sqlite3.Error, ValueError):
        print("Reminder job failed. Check the registry and SMTP settings.", file=sys.stderr)
        return 1
    for tenant, status, renewal in results:
        print(f"{tenant}: {status}" + (f" ({renewal})" if renewal else ""))
    return int(any(status in {"retry", "uncertain", "sending", "missing"} for _, status, _ in results))


if __name__ == "__main__":
    raise SystemExit(main())
