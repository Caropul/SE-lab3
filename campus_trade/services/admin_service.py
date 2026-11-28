"""Administrator account management and violation views (REQ-006/REQ-001)."""

from __future__ import annotations

from campus_trade.config import AppConfig
from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import (
    AuditAction,
    NotificationType,
    ProductStatus,
    UserRole,
    UserStatus,
)
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.domain.models import PagedResult, Product, User
from campus_trade.services.access import refresh_actor, require_admin
from campus_trade.services.audit_service import AuditService
from campus_trade.services.notification_service import NotificationService
from campus_trade.utils import new_id, to_iso, utcnow


class AdminService:
    """Account bans, moderation lists and direct administrator notices."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        users: UserRepository,
        products: ProductRepository,
        audit: AuditService,
        notifications: NotificationService,
    ) -> None:
        """Wire the admin service."""
        self._db = db
        self._config = config
        self._users = users
        self._products = products
        self._audit = audit
        self._notifications = notifications

    def list_users(
        self,
        actor: User,
        *,
        keyword: str = "",
        role: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 30,
    ) -> PagedResult[User]:
        """List accounts for the administrator console.

        Args:
            actor: Administrator.
            keyword: Nickname or phone substring.
            role: Optional role filter.
            status: Optional status filter.
            page: One-based page.
            page_size: Page size.

        Returns:
            A page of users.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            total = self._users.list_users(
                connection,
                keyword=keyword,
                role=role,
                status=status,
                limit=1,
            )[1]
            safe_page = max(1, min(page, max(1, (total + page_size - 1) // page_size)))
            items, _ = self._users.list_users(
                connection,
                keyword=keyword,
                role=role,
                status=status,
                limit=page_size,
                offset=(safe_page - 1) * page_size,
            )
            return PagedResult(
                items=items, total=total, page=safe_page, page_size=page_size
            )

    def ban_user(self, actor: User, user_id: str, reason: str) -> User:
        """Ban an account and remove its published listings from sale.

        Args:
            actor: Administrator.
            user_id: Target account.
            reason: Explanation written to the audit log and notification.

        Returns:
            The banned user.

        Raises:
            PermissionDeniedError: If the target is an administrator.
            ConflictError: If the account is already banned.
        """
        cleaned = (reason or "").strip()
        if len(cleaned) < 4:
            raise ValidationError("请填写至少 4 个字的封禁原因")
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            target = self._users.get(connection, user_id)
            if target is None:
                raise NotFoundError("用户不存在")
            if target.user_id == current.user_id:
                raise ValidationError("不能封禁自己")
            if target.role is UserRole.ADMIN:
                raise PermissionDeniedError("不能封禁管理员账号")
            if target.status is UserStatus.BANNED:
                raise ConflictError("该账号已被封禁")
            self._users.set_status(connection, user_id, UserStatus.BANNED.value)
            for product in self._products.list_by_seller(connection, user_id):
                if product.status is ProductStatus.PUBLISHED:
                    self._products.update_fields(
                        connection,
                        product.product_id,
                        expected_status=ProductStatus.PUBLISHED,
                        status=ProductStatus.OFFLINE.value,
                        updated_at=to_iso(moment),
                    )
                elif product.status is ProductStatus.RESERVED:
                    self._products.update_fields(
                        connection,
                        product.product_id,
                        expected_status=ProductStatus.RESERVED,
                        status=ProductStatus.DISPUTED.value,
                        updated_at=to_iso(moment),
                    )
            self._audit.record(
                connection,
                current,
                AuditAction.USER_BAN,
                target_type="user",
                target_id=user_id,
                before_state=UserStatus.ACTIVE.value,
                after_state=UserStatus.BANNED.value,
                reason=cleaned,
            )
            self._notifications.notify(
                connection,
                recipient_id=user_id,
                kind=NotificationType.ADMIN_NOTICE,
                title="账号已被封禁",
                content=f"你的账号因「{cleaned}」被封禁，发布权限已停止。如有疑问请联系管理员。",
                event_key=f"ban:{user_id}:{new_id('evt')}",
                important=True,
            )
            banned = self._users.get(connection, user_id)
            if banned is None:
                raise NotFoundError("用户不存在")
            return banned

    def unban_user(self, actor: User, user_id: str, reason: str = "") -> User:
        """Restore a banned account.

        Args:
            actor: Administrator.
            user_id: Target account.
            reason: Optional note for the audit log.

        Returns:
            The restored user.
        """
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            target = self._users.get(connection, user_id)
            if target is None:
                raise NotFoundError("用户不存在")
            if target.status is not UserStatus.BANNED:
                raise ConflictError("该账号未被封禁")
            self._users.set_status(connection, user_id, UserStatus.ACTIVE.value)
            self._audit.record(
                connection,
                current,
                AuditAction.USER_UNBAN,
                target_type="user",
                target_id=user_id,
                before_state=UserStatus.BANNED.value,
                after_state=UserStatus.ACTIVE.value,
                reason=(reason or "").strip() or "管理员解封",
            )
            self._notifications.notify(
                connection,
                recipient_id=user_id,
                kind=NotificationType.ADMIN_NOTICE,
                title="账号已解封",
                content="你的账号已恢复正常，可以重新登录使用。",
                event_key=f"unban:{user_id}:{new_id('evt')}",
                important=True,
            )
            restored = self._users.get(connection, user_id)
            if restored is None:
                raise NotFoundError("用户不存在")
            return restored

    def list_violations(self, actor: User) -> list[Product]:
        """Return products that are currently in the violation state.

        Args:
            actor: Administrator.

        Returns:
            Violating products.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            return self._products.list_by_status(
                connection, ProductStatus.VIOLATED
            )

    def send_notice(
        self, actor: User, user_id: str, title: str, content: str
    ) -> None:
        """Send a notification to a single user.

        Args:
            actor: Administrator.
            user_id: Recipient.
            title: Notice title.
            content: Notice body.

        Raises:
            ValidationError: If title or content is empty.
        """
        cleaned_title = (title or "").strip()[:40]
        cleaned_content = (content or "").strip()[:500]
        if not cleaned_title or not cleaned_content:
            raise ValidationError("通知标题和内容不能为空")
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            target = self._users.get(connection, user_id)
            if target is None:
                raise NotFoundError("用户不存在")
            self._notifications.notify(
                connection,
                recipient_id=user_id,
                kind=NotificationType.ADMIN_NOTICE,
                title=cleaned_title,
                content=cleaned_content,
                event_key=f"notice:{user_id}:{new_id('evt')}",
                important=True,
            )
