"""Input validation and text sanitisation.

The validators form the first line of defence against malformed data.  They
raise :class:`ValidationError` with a concrete Chinese message instead of
returning boolean flags, which keeps the service layer readable.
"""

from __future__ import annotations

import re
from pathlib import Path

from campus_trade.config import (
    CAMPUS_INFO,
    CATEGORIES,
    CONDITIONS,
    MAX_DESCRIPTION_LENGTH,
    MAX_IMAGE_BYTES,
    MAX_IMAGES,
    MAX_PRICE,
    MAX_TITLE_LENGTH,
    MIN_TITLE_LENGTH,
    PHONE_PATTERN,
    VERIFICATION_CODE_LENGTH,
)
from campus_trade.domain.errors import ValidationError
from campus_trade.domain.models import ProductInput, SearchFilter

_PHONE_RE = re.compile(PHONE_PATTERN)
_CODE_RE = re.compile(rf"^\d{{{VERIFICATION_CODE_LENGTH}}}$")
_CONTACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    re.compile(r"(?i)(微信|wechat|vx|qq)\s*[:：]?\s*[a-z0-9_-]{5,}"),
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def normalise_phone(phone: str) -> str:
    """Normalise and validate a mainland China mobile number.

    Args:
        phone: Raw phone input which may contain spaces or dashes.

    Returns:
        The cleaned eleven digit phone number.

    Raises:
        ValidationError: If the number is empty or malformed.
    """
    cleaned = re.sub(r"[\s-]", "", phone or "")
    if not cleaned:
        raise ValidationError("请输入手机号")
    if not _PHONE_RE.fullmatch(cleaned):
        raise ValidationError("手机号格式不正确，请输入 11 位大陆手机号")
    return cleaned


def validate_verification_code(code: str) -> str:
    """Validate the format of a verification code.

    Args:
        code: Raw code typed by the user.

    Returns:
        The cleaned six digit code.

    Raises:
        ValidationError: If the code is not exactly six digits.
    """
    cleaned = (code or "").strip()
    if not _CODE_RE.fullmatch(cleaned):
        raise ValidationError("验证码应为 6 位数字")
    return cleaned


def validate_nickname(nickname: str) -> str:
    """Validate and clean a display name.

    Args:
        nickname: Raw nickname.

    Returns:
        A trimmed nickname between two and twenty characters.

    Raises:
        ValidationError: If the nickname is too short or too long.
    """
    cleaned = _CONTROL_CHARS_RE.sub("", (nickname or "").strip())
    if len(cleaned) < 2:
        raise ValidationError("昵称至少需要 2 个字符")
    if len(cleaned) > 20:
        raise ValidationError("昵称不能超过 20 个字符")
    return cleaned


def sanitise_text(value: str, *, max_length: int) -> str:
    """Strip control characters and trim a free-form text field.

    Args:
        value: Raw text.
        max_length: Maximum accepted length.

    Returns:
        Sanitised text.

    Raises:
        ValidationError: If the text exceeds ``max_length``.
    """
    cleaned = _CONTROL_CHARS_RE.sub("", (value or "").replace("\r\n", "\n")).strip()
    if len(cleaned) > max_length:
        raise ValidationError(f"内容过长，最多 {max_length} 个字符")
    return cleaned


def validate_price(price: float | str | None, *, field_name: str = "价格") -> float:
    """Validate a monetary amount.

    Args:
        price: Amount supplied by the user.
        field_name: Field name used in error messages.

    Returns:
        The price rounded to two decimals.

    Raises:
        ValidationError: If the amount is not a positive number within range.
    """
    try:
        value = float(price)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field_name}必须是数字") from exc
    if value <= 0:
        raise ValidationError(f"{field_name}必须大于 0")
    if value > MAX_PRICE:
        raise ValidationError(f"{field_name}不能超过 {MAX_PRICE:.0f}")
    return round(value, 2)


def validate_images(images: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Validate product image paths.

    Images are stored as local paths.  Placeholder identifiers beginning with
    ``placeholder://`` are accepted so that demo data works without binary
    assets.  Real files must exist and respect the 5 MB limit assumed in
    REQ-022.

    Args:
        images: Image paths supplied by the seller.

    Returns:
        A de-duplicated tuple of image paths.

    Raises:
        ValidationError: If there are too many images or a file is invalid.
    """
    cleaned = tuple(item.strip() for item in images if item and item.strip())
    if len(cleaned) > MAX_IMAGES:
        raise ValidationError(f"最多上传 {MAX_IMAGES} 张图片")
    if len(set(cleaned)) != len(cleaned):
        raise ValidationError("存在重复的图片")
    for item in cleaned:
        if item.startswith("placeholder://"):
            continue
        path = Path(item)
        if not path.is_file():
            raise ValidationError(f"图片不存在：{path.name}")
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise ValidationError(f"图片「{path.name}」超过 5MB 限制")
    return cleaned


def validate_product_input(payload: ProductInput) -> ProductInput:
    """Validate every field of a product form.

    Args:
        payload: Raw product content.

    Returns:
        A normalised copy that is safe to persist.

    Raises:
        ValidationError: On the first violated rule.
    """
    title = sanitise_text(payload.title, max_length=MAX_TITLE_LENGTH)
    if len(title) < MIN_TITLE_LENGTH:
        raise ValidationError(f"标题至少需要 {MIN_TITLE_LENGTH} 个字符")
    price = validate_price(payload.price)
    original_price: float | None = None
    if payload.original_price not in (None, "", 0):
        original_price = validate_price(payload.original_price, field_name="原价")
        if original_price < price:
            raise ValidationError("原价不能低于现价")
    description = sanitise_text(payload.description, max_length=MAX_DESCRIPTION_LENGTH)
    if len(description) < 5:
        raise ValidationError("商品描述至少需要 5 个字符")
    if payload.category not in CATEGORIES:
        raise ValidationError("请选择有效的商品分类")
    if payload.condition not in CONDITIONS:
        raise ValidationError("请选择有效的商品成色")
    if payload.campus not in CAMPUS_INFO:
        raise ValidationError("请选择有效的校区")
    trade_location = sanitise_text(payload.trade_location, max_length=60)
    if len(trade_location) < 2:
        raise ValidationError("请填写校内大致交易地点")
    images = validate_images(payload.images)
    if not images:
        raise ValidationError("请至少上传 1 张商品图片")
    return ProductInput(
        title=title,
        price=price,
        description=description,
        category=payload.category,
        condition=payload.condition,
        campus=payload.campus,
        trade_location=trade_location,
        images=images,
        original_price=original_price,
    )


def validate_search_filter(criteria: SearchFilter) -> SearchFilter:
    """Validate a combined search request.

    Args:
        criteria: Raw filter object.

    Returns:
        A normalised filter.

    Raises:
        ValidationError: If the price range is inverted or negative.
    """
    normalised = criteria.normalised()
    for label, value in (
        ("最低价", normalised.min_price),
        ("最高价", normalised.max_price),
    ):
        if value is not None and value < 0:
            raise ValidationError(f"{label}不能为负数")
    if (
        normalised.min_price is not None
        and normalised.max_price is not None
        and normalised.min_price > normalised.max_price
    ):
        raise ValidationError("最低价不能高于最高价")
    if normalised.category and normalised.category not in CATEGORIES:
        raise ValidationError("分类筛选值无效")
    if normalised.condition and normalised.condition not in CONDITIONS:
        raise ValidationError("成色筛选值无效")
    if normalised.campus and normalised.campus not in CAMPUS_INFO:
        raise ValidationError("校区筛选值无效")
    return normalised


def contains_contact_info(text: str) -> bool:
    """Detect obvious phone / WeChat / QQ contact strings.

    Args:
        text: Text to inspect.

    Returns:
        True when a contact pattern is found.
    """
    return any(pattern.search(text or "") for pattern in _CONTACT_PATTERNS)


def mask_contact_info(text: str) -> str:
    """Mask contact details before rendering user generated content.

    Args:
        text: Raw text.

    Returns:
        Text with phone numbers and social handles partially hidden.
    """
    masked = text
    masked = _CONTACT_PATTERNS[0].sub(
        lambda match: f"{match.group(0)[:3]}****{match.group(0)[-4:]}", masked
    )
    masked = _CONTACT_PATTERNS[1].sub(lambda match: f"{match.group(1)}：已隐藏", masked)
    return masked
