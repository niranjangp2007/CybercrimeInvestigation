"""Unit tests for Argon2id password hashing, verification, upgrades, and policy."""

from __future__ import annotations

import pytest

from app.core.exceptions import ValidationError
from app.security.password_hasher import PasswordManager, validate_password_policy


def test_hash_and_verify_roundtrip() -> None:
    pm = PasswordManager(memory_cost=19456, time_cost=2, parallelism=1)
    digest = pm.hash_password("StrongPassphrase!2026")
    assert digest.startswith("$argon2id$")
    assert "StrongPassphrase!2026" not in digest
    assert pm.verify_password(digest, "StrongPassphrase!2026") is True
    assert pm.verify_password(digest, "WrongPassword!2026") is False


def test_owasp_minimum_parameters_enforced() -> None:
    with pytest.raises(ValueError, match="memory_cost"):
        PasswordManager(memory_cost=8192, time_cost=2, parallelism=1)
    with pytest.raises(ValueError, match="time_cost"):
        PasswordManager(memory_cost=19456, time_cost=1, parallelism=1)
    with pytest.raises(ValueError, match="parallelism"):
        PasswordManager(memory_cost=19456, time_cost=2, parallelism=0)


def test_needs_rehash_detects_upgraded_parameters() -> None:
    baseline = PasswordManager(memory_cost=19456, time_cost=2, parallelism=1)
    old_hash = baseline.hash_password("UpgradeablePass!2026")
    assert baseline.needs_rehash(old_hash) is False

    stronger = PasswordManager(memory_cost=32768, time_cost=3, parallelism=1)
    assert stronger.needs_rehash(old_hash) is True


def test_password_policy_rejects_short_or_padded_passwords() -> None:
    with pytest.raises(ValidationError):
        validate_password_policy("short123")
    with pytest.raises(ValidationError):
        validate_password_policy(" LeadingSpace123")
    validate_password_policy("ValidPassphrase10")
