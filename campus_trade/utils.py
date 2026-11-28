"""Small shared helpers used across layers.

Only stateless utility functions live here: identifiers, timestamps and paging
calculations.  Keeping them in one module avoids duplicated ad-hoc code.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Final

_ID_ALPHABET: Final[str] = "0123456789abcdef"


def new_id(prefix: str) -> str:
    """Generate a human readable unique identifier.

    Args:
        prefix: Short entity prefix such as ``usr`` or ``prd``.

    Returns:
        An identifier like ``prd_9f2c1a8b7d6e``.
    """
    token = uuid.uuid4().hex[:12]
    return f"{prefix}_{token}"


def utcnow() -> datetime:
    """Return the current local wall-clock time without timezone metadata.

    The desktop application is single-timezone, so naive local datetimes keep
    SQLite comparisons simple and readable.  Microsecond precision is retained
    because chat read markers and message timestamps can fall inside the same
    second.

    Returns:
        The current local datetime.
    """
    return datetime.now()


def to_iso(moment: datetime | None) -> str | None:
    """Serialise a datetime for SQLite storage.

    Args:
        moment: Datetime or ``None``.

    Returns:
        ISO-8601 text or ``None``.
    """
    return moment.isoformat() if moment else None


def from_iso(value: str | datetime | None) -> datetime | None:
    """Parse a datetime stored as ISO-8601 text.

    Args:
        value: ISO text, datetime, or ``None``.

    Returns:
        A datetime instance or ``None`` when parsing is impossible.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def start_of_today() -> datetime:
    """Return midnight of the current local day."""
    today = date.today()
    return datetime.combine(today, time.min)


def days_ago(days: int) -> datetime:
    """Return the current time shifted back by a number of days."""
    return utcnow() - timedelta(days=days)


def paginate(total: int, page: int, page_size: int) -> tuple[int, int]:
    """Clamp a page request and compute the SQL offset.

    Args:
        total: Total number of rows in the result set.
        page: Requested one-based page number.
        page_size: Requested page size.

    Returns:
        A ``(safe_page, offset)`` tuple.
    """
    safe_size = max(1, page_size)
    pages = max(1, (total + safe_size - 1) // safe_size)
    safe_page = min(max(1, page), pages)
    return safe_page, (safe_page - 1) * safe_size


def format_price(value: float) -> str:
    """Format a price for display, dropping needless decimals.

    Args:
        value: Monetary amount.

    Returns:
        A string such as ``189`` or ``12.5``.
    """
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def relative_time(moment: datetime | None, *, now: datetime | None = None) -> str:
    """Render a friendly relative timestamp in Chinese.

    Args:
        moment: Timestamp to describe.
        now: Optional reference time (useful for deterministic tests).

    Returns:
        A phrase such as ``3小时前`` or ``2天前``.
    """
    if moment is None:
        return "未知时间"
    reference = now or utcnow()
    delta = reference - moment
    seconds = int(delta.total_seconds())
    if seconds < 0:
        return "刚刚"
    if seconds < 60:
        return "刚刚"
    if seconds < 3600:
        return f"{seconds // 60}分钟前"
    if seconds < 86400:
        return f"{seconds // 3600}小时前"
    if seconds < 86400 * 30:
        return f"{seconds // 86400}天前"
    return moment.strftime("%Y-%m-%d")
