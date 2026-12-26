"""Integration tests for PostgreSQL connectivity, immutable migrations, and rollback."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from app.core.exceptions import MigrationIntegrityError
from app.database.connection import DatabaseManager
from app.database.migrator import run_migrations
from app.models.case import CaseCreateRequest


def test_database_connectivity(clean_test_db: DatabaseManager) -> None:
    assert clean_test_db.check_connectivity() is True


def test_migration_checksum_mismatch_aborts(
    tmp_path: Path, migrated_test_db, test_migrator_settings
) -> None:
    # Copy real migrations into temp dir and tamper with 001_initial_schema.sql
    src_dir = Path("app/database/migrations")
    for sql_file in sorted(src_dir.glob("*.sql")):
        (tmp_path / sql_file.name).write_text(
            sql_file.read_text(encoding="utf-8"), encoding="utf-8"
        )

    tampered = tmp_path / "001_initial_schema.sql"
    tampered.write_text(
        tampered.read_text(encoding="utf-8") + "\n-- tampered\n", encoding="utf-8"
    )

    with pytest.raises(MigrationIntegrityError, match="checksum mismatch"):
        run_migrations(test_migrator_settings.db, migrations_dir=tmp_path)


def test_transaction_rollback_leaves_no_partial_rows(
    clean_test_db: DatabaseManager, services, evidence_dir: Path
) -> None:
    auth = services["auth"]
    users = services["users"]
    admin = auth.bootstrap_admin(username="admin_tx", password="AdminPassword!2026")
    admin_session = auth.login("admin_tx", "AdminPassword!2026")
    io_user = users.create_investigating_officer(
        admin_session, username="io_tx", password="OfficerPassword!2026"
    )

    with pytest.raises(RuntimeError, match="forced rollback"), clean_test_db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO cases (
                crime_number, incident_date, police_station, district,
                description, status, evidence_folder_path,
                evidence_folder_assigned_by, created_by
            )
            VALUES ('ROLLBACK-1', CURRENT_DATE, 'PS', 'Dist', 'Desc', 'OPEN', %s, %s, %s)
            """,
            (str(evidence_dir), io_user.id, io_user.id),
        )
        raise RuntimeError("forced rollback")

    with clean_test_db.connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM cases WHERE crime_number = 'ROLLBACK-1'"
        ).fetchone()
        assert row is not None and row["cnt"] == 0
    assert admin.id != io_user.id
    # Ensure CaseCreateRequest symbol stays exercised
    assert CaseCreateRequest.__name__ == "CaseCreateRequest"


def test_ci_app_cannot_update_or_delete_audit_logs(
    clean_test_db: DatabaseManager, services
) -> None:
    auth = services["auth"]
    auth.bootstrap_admin(username="admin_perm", password="AdminPassword!2026")

    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        clean_test_db.transaction() as conn,
    ):
        conn.execute("DELETE FROM audit_logs")

    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        clean_test_db.transaction() as conn,
    ):
        conn.execute("UPDATE audit_logs SET result = 'FAILURE'")
