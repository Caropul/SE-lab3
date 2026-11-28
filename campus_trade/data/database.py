"""SQLite connection management.

SQLite runs in WAL mode with a busy timeout so that concurrent reservation
confirmations (REQ-015) serialise instead of failing with "database is locked".
Every write goes through ``BEGIN IMMEDIATE`` which acquires the write lock up
front and makes check-then-update sequences atomic.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class Database:
    """Owns the SQLite file and hands out short-lived connections."""

    def __init__(self, db_path: str | Path) -> None:
        """Store the database location.

        Args:
            db_path: Path of the SQLite database file.
        """
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        """Open a configured connection.

        Returns:
            A connection with row access by column name, foreign keys enabled
            and a ten second busy timeout.
        """
        connection = sqlite3.connect(
            str(self.path),
            timeout=15.0,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        return connection

    def initialize(self) -> None:
        """Create the schema when it is missing.

        The schema script is idempotent (``IF NOT EXISTS``) so it can safely
        run on every application start.
        """
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self.connect() as connection:
            connection.executescript(sql)

    @contextmanager
    def transaction(self, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        """Run a unit of work inside a write transaction.

        Args:
            immediate: When true, acquire the reserved write lock immediately,
                preventing lost updates between concurrent services.

        Yields:
            The transactional connection.

        Raises:
            Exception: Re-raised after the transaction has been rolled back.
        """
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def reader(self) -> Iterator[sqlite3.Connection]:
        """Run read-only queries on a dedicated connection.

        Yields:
            A connection that is always closed afterwards.
        """
        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    def table_exists(self, name: str) -> bool:
        """Check whether a table exists (used by smoke tests).

        Args:
            name: Table name.

        Returns:
            True when the table is present.
        """
        with self.reader() as connection:
            row = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (name,),
            ).fetchone()
        return row is not None

    def backup(self, destination: str | Path) -> Path:
        """Create a consistent online backup of the database (REQ-021).

        SQLite's backup API copies pages while the application may still be
        running, which is safer than copying the file by hand.

        Args:
            destination: Target ``.db`` file path.

        Returns:
            The resolved backup path.

        Raises:
            OSError: If the destination cannot be written.
        """
        target_path = Path(destination).resolve()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        source = self.connect()
        target = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
            target.commit()
        finally:
            target.close()
            source.close()
        return target_path
