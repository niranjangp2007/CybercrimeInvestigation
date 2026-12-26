"""Application settings loaded from environment variables or a local .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.core.exceptions import ConfigurationError

ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# OWASP Argon2id minimum baseline
MIN_ARGON2_MEMORY_KIB = 19456
MIN_ARGON2_TIME_COST = 2
MIN_ARGON2_PARALLELISM = 1


def load_dotenv(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding existing environment variables."""
    target = env_path or (Path.cwd() / ".env")
    if not target.is_file():
        return
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"Environment variable {name} must be an integer.") from exc


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    """PostgreSQL 18 connection and pool configuration."""

    host: str
    port: int
    dbname: str
    user: str
    password: str
    pool_min_size: int = 1
    pool_max_size: int = 4

    def validate(self) -> None:
        if self.host not in ALLOWED_LOCAL_HOSTS:
            raise ConfigurationError(
                f"Database host '{self.host}' is not permitted; only localhost is allowed."
            )
        if not (1 <= self.port <= 65535):
            raise ConfigurationError(f"Invalid PostgreSQL port: {self.port}")
        if not self.dbname:
            raise ConfigurationError("Database name must not be empty.")
        if not self.user:
            raise ConfigurationError("Database user must not be empty.")
        if self.pool_min_size < 1 or self.pool_max_size < self.pool_min_size:
            raise ConfigurationError(
                "Invalid pool bounds: require 1 <= pool_min_size <= pool_max_size."
            )

    def to_conninfo(self) -> str:
        """Build a libpq connection string for psycopg without logging credentials."""
        escaped_pw = self.password.replace("\\", "\\\\").replace("'", "\\'")
        return (
            f"host={self.host} port={self.port} dbname={self.dbname} "
            f"user={self.user} password='{escaped_pw}' connect_timeout=5"
        )


@dataclass(frozen=True, slots=True)
class SecurityConfig:
    """Authentication, Argon2id, lockout, and session settings."""

    argon2_memory_kib: int = MIN_ARGON2_MEMORY_KIB
    argon2_time_cost: int = MIN_ARGON2_TIME_COST
    argon2_parallelism: int = MIN_ARGON2_PARALLELISM
    inactivity_timeout_minutes: int = 30
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    def validate(self) -> None:
        if self.argon2_memory_kib < MIN_ARGON2_MEMORY_KIB:
            raise ConfigurationError(
                f"Argon2 memory cost must be at least {MIN_ARGON2_MEMORY_KIB} KiB."
            )
        if self.argon2_time_cost < MIN_ARGON2_TIME_COST:
            raise ConfigurationError(
                f"Argon2 iterations must be at least {MIN_ARGON2_TIME_COST}."
            )
        if self.argon2_parallelism < MIN_ARGON2_PARALLELISM:
            raise ConfigurationError(
                f"Argon2 parallelism must be at least {MIN_ARGON2_PARALLELISM}."
            )
        if self.inactivity_timeout_minutes < 1:
            raise ConfigurationError("Inactivity timeout must be at least 1 minute.")
        if self.max_failed_logins < 1:
            raise ConfigurationError("Max failed logins must be at least 1.")
        if self.lockout_minutes < 1:
            raise ConfigurationError("Lockout duration must be at least 1 minute.")


@dataclass(frozen=True, slots=True)
class Settings:
    """Top-level application settings."""

    db: DatabaseConfig
    security: SecurityConfig
    page_size: int = 25
    log_dir: Path = Path("local-data/logs")

    @classmethod
    def from_env(
        cls,
        *,
        use_test_db: bool = False,
        role: Literal["app", "migrator"] = "app",
        env_path: Path | None = None,
    ) -> Settings:
        """Build validated Settings from environment variables and optional .env."""
        load_dotenv(env_path)

        host = os.environ.get("CI_DB_HOST", "127.0.0.1").strip()
        port = _env_int("CI_DB_PORT", 5432)

        if use_test_db:
            dbname = os.environ.get("CI_TEST_DB_NAME", "cybercrime_investigation_test").strip()
            if role == "migrator":
                user = os.environ.get("CI_TEST_MIGRATOR_USER", "ci_migrator").strip()
                password = os.environ.get("CI_TEST_MIGRATOR_PASSWORD", "")
            else:
                user = os.environ.get("CI_TEST_DB_USER", "ci_app").strip()
                password = os.environ.get("CI_TEST_DB_PASSWORD", "")
        else:
            dbname = os.environ.get("CI_DB_NAME", "cybercrime_investigation").strip()
            if role == "migrator":
                user = os.environ.get("CI_MIGRATOR_USER", "ci_migrator").strip()
                password = os.environ.get("CI_MIGRATOR_PASSWORD", "")
            else:
                user = os.environ.get("CI_DB_USER", "ci_app").strip()
                password = os.environ.get("CI_DB_PASSWORD", "")

        pool_min = _env_int("CI_DB_POOL_MIN_SIZE", 1)
        pool_max = _env_int("CI_DB_POOL_MAX_SIZE", 4)

        db_cfg = DatabaseConfig(
            host=host,
            port=port,
            dbname=dbname,
            user=user,
            password=password,
            pool_min_size=pool_min,
            pool_max_size=pool_max,
        )
        db_cfg.validate()

        sec_cfg = SecurityConfig(
            argon2_memory_kib=_env_int("CI_ARGON2_MEMORY_KIB", MIN_ARGON2_MEMORY_KIB),
            argon2_time_cost=_env_int("CI_ARGON2_TIME_COST", MIN_ARGON2_TIME_COST),
            argon2_parallelism=_env_int("CI_ARGON2_PARALLELISM", MIN_ARGON2_PARALLELISM),
            inactivity_timeout_minutes=_env_int("CI_INACTIVITY_TIMEOUT_MINUTES", 30),
            max_failed_logins=_env_int("CI_MAX_FAILED_LOGINS", 5),
            lockout_minutes=_env_int("CI_LOCKOUT_MINUTES", 15),
        )
        sec_cfg.validate()

        page_size = _env_int("CI_PAGE_SIZE", 25)
        if page_size < 1 or page_size > 200:
            raise ConfigurationError("CI_PAGE_SIZE must be between 1 and 200.")

        log_dir = Path(os.environ.get("CI_LOG_DIR", "local-data/logs"))
        return cls(db=db_cfg, security=sec_cfg, page_size=page_size, log_dir=log_dir)
