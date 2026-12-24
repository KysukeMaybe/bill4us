"""Neonize WhatsApp bot and APScheduler integration."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from neonize.client import NewClient
from neonize.events import ConnectedEv, MessageEv
from neonize.utils.jid import Jid2String, build_jid
from neonize.utils.message import extract_text

from bill4us.config import AppConfig, Settings
from bill4us.models import UtilityType
from bill4us.providers.parser import extract_text_from_pdf, parse_bill_text
from bill4us.service import BillService, current_period

logger = logging.getLogger(__name__)

_PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")

HELP_TEXT = (
    "🤖 *bill4us Commands*\n"
    "• `!addbill <electricity|gas|water> <amount> [YYYY-MM]` — Log/update a bill\n"
    "• `!away <name> <days> [YYYY-MM]` — Log days away for electricity split (0 clears)\n"
    "• `!preview [YYYY-MM]` — Preview this month's bill summary\n"
    "• `!sendbills [YYYY-MM]` — Post the bill summary to the group chat\n"
    "• `!groups` — List joined WhatsApp groups and their JIDs\n"
    "• Or forward a *PDF bill* in a DM to parse it automatically."
)


class Bill4UsBot:
    """WhatsApp bot wrapping Neonize client and BillService."""

    def __init__(
        self,
        settings: Settings,
        app_config: AppConfig,
        service: BillService,
        list_groups_only: bool = False,
    ) -> None:
        self.settings = settings
        self.app_config = app_config
        self.service = service
        self.list_groups_only = list_groups_only

        Path(settings.whatsapp_session_db).parent.mkdir(parents=True, exist_ok=True)
        self.client = NewClient(settings.whatsapp_session_db)
        self.scheduler: Optional[BackgroundScheduler] = None
        self._register_handlers()

    def _register_handlers(self) -> None:
        @self.client.event(ConnectedEv)
        def on_connected(client: NewClient, _: ConnectedEv) -> None:
            logger.info("Connected to WhatsApp!")
            if self.list_groups_only:
                self._print_joined_groups(client)
                return
            self._start_scheduler()

        @self.client.event(MessageEv)
        def on_message(client: NewClient, message: MessageEv) -> None:
            self._handle_message(client, message)

    def _print_joined_groups(self, client: NewClient) -> None:
        groups = client.get_joined_groups()
        print(f"\nFound {len(groups)} WhatsApp groups:")
        for group in groups:
            name = getattr(getattr(group, "GroupName", None), "Name", "Unknown")
            jid_str = Jid2String(group.JID)
            print(f"  - {name}: {jid_str}")
        print("\nCopy the target group JID into WHATSAPP_GROUP_JID in your .env file.")

    def _resolve_target_group_jid(self, client: NewClient):
        if self.settings.whatsapp_group_jid:
            user_part = self.settings.whatsapp_group_jid.split("@")[0]
            return build_jid(user_part, "g.us")
        if self.settings.whatsapp_group_name:
            for group in client.get_joined_groups():
                name = getattr(getattr(group, "GroupName", None), "Name", "")
                if name.lower() == self.settings.whatsapp_group_name.lower():
                    return group.JID
        raise RuntimeError(
            "Target group not configured. Set WHATSAPP_GROUP_JID or WHATSAPP_GROUP_NAME in .env."
        )

    def _is_admin(self, sender_jid_str: str) -> bool:
        admins = self.settings.admin_numbers
        if not admins:
            return True
        sender_number = sender_jid_str.split("@")[0].split(":")[0].lstrip("+")
        return sender_number in admins

    def _start_scheduler(self) -> None:
        sched_cfg = self.app_config.schedule
        if not sched_cfg.enabled or self.scheduler is not None:
            return
        self.scheduler = BackgroundScheduler(timezone=sched_cfg.timezone)
        self.scheduler.add_job(
            self._scheduled_post,
            trigger="cron",
            day=sched_cfg.day_of_month,
            hour=sched_cfg.hour,
            minute=sched_cfg.minute,
        )
        self.scheduler.start()
        logger.info(
            "Scheduled monthly bill post: day %d at %02d:%02d (%s)",
            sched_cfg.day_of_month,
            sched_cfg.hour,
            sched_cfg.minute,
            sched_cfg.timezone,
        )

    def _scheduled_post(self) -> None:
        period = current_period()
        text = asyncio.run(self.service.build_summary_message(period=period, refresh=True))
        group_jid = self._resolve_target_group_jid(self.client)
        self.client.send_message(group_jid, text)
        self.service.repo.mark_period_posted(
            period, datetime.now(timezone.utc).isoformat()
        )
        logger.info("Posted scheduled bill summary for %s", period)

    def _handle_message(self, client: NewClient, message: MessageEv) -> None:
        chat_jid = message.Info.MessageSource.Chat
        sender_jid = message.Info.MessageSource.Sender
        chat_str = Jid2String(chat_jid)
        sender_str = Jid2String(sender_jid)
        is_group = chat_str.endswith("@g.us")
        if is_group:
            return

        # Handle PDF document uploads in DM from admins
        doc_msg = getattr(message.Message, "documentMessage", None)
        if doc_msg and getattr(doc_msg, "mimetype", "") == "application/pdf":
            if not self._is_admin(sender_str):
                return
            self._handle_pdf_upload(client, message)
            return

        text = (extract_text(message.Message) or "").strip()
        if not text.startswith("!"):
            return

        if not self._is_admin(sender_str):
            client.reply_message("⛔ Only configured admins can run bill commands.", message)
            return

        parts = text.split()
        cmd = parts[0].lower()

        if cmd == "!help":
            client.reply_message(HELP_TEXT, message)
        elif cmd == "!groups":
            groups = client.get_joined_groups()
            lines = ["📋 *Joined Groups:*"]
            for g in groups:
                name = getattr(getattr(g, "GroupName", None), "Name", "Unknown")
                lines.append(f"• {name}: `{Jid2String(g.JID)}`")
            client.reply_message("\n".join(lines), message)
        elif cmd == "!addbill":
            self._cmd_addbill(client, message, parts[1:])
        elif cmd == "!away":
            self._cmd_away(client, message, parts[1:])
        elif cmd == "!preview":
            period = parts[1] if len(parts) > 1 and _PERIOD_RE.match(parts[1]) else current_period()
            summary = asyncio.run(self.service.build_summary_message(period=period, refresh=True))
            client.reply_message(summary, message)
        elif cmd == "!sendbills":
            period = parts[1] if len(parts) > 1 and _PERIOD_RE.match(parts[1]) else current_period()
            summary = asyncio.run(self.service.build_summary_message(period=period, refresh=True))
            group_jid = self._resolve_target_group_jid(client)
            client.send_message(group_jid, summary)
            self.service.repo.mark_period_posted(
                period, datetime.now(timezone.utc).isoformat()
            )
            if not is_group:
                client.reply_message(f"✅ Posted {period} bill summary to the group.", message)

    def _cmd_addbill(self, client: NewClient, message: MessageEv, args: list[str]) -> None:
        if len(args) < 2:
            client.reply_message(
                "Usage: `!addbill <electricity|gas|water> <amount> [YYYY-MM]`",
                message,
            )
            return

        try:
            utility = UtilityType(args[0].lower())
        except ValueError:
            client.reply_message(
                "Invalid utility. Choose `electricity`, `gas`, or `water`.",
                message,
            )
            return

        raw_amount = args[1].lstrip("£")
        try:
            amount = Decimal(raw_amount)
            if amount < 0:
                raise InvalidOperation()
        except InvalidOperation:
            client.reply_message("Invalid amount. Example: `!addbill electricity 45.50`", message)
            return

        period = args[2] if len(args) > 2 and _PERIOD_RE.match(args[2]) else current_period()
        bill = self.service.add_manual_bill(utility=utility, amount_gbp=amount, period=period)
        client.reply_message(
            f"✅ Saved *{bill.utility.value.title()}* ({bill.provider}) for *{bill.period}*: *£{bill.amount_gbp:.2f}*",
            message,
        )

    def _cmd_away(self, client: NewClient, message: MessageEv, args: list[str]) -> None:
        if len(args) < 2:
            client.reply_message(
                "Usage: `!away <name> <days> [YYYY-MM]`",
                message,
            )
            return

        name = args[0]
        try:
            days = int(args[1])
        except ValueError:
            client.reply_message(
                "Invalid days. Example: `!away Bob 3`",
                message,
            )
            return

        if len(args) > 2:
            if not _PERIOD_RE.match(args[2]):
                client.reply_message(
                    "Invalid period. Use `YYYY-MM` (e.g. `!away Bob 3 2026-11`).",
                    message,
                )
                return
            period = args[2]
        else:
            period = current_period()
        try:
            canonical, target_period, saved_days = self.service.set_absence(
                housemate_name=name, days_away=days, period=period
            )
        except ValueError as exc:
            client.reply_message(f"⚠️ {exc}", message)
            return

        if saved_days == 0:
            client.reply_message(
                f"✅ Cleared absence for *{canonical}* in *{target_period}*.",
                message,
            )
        else:
            client.reply_message(
                f"✅ Saved *{canonical}* away for *{saved_days} day(s)* in *{target_period}* (electricity split).",
                message,
            )

    def _handle_pdf_upload(self, client: NewClient, message: MessageEv) -> None:
        try:
            pdf_bytes = client.download_any(message.Message)
            text = extract_text_from_pdf(pdf_bytes)
            parsed = parse_bill_text(text, source="whatsapp_pdf")
            if parsed is None:
                client.reply_message(
                    "⚠️ Couldn't automatically extract the bill amount from that PDF. "
                    "Use `!addbill <electricity|gas|water> <amount>` instead.",
                    message,
                )
                return
            self.service.repo.upsert_bill(parsed)
            client.reply_message(
                f"✅ Parsed & saved *{parsed.utility.value.title()}* ({parsed.provider}) "
                f"for *{parsed.period}*: *£{parsed.amount_gbp:.2f}*",
                message,
            )
        except Exception as exc:
            logger.exception("Failed to parse uploaded PDF: %s", exc)
            client.reply_message(f"❌ Failed to process PDF: {exc}", message)

    def run(self) -> None:
        """Connect to WhatsApp and block until interrupted."""
        self.client.connect()
