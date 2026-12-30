import csv
import io
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from routes.admin.admin_attendance import VN
from services.auth_service import generate_token

BASE = "/api/admin/attendance"


@pytest.fixture(autouse=True)
def enable_attendance(app, monkeypatch):
    monkeypatch.setitem(app.config, "WMS_ATTENDANCE_ENABLED", True)


def staff(db, warehouse, *permissions, name="Warehouse Worker"):
    employee = uuid4()
    uid = db.execute(text("""
        INSERT INTO users (external_id, username, full_name, password_hash, warehouse_ids)
        VALUES (:employee, :username, :name, 'unused', ARRAY[:warehouse]) RETURNING user_id
    """), dict(employee=employee, username=str(employee), name=name, warehouse=warehouse)).scalar_one()
    for key in permissions:
        db.execute(text("INSERT INTO user_page_permissions (user_id, page_key) VALUES (:uid,:key)"),
                   dict(uid=uid, key=key))
    token = generate_token({"user_id": uid, "role": "USER", "username": str(employee), "warehouse_id": warehouse})
    return employee, {"Authorization": "Bearer " + token}


def local(value):
    return value.replace(tzinfo=None).isoformat(timespec="seconds")


def shift(client, manager, start=None, end=None, warehouse=1, name="=Night shift"):
    now = datetime.now(VN)
    response = client.post(BASE + "/shifts", headers=manager, json={
        "warehouse_id": warehouse, "name": name, "starts_at": local(start or now - timedelta(minutes=10)),
        "ends_at": local(end or now + timedelta(hours=2)), "late_grace": 5, "early_grace": 10,
    })
    assert response.status_code == 201, response.json
    return BASE + "/shifts/" + str(response.json["shift_id"])


def qr(client, manager, path):
    response = client.post(path + "/code", headers=manager, json={})
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    return response.json["token"]


def punch(client, headers, token, action):
    return client.post(BASE + "/punch", headers=headers, json={"token": token, "action": action})


def test_attendance_punch_and_retry(client, auth_headers, _db_transaction):
    _, worker = staff(_db_transaction, 1, "attendance")
    path = shift(client, auth_headers)
    token = qr(client, auth_headers, path)
    assert client.post(BASE + "/preview", headers=worker, json={"token": token}).json["can_check_in"]
    assert punch(client, worker, token, "out").json["error"] == "attendance_check_in_first"
    checked_in = punch(client, worker, token, "in").json["entry"]["checked_in"]
    assert punch(client, worker, token, "in").json["entry"]["checked_in"] == checked_in
    other = qr(client, auth_headers, shift(client, auth_headers, name="Second shift"))
    assert punch(client, worker, other, "in").json["error"] == "attendance_open_elsewhere"
    checked_out = punch(client, worker, token, "out").json["entry"]["checked_out"]
    assert punch(client, worker, token, "out").json["entry"]["checked_out"] == checked_out
    record, = client.get(BASE + "/mine", headers=worker).json["entries"]
    assert record["checked_in"] == checked_in and record["checked_out"] == checked_out
    assert record["late_minutes"] >= 5 and record["early_minutes"] > 0
    assert punch(client, worker, other, "in").status_code == 200
    _db_transaction.execute(text("UPDATE attendance_codes SET expires_at=clock_timestamp()-INTERVAL '1 minute' WHERE token=:token"),
                            {"token": token})
    assert punch(client, worker, token, "out").json["error"] == "attendance_code_expired"


def test_break_and_hourly_payroll(client, auth_headers, _db_transaction, monkeypatch):
    employee, worker = staff(_db_transaction, 1, "attendance")
    _, supervisor = staff(_db_transaction, 1, "attendance-manage", "attendance")
    start = datetime.now(VN).replace(second=0, microsecond=0) - timedelta(minutes=10)
    path = shift(client, auth_headers, start, start + timedelta(hours=8))
    token = qr(client, auth_headers, path)
    clock = [start]
    monkeypatch.setattr("routes.admin.admin_attendance._now", lambda: clock[0])
    entry = punch(client, worker, token, "in").json["entry"]["entry_id"]
    breaks = BASE + f"/mine/{entry}/break"
    assert client.post(breaks, headers=supervisor, json={"action": "start"}).status_code == 404
    clock[0] += timedelta(hours=2)
    assert client.post(breaks, headers=worker, json={"action": "start"}).json["on_break"]
    assert client.post(breaks, headers=worker, json={"action": "start"}).json["on_break"]
    clock[0] += timedelta(minutes=30)
    assert not client.post(breaks, headers=worker, json={"action": "end"}).json["on_break"]
    clock[0] = start + timedelta(hours=8)
    assert punch(client, worker, token, "out").status_code == 409  # The original QR has expired.
    _db_transaction.execute(text("UPDATE attendance_codes SET expires_at=:expiry WHERE token=:token"),
                            {"expiry": clock[0] + timedelta(seconds=30), "token": token})
    assert punch(client, worker, token, "out").status_code == 200
    row, = client.get(BASE + "/mine", headers=worker).json["entries"]
    assert (row["break_minutes"], row["worked_minutes"]) == (30, 450)

    on = start.date().isoformat()
    query = dict(warehouse_id=1, **{"from": on, "to": on})
    rates = BASE + "/payroll/rates?warehouse_id=1"
    rate = {"employee_id": str(employee), "effective_on": on, "hourly_vnd": 40000}
    assert client.post(rates, headers=supervisor, json=rate).status_code == 403
    unrated, = client.get(BASE + "/payroll", headers=auth_headers, query_string=query).json["employees"]
    assert unrated["estimated_vnd"] is None and unrated["unrated_minutes"] == 450
    assert client.post(rates, headers=auth_headers, json=rate).status_code == 200
    paid, = client.get(BASE + "/payroll", headers=auth_headers, query_string=query).json["employees"]
    assert paid["estimated_vnd"] == 300000


def test_permissions_and_feature_flag(client, auth_headers, _db_transaction, app, monkeypatch):
    _, supervisor = staff(_db_transaction, 1, "attendance-manage")
    _, worker = staff(_db_transaction, 1, "attendance")
    _, unassigned = staff(_db_transaction, 2, "attendance", "attendance-manage")
    _, no_permission = staff(_db_transaction, 1)
    path = shift(client, supervisor)
    token = qr(client, supervisor, path)
    assert punch(client, supervisor, token, "in").status_code == 403
    assert punch(client, no_permission, token, "in").status_code == 403
    assert punch(client, unassigned, token, "in").status_code == 403
    assert client.get(path + "/entries", headers=unassigned).status_code == 403
    assert client.get(path + "/entries", headers=worker).status_code == 403
    assert client.post(path + "/code", headers=worker, json={}).status_code == 403
    assert client.get(BASE + "/access", headers=auth_headers).json == {"manage": True, "punch": True}
    monkeypatch.setitem(app.config, "WMS_ATTENDANCE_ENABLED", False)
    assert client.get(BASE + "/access", headers=auth_headers).json == {"manage": False, "punch": False}
    assert client.get(path + "/entries", headers=auth_headers).status_code == 404


def test_overnight_correction_audit_csv_and_conflict(client, auth_headers, _db_transaction):
    employee, worker = staff(_db_transaction, 1, "attendance", name="=IMPORT()")
    supervisor_id, supervisor = staff(_db_transaction, 1, "attendance-manage")
    start = datetime.now(VN).replace(hour=22, minute=0, second=0, microsecond=0) - timedelta(days=2)
    end = start + timedelta(hours=8)
    path = shift(client, supervisor, start, end)
    assert client.post(path + "/code", headers=supervisor, json={}).status_code == 409
    body = {"employee_id": str(employee), "version": 0, "reason": "Missed scan",
            "checked_in": local(start + timedelta(minutes=15)), "checked_out": local(end - timedelta(minutes=12))}
    assert client.post(path + "/correction", headers=supervisor,
                       json=dict(body, employee_id=str(supervisor_id))).status_code == 403
    created = client.post(path + "/correction", headers=supervisor, json=body)
    assert created.status_code == 200, created.json
    assert client.post(path + "/correction", headers=supervisor, json=body).status_code == 409
    entry, = client.get(BASE + "/mine", headers=worker).json["entries"]
    assert (entry["worked_minutes"], entry["late_minutes"], entry["early_minutes"]) == (453, 10, 2)
    corrected = client.post(path + "/correction", headers=supervisor,
                            json=dict(body, version=entry["version"], checked_in=local(start)))
    assert corrected.status_code == 200, corrected.json
    history_path = path + f"/entries/{entry['entry_id']}/history"
    after, before = client.get(history_path, headers=supervisor).json["history"]
    assert before["before_in"] is None and after["before_in"] == before["after_in"]
    assert after["actor_id"] == str(supervisor_id) and after["reason"] == "Missed scan"
    date_text = start.date().isoformat()
    report = client.get(BASE + "/entries.csv", headers=auth_headers,
                        query_string={"warehouse_id": 1, "from": date_text, "to": date_text})
    row, = csv.DictReader(io.StringIO(report.data.decode("utf-8-sig")))
    assert row["employee_name"] == "'=IMPORT()" and row["shift"] == "'=Night shift"
    assert row["shift_start_utc_plus_7"].startswith(date_text)
    assert row["out_utc_plus_7"].startswith(end.date().isoformat())
    overlap_path = shift(client, supervisor, start, end, name="Overlapping shift")
    assert client.post(overlap_path + "/correction", headers=supervisor, json=body).json["error"] == "attendance_overlapping_entry"
    assert client.post(path + "/cancel", headers=supervisor, json={}).status_code == 409


def test_cancel_and_end_of_shift(client, auth_headers, _db_transaction):
    _, worker = staff(_db_transaction, 1, "attendance")
    path = shift(client, auth_headers)
    token = qr(client, auth_headers, path)
    assert client.post(path + "/cancel", headers=auth_headers, json={}).status_code == 200
    assert punch(client, worker, token, "in").json["error"] == "attendance_shift_inactive"
    assert client.post(path + "/code", headers=auth_headers, json={}).status_code == 409
    now = datetime.now(VN)
    ended = shift(client, auth_headers, now - timedelta(hours=2), now - timedelta(minutes=2))
    assert punch(client, worker, qr(client, auth_headers, ended), "in").json["error"] == "attendance_outside_window"
