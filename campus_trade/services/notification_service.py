"""In-site notifications and message-centre services (REQ-012)."""

from __future__ import annotations

import sqlite3

from campus_trade.config import AppConfig
from campus_trade.data.database import Database
from campus_trade.data.notification_repository import NotificationRepository
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import NotificationType, UserRole
from campus_trade.domain.models import Notification, User
from campus_trade.utils import new_id, utcnow


class NotificationService:
    """Creates de-duplicated notifications and serves the message centre."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        repository: NotificationRepository,
        users: UserRepository,
    ) -> None:
        """Wire the notification service."""
        self._db = db
        self._config = config
        self._repo = repository
        self._users = users

    def notify(
        self,
        connection: sqlite3.Connection,
        *,
        recipient_id: str,
        kind: NotificationType,
        title: str,
        content: str,
        event_key: str,
        product_id: str | None = None,
        conversation_id: str | None = None,
        important: bool = False,
    ) -> bool:
        """Create a notification unless the event was already delivered.

        Args:
            connection: Active transaction.
            recipient_id: Target user.
            kind: Notification category.
            title: Short title.
            content: Full message explaining the state change.
            event_key: Stable event identifier used for de-duplication.
            product_id: Related product for click-through.
            conversation_id: Related conversation for click-through.
            important: Whether the notification needs a visual highlight.

        Returns:
            True when a new notification was stored.
        """
        notification = Notification(
            notification_id=new_id("ntf"),
            user_id=recipient_id,
            kind=kind,
            title=title,
            content=content,
            related_product_id=product_id,
            related_conversation_id=conversation_id,
            is_read=False,
            is_important=important,
            created_at=utcnow(),
        )
        return self._repo.create(connection, notification, event_key)

    def notify_admins(
        self,
        connection: sqlite3.Connection,
        *,
        kind: NotificationType,
        title: str,
        content: str,
        event_key: str,
        product_id: str | None = None,
        important: bool = True,
    ) -> int:
        """Broadcast a notification to every active administrator.

        Returns:
            Number of notifications newly stored.
        """
        created = 0
        for admin in self._users.list_by_role(connection, UserRole.ADMIN.value):
            if self.notify(
                connection,
                recipient_id=admin.user_id,
                kind=kind,
                title=title,
                content=content,
                event_key=f"{event_key}:{admin.user_id}",
                product_id=product_id,
                important=important,
            ):
                created += 1
        return created

    def list_notifications(
        self,
        actor: User,
        *,
        only_unread: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Notification]:
        """Return the notifications visible to a user.

        Args:
            actor: Requesting user.
            only_unread: Filter unread notifications only.
            limit: Maximum rows.
            offset: Row offset.

        Returns:
            Notifications ordered newest first.
        """
        with self._db.reader() as connection:
            return self._repo.list_for_user(
                connection,
                actor.user_id,
                only_unread=only_unread,
                limit=limit,
                offset=offset,
            )

    def unread_count(self, actor: User) -> int:
        """Count unread notifications of a user."""
        with self._db.reader() as connection:
            return self._repo.count_for_user(connection, actor.user_id, only_unread=True)

    def total_count(self, actor: User) -> int:
        """Count all notifications of a user."""
        with self._db.reader() as connection:
            return self._repo.count_for_user(connection, actor.user_id)

    def mark_read(self, actor: User, notification_id: str) -> bool:
        """Mark one of the user's notifications as read."""
        with self._db.transaction() as connection:
            return self._repo.mark_read(connection, notification_id, actor.user_id)

    def mark_all_read(self, actor: User) -> int:
        """Mark every notification of the user as read."""
        with self._db.transaction() as connection:
            return self._repo.mark_all_read(connection, actor.user_id)
