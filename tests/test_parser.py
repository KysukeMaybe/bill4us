"""Tests for ScottishPower & Yorkshire Water bill text parser."""

from decimal import Decimal

from bill4us.models import UtilityType
from bill4us.providers.parser import parse_bill_text


def test_parse_yorkshire_water_bill() -> None:
    sample = (
        "Yorkshire Water Services Ltd\n"
        "Your latest water and sewerage bill\n"
        "Total amount due: £38.45\n"
        "Payment due date: 18/12/2026\n"
    )
    bill = parse_bill_text(sample, period_hint="2026-12")
    assert bill is not None
    assert bill.utility == UtilityType.WATER
    assert bill.provider == "Yorkshire Water"
    assert bill.amount_gbp == Decimal("38.45")
    assert bill.due_date == "18/12/2026"


def test_parse_scottishpower_topup_text() -> None:
    sample = (
        "ScottishPower Pay As You Go Smart Meter\n"
        "Top-up amount: £50.00\n"
    )
    bill = parse_bill_text(sample, period_hint="2026-12")
    assert bill is not None
    assert bill.utility == UtilityType.ELECTRICITY
    assert bill.provider == "ScottishPower"
    assert bill.amount_gbp == Decimal("50.00")
