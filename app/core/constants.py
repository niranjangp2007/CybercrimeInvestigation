"""Domain constants and enumerations for Phase 1."""

from enum import StrEnum

APP_NAME = "Cybercrime Investigation System"
APP_SUBTITLE = "Offline-First Case & Evidence Management"
APP_VERSION = "0.1.0"


class RoleName(StrEnum):
    """Fixed system roles with strict separation of duties."""

    ADMINISTRATOR = "ADMINISTRATOR"
    INVESTIGATING_OFFICER = "INVESTIGATING_OFFICER"


class CaseStatus(StrEnum):
    """Lifecycle states for investigation cases."""

    OPEN = "OPEN"
    UNDER_INVESTIGATION = "UNDER_INVESTIGATION"
    CLOSED = "CLOSED"
    REOPENED = "REOPENED"


class CaseAccessLevel(StrEnum):
    """Authorised access levels inside case_users."""

    OWNER = "OWNER"
    COLLABORATOR = "COLLABORATOR"
    READ_ONLY = "READ_ONLY"


class AuditResult(StrEnum):
    """Outcome categories for audit log records."""

    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    DENIED = "DENIED"


class AuditAction(StrEnum):
    """Auditable operations in Phase 1."""

    LOGIN_SUCCESS = "LOGIN_SUCCESS"
    LOGIN_FAILED = "LOGIN_FAILED"
    LOGOUT = "LOGOUT"
    SESSION_TIMEOUT = "SESSION_TIMEOUT"
    ADMIN_BOOTSTRAP = "ADMIN_BOOTSTRAP"
    IO_USER_CREATED = "IO_USER_CREATED"
    IO_USER_ACTIVATED = "IO_USER_ACTIVATED"
    IO_USER_DEACTIVATED = "IO_USER_DEACTIVATED"
    CASE_CREATED = "CASE_CREATED"
    CASE_ACCESSED = "CASE_ACCESSED"
    CASE_REOPENED = "CASE_REOPENED"
    CASE_ACCESS_DENIED = "CASE_ACCESS_DENIED"
    UNAUTHORIZED_ACTION = "UNAUTHORIZED_ACTION"
