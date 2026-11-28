"""Append-only audit log persistence (REQ-017)."""

from __future__ import annotations

import sqlite3

from campus_trade.data.mappers import row_to_audit_log
from campus_trade.domain.models import AuditLog
from campus_trade.utils import to_iso


class AuditRepository:
    """Insert and query audit records.

    The table is protected by SQLite triggers that reject ``UPDATE`` and
    ``DELETE``; this repository deliberately exposes no mutation method.
    """

    def insert(self, connection: sqlite3.Connection, log: AuditLog) -> None:
        """Append one audit record."""
        connection.execute(
            """
            INSERT INTO audit_logs (
                log_id, operator_id, action, target_type, target_id,
                before_state, after_state, reason, ip_address, result, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log.log_id,
                log.operator_id,
                log.action,
                log.target_type,
                log.target_id,
                log.before_state,
                log.after_state,
                log.reason,
                log.ip_address,
                log.result,
                to_iso(log.created_at),
            ),
        )

    def get(self, connection: sqlite3.Connection, log_id: str) -> AuditLog | None:
        """Fetch one audit record."""
        row = connection.execute(
            """
            SELECT a.*, u.nickname AS operator_nickname
              FROM audit_logs a
              LEFT JOIN users u ON u.user_id = a.operator_id
             WHERE a.log_id = ?
            """,
            (log_id,),
        ).fetchone()
        return row_to_audit_log(row) if row else None

    def list_logs(
        self,
        connection: sqlite3.Connection,
        *,
        action: str | None = None,
        operator_id: str | None = None,
        target_type: str | None = None,
        keyword: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """Query audit records with optional filters.

        Args:
            connection: Active connection.
            action: Optional audit action filter.
            operator_id: Optional operator filter.
            target_type: Optional target type filter.
            keyword: Substring matched against target id, reason and operator.
            limit: Maximum rows.
            offset: Row offset.

        Returns:
            A tuple of audit records and the total match count.
        """
        clauses: list[str] = []
        params: list[object] = []
        if action:
            clauses.append("a.action = ?")
            params.append(action)
        if operator_id:
            clauses.append("a.operator_id = ?")
            params.append(operator_id)
        if target_type:
            clauses.append("a.target_type = ?")
            params.append(target_type)
        if keyword:
            clauses.append(
                "(a.target_id LIKE ? OR a.reason LIKE ? OR u.nickname LIKE ?)"
            )
            wildcard = f"%{keyword}%"
            params.extend([wildcard, wildcard, wildcard])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        count_row = connection.execute(
            f"""
            SELECT COUNT(*) AS total
              FROM audit_logs a
              LEFT JOIN users u ON u.user_id = a.operator_id
              {where}
            """,
            params,
        ).fetchone()
        rows = connection.execute(
            f"""
            SELECT a.*, u.nickname AS operator_nickname
              FROM audit_logs a
              LEFT JOIN users u ON u.user_id = a.operator_id
              {where}
             ORDER BY a.created_at DESC
             LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        return [row_to_audit_log(row) for row in rows], int(count_row["total"])

    def count(self, connection: sqlite3.Connection) -> int:
        """Count all audit records."""
        row = connection.execute("SELECT COUNT(*) AS total FROM audit_logs").fetchone()
        return int(row["total"])

    def count_logs(
        self,
        connection: sqlite3.Connection,
        *,
        action: str | None = None,
        operator_id: str | None = None,
        target_type: str | None = None,
        keyword: str = "",
    ) -> int:
        """Count filtered audit records (used for pagination)."""
        _logs, total = self.list_logs(
            connection,
            action=action,
            operator_id=operator_id,
            target_type=target_type,
            keyword=keyword,
            limit=1,
            offset=0,
        )
        return total
