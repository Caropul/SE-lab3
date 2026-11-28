"""User reports, administrator review and privacy-preserving audit (REQ-013/017)."""

from __future__ import annotations

from campus_trade.config import AppConfig
from campus_trade.data.database import Database
from campus_trade.data.product_repository import ProductRepository
from campus_trade.data.report_repository import ReportRepository
from campus_trade.data.social_repository import (
    ConversationRepository,
    MessageRepository,
)
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import (
    AuditAction,
    NotificationType,
    ReportStatus,
    ReportTargetType,
)
from campus_trade.domain.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from campus_trade.domain.models import (
    PagedResult,
    Report,
    ReportedChatContext,
    User,
)
from campus_trade.services.access import refresh_actor, require_admin
from campus_trade.services.audit_service import AuditService
from campus_trade.services.notification_service import NotificationService
from campus_trade.utils import new_id, utcnow


class ReportService:
    """Creates reports and supports their audited handling."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        reports: ReportRepository,
        products: ProductRepository,
        messages: MessageRepository,
        conversations: ConversationRepository,
        users: UserRepository,
        audit: AuditService,
        notifications: NotificationService,
    ) -> None:
        """Wire the report service."""
        self._db = db
        self._config = config
        self._reports = reports
        self._products = products
        self._messages = messages
        self._conversations = conversations
        self._users = users
        self._audit = audit
        self._notifications = notifications

    def report_product(self, actor: User, product_id: str, reason: str) -> Report:
        """Report a product for moderation.

        Args:
            actor: Logged-in reporter.
            product_id: Product identifier.
            reason: Explanation (minimum four characters).

        Returns:
            The created report.
        """
        cleaned = self._validate_reason(reason)
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            product = self._products.get(connection, product_id)
            if product is None or product.status.value in {"deleted", "draft"}:
                raise NotFoundError("商品不存在或已被删除")
            if product.seller_id == current.user_id:
                raise ValidationError("不能举报自己发布的商品")
            self._ensure_no_duplicate(
                connection, current, ReportTargetType.PRODUCT, product_id
            )
            report = Report(
                report_id=new_id("rpt"),
                reporter_id=current.user_id,
                target_type=ReportTargetType.PRODUCT,
                target_id=product_id,
                reason=cleaned,
                status=ReportStatus.PENDING,
                created_at=utcnow(),
                reporter_nickname=current.nickname,
                target_summary=product.title,
                product_id=product_id,
            )
            self._reports.insert(connection, report)
            self._notify_admins(connection, report, product.title)
            return report

    def report_message(self, actor: User, message_id: str, reason: str) -> Report:
        """Report a private message.

        Only conversation participants can report a message.  The message is
        flagged and the report stores the related product for context.

        Args:
            actor: Participant of the thread.
            message_id: Message identifier.
            reason: Explanation.

        Returns:
            The created report.
        """
        cleaned = self._validate_reason(reason)
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            message = self._messages.get(connection, message_id)
            if message is None:
                raise NotFoundError("消息不存在")
            conversation = self._conversations.get(
                connection, message.conversation_id, current.user_id
            )
            if current.user_id not in {
                conversation.buyer_id,
                conversation.seller_id,
            }:
                raise PermissionDeniedError("只能举报自己参与的会话")
            product = self._products.get(connection, conversation.product_id)
            if product is None:
                raise NotFoundError("关联商品不存在")
            self._ensure_no_duplicate(
                connection, current, ReportTargetType.MESSAGE, message_id
            )
            self._messages.mark_reported(connection, message_id)
            report = Report(
                report_id=new_id("rpt"),
                reporter_id=current.user_id,
                target_type=ReportTargetType.MESSAGE,
                target_id=message_id,
                reason=cleaned,
                status=ReportStatus.PENDING,
                created_at=utcnow(),
                reporter_nickname=current.nickname,
                target_summary=message.content[:60],
                product_id=product.product_id,
            )
            self._reports.insert(connection, report)
            self._notify_admins(connection, report, f"会话消息：{message.content[:40]}")
            return report

    def report_user(self, actor: User, user_id: str, reason: str) -> Report:
        """Report another account.

        Args:
            actor: Logged-in reporter.
            user_id: Target account.
            reason: Explanation.

        Returns:
            The created report.
        """
        cleaned = self._validate_reason(reason)
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            if user_id == current.user_id:
                raise ValidationError("不能举报自己")
            target = self._users.get(connection, user_id)
            if target is None:
                raise NotFoundError("用户不存在")
            self._ensure_no_duplicate(
                connection, current, ReportTargetType.USER, user_id
            )
            report = Report(
                report_id=new_id("rpt"),
                reporter_id=current.user_id,
                target_type=ReportTargetType.USER,
                target_id=user_id,
                reason=cleaned,
                status=ReportStatus.PENDING,
                created_at=utcnow(),
                reporter_nickname=current.nickname,
                target_summary=target.nickname,
            )
            self._reports.insert(connection, report)
            self._notify_admins(connection, report, f"用户：{target.nickname}")
            return report

    def list_reports(
        self,
        actor: User,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> PagedResult[Report]:
        """List reports for the moderation console.

        Args:
            actor: Administrator.
            status: Optional status filter.
            page: One-based page.
            page_size: Page size.

        Returns:
            A page of reports.
        """
        with self._db.reader() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            total = self._reports.list_reports(
                connection, status=status, limit=1
            )[1]
            safe_page = max(1, min(page, max(1, (total + page_size - 1) // page_size)))
            items, _ = self._reports.list_reports(
                connection,
                status=status,
                limit=page_size,
                offset=(safe_page - 1) * page_size,
            )
            return PagedResult(
                items=items, total=total, page=safe_page, page_size=page_size
            )

    def view_reported_chat(
        self, actor: User, report_id: str
    ) -> ReportedChatContext:
        """Open the exact message context of a report.

        The access is only possible through a report and always writes an
        audit record (REQ-013: administrators cannot browse chats freely).

        Args:
            actor: Administrator.
            report_id: Report identifier.

        Returns:
            The report, message, conversation, product and all messages.

        Raises:
            ValidationError: If the report is not about a message.
        """
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            report = self._reports.get(connection, report_id)
            if report is None:
                raise NotFoundError("举报记录不存在")
            if report.target_type is not ReportTargetType.MESSAGE:
                raise ValidationError("该举报不是消息举报，无聊天记录可查看")
            message = self._messages.get(connection, report.target_id)
            if message is None:
                raise NotFoundError("被举报消息不存在")
            try:
                conversation = self._conversations.get(
                    connection, message.conversation_id, current.user_id
                )
            except LookupError as exc:
                raise NotFoundError("关联会话不存在") from exc
            product = self._products.get(connection, conversation.product_id)
            if product is None:
                raise NotFoundError("关联商品不存在")
            self._audit.record(
                connection,
                current,
                AuditAction.VIEW_PRIVATE_CHAT,
                target_type="report",
                target_id=report.report_id,
                before_state="private",
                after_state=f"viewed message {message.message_id}",
                reason="处理举报时查看被举报消息上下文",
            )
            messages = self._messages.list_for_conversation(
                connection, conversation.conversation_id
            )
            return ReportedChatContext(
                report=report,
                message=message,
                conversation=conversation,
                product=product,
                messages=messages,
            )

    def handle_report(
        self,
        actor: User,
        report_id: str,
        *,
        resolution: str,
        dismiss: bool = False,
    ) -> Report:
        """Close a report as resolved or dismissed.

        Args:
            actor: Administrator.
            report_id: Report identifier.
            resolution: Explanation sent to the reporter.
            dismiss: True to dismiss, False to mark resolved.

        Returns:
            The updated report.

        Raises:
            ConflictError: If the report was already handled.
        """
        cleaned = (resolution or "").strip()
        if len(cleaned) < 2:
            raise ValidationError("请填写处理说明")
        now = utcnow()
        with self._db.transaction() as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            report = self._reports.get(connection, report_id)
            if report is None:
                raise NotFoundError("举报记录不存在")
            if report.status is not ReportStatus.PENDING:
                raise ConflictError("该举报已处理，请刷新列表")
            status = ReportStatus.DISMISSED if dismiss else ReportStatus.RESOLVED
            updated = self._reports.update_handling(
                connection,
                report_id,
                status=status.value,
                handled_by=current.user_id,
                resolution=cleaned,
                moment=now,
            )
            if not updated:
                raise ConflictError("举报状态已变化，请刷新后重试")
            self._notifications.notify(
                connection,
                recipient_id=report.reporter_id,
                kind=NotificationType.REPORT_RESULT,
                title="举报处理结果",
                content=(
                    f"你提交的举报已{'驳回' if dismiss else '处理'}：{cleaned}"
                ),
                event_key=f"report-result:{report_id}",
                product_id=report.product_id,
            )
            self._audit.record(
                connection,
                current,
                AuditAction.HANDLE_REPORT,
                target_type="report",
                target_id=report_id,
                before_state=ReportStatus.PENDING.value,
                after_state=status.value,
                reason=cleaned,
            )
            refreshed = self._reports.get(connection, report_id)
            if refreshed is None:
                raise NotFoundError("举报记录不存在")
            return refreshed

    def pending_count(self) -> int:
        """Return the number of unhandled reports (platform-wide)."""
        with self._db.reader() as connection:
            return self._reports.count_pending(connection)

    # --------------------------------------------------------------- helpers
    def _validate_reason(self, reason: str) -> str:
        """Validate a report reason."""
        cleaned = (reason or "").strip()
        if len(cleaned) < 4:
            raise ValidationError("请填写至少 4 个字的举报理由")
        return cleaned[:500]

    def _ensure_no_duplicate(
        self,
        connection,
        actor: User,
        target_type: ReportTargetType,
        target_id: str,
    ) -> None:
        """Reject a duplicate pending report by the same reporter."""
        duplicate = self._reports.find_pending(
            connection,
            reporter_id=actor.user_id,
            target_type=target_type.value,
            target_id=target_id,
        )
        if duplicate is not None:
            raise ConflictError("你已举报过该对象，请等待管理员处理")

    def _notify_admins(
        self, connection, report: Report, summary: str
    ) -> None:
        """Notify every administrator about a fresh report."""
        self._notifications.notify_admins(
            connection,
            kind=NotificationType.ADMIN_NOTICE,
            title="收到新的举报",
            content=(
                f"{report.reporter_nickname} 举报了{report.target_type.value}："
                f"{summary}。理由：{report.reason}"
            ),
            event_key=f"report:{report.report_id}",
            product_id=report.product_id,
        )
