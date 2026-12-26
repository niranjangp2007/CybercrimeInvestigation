"""Command-line administrative bootstrap and migration utilities."""

from __future__ import annotations

import argparse
import getpass
import sys

from app.config.settings import Settings
from app.core.exceptions import AppError
from app.database.connection import DatabaseManager
from app.database.migrator import run_migrations
from app.security.password_hasher import PasswordManager
from app.services.auth_service import AuthService


def _cmd_migrate() -> int:
    settings = Settings.from_env(role="migrator")
    result = run_migrations(settings.db)
    print(f"Applied migrations: {result.applied}")
    print(f"Already applied (verified): {result.skipped}")
    return 0


def _cmd_create_admin() -> int:
    settings = Settings.from_env(role="app")
    db = DatabaseManager(settings.db)
    db.open()
    try:
        password_mgr = PasswordManager.from_config(settings.security)
        auth_service = AuthService(db, password_mgr, settings.security)

        if auth_service.admin_exists():
            print(
                "Error: An Administrator account already exists. "
                "Initial bootstrap is refused.",
                file=sys.stderr,
            )
            return 1

        username = input("Enter initial Administrator username: ").strip()
        password = getpass.getpass("Enter initial Administrator password (min 10 chars): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1

        admin = auth_service.bootstrap_admin(username=username, password=password)
        print(f"Administrator account '{admin.username}' created successfully (ID: {admin.id}).")
        return 0
    finally:
        db.close()


def _cmd_benchmark_argon2(iterations: int) -> int:
    settings = Settings.from_env(role="app")
    password_mgr = PasswordManager.from_config(settings.security)
    result = password_mgr.benchmark(iterations=iterations)
    print(
        f"Argon2id benchmark ({result.iterations} runs) | "
        f"memory={result.memory_kib} KiB, time={result.time_cost}, "
        f"parallelism={result.parallelism} | "
        f"avg hash={result.avg_hash_ms:.2f} ms | avg verify={result.avg_verify_ms:.2f} ms"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Cybercrime Investigation System Phase 1 CLI utilities",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="Run pending SQL migrations as ci_migrator")
    sub.add_parser("create-admin", help="One-time initial Administrator account bootstrap")
    bench = sub.add_parser("benchmark-argon2", help="Benchmark Argon2id on this hardware")
    bench.add_argument("--iterations", type=int, default=3)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "migrate":
            return _cmd_migrate()
        if args.command == "create-admin":
            return _cmd_create_admin()
        if args.command == "benchmark-argon2":
            return _cmd_benchmark_argon2(args.iterations)
        return 2
    except AppError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
