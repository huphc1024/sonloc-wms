"""Supported WMS service plans and their runtime limits."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ServicePlan:
    code: str
    name: str
    default_active_warehouse_limit: int
    excluded_api_blueprints: tuple[str, ...]


SERVICE_PLANS = {
    "warehouse": ServicePlan(
        code="warehouse",
        name="WMS Kho",
        default_active_warehouse_limit=1,
        excluded_api_blueprints=("dockd", "inbound", "polling", "pos", "snapshot"),
    ),
}
