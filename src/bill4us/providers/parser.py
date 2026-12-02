"""Regex and PDF text parsers for ScottishPower and Yorkshire Water bills."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from pypdf import PdfReader

from bill4us.models import BillRecord, DEFAULT_PROVIDERS, UtilityType

_AMOUNT_PATTERN = re.compile(
    r"(?:total(?:\s+amount)?(?:\s+due)?|amount\s+due|top[\s-]?up(?:\s+amount)?|balance\s+due|payment\s+due|bill\s+total)"
    r"[^\d£]{0,25}£?\s*(\d{1,4}(?:,\d{3})*\.\d{2})",
    re.IGNORECASE,
)
_FALLBACK_GBP_PATTERN = re.compile(r"£\s*(\d{1,4}(?:,\d{3})*\.\d{2})")
_DUE_DATE_PATTERN = re.compile(
    r"(?:due(?:\s+on|\s+by|\s+date)?|payment\s+date)[^\d]{0,15}(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
    re.IGNORECASE,
)


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract concatenated text from a PDF byte payload."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages)


def detect_utility(text: str) -> Optional[UtilityType]:
    """Infer UtilityType from bill text."""
    lowered = text.lower()
    if "scottishpower" in lowered or "scottish power" in lowered or "electricity" in lowered:
        return UtilityType.ELECTRICITY
    if "yorkshire water" in lowered or "water" in lowered or "sewerage" in lowered:
        return UtilityType.WATER
    if "octopus" in lowered or "gas" in lowered:
        return UtilityType.GAS
    return None


def parse_bill_text(
    text: str,
    utility_hint: Optional[UtilityType] = None,
    period_hint: Optional[str] = None,
    source: str = "parsed",
) -> Optional[BillRecord]:
    """Extract a BillRecord from raw bill/email/PDF text."""
    utility = utility_hint or detect_utility(text)
    if utility is None:
        return None

    match = _AMOUNT_PATTERN.search(text)
    if match is None:
        match = _FALLBACK_GBP_PATTERN.search(text)
    if match is None:
        return None

    amount_str = match.group(1).replace(",", "")
    amount_gbp = Decimal(amount_str).quantize(Decimal("0.01"))

    due_match = _DUE_DATE_PATTERN.search(text)
    due_date = due_match.group(1).strip() if due_match else None

    period = period_hint or datetime.now(timezone.utc).strftime("%Y-%m")
    return BillRecord(
        utility=utility,
        provider=DEFAULT_PROVIDERS[utility],
        period=period,
        amount_gbp=amount_gbp,
        due_date=due_date,
        source=source,
    )
