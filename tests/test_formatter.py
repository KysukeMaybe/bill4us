"""Tests for WhatsApp bill summary formatter."""

from decimal import Decimal

from bill4us.config import HousemateConfig
from bill4us.formatter import build_comparison_label, format_bill_message
from bill4us.models import BillRecord, UtilityType


def test_format_full_and_partial_bills() -> None:
    bills = [
        BillRecord(
            utility=UtilityType.ELECTRICITY,
            provider="ScottishPower",
            period="2026-12",
            amount_gbp=Decimal("50.00"),
        ),
        BillRecord(
            utility=UtilityType.GAS,
            provider="Octopus Energy",
            period="2026-12",
            amount_gbp=Decimal("40.00"),
        ),
    ]
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
    ]
    msg = format_bill_message("2026-12", bills, housemates)
    assert "December 2026" in msg
    assert "ScottishPower): *£50.00*" in msg
    assert "Octopus Energy): *£40.00*" in msg
    assert "Yorkshire Water): _Pending_" in msg
    assert "*Total:* *£90.00*" in msg
    assert "Alice: *£45.00*" in msg
    assert "Bob: *£45.00*" in msg


def test_comparison_labels() -> None:
    prior = {"2026-10": Decimal("100.00"), "2026-11": Decimal("80.00")}

    # Highest
    assert build_comparison_label("2026-12", Decimal("110.00"), prior) == "📈 *Highest*"
    # Higher than last month, not highest
    assert (
        build_comparison_label("2026-12", Decimal("90.00"), prior)
        == "📈 Higher than last month (+£10.00)"
    )
    # Lowest
    assert build_comparison_label("2026-12", Decimal("70.00"), prior) == "📉 *Lowest*"
    # Lower than last month, not lowest (e.g. Oct=80, Nov=100, Dec=90)
    prior2 = {"2026-10": Decimal("80.00"), "2026-11": Decimal("100.00")}
    assert (
        build_comparison_label("2026-12", Decimal("90.00"), prior2)
        == "📉 Lower than last month (-£10.00)"
    )
    # January year rollover (2027-01 compares against 2026-12)
    assert (
        build_comparison_label("2027-01", Decimal("95.00"), {"2026-12": Decimal("90.00")})
        == "📈 *Highest*"
    )
    # No prior months -> None
    assert build_comparison_label("2026-12", Decimal("90.00"), {}) is None


def test_format_message_with_electricity_absence() -> None:
    bills = [
        BillRecord(
            utility=UtilityType.ELECTRICITY,
            provider="ScottishPower",
            period="2026-11",  # 30-day month
            amount_gbp=Decimal("120.00"),
        ),
        BillRecord(
            utility=UtilityType.GAS,
            provider="Octopus Energy",
            period="2026-11",
            amount_gbp=Decimal("40.00"),
        ),
    ]
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
        HousemateConfig(name="Charlie", weight=1.0),
        HousemateConfig(name="Dave", weight=1.0),
    ]
    msg = format_bill_message("2026-11", bills, housemates, absences={"Bob": 3})
    assert "_Electricity adjusted for days away: Bob (3d)_" in msg
    # Electricity: Bob 27.69, others 30.77; Gas: 10.00 each
    assert "Bob: *£37.69*" in msg
    assert "Alice: *£40.77*" in msg
    assert "Charlie: *£40.77*" in msg
    assert "Dave: *£40.77*" in msg


def test_format_message_absence_edge_branches() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
    ]

    # 1. No electricity bill (pending) -> absences ignored, no note
    gas_only = [
        BillRecord(
            utility=UtilityType.GAS,
            provider="Octopus Energy",
            period="2026-11",
            amount_gbp=Decimal("40.00"),
        )
    ]
    msg_no_elec = format_bill_message("2026-11", gas_only, housemates, absences={"Bob": 5})
    assert "Electricity adjusted" not in msg_no_elec
    assert "Alice: *£20.00*" in msg_no_elec
    assert "Bob: *£20.00*" in msg_no_elec

    # 2. Electricity only (other_total == 0)
    elec_only = [
        BillRecord(
            utility=UtilityType.ELECTRICITY,
            provider="ScottishPower",
            period="2026-11",
            amount_gbp=Decimal("100.00"),
        )
    ]
    msg_elec_only = format_bill_message("2026-11", elec_only, housemates, absences={"Bob": 30})
    assert "_Electricity adjusted for days away: Bob (30d)_" in msg_elec_only
    assert "Alice: *£100.00*" in msg_elec_only
    assert "Bob: *£0.00*" in msg_elec_only

    # 3. Everyone away all month -> falls back with no adjustment note
    msg_all_away = format_bill_message(
        "2026-11", elec_only, housemates, absences={"Alice": 30, "Bob": 30}
    )
    assert "Electricity adjusted" not in msg_all_away
    assert "Alice: *£50.00*" in msg_all_away
    assert "Bob: *£50.00*" in msg_all_away
