"""Supported WMS service plans and their runtime limits."""

from dataclasses import dataclass
import re

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


@dataclass(frozen=True)
class ServicePlan:
    code: str
    name: str
    default_active_warehouse_limit: int
    excluded_api_blueprints: tuple[str, ...]
    delivery_trip_writes: bool = False


MAX_ACTIVE_WAREHOUSE_LIMIT = 2**31 - 1


WAREHOUSE_EXCLUSIONS = ("dockd", "inbound", "polling", "pos", "snapshot")
SERVICE_PLANS = {
    "warehouse": ServicePlan(
        code="warehouse",
        name="WMS Kho",
        default_active_warehouse_limit=1,
        excluded_api_blueprints=WAREHOUSE_EXCLUSIONS,
    ),
    "warehouse_transport": ServicePlan(
        code="warehouse_transport",
        name="Kho + Vận tải",
        default_active_warehouse_limit=2,
        excluded_api_blueprints=WAREHOUSE_EXCLUSIONS,
        delivery_trip_writes=True,
    ),
}


def validate_pilot_tenant(tenant, database_url):
    """Keep a managed entitlement tied to its provisioned PostgreSQL database."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", tenant):
        raise ValueError("Set WMS_PILOT_TENANT to the provisioned tenant code.")
    try:
        database = make_url(database_url)
    except ArgumentError:
        raise ValueError("Pilot DATABASE_URL is invalid.") from None
    if database.get_backend_name() != "postgresql" or database.database != f"wms_pilot_{tenant}":
        raise ValueError("Pilot database name does not match WMS_PILOT_TENANT.")
