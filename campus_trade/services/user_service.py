"""Profile and campus certification use cases (REQ-003)."""

from __future__ import annotations

from campus_trade.config import CAMPUS_CODES, CAMPUS_INFO, AppConfig
from campus_trade.data.database import Database
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import AuditAction, NotificationType, UserRole
from campus_trade.domain.errors import AuthenticationError, ValidationError
from campus_trade.domain.models import User
from campus_trade.domain.validators import validate_nickname
from campus_trade.services.access import refresh_actor
from campus_trade.services.audit_service import AuditService
from campus_trade.services.notification_service import NotificationService


class UserService:
    """Account profile operations and campus verification."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        users: UserRepository,
        audit: AuditService,
        notifications: NotificationService,
    ) -> None:
        """Wire the user service."""
        self._db = db
        self._config = config
        self._users = users
        self._audit = audit
        self._notifications = notifications

    def certify(self, actor: User, campus_code: str) -> User:
        """Verify a campus code and grant seller permission.

        Args:
            actor: Logged-in user.
            campus_code: Code printed on the campus card or issued by the
                school.

        Returns:
            The updated user with seller rights.

        Raises:
            ValidationError: If the code is unknown or the same campus is
                already certified.
            AuthenticationError: If the account no longer exists.
        """
        code = (campus_code or "").strip().upper()
        if code not in CAMPUS_CODES:
            raise ValidationError("校园认证码无效，请核对后重新输入")
        campus = CAMPUS_CODES[code]
        school = str(CAMPUS_INFO[campus]["school"])
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            if current.is_certified and current.campus == campus:
                raise ValidationError("你已完成该校区认证，无需重复提交")
            before = (
                f"role={current.role.value},campus={current.campus},"
                f"school={current.school}"
            )
            new_role = (
                current.role if current.role is UserRole.ADMIN else UserRole.SELLER
            )
            self._users.update_certification(
                connection,
                current.user_id,
                campus=campus,
                school=school,
                role=new_role.value,
            )
            self._audit.record(
                connection,
                current,
                AuditAction.CERTIFY,
                target_type="user",
                target_id=current.user_id,
                before_state=before,
                after_state=f"role={new_role.value},campus={campus},school={school}",
                reason="校园认证",
            )
            self._notifications.notify(
                connection,
                recipient_id=current.user_id,
                kind=NotificationType.CERTIFICATION,
                title="校园认证通过",
                content=f"你已通过 {school}·{campus} 的校园认证，现在可以发布商品了。",
                event_key=f"certify:{current.user_id}:{campus}",
            )
            updated = self._users.get(connection, current.user_id)
            if updated is None:
                raise AuthenticationError("认证后无法读取账号，请重试")
            return updated

    def update_nickname(self, actor: User, nickname: str) -> User:
        """Change the display name after validation.

        Args:
            actor: Logged-in user.
            nickname: New nickname.

        Returns:
            Refreshed user.

        Raises:
            ValidationError: If the nickname is malformed.
        """
        cleaned = validate_nickname(nickname)
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            connection.execute(
                "UPDATE users SET nickname = ? WHERE user_id = ?",
                (cleaned, current.user_id),
            )
            updated = self._users.get(connection, current.user_id)
            if updated is None:
                raise AuthenticationError("账号不存在，请重新登录")
            return updated

    def get_user(self, actor: User, user_id: str) -> User:
        """Load a public profile.

        Args:
            actor: Requesting user (must be logged in).
            user_id: Target account.

        Returns:
            The target user.

        Raises:
            AuthenticationError: If the target does not exist.
        """
        with self._db.reader() as connection:
            refresh_actor(connection, self._users, actor)
            user = self._users.get(connection, user_id)
        if user is None:
            raise AuthenticationError("用户不存在")
        return user
