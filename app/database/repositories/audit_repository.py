"""Append-only PostgreSQL repository for audit_logs."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.core.constants import AuditAction, AuditResult
from app.models.audit import AuditLogRecord, PageResult


class AuditRepository:
    """Parameterized append-only operations for audit_logs."""

    def insert_log(
        self,
        conn: psycopg.Connection,
        *,
        actor_id: UUID | None,
        action: AuditAction | str,
        computer_name: str,
        entity_type: str,
        entity_id: str | None,
        result: AuditResult,
        details: dict[str, Any] | None = None,
    ) -> AuditLogRecord:
        action_val = action.value if isinstance(action, AuditAction) else action
        row = conn.execute(
            """
            INSERT INTO audit_logs (
                actor_id, action, computer_name, entity_type, entity_id, result, details
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, actor_id, action, occurred_at, computer_name,
                      entity_type, entity_id, result, details
            """,
            (
                actor_id,
                action_val,
                computer_name,
                entity_type,
                entity_id,
                result.value,
                Jsonb(details or {}),
            ),
        ).fetchone()
        assert row is not None
        return AuditLogRecord(
            id=row["id"],
            actor_id=row["actor_id"],
            actor_username=None,
            action=row["action"],
            occurred_at=row["occurred_at"],
            computer_name=row["computer_name"],
            entity_type=row["entity_type"],
            entity_id=row["entity_id"],
            result=AuditResult(row["result"]),
            details=dict(row["details"]),
        )

    def list_paginated(
        self,
        conn: psycopg.Connection,
        *,
        action_filter: str | None = None,
        result_filter: AuditResult | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PageResult[AuditLogRecord]:
        offset = max(0, (page - 1) * page_size)
        conditions: list[str] = []
        params: list[Any] = []

        if action_filter and action_filter.strip():
            conditions.append("a.action ILIKE %s")
            params.append(f"%{action_filter.strip()}%")
        if result_filter is not None:
            conditions.append("a.result = %s")
            params.append(result_filter.value)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        count_row = conn.execute(
            f"SELECT COUNT(*) AS total FROM audit_logs a {where_sql}",
            params,
        ).fetchone()
        total = int(count_row["total"]) if count_row else 0

        rows = conn.execute(
            f"""
            SELECT
                a.id,
                a.actor_id,
                u.username AS actor_username,
                a.action,
                a.occurred_at,
                a.computer_name,
                a.entity_type,
                a.entity_id,
                a.result,
                a.details
            FROM audit_logs a
            LEFT JOIN app_users u ON u.id = a.actor_id
            {where_sql}
            ORDER BY a.occurred_at DESC
            LIMIT %s OFFSET %s
            """,
            [*params, page_size, offset],
        ).fetchall()

        items = [
            AuditLogRecord(
                id=r["id"],
                actor_id=r["actor_id"],
                actor_username=r["actor_username"],
                action=r["action"],
                occurred_at=r["occurred_at"],
                computer_name=r["computer_name"],
                entity_type=r["entity_type"],
                entity_id=r["entity_id"],
                result=AuditResult(r["result"]),
                details=dict(r["details"]),
            )
            for r in rows
        ]
        return PageResult(items=items, total_count=total, page=page, page_size=page_size)
