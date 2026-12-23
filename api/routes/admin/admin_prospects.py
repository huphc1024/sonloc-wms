"""Tenant staff survey map and prospect notes."""
from datetime import date
from functools import wraps
import json
from typing import Annotated, Literal
from uuid import UUID

from flask import current_app, g, jsonify, request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import text

from middleware.auth_middleware import require_admin_or_page_permission, require_auth
from middleware.db import with_db
from routes.admin import admin_bp
from services.route_preview import route_preview_response


PREFIX = "/prospects"
STATUS = ("new", "visited", "follow_up", "qualified", "archived")
VIETNAMESE_CAPITALS = (
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊ"
    "ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
)
COLUMNS = (
    "id, name, area, address, latitude, longitude, status, needs, notes, "
    "follow_up_on, version, created_at, updated_at"
)


class ProspectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Annotated[str, StringConstraints(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$")]
    area: Annotated[str, StringConstraints(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$")]
    address: Annotated[str, StringConstraints(max_length=250, pattern=r"^[^\x00-\x1f\x7f]*$")] = ""
    latitude: float = Field(strict=True, ge=-85, le=85, allow_inf_nan=False)
    longitude: float = Field(strict=True, ge=-180, le=180, allow_inf_nan=False)
    status: Literal["new", "visited", "follow_up", "qualified", "archived"]
    needs: Literal["warehouse", "transport", "both", "unknown"]
    notes: Annotated[str, StringConstraints(max_length=1000, pattern=r"^[^\x00]*$")] = ""
    follow_up_on: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = None

    @field_validator("follow_up_on")
    @classmethod
    def valid_calendar_date(cls, value):
        if value is not None:
            date.fromisoformat(value)
        return value


class CreateProspect(ProspectInput):
    request_id: UUID


class UpdateProspect(ProspectInput):
    version: int = Field(strict=True, ge=1, lt=2**31 - 1)


def _send(data, status=200):
    return jsonify(data), status, {"Cache-Control": "no-store"}


def _tenant_only(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_app.config.get("WMS_SAAS_DATABASE"):
            return _send({"error": "not_found"}, 404)
        return view(*args, **kwargs)
    return wrapped


def _format_row(row):
    return {key: value.isoformat() if isinstance(value, date) else value for key, value in row.items()}


def _positive_arg(key, default, maximum):
    number = request.args.get(key, str(default))
    if not number.isascii() or not number.isdecimal() or len(number) > 10:
        raise ValueError
    value = int(number)
    if not 1 <= value <= maximum:
        raise ValueError
    return value


@admin_bp.post(PREFIX + "/route-preview")
@require_auth
@require_admin_or_page_permission("prospect-survey")
@_tenant_only
def prospect_route_preview():
    return route_preview_response()


@admin_bp.get(PREFIX)
@require_auth
@require_admin_or_page_permission("prospect-survey")
@_tenant_only
@with_db
def list_prospects():
    q = request.args.get("q", "").strip()
    area = request.args.get("area", "").strip()
    status = request.args.get("status", "").strip()
    try:
        page = _positive_arg("page", 1, 2**31 - 1)
        per_page = _positive_arg("per_page", 100, 250)
    except ValueError:
        return _send({"error": "validation_error"}, 400)
    if len(q) > 120 or len(area) > 120 or "\x00" in q + area or status not in ("", *STATUS):
        return _send({"error": "validation_error"}, 400)

    clauses = ["status=:status"] if status else ["status <> 'archived'"]
    params = {"status": status, "limit": per_page, "offset": (page - 1) * per_page}
    if area:
        clauses.append("area=:area")
        params["area"] = area
    if q:
        # PostgreSQL clusters initialized with the C locale only lowercase ASCII.
        clauses.append(
            "(strpos(translate(lower(name), :capital, :small), :q) > 0 "
            "OR strpos(translate(lower(address), :capital, :small), :q) > 0 "
            "OR strpos(translate(lower(area), :capital, :small), :q) > 0)"
        )
        params.update(q=q.lower(), capital=VIETNAMESE_CAPITALS, small=VIETNAMESE_CAPITALS.lower())
    where = " AND ".join(clauses)
    rows = g.db.execute(text(
        f"SELECT {COLUMNS} FROM survey_prospects WHERE {where} "
        "ORDER BY created_at DESC,id DESC LIMIT :limit OFFSET :offset"
    ), params).mappings().all()
    total = g.db.execute(text(f"SELECT count(*) FROM survey_prospects WHERE {where}"), params).scalar_one()
    areas = g.db.execute(text("SELECT DISTINCT area FROM survey_prospects ORDER BY area")).scalars().all()
    return _send({"prospects": [_format_row(row) for row in rows], "areas": areas, "total": total})


@admin_bp.post(PREFIX)
@require_auth
@require_admin_or_page_permission("prospect-survey")
@_tenant_only
@with_db
def create_prospect():
    try:
        form = CreateProspect.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _send({"error": "validation_error"}, 400)
    payload = form.model_dump(mode="json", exclude={"request_id"})
    row = g.db.execute(text(f"""
        INSERT INTO survey_prospects(request_id, original_input, name, area, address, latitude, longitude,
                status, needs, notes, follow_up_on, created_by, updated_by)
        VALUES (:request_id, CAST(:original_input AS jsonb), :name, :area, :address, :latitude, :longitude,
                :status, :needs, :notes, CAST(:follow_up_on AS date), :actor, :actor)
        ON CONFLICT (request_id) DO NOTHING
        RETURNING {COLUMNS}
    """), {**form.model_dump(), "original_input": json.dumps(payload), "actor": g.current_user["username"]}).mappings().first()
    if row is not None:
        g.db.commit()
        return _send({"prospect": _format_row(row)}, 201)

    existing = g.db.execute(text(f"""
        SELECT {COLUMNS}, original_input FROM survey_prospects WHERE request_id=:request_id
    """), {"request_id": form.request_id}).mappings().one()
    if existing["original_input"] != payload:
        return _send({"error": "prospect_conflict"}, 409)
    return _send({"prospect": _format_row({key: value for key, value in existing.items()
                                            if key != "original_input"})})


@admin_bp.put(PREFIX + "/<int:prospect_id>")
@require_auth
@require_admin_or_page_permission("prospect-survey")
@_tenant_only
@with_db
def update_prospect(prospect_id):
    if not 1 <= prospect_id <= 2**53 - 1:
        return _send({"error": "not_found"}, 404)
    try:
        form = UpdateProspect.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _send({"error": "validation_error"}, 400)
    row = g.db.execute(text(f"""
        UPDATE survey_prospects
        SET name=:name, area=:area, address=:address, latitude=:latitude, longitude=:longitude,
            status=:status, needs=:needs, notes=:notes, follow_up_on=CAST(:follow_up_on AS date),
            updated_at=clock_timestamp(), updated_by=:actor, version=version+1
        WHERE id=:id AND version=:version
        RETURNING {COLUMNS}
    """), {**form.model_dump(), "id": prospect_id, "actor": g.current_user["username"]}).mappings().first()
    if row is None:
        exists = g.db.execute(text("SELECT 1 FROM survey_prospects WHERE id=:id"), {"id": prospect_id}).scalar()
        return _send({"error": "prospect_conflict"}, 409) if exists else _send({"error": "not_found"}, 404)
    g.db.commit()
    return _send({"prospect": _format_row(row)})
