"""Validated inputs for package delivery and settlement."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from services.discounts import DiscountRate


Positive = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]
Vnd = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
Reason = Annotated[str, StringConstraints(max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_max_length=500)

    @model_validator(mode="after")
    def reject_nul(self):
        if any(isinstance(value, str) and "\x00" in value for value in vars(self).values()):
            raise ValueError("Invalid text")
        return self


class Stop(Input):
    so_id: Positive
    planned_packages: Positive


class Freight(Input):
    request_id: str = Field(min_length=1, max_length=128)
    declared_receivable_vnd: Vnd | None = None
    declared_payable_vnd: Vnd | None = None

    @model_validator(mode="after")
    def paired(self):
        declared = {"declared_receivable_vnd", "declared_payable_vnd"}
        if self.model_fields_set & declared and None in (self.declared_receivable_vnd, self.declared_payable_vnd):
            raise ValueError("Both declared amounts are required")
        return self


class CreateTrip(Freight):
    warehouse_id: Positive
    carrier_name: str = Field(min_length=1, max_length=200)
    vehicle_plate: str | None = Field(None, max_length=32)
    stops: list[Stop] = Field(min_length=1)


class Delivery(Input):
    request_id: str = Field(min_length=1, max_length=128)
    delivered_packages: int = Field(strict=True, ge=0, le=2**31 - 1)
    pod_reference: str | None = Field(None, max_length=128)
    exception_reason: Reason | None = None


class Settlement(Freight):
    final_receivable_vnd: Vnd
    final_payable_vnd: Vnd
    settlement_reason: Reason | None = None
    discount_bps: DiscountRate | None = None
