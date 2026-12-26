"""PySide6 desktop UI verification tests (offscreen platform)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

from PySide6.QtWidgets import QTabWidget

from app.core.constants import RoleName
from app.core.exceptions import AuthenticationError
from app.models.audit import PageResult
from app.models.user import SessionContext
from app.security.authentication import utc_now
from app.ui.admin.admin_dashboard import AdminDashboard
from app.ui.cases.case_create_dialog import CaseCreateDialog
from app.ui.login.login_view import LoginView


def test_login_screen_launch_and_empty_validation(qapp) -> None:
    auth_service = MagicMock()
    view = LoginView(auth_service)
    view.show()
    qapp.processEvents()

    assert view.username_input.isVisible()
    assert view.password_input.isVisible()
    assert view.login_button.isVisible()

    # Empty username check
    view.login_button.click()
    assert not view.error_label.isHidden()
    assert "username" in view.error_label.text().lower()
    auth_service.login.assert_not_called()

    # Empty password check
    view.username_input.setText("officer1")
    view.login_button.click()
    assert "password" in view.error_label.text().lower()
    auth_service.login.assert_not_called()
    view.close()


def test_login_screen_handles_invalid_login_generically(qapp) -> None:
    auth_service = MagicMock()
    view = LoginView(auth_service)
    view.password_input.setText("WrongPass!123")
    view._handle_login_error(AuthenticationError("Invalid username or password."))

    assert view.error_label.text() == "Invalid username or password."
    assert view.password_input.text() == ""


def test_case_creation_dialog_validation(qapp, tmp_path: Path) -> None:
    case_service = MagicMock()
    now = utc_now()
    session = SessionContext(
        user_id=uuid4(),
        username="io_officer",
        role=RoleName.INVESTIGATING_OFFICER,
        authenticated_at=now,
        last_activity_at=now,
        computer_name="PC-01",
    )
    dialog = CaseCreateDialog(case_service, session)

    # Missing all fields
    assert dialog.build_validated_request() is None
    assert "crime number" in dialog.error_label.text().lower()

    # Fill text fields but omit evidence folder
    dialog.crime_number_input.setText("Cr.No. 15/2026")
    dialog.police_station_input.setText("Central Cyber PS")
    dialog.district_input.setText("Chennai")
    dialog.description_input.setPlainText("UPI fraud investigation")
    assert dialog.build_validated_request() is None
    assert "evidence folder" in dialog.error_label.text().lower()

    # Non-existent folder must be rejected and NEVER created
    missing = tmp_path / "missing_folder"
    dialog.evidence_folder_input.setText(str(missing))
    assert dialog.build_validated_request() is None
    assert not missing.exists()

    # Existing folder succeeds validation
    real_folder = tmp_path / "real_evidence"
    real_folder.mkdir()
    dialog.evidence_folder_input.setText(str(real_folder))
    req = dialog.build_validated_request()
    assert req is not None
    assert req.evidence_folder_path == str(real_folder)


def test_admin_dashboard_has_no_investigation_workflows(qapp) -> None:
    user_service = MagicMock()
    user_service.list_users.return_value = PageResult(
        items=[], total_count=0, page=1, page_size=25
    )
    audit_service = MagicMock()
    audit_service.list_audit_logs.return_value = PageResult(
        items=[], total_count=0, page=1, page_size=25
    )

    now = utc_now()
    admin_session = SessionContext(
        user_id=uuid4(),
        username="sysadmin",
        role=RoleName.ADMINISTRATOR,
        authenticated_at=now,
        last_activity_at=now,
        computer_name="ADMIN-PC",
    )
    dashboard = AdminDashboard(user_service, audit_service, admin_session)
    qapp.processEvents()

    tabs = dashboard.findChild(QTabWidget)
    assert tabs is not None
    tab_titles = [tabs.tabText(i) for i in range(tabs.count())]
    assert tab_titles == ["User Management", "Audit Log Viewer"]

    forbidden_terms = ("chat", "parse", "document", "create case", "reopen case")
    widget_texts = " ".join(
        w.text().lower() for w in dashboard.findChildren(type(dashboard.create_io_btn))
    )
    for term in forbidden_terms:
        assert term not in widget_texts
