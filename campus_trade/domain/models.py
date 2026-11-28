"""Immutable-ish domain objects exchanged between services and the GUI.

The objects are lightweight dataclasses.  They are deliberately free of any
SQLite or Tkinter details so that business rules can be unit tested in
isolation from both the database and the presentation layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Generic, TypeVar

from campus_trade.domain.enums import (
    ConversationStatus,
    NotificationType,
    ProductStatus,
    ReportStatus,
    ReportTargetType,
    ReservationStatus,
    SortOrder,
    UserRole,
    UserStatus,
)
from campus_trade.domain.labels import product_status_label

T = TypeVar("T")


@dataclass(slots=True)
class User:
    """A registered account."""

    user_id: str
    phone: str
    nickname: str
    role: UserRole
    campus: str | None
    school: str | None
    is_certified: bool
    status: UserStatus
    created_at: datetime
    last_login_at: datetime | None = None

    @property
    def is_admin(self) -> bool:
        """Whether the account holds administrator rights."""
        return self.role is UserRole.ADMIN

    @property
    def is_seller(self) -> bool:
        """Whether the account may publish products."""
        return self.is_certified and self.status is UserStatus.ACTIVE

    @property
    def masked_phone(self) -> str:
        """Return the phone number with the middle four digits hidden."""
        if len(self.phone) != 11:
            return self.phone
        return f"{self.phone[:3]}****{self.phone[7:]}"


@dataclass(slots=True)
class Product:
    """A second-hand item listed on the platform."""

    product_id: str
    seller_id: str
    title: str
    price: float
    original_price: float | None
    description: str
    category: str
    condition: str
    campus: str
    school: str
    trade_location: str
    images: tuple[str, ...]
    status: ProductStatus
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None = None
    reject_reason: str | None = None
    violation_reason: str | None = None
    view_count: int = 0
    favorite_count: int = 0
    seller_nickname: str = ""
    seller_certified: bool = False
    pending_revision: "ProductRevision | None" = None

    @property
    def cover_image(self) -> str | None:
        """Return the first image path, if any."""
        return self.images[0] if self.images else None

    @property
    def is_publicly_visible(self) -> bool:
        """Whether anonymous visitors may see the product."""
        return self.status in {
            ProductStatus.PUBLISHED,
            ProductStatus.RESERVED,
        }

    @property
    def can_start_conversation(self) -> bool:
        """Whether a new buyer conversation is allowed (REQ-013)."""
        return self.status in {ProductStatus.PUBLISHED, ProductStatus.RESERVED}

    @property
    def has_pending_revision(self) -> bool:
        """Whether an edit of a published product waits for review."""
        return self.pending_revision is not None

    @property
    def display_status_label(self) -> str:
        """Status label that also accounts for pending edit revisions.

        Returns:
            ``修改待审核`` when a published product has an unapproved edit,
            otherwise the normal status label.
        """
        if self.pending_revision is not None:
            return "修改待审核"
        return product_status_label(self.status)


@dataclass(slots=True)
class ProductRevision:
    """Pending edit of a published product (REQ-005).

    Published content stays live while the seller's changes wait for review.
    On approval the revision is copied onto the product row; on rejection it
    is discarded and the seller is notified with the reason.
    """

    revision_id: str
    product_id: str
    title: str
    price: float
    original_price: float | None
    description: str
    category: str
    condition: str
    campus: str
    school: str
    trade_location: str
    images: tuple[str, ...]
    submitted_at: datetime

    def to_input(self) -> ProductInput:
        """Convert the revision back into an editable form payload."""
        return ProductInput(
            title=self.title,
            price=self.price,
            description=self.description,
            category=self.category,
            condition=self.condition,
            campus=self.campus,
            trade_location=self.trade_location,
            images=self.images,
            original_price=self.original_price,
        )


@dataclass(slots=True)
class ProductInput:
    """User supplied content for creating or editing a product."""

    title: str
    price: float
    description: str
    category: str
    condition: str
    campus: str
    trade_location: str
    images: tuple[str, ...] = ()
    original_price: float | None = None

    def to_snapshot(self) -> dict[str, Any]:
        """Serialise the content fields for the pending-review snapshot."""
        return {
            "title": self.title,
            "price": self.price,
            "original_price": self.original_price,
            "description": self.description,
            "category": self.category,
            "condition": self.condition,
            "campus": self.campus,
            "trade_location": self.trade_location,
            "images": list(self.images),
        }


@dataclass(slots=True)
class SearchFilter:
    """Combined search criteria (REQ-008)."""

    keyword: str = ""
    category: str | None = None
    condition: str | None = None
    campus: str | None = None
    school: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    sort: SortOrder = SortOrder.NEWEST
    page: int = 1
    page_size: int = 8
    viewer_campus: str | None = None

    def normalised(self) -> "SearchFilter":
        """Return a copy with whitespace stripped and paging clamped."""
        return replace(
            self,
            keyword=self.keyword.strip(),
            page=max(1, self.page),
            page_size=max(1, min(self.page_size, 50)),
        )


@dataclass(slots=True)
class PagedResult(Generic[T]):
    """A single page of query results plus pagination metadata."""

    items: list[T]
    total: int
    page: int
    page_size: int

    @property
    def pages(self) -> int:
        """Total number of pages (at least one)."""
        if self.page_size <= 0:
            return 1
        return max(1, (self.total + self.page_size - 1) // self.page_size)

    @property
    def has_previous(self) -> bool:
        """Whether a previous page exists."""
        return self.page > 1

    @property
    def has_next(self) -> bool:
        """Whether a next page exists."""
        return self.page < self.pages


@dataclass(slots=True)
class Reservation:
    """A buyer's request to purchase a published product."""

    reservation_id: str
    product_id: str
    buyer_id: str
    status: ReservationStatus
    created_at: datetime
    updated_at: datetime
    note: str = ""
    buyer_nickname: str = ""
    buyer_certified: bool = False
    product_title: str = ""
    product_price: float = 0.0
    product_status: ProductStatus = ProductStatus.PUBLISHED


@dataclass(slots=True)
class Notification:
    """A non-deletable in-site notification (REQ-012)."""

    notification_id: str
    user_id: str
    kind: NotificationType
    title: str
    content: str
    created_at: datetime
    related_product_id: str | None = None
    related_conversation_id: str | None = None
    is_read: bool = False
    is_important: bool = False


@dataclass(slots=True)
class Conversation:
    """A buyer-seller chat thread bound to one product."""

    conversation_id: str
    product_id: str
    buyer_id: str
    seller_id: str
    status: ConversationStatus
    created_at: datetime
    updated_at: datetime
    product_title: str = ""
    product_status: ProductStatus = ProductStatus.PUBLISHED
    buyer_nickname: str = ""
    seller_nickname: str = ""
    last_message: str = ""
    unread_count: int = 0


@dataclass(slots=True)
class ChatMessage:
    """A single text message inside a conversation."""

    message_id: str
    conversation_id: str
    sender_id: str
    content: str
    created_at: datetime
    is_reported: bool = False
    sender_nickname: str = ""


@dataclass(slots=True)
class Report:
    """A user report against a product, message or user."""
    report_id: str
    reporter_id: str
    target_type: ReportTargetType
    target_id: str
    reason: str
    status: ReportStatus
    created_at: datetime
    reporter_nickname: str = ""
    handled_by: str | None = None
    resolution: str | None = None
    handled_at: datetime | None = None
    target_summary: str = ""
    product_id: str | None = None


@dataclass(slots=True)
class ReportedChatContext:
    """Private chat context shown to an administrator after a report.

    Accessing this object always writes a ``view_private_chat`` audit record
    (REQ-013/REQ-017).
    """

    report: Report
    message: ChatMessage
    conversation: Conversation
    product: Product
    messages: list[ChatMessage] = field(default_factory=list)


@dataclass(slots=True)
class AuditLog:
    """An append-only record of a sensitive operation (REQ-017)."""

    log_id: str
    operator_id: str
    action: str
    target_type: str
    target_id: str
    result: str
    created_at: datetime
    operator_nickname: str = ""
    before_state: str | None = None
    after_state: str | None = None
    reason: str | None = None
    ip_address: str = "127.0.0.1"


@dataclass(slots=True)
class TradeConfirmation:
    """One side's confirmation that an offline trade completed."""

    product_id: str
    user_id: str
    role: str
    confirmed_at: datetime
    nickname: str = ""


@dataclass(slots=True)
class TradeStatus:
    """Aggregated trade state shown on the product/trade screen."""

    product_id: str
    product_status: ProductStatus
    buyer_id: str | None
    seller_id: str
    confirmations: list[TradeConfirmation] = field(default_factory=list)

    @property
    def both_confirmed(self) -> bool:
        """Whether buyer and seller both confirmed."""
        return {item.role for item in self.confirmations} >= {"buyer", "seller"}

    @property
    def can_confirm(self) -> bool:
        """Whether another confirmation can be submitted."""
        return (
            self.product_status is ProductStatus.RESERVED
            and not self.both_confirmed
        )


@dataclass(slots=True)
class TradeConfirmResult:
    """Outcome of a buyer/seller trade confirmation."""

    completed: bool
    message: str


@dataclass(slots=True)
class CodeTicket:
    """Result of requesting a phone verification code."""

    phone: str
    expires_at: datetime
    debug_code: str | None = None
    ttl_seconds: int = 300


@dataclass(slots=True)
class StatItem:
    """A clickable dashboard number (REQ-014)."""

    key: str
    label: str
    value: int
    detail_kind: str
    description: str = ""


@dataclass(slots=True)
class ProductStats:
    """Aggregated counters for one seller."""

    total_views: int = 0
    total_favorites: int = 0
    total_reservations: int = 0
    status_counts: dict[str, int] = field(default_factory=dict)
    items: list[StatItem] = field(default_factory=list)


@dataclass(slots=True)
class BuyerStats:
    """Aggregated counters for one buyer."""

    pending_reservations: int = 0
    confirmed_reservations: int = 0
    pending_trades: int = 0
    items: list[StatItem] = field(default_factory=list)


@dataclass(slots=True)
class AdminStats:
    """Aggregated counters for the administrator dashboard."""

    pending_products: int = 0
    pending_reports: int = 0
    violated_products: int = 0
    today_new_users: int = 0
    today_new_products: int = 0
    items: list[StatItem] = field(default_factory=list)
