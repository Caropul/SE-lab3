"""Trade confirmation persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from campus_trade.domain.models import TradeConfirmation
from campus_trade.utils import from_iso, to_iso


class TradeRepository:
    """Records which side already confirmed an offline trade."""

    def add_confirmation(
        self,
        connection: sqlite3.Connection,
        *,
        product_id: str,
        user_id: str,
        role: str,
        moment: datetime,
    ) -> bool:
        """Record one side's confirmation idempotently.

        Returns:
            True when this call created the confirmation.
        """
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO trade_confirmations
                (product_id, user_id, role, confirmed_at)
            VALUES (?, ?, ?, ?)
            """,
            (product_id, user_id, role, to_iso(moment)),
        )
        return cursor.rowcount == 1

    def list_for_product(
        self, connection: sqlite3.Connection, product_id: str
    ) -> list[TradeConfirmation]:
        """Return all confirmations recorded for a product."""
        rows = connection.execute(
            """
            SELECT t.*, u.nickname AS nickname
              FROM trade_confirmations t
              JOIN users u ON u.user_id = t.user_id
             WHERE t.product_id = ?
             ORDER BY t.confirmed_at ASC
            """,
            (product_id,),
        ).fetchall()
        return [
            TradeConfirmation(
                product_id=row["product_id"],
                user_id=row["user_id"],
                role=row["role"],
                confirmed_at=from_iso(row["confirmed_at"])
                or from_iso("2000-01-01T00:00:00"),
                nickname=str(row["nickname"]),
            )
            for row in rows
        ]

    def has_both_sides(
        self, connection: sqlite3.Connection, product_id: str
    ) -> bool:
        """Whether buyer and seller both confirmed the trade."""
        rows = connection.execute(
            "SELECT role FROM trade_confirmations WHERE product_id = ?",
            (product_id,),
        ).fetchall()
        roles = {str(row["role"]) for row in rows}
        return {"buyer", "seller"}.issubset(roles)

    def count(self, connection: sqlite3.Connection, product_id: str) -> int:
        """Count confirmations for a product."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM trade_confirmations WHERE product_id = ?",
            (product_id,),
        ).fetchone()
        return int(row["total"])

    def clear(self, connection: sqlite3.Connection, product_id: str) -> None:
        """Remove confirmations when a deal returns to the published state."""
        connection.execute(
            "DELETE FROM trade_confirmations WHERE product_id = ?", (product_id,)
        )
