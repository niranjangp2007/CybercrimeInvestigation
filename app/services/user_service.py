"""Administrator-only user management service for Investigating Officer accounts."""

from __future__ import annotations

from uuid import UUID

from app.core.constants import AuditAction, AuditResult, RoleName
from app.core.exceptions import AuthorizationError, NotFoundError, ValidationError
from app.core.permissions import Permission
from app.database.connection import DatabaseManager
from app.database.repositories.user_repository import UserRepository
from app.models.audit import PageResult
from app.models.user import SessionContext, User
from app.security.authorization import require_permission
from app.security.password_hasher import PasswordManager
from app.services.audit_service import AuditService
from app.services.auth_service import validate_username


class UserService:
    """Backend service for managing Investigating Officer accounts."""

    def __init__(
        self,
        db: DatabaseManager,
        password_manager: PasswordManager,
        audit_service: AuditService | None = None,
        user_repo: UserRepository | None = None,
        *,
        inactivity_timeout_minutes: int = 30,
    ) -> None:
        self._db = db
        self._passwords = password_manager
        self._user_repo = user_repo or UserRepository()
        self._timeout_minutes = inactivity_timeout_minutes
        self._audit = audit_service or AuditService(
            db, inactivity_timeout_minutes=inactivity_timeout_minutes
        )

    def _require_admin_perm(
        self, session: SessionContext | None, permission: Permission
    ) -> SessionContext:
        try:
            return require_permission(
                session,
                permission,
                inactivity_timeout_minutes=self._timeout_minutes,
            )
        except AuthorizationError:
            if session is not None:
                self._audit.record(
                    actor_id=session.user_id,
                    action=AuditAction.UNAUTHORIZED_ACTION,
                    entity_type="user",
                    entity_id=None,
                    result=AuditResult.DENIED,
                    computer_name=session.computer_name,
                    details={"permission": permission.value},
                )
            raise

    def create_investigating_officer(
        self,
        session: SessionContext | None,
        *,
        username: str,
        password: str,
    ) -> User:
        """Create a new Investigating Officer account (Administrator only)."""
        actor = self._require_admin_perm(session, Permission.USER_CREATE_IO)
        clean_username = validate_username(username)
        password_hash = self._passwords.hash_password(password)

        with self._db.transaction() as conn:
            new_user = self._user_repo.create_user(
                conn,
                username=clean_username,
                password_hash=password_hash,
                role=RoleName.INVESTIGATING_OFFICER,
                assigned_by=actor.user_id,
            )
            self._audit.record(
                actor_id=actor.user_id,
                action=AuditAction.IO_USER_CREATED,
                entity_type="user",
                entity_id=str(new_user.id),
                result=AuditResult.SUCCESS,
                computer_name=actor.computer_name,
                details={"role": RoleName.INVESTIGATING_OFFICER.value},
                conn=conn,
            )
            return new_user

    def set_user_active_status(
        self,
        session: SessionContext | None,
        *,
        target_user_id: UUID,
        is_active: bool,
    ) -> User:
        """Activate or deactivate an Investigating Officer account (Administrator only)."""
        actor = self._require_admin_perm(session, Permission.USER_MANAGE_STATUS)
        if target_user_id == actor.user_id:
            raise ValidationError("Administrators cannot deactivate their own account.")

        with self._db.transaction() as conn:
            target = self._user_repo.get_by_id(conn, target_user_id)
            if target is None:
                raise NotFoundError(f"User {target_user_id} was not found.")
            if target.role != RoleName.INVESTIGATING_OFFICER:
                raise AuthorizationError(
                    "Only Investigating Officer accounts can be modified through user management."
                )

            updated = self._user_repo.set_active_status(
                conn, target_user_id, is_active=is_active
            )
            action = (
                AuditAction.IO_USER_ACTIVATED if is_active else AuditAction.IO_USER_DEACTIVATED
            )
            self._audit.record(
                actor_id=actor.user_id,
                action=action,
                entity_type="user",
                entity_id=str(updated.id),
                result=AuditResult.SUCCESS,
                computer_name=actor.computer_name,
                details={"is_active": is_active},
                conn=conn,
            )
            return updated

    def list_users(
        self,
        session: SessionContext | None,
        *,
        role_filter: RoleName | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PageResult[User]:
        """List accounts with pagination (Administrator only)."""
        self._require_admin_perm(session, Permission.USER_LIST)
        with self._db.connection() as conn:
            return self._user_repo.list_users_paginated(
                conn, role_filter=role_filter, page=page, page_size=page_size
            )
