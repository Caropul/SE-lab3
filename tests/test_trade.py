"""Offline trade confirmation, timeout freezing and dispute handling (REQ-011)."""

from __future__ import annotations

import pytest

from campus_trade.domain.enums import (
    NotificationType,
    ProductStatus,
    ReservationStatus,
)
from campus_trade.domain.errors import ConflictError, PermissionDeniedError
from campus_trade.services.context import AppContext
from tests.helpers import get_product, make_reserved


def test_both_sides_confirm_trade(ctx: AppContext, seller, admin, buyer) -> None:
    """Two confirmations complete the deal and close the reservation."""
    product, reservation = make_reserved(ctx, seller, buyer, admin=admin)
    first = ctx.reservations.confirm_trade(seller, product.product_id)
    assert first.completed is False
    second = ctx.reservations.confirm_trade(buyer, product.product_id)
    assert second.completed is True
    assert get_product(ctx, product.product_id).status is ProductStatus.SOLD
    with ctx.db.reader() as connection:
        rows = ctx.reservations_repo.list_for_buyer(connection, buyer.user_id)
    target = next(row for row in rows if row.reservation_id == reservation.reservation_id)
    assert target.status is ReservationStatus.COMPLETED
    notes = ctx.notifications.list_notifications(buyer)
    assert any(item.kind is NotificationType.TRADE_COMPLETED for item in notes)


def test_one_sided_confirmation_notifies_the_other_side(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """The first confirmation prompts the counterpart to confirm."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    ctx.reservations.confirm_trade(buyer, product.product_id)
    assert get_product(ctx, product.product_id).status is ProductStatus.RESERVED
    notes = ctx.notifications.list_notifications(seller)
    assert any(item.kind is NotificationType.TRADE_CONFIRM for item in notes)


def test_duplicate_confirmation_is_rejected(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """The same side cannot confirm twice while waiting for the other."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    ctx.reservations.confirm_trade(seller, product.product_id)
    with pytest.raises(ConflictError, match="已确认"):
        ctx.reservations.confirm_trade(seller, product.product_id)


def test_outsider_cannot_confirm_trade(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """Only the confirmed buyer and seller may confirm."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    with pytest.raises(PermissionDeniedError):
        ctx.reservations.confirm_trade(buyer2, product.product_id)


def test_dispute_freezes_product(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A dispute request freezes the item and alerts administrators."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    ctx.reservations.confirm_trade(buyer, product.product_id)
    frozen = ctx.reservations.request_dispute(
        seller, product.product_id, "买家一直不确认，申请平台介入"
    )
    assert frozen.status is ProductStatus.DISPUTED
    notes = ctx.notifications.list_notifications(admin)
    assert any(item.kind is NotificationType.TRADE_FROZEN for item in notes)


def test_admin_resolves_dispute_as_sold(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Administrators can finalise a frozen trade as sold."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    ctx.reservations.confirm_trade(buyer, product.product_id)
    ctx.reservations.request_dispute(
        buyer, product.product_id, "卖家未按约定时间出现"
    )
    resolved = ctx.reservations.resolve_dispute(
        admin,
        product.product_id,
        mark_sold=True,
        resolution="核实聊天记录后确认交易已完成",
    )
    assert resolved.status is ProductStatus.SOLD


def test_admin_releases_disputed_product(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Releasing a dispute returns the product to the market."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    ctx.reservations.confirm_trade(seller, product.product_id)
    ctx.reservations.request_dispute(
        seller, product.product_id, "买家失联，申请重新上架"
    )
    released = ctx.reservations.resolve_dispute(
        admin,
        product.product_id,
        mark_sold=False,
        resolution="买家失联，释放商品重新上架",
    )
    assert released.status is ProductStatus.PUBLISHED
    with ctx.db.reader() as connection:
        rows = ctx.reservations_repo.list_for_product(
            connection, product.product_id
        )
    assert all(row.status is not ReservationStatus.CONFIRMED for row in rows)


def test_timeout_freezes_one_sided_trade(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A one-sided confirmation older than the timeout becomes frozen."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    ctx.config.trade_timeout_hours = 0
    ctx.reservations.confirm_trade(seller, product.product_id)
    frozen = ctx.reservations.freeze_overdue(admin)
    assert frozen == 1
    assert get_product(ctx, product.product_id).status is ProductStatus.DISPUTED
    with ctx.db.reader() as connection:
        logs = ctx.audits_repo.list_logs(connection)[0]
    assert any(log.action == "trade_frozen" for log in logs)


def test_non_admin_cannot_freeze_or_resolve(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Dispute tooling is restricted to administrators."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    with pytest.raises(PermissionDeniedError):
        ctx.reservations.freeze_overdue(buyer)
    with pytest.raises(PermissionDeniedError):
        ctx.reservations.resolve_dispute(
            seller, product.product_id, mark_sold=True, resolution="自己处理"
        )


def test_resolve_requires_disputed_status(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A normal reserved product cannot be resolved directly."""
    product, _reservation = make_reserved(ctx, seller, buyer, admin=admin)
    with pytest.raises(ConflictError):
        ctx.reservations.resolve_dispute(
            admin, product.product_id, mark_sold=True, resolution="直接确认"
        )
