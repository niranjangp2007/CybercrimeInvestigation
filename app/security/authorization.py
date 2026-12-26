"""Backend authorization enforcement guards."""

from __future__ import annotations

from datetime import timedelta

from app.core.constants import RoleName
from app.core.exceptions import AuthorizationError, SessionExpiredError
from app.core.permissions import Permission, has_permission
from app.models.user import SessionContext
from app.security.authentication import utc_now


def require_active_session(
    session: SessionContext | None,
    *,
    inactivity_timeout_minutes: int = 30,
) -> SessionContext:
    """Ensure a valid, non-expired authenticated session exists."""
    if session is None or not session.is_active_session:
        raise SessionExpiredError("Authentication is required.")
    if (utc_now() - session.last_activity_at) >= timedelta(minutes=inactivity_timeout_minutes):
        session.is_active_session = False
        raise SessionExpiredError("Session expired due to inactivity.")
    return session


def require_permission(
    session: SessionContext | None,
    permission: Permission,
    *,
    inactivity_timeout_minutes: int = 30,
) -> SessionContext:
    """Enforce session validity and role-based permission inside backend services."""
    active = require_active_session(
        session, inactivity_timeout_minutes=inactivity_timeout_minutes
    )
    if not has_permission(active.role, permission):
        raise AuthorizationError(
            f"Role '{active.role.value}' is not permitted to perform '{permission.value}'."
        )
    return active


def require_role(
    session: SessionContext | None,
    expected_role: RoleName,
    *,
    inactivity_timeout_minutes: int = 30,
) -> SessionContext:
    """Enforce that the active session holds the exact required role."""
    active = require_active_session(
        session, inactivity_timeout_minutes=inactivity_timeout_minutes
    )
    if active.role != expected_role:
        raise AuthorizationError(
            f"Access requires role '{expected_role.value}'."
        )
    return active
