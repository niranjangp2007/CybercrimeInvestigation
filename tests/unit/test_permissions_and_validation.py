"""Unit tests for RBAC separation, session timeout, config validation, and folder rules."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from app.config.settings import DatabaseConfig, SecurityConfig
from app.core.constants import RoleName
from app.core.exceptions import (
    AuthorizationError,
    ConfigurationError,
    SessionExpiredError,
    ValidationError,
)
from app.core.permissions import Permission, has_permission
from app.models.case import CaseCreateRequest
from app.models.user import SessionContext, User
from app.security.authentication import SessionManager, compute_lockout_until, utc_now
from app.security.authorization import require_permission
from app.services.ai_boundary import InvestigationToolGateway
from app.services.case_service import validate_case_request, validate_existing_evidence_folder


def _make_session(role: RoleName) -> SessionContext:
    now = utc_now()
    return SessionContext(
        user_id=uuid4(),
        username="tester",
        role=role,
        authenticated_at=now,
        last_activity_at=now,
        computer_name="WORKSTATION-01",
    )


def test_strict_role_permission_separation() -> None:
    assert has_permission(RoleName.INVESTIGATING_OFFICER, Permission.CASE_CREATE)
    assert has_permission(RoleName.INVESTIGATING_OFFICER, Permission.CASE_VIEW_AUTHORIZED)
    assert has_permission(RoleName.INVESTIGATING_OFFICER, Permission.CASE_REOPEN)
    assert not has_permission(RoleName.INVESTIGATING_OFFICER, Permission.USER_CREATE_IO)
    assert not has_permission(RoleName.INVESTIGATING_OFFICER, Permission.AUDIT_VIEW)
    assert not has_permission(RoleName.INVESTIGATING_OFFICER, Permission.CASE_ANONYMISE)

    assert has_permission(RoleName.ADMINISTRATOR, Permission.USER_CREATE_IO)
    assert has_permission(RoleName.ADMINISTRATOR, Permission.USER_MANAGE_STATUS)
    assert has_permission(RoleName.ADMINISTRATOR, Permission.AUDIT_VIEW)
    assert has_permission(RoleName.ADMINISTRATOR, Permission.CASE_ANONYMISE)
    assert not has_permission(RoleName.ADMINISTRATOR, Permission.CASE_CREATE)
    assert not has_permission(RoleName.ADMINISTRATOR, Permission.CASE_VIEW_AUTHORIZED)
    assert not has_permission(RoleName.ADMINISTRATOR, Permission.CASE_REOPEN)
    assert not has_permission(RoleName.ADMINISTRATOR, Permission.AI_INVESTIGATION_ASSIST)


def test_session_inactivity_timeout_expires() -> None:
    mgr = SessionManager(inactivity_timeout_minutes=30)
    now = utc_now()
    user = User(
        id=uuid4(),
        username="io_user",
        role=RoleName.INVESTIGATING_OFFICER,
        is_active=True,
        failed_login_attempts=0,
        locked_until=None,
        created_at=now,
        updated_at=now,
    )
    session = mgr.start_session(user)
    start_ts = session.last_activity_at
    assert mgr.check_active(start_ts + timedelta(minutes=29)).user_id == user.id

    with pytest.raises(SessionExpiredError):
        mgr.check_active(start_ts + timedelta(minutes=30))
    assert session.is_active_session is False


def test_lockout_computation() -> None:
    now = utc_now()
    assert compute_lockout_until(
        new_failed_attempts=4, max_failed_logins=5, lockout_minutes=15, now=now
    ) is None
    locked = compute_lockout_until(
        new_failed_attempts=5, max_failed_logins=5, lockout_minutes=15, now=now
    )
    assert locked == now + timedelta(minutes=15)


def test_evidence_folder_must_exist_and_is_never_created(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist"
    with pytest.raises(ValidationError, match="does not exist"):
        validate_existing_evidence_folder(str(missing))
    assert not missing.exists()

    file_path = tmp_path / "not_a_dir.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(ValidationError, match="valid directory"):
        validate_existing_evidence_folder(str(file_path))

    valid_dir = tmp_path / "evidence_ok"
    valid_dir.mkdir()
    req = CaseCreateRequest(
        crime_number="Cr.10/2026",
        incident_date=date.today(),
        police_station="Cyber Wing",
        district="Chennai",
        description="Phishing complaint",
        evidence_folder_path=str(valid_dir),
    )
    validated = validate_case_request(req)
    assert validated.evidence_folder_path == str(valid_dir.resolve())


def test_database_config_restricts_to_localhost() -> None:
    cfg = DatabaseConfig(
        host="192.168.1.50",
        port=5432,
        dbname="cybercrime_investigation",
        user="ci_app",
        password="secret",
    )
    with pytest.raises(ConfigurationError, match="localhost"):
        cfg.validate()

    sec = SecurityConfig(argon2_memory_kib=1024)
    with pytest.raises(ConfigurationError, match="19456"):
        sec.validate()


def test_ai_and_anonymisation_boundaries_enforce_roles() -> None:
    gateway = InvestigationToolGateway()
    io_session = _make_session(RoleName.INVESTIGATING_OFFICER)
    admin_session = _make_session(RoleName.ADMINISTRATOR)

    assert gateway.verify_ai_invocation_allowed(io_session).role == RoleName.INVESTIGATING_OFFICER
    with pytest.raises(AuthorizationError):
        gateway.verify_ai_invocation_allowed(admin_session)

    assert gateway.verify_anonymisation_allowed(admin_session).role == RoleName.ADMINISTRATOR
    with pytest.raises(AuthorizationError):
        gateway.verify_anonymisation_allowed(io_session)

    with pytest.raises(AuthorizationError):
        require_permission(admin_session, Permission.CASE_VIEW_AUTHORIZED)
