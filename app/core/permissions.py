"""Backend role-based permission matrix."""

from enum import StrEnum

from app.core.constants import RoleName


class Permission(StrEnum):
    """Fine-grained backend permissions."""

    USER_CREATE_IO = "user:create_io"
    USER_MANAGE_STATUS = "user:manage_status"
    USER_LIST = "user:list"
    AUDIT_VIEW = "audit:view"

    CASE_CREATE = "case:create"
    CASE_VIEW_AUTHORIZED = "case:view_authorized"
    CASE_REOPEN = "case:reopen"

    # Reserved for FR-15.6 restricted administrator anonymisation workflow (future milestone).
    CASE_ANONYMISE = "case:anonymise"

    # Reserved for future IO-only Apache-2.0 local AI assistance boundary.
    AI_INVESTIGATION_ASSIST = "ai:investigation_assist"


ROLE_PERMISSIONS: dict[RoleName, frozenset[Permission]] = {
    RoleName.INVESTIGATING_OFFICER: frozenset(
        {
            Permission.CASE_CREATE,
            Permission.CASE_VIEW_AUTHORIZED,
            Permission.CASE_REOPEN,
            Permission.AI_INVESTIGATION_ASSIST,
        }
    ),
    RoleName.ADMINISTRATOR: frozenset(
        {
            Permission.USER_CREATE_IO,
            Permission.USER_MANAGE_STATUS,
            Permission.USER_LIST,
            Permission.AUDIT_VIEW,
            Permission.CASE_ANONYMISE,
        }
    ),
}


def has_permission(role: RoleName, permission: Permission) -> bool:
    """Return True if the given role grants the requested permission."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
