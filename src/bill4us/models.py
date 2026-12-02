"""Domain models for utility bills and housemate splits."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class UtilityType(str, Enum):
    """Supported household utilities."""

    ELECTRICITY = "electricity"
    GAS = "gas"
    WATER = "water"


DEFAULT_PROVIDERS: dict[UtilityType, str] = {
    UtilityType.ELECTRICITY: "ScottishPower",
    UtilityType.GAS: "Octopus Energy",
    UtilityType.WATER: "Yorkshire Water",
}


class BillRecord(BaseModel):
    """A single utility bill entry for a billing period (YYYY-MM)."""

    utility: UtilityType
    provider: str
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    amount_gbp: Decimal = Field(ge=Decimal("0.00"))
    due_date: Optional[str] = None
    source: str = "manual"
    notes: Optional[str] = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class HousemateSplit(BaseModel):
    """Calculated share for a single housemate."""

    name: str
    weight: float
    amount_gbp: Decimal
