"""WhatsApp message formatting for monthly utility bill summaries."""

from __future__ import annotations

import calendar
from datetime import datetime
from decimal import Decimal
from typing import Optional

from bill4us.config import HousemateConfig
from bill4us.models import BillRecord, DEFAULT_PROVIDERS, UtilityType
from bill4us.splitter import calculate_electricity_splits, calculate_splits

_UTILITY_LABELS: dict[UtilityType, tuple[str, str]] = {
    UtilityType.ELECTRICITY: ("⚡", "Electricity"),
    UtilityType.GAS: ("🔥", "Gas"),
    UtilityType.WATER: ("💧", "Water"),
}


def _format_period_label(period: str) -> str:
    """Convert YYYY-MM into a human-readable label like 'December 2026'."""
    try:
        dt = datetime.strptime(period, "%Y-%m")
        return dt.strftime("%B %Y")
    except ValueError:
        return period


def _previous_period(period: str) -> Optional[str]:
    """Return the YYYY-MM string immediately preceding period."""
    try:
        year, month = map(int, period.split("-"))
    except ValueError:
        return None
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def build_comparison_label(
    period: str,
    current_total: Decimal,
    prior_totals: dict[str, Decimal],
) -> Optional[str]:
    """Compare current_total against prior months and return a status label."""
    if not prior_totals:
        return None

    is_highest = current_total > max(prior_totals.values())
    is_lowest = current_total < min(prior_totals.values())

    if is_highest:
        return "📈 *Highest*"
    if is_lowest:
        return "📉 *Lowest*"

    prev_period = _previous_period(period)
    prev_total = prior_totals.get(prev_period) if prev_period else None
    if prev_total is None:
        return None

    diff = current_total - prev_total
    if diff > 0:
        return f"📈 Higher than last month (+£{diff:.2f})"
    if diff < 0:
        return f"📉 Lower than last month (-£{abs(diff):.2f})"
    return "➡️ Same as last month"


def format_bill_message(
    period: str,
    bills: list[BillRecord],
    housemates: list[HousemateConfig],
    prior_totals: Optional[dict[str, Decimal]] = None,
    provider_names: Optional[dict[UtilityType, str]] = None,
    absences: Optional[dict[str, int]] = None,
) -> str:
    """Render a WhatsApp-ready bill breakdown and housemate split."""
    by_utility = {bill.utility: bill for bill in bills}
    period_label = _format_period_label(period)

    lines: list[str] = [
        f"🏠 *27B Filey Street Bills — {period_label}*",
        "",
    ]

    total = Decimal("0.00")
    for utility in (UtilityType.ELECTRICITY, UtilityType.GAS, UtilityType.WATER):
        emoji, label = _UTILITY_LABELS[utility]
        bill = by_utility.get(utility)
        if bill is not None:
            total += bill.amount_gbp
            due_part = f" (due {bill.due_date})" if bill.due_date else ""
            lines.append(
                f"{emoji} *{label}* ({bill.provider}): *£{bill.amount_gbp:.2f}*{due_part}"
            )
        else:
            provider = (provider_names or {}).get(utility) or DEFAULT_PROVIDERS[utility]
            lines.append(f"{emoji} *{label}* ({provider}): _Pending_")

    lines.extend(["", f"💷 *Total:* *£{total:.2f}*"])

    if prior_totals:
        label = build_comparison_label(period, total, prior_totals)
        if label:
            lines.append(label)

    if housemates:
        elec_bill = by_utility.get(UtilityType.ELECTRICITY)
        active_absences = {
            h.name: d
            for h in housemates
            if (d := (absences or {}).get(h.name, 0)) > 0
        }
        days_in_month = 0
        total_present = 0
        if elec_bill is not None and active_absences:
            try:
                year, month = map(int, period.split("-"))
                days_in_month = calendar.monthrange(year, month)[1]
                total_present = sum(
                    max(0, days_in_month - active_absences.get(h.name, 0))
                    for h in housemates
                )
            except ValueError:
                days_in_month = 0
                total_present = 0

        if elec_bill is not None and active_absences and total_present > 0:
            elec_splits = calculate_electricity_splits(
                elec_bill.amount_gbp, housemates, days_in_month, active_absences
            )
            other_total = total - elec_bill.amount_gbp
            other_splits = (
                calculate_splits(other_total, housemates)
                if other_total > Decimal("0.00")
                else [s.model_copy(update={"amount_gbp": Decimal("0.00")}) for s in elec_splits]
            )
            lines.extend(["", "👥 *Split Breakdown:*"])
            away_note = ", ".join(
                f"{name} ({days}d)" for name, days in active_absences.items()
            )
            lines.append(f"_Electricity adjusted for days away: {away_note}_")
            for elec_s, other_s in zip(elec_splits, other_splits):
                combined = elec_s.amount_gbp + other_s.amount_gbp
                lines.append(f"• {elec_s.name}: *£{combined:.2f}*")
        else:
            splits = calculate_splits(total, housemates)
            lines.extend(["", "👥 *Split Breakdown:*"])
            for split in splits:
                lines.append(f"• {split.name}: *£{split.amount_gbp:.2f}*")

    return "\n".join(lines)
