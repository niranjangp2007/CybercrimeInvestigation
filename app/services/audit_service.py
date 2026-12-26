"""Append-only audit logging service and administrator log viewer."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg

from app.core.constants import AuditAction, AuditResult
from app.core.exceptions import AuthorizationError
from app.core.permissions import Permission
from app.database.connection import DatabaseManager
from app.database.repositories.audit_repository import AuditRepository
from app.models.audit import AuditLogRecord, PageResult
from app.models.user import SessionContext
from app.security.authentication import get_computer_name
from app.security.authorization import require_permission


class AuditService:
    """Writes append-only audit records and enforces admin-only log retrieval."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_repo: AuditRepository | None = None,
        *,
        inactivity_timeout_minutes: int = 30,
    ) -> None:
        self._db = db
        self._audit_repo = audit_repo or AuditRepository()
        self._timeout_minutes = inactivity_timeout_minutes

    def record(
        self,
        *,
        actor_id: UUID | None,
        action: AuditAction | str,
        entity_type: str,
        entity_id: str | None,
        result: AuditResult,
        computer_name: str | None = None,
        details: dict[str, Any] | None = None,
        conn: psycopg.Connection | None = None,
    ) -> AuditLogRecord:
        """Record an audit entry, joining an existing transaction when conn is supplied."""
        host = computer_name or get_computer_name()
        if conn is not None:
            return self._audit_repo.insert_log(
                conn,
                actor_id=actor_id,
                action=action,
                computer_name=host,
                entity_type=entity_type,
                entity_id=entity_id,
                result=result,
                details=details,
            )

        with self._db.transaction() as tx_conn:
            return self._audit_repo.insert_log(
                tx_conn,
                actor_id=actor_id,
                action=action,
                computer_name=host,
                entity_type=entity_type,
                entity_id=entity_id,
                result=result,
                details=details,
            )

    def list_audit_logs(
        self,
        session: SessionContext | None,
        *,
        action_filter: str | None = None,
        result_filter: AuditResult | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PageResult[AuditLogRecord]:
        """Return paginated audit records for Administrators only."""
        try:
            require_permission(
                session,
                Permission.AUDIT_VIEW,
                inactivity_timeout_minutes=self._timeout_minutes,
            )
        except AuthorizationError:
            if session is not None:
                self.record(
                    actor_id=session.user_id,
                    action=AuditAction.UNAUTHORIZED_ACTION,
                    entity_type="audit_log",
                    entity_id=None,
                    result=AuditResult.DENIED,
                    computer_name=session.computer_name,
                    details={"permission": Permission.AUDIT_VIEW.value},
                )
            raise

        with self._db.connection() as conn:
            return self._audit_repo.list_paginated(
                conn,
                action_filter=action_filter,
                result_filter=result_filter,
                page=page,
                page_size=page_size,
            )
