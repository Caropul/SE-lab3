"""Exception hierarchy used to translate domain failures into user feedback.

Every exception carries a stable machine-readable ``code`` and a Chinese
``message``.  The GUI shows the message directly, satisfying REQ-020 which
forbids vague "operation failed" prompts.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base class for all expected business errors."""

    code = "domain_error"
    default_message = "操作失败，请稍后重试"

    def __init__(self, message: str | None = None, *, details: str | None = None) -> None:
        """Initialise the error.

        Args:
            message: Optional override of the default Chinese message.
            details: Optional technical detail kept for logs (never shown raw).
        """
        super().__init__(message or self.default_message)
        self.message = message or self.default_message
        self.details = details

    def __str__(self) -> str:
        return self.message


class ValidationError(DomainError):
    """Raised when user input violates a business rule."""

    code = "validation_error"
    default_message = "输入内容不符合要求"


class AuthenticationError(DomainError):
    """Raised when a user cannot be authenticated."""

    code = "authentication_error"
    default_message = "登录状态无效，请重新登录"


class PermissionDeniedError(DomainError):
    """Raised when a role or ownership check fails (HTTP 403 equivalent)."""

    code = "permission_denied"
    default_message = "没有权限执行该操作"


class NotFoundError(DomainError):
    """Raised when an entity does not exist or is not visible."""

    code = "not_found"
    default_message = "内容不存在或已被删除"


class ConflictError(DomainError):
    """Raised when a concurrent update or duplicate action is detected."""

    code = "conflict"
    default_message = "状态已变更，请刷新后重试"


class RateLimitError(DomainError):
    """Raised when a request is throttled."""

    code = "rate_limited"
    default_message = "操作过于频繁，请稍后再试"


class IllegalStateTransitionError(ConflictError):
    """Raised when a state machine transition is not allowed."""

    code = "illegal_transition"
    default_message = "当前状态不支持该操作"

    def __init__(
        self,
        current: str,
        target: str,
        message: str | None = None,
    ) -> None:
        """Build an error describing the rejected transition.

        Args:
            current: Current state value.
            target: Requested state value.
            message: Optional user-facing message.
        """
        self.current = current
        self.target = target
        super().__init__(
            message or f"当前状态为「{current}」，不能变更为「{target}」",
            details=f"{current} -> {target}",
        )
