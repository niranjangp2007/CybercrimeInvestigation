"""Authentication, lockout enforcement, logout, and one-time admin bootstrap service."""

from __future__ import annotations

import re

from app.config.settings import SecurityConfig
from app.core.constants import AuditAction, AuditResult, RoleName
from app.core.exceptions import (
    AuthenticationError,
    BootstrapError,
    ValidationError,
)
from app.database.connection import DatabaseManager
from app.database.repositories.user_repository import UserRepository
from app.models.user import SessionContext, User
from app.security.authentication import (
    compute_lockout_until,
    get_computer_name,
    is_account_locked,
    utc_now,
)
from app.security.password_hasher import PasswordManager
from app.services.audit_service import AuditService

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,100}$")
GENERIC_LOGIN_ERROR = "Invalid username or password."
ADMIN_BOOTSTRAP_LOCK_KEY = 48201941


def validate_username(username: str) -> str:
    """Validate and normalize a login username."""
    cleaned = username.strip()
    if not USERNAME_PATTERN.fullmatch(cleaned):
        raise ValidationError(
            "Username must be 3-100 characters using letters, digits, '.', '_', or '-'."
        )
    return cleaned


class AuthService:
    """Handles login, logout, password hash upgrades, lockout, and first-admin bootstrap."""

    def __init__(
        self,
        db: DatabaseManager,
        password_manager: PasswordManager,
        security_config: SecurityConfig,
        audit_service: AuditService | None = None,
        user_repo: UserRepository | None = None,
    ) -> None:
        self._db = db
        self._passwords = password_manager
        self._security = security_config
        self._user_repo = user_repo or UserRepository()
        self._audit = audit_service or AuditService(
            db, inactivity_timeout_minutes=security_config.inactivity_timeout_minutes
        )

    def admin_exists(self) -> bool:
        """Return True if an Administrator account already exists."""
        with self._db.connection() as conn:
            return self._user_repo.any_admin_exists(conn)

    def bootstrap_admin(self, *, username: str, password: str) -> User:
        """Create the initial Administrator account once; refuse if one already exists."""
        clean_username = validate_username(username)
        password_hash = self._passwords.hash_password(password)
        host = get_computer_name()

        with self._db.transaction() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (ADMIN_BOOTSTRAP_LOCK_KEY,))
            if self._user_repo.any_admin_exists(conn):
                raise BootstrapError(
                    "An Administrator account already exists. Initial bootstrap is disabled."
                )

            admin_user = self._user_repo.create_user(
                conn,
                username=clean_username,
                password_hash=password_hash,
                role=RoleName.ADMINISTRATOR,
                assigned_by=None,
            )
            self._audit.record(
                actor_id=admin_user.id,
                action=AuditAction.ADMIN_BOOTSTRAP,
                entity_type="user",
                entity_id=str(admin_user.id),
                result=AuditResult.SUCCESS,
                computer_name=host,
                details={"role": RoleName.ADMINISTRATOR.value},
                conn=conn,
            )
            return admin_user

    def login(
        self, username: str, password: str, *, computer_name: str | None = None
    ) -> SessionContext:
        """Authenticate a user with generic error messages and brute-force lockout."""
        clean_username = username.strip()
        host = computer_name or get_computer_name()
        if not clean_username or not password:
            raise ValidationError("Username and password are required.")

        now = utc_now()
        with self._db.transaction() as conn:
            auth_record = self._user_repo.get_auth_by_username(conn, clean_username)
            if auth_record is None:
                self._passwords.verify_dummy(password)
                self._audit.record(
                    actor_id=None,
                    action=AuditAction.LOGIN_FAILED,
                    entity_type="user",
                    entity_id=None,
                    result=AuditResult.FAILURE,
                    computer_name=host,
                    details={"reason": "invalid_credentials"},
                    conn=conn,
                )
                raise AuthenticationError(GENERIC_LOGIN_ERROR)

            user = auth_record.user
            if not user.is_active:
                self._passwords.verify_dummy(password)
                self._audit.record(
                    actor_id=user.id,
                    action=AuditAction.LOGIN_FAILED,
                    entity_type="user",
                    entity_id=str(user.id),
                    result=AuditResult.DENIED,
                    computer_name=host,
                    details={"reason": "account_inactive"},
                    conn=conn,
                )
                raise AuthenticationError(GENERIC_LOGIN_ERROR)

            if is_account_locked(user.locked_until, now=now):
                self._passwords.verify_dummy(password)
                self._audit.record(
                    actor_id=user.id,
                    action=AuditAction.LOGIN_FAILED,
                    entity_type="user",
                    entity_id=str(user.id),
                    result=AuditResult.DENIED,
                    computer_name=host,
                    details={"reason": "account_locked"},
                    conn=conn,
                )
                raise AuthenticationError(GENERIC_LOGIN_ERROR)

            if not self._passwords.verify_password(auth_record.password_hash, password):
                next_attempts = user.failed_login_attempts + 1
                lock_until = compute_lockout_until(
                    new_failed_attempts=next_attempts,
                    max_failed_logins=self._security.max_failed_logins,
                    lockout_minutes=self._security.lockout_minutes,
                    now=now,
                )
                self._user_repo.record_failed_login(conn, user.id, locked_until=lock_until)
                self._audit.record(
                    actor_id=user.id,
                    action=AuditAction.LOGIN_FAILED,
                    entity_type="user",
                    entity_id=str(user.id),
                    result=AuditResult.FAILURE,
                    computer_name=host,
                    details={
                        "reason": "invalid_credentials",
                        "failed_attempts": next_attempts,
                        "locked": lock_until is not None,
                    },
                    conn=conn,
                )
                raise AuthenticationError(GENERIC_LOGIN_ERROR)

            # Successful login: reset failure counter and upgrade Argon2id hash if needed.
            self._user_repo.reset_login_failures(conn, user.id)
            if self._passwords.needs_rehash(auth_record.password_hash):
                upgraded_hash = self._passwords.hash_password(password)
                self._user_repo.update_password_hash(conn, user.id, upgraded_hash)

            self._audit.record(
                actor_id=user.id,
                action=AuditAction.LOGIN_SUCCESS,
                entity_type="user",
                entity_id=str(user.id),
                result=AuditResult.SUCCESS,
                computer_name=host,
                details={"role": user.role.value},
                conn=conn,
            )

        return SessionContext(
            user_id=user.id,
            username=user.username,
            role=user.role,
            authenticated_at=now,
            last_activity_at=now,
            computer_name=host,
            is_active_session=True,
        )

    def logout(self, session: SessionContext | None, *, timed_out: bool = False) -> None:
        """Invalidate session and record logout or inactivity timeout."""
        if session is None or not session.is_active_session:
            return
        session.is_active_session = False
        action = AuditAction.SESSION_TIMEOUT if timed_out else AuditAction.LOGOUT
        self._audit.record(
            actor_id=session.user_id,
            action=action,
            entity_type="session",
            entity_id=str(session.user_id),
            result=AuditResult.SUCCESS,
            computer_name=session.computer_name,
            details={"reason": "inactivity_timeout" if timed_out else "user_logout"},
        )
