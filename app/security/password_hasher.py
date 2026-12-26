"""Argon2id password hashing, verification, parameter upgrade, and benchmarking."""

from __future__ import annotations

import time
from dataclasses import dataclass

from argon2 import PasswordHasher as _Argon2PasswordHasher
from argon2 import Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.config.settings import (
    MIN_ARGON2_MEMORY_KIB,
    MIN_ARGON2_PARALLELISM,
    MIN_ARGON2_TIME_COST,
    SecurityConfig,
)
from app.core.exceptions import ValidationError

MIN_PASSWORD_LENGTH = 10


def validate_password_policy(password: str) -> None:
    """Enforce minimum password length without disallowing passphrases."""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if password.strip() != password:
        raise ValidationError("Password must not begin or end with whitespace.")


@dataclass(frozen=True, slots=True)
class Argon2BenchmarkResult:
    """Measured Argon2id timing on the local host."""

    memory_kib: int
    time_cost: int
    parallelism: int
    iterations: int
    avg_hash_ms: float
    avg_verify_ms: float


class PasswordManager:
    """OWASP-compliant Argon2id password manager with transparent rehash upgrades."""

    def __init__(
        self,
        *,
        memory_cost: int = MIN_ARGON2_MEMORY_KIB,
        time_cost: int = MIN_ARGON2_TIME_COST,
        parallelism: int = MIN_ARGON2_PARALLELISM,
    ) -> None:
        if memory_cost < MIN_ARGON2_MEMORY_KIB:
            raise ValueError(f"memory_cost must be >= {MIN_ARGON2_MEMORY_KIB} KiB")
        if time_cost < MIN_ARGON2_TIME_COST:
            raise ValueError(f"time_cost must be >= {MIN_ARGON2_TIME_COST}")
        if parallelism < MIN_ARGON2_PARALLELISM:
            raise ValueError(f"parallelism must be >= {MIN_ARGON2_PARALLELISM}")

        self.memory_cost = memory_cost
        self.time_cost = time_cost
        self.parallelism = parallelism
        self._hasher = _Argon2PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )
        self._dummy_hash: str | None = None

    @classmethod
    def from_config(cls, config: SecurityConfig) -> PasswordManager:
        """Construct PasswordManager from validated SecurityConfig."""
        return cls(
            memory_cost=config.argon2_memory_kib,
            time_cost=config.argon2_time_cost,
            parallelism=config.argon2_parallelism,
        )

    def hash_password(self, password: str) -> str:
        """Validate and hash a plaintext password using Argon2id."""
        validate_password_policy(password)
        return self._hasher.hash(password)

    def verify_password(self, password_hash: str, password: str) -> bool:
        """Verify a plaintext password against a stored Argon2id hash."""
        if not password or not password_hash:
            return False
        try:
            return bool(self._hasher.verify(password_hash, password))
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy(self, password: str) -> None:
        """Run a dummy Argon2id verification to reduce timing differences for unknown users."""
        if self._dummy_hash is None:
            self._dummy_hash = self._hasher.hash("DummyTimingMitigationValue!1")
        self.verify_password(self._dummy_hash, password or "x")

    def needs_rehash(self, password_hash: str) -> bool:
        """Return True when stored hash parameters are weaker or differ from current config."""
        try:
            return bool(self._hasher.check_needs_rehash(password_hash))
        except InvalidHashError:
            return True

    def benchmark(self, iterations: int = 3) -> Argon2BenchmarkResult:
        """Benchmark Argon2id hash and verify timings on the current machine."""
        sample = "BenchmarkPassphrase!2026"
        hash_times: list[float] = []
        verify_times: list[float] = []
        last_hash = ""
        for _ in range(max(1, iterations)):
            t0 = time.perf_counter()
            last_hash = self._hasher.hash(sample)
            t1 = time.perf_counter()
            self._hasher.verify(last_hash, sample)
            t2 = time.perf_counter()
            hash_times.append((t1 - t0) * 1000.0)
            verify_times.append((t2 - t1) * 1000.0)

        return Argon2BenchmarkResult(
            memory_kib=self.memory_cost,
            time_cost=self.time_cost,
            parallelism=self.parallelism,
            iterations=max(1, iterations),
            avg_hash_ms=sum(hash_times) / len(hash_times),
            avg_verify_ms=sum(verify_times) / len(verify_times),
        )
