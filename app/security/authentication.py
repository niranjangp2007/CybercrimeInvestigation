"""Session lifecycle, inactivity timeout, and lockout policy helpers."""

from __future__ import annotations

import os
import socket
from datetime import UTC, datetime, timedelta

from app.core.exceptions import SessionExpiredError
from app.models.user import SessionContext, User


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def get_computer_name() -> str:
    """Return the local Windows workstation name for audit records."""
    return (
        socket.gethostname().strip()
        or os.environ.get("COMPUTERNAME", "").strip()
        or "unknown-host"
    )


def compute_lockout_until(
    *,
    new_failed_attempts: int,
    max_failed_logins: int,
    lockout_minutes: int,
    now: datetime | None = None,
) -> datetime | None:
    """Return lockout expiration timestamp once failed-attempt threshold is reached."""
    if new_failed_attempts >= max_failed_logins:
        current = now or utc_now()
        return current + timedelta(minutes=lockout_minutes)
    return None


def is_account_locked(locked_until: datetime | None, now: datetime | None = None) -> bool:
    """Return True if an account is currently within its lockout window."""
    if locked_until is None:
        return False
    current = now or utc_now()
    return locked_until > current


class SessionManager:
    """Tracks the active desktop session and enforces inactivity timeout."""

    def __init__(self, inactivity_timeout_minutes: int = 30) -> None:
        self._timeout = timedelta(minutes=inactivity_timeout_minutes)
        self._current: SessionContext | None = None

    @property
    def current_session(self) -> SessionContext | None:
        return self._current

    def start_session(self, user: User, *, computer_name: str | None = None) -> SessionContext:
        now = utc_now()
        session = SessionContext(
            user_id=user.id,
            username=user.username,
            role=user.role,
            authenticated_at=now,
            last_activity_at=now,
            computer_name=computer_name or get_computer_name(),
            is_active_session=True,
        )
        self._current = session
        return session

    def touch(self, now: datetime | None = None) -> None:
        """Update last_activity_at if a valid session is active."""
        if self._current is None or not self._current.is_active_session:
            return
        current = now or utc_now()
        if (current - self._current.last_activity_at) >= self._timeout:
            self._current.is_active_session = False
            raise SessionExpiredError(
                "Your session expired due to inactivity. Please log in again."
            )
        self._current.last_activity_at = current

    def check_active(self, now: datetime | None = None) -> SessionContext:
        """Return active session or raise SessionExpiredError if missing/timed out."""
        if self._current is None or not self._current.is_active_session:
            raise SessionExpiredError("No active authenticated session.")
        current = now or utc_now()
        if (current - self._current.last_activity_at) >= self._timeout:
            self._current.is_active_session = False
            raise SessionExpiredError(
                "Your session expired due to inactivity. Please log in again."
            )
        return self._current

    def end_session(self) -> SessionContext | None:
        """Invalidate and clear the current session."""
        session = self._current
        if session is not None:
            session.is_active_session = False
        self._current = None
        return session
