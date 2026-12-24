"""SQLite persistence for utility bills and posted periods."""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Optional

from bill4us.models import BillRecord, UtilityType


class BillRepository:
    """SQLite repository for storing and querying utility bills."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bills (
                    utility TEXT NOT NULL,
                    period TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    amount_gbp TEXT NOT NULL,
                    due_date TEXT,
                    source TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (utility, period)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS posted_periods (
                    period TEXT PRIMARY KEY,
                    posted_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS fixed_plans (
                    utility TEXT PRIMARY KEY,
                    amount_gbp TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS absences (
                    housemate TEXT NOT NULL,
                    period TEXT NOT NULL,
                    days_away INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (housemate, period)
                )
                """
            )

    def upsert_bill(self, bill: BillRecord) -> None:
        """Insert or update a bill for a given utility and period."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO bills (utility, period, provider, amount_gbp, due_date, source, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(utility, period) DO UPDATE SET
                    provider = excluded.provider,
                    amount_gbp = excluded.amount_gbp,
                    due_date = COALESCE(excluded.due_date, bills.due_date),
                    source = excluded.source,
                    notes = COALESCE(excluded.notes, bills.notes),
                    created_at = excluded.created_at
                """,
                (
                    bill.utility.value,
                    bill.period,
                    bill.provider,
                    f"{bill.amount_gbp:.2f}",
                    bill.due_date,
                    bill.source,
                    bill.notes,
                    bill.created_at,
                ),
            )

    def get_bills_for_period(self, period: str) -> list[BillRecord]:
        """Return all stored bills for a YYYY-MM period."""
        rows = self._conn.execute(
            "SELECT * FROM bills WHERE period = ? ORDER BY utility",
            (period,),
        ).fetchall()
        return [
            BillRecord(
                utility=UtilityType(row["utility"]),
                provider=row["provider"],
                period=row["period"],
                amount_gbp=Decimal(row["amount_gbp"]),
                due_date=row["due_date"],
                source=row["source"],
                notes=row["notes"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_period_totals_before(self, period: str) -> dict[str, Decimal]:
        """Return total GBP billed per earlier YYYY-MM period (period < target)."""
        rows = self._conn.execute(
            "SELECT period, amount_gbp FROM bills WHERE period < ? ORDER BY period",
            (period,),
        ).fetchall()
        totals: dict[str, Decimal] = {}
        for row in rows:
            p = row["period"]
            totals[p] = totals.get(p, Decimal("0.00")) + Decimal(row["amount_gbp"])
        return totals

    def mark_period_posted(self, period: str, posted_at: str) -> None:
        """Record that a period summary was posted to the group."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO posted_periods (period, posted_at)
                VALUES (?, ?)
                ON CONFLICT(period) DO UPDATE SET posted_at = excluded.posted_at
                """,
                (period, posted_at),
            )

    def get_posted_at(self, period: str) -> Optional[str]:
        """Return timestamp when a period was posted, or None."""
        row = self._conn.execute(
            "SELECT posted_at FROM posted_periods WHERE period = ?",
            (period,),
        ).fetchone()
        return row["posted_at"] if row else None

    def set_fixed_plan(
        self, utility: UtilityType, amount_gbp: Decimal, updated_at: str
    ) -> None:
        """Persist an ongoing fixed monthly plan amount for a utility."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO fixed_plans (utility, amount_gbp, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(utility) DO UPDATE SET
                    amount_gbp = excluded.amount_gbp,
                    updated_at = excluded.updated_at
                """,
                (utility.value, f"{amount_gbp:.2f}", updated_at),
            )

    def get_fixed_plans(self) -> dict[UtilityType, Decimal]:
        """Return all persisted fixed monthly plans."""
        rows = self._conn.execute(
            "SELECT utility, amount_gbp FROM fixed_plans"
        ).fetchall()
        return {
            UtilityType(row["utility"]): Decimal(row["amount_gbp"]) for row in rows
        }

    def set_absence(
        self, housemate: str, period: str, days_away: int, updated_at: str
    ) -> None:
        """Persist or clear (when days_away == 0) a housemate's days away for a period."""
        with self._conn:
            if days_away == 0:
                self._conn.execute(
                    "DELETE FROM absences WHERE housemate = ? AND period = ?",
                    (housemate, period),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO absences (housemate, period, days_away, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(housemate, period) DO UPDATE SET
                        days_away = excluded.days_away,
                        updated_at = excluded.updated_at
                    """,
                    (housemate, period, days_away, updated_at),
                )

    def get_absences_for_period(self, period: str) -> dict[str, int]:
        """Return {housemate_name: days_away} for a YYYY-MM period."""
        rows = self._conn.execute(
            "SELECT housemate, days_away FROM absences WHERE period = ?",
            (period,),
        ).fetchall()
        return {row["housemate"]: int(row["days_away"]) for row in rows}

    def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()
