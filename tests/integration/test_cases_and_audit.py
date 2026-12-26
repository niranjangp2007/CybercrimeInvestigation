"""Integration tests for case creation, folder requirement, isolation, reopen, and audit."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.core.constants import CaseStatus
from app.core.exceptions import AuthorizationError, ValidationError
from app.models.case import CaseCreateRequest


def test_case_lifecycle_isolation_and_administrator_restrictions(
    services, evidence_dir: Path, tmp_path: Path
) -> None:
    auth = services["auth"]
    users = services["users"]
    cases = services["cases"]
    audit = services["audit"]

    auth.bootstrap_admin(username="admin_case", password="AdminPassword!2026")
    admin_session = auth.login("admin_case", "AdminPassword!2026")

    users.create_investigating_officer(
        admin_session, username="io_alpha", password="AlphaPassword!2026"
    )
    users.create_investigating_officer(
        admin_session, username="io_beta", password="BetaPassword!2026"
    )

    alpha_session = auth.login("io_alpha", "AlphaPassword!2026")
    beta_session = auth.login("io_beta", "BetaPassword!2026")

    # Administrator cannot create or browse ordinary cases
    req_valid = CaseCreateRequest(
        crime_number="Cr.No. 101/2026",
        incident_date=date(2026, 6, 15),
        police_station="Cyber Crime PS",
        district="Chennai",
        description="Ransomware extortion report",
        evidence_folder_path=str(evidence_dir),
    )
    with pytest.raises(AuthorizationError):
        cases.create_case(admin_session, req_valid)
    with pytest.raises(AuthorizationError):
        cases.list_authorized_cases(admin_session)

    # Missing evidence folder must fail without creating folder
    missing_dir = tmp_path / "never_created"
    with pytest.raises(ValidationError):
        cases.create_case(
            alpha_session,
            CaseCreateRequest(
                crime_number="Cr.No. 102/2026",
                incident_date=date(2026, 6, 15),
                police_station="Cyber Crime PS",
                district="Chennai",
                description="Missing folder test",
                evidence_folder_path=str(missing_dir),
            ),
        )
    assert not missing_dir.exists()

    # IO alpha creates case
    created = cases.create_case(alpha_session, req_valid)
    assert created.status == CaseStatus.OPEN
    assert created.evidence_folder_path == str(evidence_dir.resolve())
    assert created.evidence_folder_assigned_by == alpha_session.user_id

    # Duplicate crime number is allowed (non-unique) with warning metadata
    dup_warning = cases.check_duplicate_crime_number(
        beta_session,
        crime_number="Cr.No. 101/2026",
        police_station="Cyber Crime PS",
    )
    assert dup_warning.match_count == 1
    assert dup_warning.same_station_count == 1

    # IO beta creates another case with same crime number
    beta_folder = tmp_path / "beta_evidence"
    beta_folder.mkdir()
    beta_case = cases.create_case(
        beta_session,
        CaseCreateRequest(
            crime_number="Cr.No. 101/2026",
            incident_date=date(2026, 6, 16),
            police_station="Cyber Crime PS",
            district="Chennai",
            description="Separate incident with same crime number",
            evidence_folder_path=str(beta_folder),
        ),
    )
    assert beta_case.id != created.id

    # Case access isolation: IO beta cannot view IO alpha's case
    beta_list = cases.list_authorized_cases(beta_session)
    assert [c.id for c in beta_list.items] == [beta_case.id]

    with pytest.raises(AuthorizationError):
        cases.get_case_details(beta_session, case_id=created.id)
    with pytest.raises(AuthorizationError):
        cases.get_case_details(admin_session, case_id=created.id)

    # Close and reopen case -> records case_status_history & audit
    closed = cases.transition_case_status(
        alpha_session,
        case_id=created.id,
        new_status=CaseStatus.CLOSED,
        reason="Initial inquiry closed",
    )
    assert closed.status == CaseStatus.CLOSED

    reopened = cases.reopen_case(
        alpha_session, case_id=created.id, reason="New digital leads received"
    )
    assert reopened.status == CaseStatus.REOPENED

    _, history = cases.get_case_details(alpha_session, case_id=created.id)
    assert len(history) == 3
    assert history[0].previous_status == CaseStatus.CLOSED
    assert history[0].new_status == CaseStatus.REOPENED
    assert history[0].reason == "New digital leads received"

    # Admin can see audit records including CASE_ACCESS_DENIED & CASE_REOPENED
    audit_page = audit.list_audit_logs(admin_session, page_size=50)
    actions = {str(item.action) for item in audit_page.items}
    assert "CASE_CREATED" in actions
    assert "CASE_ACCESS_DENIED" in actions
    assert "CASE_REOPENED" in actions
