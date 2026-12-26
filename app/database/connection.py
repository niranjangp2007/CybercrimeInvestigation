"""PostgreSQL 18 connection pooling and transaction management using psycopg_pool."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config.settings import DatabaseConfig
from app.core.exceptions import DatabaseError


class DatabaseManager:
    """Manages a bounded psycopg_pool.ConnectionPool and transaction scopes."""

    def __init__(self, config: DatabaseConfig) -> None:
        self._config = config
        self._pool: ConnectionPool | None = None

    def open(self) -> None:
        """Initialize the bounded connection pool."""
        if self._pool is not None:
            return
        try:
            self._pool = ConnectionPool(
                conninfo=self._config.to_conninfo(),
                min_size=self._config.pool_min_size,
                max_size=self._config.pool_max_size,
                kwargs={"row_factory": dict_row, "autocommit": False},
                open=True,
                timeout=10.0,
            )
            self._pool.wait(timeout=10.0)
        except Exception as exc:
            self._pool = None
            raise DatabaseError(f"Failed to initialize database connection pool: {exc}") from exc

    def close(self) -> None:
        """Close all pooled database connections."""
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def _ensure_pool(self) -> ConnectionPool:
        if self._pool is None:
            self.open()
        assert self._pool is not None
        return self._pool

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        """Borrow a connection from the pool for read or explicit transaction work."""
        pool = self._ensure_pool()
        try:
            with pool.connection() as conn:
                yield conn
        except psycopg.Error as exc:
            raise DatabaseError(f"Database operation failed: {exc}") from exc

    @contextmanager
    def transaction(self) -> Iterator[psycopg.Connection]:
        """Execute work inside a single ACID transaction with automatic rollback on error."""
        with self.connection() as conn, conn.transaction():
            yield conn

    def check_connectivity(self) -> bool:
        """Verify PostgreSQL connectivity with a minimal query."""
        with self.connection() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)
