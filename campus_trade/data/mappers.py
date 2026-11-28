"""Mapping helpers between SQLite rows and domain objects.

Repositories select explicit column lists; these functions own the (single)
place where database column names are translated into Python attributes.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from campus_trade.domain.enums import (
    ConversationStatus,
    NotificationType,
    ProductStatus,
    ReportStatus,
    ReportTargetType,
    ReservationStatus,
    UserRole,
    UserStatus,
)
from campus_trade.domain.models import (
    AuditLog,
    ChatMessage,
    Conversation,
    Notification,
    Product,
    ProductRevision,
    Report,
    Reservation,
    User,
)
from campus_trade.utils import from_iso


def _optional(row: sqlite3.Row, key: str, default: Any = None) -> Any:
    """Read an optional column from a row."""
    return row[key] if key in row.keys() else default


def row_to_user(row: sqlite3.Row) -> User:
    """Map a ``users`` row to a :class:`User`."""
    return User(
        user_id=row["user_id"],
        phone=row["phone"],
        nickname=row["nickname"],
        role=UserRole(row["role"]),
        campus=row["campus"],
        school=row["school"],
        is_certified=bool(row["is_certified"]),
        status=UserStatus(row["status"]),
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        last_login_at=from_iso(row["last_login_at"]),
    )


def row_to_product(row: sqlite3.Row) -> Product:
    """Map a joined ``products`` row to a :class:`Product`."""
    images = json.loads(row["images"] or "[]")
    return Product(
        product_id=row["product_id"],
        seller_id=row["seller_id"],
        title=row["title"],
        price=float(row["price"]),
        original_price=(
            float(row["original_price"]) if row["original_price"] is not None else None
        ),
        description=row["description"],
        category=row["category"],
        condition=row["item_condition"],
        campus=row["campus"],
        school=row["school"],
        trade_location=row["trade_location"],
        images=tuple(str(item) for item in images),
        status=ProductStatus(row["status"]),
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        updated_at=from_iso(row["updated_at"]) or from_iso("2000-01-01T00:00:00"),
        published_at=from_iso(row["published_at"]),
        reject_reason=row["reject_reason"],
        violation_reason=row["violation_reason"],
        view_count=int(row["view_count"]),
        favorite_count=int(_optional(row, "favorite_count", 0)),
        seller_nickname=str(_optional(row, "seller_nickname", "")),
        seller_certified=bool(_optional(row, "seller_certified", 0)),
    )


def row_to_revision(row: sqlite3.Row) -> ProductRevision:
    """Map a ``product_revisions`` row to a :class:`ProductRevision`."""
    images = json.loads(row["images"] or "[]")
    return ProductRevision(
        revision_id=row["revision_id"],
        product_id=row["product_id"],
        title=row["title"],
        price=float(row["price"]),
        original_price=(
            float(row["original_price"]) if row["original_price"] is not None else None
        ),
        description=row["description"],
        category=row["category"],
        condition=row["item_condition"],
        campus=row["campus"],
        school=row["school"],
        trade_location=row["trade_location"],
        images=tuple(str(item) for item in images),
        submitted_at=from_iso(row["submitted_at"]) or from_iso("2000-01-01T00:00:00"),
    )


def row_to_reservation(row: sqlite3.Row) -> Reservation:
    """Map a joined ``reservations`` row to a :class:`Reservation`."""
    return Reservation(
        reservation_id=row["reservation_id"],
        product_id=row["product_id"],
        buyer_id=row["buyer_id"],
        status=ReservationStatus(row["status"]),
        note=row["note"] or "",
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        updated_at=from_iso(row["updated_at"]) or from_iso("2000-01-01T00:00:00"),
        buyer_nickname=str(_optional(row, "buyer_nickname", "")),
        buyer_certified=bool(_optional(row, "buyer_certified", 0)),
        product_title=str(_optional(row, "product_title", "")),
        product_price=float(_optional(row, "product_price", 0.0) or 0.0),
        product_status=ProductStatus(
            str(_optional(row, "product_status", ProductStatus.PUBLISHED))
        ),
    )


def row_to_notification(row: sqlite3.Row) -> Notification:
    """Map a ``notifications`` row to a :class:`Notification`."""
    return Notification(
        notification_id=row["notification_id"],
        user_id=row["user_id"],
        kind=NotificationType(row["kind"]),
        title=row["title"],
        content=row["content"],
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        related_product_id=row["related_product_id"],
        related_conversation_id=row["related_conversation_id"],
        is_read=bool(row["is_read"]),
        is_important=bool(row["is_important"]),
    )


def row_to_conversation(row: sqlite3.Row) -> Conversation:
    """Map a joined ``conversations`` row to a :class:`Conversation`."""
    return Conversation(
        conversation_id=row["conversation_id"],
        product_id=row["product_id"],
        buyer_id=row["buyer_id"],
        seller_id=row["seller_id"],
        status=ConversationStatus(row["status"]),
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        updated_at=from_iso(row["updated_at"]) or from_iso("2000-01-01T00:00:00"),
        product_title=str(_optional(row, "product_title", "")),
        product_status=ProductStatus(
            str(_optional(row, "product_status", ProductStatus.PUBLISHED))
        ),
        buyer_nickname=str(_optional(row, "buyer_nickname", "")),
        seller_nickname=str(_optional(row, "seller_nickname", "")),
        last_message=str(_optional(row, "last_message", "") or ""),
        unread_count=int(_optional(row, "unread_count", 0) or 0),
    )


def row_to_message(row: sqlite3.Row) -> ChatMessage:
    """Map a joined ``messages`` row to a :class:`ChatMessage`."""
    return ChatMessage(
        message_id=row["message_id"],
        conversation_id=row["conversation_id"],
        sender_id=row["sender_id"],
        content=row["content"],
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        is_reported=bool(row["is_reported"]),
        sender_nickname=str(_optional(row, "sender_nickname", "")),
    )


def row_to_report(row: sqlite3.Row) -> Report:
    """Map a joined ``reports`` row to a :class:`Report`."""
    return Report(
        report_id=row["report_id"],
        reporter_id=row["reporter_id"],
        target_type=ReportTargetType(row["target_type"]),
        target_id=row["target_id"],
        reason=row["reason"],
        status=ReportStatus(row["status"]),
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        reporter_nickname=str(_optional(row, "reporter_nickname", "")),
        handled_by=row["handled_by"],
        resolution=row["resolution"],
        handled_at=from_iso(row["handled_at"]),
        target_summary=str(_optional(row, "target_summary", "") or ""),
        product_id=row["product_id"],
    )


def row_to_audit_log(row: sqlite3.Row) -> AuditLog:
    """Map a joined ``audit_logs`` row to an :class:`AuditLog`."""
    return AuditLog(
        log_id=row["log_id"],
        operator_id=row["operator_id"],
        action=row["action"],
        target_type=row["target_type"],
        target_id=row["target_id"],
        result=row["result"],
        created_at=from_iso(row["created_at"]) or from_iso("2000-01-01T00:00:00"),
        operator_nickname=str(_optional(row, "operator_nickname", "")),
        before_state=row["before_state"],
        after_state=row["after_state"],
        reason=row["reason"],
        ip_address=row["ip_address"],
    )
