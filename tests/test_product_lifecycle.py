"""Product lifecycle, revision review and favourite tests (REQ-004..007)."""

from __future__ import annotations

import pytest

from campus_trade.domain.enums import ProductStatus, UserRole
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from campus_trade.domain.models import ProductInput, SearchFilter
from campus_trade.services.context import AppContext
from tests.helpers import get_product, make_product


def _payload(price: float = 199.0, title: str = "九成新机械键盘") -> ProductInput:
    """Build a valid product form payload."""
    return ProductInput(
        title=title,
        price=price,
        original_price=399,
        description="自用键盘，功能完好，可在校内当面交易。",
        category="数码",
        condition="几乎全新",
        campus="南京大学仙林校区",
        trade_location="杜厦图书馆门口",
        images=("placeholder://keyboard",),
    )


def test_new_product_waits_for_review_before_appearing(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A new listing is invisible until an administrator approves it."""
    product = ctx.products.create_product(seller, _payload())
    assert product.status is ProductStatus.PENDING
    assert ctx.search.search(buyer, SearchFilter()).total == 0
    approved = ctx.products.admin_approve(admin, product.product_id)
    assert approved.status is ProductStatus.PUBLISHED
    assert ctx.search.search(buyer, SearchFilter()).total == 1


def test_rejection_returns_draft_and_notifies_seller(
    ctx: AppContext, seller, admin
) -> None:
    """A rejected listing returns to draft with a reason notification."""
    product = ctx.products.create_product(seller, _payload())
    rejected = ctx.products.admin_reject(
        admin, product.product_id, "图片不清晰，请补充实物照片"
    )
    assert rejected.status is ProductStatus.DRAFT
    assert rejected.reject_reason == "图片不清晰，请补充实物照片"
    notifications = ctx.notifications.list_notifications(seller)
    assert any("驳回" in item.title for item in notifications)
    assert any("图片不清晰" in item.content for item in notifications)


def test_editing_published_product_keeps_old_content_live(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A pending edit must not leak unreviewed content to buyers."""
    product = make_product(ctx, seller, admin=admin)
    revised = ctx.products.update_product(
        seller, product.product_id, _payload(price=120, title="键盘降价出")
    )
    assert revised.pending_revision is not None
    assert revised.status is ProductStatus.PUBLISHED

    public = ctx.products.get_detail(buyer, product.product_id)
    assert public.title == "九成新机械键盘"
    assert public.price == 199

    approved = ctx.products.admin_approve(admin, product.product_id)
    assert approved.pending_revision is None
    assert approved.price == 120
    assert approved.title == "键盘降价出"


def test_rejected_revision_keeps_previous_published_content(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Rejecting an edit preserves the still-valid published version."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.update_product(seller, product.product_id, _payload(price=1))
    result = ctx.products.admin_reject(
        admin, product.product_id, "价格异常，请说明原因"
    )
    assert result.pending_revision is None
    assert result.status is ProductStatus.PUBLISHED
    assert result.price == 199
    assert ctx.products.get_detail(buyer, product.product_id).price == 199
    notes = ctx.notifications.list_notifications(seller)
    assert any("修改被驳回" in item.title for item in notes)


def test_withdraw_pending_listing(ctx: AppContext, seller) -> None:
    """A seller may withdraw a listing that is still under review."""
    product = ctx.products.create_product(seller, _payload())
    withdrawn = ctx.products.withdraw(seller, product.product_id)
    assert withdrawn.status is ProductStatus.DRAFT


def test_offline_product_disappears_from_public_view(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Offline products cannot be searched or opened by buyers."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.offline(seller, product.product_id)
    assert ctx.search.search(buyer, SearchFilter()).total == 0
    with pytest.raises(NotFoundError, match="下架"):
        ctx.products.get_detail(buyer, product.product_id)
    owner_view = ctx.products.get_detail(seller, product.product_id)
    assert owner_view.status is ProductStatus.OFFLINE


def test_recycle_bin_restore_and_purge(ctx: AppContext, seller, admin) -> None:
    """Deleted products go to a recycle bin and can be restored or purged."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.delete_product(seller, product.product_id)
    assert get_product(ctx, product.product_id).status is ProductStatus.DELETED
    ctx.products.restore_product(seller, product.product_id)
    assert get_product(ctx, product.product_id).status is ProductStatus.DRAFT
    ctx.products.delete_product(seller, product.product_id)
    ctx.products.purge_product(seller, product.product_id)
    with ctx.db.reader() as connection:
        assert ctx.products_repo.get(connection, product.product_id) is None


def test_deleted_product_cannot_be_opened_publicly(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """A recycled listing is hidden from other users."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.delete_product(seller, product.product_id)
    with pytest.raises(NotFoundError):
        ctx.products.get_detail(buyer, product.product_id)


def test_uncertified_buyer_cannot_publish(ctx: AppContext, buyer) -> None:
    """Publishing requires completed campus certification."""
    with pytest.raises(PermissionDeniedError, match="认证"):
        ctx.products.create_product(buyer, _payload())


def test_seller_cannot_edit_another_sellers_product(
    ctx: AppContext, seller, admin, user_factory
) -> None:
    """Ownership is checked in the service layer, not only in the GUI."""
    other_seller = user_factory(
        "13900000099", "卖家乙", UserRole.SELLER, certified=True
    )
    product = make_product(ctx, seller, admin=admin)
    with pytest.raises(PermissionDeniedError, match="自己"):
        ctx.products.update_product(other_seller, product.product_id, _payload())


def test_pending_product_cannot_be_edited(ctx: AppContext, seller) -> None:
    """A listing under review must be withdrawn before editing."""
    product = ctx.products.create_product(seller, _payload())
    with pytest.raises(ConflictError):
        ctx.products.update_product(seller, product.product_id, _payload(price=88))


def test_view_counter_deduplicates_same_viewer(
    ctx: AppContext, seller, admin, buyer, buyer2
) -> None:
    """Repeated views by one user inside the window count once."""
    product = make_product(ctx, seller, admin=admin)
    first = ctx.products.get_detail(buyer, product.product_id)
    assert first.view_count == 1
    second = ctx.products.get_detail(buyer, product.product_id)
    assert second.view_count == 1
    third = ctx.products.get_detail(buyer2, product.product_id)
    assert third.view_count == 2


def test_owner_view_is_not_counted(ctx: AppContext, seller, admin) -> None:
    """The seller's own visits do not inflate the view counter."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.get_detail(seller, product.product_id)
    assert get_product(ctx, product.product_id).view_count == 0


def test_favourite_toggle(ctx: AppContext, seller, admin, buyer) -> None:
    """Favourites can be added and removed idempotently."""
    product = make_product(ctx, seller, admin=admin)
    assert ctx.products.toggle_favorite(buyer, product.product_id) is True
    assert ctx.products.is_favorite(buyer, product.product_id)
    assert ctx.products.toggle_favorite(buyer, product.product_id) is False
    assert not ctx.products.is_favorite(buyer, product.product_id)
