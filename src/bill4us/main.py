"""CLI entrypoint for bill4us."""

from __future__ import annotations

import argparse
import asyncio
import logging

from bill4us.bot import Bill4UsBot
from bill4us.config import Settings, load_app_config
from bill4us.db import BillRepository
from bill4us.service import BillService, current_period


def cli() -> None:
    """Run the bill4us CLI."""
    parser = argparse.ArgumentParser(description="bill4us WhatsApp utility bill agent")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch bills and print the formatted WhatsApp message without connecting to WhatsApp.",
    )
    parser.add_argument(
        "--period",
        default=None,
        help="Billing period in YYYY-MM format (defaults to current UTC month).",
    )
    parser.add_argument(
        "--list-groups",
        action="store_true",
        help="Connect to WhatsApp, print joined groups and JIDs, then stay connected.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    settings = Settings()
    app_config = load_app_config(settings.bill4us_config_path)
    repo = BillRepository(settings.bill4us_db_path)
    service = BillService(settings=settings, app_config=app_config, repo=repo)

    if args.dry_run:
        period = args.period or current_period()
        message = asyncio.run(service.build_summary_message(period=period, refresh=True))
        print("\n--- DRY RUN OUTPUT ---")
        print(message)
        print("----------------------\n")
        return

    bot = Bill4UsBot(
        settings=settings,
        app_config=app_config,
        service=service,
        list_groups_only=args.list_groups,
    )
    bot.run()


if __name__ == "__main__":
    cli()
