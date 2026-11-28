"""User report persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from campus_trade.data.mappers import row_to_report
from campus_trade.domain.models import Report
from campus_trade.utils import to_iso

_REPORT_SELECT = """
SELECT r.report_id,
       r.reporter_id,
       r.target_type,
       r.target_id,
       r.reason,
       r.status,
       r.handled_by,
       r.resolution,
       r.created_at,
       r.handled_at,
       COALESCE(
           r.product_id,
           (SELECT c.product_id
              FROM messages m
              JOIN conversations c ON c.conversation_id = m.conversation_id
             WHERE m.message_id = r.target_id)
       ) AS product_id,
       u.nickname AS reporter_nickname,
       CASE r.target_type
           WHEN 'product' THEN (SELECT p.title FROM products p
                                 WHERE p.product_id = r.target_id)
           WHEN 'message' THEN (SELECT m.content FROM messages m
                                 WHERE m.message_id = r.target_id)
           WHEN 'user' THEN (SELECT u2.nickname FROM users u2
                              WHERE u2.user_id = r.target_id)
           ELSE NULL
       END AS target_summary
  FROM reports r
  JOIN users u ON u.user_id = r.reporter_id
"""


class ReportRepository:
    """Queries and handling state for reports."""

    def insert(self, connection: sqlite3.Connection, report: Report) -> None:
        """Insert a new report."""
        connection.execute(
            """
            INSERT INTO reports (
                report_id, reporter_id, target_type, target_id, product_id,
                reason, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report.report_id,
                report.reporter_id,
                report.target_type.value,
                report.target_id,
                report.product_id,
                report.reason,
                report.status.value,
                to_iso(report.created_at),
            ),
        )

    def get(self, connection: sqlite3.Connection, report_id: str) -> Report | None:
        """Fetch a report with display context."""
        row = connection.execute(
            f"{_REPORT_SELECT} WHERE r.report_id = ?", (report_id,)
        ).fetchone()
        return row_to_report(row) if row else None

    def list_reports(
        self,
        connection: sqlite3.Connection,
        *,
        status: str | None = None,
        target_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Report], int]:
        """List reports for the moderation console."""
        clauses: list[str] = []
        params: list[object] = []
        if status:
            clauses.append("r.status = ?")
            params.append(status)
        if target_type:
            clauses.append("r.target_type = ?")
            params.append(target_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        count_row = connection.execute(
            f"SELECT COUNT(*) AS total FROM reports r {where}", params
        ).fetchone()
        rows = connection.execute(
            f"""
            {_REPORT_SELECT} {where}
             ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END,
                      r.created_at DESC
             LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        return [row_to_report(row) for row in rows], int(count_row["total"])

    def update_handling(
        self,
        connection: sqlite3.Connection,
        report_id: str,
        *,
        status: str,
        handled_by: str,
        resolution: str,
        moment: datetime,
    ) -> bool:
        """Record the outcome of a report."""
        cursor = connection.execute(
            """
            UPDATE reports
               SET status = ?, handled_by = ?, resolution = ?, handled_at = ?
             WHERE report_id = ? AND status = 'pending'
            """,
            (status, handled_by, resolution, to_iso(moment), report_id),
        )
        return cursor.rowcount == 1

    def count_pending(self, connection: sqlite3.Connection) -> int:
        """Count unhandled reports."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM reports WHERE status = 'pending'"
        ).fetchone()
        return int(row["total"])

    def count_by_target(
        self, connection: sqlite3.Connection, target_id: str
    ) -> int:
        """Count reports filed against one object."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM reports WHERE target_id = ?", (target_id,)
        ).fetchone()
        return int(row["total"])

    def find_pending(
        self,
        connection: sqlite3.Connection,
        *,
        reporter_id: str,
        target_type: str,
        target_id: str,
    ) -> Report | None:
        """Find an unhandled report by the same user for the same object."""
        row = connection.execute(
            """
            SELECT report_id FROM reports
             WHERE reporter_id = ? AND target_type = ? AND target_id = ?
               AND status = 'pending'
             LIMIT 1
            """,
            (reporter_id, target_type, target_id),
        ).fetchone()
        if not row:
            return None
        return self.get(connection, str(row["report_id"]))
