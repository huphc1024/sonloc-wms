"""Subscription console endpoints using the existing staff session."""

from dataclasses import asdict
from datetime import date
from typing import Annotated, Literal

from flask import jsonify, request
from pydantic import AnyHttpUrl, BaseModel, Field, StringConstraints, field_validator

from middleware.auth_middleware import require_auth
from middleware.db import with_db
from routes.admin import admin_bp
from services.saas_plans import SERVICE_PLANS
from services.saas_subscriptions import (
    can_manage_subscriptions,
    list_subscriptions,
    list_tenant_environments,
    save_subscription,
    save_tenant_environment,
)
from utils.validation import validate_body


class SaveSubscriptionRequest(BaseModel):
    tenant: str = Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")
    renewal_date: date
    payment_status: Literal["pending", "paid", "failed"]
    revision: int = Field(ge=0, le=2**53 - 1)
    note: str = Field(default="", max_length=500)
    plan_code: str | None = None

    @field_validator("plan_code")
    @classmethod
    def validate_plan_code(cls, value):
        if value is not None and value not in SERVICE_PLANS:
            raise ValueError("Unknown service plan")
        return value


@admin_bp.get("/subscriptions/access")
@require_auth
@with_db
def subscription_access():
    return jsonify({"allowed": can_manage_subscriptions()})


@admin_bp.get("/subscriptions/plans")
@require_auth
@with_db
def subscription_plans():
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    response = jsonify({"plans": [asdict(plan) for plan in SERVICE_PLANS.values()]})
    response.headers["Cache-Control"] = "no-store"
    return response


@admin_bp.get("/subscriptions")
@require_auth
@with_db
def subscriptions():
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    response = jsonify({
        **list_subscriptions(request.args.get("tenant")),
        "plans": [asdict(plan) for plan in SERVICE_PLANS.values()],
    })
    response.headers["Cache-Control"] = "no-store"
    return response


@admin_bp.post("/subscriptions")
@require_auth
@with_db
def update_subscription():
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    if request.mimetype == "application/json" and isinstance(request.get_json(silent=True), list):
        return jsonify({"error": "validation_error"}), 400
    return _save_subscription()


@validate_body(SaveSubscriptionRequest)
def _save_subscription(validated):
    current = {
        "renewal_date": validated.renewal_date.isoformat(),
        "payment_status": validated.payment_status,
        "plan_code": validated.plan_code,
    }
    if not save_subscription(validated.tenant, current, validated.revision, validated.note.strip()):
        return jsonify({"error": "subscription_conflict"}), 409
    return jsonify({"saved": True})


class SaveTenantEnvironmentRequest(BaseModel):
    tenant: str = Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")
    company_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    environment: Literal["pilot", "staging", "production"]
    status: Literal["planned", "ready", "suspended", "retired"]
    admin_url: AnyHttpUrl | None = None
    portal_url: AnyHttpUrl | None = None
    app_version: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+~-]{0,79}$")
    schema_version: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+~-]{0,79}$")
    revision: int = Field(ge=0, le=2**53 - 1)
    note: str = Field(default="", max_length=500)

    @field_validator("revision", mode="before")
    @classmethod
    def reject_boolean_revision(cls, value):
        if isinstance(value, bool):
            raise ValueError("Revision must be an integer")
        return value

    @field_validator("admin_url", "portal_url")
    @classmethod
    def validate_public_address(cls, value):
        if value is not None and (
            len(str(value)) > 300 or value.username is not None or value.password is not None
            or value.query is not None or value.fragment is not None
        ):
            raise ValueError("Enter an HTTP(S) address without credentials, query or fragment")
        return value


@admin_bp.get("/tenant-environments")
@require_auth
@with_db
def tenant_environments():
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    response = jsonify(list_tenant_environments(request.args.get("tenant")))
    response.headers["Cache-Control"] = "no-store"
    return response


@admin_bp.post("/tenant-environments")
@require_auth
@with_db
def update_tenant_environment():
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    if request.is_json and not isinstance(request.get_json(silent=True), dict):
        return jsonify({"error": "validation_error"}), 400
    return _save_tenant_environment()


@validate_body(SaveTenantEnvironmentRequest)
def _save_tenant_environment(validated):
    current = validated.model_dump(mode="json", exclude={"tenant", "revision", "note"})
    if not save_tenant_environment(validated.tenant, current, validated.revision, validated.note.strip()):
        return jsonify({"error": "tenant_environment_conflict"}), 409
    return jsonify({"saved": True})
