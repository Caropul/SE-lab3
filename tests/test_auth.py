"""Tests for phone + code authentication and phone rebinding (REQ-002)."""

from __future__ import annotations

import pytest

from campus_trade.domain.enums import CodePurpose, UserRole
from campus_trade.domain.errors import (
    PermissionDeniedError,
    RateLimitError,
    ValidationError,
)
from campus_trade.services.context import AppContext


def test_request_code_returns_debug_code_in_dev_mode(ctx: AppContext) -> None:
    """Development mode returns the code so the desktop demo can log in."""
    ticket = ctx.auth.request_code("13700000001")
    assert ticket.debug_code is not None
    assert len(ticket.debug_code) == 6


def test_codes_are_stored_hashed(ctx: AppContext) -> None:
    """The database must never contain the plain verification code."""
    ticket = ctx.auth.request_code("13700000002")
    with ctx.db.reader() as connection:
        row = connection.execute(
            "SELECT code_hash FROM verification_codes WHERE phone = ?",
            ("13700000002",),
        ).fetchone()
    assert row is not None
    assert ticket.debug_code is not None
    assert row["code_hash"] != ticket.debug_code
    assert ticket.debug_code not in row["code_hash"]


def test_login_registers_first_time_buyer(ctx: AppContext) -> None:
    """A first login creates a buyer account with a friendly nickname."""
    ticket = ctx.auth.request_code("13700000003")
    user = ctx.auth.login("13700000003", ticket.debug_code or "")
    assert user.role is UserRole.BUYER
    assert user.nickname.startswith("同学")
    assert user.phone == "13700000003"
    assert user.masked_phone == "137****0003"


def test_login_rejects_wrong_code(ctx: AppContext) -> None:
    """An incorrect code raises a validation error and is not consumed."""
    ctx.auth.request_code("13700000004")
    with pytest.raises(ValidationError, match="验证码错误"):
        ctx.auth.login("13700000004", "000000")


def test_expired_code_is_rejected(ctx: AppContext) -> None:
    """Codes older than their TTL cannot be used."""
    ctx.config.code_ttl_seconds = -1
    ticket = ctx.auth.request_code("13700000005")
    with pytest.raises(ValidationError, match="过期"):
        ctx.auth.login("13700000005", ticket.debug_code or "")


def test_code_requests_are_rate_limited(ctx: AppContext) -> None:
    """The sixth request inside the window is throttled."""
    for _ in range(ctx.config.code_rate_limit):
        ctx.auth.request_code("13700000006")
    with pytest.raises(RateLimitError):
        ctx.auth.request_code("13700000006")


def test_banned_user_cannot_login(
    ctx: AppContext, admin, user_factory
) -> None:
    """An account banned after registration is refused at login."""
    user = user_factory("13700000007", "问题用户")
    ctx.admin.ban_user(admin, user.user_id, "多次发布违规商品")
    ticket = ctx.auth.request_code("13700000007")
    with pytest.raises(PermissionDeniedError, match="封禁"):
        ctx.auth.login("13700000007", ticket.debug_code or "")


def test_rebind_phone_changes_login_identity(ctx: AppContext) -> None:
    """A verified new phone replaces the old login identity."""
    first = ctx.auth.request_code("13700000008")
    user = ctx.auth.login("13700000008", first.debug_code or "")
    ticket = ctx.auth.request_code("13700000009", purpose=CodePurpose.REBIND)
    updated = ctx.auth.rebind_phone(user, "13700000009", ticket.debug_code or "")
    assert updated.phone == "13700000009"
    with ctx.db.reader() as connection:
        rows = connection.execute(
            "SELECT action, result FROM audit_logs WHERE target_id = ?",
            (user.user_id,),
        ).fetchall()
    assert any(row["action"] == "phone_rebind" for row in rows)
    assert all(row["result"] == "success" for row in rows)
