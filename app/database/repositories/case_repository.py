"""PostgreSQL repository for cases, case_users, and case_status_history."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg

from app.core.constants import CaseAccessLevel, CaseStatus
from app.core.exceptions import ConflictError, NotFoundError
from app.models.audit import PageResult
from app.models.case import (
    Case,
    CaseActivitySummary,
    CaseCreateRequest,
    CaseStatusHistoryEntry,
)


def _row_to_case(row: dict[str, Any]) -> Case:
    access_raw = row.get("access_level")
    return Case(
        id=row["id"],
        crime_number=row["crime_number"],
        incident_date=row["incident_date"],
        police_station=row["police_station"],
        district=row["district"],
        description=row["description"],
        status=CaseStatus(row["status"]),
        evidence_folder_path=row["evidence_folder_path"],
        evidence_folder_assigned_by=row["evidence_folder_assigned_by"],
        evidence_folder_assigned_by_username=row["assigned_by_username"],
        evidence_folder_assigned_at=row["evidence_folder_assigned_at"],
        created_by=row["created_by"],
        created_by_username=row["created_by_username"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        access_level=CaseAccessLevel(access_raw) if access_raw else None,
    )


class CaseRepository:
    """Parameterized SQL operations for investigation cases and status history."""

    _BASE_SELECT = """
        SELECT
            c.id,
            c.crime_number,
            c.incident_date,
            c.police_station,
            c.district,
            c.description,
            c.status,
            c.evidence_folder_path,
            c.evidence_folder_assigned_by,
            assigner.username AS assigned_by_username,
            c.evidence_folder_assigned_at,
            c.created_by,
            creator.username AS created_by_username,
            c.created_at,
            c.updated_at,
            cu.access_level
        FROM cases c
        JOIN case_users cu ON cu.case_id = c.id
        JOIN app_users creator ON creator.id = c.created_by
        JOIN app_users assigner ON assigner.id = c.evidence_folder_assigned_by
    """

    def count_by_crime_number(
        self, conn: psycopg.Connection, *, crime_number: str, police_station: str
    ) -> tuple[int, int]:
        """Return (total_matches, same_station_matches) without exposing case details."""
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_matches,
                COUNT(*) FILTER (
                    WHERE LOWER(police_station) = LOWER(%s)
                ) AS same_station_matches
            FROM cases
            WHERE LOWER(crime_number) = LOWER(%s)
            """,
            (police_station.strip(), crime_number.strip()),
        ).fetchone()
        if not row:
            return (0, 0)
        return (int(row["total_matches"]), int(row["same_station_matches"]))

    def create_case(
        self,
        conn: psycopg.Connection,
        *,
        request: CaseCreateRequest,
        actor_id: UUID,
    ) -> Case:
        """Create a case, assign the creator as OWNER, and record initial status history."""
        row = conn.execute(
            """
            INSERT INTO cases (
                crime_number,
                incident_date,
                police_station,
                district,
                description,
                status,
                evidence_folder_path,
                evidence_folder_assigned_by,
                created_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                request.crime_number.strip(),
                request.incident_date,
                request.police_station.strip(),
                request.district.strip(),
                request.description.strip(),
                CaseStatus.OPEN.value,
                request.evidence_folder_path,
                actor_id,
                actor_id,
            ),
        ).fetchone()
        assert row is not None
        case_id: UUID = row["id"]

        conn.execute(
            """
            INSERT INTO case_users (case_id, user_id, access_level, granted_by)
            VALUES (%s, %s, %s, %s)
            """,
            (case_id, actor_id, CaseAccessLevel.OWNER.value, actor_id),
        )

        conn.execute(
            """
            INSERT INTO case_status_history (
                case_id, previous_status, new_status, changed_by, reason
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (case_id, None, CaseStatus.OPEN.value, actor_id, "Initial case registration"),
        )

        created = self.get_authorized_case_by_id(conn, case_id=case_id, user_id=actor_id)
        assert created is not None
        return created

    def case_exists(self, conn: psycopg.Connection, case_id: UUID) -> bool:
        row = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM cases WHERE id = %s) AS found", (case_id,)
        ).fetchone()
        return bool(row and row["found"])

    def get_authorized_case_by_id(
        self, conn: psycopg.Connection, *, case_id: UUID, user_id: UUID
    ) -> Case | None:
        row = conn.execute(
            f"{self._BASE_SELECT} WHERE c.id = %s AND cu.user_id = %s",
            (case_id, user_id),
        ).fetchone()
        return _row_to_case(row) if row else None

    def list_authorized_cases_paginated(
        self,
        conn: psycopg.Connection,
        *,
        user_id: UUID,
        search: str | None = None,
        status_filter: CaseStatus | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> PageResult[Case]:
        offset = max(0, (page - 1) * page_size)
        conditions = ["cu.user_id = %s"]
        params: list[Any] = [user_id]

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            conditions.append(
                "(c.crime_number ILIKE %s OR c.police_station ILIKE %s OR c.district ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern])

        if status_filter is not None:
            conditions.append("c.status = %s")
            params.append(status_filter.value)

        where_sql = " AND ".join(conditions)

        count_row = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM cases c
            JOIN case_users cu ON cu.case_id = c.id
            WHERE {where_sql}
            """,
            params,
        ).fetchone()
        total = int(count_row["total"]) if count_row else 0

        rows = conn.execute(
            f"""
            {self._BASE_SELECT}
            WHERE {where_sql}
            ORDER BY c.updated_at DESC, c.created_at DESC
            LIMIT %s OFFSET %s
            """,
            [*params, page_size, offset],
        ).fetchall()

        return PageResult(
            items=[_row_to_case(r) for r in rows],
            total_count=total,
            page=page,
            page_size=page_size,
        )

    def transition_case_status(
        self,
        conn: psycopg.Connection,
        *,
        case_id: UUID,
        user_id: UUID,
        expected_status: CaseStatus,
        new_status: CaseStatus,
        reason: str | None,
    ) -> Case:
        updated = conn.execute(
            """
            UPDATE cases
            SET status = %s
            WHERE id = %s AND status = %s
            RETURNING id
            """,
            (new_status.value, case_id, expected_status.value),
        ).fetchone()
        if not updated:
            if not self.case_exists(conn, case_id):
                raise NotFoundError(f"Case {case_id} was not found.")
            raise ConflictError(
                f"Case status cannot transition from "
                f"{expected_status.value} to {new_status.value}."
            )

        conn.execute(
            """
            INSERT INTO case_status_history (
                case_id, previous_status, new_status, changed_by, reason
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (case_id, expected_status.value, new_status.value, user_id, reason),
        )

        case = self.get_authorized_case_by_id(conn, case_id=case_id, user_id=user_id)
        assert case is not None
        return case

    def get_case_status_history(
        self, conn: psycopg.Connection, *, case_id: UUID
    ) -> list[CaseStatusHistoryEntry]:
        rows = conn.execute(
            """
            SELECT
                h.id,
                h.case_id,
                h.previous_status,
                h.new_status,
                h.changed_by,
                u.username AS changed_by_username,
                h.changed_at,
                h.reason
            FROM case_status_history h
            JOIN app_users u ON u.id = h.changed_by
            WHERE h.case_id = %s
            ORDER BY h.changed_at DESC
            """,
            (case_id,),
        ).fetchall()

        return [
            CaseStatusHistoryEntry(
                id=r["id"],
                case_id=r["case_id"],
                previous_status=CaseStatus(r["previous_status"]) if r["previous_status"] else None,
                new_status=CaseStatus(r["new_status"]),
                changed_by=r["changed_by"],
                changed_by_username=r["changed_by_username"],
                changed_at=r["changed_at"],
                reason=r["reason"],
            )
            for r in rows
        ]

    def list_recent_activity_for_user(
        self, conn: psycopg.Connection, *, user_id: UUID, limit: int = 10
    ) -> list[CaseActivitySummary]:
        rows = conn.execute(
            """
            SELECT
                h.case_id,
                c.crime_number,
                h.previous_status,
                h.new_status,
                u.username AS changed_by_username,
                h.changed_at,
                h.reason
            FROM case_status_history h
            JOIN cases c ON c.id = h.case_id
            JOIN case_users cu ON cu.case_id = c.id AND cu.user_id = %s
            JOIN app_users u ON u.id = h.changed_by
            ORDER BY h.changed_at DESC
            LIMIT %s
            """,
            (user_id, limit),
        ).fetchall()

        return [
            CaseActivitySummary(
                case_id=r["case_id"],
                crime_number=r["crime_number"],
                previous_status=CaseStatus(r["previous_status"]) if r["previous_status"] else None,
                new_status=CaseStatus(r["new_status"]),
                changed_by_username=r["changed_by_username"],
                changed_at=r["changed_at"],
                reason=r["reason"],
            )
            for r in rows
        ]
