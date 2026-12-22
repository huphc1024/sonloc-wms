"""Settings request schemas."""

from typing import Dict

from pydantic import BaseModel, Field, field_validator
from services.discounts import FREIGHT_DISCOUNT_SETTING


class UpdateSettingsRequest(BaseModel):
    settings: Dict[str, str] = Field(..., min_length=1)

    @field_validator("settings")
    @classmethod
    def validate_freight_discount(cls, settings):
        value = settings.get(FREIGHT_DISCOUNT_SETTING)
        if value is not None and (not value.isascii() or not value.isdecimal()
                                  or len(value) > 5 or int(value) > 10000):
            raise ValueError("Freight discount must be between 0 and 10000 basis points.")
        return settings
