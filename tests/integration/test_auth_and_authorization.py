"""Integration tests for authentication, lockout, bootstrap, and role enforcement."""

from __future__ import annotations

import psycopg
import pytest

from app.core.constants import AuditAction, RoleName
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    BootstrapError,
    ConflictError,
)
from app.database.connection import DatabaseManager
from app.security.password_hasher import PasswordManager


def test_admin_bootstrap_once_only_and_login_flow(services) -> None:
    auth = services["auth"]
    audit = services["audit"]

    admin = auth.bootstrap_admin(username="chief_admin", password="ChiefAdminPass!2026")
    assert admin.role == RoleName.ADMINISTRATOR

    with pytest.raises(BootstrapError):
        auth.bootstrap_admin(username="second_admin", password="SecondAdminPass!2026")

    # Wrong password -> generic error
    with pytest.raises(AuthenticationError, match="Invalid username or password"):
        auth.login("chief_admin", "WrongPassword!2026")

    # Unknown account -> identical generic error
    with pytest.raises(AuthenticationError, match="Invalid username or password"):
        auth.login("nonexistent_user", "WrongPassword!2026")

    # Correct password succeeds
    session = auth.login("chief_admin", "ChiefAdminPass!2026")
    assert session.role == RoleName.ADMINISTRATOR
    auth.logout(session)

    logs = audit.list_audit_logs(auth.login("chief_admin", "ChiefAdminPass!2026"))
    actions = {str(r.action) for r in logs.items}
    assert AuditAction.ADMIN_BOOTSTRAP.value in actions
    assert AuditAction.LOGIN_FAILED.value in actions
    assert AuditAction.LOGIN_SUCCESS.value in actions
    assert AuditAction.LOGOUT.value in actions


def test_inactive_account_and_lockout_protection(services) -> None:
    auth = services["auth"]
    users = services["users"]

    auth.bootstrap_admin(username="sys_admin", password="SysAdminPass!2026")
    admin_session = auth.login("sys_admin", "SysAdminPass!2026")

    io_user = users.create_investigating_officer(
        admin_session, username="io_one", password="OfficerPass!2026"
    )
    assert io_user.role == RoleName.INVESTIGATING_OFFICER

    # Deactivate IO and verify login denied with generic message
    deactivated = users.set_user_active_status(
        admin_session, target_user_id=io_user.id, is_active=False
    )
    assert deactivated.is_active is False
    with pytest.raises(AuthenticationError, match="Invalid username or password"):
        auth.login("io_one", "OfficerPass!2026")

    # Reactivate and test repeated failed login lockout (5 failures)
    users.set_user_active_status(admin_session, target_user_id=io_user.id, is_active=True)
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            auth.login("io_one", "BadPassword!999")

    # Even valid password must be blocked while locked
    with pytest.raises(AuthenticationError, match="Invalid username or password"):
        auth.login("io_one", "OfficerPass!2026")


def test_password_hash_upgrades_on_login(
    clean_test_db: DatabaseManager, services, test_app_settings
) -> None:
    auth = services["auth"]
    auth.bootstrap_admin(username="upgrade_admin", password="UpgradePass!2026")

    # Replace stored hash with baseline (time=2) while verifying stronger config (time=3)
    with clean_test_db.connection() as conn:
        before = conn.execute(
            "SELECT password_hash FROM app_users WHERE username = 'upgrade_admin'"
        ).fetchone()
    assert before is not None

    from app.services.auth_service import AuthService

    stronger_pm = PasswordManager(memory_cost=19456, time_cost=3, parallelism=1)
    stronger_auth = AuthService(clean_test_db, stronger_pm, test_app_settings.security)
    stronger_auth.login("upgrade_admin", "UpgradePass!2026")

    with clean_test_db.connection() as conn:
        after = conn.execute(
            "SELECT password_hash FROM app_users WHERE username = 'upgrade_admin'"
        ).fetchone()
    assert after is not None
    assert after["password_hash"] != before["password_hash"]
    assert "t=3" in after["password_hash"]


def test_single_role_per_user_and_io_restricted_from_admin_ops(
    clean_test_db: DatabaseManager, services
) -> None:
    auth = services["auth"]
    users = services["users"]
    audit = services["audit"]

    auth.bootstrap_admin(username="admin_r", password="AdminPassword!2026")
    admin_session = auth.login("admin_r", "AdminPassword!2026")
    io_user = users.create_investigating_officer(
        admin_session, username="io_r", password="OfficerPassword!2026"
    )
    io_session = auth.login("io_r", "OfficerPassword!2026")

    # IO cannot create accounts or view audit logs
    with pytest.raises(AuthorizationError):
        users.create_investigating_officer(
            io_session, username="io_rogue", password="RoguePassword!2026"
        )
    with pytest.raises(AuthorizationError):
        audit.list_audit_logs(io_session)

    # DB enforces UNIQUE(user_id) on user_roles
    with pytest.raises(ConflictError):
        users.create_investigating_officer(
            admin_session, username="io_r", password="OfficerPassword!2026"
        )
    with pytest.raises(psycopg.errors.UniqueViolation), clean_test_db.transaction() as conn:
        role_row = conn.execute(
            "SELECT id FROM roles WHERE name = 'ADMINISTRATOR'"
        ).fetchone()
        assert role_row is not None
        conn.execute(
            "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s)",
            (io_user.id, role_row["id"]),
        )
