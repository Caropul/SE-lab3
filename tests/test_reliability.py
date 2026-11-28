"""Reliability tests: backup and transactional rollback (REQ-021)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from campus_trade.services.context import AppContext
from campus_trade.utils import new_id, utcnow


def test_database_backup_is_readable(ctx: AppContext) -> None:
    """An online backup contains the same committed data."""
    destination = Path(".tmp") / "backup-test" / f"{new_id('bkp')}.db"
    path = ctx.db.backup(destination)
    assert path.is_file()
    connection = sqlite3.connect(str(path))
    try:
        count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        connection.close()
    with ctx.db.reader() as source:
        expected = source.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    assert count == expected
    path.unlink()


def test_failed_transaction_rolls_back(ctx: AppContext, buyer) -> None:
    """An exception inside a transaction leaves no partial data."""
    with ctx.db.reader() as connection:
        before = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    try:
        with ctx.db.transaction() as connection:
            connection.execute(
                "INSERT INTO users (user_id, phone, nickname, role, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    new_id("usr"),
                    "13977770000",
                    "回滚用户",
                    "buyer",
                    "active",
                    utcnow().isoformat(),
                ),
            )
            raise RuntimeError("simulated failure")
    except RuntimeError:
        pass
    with ctx.db.reader() as connection:
        after = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        orphan = connection.execute(
            "SELECT 1 FROM users WHERE phone = '13977770000'"
        ).fetchone()
    assert before == after
    assert orphan is None
    assert buyer.user_id


def test_foreign_keys_are_enforced(ctx: AppContext) -> None:
    """Reservations cannot reference a missing buyer or product."""
    connection = ctx.db.connect()
    try:
        with connection:
            connection.execute("PRAGMA foreign_keys = ON")
            try:
                connection.execute(
                    "INSERT INTO reservations "
                    "(reservation_id, product_id, buyer_id, status, note, created_at, updated_at) "
                    "VALUES ('rsv_bad', 'missing', 'missing', 'pending', '', ?, ?)",
                    (utcnow().isoformat(), utcnow().isoformat()),
                )
            except sqlite3.IntegrityError:
                return
            raise AssertionError("foreign key violation was not rejected")
    finally:
        connection.close()
