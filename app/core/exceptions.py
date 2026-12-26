"""Application-specific exception hierarchy."""


class AppError(Exception):
    """Base exception for all domain and infrastructure errors."""


class ConfigurationError(AppError):
    """Raised when required configuration is missing or invalid."""


class DatabaseError(AppError):
    """Raised on database connectivity or persistence failures."""


class MigrationIntegrityError(DatabaseError):
    """Raised when an applied SQL migration's checksum has changed."""


class ValidationError(AppError):
    """Raised when input validation fails."""


class AuthenticationError(AppError):
    """Raised on authentication failures (generic external message)."""


class AccountInactiveError(AuthenticationError):
    """Raised internally when a deactivated account attempts login."""


class AccountLockedError(AuthenticationError):
    """Raised internally when an account is temporarily locked."""


class SessionExpiredError(AuthenticationError):
    """Raised when an active session expires due to inactivity or logout."""


class AuthorizationError(AppError):
    """Raised when an actor lacks the required role, permission, or case access."""


class NotFoundError(AppError):
    """Raised when a requested entity does not exist."""


class ConflictError(AppError):
    """Raised on uniqueness or state-transition conflicts."""


class BootstrapError(AppError):
    """Raised when initial administrator bootstrap cannot proceed."""
