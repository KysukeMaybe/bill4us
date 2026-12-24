"""Tests for BillService per-utility modes (api, fixed, manual) and overrides."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from bill4us.config import (
    AppConfig,
    HousemateConfig,
    Settings,
    UtilityConfig,
    UtilityMode,
)
from bill4us.db import BillRepository
from bill4us.models import UtilityType
from bill4us.service import BillService


async def test_fixed_bills_populated_and_overridable() -> None:
    settings = Settings(_env_file=None)
    app_config = AppConfig(
        housemates=[
            HousemateConfig(name="Alice", weight=1.0),
            HousemateConfig(name="Bob", weight=1.0),
        ],
        utilities={
            UtilityType.WATER: UtilityConfig(
                mode=UtilityMode.FIXED,
                provider="Yorkshire Water",
                amount=Decimal("35.00"),
            ),
        },
    )
    repo = BillRepository(":memory:")
    service = BillService(settings=settings, app_config=app_config, repo=repo)

    # First refresh populates fixed water bill
    summary = await service.build_summary_message(period="2026-12", refresh=True)
    assert "Yorkshire Water): *£35.00*" in summary
    assert "Alice: *£17.50*" in summary

    # Manual override for water updates the ongoing fixed plan for future months too
    service.add_manual_bill(UtilityType.WATER, Decimal("42.00"), period="2026-12")
    summary_after = await service.build_summary_message(period="2026-12", refresh=True)
    assert "Yorkshire Water): *£42.00*" in summary_after
    assert "Alice: *£21.00*" in summary_after

    # Next month should automatically use the updated £42.00 water plan
    next_month = await service.build_summary_message(period="2027-01", refresh=True)
    assert "Yorkshire Water): *£42.00*" in next_month

    # Manual electricity entry should NOT carry over to future months
    service.add_manual_bill(UtilityType.ELECTRICITY, Decimal("50.00"), period="2026-12")
    next_month_elec = await service.build_summary_message(period="2027-01", refresh=True)
    assert "ScottishPower): _Pending_" in next_month_elec


async def test_all_utilities_fixed_with_custom_provider() -> None:
    settings = Settings(_env_file=None)
    app_config = AppConfig(
        housemates=[HousemateConfig(name="Alice", weight=1.0)],
        utilities={
            UtilityType.ELECTRICITY: UtilityConfig(
                mode=UtilityMode.FIXED, provider="E.ON", amount=Decimal("60.00")
            ),
            UtilityType.GAS: UtilityConfig(
                mode=UtilityMode.FIXED, provider="Octopus Fixed", amount=Decimal("40.00")
            ),
            UtilityType.WATER: UtilityConfig(
                mode=UtilityMode.FIXED, provider="Yorkshire Water", amount=Decimal("30.00")
            ),
        },
    )
    repo = BillRepository(":memory:")
    service = BillService(settings=settings, app_config=app_config, repo=repo)

    summary = await service.build_summary_message(period="2026-12", refresh=True)
    assert "E.ON): *£60.00*" in summary
    assert "Octopus Fixed): *£40.00*" in summary
    assert "Yorkshire Water): *£30.00*" in summary
    assert "*Total:* *£130.00*" in summary


def test_fixed_mode_requires_amount() -> None:
    with pytest.raises(ValidationError):
        UtilityConfig(mode=UtilityMode.FIXED, provider="Yorkshire Water")


def test_set_absence_validation_and_case_insensitive() -> None:
    settings = Settings(_env_file=None)
    app_config = AppConfig(
        housemates=[
            HousemateConfig(name="Alice", weight=1.0),
            HousemateConfig(name="Bob", weight=1.0),
        ]
    )
    repo = BillRepository(":memory:")
    service = BillService(settings=settings, app_config=app_config, repo=repo)

    canonical, period, days = service.set_absence("bob", 3, period="2026-11")
    assert (canonical, period, days) == ("Bob", "2026-11", 3)
    assert repo.get_absences_for_period("2026-11") == {"Bob": 3}

    # Setting 0 clears it
    service.set_absence("BOB", 0, period="2026-11")
    assert repo.get_absences_for_period("2026-11") == {}

    # Unknown name
    with pytest.raises(ValueError, match="Unknown housemate"):
        service.set_absence("Eve", 3, period="2026-11")

    # Negative days
    with pytest.raises(ValueError, match="days_away must be between 0 and 30"):
        service.set_absence("Bob", -1, period="2026-11")

    # Exceeds days in November (30)
    with pytest.raises(ValueError, match="days_away must be between 0 and 30"):
        service.set_absence("Bob", 31, period="2026-11")


async def test_build_summary_message_applies_absences() -> None:
    settings = Settings(_env_file=None)
    app_config = AppConfig(
        housemates=[
            HousemateConfig(name="Alice", weight=1.0),
            HousemateConfig(name="Bob", weight=1.0),
        ]
    )
    repo = BillRepository(":memory:")
    service = BillService(settings=settings, app_config=app_config, repo=repo)

    service.add_manual_bill(UtilityType.ELECTRICITY, Decimal("100.00"), period="2026-11")
    service.set_absence("Bob", 30, period="2026-11")

    summary = await service.build_summary_message(period="2026-11", refresh=False)
    assert "_Electricity adjusted for days away: Bob (30d)_" in summary
    assert "Alice: *£100.00*" in summary
    assert "Bob: *£0.00*" in summary
