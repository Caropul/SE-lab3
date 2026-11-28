"""Tests for pure domain rules: state machine, validators and labels."""

from __future__ import annotations

import pytest

from campus_trade.domain.enums import ProductStatus, UserRole
from campus_trade.domain.errors import IllegalStateTransitionError, ValidationError
from campus_trade.domain.labels import product_status_label, role_label
from campus_trade.domain.models import PagedResult, ProductInput, SearchFilter
from campus_trade.domain.state_machine import (
    ALLOWED_TRANSITIONS,
    can_transition,
    ensure_transition,
    transition_path,
)
from campus_trade.domain.validators import (
    contains_contact_info,
    mask_contact_info,
    normalise_phone,
    validate_images,
    validate_price,
    validate_product_input,
    validate_search_filter,
    validate_verification_code,
)


def test_legal_transitions_are_accepted() -> None:
    """Every edge declared in the state diagram must pass validation."""
    for source, targets in ALLOWED_TRANSITIONS.items():
        for target in targets:
            assert can_transition(source, target)
            ensure_transition(source, target)


def test_illegal_transition_reports_current_and_target() -> None:
    """A sold product cannot be republished by a seller action."""
    assert not can_transition(ProductStatus.SOLD, ProductStatus.PENDING)
    with pytest.raises(IllegalStateTransitionError) as excinfo:
        ensure_transition(ProductStatus.SOLD, ProductStatus.PENDING)
    assert "已售出" in str(excinfo.value)
    assert "待审核" in str(excinfo.value)


def test_shortest_lifecycle_path_exists() -> None:
    """Draft -> pending -> published -> reserved -> sold is reachable."""
    path = transition_path(ProductStatus.DRAFT, ProductStatus.SOLD)
    assert path is not None
    assert path[0] is ProductStatus.DRAFT
    assert path[-1] is ProductStatus.SOLD
    assert ProductStatus.PENDING in path


def test_phone_normalisation_accepts_spaces_and_dashes() -> None:
    """Common copy-paste formats are normalised."""
    assert normalise_phone(" 138-0000-0001 ") == "13800000001"


@pytest.mark.parametrize("phone", ["", "12345", "23800000001", "1380000000a"])
def test_invalid_phone_is_rejected(phone: str) -> None:
    """Malformed phone numbers raise a concrete validation error."""
    with pytest.raises(ValidationError):
        normalise_phone(phone)


def test_verification_code_requires_six_digits() -> None:
    """Login codes are exactly six digits."""
    assert validate_verification_code("012345") == "012345"
    with pytest.raises(ValidationError):
        validate_verification_code("1234")


@pytest.mark.parametrize("value", [0, -1, 1_000_000, "abc"])
def test_invalid_prices_are_rejected(value: object) -> None:
    """Prices must be positive numbers within the supported range."""
    with pytest.raises(ValidationError):
        validate_price(value)  # type: ignore[arg-type]


def test_image_validation_rejects_duplicates() -> None:
    """The same image may not be uploaded twice."""
    with pytest.raises(ValidationError):
        validate_images(["placeholder://a", "placeholder://a"])


def test_image_validation_rejects_missing_file() -> None:
    """A non-existent local image path is rejected."""
    with pytest.raises(ValidationError):
        validate_images([".tmp/definitely-missing-image.png"])


def test_product_input_requires_description_and_location() -> None:
    """Short descriptions and blank locations are rejected."""
    payload = ProductInput(
        title="测试商品",
        price=10,
        description="短",
        category="数码",
        condition="全新",
        campus="南京大学仙林校区",
        trade_location="",
        images=("placeholder://x",),
    )
    with pytest.raises(ValidationError):
        validate_product_input(payload)


def test_product_input_normalises_price() -> None:
    """Prices are rounded to two decimals."""
    payload = ProductInput(
        title="九成新台灯",
        price=12.345,
        description="功能完好，可在图书馆门口交易。",
        category="生活用品",
        condition="轻微使用痕迹",
        campus="南京大学仙林校区",
        trade_location="图书馆门口",
        images=("placeholder://lamp",),
    )
    cleaned = validate_product_input(payload)
    assert cleaned.price == 12.35


def test_search_filter_rejects_inverted_price_range() -> None:
    """A minimum above the maximum is a user error."""
    with pytest.raises(ValidationError):
        validate_search_filter(SearchFilter(min_price=100, max_price=10))


def test_contact_masking_hides_phone_numbers() -> None:
    """Contact details are masked before rendering user content."""
    text = "电话 13800000001 可以联系"
    assert contains_contact_info(text)
    masked = mask_contact_info(text)
    assert "13800000001" not in masked
    assert "138****0001" in masked


def test_labels_cover_chinese_presentation() -> None:
    """Status and role labels are user-facing Chinese."""
    assert product_status_label(ProductStatus.RESERVED) == "已预订"
    assert role_label(UserRole.SELLER) == "卖家"


def test_paged_result_metadata() -> None:
    """Pagination metadata is derived from total and page size."""
    result = PagedResult(items=[1, 2, 3], total=10, page=2, page_size=3)
    assert result.pages == 4
    assert result.has_previous
    assert result.has_next
