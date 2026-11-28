"""Combined search, sorting and pagination tests (REQ-008)."""

from __future__ import annotations

from campus_trade.domain.enums import ProductStatus, SortOrder
from campus_trade.domain.errors import ValidationError
from campus_trade.domain.models import SearchFilter
from campus_trade.services.context import AppContext
from tests.helpers import make_product


def _seed_catalogue(ctx: AppContext, seller, admin) -> dict[str, str]:
    """Create a small catalogue with varied filters."""
    keyboard = make_product(
        ctx,
        seller,
        admin=admin,
        title="九成新机械键盘",
        price=199,
        category="数码",
        condition="几乎全新",
        campus="南京大学仙林校区",
    )
    book = make_product(
        ctx,
        seller,
        admin=admin,
        title="考研数学复习全书",
        price=45,
        category="书籍",
        condition="轻微使用痕迹",
        campus="南京师范大学仙林校区",
        description="考研数学复习资料，九成新无笔记。",
    )
    lamp = make_product(
        ctx,
        seller,
        admin=admin,
        title="护眼台灯三档调光",
        price=30,
        category="生活用品",
        condition="全新",
        campus="南京大学鼓楼校区",
        description="三档调光护眼灯，宿舍书桌适用。",
    )
    pending = make_product(
        ctx,
        seller,
        admin=admin,
        title="尚未审核的蓝牙耳机",
        price=999,
        category="数码",
        submit=True,
        approve=False,
        description="蓝牙耳机全新未拆封。",
        original_price=None,
    )
    offline = make_product(
        ctx,
        seller,
        admin=admin,
        title="已下架的显示器",
        price=500,
        category="数码",
        description="显示器一台，已经下架。",
    )
    ctx.products.offline(seller, offline.product_id)
    return {
        "keyboard": keyboard.product_id,
        "book": book.product_id,
        "lamp": lamp.product_id,
        "pending": pending.product_id,
        "offline": offline.product_id,
    }


def test_keyword_matches_title_and_description(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Keywords search both title and description."""
    _seed_catalogue(ctx, seller, admin)
    result = ctx.search.search(buyer, SearchFilter(keyword="键盘"))
    assert result.total == 1
    assert "键盘" in result.items[0].title
    assert ctx.search.search(buyer, SearchFilter(keyword="不存在的商品")).total == 0


def test_category_price_and_campus_filters_combine(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Multiple filters are ANDed."""
    _seed_catalogue(ctx, seller, admin)
    criteria = SearchFilter(
        category="数码",
        min_price=100,
        max_price=300,
        campus="南京大学仙林校区",
    )
    result = ctx.search.search(buyer, criteria)
    assert result.total == 1
    assert result.items[0].title == "九成新机械键盘"


def test_hidden_statuses_never_appear(ctx: AppContext, seller, admin, buyer) -> None:
    """Draft, pending, offline and violated products are excluded."""
    ids = _seed_catalogue(ctx, seller, admin)
    assert ids["pending"] and ids["offline"]
    result = ctx.search.search(buyer, SearchFilter(page_size=50))
    titles = {item.title for item in result.items}
    assert "尚未审核的蓝牙耳机" not in titles
    assert "已下架的显示器" not in titles
    assert result.total == 3


def test_price_sorting(
    ctx: AppContext, seller, admin, buyer
) -> None:
    """Price ordering is applied in SQL."""
    _seed_catalogue(ctx, seller, admin)
    ascending = ctx.search.search(
        buyer, SearchFilter(sort=SortOrder.PRICE_ASC, page_size=10)
    )
    prices = [item.price for item in ascending.items]
    assert prices == sorted(prices)
    descending = ctx.search.search(
        buyer, SearchFilter(sort=SortOrder.PRICE_DESC, page_size=10)
    )
    prices_desc = [item.price for item in descending.items]
    assert prices_desc == sorted(prices_desc, reverse=True)


def test_distance_sorting(ctx: AppContext, seller, admin, buyer) -> None:
    """Distance ordering is based on the viewer's campus."""
    _seed_catalogue(ctx, seller, admin)
    result = ctx.search.search(
        buyer,
        SearchFilter(
            sort=SortOrder.DISTANCE,
            viewer_campus="南京大学仙林校区",
            page_size=10,
        ),
    )
    campuses = [item.campus for item in result.items]
    assert campuses[0] == "南京大学仙林校区"
    assert campuses[-1] == "南京大学鼓楼校区"


def test_pagination_metadata(ctx: AppContext, seller, admin, buyer) -> None:
    """Page size and page number produce consistent metadata."""
    _seed_catalogue(ctx, seller, admin)
    first = ctx.search.search(buyer, SearchFilter(page=1, page_size=2))
    assert first.total == 3
    assert first.pages == 2
    assert len(first.items) == 2
    assert first.has_next
    second = ctx.search.search(buyer, SearchFilter(page=2, page_size=2))
    assert len(second.items) == 1
    assert not second.has_next
    clamped = ctx.search.search(buyer, SearchFilter(page=99, page_size=2))
    assert clamped.page == 2


def test_invalid_price_range_is_rejected(ctx: AppContext, buyer) -> None:
    """The service rejects an inverted price range."""
    try:
        ctx.search.search(buyer, SearchFilter(min_price=10, max_price=1))
    except ValidationError as exc:
        assert "最低价" in str(exc)
    else:
        raise AssertionError("expected ValidationError")


def test_sold_product_is_excluded(ctx: AppContext, seller, admin, buyer) -> None:
    """Sold products are not part of the public catalogue."""
    product = make_product(ctx, seller, admin=admin, title="已售出的自行车")
    with ctx.db.transaction() as connection:
        ctx.products_repo.update_fields(
            connection,
            product.product_id,
            status=ProductStatus.SOLD.value,
        )
    assert ctx.search.search(buyer, SearchFilter(keyword="自行车")).total == 0
