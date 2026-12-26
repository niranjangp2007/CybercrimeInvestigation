"""PostgreSQL repository for users and role assignments."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg

from app.core.constants import RoleName
from app.core.exceptions import ConflictError, NotFoundError
from app.models.audit import PageResult
from app.models.user import User, UserAuthRecord


def _row_to_user(row: dict[str, Any]) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        role=RoleName(row["role_name"]),
        is_active=row["is_active"],
        failed_login_attempts=row["failed_login_attempts"],
        locked_until=row["locked_until"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class UserRepository:
    """Parameterized SQL operations on app_users, roles, and user_roles."""

    _BASE_SELECT = """
        SELECT
            u.id,
            u.username,
            u.is_active,
            u.failed_login_attempts,
            u.locked_until,
            u.created_at,
            u.updated_at,
            r.name AS role_name
        FROM app_users u
        JOIN user_roles ur ON ur.user_id = u.id
        JOIN roles r ON r.id = ur.role_id
    """

    def any_admin_exists(self, conn: psycopg.Connection) -> bool:
        row = conn.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM user_roles ur
                JOIN roles r ON r.id = ur.role_id
                WHERE r.name = %s
            ) AS exists_flag
            """,
            (RoleName.ADMINISTRATOR.value,),
        ).fetchone()
        return bool(row and row["exists_flag"])

    def get_by_id(self, conn: psycopg.Connection, user_id: UUID) -> User | None:
        row = conn.execute(f"{self._BASE_SELECT} WHERE u.id = %s", (user_id,)).fetchone()
        return _row_to_user(row) if row else None

    def get_auth_by_username(
        self, conn: psycopg.Connection, username: str
    ) -> UserAuthRecord | None:
        row = conn.execute(
            """
            SELECT
                u.id,
                u.username,
                u.password_hash,
                u.is_active,
                u.failed_login_attempts,
                u.locked_until,
                u.created_at,
                u.updated_at,
                r.name AS role_name
            FROM app_users u
            JOIN user_roles ur ON ur.user_id = u.id
            JOIN roles r ON r.id = ur.role_id
            WHERE LOWER(u.username) = LOWER(%s)
            """,
            (username.strip(),),
        ).fetchone()
        if not row:
            return None
        return UserAuthRecord(user=_row_to_user(row), password_hash=row["password_hash"])

    def create_user(
        self,
        conn: psycopg.Connection,
        *,
        username: str,
        password_hash: str,
        role: RoleName,
        assigned_by: UUID | None,
    ) -> User:
        role_row = conn.execute(
            "SELECT id FROM roles WHERE name = %s", (role.value,)
        ).fetchone()
        if not role_row:
            raise NotFoundError(f"Role '{role.value}' is not seeded in the database.")

        try:
            user_row = conn.execute(
                """
                INSERT INTO app_users (username, password_hash)
                VALUES (%s, %s)
                RETURNING id, username, is_active, failed_login_attempts,
                          locked_until, created_at, updated_at
                """,
                (username.strip(), password_hash),
            ).fetchone()
        except psycopg.errors.UniqueViolation as exc:
            raise ConflictError(f"Username '{username.strip()}' already exists.") from exc

        assert user_row is not None
        user_id: UUID = user_row["id"]

        try:
            conn.execute(
                """
                INSERT INTO user_roles (user_id, role_id, assigned_by)
                VALUES (%s, %s, %s)
                """,
                (user_id, role_row["id"], assigned_by),
            )
        except psycopg.errors.UniqueViolation as exc:
            raise ConflictError("A user can only hold one role.") from exc

        return User(
            id=user_id,
            username=user_row["username"],
            role=role,
            is_active=user_row["is_active"],
            failed_login_attempts=user_row["failed_login_attempts"],
            locked_until=user_row["locked_until"],
            created_at=user_row["created_at"],
            updated_at=user_row["updated_at"],
        )

    def update_password_hash(
        self, conn: psycopg.Connection, user_id: UUID, password_hash: str
    ) -> None:
        conn.execute(
            "UPDATE app_users SET password_hash = %s WHERE id = %s",
            (password_hash, user_id),
        )

    def record_failed_login(
        self,
        conn: psycopg.Connection,
        user_id: UUID,
        *,
        locked_until: datetime | None,
    ) -> int:
        row = conn.execute(
            """
            UPDATE app_users
            SET failed_login_attempts = failed_login_attempts + 1,
                locked_until = COALESCE(%s, locked_until)
            WHERE id = %s
            RETURNING failed_login_attempts
            """,
            (locked_until, user_id),
        ).fetchone()
        return int(row["failed_login_attempts"]) if row else 0

    def reset_login_failures(self, conn: psycopg.Connection, user_id: UUID) -> None:
        conn.execute(
            """
            UPDATE app_users
            SET failed_login_attempts = 0,
                locked_until = NULL
            WHERE id = %s
            """,
            (user_id,),
        )

    def set_active_status(
        self, conn: psycopg.Connection, user_id: UUID, *, is_active: bool
    ) -> User:
        updated = conn.execute(
            "UPDATE app_users SET is_active = %s WHERE id = %s RETURNING id",
            (is_active, user_id),
        ).fetchone()
        if not updated:
            raise NotFoundError(f"User {user_id} was not found.")
        user = self.get_by_id(conn, user_id)
        assert user is not None
        return user

    def list_users_paginated(
        self,
        conn: psycopg.Connection,
        *,
        role_filter: RoleName | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PageResult[User]:
        offset = max(0, (page - 1) * page_size)
        params: list[Any] = []
        where_clause = ""
        if role_filter is not None:
            where_clause = "WHERE r.name = %s"
            params.append(role_filter.value)

        count_row = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM app_users u
            JOIN user_roles ur ON ur.user_id = u.id
            JOIN roles r ON r.id = ur.role_id
            {where_clause}
            """,
            params,
        ).fetchone()
        total = int(count_row["total"]) if count_row else 0

        rows = conn.execute(
            f"""
            {self._BASE_SELECT}
            {where_clause}
            ORDER BY u.created_at DESC
            LIMIT %s OFFSET %s
            """,
            [*params, page_size, offset],
        ).fetchall()

        return PageResult(
            items=[_row_to_user(r) for r in rows],
            total_count=total,
            page=page,
            page_size=page_size,
        )
