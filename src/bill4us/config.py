"""Configuration loading from environment variables (.env) and config.toml."""

from __future__ import annotations

import tomllib
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from bill4us.models import DEFAULT_PROVIDERS, UtilityType


class UtilityMode(str, Enum):
    """How a utility's monthly bill is obtained."""

    API = "api"
    FIXED = "fixed"
    MANUAL = "manual"


class UtilityConfig(BaseModel):
    """Per-utility billing mode, provider name, and optional fixed amount."""

    mode: UtilityMode = UtilityMode.MANUAL
    provider: str = ""
    amount: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))

    @model_validator(mode="after")
    def _validate_fixed_amount(self) -> "UtilityConfig":
        if self.mode == UtilityMode.FIXED and self.amount is None:
            raise ValueError("Utility with mode='fixed' must specify an 'amount'.")
        return self


def _default_utilities() -> dict[UtilityType, UtilityConfig]:
    return {
        UtilityType.ELECTRICITY: UtilityConfig(
            mode=UtilityMode.MANUAL,
            provider=DEFAULT_PROVIDERS[UtilityType.ELECTRICITY],
        ),
        UtilityType.GAS: UtilityConfig(
            mode=UtilityMode.API,
            provider=DEFAULT_PROVIDERS[UtilityType.GAS],
        ),
        UtilityType.WATER: UtilityConfig(
            mode=UtilityMode.MANUAL,
            provider=DEFAULT_PROVIDERS[UtilityType.WATER],
        ),
    }


class HousemateConfig(BaseModel):
    """A housemate participating in bill splits."""

    name: str
    weight: float = Field(default=1.0, gt=0)
    cover_surplus: bool = False


class ScheduleConfig(BaseModel):
    """Monthly automatic posting schedule."""

    enabled: bool = False
    day_of_month: int = Field(default=1, ge=1, le=28)
    hour: int = Field(default=9, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    timezone: str = "Europe/London"


class AppConfig(BaseModel):
    """Parsed contents of config.toml."""

    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    housemates: list[HousemateConfig] = Field(default_factory=list)
    utilities: dict[UtilityType, UtilityConfig] = Field(
        default_factory=_default_utilities
    )
    fixed_bills: dict[UtilityType, Decimal] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _merge_defaults_and_legacy_fixed(self) -> "AppConfig":
        merged = _default_utilities()
        merged.update(self.utilities)
        for utility, amount in self.fixed_bills.items():
            if utility not in self.utilities:
                merged[utility] = UtilityConfig(
                    mode=UtilityMode.FIXED,
                    provider=DEFAULT_PROVIDERS[utility],
                    amount=amount,
                )
        self.utilities = merged
        return self


class Settings(BaseSettings):
    """Environment-backed runtime settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    whatsapp_group_jid: str = ""
    whatsapp_group_name: str = ""
    whatsapp_admin_numbers: str = ""
    whatsapp_session_db: str = "data/session.db"

    bill4us_db_path: str = "data/bills.db"
    bill4us_config_path: str = "config.toml"

    # Octopus Energy (Gas)
    octopus_api_key: str = ""
    octopus_account_number: str = ""
    octopus_email: str = ""
    octopus_password: str = ""

    @property
    def admin_numbers(self) -> set[str]:
        """Return normalized set of admin phone numbers."""
        return {
            n.strip().lstrip("+")
            for n in self.whatsapp_admin_numbers.split(",")
            if n.strip()
        }


def load_app_config(path: str | Path) -> AppConfig:
    """Load housemate, utility, and schedule configuration from a TOML file."""
    config_path = Path(path)
    if not config_path.exists():
        return AppConfig()
    with config_path.open("rb") as f:
        raw = tomllib.load(f)
    return AppConfig.model_validate(raw)
