"""Reservation persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from campus_trade.data.mappers import row_to_reservation
from campus_trade.domain.enums import ReservationStatus
from campus_trade.domain.models import Reservation
from campus_trade.utils import to_iso

_RESERVATION_SELECT = """
SELECT r.*,
       u.nickname AS buyer_nickname,
       u.is_certified AS buyer_certified,
       p.title AS product_title,
       p.price AS product_price,
       p.status AS product_status
  FROM reservations r
  JOIN users u ON u.user_id = r.buyer_id
  JOIN products p ON p.product_id = r.product_id
"""


class ReservationRepository:
    """Queries and mutations for reservation requests."""

    def insert(self, connection: sqlite3.Connection, reservation: Reservation) -> None:
        """Insert a new reservation request."""
        connection.execute(
            """
            INSERT INTO reservations (
                reservation_id, product_id, buyer_id, status, note,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                reservation.reservation_id,
                reservation.product_id,
                reservation.buyer_id,
                reservation.status.value,
                reservation.note,
                to_iso(reservation.created_at),
                to_iso(reservation.updated_at),
            ),
        )

    def get(
        self, connection: sqlite3.Connection, reservation_id: str
    ) -> Reservation | None:
        """Fetch a reservation by identifier."""
        row = connection.execute(
            f"{_RESERVATION_SELECT} WHERE r.reservation_id = ?", (reservation_id,)
        ).fetchone()
        return row_to_reservation(row) if row else None

    def active_for_buyer(
        self, connection: sqlite3.Connection, product_id: str, buyer_id: str
    ) -> Reservation | None:
        """Return the buyer's pending or confirmed request for a product."""
        row = connection.execute(
            f"""
            {_RESERVATION_SELECT}
             WHERE r.product_id = ? AND r.buyer_id = ?
               AND r.status IN ('pending', 'confirmed')
             LIMIT 1
            """,
            (product_id, buyer_id),
        ).fetchone()
        return row_to_reservation(row) if row else None

    def list_for_product(
        self, connection: sqlite3.Connection, product_id: str
    ) -> list[Reservation]:
        """Return all reservations for a product, newest first."""
        rows = connection.execute(
            f"{_RESERVATION_SELECT} WHERE r.product_id = ? ORDER BY r.created_at DESC",
            (product_id,),
        ).fetchall()
        return [row_to_reservation(row) for row in rows]

    def list_for_buyer(
        self,
        connection: sqlite3.Connection,
        buyer_id: str,
        statuses: tuple[ReservationStatus, ...] | None = None,
    ) -> list[Reservation]:
        """Return a buyer's reservations."""
        params: list[object] = [buyer_id]
        sql = f"{_RESERVATION_SELECT} WHERE r.buyer_id = ?"
        if statuses:
            placeholders = ", ".join("?" for _ in statuses)
            sql += f" AND r.status IN ({placeholders})"
            params.extend(status.value for status in statuses)
        sql += " ORDER BY r.created_at DESC"
        rows = connection.execute(sql, params).fetchall()
        return [row_to_reservation(row) for row in rows]

    def list_for_seller(
        self,
        connection: sqlite3.Connection,
        seller_id: str,
        statuses: tuple[ReservationStatus, ...] | None = None,
    ) -> list[Reservation]:
        """Return every reservation received on a seller's products."""
        params: list[object] = [seller_id]
        sql = (
            f"{_RESERVATION_SELECT} "
            "WHERE p.seller_id = ? "
        )
        if statuses:
            placeholders = ", ".join("?" for _ in statuses)
            sql += f"AND r.status IN ({placeholders}) "
            params.extend(status.value for status in statuses)
        sql += "ORDER BY r.created_at DESC"
        rows = connection.execute(sql, params).fetchall()
        return [row_to_reservation(row) for row in rows]

    def list_by_status_for_product(
        self,
        connection: sqlite3.Connection,
        product_id: str,
        status: ReservationStatus,
    ) -> list[Reservation]:
        """Return reservations of a product in one status."""
        rows = connection.execute(
            f"{_RESERVATION_SELECT} WHERE r.product_id = ? AND r.status = ?",
            (product_id, status.value),
        ).fetchall()
        return [row_to_reservation(row) for row in rows]

    def update_status(
        self,
        connection: sqlite3.Connection,
        reservation_id: str,
        *,
        new_status: ReservationStatus,
        expected_status: ReservationStatus | None = None,
        moment: datetime,
    ) -> bool:
        """Change a reservation status with an optional compare-and-set guard.

        Args:
            connection: Active transaction.
            reservation_id: Reservation to update.
            new_status: Target status.
            expected_status: Required current status for atomic updates.
            moment: Update timestamp.

        Returns:
            True when the row was updated.
        """
        sql = "UPDATE reservations SET status = ?, updated_at = ? WHERE reservation_id = ?"
        params: list[object] = [new_status.value, to_iso(moment), reservation_id]
        if expected_status is not None:
            sql += " AND status = ?"
            params.append(expected_status.value)
        return connection.execute(sql, params).rowcount == 1

    def cancel_pending_for_product(
        self,
        connection: sqlite3.Connection,
        product_id: str,
        *,
        keep_buyer_id: str,
        moment: datetime,
    ) -> list[str]:
        """Cancel every pending request of a product except the chosen buyer.

        Args:
            connection: Active transaction.
            product_id: Product that received a confirmation.
            keep_buyer_id: Buyer whose request is being confirmed.
            moment: Update timestamp.

        Returns:
            Identifiers of the buyers whose requests were cancelled.
        """
        rows = connection.execute(
            """
            SELECT reservation_id, buyer_id
              FROM reservations
             WHERE product_id = ? AND status = 'pending' AND buyer_id <> ?
            """,
            (product_id, keep_buyer_id),
        ).fetchall()
        changed: list[str] = []
        for row in rows:
            updated = self.update_status(
                connection,
                row["reservation_id"],
                new_status=ReservationStatus.CANCELLED,
                expected_status=ReservationStatus.PENDING,
                moment=moment,
            )
            if updated:
                changed.append(str(row["buyer_id"]))
        return changed

    def confirmed_for_product(
        self, connection: sqlite3.Connection, product_id: str
    ) -> Reservation | None:
        """Return the single confirmed reservation of a product."""
        row = connection.execute(
            f"""
            {_RESERVATION_SELECT}
             WHERE r.product_id = ? AND r.status = 'confirmed'
             LIMIT 1
            """,
            (product_id,),
        ).fetchone()
        return row_to_reservation(row) if row else None

    def counts_for_buyer(
        self, connection: sqlite3.Connection, buyer_id: str
    ) -> dict[str, int]:
        """Return reservation counts grouped by status for a buyer."""
        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS total
              FROM reservations
             WHERE buyer_id = ?
             GROUP BY status
            """,
            (buyer_id,),
        ).fetchall()
        return {str(row["status"]): int(row["total"]) for row in rows}

    def count_for_seller(
        self, connection: sqlite3.Connection, seller_id: str
    ) -> int:
        """Count reservations received on all products of a seller."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM reservations r
              JOIN products p ON p.product_id = r.product_id
             WHERE p.seller_id = ?
            """,
            (seller_id,),
        ).fetchone()
        return int(row["total"])

    def count_active_for_product(
        self, connection: sqlite3.Connection, product_id: str
    ) -> int:
        """Count pending and confirmed requests for a product."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM reservations
             WHERE product_id = ? AND status IN ('pending', 'confirmed')
            """,
            (product_id,),
        ).fetchone()
        return int(row["total"])

    def count_pending_trades(
        self, connection: sqlite3.Connection, buyer_id: str
    ) -> int:
        """Count confirmed reservations whose product is still reserved."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM reservations r
              JOIN products p ON p.product_id = r.product_id
             WHERE r.buyer_id = ? AND r.status = 'confirmed'
               AND p.status = 'reserved'
            """,
            (buyer_id,),
        ).fetchone()
        return int(row["total"])
