"""Tests for SQLite BillRepository."""

from decimal import Decimal

from bill4us.db import BillRepository
from bill4us.models import BillRecord, UtilityType


def test_upsert_and_query_bills() -> None:
    repo = BillRepository(":memory:")
    bill1 = BillRecord(
        utility=UtilityType.ELECTRICITY,
        provider="ScottishPower",
        period="2026-12",
        amount_gbp=Decimal("45.00"),
        source="whatsapp_dm",
    )
    repo.upsert_bill(bill1)

    # Update same utility & period
    bill1_updated = BillRecord(
        utility=UtilityType.ELECTRICITY,
        provider="ScottishPower",
        period="2026-12",
        amount_gbp=Decimal("52.50"),
        source="whatsapp_dm",
    )
    repo.upsert_bill(bill1_updated)

    bills = repo.get_bills_for_period("2026-12")
    assert len(bills) == 1
    assert bills[0].amount_gbp == Decimal("52.50")


def test_mark_period_posted() -> None:
    repo = BillRepository(":memory:")
    assert repo.get_posted_at("2026-12") is None
    repo.mark_period_posted("2026-12", "2026-12-01T09:00:00Z")
    assert repo.get_posted_at("2026-12") == "2026-12-01T09:00:00Z"


def test_absences_upsert_and_clear() -> None:
    repo = BillRepository(":memory:")
    assert repo.get_absences_for_period("2026-12") == {}

    repo.set_absence("Bob", "2026-12", 3, "2026-12-10T10:00:00Z")
    assert repo.get_absences_for_period("2026-12") == {"Bob": 3}

    # Update existing
    repo.set_absence("Bob", "2026-12", 5, "2026-12-11T10:00:00Z")
    assert repo.get_absences_for_period("2026-12") == {"Bob": 5}

    # Setting 0 deletes row
    repo.set_absence("Bob", "2026-12", 0, "2026-12-12T10:00:00Z")
    assert repo.get_absences_for_period("2026-12") == {}
