"""Backend case management service with strict IO authorization and folder validation."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import UUID

from app.core.constants import AuditAction, AuditResult, CaseStatus
from app.core.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.core.permissions import Permission
from app.database.connection import DatabaseManager
from app.database.repositories.case_repository import CaseRepository
from app.models.audit import PageResult
from app.models.case import (
    Case,
    CaseActivitySummary,
    CaseCreateRequest,
    CaseStatusHistoryEntry,
    DuplicateCrimeWarning,
)
from app.models.user import SessionContext
from app.security.authorization import require_permission
from app.services.audit_service import AuditService


def validate_existing_evidence_folder(folder_path: str) -> str:
    """Validate that an evidence folder was manually selected and already exists.

    Never creates or auto-assigns folders.
    """
    raw = folder_path.strip()
    if not raw:
        raise ValidationError("An existing evidence folder must be manually selected.")
    candidate = Path(raw).expanduser()
    if not candidate.exists() or not candidate.is_dir():
        raise ValidationError(
            "Selected evidence folder does not exist or is not a valid directory."
        )
    return str(candidate.resolve())


def validate_case_request(request: CaseCreateRequest) -> CaseCreateRequest:
    """Validate mandatory case fields and existing evidence folder."""
    crime_number = request.crime_number.strip()
    police_station = request.police_station.strip()
    district = request.district.strip()
    description = request.description.strip()

    if not crime_number:
        raise ValidationError("Crime number is required.")
    if len(crime_number) > 100:
        raise ValidationError("Crime number must not exceed 100 characters.")
    if not isinstance(request.incident_date, date):
        raise ValidationError("Incident date is required.")
    if request.incident_date > date.today():
        raise ValidationError("Incident date cannot be in the future.")
    if not police_station:
        raise ValidationError("Police station is required.")
    if len(police_station) > 150:
        raise ValidationError("Police station must not exceed 150 characters.")
    if not district:
        raise ValidationError("District is required.")
    if len(district) > 150:
        raise ValidationError("District must not exceed 150 characters.")
    if not description:
        raise ValidationError("Case description is required.")

    resolved_folder = validate_existing_evidence_folder(request.evidence_folder_path)
    return CaseCreateRequest(
        crime_number=crime_number,
        incident_date=request.incident_date,
        police_station=police_station,
        district=district,
        description=description,
        evidence_folder_path=resolved_folder,
    )


class CaseService:
    """Enforces IO-only access, case_users membership, status history, and auditing."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService | None = None,
        case_repo: CaseRepository | None = None,
        *,
        inactivity_timeout_minutes: int = 30,
    ) -> None:
        self._db = db
        self._case_repo = case_repo or CaseRepository()
        self._timeout_minutes = inactivity_timeout_minutes
        self._audit = audit_service or AuditService(
            db, inactivity_timeout_minutes=inactivity_timeout_minutes
        )

    def _require_io_perm(
        self,
        session: SessionContext | None,
        permission: Permission,
        *,
        entity_id: str | None = None,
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
                    entity_type="case",
                    entity_id=entity_id,
                    result=AuditResult.DENIED,
                    computer_name=session.computer_name,
                    details={"permission": permission.value},
                )
            raise

    def check_duplicate_crime_number(
        self,
        session: SessionContext | None,
        *,
        crime_number: str,
        police_station: str,
    ) -> DuplicateCrimeWarning:
        """Check whether the crime number already exists so the UI can warn the IO."""
        self._require_io_perm(session, Permission.CASE_CREATE)
        cleaned_crime = crime_number.strip()
        if not cleaned_crime:
            return DuplicateCrimeWarning(crime_number="", match_count=0, same_station_count=0)

        with self._db.connection() as conn:
            total, same_station = self._case_repo.count_by_crime_number(
                conn, crime_number=cleaned_crime, police_station=police_station
            )
        return DuplicateCrimeWarning(
            crime_number=cleaned_crime,
            match_count=total,
            same_station_count=same_station,
        )

    def create_case(
        self, session: SessionContext | None, request: CaseCreateRequest
    ) -> Case:
        """Register a new case with a manually selected evidence folder and initial status."""
        actor = self._require_io_perm(session, Permission.CASE_CREATE)
        validated = validate_case_request(request)

        with self._db.transaction() as conn:
            created = self._case_repo.create_case(
                conn, request=validated, actor_id=actor.user_id
            )
            self._audit.record(
                actor_id=actor.user_id,
                action=AuditAction.CASE_CREATED,
                entity_type="case",
                entity_id=str(created.id),
                result=AuditResult.SUCCESS,
                computer_name=actor.computer_name,
                details={
                    "crime_number": created.crime_number,
                    "status": created.status.value,
                },
                conn=conn,
            )
            return created

    def list_authorized_cases(
        self,
        session: SessionContext | None,
        *,
        search: str | None = None,
        status_filter: CaseStatus | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PageResult[Case]:
        """List only cases the authenticated IO is authorised to access via case_users."""
        actor = self._require_io_perm(session, Permission.CASE_VIEW_AUTHORIZED)
        with self._db.connection() as conn:
            return self._case_repo.list_authorized_cases_paginated(
                conn,
                user_id=actor.user_id,
                search=search,
                status_filter=status_filter,
                page=page,
                page_size=page_size,
            )

    def get_case_details(
        self, session: SessionContext | None, *, case_id: UUID
    ) -> tuple[Case, list[CaseStatusHistoryEntry]]:
        """Retrieve an authorised case and its status transition history."""
        actor = self._require_io_perm(
            session, Permission.CASE_VIEW_AUTHORIZED, entity_id=str(case_id)
        )
        with self._db.transaction() as conn:
            case = self._case_repo.get_authorized_case_by_id(
                conn, case_id=case_id, user_id=actor.user_id
            )
            if case is None:
                exists = self._case_repo.case_exists(conn, case_id)
                if exists:
                    self._audit.record(
                        actor_id=actor.user_id,
                        action=AuditAction.CASE_ACCESS_DENIED,
                        entity_type="case",
                        entity_id=str(case_id),
                        result=AuditResult.DENIED,
                        computer_name=actor.computer_name,
                        details={"reason": "not_in_case_users"},
                        conn=conn,
                    )
                    raise AuthorizationError("You are not authorised to access this case.")
                raise NotFoundError(f"Case {case_id} was not found.")

            history = self._case_repo.get_case_status_history(conn, case_id=case_id)
            self._audit.record(
                actor_id=actor.user_id,
                action=AuditAction.CASE_ACCESSED,
                entity_type="case",
                entity_id=str(case.id),
                result=AuditResult.SUCCESS,
                computer_name=actor.computer_name,
                details={"crime_number": case.crime_number},
                conn=conn,
            )
            return (case, history)

    def transition_case_status(
        self,
        session: SessionContext | None,
        *,
        case_id: UUID,
        new_status: CaseStatus,
        reason: str | None = None,
    ) -> Case:
        """Transition a case status and record history + audit log inside one transaction."""
        required_perm = (
            Permission.CASE_REOPEN
            if new_status == CaseStatus.REOPENED
            else Permission.CASE_VIEW_AUTHORIZED
        )
        actor = self._require_io_perm(session, required_perm, entity_id=str(case_id))

        clean_reason = reason.strip() if reason else None
        with self._db.transaction() as conn:
            case = self._case_repo.get_authorized_case_by_id(
                conn, case_id=case_id, user_id=actor.user_id
            )
            if case is None:
                if self._case_repo.case_exists(conn, case_id):
                    self._audit.record(
                        actor_id=actor.user_id,
                        action=AuditAction.CASE_ACCESS_DENIED,
                        entity_type="case",
                        entity_id=str(case_id),
                        result=AuditResult.DENIED,
                        computer_name=actor.computer_name,
                        details={"attempted_status": new_status.value},
                        conn=conn,
                    )
                    raise AuthorizationError("You are not authorised to modify this case.")
                raise NotFoundError(f"Case {case_id} was not found.")

            allowed_targets: dict[CaseStatus, set[CaseStatus]] = {
                CaseStatus.OPEN: {CaseStatus.UNDER_INVESTIGATION, CaseStatus.CLOSED},
                CaseStatus.UNDER_INVESTIGATION: {CaseStatus.CLOSED},
                CaseStatus.REOPENED: {CaseStatus.UNDER_INVESTIGATION, CaseStatus.CLOSED},
                CaseStatus.CLOSED: {CaseStatus.REOPENED},
            }
            if new_status not in allowed_targets.get(case.status, set()):
                raise ConflictError(
                    f"Cannot transition case from {case.status.value} to {new_status.value}."
                )

            updated = self._case_repo.transition_case_status(
                conn,
                case_id=case_id,
                user_id=actor.user_id,
                expected_status=case.status,
                new_status=new_status,
                reason=clean_reason,
            )
            audit_action = (
                AuditAction.CASE_REOPENED
                if new_status == CaseStatus.REOPENED
                else AuditAction.CASE_ACCESSED
            )
            self._audit.record(
                actor_id=actor.user_id,
                action=audit_action,
                entity_type="case",
                entity_id=str(updated.id),
                result=AuditResult.SUCCESS,
                computer_name=actor.computer_name,
                details={
                    "previous_status": case.status.value,
                    "new_status": new_status.value,
                },
                conn=conn,
            )
            return updated

    def reopen_case(
        self,
        session: SessionContext | None,
        *,
        case_id: UUID,
        reason: str | None = None,
    ) -> Case:
        """Reopen a closed authorised case and record status history and audit trail."""
        return self.transition_case_status(
            session,
            case_id=case_id,
            new_status=CaseStatus.REOPENED,
            reason=reason or "Case reopened by Investigating Officer",
        )

    def list_recent_activity(
        self, session: SessionContext | None, *, limit: int = 10
    ) -> list[CaseActivitySummary]:
        """Return recent status transitions for cases the IO is authorised to view."""
        actor = self._require_io_perm(session, Permission.CASE_VIEW_AUTHORIZED)
        with self._db.connection() as conn:
            return self._case_repo.list_recent_activity_for_user(
                conn, user_id=actor.user_id, limit=limit
            )
