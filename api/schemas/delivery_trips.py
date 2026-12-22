"""Validated inputs for package delivery and settlement."""
from datetime import date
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
    rate_card_id: Positive | None = None
    include_redelivery: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def redelivery_requires_rate_card(self):
        if self.include_redelivery and self.rate_card_id is None:
            raise ValueError("Choose a rate card for the redelivery surcharge")
        return self


class RateCard(Input):
    rate_card_code: str = Field(min_length=1, max_length=80)
    warehouse_id: Positive
    customer_code: str = Field(min_length=1, max_length=50)
    carrier_name: str = Field(min_length=1, max_length=200)
    route_code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
    effective_from: date
    effective_to: date | None = None
    package_receivable_vnd: Vnd
    package_payable_vnd: Vnd
    redelivery_receivable_vnd: Vnd = 0
    redelivery_payable_vnd: Vnd = 0

    @model_validator(mode="after")
    def date_range(self):
        dates = (self.effective_from, self.effective_to)
        if any(day and day.year < 1900 for day in dates):
            raise ValueError("Invalid rate card date")
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("Invalid rate card date range")
        return self
