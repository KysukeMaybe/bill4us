"""Tests for penny-accurate housemate bill splitting."""

from decimal import Decimal

from bill4us.config import HousemateConfig
from bill4us.splitter import calculate_electricity_splits, calculate_splits


def test_equal_split_with_penny_remainder() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
        HousemateConfig(name="Charlie", weight=1.0),
    ]
    splits = calculate_splits(Decimal("100.00"), housemates)
    assert len(splits) == 3
    assert sum(s.amount_gbp for s in splits) == Decimal("100.00")
    assert [s.amount_gbp for s in splits] == [
        Decimal("33.34"),
        Decimal("33.33"),
        Decimal("33.33"),
    ]


def test_weighted_split() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=2.0),
        HousemateConfig(name="Bob", weight=1.0),
    ]
    splits = calculate_splits(Decimal("90.00"), housemates)
    assert splits[0].amount_gbp == Decimal("60.00")
    assert splits[1].amount_gbp == Decimal("30.00")


def test_empty_housemates() -> None:
    assert calculate_splits(Decimal("50.00"), []) == []


def test_cover_surplus_assigns_all_remainder_pennies_to_one_person() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0, cover_surplus=True),
        HousemateConfig(name="Bob", weight=1.0),
        HousemateConfig(name="Charlie", weight=1.0),
        HousemateConfig(name="Dave", weight=1.0),
    ]
    splits = calculate_splits(Decimal("76.42"), housemates)
    assert sum(s.amount_gbp for s in splits) == Decimal("76.42")
    assert [s.amount_gbp for s in splits] == [
        Decimal("19.12"),
        Decimal("19.10"),
        Decimal("19.10"),
        Decimal("19.10"),
    ]


def test_electricity_split_single_traveller() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
        HousemateConfig(name="Charlie", weight=1.0),
        HousemateConfig(name="Dave", weight=1.0),
    ]
    splits = calculate_electricity_splits(
        Decimal("120.00"), housemates, days_in_month=30, absences={"Bob": 3}
    )
    assert sum(s.amount_gbp for s in splits) == Decimal("120.00")
    by_name = {s.name: s.amount_gbp for s in splits}
    assert by_name["Bob"] == Decimal("27.69")
    assert by_name["Alice"] == Decimal("30.77")
    assert by_name["Charlie"] == Decimal("30.77")
    assert by_name["Dave"] == Decimal("30.77")


def test_electricity_split_multiple_travellers_and_cover_surplus() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0, cover_surplus=True),
        HousemateConfig(name="Bob", weight=1.0),
        HousemateConfig(name="Charlie", weight=1.0),
        HousemateConfig(name="Dave", weight=1.0),
    ]
    splits = calculate_electricity_splits(
        Decimal("120.00"),
        housemates,
        days_in_month=30,
        absences={"Bob": 3, "Charlie": 6},
    )
    assert sum(s.amount_gbp for s in splits) == Decimal("120.00")
    by_name = {s.name: s.amount_gbp for s in splits}
    # 30, 27, 24, 30 -> total 111 person-days
    assert by_name["Alice"] == Decimal("32.45")  # absorbs +2p remainder
    assert by_name["Dave"] == Decimal("32.43")
    assert by_name["Bob"] == Decimal("29.18")
    assert by_name["Charlie"] == Decimal("25.94")


def test_electricity_split_only_one_person_stays() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
        HousemateConfig(name="Charlie", weight=1.0),
    ]
    splits = calculate_electricity_splits(
        Decimal("90.00"),
        housemates,
        days_in_month=30,
        absences={"Bob": 30, "Charlie": 30},
    )
    by_name = {s.name: s.amount_gbp for s in splits}
    assert by_name == {
        "Alice": Decimal("90.00"),
        "Bob": Decimal("0.00"),
        "Charlie": Decimal("0.00"),
    }


def test_electricity_split_all_away_falls_back() -> None:
    housemates = [
        HousemateConfig(name="Alice", weight=1.0),
        HousemateConfig(name="Bob", weight=1.0),
    ]
    splits = calculate_electricity_splits(
        Decimal("100.00"),
        housemates,
        days_in_month=30,
        absences={"Alice": 30, "Bob": 30},
    )
    assert [s.amount_gbp for s in splits] == [Decimal("50.00"), Decimal("50.00")]
