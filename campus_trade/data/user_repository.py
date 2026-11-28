"""User and verification-code persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from campus_trade.data.mappers import row_to_user
from campus_trade.domain.models import User
from campus_trade.utils import to_iso


class UserRepository:
    """CRUD operations for accounts."""

    def insert(self, connection: sqlite3.Connection, user: User) -> None:
        """Insert a new user row.

        Args:
            connection: Active transaction.
            user: User to persist.
        """
        connection.execute(
            """
            INSERT INTO users (
                user_id, phone, nickname, role, campus, school,
                is_certified, status, created_at, last_login_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user.user_id,
                user.phone,
                user.nickname,
                user.role.value,
                user.campus,
                user.school,
                int(user.is_certified),
                user.status.value,
                to_iso(user.created_at),
                to_iso(user.last_login_at),
            ),
        )

    def get(self, connection: sqlite3.Connection, user_id: str) -> User | None:
        """Fetch a user by primary key.

        Args:
            connection: Active connection.
            user_id: Identifier to look up.

        Returns:
            The user or ``None``.
        """
        row = connection.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row_to_user(row) if row else None

    def get_by_phone(self, connection: sqlite3.Connection, phone: str) -> User | None:
        """Fetch a user by unique phone number."""
        row = connection.execute(
            "SELECT * FROM users WHERE phone = ?", (phone,)
        ).fetchone()
        return row_to_user(row) if row else None

    def update_login(
        self, connection: sqlite3.Connection, user_id: str, moment: datetime
    ) -> None:
        """Record a successful login timestamp."""
        connection.execute(
            "UPDATE users SET last_login_at = ? WHERE user_id = ?",
            (to_iso(moment), user_id),
        )

    def update_certification(
        self,
        connection: sqlite3.Connection,
        user_id: str,
        *,
        campus: str,
        school: str,
        role: str,
    ) -> None:
        """Write campus certification fields and promote the role."""
        connection.execute(
            """
            UPDATE users
               SET campus = ?, school = ?, is_certified = 1, role = ?
             WHERE user_id = ?
            """,
            (campus, school, role, user_id),
        )

    def set_status(
        self, connection: sqlite3.Connection, user_id: str, status: str
    ) -> None:
        """Activate or ban an account."""
        connection.execute(
            "UPDATE users SET status = ? WHERE user_id = ?", (status, user_id)
        )

    def set_role(
        self, connection: sqlite3.Connection, user_id: str, role: str
    ) -> None:
        """Change the role of an account."""
        connection.execute(
            "UPDATE users SET role = ? WHERE user_id = ?", (role, user_id)
        )

    def update_phone(
        self, connection: sqlite3.Connection, user_id: str, phone: str
    ) -> None:
        """Rebind the login phone of an account."""
        connection.execute(
            "UPDATE users SET phone = ? WHERE user_id = ?", (phone, user_id)
        )

    def list_users(
        self,
        connection: sqlite3.Connection,
        *,
        keyword: str = "",
        role: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[User], int]:
        """List accounts for the administrator console.

        Args:
            connection: Active connection.
            keyword: Substring matched against nickname or phone.
            role: Optional role filter.
            status: Optional account status filter.
            limit: Maximum rows.
            offset: Row offset.

        Returns:
            A tuple of users and the total number of matches.
        """
        clauses: list[str] = []
        params: list[object] = []
        if keyword:
            clauses.append("(nickname LIKE ? OR phone LIKE ?)")
            params.extend([f"%{keyword}%", f"%{keyword}%"])
        if role:
            clauses.append("role = ?")
            params.append(role)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = connection.execute(
            f"SELECT COUNT(*) AS total FROM users {where}", params
        ).fetchone()
        rows = connection.execute(
            f"""
            SELECT * FROM users {where}
             ORDER BY created_at DESC
             LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        return [row_to_user(row) for row in rows], int(total_row["total"])

    def count_created_since(
        self, connection: sqlite3.Connection, since: datetime
    ) -> int:
        """Count accounts created at or after a timestamp."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM users WHERE created_at >= ?",
            (to_iso(since),),
        ).fetchone()
        return int(row["total"])

    def count_certified(self, connection: sqlite3.Connection) -> int:
        """Count certified seller accounts."""
        row = connection.execute(
            "SELECT COUNT(*) AS total FROM users WHERE is_certified = 1"
        ).fetchone()
        return int(row["total"])

    def list_by_role(
        self, connection: sqlite3.Connection, role: str
    ) -> list[User]:
        """Return all active accounts with a given role."""
        rows = connection.execute(
            "SELECT * FROM users WHERE role = ? AND status = 'active'",
            (role,),
        ).fetchall()
        return [row_to_user(row) for row in rows]


class VerificationCodeRepository:
    """Persistence of hashed phone verification codes."""

    def insert(
        self,
        connection: sqlite3.Connection,
        *,
        phone: str,
        code_hash: str,
        purpose: str,
        created_at: datetime,
        expires_at: datetime,
    ) -> None:
        """Store a newly issued code."""
        connection.execute(
            """
            INSERT INTO verification_codes
                (phone, code_hash, purpose, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                phone,
                code_hash,
                purpose,
                to_iso(created_at),
                to_iso(expires_at),
            ),
        )

    def count_recent(
        self, connection: sqlite3.Connection, phone: str, since: datetime
    ) -> int:
        """Count codes issued to a phone since a timestamp."""
        row = connection.execute(
            """
            SELECT COUNT(*) AS total
              FROM verification_codes
             WHERE phone = ? AND created_at >= ?
            """,
            (phone, to_iso(since)),
        ).fetchone()
        return int(row["total"])

    def latest(
        self, connection: sqlite3.Connection, phone: str, purpose: str
    ) -> sqlite3.Row | None:
        """Return the newest active code row for a phone."""
        return connection.execute(
            """
            SELECT * FROM verification_codes
             WHERE phone = ? AND purpose = ? AND consumed = 0
             ORDER BY created_at DESC
             LIMIT 1
            """,
            (phone, purpose),
        ).fetchone()

    def mark_consumed(self, connection: sqlite3.Connection, code_id: int) -> None:
        """Mark a code as used so it cannot be replayed."""
        connection.execute(
            "UPDATE verification_codes SET consumed = 1 WHERE code_id = ?",
            (code_id,),
        )

    def increment_attempts(
        self, connection: sqlite3.Connection, code_id: int
    ) -> int:
        """Increment the failed-attempt counter and return the new value."""
        connection.execute(
            "UPDATE verification_codes SET attempts = attempts + 1 WHERE code_id = ?",
            (code_id,),
        )
        row = connection.execute(
            "SELECT attempts FROM verification_codes WHERE code_id = ?", (code_id,)
        ).fetchone()
        return int(row["attempts"]) if row else 0

    def invalidate_phone(
        self, connection: sqlite3.Connection, phone: str, purpose: str
    ) -> None:
        """Invalidate every outstanding code for a phone and purpose."""
        connection.execute(
            """
            UPDATE verification_codes
               SET consumed = 1
             WHERE phone = ? AND purpose = ? AND consumed = 0
            """,
            (phone, purpose),
        )
