from contextlib import closing
from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sqlite3
import threading

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "send-renewal-reminders.py"
spec = spec_from_file_location("send_renewal_reminders", SCRIPT)
reminders = module_from_spec(spec)
spec.loader.exec_module(reminders)


@pytest.fixture
def registry(tmp_path):
    path = tmp_path / "operator.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE subscriptions (tenant TEXT PRIMARY KEY, renewal_date TEXT, service_ended INTEGER);
            INSERT INTO subscriptions VALUES
                ('alpha', '2027-01-10', 0),
                ('beta', '2027-01-10', 0),
                ('other', '2027-01-10', 0);
        """)
    return path


def test_preview_is_read_only_and_two_milestones_send_once(registry):
    before = registry.read_bytes()
    assert reminders.run_reminders(registry, date(2027, 1, 3)) == [
        ("alpha", "eligible_week", "2027-01-10"),
        ("beta", "eligible_week", "2027-01-10"),
    ]
    assert registry.read_bytes() == before

    messages = []

    def send(*message):
        messages.append(message)
        return "sent"

    reminders.run_reminders(registry, date(2027, 1, 3), send)
    reminders.run_reminders(registry, date(2027, 1, 5), send)
    reminders.run_reminders(registry, date(2027, 1, 10), send)
    reminders.run_reminders(registry, date(2027, 1, 10), send)
    reminders.run_reminders(registry, date(2027, 1, 11), send)
    assert messages == [
        (tenant, "2027-01-10", milestone) for milestone in ("week", "due")
        for tenant in ("alpha", "beta")
    ]


def test_retry_definitive_failure_but_not_uncertain_delivery(registry):
    statuses = iter(("retry", "uncertain", "sent"))
    send = lambda *_: next(statuses)
    result = reminders.run_reminders(registry, date(2027, 1, 4), send)
    assert [row[1] for row in result] == ["retry", "uncertain"]
    result = reminders.run_reminders(registry, date(2027, 1, 5), send)
    assert [row[1] for row in result] == ["sent", "uncertain"]
    with closing(sqlite3.connect(registry)) as db, db:
        db.execute("UPDATE subscriptions SET renewal_date = '2027-02-01' WHERE tenant = 'alpha'")
        db.execute("UPDATE subscriptions SET service_ended = 1 WHERE tenant = 'beta'")
    assert reminders.run_reminders(registry, date(2027, 1, 27), lambda *_: "sent") == [
        ("alpha", "sent", "2027-02-01"),
        ("beta", "ended", None),
    ]


def test_parallel_job_cannot_resend_claimed_message(registry):
    claimed = threading.Event()
    release = threading.Event()
    messages = []

    def send(tenant, *_):
        messages.append(tenant)
        if tenant == "alpha":
            claimed.set()
            assert release.wait(5)
        return "sent"

    today = date(2027, 1, 3)
    thread = threading.Thread(target=reminders.run_reminders, args=(registry, today, send))
    thread.start()
    try:
        assert claimed.wait(5)
        assert [entry[1] for entry in reminders.run_reminders(registry, today, send)] == ["sending", "sent"]
    finally:
        release.set()
        thread.join(timeout=5)
    assert messages == ["alpha", "beta"]


def test_smtp_sends_each_tenant_to_its_configured_recipient(monkeypatch):
    messages = []

    class Smtp:
        def login(self, *_):
            pass

        def send_message(self, message):
            messages.append(message)

        def close(self):
            pass

    monkeypatch.setattr(reminders.smtplib, "SMTP_SSL", lambda *args, **kwargs: Smtp())
    send = reminders.smtp_sender({
        "SMTP_HOST": "localhost", "SMTP_USERNAME": "fixture", "SMTP_PASSWORD": "fixture",
        "SMTP_FROM": "renewals@example.test",
        "WMS_REMINDER_ALPHA_TO": "alpha@example.test",
        "WMS_REMINDER_BETA_TO": "beta@example.test",
    })
    for tenant in ("alpha", "beta"):
        assert send(tenant, "2027-01-10", "week") == "sent"
    assert [str(message["To"]) for message in messages] == ["alpha@example.test", "beta@example.test"]
    assert len({str(message["Message-ID"]) for message in messages}) == 2
    assert all("10/01/2027" in message.get_body(preferencelist=("plain",)).get_content() for message in messages)
    alpha_html = messages[0].get_body(preferencelist=("html",)).get_content()
    assert 'lang="vi"' in alpha_html
    assert "Thuê bao sắp đến hạn" in alpha_html
    assert 'href="mailto:renewals@example.test"' in alpha_html
    assert "10/01/2027" in alpha_html

    assert send("beta", "2027-01-10", "due", sample=True) == "sent"
    sample = messages[-1]
    assert str(sample["Subject"]).startswith("[MẪU]")
    assert "Thuê bao đến hạn hôm nay" in sample.get_body(preferencelist=("html",)).get_content()
