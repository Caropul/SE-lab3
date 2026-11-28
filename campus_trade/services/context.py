"""Dependency container that wires repositories and services together."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from campus_trade.config import ADMIN_NICKNAME, ADMIN_PHONE, AppConfig
from campus_trade.data.audit_repository import AuditRepository
from campus_trade.data.database import Database
from campus_trade.data.notification_repository import NotificationRepository
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.report_repository import ReportRepository
from campus_trade.data.reservation_repository import ReservationRepository
from campus_trade.data.seed import seed_demo
from campus_trade.data.social_repository import (
    ConversationRepository,
    FavoriteRepository,
    MessageRepository,
)
from campus_trade.data.trade_repository import TradeRepository
from campus_trade.data.user_repository import (
    UserRepository,
    VerificationCodeRepository,
)
from campus_trade.domain.enums import UserRole, UserStatus
from campus_trade.domain.models import User
from campus_trade.services.admin_service import AdminService
from campus_trade.services.audit_service import AuditService
from campus_trade.services.auth_service import AuthService
from campus_trade.services.chat_service import ChatService
from campus_trade.services.notification_service import NotificationService
from campus_trade.services.product_service import ProductService
from campus_trade.services.report_service import ReportService
from campus_trade.services.reservation_service import ReservationService
from campus_trade.services.search_service import SearchService
from campus_trade.services.stats_service import StatsService
from campus_trade.services.user_service import UserService
from campus_trade.utils import new_id, utcnow


@dataclass(slots=True)
class AppContext:
    """All repositories and services required by the GUI or the tests."""

    config: AppConfig
    db: Database
    users_repo: UserRepository
    codes_repo: VerificationCodeRepository
    products_repo: ProductRepository
    reservations_repo: ReservationRepository
    trades_repo: TradeRepository
    favorites_repo: FavoriteRepository
    conversations_repo: ConversationRepository
    messages_repo: MessageRepository
    notifications_repo: NotificationRepository
    reports_repo: ReportRepository
    audits_repo: AuditRepository
    audit: AuditService
    notifications: NotificationService
    auth: AuthService
    users: UserService
    products: ProductService
    search: SearchService
    reservations: ReservationService
    chat: ChatService
    reports: ReportService
    admin: AdminService
    stats: StatsService
    started_at: datetime = field(default_factory=utcnow)

    @classmethod
    def build(cls, config: AppConfig | None = None) -> "AppContext":
        """Create the database, wire every dependency and bootstrap accounts.

        Args:
            config: Optional configuration; defaults are loaded from the
                environment when omitted.

        Returns:
            A ready-to-use application context.
        """
        cfg = config or AppConfig.from_env()
        db = Database(cfg.db_path)
        db.initialize()
        users_repo = UserRepository()
        codes_repo = VerificationCodeRepository()
        products_repo = ProductRepository()
        reservations_repo = ReservationRepository()
        trades_repo = TradeRepository()
        favorites_repo = FavoriteRepository()
        conversations_repo = ConversationRepository()
        messages_repo = MessageRepository()
        notifications_repo = NotificationRepository()
        reports_repo = ReportRepository()
        audits_repo = AuditRepository()

        audit = AuditService(db, cfg, audits_repo, users_repo)
        notifications = NotificationService(db, cfg, notifications_repo, users_repo)
        auth = AuthService(db, cfg, users_repo, codes_repo, audit)
        users = UserService(db, cfg, users_repo, audit, notifications)
        products = ProductService(
            db,
            cfg,
            products_repo,
            users_repo,
            favorites_repo,
            audit,
            notifications,
        )
        search = SearchService(db, cfg, products_repo)
        reservations = ReservationService(
            db,
            cfg,
            products_repo,
            reservations_repo,
            trades_repo,
            users_repo,
            audit,
            notifications,
        )
        chat = ChatService(
            db,
            cfg,
            products_repo,
            conversations_repo,
            messages_repo,
            users_repo,
        )
        reports = ReportService(
            db,
            cfg,
            reports_repo,
            products_repo,
            messages_repo,
            conversations_repo,
            users_repo,
            audit,
            notifications,
        )
        admin = AdminService(
            db, cfg, users_repo, products_repo, audit, notifications
        )
        stats = StatsService(
            db, products_repo, reservations_repo, reports_repo, users_repo
        )
        context = cls(
            config=cfg,
            db=db,
            users_repo=users_repo,
            codes_repo=codes_repo,
            products_repo=products_repo,
            reservations_repo=reservations_repo,
            trades_repo=trades_repo,
            favorites_repo=favorites_repo,
            conversations_repo=conversations_repo,
            messages_repo=messages_repo,
            notifications_repo=notifications_repo,
            reports_repo=reports_repo,
            audits_repo=audits_repo,
            audit=audit,
            notifications=notifications,
            auth=auth,
            users=users,
            products=products,
            search=search,
            reservations=reservations,
            chat=chat,
            reports=reports,
            admin=admin,
            stats=stats,
        )
        context.ensure_admin()
        if cfg.use_demo_seed:
            seed_demo(context)
        return context

    def ensure_admin(self) -> User:
        """Create the platform administrator account when it is missing.

        The account logs in through the same phone-code flow as everybody else;
        development mode exposes the generated code in the GUI.

        Returns:
            The administrator account.
        """
        with self.db.transaction() as connection:
            existing = self.users_repo.get_by_phone(connection, ADMIN_PHONE)
            if existing is not None:
                return existing
            admin = User(
                user_id=new_id("usr"),
                phone=ADMIN_PHONE,
                nickname=ADMIN_NICKNAME,
                role=UserRole.ADMIN,
                campus="南京大学仙林校区",
                school="南京大学",
                is_certified=True,
                status=UserStatus.ACTIVE,
                created_at=utcnow(),
            )
            self.users_repo.insert(connection, admin)
            return admin
