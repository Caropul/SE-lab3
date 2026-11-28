"""Role-scoped dashboard statistics tests (REQ-014)."""

from __future__ import annotations

import pytest

from campus_trade.domain.errors import PermissionDeniedError
from campus_trade.services.context import AppContext
from tests.helpers import make_product, make_reserved


def _item_map(stats) -> dict[str, int]:
    """Convert stat items into a key -> value mapping."""
    return {item.key: item.value for item in stats.items}


def test_seller_dashboard_counts_own_products(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Seller counters reflect only that seller's catalogue."""
    product = make_product(ctx, seller, admin=admin)
    ctx.products.get_detail(buyer, product.product_id)
    make_reserved(ctx, seller, buyer, admin=admin)
    make_product(ctx, seller, submit=True, approve=False)
    stats = ctx.stats.seller_stats(seller)
    values = _item_map(stats)
    assert values["views"] == 1
    assert values["on_sale"] == 2
    assert values["pending"] == 1
    assert values["rejected"] == 0
    assert all(item.detail_kind.startswith("seller_") for item in stats.items)


def test_buyer_dashboard_counts_reservations(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Buyer counters separate pending, confirmed and pending trades."""
    product = make_product(ctx, seller, admin=admin)
    ctx.reservations.reserve(buyer, product.product_id)
    make_reserved(ctx, seller, buyer, admin=admin)
    stats = ctx.stats.buyer_stats(buyer)
    values = _item_map(stats)
    assert values["pending"] == 1
    assert values["confirmed"] == 1
    assert values["trades"] == 1
    assert all(item.detail_kind.startswith("buyer_") for item in stats.items)


def test_admin_dashboard_counts_platform_queue(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Admin counters include review queue, reports and today's growth."""
    make_product(ctx, seller, submit=True, approve=False)
    published = make_product(ctx, seller, admin=admin)
    ctx.reports.report_product(buyer, published.product_id, "描述与实物不符")
    stats = ctx.stats.admin_stats(admin)
    values = _item_map(stats)
    assert values["pending_reviews"] == 1
    assert values["reports"] == 1
    assert values["new_users"] >= 3
    assert values["new_products"] >= 2
    assert all(item.detail_kind.startswith("admin_") for item in stats.items)


def test_buyer_cannot_open_seller_dashboard(ctx: AppContext, buyer) -> None:
    """A plain buyer has no seller statistics."""
    with pytest.raises(PermissionDeniedError):
        ctx.stats.seller_stats(buyer)


def test_non_admin_cannot_open_admin_dashboard(ctx: AppContext, seller) -> None:
    """Only administrators see platform-wide counters."""
    with pytest.raises(PermissionDeniedError):
        ctx.stats.admin_stats(seller)
