"""Phone + verification-code authentication (REQ-002).

Codes are stored as keyed hashes and are never logged in plain text by the
service.  A development mode echoes the generated code to the GUI so that the
desktop demo is usable without an SMS provider.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta

from campus_trade.config import VERIFICATION_CODE_LENGTH, AppConfig
from campus_trade.data.database import Database
from campus_trade.data.user_repository import UserRepository, VerificationCodeRepository
from campus_trade.domain.enums import AuditAction, CodePurpose, UserRole, UserStatus
from campus_trade.domain.errors import (
    AuthenticationError,
    PermissionDeniedError,
    RateLimitError,
    ValidationError,
)
from campus_trade.domain.models import CodeTicket, User
from campus_trade.domain.validators import (
    normalise_phone,
    validate_verification_code,
)
from campus_trade.services.audit_service import AuditService
from campus_trade.utils import new_id, to_iso, utcnow

_CODE_PEPPER = "campus-trade::verification-code::v1"
_MAX_ATTEMPTS = 5


def hash_code(phone: str, purpose: str, code: str) -> str:
    """Build a keyed hash for a verification code.

    Args:
        phone: Phone number receiving the code.
        purpose: Code purpose (login or rebind).
        code: Plain six digit code.

    Returns:
        A hexadecimal HMAC-SHA256 digest.
    """
    message = f"{phone}|{purpose}|{code}".encode("utf-8")
    return hmac.new(_CODE_PEPPER.encode("utf-8"), message, hashlib.sha256).hexdigest()


class AuthService:
    """Issues and verifies one-time login codes."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        users: UserRepository,
        codes: VerificationCodeRepository,
        audit: AuditService,
    ) -> None:
        """Wire the authentication service."""
        self._db = db
        self._config = config
        self._users = users
        self._codes = codes
        self._audit = audit

    def request_code(
        self, phone: str, *, purpose: CodePurpose = CodePurpose.LOGIN
    ) -> CodeTicket:
        """Generate and persist a verification code.

        The request is throttled to five codes per minute per phone (REQ-002).

        Args:
            phone: Target phone number.
            purpose: Login or phone rebind.

        Returns:
            A ticket describing expiry and, in development mode, the code.

        Raises:
            RateLimitError: If the phone requested too many codes recently.
        """
        cleaned = normalise_phone(phone)
        now = utcnow()
        with self._db.transaction() as connection:
            recent = self._codes.count_recent(
                connection,
                cleaned,
                now - timedelta(seconds=self._config.code_rate_window_seconds),
            )
            if recent >= self._config.code_rate_limit:
                raise RateLimitError(
                    f"验证码请求过于频繁，请 {self._config.code_rate_window_seconds} 秒后再试"
                )
            code = "".join(str(secrets.randbelow(10)) for _ in range(VERIFICATION_CODE_LENGTH))
            expires_at = now + timedelta(seconds=self._config.code_ttl_seconds)
            self._codes.insert(
                connection,
                phone=cleaned,
                code_hash=hash_code(cleaned, purpose.value, code),
                purpose=purpose.value,
                created_at=now,
                expires_at=expires_at,
            )
        return CodeTicket(
            phone=cleaned,
            expires_at=expires_at,
            debug_code=code if self._config.dev_mode else None,
            ttl_seconds=self._config.code_ttl_seconds,
        )

    def login(self, phone: str, code: str) -> User:
        """Verify a code and return the corresponding account.

        A first-time phone number is registered automatically with buyer
        rights and a friendly placeholder nickname.

        Args:
            phone: Phone number.
            code: Six digit verification code.

        Returns:
            The authenticated user.

        Raises:
            ValidationError: If the code is missing, expired or incorrect.
            PermissionDeniedError: If the account is banned.
        """
        cleaned = normalise_phone(phone)
        cleaned_code = validate_verification_code(code)
        now = utcnow()
        with self._db.transaction() as connection:
            self._consume_code(connection, cleaned, cleaned_code, CodePurpose.LOGIN, now)
            user = self._users.get_by_phone(connection, cleaned)
            if user is None:
                user = User(
                    user_id=new_id("usr"),
                    phone=cleaned,
                    nickname=f"同学{cleaned[-4:]}",
                    role=UserRole.BUYER,
                    campus=None,
                    school=None,
                    is_certified=False,
                    status=UserStatus.ACTIVE,
                    created_at=now,
                )
                self._users.insert(connection, user)
            if user.status is UserStatus.BANNED:
                raise PermissionDeniedError("账号已被封禁，请联系平台管理员")
            self._users.update_login(connection, user.user_id, now)
            return user

    def rebind_phone(
        self, actor: User, new_phone: str, code: str
    ) -> User:
        """Move an account to a new phone number after verification.

        Args:
            actor: Logged-in user.
            new_phone: New phone number.
            code: Code delivered to the new number.

        Returns:
            The refreshed user.

        Raises:
            ValidationError: If the number is already in use or the code fails.
        """
        cleaned = normalise_phone(new_phone)
        cleaned_code = validate_verification_code(code)
        now = utcnow()
        with self._db.transaction() as connection:
            current = self._users.get(connection, actor.user_id)
            if current is None:
                raise AuthenticationError("账号不存在，请重新登录")
            existing = self._users.get_by_phone(connection, cleaned)
            if existing and existing.user_id != current.user_id:
                raise ValidationError("该手机号已被其他账号绑定")
            self._consume_code(connection, cleaned, cleaned_code, CodePurpose.REBIND, now)
            before = current.masked_phone
            self._users.update_phone(connection, current.user_id, cleaned)
            self._audit.record(
                connection,
                current,
                AuditAction.PHONE_REBIND,
                target_type="user",
                target_id=current.user_id,
                before_state=before,
                after_state=f"{cleaned[:3]}****{cleaned[7:]}",
                reason="用户自助换绑手机号",
            )
            updated = self._users.get(connection, current.user_id)
            if updated is None:
                raise AuthenticationError("换绑失败，请重试")
            return updated

    def _consume_code(
        self,
        connection: sqlite3.Connection,
        phone: str,
        code: str,
        purpose: CodePurpose,
        now: datetime,
    ) -> None:
        """Verify and burn a code inside a transaction.

        Args:
            connection: Active transaction.
            phone: Phone number.
            code: Submitted code.
            purpose: Expected code purpose.
            now: Current timestamp.

        Raises:
            ValidationError: If the code is missing, expired or wrong.
        """
        row = self._codes.latest(connection, phone, purpose.value)
        if row is None:
            raise ValidationError("请先获取验证码")
        expires_at = str(row["expires_at"])
        if expires_at < str(to_iso(now)):
            self._codes.mark_consumed(connection, int(row["code_id"]))
            raise ValidationError("验证码已过期，请重新获取")
        if int(row["attempts"]) >= _MAX_ATTEMPTS:
            self._codes.mark_consumed(connection, int(row["code_id"]))
            raise ValidationError("验证码错误次数过多，请重新获取")
        if not hmac.compare_digest(str(row["code_hash"]), hash_code(phone, purpose.value, code)):
            attempts = self._codes.increment_attempts(connection, int(row["code_id"]))
            if attempts >= _MAX_ATTEMPTS:
                self._codes.mark_consumed(connection, int(row["code_id"]))
            raise ValidationError("验证码错误，请检查后重试")
        self._codes.mark_consumed(connection, int(row["code_id"]))
