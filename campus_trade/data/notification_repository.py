"""Notification persistence with event-level de-duplication."""

from __future__ import annotations

import sqlite3

from campus_trade.data.mappers import row_to_notification
from campus_trade.domain.models import Notification
from campus_trade.utils import to_iso


class NotificationRepository:
    """Append-only notification store (users cannot delete records)."""

    def create(
        self, connection: sqlite3.Connection, notification: Notification, event_key: str
    ) -> bool:
        """Insert a notification unless the same event already notified the user.

        Args:
            connection: Active transaction.
            notification: Notification to persist.
            event_key: Stable key identifying the business event.

        Returns:
            True when a new row was created (duplicates are ignored).
        """
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO notifications (
                notification_id, user_id, kind, title, content,
                related_product_id, related_conversation_id,
                is_read, is_important, event_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                notification.notification_id,
                notification.user_id,
                notification.kind.value,
                notification.title,
                notification.content,
                notification.related_product_id,
                notification.related_conversation_id,
                int(notification.is_read),
                int(notification.is_important),
                event_key,
                to_iso(notification.created_at),
            ),
        )
        return cursor.rowcount == 1

    def get(
        self, connection: sqlite3.Connection, notification_id: str
    ) -> Notification | None:
        """Fetch one notification by identifier."""
        row = connection.execute(
            "SELECT * FROM notifications WHERE notification_id = ?",
            (notification_id,),
        ).fetchone()
        return row_to_notification(row) if row else None

    def list_for_user(
        self,
        connection: sqlite3.Connection,
        user_id: str,
        *,
        only_unread: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Notification]:
        """Return notifications for a user, newest first."""
        sql = "SELECT * FROM notifications WHERE user_id = ?"
        params: list[object] = [user_id]
        if only_unread:
            sql += " AND is_read = 0"
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = connection.execute(sql, params).fetchall()
        return [row_to_notification(row) for row in rows]

    def count_for_user(
        self, connection: sqlite3.Connection, user_id: str, *, only_unread: bool = False
    ) -> int:
        """Count a user's notifications, optionally only unread ones."""
        sql = "SELECT COUNT(*) AS total FROM notifications WHERE user_id = ?"
        params: list[object] = [user_id]
        if only_unread:
            sql += " AND is_read = 0"
        row = connection.execute(sql, params).fetchone()
        return int(row["total"])

    def mark_read(
        self, connection: sqlite3.Connection, notification_id: str, user_id: str
    ) -> bool:
        """Mark one notification read, scoped to its owner."""
        cursor = connection.execute(
            """
            UPDATE notifications SET is_read = 1
             WHERE notification_id = ? AND user_id = ?
            """,
            (notification_id, user_id),
        )
        return cursor.rowcount == 1

    def mark_all_read(self, connection: sqlite3.Connection, user_id: str) -> int:
        """Mark every notification of a user as read.

        Returns:
            Number of rows updated.
        """
        cursor = connection.execute(
            "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
            (user_id,),
        )
        return cursor.rowcount
