"""Percentage discounts for integer VND amounts."""
from typing import Annotated

from pydantic import Field

DiscountRate = Annotated[int, Field(strict=True, ge=0, le=10000)]
FREIGHT_DISCOUNT_SETTING = "freight_discount_bps"


def discount_vnd(gross_vnd, rate_bps):
    return (gross_vnd * rate_bps + 5000) // 10000
