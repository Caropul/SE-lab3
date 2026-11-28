"""Authorisation helpers shared by every service.

The GUI hides actions a role cannot perform, but these functions are the real
enforcement point (REQ-001/REQ-019: never rely on the front end alone).
"""

from __future__ import annotations

import sqlite3

from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import UserRole, UserStatus
from campus_trade.domain.errors import AuthenticationError, PermissionDeniedError
from campus_trade.domain.models import User


def refresh_actor(
    connection: sqlite3.Connection,
    users: UserRepository,
    actor: User | None,
) -> User:
    """Reload the actor from storage and verify that the account is usable.

    Args:
        connection: Active connection.
        users: User repository.
        actor: User object held by the current GUI session.

    Returns:
        A fresh user object.

    Raises:
        AuthenticationError: If the session no longer maps to an account.
        PermissionDeniedError: If the account has been banned.
    """
    if actor is None:
        raise AuthenticationError("请先登录后再操作")
    current = users.get(connection, actor.user_id)
    if current is None:
        raise AuthenticationError("账号不存在，请重新登录")
    if current.status is UserStatus.BANNED:
        raise PermissionDeniedError("账号已被封禁，仅可浏览商品，无法执行该操作")
    return current


def require_admin(actor: User) -> None:
    """Ensure the actor is an administrator.

    Args:
        actor: Authenticated user.

    Raises:
        PermissionDeniedError: If the role is not administrator.
    """
    if actor.role is not UserRole.ADMIN:
        raise PermissionDeniedError("该功能仅管理员可用")


def require_seller_permission(actor: User) -> None:
    """Ensure the actor may publish products.

    Args:
        actor: Authenticated user.

    Raises:
        PermissionDeniedError: If the seller has not completed certification.
    """
    if actor.role is UserRole.ADMIN:
        return
    if not actor.is_certified:
        raise PermissionDeniedError("请先完成校园认证后再发布商品")


def ensure_owner(actor: User, owner_id: str, *, what: str = "内容") -> None:
    """Ensure the actor owns a resource.

    Args:
        actor: Authenticated user.
        owner_id: Identifier of the resource owner.
        what: Resource name used in the error message.

    Raises:
        PermissionDeniedError: If the actor is neither owner nor admin.
    """
    if actor.user_id != owner_id and actor.role is not UserRole.ADMIN:
        raise PermissionDeniedError(f"你没有权限操作该{what}")


def ensure_participant(actor: User, participant_ids: set[str]) -> None:
    """Ensure the actor takes part in a conversation or trade.

    Args:
        actor: Authenticated user.
        participant_ids: Identifiers allowed to access the resource.

    Raises:
        PermissionDeniedError: If the actor is not a participant nor admin.
    """
    if actor.user_id not in participant_ids and actor.role is not UserRole.ADMIN:
        raise PermissionDeniedError("你不是该会话的参与者")
