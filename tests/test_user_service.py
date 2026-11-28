"""Campus certification and profile tests (REQ-003)."""

from __future__ import annotations

import pytest

from campus_trade.domain.enums import NotificationType, UserRole
from campus_trade.domain.errors import ValidationError
from campus_trade.services.context import AppContext


def test_invalid_campus_code_is_rejected(ctx: AppContext, buyer) -> None:
    """Unknown certification codes are refused."""
    with pytest.raises(ValidationError, match="认证码"):
        ctx.users.certify(buyer, "INVALID-CODE")


def test_valid_campus_code_grants_seller_rights(
    ctx: AppContext, buyer
) -> None:
    """A valid code promotes the buyer and records the campus."""
    certified = ctx.users.certify(buyer, "NJU-XL-2024")
    assert certified.is_certified
    assert certified.role is UserRole.SELLER
    assert certified.campus == "南京大学仙林校区"
    assert certified.school == "南京大学"
    notes = ctx.notifications.list_notifications(certified)
    assert any(item.kind is NotificationType.CERTIFICATION for item in notes)
    with ctx.db.reader() as connection:
        logs = connection.execute(
            "SELECT action FROM audit_logs WHERE target_id = ?",
            (buyer.user_id,),
        ).fetchall()
    assert any(row["action"] == "certify" for row in logs)


def test_same_campus_certification_is_idempotent_error(
    ctx: AppContext, buyer
) -> None:
    """Re-submitting the same campus is reported instead of silently accepted."""
    ctx.users.certify(buyer, "NJU-XL-2024")
    with pytest.raises(ValidationError, match="已完成"):
        ctx.users.certify(buyer, "NJU-XL-2024")


def test_switching_campus_updates_certification(
    ctx: AppContext, buyer
) -> None:
    """A different campus code re-certifies the account."""
    ctx.users.certify(buyer, "NJU-XL-2024")
    moved = ctx.users.certify(buyer, "NJU-GL-2024")
    assert moved.campus == "南京大学鼓楼校区"
    assert moved.school == "南京大学"


def test_update_nickname_validation(ctx: AppContext, buyer) -> None:
    """Nicknames are trimmed and length-checked."""
    with pytest.raises(ValidationError):
        ctx.users.update_nickname(buyer, "x")
    updated = ctx.users.update_nickname(buyer, "  新昵称  ")
    assert updated.nickname == "新昵称"


def test_certified_seller_can_publish(ctx: AppContext, buyer, admin) -> None:
    """After certification the buyer may create a listing."""
    from tests.helpers import make_product

    certified = ctx.users.certify(buyer, "NJU-XL-2024")
    product = make_product(ctx, certified, admin=admin)
    assert product.seller_id == buyer.user_id
