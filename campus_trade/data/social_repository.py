"""Favourites, conversations and chat messages."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from campus_trade.data.mappers import (
    row_to_conversation,
    row_to_message,
    row_to_product,
)
from campus_trade.domain.enums import ConversationStatus
from campus_trade.domain.models import ChatMessage, Conversation, Product
from campus_trade.utils import new_id, to_iso

_FAVORITE_PRODUCT_SELECT = """
SELECT p.*,
       u.nickname AS seller_nickname,
       u.is_certified AS seller_certified,
       (SELECT COUNT(*) FROM favorites f2 WHERE f2.product_id = p.product_id)
           AS favorite_count,
       f.created_at AS favorited_at
  FROM favorites f
  JOIN products p ON p.product_id = f.product_id
  JOIN users u ON u.user_id = p.seller_id
 WHERE f.user_id = ?
   AND p.status <> 'deleted'
 ORDER BY f.created_at DESC
"""

_CONVERSATION_SELECT = """
SELECT c.*,
       p.title AS product_title,
       p.status AS product_status,
       bu.nickname AS buyer_nickname,
       su.nickname AS seller_nickname,
       (SELECT m.content
          FROM messages m
         WHERE m.conversation_id = c.conversation_id
         ORDER BY m.created_at DESC, m.rowid DESC
         LIMIT 1) AS last_message,
       (SELECT COUNT(*)
          FROM messages m2
          LEFT JOIN conversation_reads cr
            ON cr.conversation_id = c.conversation_id
           AND cr.user_id = ?
         WHERE m2.conversation_id = c.conversation_id
           AND m2.sender_id <> ?
           AND (cr.last_read_at IS NULL OR m2.created_at > cr.last_read_at)
       ) AS unread_count
  FROM conversations c
  JOIN products p ON p.product_id = c.product_id
  JOIN users bu ON bu.user_id = c.buyer_id
  JOIN users su ON su.user_id = c.seller_id
"""


class FavoriteRepository:
    """Buyer favourites."""

    def add(
        self,
        connection: sqlite3.Connection,
        *,
        user_id: str,
        product_id: str,
        moment: datetime,
    ) -> bool:
        """Add a favourite idempotently."""
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO favorites (user_id, product_id, created_at)
            VALUES (?, ?, ?)
            """,
            (user_id, product_id, to_iso(moment)),
        )
        return cursor.rowcount == 1

    def remove(
        self, connection: sqlite3.Connection, user_id: str, product_id: str
    ) -> bool:
        """Remove a favourite."""
        cursor = connection.execute(
            "DELETE FROM favorites WHERE user_id = ? AND product_id = ?",
            (user_id, product_id),
        )
        return cursor.rowcount == 1

    def exists(
        self, connection: sqlite3.Connection, user_id: str, product_id: str
    ) -> bool:
        """Whether the user favourited the product."""
        row = connection.execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND product_id = ?",
            (user_id, product_id),
        ).fetchone()
        return row is not None

    def list_for_user(
        self, connection: sqlite3.Connection, user_id: str
    ) -> list[Product]:
        """Return the user's favourite products."""
        rows = connection.execute(_FAVORITE_PRODUCT_SELECT, (user_id,)).fetchall()
        return [row_to_product(row) for row in rows]

    def count_for_user(self, connection: sqlite3.Connection, user_id: str) -> int:
        """Count favourites of a user."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM favorites WHERE user_id = ?", (user_id,)
        ).fetchone()
        return int(row["total"])


class ConversationRepository:
    """Buyer-seller conversation threads."""

    def get_or_create(
        self,
        connection: sqlite3.Connection,
        *,
        product_id: str,
        buyer_id: str,
        seller_id: str,
        moment: datetime,
    ) -> Conversation:
        """Return the existing thread or create a fresh one.

        Args:
            connection: Active transaction.
            product_id: Product under discussion.
            buyer_id: Buyer account.
            seller_id: Seller account.
            moment: Creation timestamp.

        Returns:
            The conversation with joined display fields.
        """
        row = connection.execute(
            "SELECT conversation_id FROM conversations WHERE product_id = ? AND buyer_id = ?",
            (product_id, buyer_id),
        ).fetchone()
        if row:
            return self.get(connection, str(row["conversation_id"]), buyer_id)
        conversation_id = new_id("cnv")
        connection.execute(
            """
            INSERT INTO conversations (
                conversation_id, product_id, buyer_id, seller_id,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'open', ?, ?)
            """,
            (
                conversation_id,
                product_id,
                buyer_id,
                seller_id,
                to_iso(moment),
                to_iso(moment),
            ),
        )
        return self.get(connection, conversation_id, buyer_id)

    def get(
        self, connection: sqlite3.Connection, conversation_id: str, viewer_id: str
    ) -> Conversation:
        """Fetch a conversation, computing unread count for the viewer.

        Args:
            connection: Active connection.
            conversation_id: Conversation identifier.
            viewer_id: User whose unread counter is computed.

        Returns:
            The conversation.

        Raises:
            LookupError: If the conversation does not exist.
        """
        row = connection.execute(
            f"{_CONVERSATION_SELECT} WHERE c.conversation_id = ?",
            (viewer_id, viewer_id, conversation_id),
        ).fetchone()
        if not row:
            raise LookupError(f"conversation not found: {conversation_id}")
        return row_to_conversation(row)

    def list_for_user(
        self, connection: sqlite3.Connection, user_id: str
    ) -> list[Conversation]:
        """Return all conversations in which a user participates."""
        rows = connection.execute(
            f"""
            {_CONVERSATION_SELECT}
             WHERE c.buyer_id = ? OR c.seller_id = ?
             ORDER BY c.updated_at DESC
            """,
            (user_id, user_id, user_id, user_id),
        ).fetchall()
        return [row_to_conversation(row) for row in rows]

    def mark_read(
        self,
        connection: sqlite3.Connection,
        conversation_id: str,
        user_id: str,
        moment: datetime,
    ) -> None:
        """Record the last read time of a participant."""
        connection.execute(
            """
            INSERT INTO conversation_reads (conversation_id, user_id, last_read_at)
            VALUES (?, ?, ?)
            ON CONFLICT (conversation_id, user_id) DO UPDATE
               SET last_read_at = excluded.last_read_at
            """,
            (conversation_id, user_id, to_iso(moment)),
        )

    def set_status(
        self,
        connection: sqlite3.Connection,
        conversation_id: str,
        status: ConversationStatus,
    ) -> None:
        """Make a conversation read-only or open again."""
        connection.execute(
            "UPDATE conversations SET status = ? WHERE conversation_id = ?",
            (status.value, conversation_id),
        )

    def count_unread(self, connection: sqlite3.Connection, user_id: str) -> int:
        """Count unread messages across all conversations of a user."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM messages m
              JOIN conversations c ON c.conversation_id = m.conversation_id
              LEFT JOIN conversation_reads cr
                ON cr.conversation_id = c.conversation_id AND cr.user_id = ?
             WHERE (c.buyer_id = ? OR c.seller_id = ?)
               AND m.sender_id <> ?
               AND (cr.last_read_at IS NULL OR m.created_at > cr.last_read_at)
            """,
            (user_id, user_id, user_id, user_id),
        ).fetchone()
        return int(row["total"])


class MessageRepository:
    """Chat message persistence."""

    def add(self, connection: sqlite3.Connection, message: ChatMessage) -> None:
        """Insert a message."""
        connection.execute(
            """
            INSERT INTO messages (
                message_id, conversation_id, sender_id, content,
                created_at, is_reported
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                message.message_id,
                message.conversation_id,
                message.sender_id,
                message.content,
                to_iso(message.created_at),
                int(message.is_reported),
            ),
        )

    def list_for_conversation(
        self, connection: sqlite3.Connection, conversation_id: str
    ) -> list[ChatMessage]:
        """Return all messages of a conversation in chronological order."""
        rows = connection.execute(
            """
            SELECT m.*, u.nickname AS sender_nickname
              FROM messages m
              JOIN users u ON u.user_id = m.sender_id
             WHERE m.conversation_id = ?
             ORDER BY m.created_at ASC, m.rowid ASC
            """,
            (conversation_id,),
        ).fetchall()
        return [row_to_message(row) for row in rows]

    def get(
        self, connection: sqlite3.Connection, message_id: str
    ) -> ChatMessage | None:
        """Fetch one message."""
        row = connection.execute(
            """
            SELECT m.*, u.nickname AS sender_nickname
              FROM messages m
              JOIN users u ON u.user_id = m.sender_id
             WHERE m.message_id = ?
            """,
            (message_id,),
        ).fetchone()
        return row_to_message(row) if row else None

    def mark_reported(
        self, connection: sqlite3.Connection, message_id: str
    ) -> None:
        """Flag a message as reported."""
        connection.execute(
            "UPDATE messages SET is_reported = 1 WHERE message_id = ?",
            (message_id,),
        )

    def count_for_conversation(
        self, connection: sqlite3.Connection, conversation_id: str
    ) -> int:
        """Count messages in a conversation."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM messages WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        return int(row["total"])
