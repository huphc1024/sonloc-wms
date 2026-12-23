"""Subscription console endpoints using the existing staff session."""

from dataclasses import asdict
from datetime import date
from typing import Annotated, Literal

from flask import current_app, g, jsonify, request
from pydantic import AnyHttpUrl, BaseModel, Field, StringConstraints, field_validator, model_validator

from middleware.auth_middleware import require_auth
from middleware.db import with_db
from routes.admin import admin_bp
from services import renewal_payments, subscription_plan_changes
from services.discounts import DiscountRate
from services.payos_checkout import PayOSError
from services.saas_plans import MAX_ACTIVE_WAREHOUSE_LIMIT, SERVICE_PLANS
from services.tenant_sales_bridge import read_sales, SalesUnavailable
from services.saas_subscriptions import (
    SubscriptionQuotaRequiresPlan,
    SubscriptionPlanChangeRequired,
    can_manage_subscriptions,
    list_subscriptions,
    list_tenant_environments,
    request_tenant_onboarding,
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
    active_warehouse_limit: int | None = Field(default=None, strict=True, ge=1, le=MAX_ACTIVE_WAREHOUSE_LIMIT)
    grace_days: int | None = Field(default=None, strict=True, ge=0, le=90)
    service_ended: bool = Field(default=False, strict=True)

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
    for field in ("active_warehouse_limit", "grace_days", "service_ended"):
        if field in validated.model_fields_set:
            current[field] = getattr(validated, field)
    try:
        saved = save_subscription(validated.tenant, current, validated.revision, validated.note.strip())
    except SubscriptionQuotaRequiresPlan:
        return jsonify({"error": "warehouse_limit_requires_plan"}), 400
    except SubscriptionPlanChangeRequired:
        return jsonify({"error": "schedule_plan_change"}), 409
    if not saved:
        return jsonify({"error": "subscription_conflict"}), 409
    return jsonify({"saved": True})


class SchedulePlanChangeRequest(BaseModel, extra="forbid"):
    plan_code: str
    active_warehouse_limit: int | None = Field(default=None, strict=True, ge=1, le=MAX_ACTIVE_WAREHOUSE_LIMIT)
    revision: int = Field(strict=True, ge=1, le=2**53 - 1)

    @field_validator("plan_code")
    @classmethod
    def validate_plan_code(cls, value):
        if value not in SERVICE_PLANS:
            raise ValueError("Unknown service plan")
        return value


@admin_bp.route("/subscriptions/<tenant>/plan-change", methods=["POST", "DELETE"])
@require_auth
@with_db
def schedule_subscription_plan_change(tenant):
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    if request.method == "DELETE":
        if not subscription_plan_changes.cancel(tenant):
            return jsonify({"error": "subscription_conflict"}), 409
        return jsonify({"plan_change": None})
    return _schedule_subscription_plan_change(tenant)


@validate_body(SchedulePlanChangeRequest)
def _schedule_subscription_plan_change(tenant, validated):
    try:
        change = subscription_plan_changes.schedule(
            tenant, validated.revision, validated.plan_code,
            validated.active_warehouse_limit, g.current_user["username"],
        )
    except subscription_plan_changes.PlanChangeError as error:
        return jsonify({"error": str(error)}), 409
    return jsonify({"plan_change": change}), 200, {"Cache-Control": "no-store"}


class RenewalPricingInput(BaseModel, extra="forbid"):
    revision: int = Field(strict=True, ge=1, le=2**53 - 1)
    net_sales_vnd: int | None = Field(default=None, strict=True, ge=0, le=2**53 - 1)
    sales_reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120,
                                                       pattern=r"^[^\x00-\x1f\x7f]+$")] | None = None
    period: str | None = Field(default=None, pattern=r"^20\d{2}-(?:0[1-9]|1[0-2])$")

    @model_validator(mode="after")
    def reject_null_inputs(self):
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Pricing fields must have values")
        return self


class RenewalRequest(BaseModel, extra="forbid"):
    amount_vnd: int = Field(strict=True, gt=0, le=2**53 - 1)
    next_renewal_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    revision: int = Field(strict=True, ge=0, le=2**53 - 1)
    discount_bps: DiscountRate | None = None
    pricing: RenewalPricingInput | None = None


class RenewalPricingPolicy(BaseModel, extra="forbid"):
    mode: Literal["fixed", "revenue"]
    revision: int = Field(strict=True, ge=0, lt=2**53 - 1)
    fixed_vnd: int | None = Field(default=None, strict=True, gt=0, le=2**53 - 1)
    rate_bps: int | None = Field(default=None, strict=True, gt=0, le=10000)

    @model_validator(mode="after")
    def match_mode(self):
        expected = "fixed_vnd" if self.mode == "fixed" else "rate_bps"
        if self.model_fields_set != {"mode", "revision", expected} or getattr(self, expected) is None:
            raise ValueError("Provide exactly the amount or rate for the selected mode")
        return self


class RenewalDiscountPolicy(BaseModel, extra="forbid"):
    discount_bps: DiscountRate


@admin_bp.put("/subscriptions/<tenant>/renewal-discount")
@require_auth
@with_db
def update_renewal_discount(tenant):
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    return _save_renewal_discount(tenant)


@validate_body(RenewalDiscountPolicy)
def _save_renewal_discount(tenant, validated):
    if not renewal_payments.save_discount_policy(tenant, validated.discount_bps):
        return jsonify({"error": "not_found"}), 404
    return jsonify({"discount_policy_bps": validated.discount_bps})


@with_db
def _payment_operator():
    # Release the staff DB session before making any external request.
    return can_manage_subscriptions()


@admin_bp.put("/subscriptions/<tenant>/renewal-pricing")
@require_auth
def update_renewal_pricing(tenant):
    if not _payment_operator():
        return jsonify({"error": "Permission denied"}), 403
    try:
        fields = RenewalPricingPolicy.model_validate(request.get_json(silent=True))
        policy = renewal_payments.save_pricing_policy(tenant, **fields.model_dump())
    except renewal_payments.PaymentConflict:
        return jsonify({"error": "pricing_conflict"}), 409
    except ValueError:
        return jsonify({"error": "validation_error"}), 400
    if policy is None:
        return jsonify({"error": "not_found"}), 404
    return jsonify({"pricing_policy": policy}), 200, {"Cache-Control": "no-store"}


@admin_bp.route("/subscriptions/<tenant>/renewal-payment", methods=["GET", "POST"])
@admin_bp.post("/subscriptions/<tenant>/renewal-payment/reconcile", defaults={"reconcile": True})
@require_auth
def renewal_payment(tenant, reconcile=False):
    if not _payment_operator():
        return jsonify({"error": "Permission denied"}), 403
    provider = current_app.extensions.get("payos")
    if request.method == "POST":
        if not provider:
            return jsonify({"error": "payments_disabled"}), 404
        body = request.get_json(silent=True)
        try:
            if reconcile:
                if body != {}:
                    return jsonify({"error": "validation_error"}), 400
                renewal_payments.reconcile(provider, tenant)
            else:
                fields = RenewalRequest.model_validate(body)
                renewal = date.fromisoformat(fields.next_renewal_date).isoformat()
                pricing = fields.pricing.model_dump(exclude_unset=True) if fields.pricing else None
                verified = None
                if pricing and pricing.get("period") and not renewal_payments.has_pending_payment(tenant):
                    verified = read_sales(tenant, pricing["period"])
                renewal_payments.start(provider, tenant, fields.amount_vnd, renewal,
                                       fields.revision, g.current_user["username"], rate=fields.discount_bps,
                                       use_discount="discount_bps" in fields.model_fields_set,
                                       pricing=pricing, verified_sales=verified)
        except renewal_payments.PaymentConflict:
            return jsonify({"error": "payment_conflict"}), 409
        except SalesUnavailable:
            return jsonify({"error": "tenant_sales_unavailable"}), 503
        except ValueError:
            return jsonify({"error": "validation_error"}), 400
        except PayOSError:
            if reconcile:
                return jsonify({"error": "payment_unconfirmed"}), 503
            # The saved order remains pending even if POST timed out.
    return jsonify(renewal_payments.overview(tenant, bool(provider))), 200, {"Cache-Control": "no-store"}


@admin_bp.get("/subscriptions/<tenant>/renewal-sales")
@require_auth
def renewal_sales(tenant):
    if not _payment_operator():
        return jsonify({"error": "Permission denied"}), 403
    try:
        report = read_sales(tenant, request.args.get("period"))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except SalesUnavailable:
        return jsonify({"error": "tenant_sales_unavailable"}), 503
    return jsonify(report), 200, {"Cache-Control": "no-store"}


def payos_webhook():
    provider = current_app.extensions["payos"]
    body = request.get_json(silent=True)
    try:
        data = provider.verify(body)
    except PayOSError:
        return jsonify({"error": "invalid_webhook"}), 400
    if body.get("success") is True and body.get("code") == "00" and data.get("code") == "00":
        try:
            renewal_payments.notify(provider, data)
        except PayOSError:
            return jsonify({"error": "payment_unconfirmed"}), 503
    return jsonify({"ok": True})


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
    response = jsonify(**list_tenant_environments(request.args.get("tenant")),
                       plans=[asdict(plan) for plan in SERVICE_PLANS.values()])
    response.headers["Cache-Control"] = "no-store"
    return response


class TenantOnboardingRequest(BaseModel, extra="forbid"):
    tenant: str = Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")
    company_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    plan_code: str
    renewal_date: date


@admin_bp.post("/tenant-environments/onboarding")
@require_auth
@with_db
def onboard_tenant():
    if not can_manage_subscriptions():
        return jsonify({"error": "Permission denied"}), 403
    if not isinstance(request.get_json(silent=True), dict):
        return jsonify({"error": "validation_error"}), 400
    return _request_onboarding()


@validate_body(TenantOnboardingRequest)
def _request_onboarding(validated):
    if validated.plan_code not in SERVICE_PLANS:
        return jsonify({"error": "unknown_plan"}), 400
    try:
        result = request_tenant_onboarding(validated.tenant, validated.company_name, validated.plan_code,
                                           validated.renewal_date.isoformat())
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    if result is None:
        return jsonify({"error": "tenant_environment_conflict"}), 409
    return jsonify(result), 200, {"Cache-Control": "no-store"}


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
