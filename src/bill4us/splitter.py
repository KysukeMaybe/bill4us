"""Penny-accurate housemate bill splitting."""

from __future__ import annotations

from decimal import Decimal, ROUND_DOWN

from bill4us.config import HousemateConfig
from bill4us.models import HousemateSplit


def calculate_splits(
    total_gbp: Decimal, housemates: list[HousemateConfig]
) -> list[HousemateSplit]:
    """Split total_gbp among housemates according to their weights.

    Distributes any remainder pennies deterministically so the sum of shares
    always equals total_gbp exactly.
    """
    if not housemates:
        return []

    total_pennies = int((total_gbp * 100).to_integral_value(rounding=ROUND_DOWN))
    total_weight = sum(Decimal(str(h.weight)) for h in housemates)
    if total_weight <= 0:
        raise ValueError("Total housemate weight must be positive.")

    raw_pennies = [
        (Decimal(total_pennies) * Decimal(str(h.weight))) / total_weight
        for h in housemates
    ]
    base_pennies = [int(p.to_integral_value(rounding=ROUND_DOWN)) for p in raw_pennies]
    remainder = total_pennies - sum(base_pennies)

    surplus_idx = next(
        (i for i, h in enumerate(housemates) if h.cover_surplus), None
    )
    if surplus_idx is not None:
        base_pennies[surplus_idx] += remainder
    else:
        # Distribute remaining pennies to housemates with the largest fractional parts
        fractions = sorted(
            range(len(housemates)),
            key=lambda i: raw_pennies[i] - base_pennies[i],
            reverse=True,
        )
        for idx in fractions[:remainder]:
            base_pennies[idx] += 1

    return [
        HousemateSplit(
            name=h.name,
            weight=h.weight,
            amount_gbp=Decimal(pennies) / Decimal(100),
        )
        for h, pennies in zip(housemates, base_pennies)
    ]
