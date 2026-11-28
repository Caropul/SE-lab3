"""Domain enumerations shared by every layer of the application.

Enum values are stable ASCII codes persisted in SQLite, while the Chinese
labels live in :mod:`campus_trade.domain.labels` so that presentation concerns
never leak into the persistence layer.
"""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    """Roles supported by the platform."""

    BUYER = "buyer"
    SELLER = "seller"
    ADMIN = "admin"


class UserStatus(StrEnum):
    """Lifecycle states of a user account."""

    ACTIVE = "active"
    BANNED = "banned"


class ProductStatus(StrEnum):
    """States of the product finite-state machine (REQ-004)."""

    DRAFT = "draft"
    PENDING = "pending"
    PUBLISHED = "published"
    RESERVED = "reserved"
    OFFLINE = "offline"
    VIOLATED = "violated"
    SOLD = "sold"
    DISPUTED = "disputed"
    DELETED = "deleted"


class ReservationStatus(StrEnum):
    """States of a reservation request."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    COMPLETED = "completed"


class NotificationType(StrEnum):
    """Categories of in-site notifications (REQ-012)."""

    RESERVATION_CREATED = "reservation_created"
    RESERVATION_CONFIRMED = "reservation_confirmed"
    RESERVATION_REJECTED = "reservation_rejected"
    RESERVATION_CANCELLED = "reservation_cancelled"
    RESERVATION_REOPENED = "reservation_reopened"
    PRODUCT_APPROVED = "product_approved"
    PRODUCT_REJECTED = "product_rejected"
    PRODUCT_VIOLATED = "product_violated"
    PRODUCT_RESTORED = "product_restored"
    TRADE_CONFIRM = "trade_confirm"
    TRADE_COMPLETED = "trade_completed"
    TRADE_FROZEN = "trade_frozen"
    DISPUTE_RESOLVED = "dispute_resolved"
    ADMIN_NOTICE = "admin_notice"
    CERTIFICATION = "certification"
    REPORT_RESULT = "report_result"


class ConversationStatus(StrEnum):
    """Whether a conversation still accepts new messages."""

    OPEN = "open"
    READONLY = "readonly"


class ReportTargetType(StrEnum):
    """Objects that can be reported by a user."""

    PRODUCT = "product"
    MESSAGE = "message"
    USER = "user"


class ReportStatus(StrEnum):
    """Handling state of a report."""

    PENDING = "pending"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ViolationLevel(StrEnum):
    """Severity of a rule violation (REQ-006)."""

    MINOR = "minor"
    SEVERE = "severe"


class AuditAction(StrEnum):
    """Auditable operations (REQ-017)."""

    CERTIFY = "certify"
    ROLE_CHANGE = "role_change"
    PHONE_REBIND = "phone_rebind"
    PRODUCT_SUBMIT = "product_submit"
    PRODUCT_APPROVE = "product_approve"
    PRODUCT_REJECT = "product_reject"
    PRODUCT_OFFLINE = "product_offline"
    PRODUCT_DELETE = "product_delete"
    PRODUCT_VIOLATE = "product_violate"
    PRODUCT_FORCE_DELETE = "product_force_delete"
    PRODUCT_RESTORE = "product_restore"
    USER_BAN = "user_ban"
    USER_UNBAN = "user_unban"
    TRADE_CONFIRM = "trade_confirm"
    TRADE_FROZEN = "trade_frozen"
    DISPUTE_RESOLVE = "dispute_resolve"
    VIEW_PRIVATE_CHAT = "view_private_chat"
    HANDLE_REPORT = "handle_report"
    RESERVATION_CONFIRM = "reservation_confirm"


class SortOrder(StrEnum):
    """Supported search orderings."""

    NEWEST = "newest"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    DISTANCE = "distance"


class CodePurpose(StrEnum):
    """Purpose of a phone verification code."""

    LOGIN = "login"
    REBIND = "rebind"
