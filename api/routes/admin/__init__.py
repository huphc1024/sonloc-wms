"""
Admin CRUD endpoints for the web admin panel.
Covers warehouses, zones, bins, items, POs, SOs, users, audit log,
inventory overview, CSV import, and dashboard stats.
"""

import logging
import os

from flask import Blueprint, g, jsonify
from sqlalchemy.exc import IntegrityError
from middleware.auth_middleware import require_auth, require_admin_or_page_permission
from services.route_preview import routing_provider

admin_bp = Blueprint("admin", __name__)

VALID_ZONE_TYPES = ("RECEIVING", "STORAGE", "PICKING", "STAGING", "SHIPPING")
VALID_BIN_TYPES = ("Staging", "PickableStaging", "Pickable", "Quarantine")
VALID_ROLES = ("ADMIN", "USER")


_LOGGER = logging.getLogger(__name__)


@admin_bp.get("/maps/config")
@require_auth
@require_admin_or_page_permission("delivery-trips", "prospect-survey")
def maps_config():
    return jsonify(provider=routing_provider(), browser_key=os.environ.get("WMS_GOOGLE_MAPS_BROWSER_KEY", "").strip()), 200, {
        "Cache-Control": "no-store",
    }


@admin_bp.errorhandler(IntegrityError)
def _admin_integrity_error(exc):
    """#211 defense-in-depth: any IntegrityError that escapes a
    handler's local try/except surfaces here as a structured 409
    instead of leaking as a generic 500. The constraint name
    (when psycopg2 exposes it via diag) goes in the body so
    operators can map the failure to the schema directly."""
    try:
        g.db.rollback()
    except Exception:  # noqa: BLE001
        pass
    constraint = None
    diag = getattr(getattr(exc, "orig", None), "diag", None)
    if diag is not None:
        constraint = getattr(diag, "constraint_name", None)
    _LOGGER.warning(
        "admin IntegrityError surfaced as 409: constraint=%s detail=%s",
        constraint,
        getattr(getattr(exc, "orig", None), "diag", None)
        and getattr(exc.orig.diag, "message_detail", None),
    )
    body = {"error": "integrity_constraint_violation"}
    if constraint:
        body["constraint"] = constraint
    return jsonify(body), 409


from routes.admin import (  # noqa: E402, F401
    admin_ai,
    admin_attendance,
    admin_dashboard,
    admin_delivery_trips,
    admin_channels,
    admin_connectors,
    admin_consumer_groups,
    admin_customer_users,
    admin_customers,
    admin_inbound,
    admin_items,
    admin_notifications,
    admin_orders,
    admin_rma_discrepancies,
    admin_pick_batches,
    admin_pos,
    admin_prospects,
    admin_search,
    admin_subscriptions,
    admin_tokens,
    admin_transfer_orders,
    admin_users,
    admin_vendors,
    admin_warehouse,
    admin_warehouse_map,
    admin_webhooks,
    admin_pallets,
    admin_billing,
    admin_rate_cards,
    admin_rentals,
    admin_vehicle_movements,
)
