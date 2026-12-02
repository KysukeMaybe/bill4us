"""Shared orchestration service for collecting bills and rendering summaries."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from bill4us.config import AppConfig, Settings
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

    async def refresh_providers(self, period: str) -> list[BillRecord]:
        """Fetch latest data from Octopus Energy API, fixed plans, and optional IMAP inbox."""
        updated: list[BillRecord] = []

        existing_utilities = {
            b.utility for b in self.repo.get_bills_for_period(period)
        }
        effective_fixed = {
            **self.app_config.fixed_bills,
            **self.repo.get_fixed_plans(),
        }
        for utility, amount in effective_fixed.items():
            if utility not in existing_utilities:
                fixed_bill = BillRecord(
                    utility=utility,
                    provider=DEFAULT_PROVIDERS[utility],
                    period=period,
                    amount_gbp=amount.quantize(Decimal("0.01")),
                    source="fixed_plan",
                )
                self.repo.upsert_bill(fixed_bill)
                updated.append(fixed_bill)

        if self.octopus.is_graphql_configured():
            try:
                gas_bill = await self.octopus.fetch_monthly_gas_bill(period)
                if gas_bill is not None:
                    self.repo.upsert_bill(gas_bill)
                    updated.append(gas_bill)
            except Exception as exc:
                logger.warning("Failed to fetch Octopus Energy gas bill: %s", exc)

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
            provider=DEFAULT_PROVIDERS[utility],
            period=target_period,
            amount_gbp=amount_gbp.quantize(Decimal("0.01")),
            due_date=due_date,
            source=source,
        )
        self.repo.upsert_bill(bill)
        if utility == UtilityType.WATER or utility in self.app_config.fixed_bills:
            self.repo.set_fixed_plan(
                utility, bill.amount_gbp, datetime.now(timezone.utc).isoformat()
            )
        return bill

    async def build_summary_message(
        self, period: Optional[str] = None, refresh: bool = True
    ) -> str:
        """Refresh automated sources and render the WhatsApp summary message."""
        target_period = period or current_period()
        if refresh:
            await self.refresh_providers(target_period)
        bills = self.repo.get_bills_for_period(target_period)
        return format_bill_message(target_period, bills, self.app_config.housemates)
