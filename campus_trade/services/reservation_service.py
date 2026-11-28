"""Reservation and offline-trade workflows (REQ-009..011, REQ-015).

The critical sections use ``BEGIN IMMEDIATE`` plus conditional ``UPDATE ...
WHERE status = ?`` statements.  Therefore, when several buyers try to confirm
the same item at the same time, exactly one transaction wins and every other
caller receives a clear "state changed" error instead of overwriting data.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from campus_trade.config import AppConfig
from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.reservation_repository import ReservationRepository
from campus_trade.data.trade_repository import TradeRepository
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import (
    AuditAction,
    NotificationType,
    ProductStatus,
    ReservationStatus,
    UserRole,
)
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.domain.models import (
    Product,
    Reservation,
    TradeConfirmResult,
    TradeStatus,
    User,
)
from campus_trade.domain.state_machine import ensure_transition
from campus_trade.services.access import refresh_actor, require_admin
from campus_trade.services.audit_service import AuditService
from campus_trade.services.notification_service import NotificationService
from campus_trade.utils import new_id, to_iso, utcnow


class ReservationService:
    """Buyer requests, seller confirmations and transaction completion."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        products: ProductRepository,
        reservations: ReservationRepository,
        trades: TradeRepository,
        users: UserRepository,
        audit: AuditService,
        notifications: NotificationService,
    ) -> None:
        """Wire the reservation service."""
        self._db = db
        self._config = config
        self._products = products
        self._reservations = reservations
        self._trades = trades
        self._users = users
        self._audit = audit
        self._notifications = notifications

    # ------------------------------------------------------------- buyer side
    def reserve(self, actor: User, product_id: str, note: str = "") -> Reservation:
        """Submit a reservation request for a published product.

        Multiple buyers may apply simultaneously; the product stays published
        until the seller confirms exactly one of them.

        Args:
            actor: Logged-in buyer.
            product_id: Product to reserve.
            note: Optional message to the seller.

        Returns:
            The created reservation.

        Raises:
            PermissionDeniedError: When the seller tries to reserve their own item.
            ConflictError: When the product is not available or the buyer
                already has an active request.
        """
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None or product.status is ProductStatus.DELETED:
                raise NotFoundError("商品不存在或已被删除")
            if product.seller_id == current.user_id:
                raise PermissionDeniedError("不能预约自己发布的商品")
            if product.status is ProductStatus.RESERVED:
                raise ConflictError("该商品已被他人预约，无法重复预约")
            if product.status is not ProductStatus.PUBLISHED:
                raise ConflictError("该商品当前不可预约，可能已下架或已售出")
            if self._reservations.active_for_buyer(
                connection, product_id, current.user_id
            ):
                raise ConflictError("你已提交过预约申请，请勿重复提交")
            reservation = Reservation(
                reservation_id=new_id("rsv"),
                product_id=product_id,
                buyer_id=current.user_id,
                status=ReservationStatus.PENDING,
                note=(note or "").strip()[:100],
                created_at=moment,
                updated_at=moment,
                buyer_nickname=current.nickname,
                buyer_certified=current.is_certified,
                product_title=product.title,
                product_price=product.price,
                product_status=product.status,
            )
            self._reservations.insert(connection, reservation)
            self._notifications.notify(
                connection,
                recipient_id=product.seller_id,
                kind=NotificationType.RESERVATION_CREATED,
                title="收到新的预约申请",
                content=(
                    f"{current.nickname} 申请购买《{product.title}》。"
                    "请到卖家中心查看并确认一位买家。"
                ),
                event_key=f"resv-created:{reservation.reservation_id}",
                product_id=product_id,
            )
            return reservation

    def list_mine(self, actor: User) -> list[Reservation]:
        """Return the caller's reservation requests.

        Args:
            actor: Logged-in buyer.

        Returns:
            Reservations ordered by creation time.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            return self._reservations.list_for_buyer(connection, current.user_id)

    def cancel(self, actor: User, reservation_id: str) -> Reservation:
        """Cancel a request.

        A pending request is simply withdrawn.  Cancelling a *confirmed*
        reservation releases the product back to ``published`` and informs the
        counterpart; previously cancelled applicants are invited to re-apply
        manually rather than being restored automatically (REQ-010).

        Args:
            actor: Buyer or seller of the reservation.
            reservation_id: Reservation identifier.

        Returns:
            The cancelled reservation.
        """
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            reservation = self._reservations.get(connection, reservation_id)
            if reservation is None:
                raise NotFoundError("预约记录不存在")
            product = self._products.get(connection, reservation.product_id)
            if product is None:
                raise NotFoundError("关联商品不存在")
            is_buyer = current.user_id == reservation.buyer_id
            is_seller = current.user_id == product.seller_id
            if not is_buyer and not is_seller and current.role is not UserRole.ADMIN:
                raise PermissionDeniedError("你不是该预约的参与者")
            if reservation.status is ReservationStatus.PENDING:
                if not self._reservations.update_status(
                    connection,
                    reservation_id,
                    new_status=ReservationStatus.CANCELLED,
                    expected_status=ReservationStatus.PENDING,
                    moment=moment,
                ):
                    raise ConflictError("预约状态已变化，请刷新后重试")
                recipient = product.seller_id if is_buyer else reservation.buyer_id
                self._notifications.notify(
                    connection,
                    recipient_id=recipient,
                    kind=NotificationType.RESERVATION_CANCELLED,
                    title="预约申请已取消",
                    content=f"《{product.title}》的一条预约申请已被取消。",
                    event_key=f"resv-cancelled:{reservation_id}",
                    product_id=product.product_id,
                )
            elif reservation.status is ReservationStatus.CONFIRMED:
                ensure_transition(product.status, ProductStatus.PUBLISHED)
                updated = self._products.update_fields(
                    connection,
                    product.product_id,
                    expected_status=ProductStatus.RESERVED,
                    status=ProductStatus.PUBLISHED.value,
                    updated_at=to_iso(moment),
                )
                if not updated:
                    raise ConflictError("商品状态已变化，请刷新后重试")
                if not self._reservations.update_status(
                    connection,
                    reservation_id,
                    new_status=ReservationStatus.CANCELLED,
                    expected_status=ReservationStatus.CONFIRMED,
                    moment=moment,
                ):
                    raise ConflictError("预约状态已变化，请刷新后重试")
                self._trades.clear(connection, product.product_id)
                other = product.seller_id if is_buyer else reservation.buyer_id
                self._notifications.notify(
                    connection,
                    recipient_id=other,
                    kind=NotificationType.RESERVATION_CANCELLED,
                    title="已确认的预约被取消",
                    content=(
                        f"《{product.title}》的交易预约已取消，商品已重新开放。"
                        "如仍有需要，请重新发起预约。"
                    ),
                    event_key=f"resv-cancelled-confirmed:{reservation_id}",
                    product_id=product.product_id,
                    important=True,
                )
                self._notify_reopened(
                    connection,
                    product,
                    exclude_user_id=current.user_id if is_buyer else None,
                )
            else:
                raise ConflictError("该预约已结束，无法取消")
            refreshed = self._reservations.get(connection, reservation_id)
            if refreshed is None:
                raise NotFoundError("预约记录不存在")
            return refreshed

    # ------------------------------------------------------------ seller side
    def list_received(
        self,
        actor: User,
        statuses: tuple[ReservationStatus, ...] | None = None,
    ) -> list[Reservation]:
        """Return reservations received on the seller's products.

        Args:
            actor: Seller.
            statuses: Optional status filter.

        Returns:
            Reservations ordered by creation time.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            return self._reservations.list_for_seller(
                connection, current.user_id, statuses
            )

    def list_for_product(self, actor: User, product_id: str) -> list[Reservation]:
        """Return all applications for one product (seller/admin only).

        Args:
            actor: Seller or administrator.
            product_id: Product identifier.

        Returns:
            Reservation list with buyer nicknames.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.seller_id != current.user_id and current.role is not UserRole.ADMIN:
                raise PermissionDeniedError("只能查看自己商品的预约")
            return self._reservations.list_for_product(connection, product_id)

    def confirm(self, actor: User, reservation_id: str) -> Reservation:
        """Confirm one buyer, lock the product and close other applications.

        Args:
            actor: Seller who owns the product.
            reservation_id: Application chosen by the seller.

        Returns:
            The confirmed reservation.

        Raises:
            ConflictError: If another confirmation won the race.
        """
        moment = utcnow()
        try:
            with self._db.transaction() as connection:
                current = refresh_actor(connection, self._users, actor)
                reservation = self._reservations.get(connection, reservation_id)
                if reservation is None:
                    raise NotFoundError("预约记录不存在")
                product = self._products.get(connection, reservation.product_id)
                if product is None:
                    raise NotFoundError("商品不存在")
                if product.seller_id != current.user_id:
                    raise PermissionDeniedError("只能确认自己商品收到的预约")
                if reservation.status is not ReservationStatus.PENDING:
                    raise ConflictError("该预约已取消或已处理，无法确认")
                if product.status is not ProductStatus.PUBLISHED:
                    raise ConflictError("商品已被预约或已下架，无法确认")
                ensure_transition(product.status, ProductStatus.RESERVED)
                locked = self._products.update_fields(
                    connection,
                    product.product_id,
                    expected_status=ProductStatus.PUBLISHED,
                    status=ProductStatus.RESERVED.value,
                    updated_at=to_iso(moment),
                )
                if not locked:
                    raise ConflictError("商品刚刚被其他操作变更，请刷新后重试")
                if not self._reservations.update_status(
                    connection,
                    reservation_id,
                    new_status=ReservationStatus.CONFIRMED,
                    expected_status=ReservationStatus.PENDING,
                    moment=moment,
                ):
                    raise ConflictError("预约状态已变化，请刷新后重试")
                cancelled_buyers = self._reservations.cancel_pending_for_product(
                    connection,
                    product.product_id,
                    keep_buyer_id=reservation.buyer_id,
                    moment=moment,
                )
                self._notifications.notify(
                    connection,
                    recipient_id=reservation.buyer_id,
                    kind=NotificationType.RESERVATION_CONFIRMED,
                    title="预约已确认",
                    content=(
                        f"卖家已确认你购买《{product.title}》，请联系卖家约定"
                        "线下交易时间。"
                    ),
                    event_key=f"resv-confirmed:{reservation_id}",
                    product_id=product.product_id,
                    important=True,
                )
                for buyer_id in cancelled_buyers:
                    self._notifications.notify(
                        connection,
                        recipient_id=buyer_id,
                        kind=NotificationType.RESERVATION_REJECTED,
                        title="商品已被他人预约",
                        content=(
                            f"很抱歉，《{product.title}》已被其他买家预约，"
                            "你可以继续浏览其他商品。"
                        ),
                        event_key=f"resv-lost:{reservation_id}:{buyer_id}",
                        product_id=product.product_id,
                    )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.RESERVATION_CONFIRM,
                    target_type="product",
                    target_id=product.product_id,
                    before_state=ProductStatus.PUBLISHED.value,
                    after_state=ProductStatus.RESERVED.value,
                    reason=f"确认预约 {reservation_id}",
                )
                refreshed = self._reservations.get(connection, reservation_id)
                if refreshed is None:
                    raise NotFoundError("预约记录不存在")
                return refreshed
        except sqlite3.IntegrityError as exc:
            raise ConflictError("该商品已被其他买家抢先确认，请刷新") from exc

    def reject(self, actor: User, reservation_id: str) -> Reservation:
        """Reject one pending application.

        Args:
            actor: Seller who owns the product.
            reservation_id: Application identifier.

        Returns:
            The rejected reservation.
        """
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            reservation = self._reservations.get(connection, reservation_id)
            if reservation is None:
                raise NotFoundError("预约记录不存在")
            product = self._products.get(connection, reservation.product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.seller_id != current.user_id:
                raise PermissionDeniedError("只能处理自己商品的预约")
            if not self._reservations.update_status(
                connection,
                reservation_id,
                new_status=ReservationStatus.REJECTED,
                expected_status=ReservationStatus.PENDING,
                moment=moment,
            ):
                raise ConflictError("该预约已被处理，请刷新")
            self._notifications.notify(
                connection,
                recipient_id=reservation.buyer_id,
                kind=NotificationType.RESERVATION_REJECTED,
                title="预约未通过",
                content=f"卖家已拒绝你对《{product.title}》的预约申请。",
                event_key=f"resv-rejected:{reservation_id}",
                product_id=product.product_id,
            )
            return reservation

    # ------------------------------------------------------------- trade side
    def trade_status(self, actor: User, product_id: str) -> TradeStatus:
        """Return confirmations and participants for a reserved product.

        Args:
            actor: Buyer, seller or administrator.
            product_id: Product identifier.

        Returns:
            Aggregated trade state.

        Raises:
            PermissionDeniedError: If the caller is unrelated to the trade.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            confirmed = self._reservations.confirmed_for_product(connection, product_id)
            if (
                current.user_id != product.seller_id
                and (confirmed is None or current.user_id != confirmed.buyer_id)
                and current.role is not UserRole.ADMIN
            ):
                raise PermissionDeniedError("你不是该交易的参与者")
            confirmations = self._trades.list_for_product(connection, product_id)
            return TradeStatus(
                product_id=product_id,
                product_status=product.status,
                buyer_id=confirmed.buyer_id if confirmed else None,
                seller_id=product.seller_id,
                confirmations=confirmations,
            )

    def confirm_trade(self, actor: User, product_id: str) -> TradeConfirmResult:
        """Record "I completed the trade" for one side.

        Both confirmations are required before the product becomes sold.

        Args:
            actor: Buyer or seller of the confirmed reservation.
            product_id: Product identifier.

        Returns:
            A result describing whether the trade is now complete.

        Raises:
            ConflictError: If the product is not in a confirmable state.
        """
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.status is ProductStatus.DISPUTED:
                raise ConflictError("该交易已被冻结，请等待管理员介入处理")
            if product.status is not ProductStatus.RESERVED:
                raise ConflictError("只有已预订商品才能确认交易")
            confirmed = self._reservations.confirmed_for_product(connection, product_id)
            if confirmed is None:
                raise ConflictError("缺少已确认的预约，无法完成交易")
            if current.user_id == product.seller_id:
                role = "seller"
            elif current.user_id == confirmed.buyer_id:
                role = "buyer"
            else:
                raise PermissionDeniedError("你不是该交易的参与者")
            created = self._trades.add_confirmation(
                connection,
                product_id=product_id,
                user_id=current.user_id,
                role=role,
                moment=moment,
            )
            if not created:
                if self._trades.has_both_sides(connection, product_id):
                    raise ConflictError("双方均已确认，交易已经完成")
                raise ConflictError("你已确认过交易，请等待对方确认")
            if self._trades.has_both_sides(connection, product_id):
                locked = self._products.update_fields(
                    connection,
                    product_id,
                    expected_status=ProductStatus.RESERVED,
                    status=ProductStatus.SOLD.value,
                    updated_at=to_iso(moment),
                )
                if not locked:
                    raise ConflictError("商品状态已变化，请刷新后重试")
                self._reservations.update_status(
                    connection,
                    confirmed.reservation_id,
                    new_status=ReservationStatus.COMPLETED,
                    expected_status=ReservationStatus.CONFIRMED,
                    moment=moment,
                )
                for user_id in (product.seller_id, confirmed.buyer_id):
                    self._notifications.notify(
                        connection,
                        recipient_id=user_id,
                        kind=NotificationType.TRADE_COMPLETED,
                        title="交易已完成",
                        content=f"《{product.title}》双方均已确认，交易完成。",
                        event_key=f"trade-done:{product_id}:{user_id}",
                        product_id=product_id,
                        important=True,
                    )
                self._audit.record(
                    connection,
                    current,
                    AuditAction.TRADE_CONFIRM,
                    target_type="product",
                    target_id=product_id,
                    before_state=ProductStatus.RESERVED.value,
                    after_state=ProductStatus.SOLD.value,
                    reason="买卖双方共同确认交易完成",
                )
                return TradeConfirmResult(True, "交易已完成，感谢你的使用！")
            other_id = (
                confirmed.buyer_id
                if current.user_id == product.seller_id
                else product.seller_id
            )
            self._notifications.notify(
                connection,
                recipient_id=other_id,
                kind=NotificationType.TRADE_CONFIRM,
                title="对方已确认交易",
                content=(
                    f"对方已确认《{product.title}》交易完成，请及时确认。"
                    "若超时未确认，商品将冻结并等待管理员介入。"
                ),
                event_key=f"trade-pending:{product_id}:{current.user_id}",
                product_id=product_id,
                important=True,
            )
            return TradeConfirmResult(False, "已提交确认，等待对方确认")

    def request_dispute(
        self, actor: User, product_id: str, reason: str
    ) -> Product:
        """Ask an administrator to intervene in a stuck trade.

        Args:
            actor: Buyer or seller of the reservation.
            product_id: Product identifier.
            reason: Explanation for the administrator.

        Returns:
            The frozen product.

        Raises:
            ValidationError: If the reason is too short.
        """
        cleaned_reason = (reason or "").strip()
        if len(cleaned_reason) < 4:
            raise ValidationError("请填写至少 4 个字的说明")
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            confirmed = self._reservations.confirmed_for_product(connection, product_id)
            participants = {product.seller_id}
            if confirmed:
                participants.add(confirmed.buyer_id)
            if current.user_id not in participants:
                raise PermissionDeniedError("你不是该交易的参与者")
            if product.status is ProductStatus.DISPUTED:
                raise ConflictError("该交易已在等待管理员处理，请耐心等待")
            if product.status is not ProductStatus.RESERVED:
                raise ConflictError("只有已预订商品可以申请介入")
            ensure_transition(product.status, ProductStatus.DISPUTED)
            updated = self._products.update_fields(
                connection,
                product_id,
                expected_status=ProductStatus.RESERVED,
                status=ProductStatus.DISPUTED.value,
                updated_at=to_iso(moment),
            )
            if not updated:
                raise ConflictError("商品状态已变化，请刷新后重试")
            other_id = (
                product.seller_id
                if current.user_id != product.seller_id
                else (confirmed.buyer_id if confirmed else None)
            )
            if other_id:
                self._notifications.notify(
                    connection,
                    recipient_id=other_id,
                    kind=NotificationType.TRADE_FROZEN,
                    title="交易进入待处理",
                    content=(
                        f"《{product.title}》的交易已申请平台介入，"
                        "管理员核实前请勿线下交付。"
                    ),
                    event_key=f"trade-frozen:{product_id}",
                    product_id=product_id,
                    important=True,
                )
            self._notifications.notify_admins(
                connection,
                kind=NotificationType.TRADE_FROZEN,
                title="有交易纠纷待处理",
                content=(
                    f"《{product.title}》被申请介入：{cleaned_reason}。"
                    "请前往工作台核实。"
                ),
                event_key=f"dispute:{product_id}",
                product_id=product_id,
            )
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    # --------------------------------------------------------------- admin
    def freeze_overdue(self, actor: User) -> int:
        """Freeze reserved products whose one-sided confirmation timed out.

        The timeout defaults to 72 hours (configurable).  Frozen products never
        return to the market automatically (REQ-011).

        Args:
            actor: Administrator triggering the check.

        Returns:
            Number of products frozen by this run.
        """
        moment = utcnow()
        threshold = moment - timedelta(hours=self._config.trade_timeout_hours)
        frozen = 0
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            reserved = self._products.list_by_status(connection, ProductStatus.RESERVED)
            for product in reserved:
                confirmations = self._trades.list_for_product(
                    connection, product.product_id
                )
                if not confirmations:
                    continue
                if min(item.confirmed_at for item in confirmations) > threshold:
                    continue
                ensure_transition(product.status, ProductStatus.DISPUTED)
                updated = self._products.update_fields(
                    connection,
                    product.product_id,
                    expected_status=ProductStatus.RESERVED,
                    status=ProductStatus.DISPUTED.value,
                    updated_at=to_iso(moment),
                )
                if not updated:
                    continue
                frozen += 1
                self._audit.record(
                    connection,
                    current,
                    AuditAction.TRADE_FROZEN,
                    target_type="product",
                    target_id=product.product_id,
                    before_state=ProductStatus.RESERVED.value,
                    after_state=ProductStatus.DISPUTED.value,
                    reason=f"单方确认超过 {self._config.trade_timeout_hours} 小时未确认",
                )
                recipients = dict.fromkeys(
                    [product.seller_id, *(item.user_id for item in confirmations)]
                )
                for user_id in recipients:
                    self._notifications.notify(
                        connection,
                        recipient_id=user_id,
                        kind=NotificationType.TRADE_FROZEN,
                        title="交易已冻结",
                        content=(
                            f"《{product.title}》的单方交易确认已超时，"
                            "商品已冻结并等待管理员介入。"
                        ),
                        event_key=f"trade-timeout:{product.product_id}:{user_id}",
                        product_id=product.product_id,
                        important=True,
                    )
        return frozen

    def list_disputes(self, actor: User) -> list[Product]:
        """Return products frozen for manual dispute resolution.

        Args:
            actor: Administrator.

        Returns:
            Products in the ``disputed`` state.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            return self._products.list_by_status(connection, ProductStatus.DISPUTED)

    def resolve_dispute(
        self,
        actor: User,
        product_id: str,
        *,
        mark_sold: bool,
        resolution: str,
    ) -> Product:
        """Resolve a frozen trade as sold or release the product.

        Args:
            actor: Administrator.
            product_id: Product identifier.
            mark_sold: True to mark sold, False to release back to published.
            resolution: Mandatory explanation recorded in the audit log.

        Returns:
            The updated product.

        Raises:
            ValidationError: If the resolution text is missing.
        """
        cleaned = (resolution or "").strip()
        if len(cleaned) < 4:
            raise ValidationError("请填写至少 4 个字的处理说明")
        moment = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            product = self._products.get(connection, product_id)
            if product is None:
                raise NotFoundError("商品不存在")
            if product.status is not ProductStatus.DISPUTED:
                raise ConflictError("该商品不在待处理状态")
            confirmed = self._reservations.confirmed_for_product(connection, product_id)
            target = ProductStatus.SOLD if mark_sold else ProductStatus.PUBLISHED
            ensure_transition(product.status, target)
            updated = self._products.update_fields(
                connection,
                product_id,
                expected_status=ProductStatus.DISPUTED,
                status=target.value,
                updated_at=to_iso(moment),
            )
            if not updated:
                raise ConflictError("商品状态已变化，请刷新后重试")
            if confirmed is not None:
                new_reservation_status = (
                    ReservationStatus.COMPLETED
                    if mark_sold
                    else ReservationStatus.CANCELLED
                )
                self._reservations.update_status(
                    connection,
                    confirmed.reservation_id,
                    new_status=new_reservation_status,
                    expected_status=ReservationStatus.CONFIRMED,
                    moment=moment,
                )
            self._trades.clear(connection, product_id)
            recipients = dict.fromkeys([product.seller_id])
            if confirmed is not None:
                recipients[confirmed.buyer_id] = None
            for user_id in recipients:
                self._notifications.notify(
                    connection,
                    recipient_id=user_id,
                    kind=NotificationType.DISPUTE_RESOLVED,
                    title="纠纷处理结果",
                    content=(
                        f"《{product.title}》的处理结果："
                        f"{'交易确认完成' if mark_sold else '商品重新上架'}。"
                        f"说明：{cleaned}"
                    ),
                    event_key=f"dispute-resolved:{product_id}:{user_id}",
                    product_id=product_id,
                    important=True,
                )
            self._audit.record(
                connection,
                current,
                AuditAction.DISPUTE_RESOLVE,
                target_type="product",
                target_id=product_id,
                before_state=ProductStatus.DISPUTED.value,
                after_state=target.value,
                reason=cleaned,
            )
            refreshed = self._products.get(connection, product_id)
            if refreshed is None:
                raise NotFoundError("商品不存在")
            return refreshed

    # --------------------------------------------------------------- helpers
    def _notify_reopened(
        self,
        connection: sqlite3.Connection,
        product: Product,
        *,
        exclude_user_id: str | None,
    ) -> None:
        """Invite previously cancelled buyers to apply again (REQ-010)."""
        cancelled = self._reservations.list_by_status_for_product(
            connection, product.product_id, ReservationStatus.CANCELLED
        )
        seen: set[str] = set()
        for reservation in cancelled:
            if reservation.buyer_id == exclude_user_id or reservation.buyer_id in seen:
                continue
            seen.add(reservation.buyer_id)
            self._notifications.notify(
                connection,
                recipient_id=reservation.buyer_id,
                kind=NotificationType.RESERVATION_REOPENED,
                title="商品重新开放预约",
                content=(
                    f"《{product.title}》已重新开放预约。平台不会自动恢复旧申请，"
                    "如仍有需要请重新提交。"
                ),
                event_key=f"resv-reopen:{reservation.reservation_id}",
                product_id=product.product_id,
            )
