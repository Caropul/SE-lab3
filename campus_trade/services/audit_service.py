"""Audit logging service (REQ-017)."""

from __future__ import annotations

import sqlite3

from campus_trade.config import AppConfig
from campus_trade.data.audit_repository import AuditRepository
from campus_trade.data.database import Database
from campus_trade.data.user_repository import UserRepository
from campus_trade.domain.enums import AuditAction
from campus_trade.domain.models import AuditLog, PagedResult, User
from campus_trade.services.access import refresh_actor, require_admin
from campus_trade.utils import new_id, utcnow


class AuditService:
    """Writes immutable audit records and exposes them to administrators."""

    def __init__(
        self,
        db: Database,
        config: AppConfig,
        repository: AuditRepository,
        users: UserRepository,
    ) -> None:
        """Wire the audit service.

        Args:
            db: Database handle.
            config: Application configuration.
            repository: Audit log repository.
            users: User repository used for admin checks.
        """
        self._db = db
        self._config = config
        self._repo = repository
        self._users = users

    def record(
        self,
        connection: sqlite3.Connection,
        actor: User | None,
        action: AuditAction,
        *,
        target_type: str,
        target_id: str,
        before_state: str | None = None,
        after_state: str | None = None,
        reason: str | None = None,
        result: str = "success",
        ip_address: str = "127.0.0.1",
    ) -> None:
        """Append an audit record inside the caller's transaction.

        Args:
            connection: Active transaction.
            actor: Operator, or ``None`` for system jobs.
            action: Audited action.
            target_type: Type of the affected entity.
            target_id: Identifier of the affected entity.
            before_state: Serialised state before the operation.
            after_state: Serialised state after the operation.
            reason: Human readable justification.
            result: ``success`` or ``failed``.
            ip_address: Client address (localhost for the desktop app).
        """
        log = AuditLog(
            log_id=new_id("log"),
            operator_id=actor.user_id if actor else "system",
            action=action.value,
            target_type=target_type,
            target_id=target_id,
            before_state=before_state,
            after_state=after_state,
            reason=reason,
            ip_address=ip_address,
            result=result,
            created_at=utcnow(),
            operator_nickname=actor.nickname if actor else "系统",
        )
        self._repo.insert(connection, log)

    def list_logs(
        self,
        actor: User,
        *,
        action: str | None = None,
        operator_id: str | None = None,
        target_type: str | None = None,
        keyword: str = "",
        page: int = 1,
        page_size: int = 30,
    ) -> PagedResult[AuditLog]:
        """Query audit records as an administrator.

        Args:
            actor: Requesting administrator.
            action: Optional action filter.
            operator_id: Optional operator filter.
            target_type: Optional target type filter.
            keyword: Free text filter.
            page: One-based page number.
            page_size: Page size.

        Returns:
            A page of audit records.

        Raises:
            PermissionDeniedError: If the caller is not an administrator.
        """
        with self._db.transaction(immediate=False) as connection:
            current = refresh_actor(connection, self._users, actor)
            require_admin(current)
            total = self._repo.count_logs(
                connection,
                action=action,
                operator_id=operator_id,
                target_type=target_type,
                keyword=keyword,
            )
            safe_page = max(1, min(page, max(1, (total + page_size - 1) // page_size)))
            logs, _ = self._repo.list_logs(
                connection,
                action=action,
                operator_id=operator_id,
                target_type=target_type,
                keyword=keyword,
                limit=page_size,
                offset=(safe_page - 1) * page_size,
            )
            return PagedResult(items=logs, total=total, page=safe_page, page_size=page_size)
