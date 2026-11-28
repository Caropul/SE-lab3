"""Dashboard statistics for sellers, buyers and administrators (REQ-014).

Every number is returned as a :class:`StatItem` with a ``detail_kind`` so the
GUI can make it clickable and open the matching filtered list.  Data access is
always scoped to the caller, which makes cross-account probing impossible at
the service boundary.
"""

from __future__ import annotations

from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.report_repository import ReportRepository
from campus_trade.data.reservation_repository import ReservationRepository
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import ProductStatus, ReservationStatus, UserRole
from campus_trade.domain.errors import PermissionDeniedError
from campus_trade.domain.models import (
    AdminStats,
    BuyerStats,
    ProductStats,
    StatItem,
    User,
)
from campus_trade.services.access import refresh_actor, require_admin
from campus_trade.utils import start_of_today


class StatsService:
    """Builds role-scoped dashboard counters."""

    def __init__(
        self,
        db: Database,
        products: ProductRepository,
        reservations: ReservationRepository,
        reports: ReportRepository,
        users: UserRepository,
    ) -> None:
        """Wire the statistics service."""
        self._db = db
        self._products = products
        self._reservations = reservations
        self._reports = reports
        self._users = users

    def seller_stats(self, actor: User) -> ProductStats:
        """Return the seller dashboard.

        Args:
            actor: Certified seller.

        Returns:
            Counters plus clickable stat items.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            if current.role is UserRole.BUYER and not current.is_certified:
                raise PermissionDeniedError("开通卖家权限后才能查看经营数据")
            counts = self._products.status_counts(connection, current.user_id)
            totals = self._products.seller_totals(connection, current.user_id)
            revisons = self._products.count_revisions_for_seller(
                connection, current.user_id
            )
            rejected = self._products.count_rejected_drafts(
                connection, current.user_id
            )
        on_sale = counts.get(ProductStatus.PUBLISHED.value, 0) + counts.get(
            ProductStatus.RESERVED.value, 0
        )
        pending = counts.get(ProductStatus.PENDING.value, 0) + revisons
        items = [
            StatItem("views", "商品浏览", totals["views"], "seller_products"),
            StatItem("favorites", "被收藏", totals["favorites"], "seller_products"),
            StatItem(
                "reservations", "收到预约", totals["reservations"], "seller_reservations"
            ),
            StatItem("on_sale", "在售中", on_sale, "seller_on_sale"),
            StatItem("pending", "待审核", pending, "seller_pending"),
            StatItem(
                "offline",
                "已下架",
                counts.get(ProductStatus.OFFLINE.value, 0),
                "seller_offline",
            ),
            StatItem(
                "sold",
                "已售出",
                counts.get(ProductStatus.SOLD.value, 0),
                "seller_sold",
            ),
            StatItem("rejected", "被驳回草稿", rejected, "seller_rejected"),
            StatItem(
                "violated",
                "违规下架",
                counts.get(ProductStatus.VIOLATED.value, 0),
                "seller_violated",
            ),
        ]
        return ProductStats(
            total_views=totals["views"],
            total_favorites=totals["favorites"],
            total_reservations=totals["reservations"],
            status_counts=counts,
            items=items,
        )

    def buyer_stats(self, actor: User) -> BuyerStats:
        """Return the buyer dashboard.

        Args:
            actor: Logged-in buyer.

        Returns:
            Counters plus clickable stat items.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            counts = self._reservations.counts_for_buyer(
                connection, current.user_id
            )
            pending_trades = self._reservations.count_pending_trades(
                connection, current.user_id
            )
        pending = counts.get(ReservationStatus.PENDING.value, 0)
        confirmed = counts.get(ReservationStatus.CONFIRMED.value, 0)
        items = [
            StatItem("pending", "待确认申请", pending, "buyer_pending"),
            StatItem("confirmed", "已预约", confirmed, "buyer_confirmed"),
            StatItem("trades", "待交易", pending_trades, "buyer_trades"),
        ]
        return BuyerStats(
            pending_reservations=pending,
            confirmed_reservations=confirmed,
            pending_trades=pending_trades,
            items=items,
        )

    def admin_stats(self, actor: User) -> AdminStats:
        """Return the platform operations dashboard.

        Args:
            actor: Administrator.

        Returns:
            Counters plus clickable stat items.
        """
        today = start_of_today()
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            pending_reviews = self._products.pending_review_count(connection)
            pending_reports = self._reports.count_pending(connection)
            violated = self._products.platform_status_count(
                connection, ProductStatus.VIOLATED
            )
            disputes = self._products.platform_status_count(
                connection, ProductStatus.DISPUTED
            )
            new_users = self._users.count_created_since(connection, today)
            new_products = self._products.count_created_since(connection, today)
        items = [
            StatItem(
                "pending_reviews", "待审核商品", pending_reviews, "admin_reviews"
            ),
            StatItem("reports", "待处理举报", pending_reports, "admin_reports"),
            StatItem("violations", "违规下架", violated, "admin_violations"),
            StatItem("disputes", "交易待处理", disputes, "admin_disputes"),
            StatItem("new_users", "今日新增用户", new_users, "admin_users"),
            StatItem("new_products", "今日新增商品", new_products, "admin_products"),
        ]
        return AdminStats(
            pending_products=pending_reviews,
            pending_reports=pending_reports,
            violated_products=violated,
            today_new_users=new_users,
            today_new_products=new_products,
            items=items,
        )
