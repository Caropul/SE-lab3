"""Product publishing, editing, moderation and favourites (REQ-004..007)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta

from campus_trade.config import CAMPUS_INFO, RECYCLE_RETENTION_DAYS, AppConfig
from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.social_repository import FavoriteRepository
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import (
    AuditAction,
    NotificationType,
    ProductStatus,
    UserRole,
    ViolationLevel,
)
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.domain.models import (
    Product,
    ProductInput,
    ProductRevision,
    User,
)
from campus_trade.domain.state_machine import ensure_transition
from campus_trade.domain.validators import validate_product_input
from campus_trade.services.access import (
    refresh_actor,
    require_admin,
    require_seller_permission,
)
from campus_trade.services.audit_service import AuditService
from campus_trade.services.notification_service import NotificationService
from campus_trade.utils import new_id, utcnow


class ProductService:
    """Use cases for creating, editing and moderating listings."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        products: ProductRepository,
        users: UserRepository,
        favorites: FavoriteRepository,
        audit: AuditService,
        notifications: NotificationService,
    ) -> None:
        """Wire the product service."""
        self._db = db
        self._config = config
        self._products = products
        self._users = users
        self._favorites = favorites
        self._audit = audit
        self._notifications = notifications

    # ------------------------------------------------------------------ read
    def get_detail(
        self,
        actor: User | None,
        product_id: str,
        *,
        viewer_key: str = "anonymous",
    ) -> Product:
        """Load a product according to the viewer's visibility rights.

        Args:
            actor: Logged-in user or ``None`` for a guest.
            product_id: Product identifier.
            viewer_key: Stable key used to de-duplicate view counts.

        Returns:
            The product, with a freshly counted view when applicable.

        Raises:
            NotFoundError: If the product does not exist or is hidden.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            viewer = (
                refresh_actor(connection, self._users, actor) if actor is not None else None
            )
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在或已被删除")
            is_owner = viewer is not None and viewer.user_id == product.seller_id
            is_admin = viewer is not None and viewer.role is UserRole.ADMIN
            self._ensure_visible(product, is_owner=is_owner, is_admin=is_admin)
            if (
                product.status in {ProductStatus.PUBLISHED, ProductStatus.RESERVED}
                and not is_owner
                and not is_admin
            ):
                counted = self._products.add_view_if_fresh(
                    connection,
                    product_id,
                    viewer.user_id if viewer else f"guest:{viewer_key}",
                    now,
                    self._config.view_dedupe_seconds,
                )
                if counted:
                    product = replace(product, view_count=product.view_count + 1)
            return product

    def get_for_owner(self, actor: User, product_id: str) -> Product:
        """Load one of the seller's products, including recycled items.

        Args:
            actor: Logged-in seller.
            product_id: Product identifier.

        Returns:
            The owned product.

        Raises:
            NotFoundError: If the product does not exist.
            PermissionDeniedError: If the actor is not the owner.
        """
        with self._db.reader() as connection:
            product = self._products.get(connection, product_id)
        if product is None:
            raise NotFoundError("商品不存在")
        if product.seller_id != actor.user_id and actor.role is not UserRole.ADMIN:
            raise PermissionDeniedError("你没有权限查看该商品")
        return product

    def list_my_products(
        self,
        actor: User,
        statuses: tuple[ProductStatus, ...] | None = None,
    ) -> list[Product]:
        """Return the caller's products.

        Args:
            actor: Logged-in seller.
            statuses: Optional status filter.

        Returns:
            Products ordered by most recent update.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            return self._products.list_by_seller(
                connection, current.user_id, statuses
            )

    def list_favorites(self, actor: User) -> list[Product]:
        """Return products favourited by the caller."""
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            return self._favorites.list_for_user(connection, current.user_id)

    def is_favorite(self, actor: User, product_id: str) -> bool:
        """Whether the caller favourited a product."""
        with self._db.reader() as connection:
            return self._favorites.exists(connection, actor.user_id, product_id)

    # ----------------------------------------------------------------- write
    def create_product(
        self,
        actor: User,
        payload: ProductInput,
        *,
        submit: bool = True,
    ) -> Product:
        """Create a draft or directly submit a new listing.

        Args:
            actor: Logged-in seller.
            payload: Raw form content.
            submit: When true the listing immediately enters the review queue.

        Returns:
            The persisted product.

        Raises:
            PermissionDeniedError: If the seller is not certified.
            ValidationError: If any field is invalid.
        """
        cleaned = validate_product_input(payload)
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_seller_permission(current)
            school = str(CAMPUS_INFO[cleaned.campus]["school"])
            product = Product(
                product_id=new_id("prd"),
                seller_id=current.user_id,
                title=cleaned.title,
                price=cleaned.price,
                original_price=cleaned.original_price,
                description=cleaned.description,
                category=cleaned.category,
                condition=cleaned.condition,
                campus=cleaned.campus,
                school=school,
                trade_location=cleaned.trade_location,
                images=cleaned.images,
                status=ProductStatus.PENDING if submit else ProductStatus.DRAFT,
                created_at=now,
                updated_at=now,
                published_at=None,
                seller_nickname=current.nickname,
                seller_certified=current.is_certified,
            )
            self._products.insert(connection, product)
            if submit:
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_SUBMIT,
                    target_type="product",
                    target_id=product.product_id,
                    before_state="draft",
                    after_state="pending",
                    reason="新商品提交审核",
                )
                self._notify_review_pending(connection, product)
            return product

    def update_product(
        self, actor: User, product_id: str, payload: ProductInput
    ) -> Product:
        """Edit a product.

        Drafts and offline items are edited in place.  A published item keeps
        its live content and receives a pending revision so that buyers never
        see unreviewed changes (REQ-005).

        Args:
            actor: Selling user.
            product_id: Product to edit.
            payload: New content.

        Returns:
            The refreshed product.

        Raises:
            ValidationError: If the content is invalid.
            ConflictError: If the current status cannot be edited.
        """
        cleaned = validate_product_input(payload)
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status in {
                ProductStatus.DRAFT,
                ProductStatus.OFFLINE,
                ProductStatus.VIOLATED,
            }:
                self._products.update_content(connection, product_id, cleaned, now)
                if product.status is ProductStatus.VIOLATED:
                    ensure_transition(product.status, ProductStatus.DRAFT)
                    self._products.update_fields(
                        connection,
                        product_id,
                        expected_status=ProductStatus.VIOLATED,
                        status=ProductStatus.DRAFT.value,
                    )
            elif product.status is ProductStatus.PUBLISHED:
                revision = ProductRevision(
                    revision_id=new_id("rev"),
                    product_id=product_id,
                    title=cleaned.title,
                    price=cleaned.price,
                    original_price=cleaned.original_price,
                    description=cleaned.description,
                    category=cleaned.category,
                    condition=cleaned.condition,
                    campus=cleaned.campus,
                    school=str(CAMPUS_INFO[cleaned.campus]["school"]),
                    trade_location=cleaned.trade_location,
                    images=cleaned.images,
                    submitted_at=now,
                )
                self._products.save_revision(connection, revision)
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_SUBMIT,
                    target_type="product",
                    target_id=product_id,
                    before_state="published",
                    after_state="published+revision",
                    reason="已发布商品修改，等待重新审核",
                )
                self._notify_review_pending(connection, product)
            else:
                raise ConflictError("当前状态的商品不可编辑，请先撤回或处理预约")
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def submit_for_review(self, actor: User, product_id: str) -> Product:
        """Move a draft or offline product into the review queue.

        Args:
            actor: Owner of the product.
            product_id: Product identifier.

        Returns:
            The updated product.

        Raises:
            ConflictError: If the product is already pending or not submittable.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status is ProductStatus.PENDING:
                raise ConflictError("商品已在审核中，请耐心等待")
            if product.status not in {ProductStatus.DRAFT, ProductStatus.OFFLINE}:
                raise ConflictError("当前状态不可提交审核")
            ensure_transition(product.status, ProductStatus.PENDING)
            updated = self._products.update_fields(
                connection,
                product_id,
                expected_status=product.status,
                status=ProductStatus.PENDING.value,
                reject_reason=None,
                violation_reason=None,
                updated_at=to_iso_value(now),
            )
            if not updated:
                raise ConflictError("商品状态已变化，请刷新后重试")
            self._audit.record(
                connection,
                current,
                AuditAction.PRODUCT_SUBMIT,
                target_type="product",
                target_id=product_id,
                before_state=product.status.value,
                after_state=ProductStatus.PENDING.value,
                reason="卖家提交审核",
            )
            self._notify_review_pending(connection, product)
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def withdraw(self, actor: User, product_id: str) -> Product:
        """Withdraw a pending product back to draft.

        Args:
            actor: Owner of the product.
            product_id: Product identifier.

        Returns:
            The updated product.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status is not ProductStatus.PENDING:
                raise ConflictError("只有待审核商品可以撤回")
            ensure_transition(product.status, ProductStatus.DRAFT)
            self._products.update_fields(
                connection,
                product_id,
                expected_status=ProductStatus.PENDING,
                status=ProductStatus.DRAFT.value,
                updated_at=to_iso_value(now),
            )
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def offline(self, actor: User, product_id: str) -> Product:
        """Take a published product off the shelf.

        Args:
            actor: Owner of the product.
            product_id: Product identifier.

        Returns:
            The updated product.

        Raises:
            ConflictError: If the product is reserved or not published.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status is not ProductStatus.PUBLISHED:
                raise ConflictError("只有已发布商品可以下架")
            ensure_transition(product.status, ProductStatus.OFFLINE)
            updated = self._products.update_fields(
                connection,
                product_id,
                expected_status=ProductStatus.PUBLISHED,
                status=ProductStatus.OFFLINE.value,
                updated_at=to_iso_value(now),
            )
            if not updated:
                raise ConflictError("商品状态已变化，请刷新后重试")
            self._audit.record(
                connection,
                current,
                AuditAction.PRODUCT_OFFLINE,
                target_type="product",
                target_id=product_id,
                before_state=ProductStatus.PUBLISHED.value,
                after_state=ProductStatus.OFFLINE.value,
                reason="卖家主动下架",
            )
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def delete_product(self, actor: User, product_id: str) -> None:
        """Move a product to the recycle bin.

        Args:
            actor: Owner of the product.
            product_id: Product identifier.

        Raises:
            ConflictError: If a reservation is still active.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status is ProductStatus.RESERVED:
                raise ConflictError("商品已被预订，请先取消预约后再删除")
            if product.status is ProductStatus.SOLD:
                raise ConflictError("已售出商品不可删除")
            if product.status is ProductStatus.DELETED:
                raise ConflictError("商品已在回收站中")
            ensure_transition(product.status, ProductStatus.DELETED)
            self._products.update_fields(
                connection,
                product_id,
                expected_status=product.status,
                status=ProductStatus.DELETED.value,
                deleted_at=to_iso_value(now),
                updated_at=to_iso_value(now),
            )
            self._audit.record(
                connection,
                current,
                AuditAction.PRODUCT_DELETE,
                target_type="product",
                target_id=product_id,
                before_state=product.status.value,
                after_state=ProductStatus.DELETED.value,
                reason="卖家删除商品到回收站",
            )

    def restore_product(self, actor: User, product_id: str) -> Product:
        """Restore a recycled product to draft.

        Args:
            actor: Owner of the product.
            product_id: Product identifier.

        Returns:
            The restored product.

        Raises:
            ValidationError: If the retention period has expired.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status is not ProductStatus.DELETED:
                raise ConflictError("只有回收站中的商品可以恢复")
            deleted_at = product.updated_at
            if deleted_at and now - deleted_at > timedelta(
                days=RECYCLE_RETENTION_DAYS
            ):
                raise ValidationError(
                    f"商品已超过 {RECYCLE_RETENTION_DAYS} 天回收站保留期，无法恢复"
                )
            ensure_transition(product.status, ProductStatus.DRAFT)
            self._products.update_fields(
                connection,
                product_id,
                expected_status=ProductStatus.DELETED,
                status=ProductStatus.DRAFT.value,
                deleted_at=None,
                updated_at=to_iso_value(now),
            )
            self._audit.record(
                connection,
                current,
                AuditAction.PRODUCT_RESTORE,
                target_type="product",
                target_id=product_id,
                before_state=ProductStatus.DELETED.value,
                after_state=ProductStatus.DRAFT.value,
                reason="卖家从回收站恢复",
            )
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def purge_product(self, actor: User, product_id: str) -> None:
        """Permanently delete a recycled product.

        Args:
            actor: Owner of the product.
            product_id: Product identifier.
        """
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._load_owned(connection, current, product_id)
            if product.status is not ProductStatus.DELETED:
                raise ConflictError("只能彻底删除回收站中的商品")
            self._audit.record(
                connection,
                current,
                AuditAction.PRODUCT_FORCE_DELETE,
                target_type="product",
                target_id=product_id,
                before_state=f"{product.status.value}:{product.title}",
                after_state="purged",
                reason="卖家彻底删除商品",
            )
            self._products.delete_permanently(connection, product_id)

    # ------------------------------------------------------------- favourites
    def toggle_favorite(self, actor: User, product_id: str) -> bool:
        """Add or remove a product from the caller's favourites.

        Args:
            actor: Logged-in user.
            product_id: Product identifier.

        Returns:
            True when the product is now favourited.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None or not product.is_publicly_visible:
                raise NotFoundError("商品不存在或已下架")
            if self._favorites.exists(connection, current.user_id, product_id):
                self._favorites.remove(connection, current.user_id, product_id)
                return False
            self._favorites.add(
                connection,
                user_id=current.user_id,
                product_id=product_id,
                moment=now,
            )
            return True

    # ---------------------------------------------------------------- admin
    def review_queue(self, actor: User) -> list[Product]:
        """Return new listings and pending edits awaiting review.

        Args:
            actor: Administrator.

        Returns:
            Products that need a moderation decision.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            return self._products.list_review_queue(connection)

    def admin_approve(self, actor: User, product_id: str) -> Product:
        """Approve a new listing or a pending edit.

        Args:
            actor: Administrator.
            product_id: Product identifier.

        Returns:
            The approved product.

        Raises:
            ConflictError: If nothing is pending for the product.
        """
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.pending_revision is not None:
                revision = product.pending_revision
                self._products.update_content(
                    connection, product_id, revision.to_input(), now
                )
                self._products.delete_revision(connection, product_id)
                self._notifications.notify(
                    connection,
                    recipient_id=product.seller_id,
                    kind=NotificationType.PRODUCT_APPROVED,
                    title="商品修改审核通过",
                    content=f"《{revision.title}》的修改已通过审核，新内容现已对外展示。",
                    event_key=f"revision-approve:{revision.revision_id}",
                    product_id=product_id,
                )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_APPROVE,
                    target_type="product",
                    target_id=product_id,
                    before_state="published+revision",
                    after_state="published",
                    reason="管理员通过商品修改",
                )
            elif product.status is ProductStatus.PENDING:
                ensure_transition(product.status, ProductStatus.PUBLISHED)
                updated = self._products.update_fields(
                    connection,
                    product_id,
                    expected_status=ProductStatus.PENDING,
                    status=ProductStatus.PUBLISHED.value,
                    published_at=to_iso_value(now),
                    updated_at=to_iso_value(now),
                    reject_reason=None,
                )
                if not updated:
                    raise ConflictError("商品状态已变化，请刷新后重试")
                self._notifications.notify(
                    connection,
                    recipient_id=product.seller_id,
                    kind=NotificationType.PRODUCT_APPROVED,
                    title="商品审核通过",
                    content=f"《{product.title}》已通过审核并发布。",
                    event_key=f"approve:{product_id}",
                    product_id=product_id,
                )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_APPROVE,
                    target_type="product",
                    target_id=product_id,
                    before_state=ProductStatus.PENDING.value,
                    after_state=ProductStatus.PUBLISHED.value,
                    reason="管理员审核通过",
                )
            else:
                raise ConflictError("该商品没有待审核内容")
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def admin_reject(self, actor: User, product_id: str, reason: str) -> Product:
        """Reject a new listing or a pending edit with a concrete reason.

        Args:
            actor: Administrator.
            product_id: Product identifier.
            reason: Explanation sent to the seller.

        Returns:
            The updated product.

        Raises:
            ValidationError: If no reason is provided.
        """
        cleaned_reason = (reason or "").strip()
        if len(cleaned_reason) < 4:
            raise ValidationError("请填写至少 4 个字的驳回原因")
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.pending_revision is not None:
                revision = product.pending_revision
                self._products.delete_revision(connection, product_id)
                self._notifications.notify(
                    connection,
                    recipient_id=product.seller_id,
                    kind=NotificationType.PRODUCT_REJECTED,
                    title="商品修改被驳回",
                    content=(
                        f"《{product.title}》的修改未通过审核：{cleaned_reason}。"
                        "原已发布内容保持不变。"
                    ),
                    event_key=f"revision-reject:{revision.revision_id}",
                    product_id=product_id,
                )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_REJECT,
                    target_type="product",
                    target_id=product_id,
                    before_state="published+revision",
                    after_state="published",
                    reason=cleaned_reason,
                )
            elif product.status is ProductStatus.PENDING:
                ensure_transition(product.status, ProductStatus.DRAFT)
                self._products.update_fields(
                    connection,
                    product_id,
                    expected_status=ProductStatus.PENDING,
                    status=ProductStatus.DRAFT.value,
                    reject_reason=cleaned_reason,
                    updated_at=to_iso_value(now),
                )
                self._notifications.notify(
                    connection,
                    recipient_id=product.seller_id,
                    kind=NotificationType.PRODUCT_REJECTED,
                    title="商品审核被驳回",
                    content=(
                        f"《{product.title}》未通过审核：{cleaned_reason}。"
                        "商品已退回草稿，修改后可重新提交。"
                    ),
                    event_key=f"reject:{product_id}:{to_iso_value(now)}",
                    product_id=product_id,
                    important=True,
                )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_REJECT,
                    target_type="product",
                    target_id=product_id,
                    before_state=ProductStatus.PENDING.value,
                    after_state=ProductStatus.DRAFT.value,
                    reason=cleaned_reason,
                )
            else:
                raise ConflictError("该商品没有待审核内容")
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    def admin_violate(
        self,
        actor: User,
        product_id: str,
        *,
        level: ViolationLevel,
        reason: str,
    ) -> None:
        """Apply a violation penalty (REQ-006).

        Minor violations move the product to ``violated`` and let the seller
        fix and resubmit.  Severe violations irreversibly delete the listing
        while keeping an audit trail and notifying the seller.

        Args:
            actor: Administrator.
            product_id: Product identifier.
            level: Violation severity.
            reason: Concrete reason sent to the seller and written to logs.

        Raises:
            ValidationError: If the reason is missing.
            ConflictError: If the product cannot receive this penalty.
        """
        cleaned_reason = (reason or "").strip()
        if len(cleaned_reason) < 4:
            raise ValidationError("请填写至少 4 个字的违规原因")
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.status is ProductStatus.DELETED:
                raise ConflictError("商品已删除")
            if level is ViolationLevel.MINOR:
                if product.status is not ProductStatus.PUBLISHED:
                    raise ConflictError("轻微违规处理仅适用于已发布商品")
                ensure_transition(product.status, ProductStatus.VIOLATED)
                self._products.update_fields(
                    connection,
                    product_id,
                    expected_status=ProductStatus.PUBLISHED,
                    status=ProductStatus.VIOLATED.value,
                    violation_reason=cleaned_reason,
                    updated_at=to_iso_value(now),
                )
                self._notifications.notify(
                    connection,
                    recipient_id=product.seller_id,
                    kind=NotificationType.PRODUCT_VIOLATED,
                    title="商品违规下架",
                    content=(
                        f"《{product.title}》因「{cleaned_reason}」被下架。"
                        "请修改后从草稿重新提交审核。"
                    ),
                    event_key=f"violate-minor:{product_id}:{to_iso_value(now)}",
                    product_id=product_id,
                    important=True,
                )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.PRODUCT_VIOLATE,
                    target_type="product",
                    target_id=product_id,
                    before_state=ProductStatus.PUBLISHED.value,
                    after_state=ProductStatus.VIOLATED.value,
                    reason=cleaned_reason,
                )
                return
            self._notifications.notify(
                connection,
                recipient_id=product.seller_id,
                kind=NotificationType.PRODUCT_VIOLATED,
                title="商品被强制删除",
                content=(
                    f"《{product.title}》因严重违规「{cleaned_reason}」被永久删除，"
                    "不可恢复。如有疑问请联系管理员。"
                ),
                event_key=f"violate-severe:{product_id}",
                product_id=product_id,
                important=True,
            )
            self._audit.record(
                connection,
                current,
                AuditAction.PRODUCT_FORCE_DELETE,
                target_type="product",
                target_id=product_id,
                before_state=f"{product.status.value}:{product.title}",
                after_state="deleted(irreversible)",
                reason=cleaned_reason,
            )
            self._products.delete_permanently(connection, product_id)

    def admin_list_products(
        self,
        actor: User,
        *,
        keyword: str = "",
        status: str | None = None,
    ) -> list[Product]:
        """Search the product catalogue for moderation.

        Args:
            actor: Administrator.
            keyword: Title or identifier substring.
            status: Optional status filter.

        Returns:
            Matching products.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            return self._products.search_admin(
                connection, keyword=keyword, status=status
            )

    # --------------------------------------------------------------- helpers
    def _ensure_visible(
        self, product: Product, *, is_owner: bool, is_admin: bool
    ) -> None:
        """Raise the appropriate error when a viewer may not see a product."""
        if product.status is ProductStatus.DELETED:
            raise NotFoundError("商品不存在或已被删除")
        if is_owner or is_admin:
            return
        status = product.status
        if status is ProductStatus.OFFLINE:
            raise NotFoundError("该商品已下架，不再对外展示")
        if status is ProductStatus.VIOLATED:
            raise NotFoundError("该商品因违规已下架")
        if status in {
            ProductStatus.DRAFT,
            ProductStatus.PENDING,
            ProductStatus.DISPUTED,
        }:
            raise NotFoundError("商品尚未发布")

    def _load_owned(
        self, connection: sqlite3.Connection, actor: User, product_id: str
    ) -> Product:
        """Load a product and strictly verify ownership."""
        product = self._products.get(connection, product_id)
        if product is None:
            raise NotFoundError("商品不存在")
        if product.seller_id != actor.user_id:
            raise PermissionDeniedError("只能操作自己发布的商品")
        return product

    def _notify_review_pending(
        self, connection: sqlite3.Connection, product: Product
    ) -> None:
        """Tell administrators that new content is waiting for review."""
        self._notifications.notify_admins(
            connection,
            kind=NotificationType.ADMIN_NOTICE,
            title="有商品待审核",
            content=f"《{product.title}》等待审核，请前往工作台处理。",
            event_key=f"review-queue:{product.product_id}",
            product_id=product.product_id,
            important=False,
        )


def to_iso_value(moment: datetime) -> str:
    """Format a datetime for direct inclusion in an ``update_fields`` call.

    Args:
        moment: Datetime to format.

    Returns:
        ISO-8601 text.
    """
    return moment.isoformat()
