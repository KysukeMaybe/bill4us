"""Shared orchestration service for collecting bills and rendering summaries."""

from __future__ import annotations

import calendar
import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from bill4us.config import AppConfig, Settings, UtilityMode
from bill4us.db import BillRepository
from bill4us.formatter import format_bill_message
from bill4us.models import BillRecord, DEFAULT_PROVIDERS, UtilityType
from bill4us.providers.octopus import OctopusClient

logger = logging.getLogger(__name__)


def current_period() -> str:
    """Return current UTC billing period as YYYY-MM."""
    return datetime.now(timezone.utc).strftime("%Y-%m")


class BillService:
    """Coordinates provider fetching, SQLite storage, and message formatting."""

    def __init__(
        self,
        settings: Settings,
        app_config: AppConfig,
        repo: BillRepository,
        octopus: Optional[OctopusClient] = None,
    ) -> None:
        self.settings = settings
        self.app_config = app_config
        self.repo = repo
        self.octopus = octopus or OctopusClient.from_settings(settings)

    def _provider_name(self, utility: UtilityType) -> str:
        ucfg = self.app_config.utilities.get(utility)
        if ucfg and ucfg.provider:
            return ucfg.provider
        return DEFAULT_PROVIDERS[utility]

    async def refresh_providers(self, period: str) -> list[BillRecord]:
        """Populate fixed-plan utilities and fetch API-backed utilities."""
        updated: list[BillRecord] = []

        existing_utilities = {
            b.utility for b in self.repo.get_bills_for_period(period)
        }
        persisted_fixed = self.repo.get_fixed_plans()

        for utility, ucfg in self.app_config.utilities.items():
            if ucfg.mode == UtilityMode.FIXED:
                if utility in existing_utilities:
                    continue
                amount = persisted_fixed.get(utility, ucfg.amount)
                if amount is None:
                    continue
                fixed_bill = BillRecord(
                    utility=utility,
                    provider=self._provider_name(utility),
                    period=period,
                    amount_gbp=amount.quantize(Decimal("0.01")),
                    source="fixed_plan",
                )
                self.repo.upsert_bill(fixed_bill)
                updated.append(fixed_bill)
            elif ucfg.mode == UtilityMode.API:
                if utility == UtilityType.GAS and self.octopus.is_graphql_configured():
                    try:
                        gas_bill = await self.octopus.fetch_monthly_gas_bill(period)
                        if gas_bill is not None:
                            gas_bill.provider = self._provider_name(utility)
                            self.repo.upsert_bill(gas_bill)
                            updated.append(gas_bill)
                    except Exception as exc:
                        logger.warning(
                            "Failed to fetch Octopus Energy gas bill: %s", exc
                        )

        return updated

    def add_manual_bill(
        self,
        utility: UtilityType,
        amount_gbp: Decimal,
        period: Optional[str] = None,
        due_date: Optional[str] = None,
        source: str = "whatsapp_dm",
    ) -> BillRecord:
        """Store a manually entered or parsed bill in SQLite."""
        target_period = period or current_period()
        bill = BillRecord(
            utility=utility,
            provider=self._provider_name(utility),
            period=target_period,
            amount_gbp=amount_gbp.quantize(Decimal("0.01")),
            due_date=due_date,
            source=source,
        )
        self.repo.upsert_bill(bill)
        ucfg = self.app_config.utilities.get(utility)
        if ucfg and ucfg.mode == UtilityMode.FIXED:
            self.repo.set_fixed_plan(
                utility, bill.amount_gbp, datetime.now(timezone.utc).isoformat()
            )
        return bill

    def set_absence(
        self,
        housemate_name: str,
        days_away: int,
        period: Optional[str] = None,
    ) -> tuple[str, str, int]:
        """Validate and save (or clear if 0) a housemate's days away for a period."""
        target_period = period or current_period()
        canonical = next(
            (
                h.name
                for h in self.app_config.housemates
                if h.name.lower() == housemate_name.lower()
            ),
            None,
        )
        if canonical is None:
            known = ", ".join(h.name for h in self.app_config.housemates)
            raise ValueError(
                f"Unknown housemate '{housemate_name}'. Configured housemates: {known}"
            )

        year, month = map(int, target_period.split("-"))
        days_in_month = calendar.monthrange(year, month)[1]
        if days_away < 0 or days_away > days_in_month:
            raise ValueError(
                f"days_away must be between 0 and {days_in_month} for {target_period}."
            )

        self.repo.set_absence(
            canonical,
            target_period,
            days_away,
            datetime.now(timezone.utc).isoformat(),
        )
        return canonical, target_period, days_away

    async def build_summary_message(
        self, period: Optional[str] = None, refresh: bool = True
    ) -> str:
        """Refresh automated sources and render the WhatsApp summary message."""
        target_period = period or current_period()
        if refresh:
            await self.refresh_providers(target_period)
        bills = self.repo.get_bills_for_period(target_period)
        prior_totals = self.repo.get_period_totals_before(target_period)
        absences = self.repo.get_absences_for_period(target_period)
        provider_names = {u: self._provider_name(u) for u in UtilityType}
        return format_bill_message(
            target_period,
            bills,
            self.app_config.housemates,
            prior_totals=prior_totals,
            provider_names=provider_names,
            absences=absences,
        )
