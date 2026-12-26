"""Shared pytest fixtures for unit, UI, and PostgreSQL integration tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from PySide6.QtWidgets import QApplication

from app.config.settings import Settings
from app.database.connection import DatabaseManager
from app.database.migrator import run_migrations
from app.security.password_hasher import PasswordManager
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.case_service import CaseService
from app.services.user_service import UserService


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Provide a single offscreen QApplication instance for PySide6 tests."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(scope="session")
def test_migrator_settings() -> Settings:
    """Settings targeting the separate test database with ci_migrator."""
    prod = Settings.from_env(use_test_db=False, role="app")
    test = Settings.from_env(use_test_db=True, role="migrator")
    if test.db.dbname == prod.db.dbname or "test" not in test.db.dbname.lower():
        raise RuntimeError(
            f"Refusing to run integration tests against non-test DB '{test.db.dbname}'."
        )
    if not test.db.password:
        pytest.fail(
            "Test database password (CI_TEST_MIGRATOR_PASSWORD) is not configured in .env."
        )
    return test


@pytest.fixture(scope="session")
def test_app_settings(test_migrator_settings: Settings) -> Settings:
    """Settings targeting the separate test database with restricted ci_app."""
    app_cfg = Settings.from_env(use_test_db=True, role="app")
    if not app_cfg.db.password:
        pytest.fail(
            "Test runtime password (CI_TEST_DB_PASSWORD) is not configured in .env."
        )
    return app_cfg


@pytest.fixture(scope="session")
def migrated_test_db(test_migrator_settings: Settings) -> Settings:
    """Ensure schema migrations are cleanly applied to the separate test database."""
    run_migrations(test_migrator_settings.db)
    return test_migrator_settings


@pytest.fixture()
def clean_test_db(
    migrated_test_db: Settings, test_app_settings: Settings
) -> Iterator[DatabaseManager]:
    """Reset test tables using migrator role, then yield bounded ci_app DatabaseManager."""
    with (
        psycopg.connect(migrated_test_db.db.to_conninfo(), autocommit=False) as conn,
        conn.transaction(),
    ):
        conn.execute(
            """
            TRUNCATE TABLE
                audit_logs,
                case_status_history,
                case_users,
                cases,
                user_roles,
                app_users
            RESTART IDENTITY CASCADE
            """
        )

    db = DatabaseManager(test_app_settings.db)
    db.open()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def services(clean_test_db: DatabaseManager, test_app_settings: Settings) -> dict[str, object]:
    """Construct service stack bound to the clean test database."""
    pw = PasswordManager.from_config(test_app_settings.security)
    timeout = test_app_settings.security.inactivity_timeout_minutes
    audit = AuditService(clean_test_db, inactivity_timeout_minutes=timeout)
    auth = AuthService(
        clean_test_db, pw, test_app_settings.security, audit_service=audit
    )
    users = UserService(
        clean_test_db, pw, audit_service=audit, inactivity_timeout_minutes=timeout
    )
    cases = CaseService(
        clean_test_db, audit_service=audit, inactivity_timeout_minutes=timeout
    )
    return {
        "db": clean_test_db,
        "pw": pw,
        "audit": audit,
        "auth": auth,
        "users": users,
        "cases": cases,
        "settings": test_app_settings,
    }


@pytest.fixture()
def evidence_dir(tmp_path: Path) -> Path:
    """Create a real existing directory for manual evidence-folder selection tests."""
    folder = tmp_path / "case_evidence_001"
    folder.mkdir()
    return folder
