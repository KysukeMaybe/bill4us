"""WhatsApp message formatting for monthly utility bill summaries."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from bill4us.config import HousemateConfig
from bill4us.models import BillRecord, DEFAULT_PROVIDERS, UtilityType
from bill4us.splitter import calculate_splits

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


def format_bill_message(
    period: str,
    bills: list[BillRecord],
    housemates: list[HousemateConfig],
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
            provider = DEFAULT_PROVIDERS[utility]
            lines.append(f"{emoji} *{label}* ({provider}): _Pending_")

    lines.extend(["", f"💷 *Total:* *£{total:.2f}*"])

    if housemates:
        splits = calculate_splits(total, housemates)
        lines.extend(["", "👥 *Split Breakdown:*"])
        for split in splits:
            lines.append(f"• {split.name}: *£{split.amount_gbp:.2f}*")

    return "\n".join(lines)
