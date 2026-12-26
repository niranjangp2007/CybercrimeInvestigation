"""Immutable SQL migration runner with SHA-256 checksum verification."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.config.settings import DatabaseConfig
from app.core.exceptions import DatabaseError, MigrationIntegrityError

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


@dataclass(frozen=True, slots=True)
class MigrationResult:
    """Summary of a migration run."""

    applied: list[str]
    skipped: list[str]


def compute_migration_checksum(sql_path: Path) -> str:
    """Compute a normalized SHA-256 checksum for an immutable SQL migration file."""
    normalized = sql_path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(normalized).hexdigest()


def run_migrations(
    db_config: DatabaseConfig,
    migrations_dir: Path | None = None,
) -> MigrationResult:
    """Apply pending SQL migrations in version order and verify existing checksums.

    Must run using the ci_migrator role. Aborts immediately if any already-applied
    migration file has a different SHA-256 checksum.
    """
    target_dir = migrations_dir or DEFAULT_MIGRATIONS_DIR
    sql_files = sorted(target_dir.glob("*.sql"))
    if not sql_files:
        raise DatabaseError(f"No SQL migration files found in {target_dir}")

    applied_now: list[str] = []
    skipped: list[str] = []

    try:
        with psycopg.connect(
            db_config.to_conninfo(), row_factory=dict_row, autocommit=False
        ) as conn:
            with conn.transaction():
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version VARCHAR(64) PRIMARY KEY,
                        checksum VARCHAR(64) NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )

            existing_rows = conn.execute(
                "SELECT version, checksum FROM schema_migrations ORDER BY version"
            ).fetchall()
            existing_checksums = {row["version"]: row["checksum"] for row in existing_rows}

            for sql_file in sql_files:
                version = sql_file.stem
                checksum = compute_migration_checksum(sql_file)

                if version in existing_checksums:
                    recorded = existing_checksums[version]
                    if recorded != checksum:
                        raise MigrationIntegrityError(
                            f"Immutable migration '{version}' checksum mismatch: "
                            f"recorded={recorded}, current={checksum}. Aborting migration."
                        )
                    skipped.append(version)
                    continue

                sql_text = sql_file.read_text(encoding="utf-8")
                with conn.transaction():
                    conn.execute(sql_text)
                    conn.execute(
                        """
                        INSERT INTO schema_migrations (version, checksum)
                        VALUES (%s, %s)
                        """,
                        (version, checksum),
                    )
                applied_now.append(version)

        return MigrationResult(applied=applied_now, skipped=skipped)
    except MigrationIntegrityError:
        raise
    except psycopg.Error as exc:
        raise DatabaseError(f"Migration execution failed: {exc}") from exc
