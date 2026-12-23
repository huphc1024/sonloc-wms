"""Warehouse shift attendance for authenticated tenant staff."""
import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from functools import wraps
from math import ceil
from typing import Literal
from uuid import UUID

from flask import current_app, g, jsonify, request, Response
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, ValidationError
from sqlalchemy import text

from middleware.auth_middleware import check_warehouse_access, require_auth, warehouse_scope_clause
from middleware.db import with_db
from routes.admin import admin_bp

PREFIX = "/attendance"
VN = timezone(timedelta(hours=7))
EARLY = timedelta(hours=1)
LATE = timedelta(hours=4)
SHIFT = """SELECT s.*, w.warehouse_code, w.warehouse_name, w.is_active
           FROM attendance_shifts s JOIN warehouses w USING (warehouse_id)"""
ENTRY = """SELECT e.*, s.name, s.starts_at, s.ends_at, s.late_grace, s.early_grace,
                  s.warehouse_id, w.warehouse_code
           FROM attendance_entries e JOIN attendance_shifts s USING (shift_id)
           JOIN warehouses w USING (warehouse_id)"""


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Shift(Input):
    warehouse_id: int = Field(gt=0, le=2147483647)
    name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00]+$")
    starts_at: NaiveDatetime
    ends_at: NaiveDatetime
    late_grace: int = Field(ge=0, le=120)
    early_grace: int = Field(ge=0, le=120)


class Code(Input):
    token: UUID


class Punch(Code):
    action: Literal["in", "out"]


class Correction(Input):
    employee_id: UUID
    checked_in: NaiveDatetime
    checked_out: NaiveDatetime
    reason: str = Field(min_length=1, max_length=300, pattern=r"^[^\x00]+$")
    version: int = Field(ge=0, le=2147483647)


class AttendanceError(Exception):
    def __init__(self, code, status):
        self.code = code
        self.status = status


def _allowed(key):
    user = g.current_user
    return user["role"] == "ADMIN" or key in (user["allowed_pages"] or [])


def _enabled():
    return current_app.config.get("WMS_ATTENDANCE_ENABLED", False) and not current_app.config.get("WMS_SAAS_DATABASE")


def _route(*, manager=False):
    def decorate(view):
        @wraps(view)
        @require_auth
        @with_db
        def handle(*args, **kwargs):
            try:
                if not _enabled():
                    raise AttendanceError("attendance_disabled", 404)
                if not _allowed("attendance-manage" if manager else "attendance"):
                    raise AttendanceError("attendance_forbidden", 403)
                result = view(*args, **kwargs)
                if request.method == "POST":
                    g.db.commit()
                response = current_app.make_response(result)
            except AttendanceError as exc:
                response = current_app.make_response((jsonify(error=exc.code), exc.status))
            except (ValidationError, ValueError, OverflowError):
                response = current_app.make_response((jsonify(error="invalid_attendance_input"), 400))
            response.headers["Cache-Control"] = "no-store"
            return response
        return handle
    return decorate


def _sql(sql, **params):
    return g.db.execute(text(sql), params)


def _row(sql, **params):
    return _sql(sql, **params).mappings().one_or_none()


def _now():
    return _sql("SELECT clock_timestamp()").scalar_one()


def _body(schema):
    return schema.model_validate(request.get_json(silent=True))


def _scope(warehouse_id):
    if not check_warehouse_access(warehouse_id)[0]:
        raise AttendanceError("attendance_wrong_warehouse", 403)


def _report_warehouse():
    warehouse = request.args.get("warehouse_id", type=int)
    if not warehouse or not 0 < warehouse <= 2147483647:
        raise AttendanceError("invalid_attendance_input", 400)
    _scope(warehouse)
    return warehouse


def _shift(shift_id, lock=""):
    if not 0 < shift_id <= 2147483647:
        raise AttendanceError("attendance_shift_missing", 404)
    row = _row(SHIFT + " WHERE shift_id=:shift" + lock, shift=shift_id)
    if not row:
        raise AttendanceError("attendance_shift_missing", 404)
    _scope(row["warehouse_id"])
    return row


def _active(shift):
    if shift["cancelled_at"] or not shift["is_active"]:
        raise AttendanceError("attendance_shift_inactive", 409)


def _employee(*, employee_id=None, lock=False):
    query = "WHERE user_id=:uid" if employee_id is None else "WHERE external_id=:employee"
    return _row("SELECT external_id, full_name, is_active, role, warehouse_ids FROM users " + query
                + (" FOR UPDATE" if lock else ""), uid=g.current_user["user_id"], employee=employee_id)


def _entry(shift, employee_id):
    return _row("SELECT * FROM attendance_entries WHERE shift_id=:shift AND employee_id=:employee",
                shift=shift, employee=employee_id)


def _serialize(row):
    return {key: (value.isoformat() if isinstance(value, datetime) else value) for key, value in row.items()}


def _report(row):
    start, end = row["checked_in"], row["checked_out"]
    late = (start - row["starts_at"]).total_seconds() / 60 - row["late_grace"]
    early = (row["ends_at"] - end).total_seconds() / 60 - row["early_grace"] if end else None
    return dict(_serialize(row), late_minutes=max(0, ceil(late)),
                early_minutes=max(0, ceil(early)) if early is not None else None,
                worked_minutes=int((end - start).total_seconds() // 60) if end else None)


def _date_range():
    start = date.fromisoformat(request.args.get("from", ""))
    end = date.fromisoformat(request.args.get("to", ""))
    if not timedelta(0) <= end - start < timedelta(days=31):
        raise AttendanceError("attendance_date_range", 400)
    return datetime.combine(start, time.min, VN), datetime.combine(end + timedelta(days=1), time.min, VN)


@admin_bp.get(PREFIX + "/access")
@require_auth
def attendance_access():
    return jsonify(punch=_enabled() and _allowed("attendance"), manage=_enabled() and _allowed("attendance-manage")), {
        "Cache-Control": "no-store",
    }


@admin_bp.get(PREFIX + "/mine")
@_route()
def attendance_mine():
    employee = _employee()
    rows = _sql(ENTRY + " WHERE employee_id=:employee ORDER BY e.checked_in DESC LIMIT 50",
                employee=employee["external_id"]).mappings()
    return jsonify(entries=[_report(row) for row in rows])


@admin_bp.get(PREFIX + "/warehouses")
@_route(manager=True)
def attendance_warehouses():
    scope, args = warehouse_scope_clause()
    rows = _sql("SELECT warehouse_id, warehouse_code, warehouse_name, is_active "
                "FROM warehouses WHERE true " + scope + " ORDER BY warehouse_code", **args).mappings()
    return jsonify(warehouses=[dict(row) for row in rows])


@admin_bp.get(PREFIX + "/shifts")
@_route(manager=True)
def attendance_shifts():
    start, end = _date_range()
    warehouse = _report_warehouse()
    rows = _sql(SHIFT + " WHERE s.warehouse_id=:warehouse AND starts_at>=:start AND starts_at<:end "
                "ORDER BY starts_at, shift_id", warehouse=warehouse, start=start, end=end).mappings()
    return jsonify(shifts=[_serialize(row) for row in rows])


@admin_bp.post(PREFIX + "/shifts")
@_route(manager=True)
def attendance_create_shift():
    form = _body(Shift)
    _scope(form.warehouse_id)
    if not timedelta(0) < form.ends_at - form.starts_at <= timedelta(days=1):
        raise AttendanceError("attendance_shift_times", 400)
    active = _sql("SELECT is_active FROM warehouses WHERE warehouse_id=:warehouse",
                  warehouse=form.warehouse_id).scalar()
    if not active:
        raise AttendanceError("attendance_wrong_warehouse", 404)
    params = dict(form.model_dump(), starts_at=form.starts_at.replace(tzinfo=VN), ends_at=form.ends_at.replace(tzinfo=VN))
    row = _row("""INSERT INTO attendance_shifts (warehouse_id, name, starts_at, ends_at, late_grace, early_grace)
                  VALUES (:warehouse_id,:name,:starts_at,:ends_at,:late_grace,:early_grace)
                  ON CONFLICT DO NOTHING RETURNING *""", **params)
    if row:
        return jsonify(_serialize(row)), 201
    existing = _row("""SELECT * FROM attendance_shifts WHERE warehouse_id=:warehouse_id
                      AND lower(name)=lower(:name) AND starts_at=:starts_at AND ends_at=:ends_at
                      AND cancelled_at IS NULL""", **params)
    if existing and all(existing[key] == params[key] for key in ("late_grace", "early_grace")):
        return jsonify(_serialize(existing))
    raise AttendanceError("attendance_duplicate_shift", 409)


@admin_bp.post(PREFIX + "/shifts/<int:shift_id>/cancel")
@_route(manager=True)
def attendance_cancel(shift_id):
    shift = _shift(shift_id, " FOR UPDATE OF s")
    if shift["cancelled_at"]:
        return jsonify(cancelled=True)
    if _sql("SELECT 1 FROM attendance_entries WHERE shift_id=:shift LIMIT 1", shift=shift_id).scalar():
        raise AttendanceError("attendance_shift_has_entries", 409)
    _sql("UPDATE attendance_shifts SET cancelled_at=clock_timestamp() WHERE shift_id=:shift", shift=shift_id)
    return jsonify(cancelled=True)


@admin_bp.post(PREFIX + "/shifts/<int:shift_id>/code")
@_route(manager=True)
def attendance_issue_code(shift_id):
    shift = _shift(shift_id, " FOR SHARE OF s")
    _active(shift)
    now = _now()
    if not shift["starts_at"] - EARLY <= now < shift["ends_at"] + LATE:
        raise AttendanceError("attendance_outside_window", 409)
    _sql("DELETE FROM attendance_codes WHERE expires_at <= clock_timestamp()")
    row = _row("""INSERT INTO attendance_codes (shift_id, expires_at)
                  VALUES (:shift, clock_timestamp() + INTERVAL '45 seconds') RETURNING token""", shift=shift_id)
    return jsonify(token=row["token"], expires_in=45)


def _scan_context(token, *, write=False):
    code = _row("SELECT shift_id, expires_at FROM attendance_codes WHERE token=:token AND expires_at>clock_timestamp()",
                token=token)
    if not code:
        raise AttendanceError("attendance_code_expired", 409)
    shift = _shift(code["shift_id"], " FOR SHARE OF s" if write else "")
    _active(shift)
    employee = _employee(lock=write)
    if not employee or not employee["is_active"]:
        raise AttendanceError("attendance_forbidden", 403)
    now = _now()
    if code["expires_at"] <= now:
        raise AttendanceError("attendance_code_expired", 409)
    if not shift["starts_at"] - EARLY <= now < shift["ends_at"] + LATE:
        raise AttendanceError("attendance_outside_window", 409)
    entry = _entry(shift["shift_id"], employee["external_id"])
    return shift, employee, entry, now


def _scan_result(shift, entry, now):
    return jsonify(shift=_serialize(shift), entry=_serialize(entry) if entry else None,
                   can_check_in=entry is None and now < shift["ends_at"],
                   can_check_out=entry is not None and entry["checked_out"] is None)


@admin_bp.post(PREFIX + "/preview")
@_route()
def attendance_preview():
    shift, _, entry, now = _scan_context(_body(Code).token)
    return _scan_result(shift, entry, now)


@admin_bp.post(PREFIX + "/punch")
@_route()
def attendance_punch():
    form = _body(Punch)
    shift, employee, entry, now = _scan_context(form.token, write=True)
    employee_id = employee["external_id"]
    if form.action == "in":
        if entry:
            return _scan_result(shift, entry, now)
        if now >= shift["ends_at"]:
            raise AttendanceError("attendance_outside_window", 409)
        if _sql("SELECT 1 FROM attendance_entries WHERE employee_id=:employee AND checked_out IS NULL",
                employee=employee_id).scalar():
            raise AttendanceError("attendance_open_elsewhere", 409)
        entry = _row("""INSERT INTO attendance_entries (shift_id, employee_id, employee_name, checked_in)
                        VALUES (:shift,:employee,:name,:now) RETURNING *""",
                     shift=shift["shift_id"], employee=employee_id, name=employee["full_name"], now=now)
    else:
        if not entry:
            raise AttendanceError("attendance_check_in_first", 409)
        if entry["checked_out"] is None:
            entry = _row("""UPDATE attendance_entries SET checked_out=:now, version=version+1
                            WHERE entry_id=:entry RETURNING *""", now=now, entry=entry["entry_id"])
    return _scan_result(shift, entry, now)


@admin_bp.get(PREFIX + "/shifts/<int:shift_id>/entries")
@_route(manager=True)
def attendance_entries(shift_id):
    shift = _shift(shift_id)
    rows = _sql(ENTRY + " WHERE e.shift_id=:shift ORDER BY employee_name, entry_id", shift=shift_id).mappings()
    employees = _sql("""SELECT external_id AS employee_id, full_name AS employee_name FROM users
                        WHERE is_active AND (role='ADMIN' OR :warehouse=ANY(warehouse_ids))
                        ORDER BY full_name, user_id""", warehouse=shift["warehouse_id"]).mappings()
    return jsonify(entries=[_report(row) for row in rows], employees=[dict(row) for row in employees])


@admin_bp.get(PREFIX + "/shifts/<int:shift_id>/entries/<int:entry_id>/history")
@_route(manager=True)
def attendance_history(shift_id, entry_id):
    _shift(shift_id)
    if not 0 < entry_id <= 2147483647:
        raise AttendanceError("attendance_entry_missing", 404)
    rows = _sql("""SELECT c.* FROM attendance_corrections c JOIN attendance_entries e USING (entry_id)
                   WHERE e.shift_id=:shift AND e.entry_id=:entry ORDER BY correction_id DESC""",
                shift=shift_id, entry=entry_id).mappings()
    return jsonify(history=[_serialize(row) for row in rows])


@admin_bp.post(PREFIX + "/shifts/<int:shift_id>/correction")
@_route(manager=True)
def attendance_correct(shift_id):
    shift = _shift(shift_id, " FOR SHARE OF s")
    if shift["cancelled_at"]:
        raise AttendanceError("attendance_shift_inactive", 409)
    form = _body(Correction)
    actor = _employee()
    if form.employee_id == actor["external_id"]:
        raise AttendanceError("attendance_self_correction", 403)
    start, end = form.checked_in.replace(tzinfo=VN), form.checked_out.replace(tzinfo=VN)
    if not shift["starts_at"] - EARLY <= start < end <= min(shift["ends_at"] + LATE, _now()):
        raise AttendanceError("attendance_correction_times", 400)
    employee = _employee(employee_id=form.employee_id, lock=True)
    if not employee:
        # Historical records survive user deletion. Serialize edits to the same former employee.
        _sql("SELECT pg_advisory_xact_lock(hashtextextended(:identity, 105))", identity=str(form.employee_id))
    before = _row("""SELECT * FROM attendance_entries WHERE shift_id=:shift AND employee_id=:employee FOR UPDATE""",
                  shift=shift_id, employee=form.employee_id)
    if not before and (not employee or not employee["is_active"] or
                       (employee["role"] != "ADMIN" and shift["warehouse_id"] not in (employee["warehouse_ids"] or []))):
        raise AttendanceError("attendance_employee_missing", 404)
    if form.version != (before["version"] if before else 0):
        raise AttendanceError("attendance_entry_changed", 409)
    if _sql("""SELECT 1 FROM attendance_entries WHERE employee_id=:employee AND shift_id<>:shift
               AND checked_in<:end AND (checked_out IS NULL OR checked_out>:start) LIMIT 1""",
            shift=shift_id, employee=form.employee_id, start=start, end=end).scalar():
        raise AttendanceError("attendance_overlapping_entry", 409)
    entry = _row("""INSERT INTO attendance_entries (shift_id, employee_id, employee_name, checked_in, checked_out)
                    VALUES (:shift,:employee,:name,:start,:end)
                    ON CONFLICT (shift_id, employee_id) DO UPDATE SET checked_in=EXCLUDED.checked_in,
                        checked_out=EXCLUDED.checked_out, version=attendance_entries.version+1
                    RETURNING *""", shift=shift_id, employee=form.employee_id,
                 name=(before["employee_name"] if before else employee["full_name"]), start=start, end=end)
    _sql("""INSERT INTO attendance_corrections
            (entry_id, actor_id, actor_name, reason, before_in, before_out, after_in, after_out)
            VALUES (:entry,:actor,:name,:reason,:before_in,:before_out,:start,:end)""",
         entry=entry["entry_id"], actor=actor["external_id"], name=actor["full_name"], reason=form.reason,
         before_in=before["checked_in"] if before else None, before_out=before["checked_out"] if before else None,
         start=start, end=end)
    return jsonify(_serialize(entry))


def _csv_text(value):
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


@admin_bp.get(PREFIX + "/entries.csv")
@_route(manager=True)
def attendance_csv():
    start, end = _date_range()
    warehouse = _report_warehouse()
    rows = _sql(ENTRY + " WHERE s.warehouse_id=:warehouse AND starts_at>=:start AND starts_at<:end "
                "ORDER BY starts_at, employee_name, entry_id", warehouse=warehouse, start=start, end=end).mappings()
    result = io.StringIO()
    writer = csv.writer(result)
    writer.writerow(["warehouse", "shift", "employee_id", "employee_name", "shift_start_utc_plus_7",
                     "shift_end_utc_plus_7", "in_utc_plus_7", "out_utc_plus_7", "worked_minutes",
                     "late_minutes", "early_minutes"])
    for row in rows:
        report = _report(row)
        times = [row[field].astimezone(VN).isoformat() if row[field] else ""
                 for field in ("starts_at", "ends_at", "checked_in", "checked_out")]
        writer.writerow([_csv_text(row["warehouse_code"]), _csv_text(row["name"]), row["employee_id"],
                         _csv_text(row["employee_name"]), *times, report["worked_minutes"],
                         report["late_minutes"], report["early_minutes"]])
    return Response("\ufeff" + result.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="attendance.csv"'})
