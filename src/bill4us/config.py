"""Configuration loading from environment variables (.env) and config.toml."""

from __future__ import annotations

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from bill4us.models import UtilityType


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
    fixed_bills: dict[UtilityType, Decimal] = Field(default_factory=dict)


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
    """Load housemate and schedule configuration from a TOML file."""
    config_path = Path(path)
    if not config_path.exists():
        return AppConfig()
    with config_path.open("rb") as f:
        raw = tomllib.load(f)
    return AppConfig.model_validate(raw)
