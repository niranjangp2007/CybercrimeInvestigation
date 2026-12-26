"""Case details dialog showing metadata, evidence folder, status history, and reopen."""

from __future__ import annotations

from uuid import UUID

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.constants import CaseStatus
from app.core.exceptions import AppError
from app.models.case import Case, CaseStatusHistoryEntry
from app.models.user import SessionContext
from app.services.case_service import CaseService
from app.ui.widgets.worker import run_in_background


class CaseDetailsDialog(QDialog):
    """Displays an authorised case, its status history, and valid lifecycle transitions."""

    case_updated = Signal(object)

    def __init__(
        self,
        case_service: CaseService,
        session: SessionContext,
        case_id: UUID,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._case_service = case_service
        self._session = session
        self._case_id = case_id
        self._current_case: Case | None = None

        self.setWindowTitle("Case Details")
        self.setMinimumSize(720, 560)
        self._build_ui()
        self._load_details()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        info_group = QGroupBox("Case Information")
        form = QFormLayout(info_group)
        form.setSpacing(6)

        self.crime_label = QLabel("-")
        self.status_label = QLabel("-")
        self.status_label.setStyleSheet("font-weight: 700;")
        self.incident_date_label = QLabel("-")
        self.station_label = QLabel("-")
        self.district_label = QLabel("-")
        self.created_by_label = QLabel("-")
        self.created_at_label = QLabel("-")
        self.evidence_folder_label = QLabel("-")
        self.evidence_folder_label.setWordWrap(True)
        self.evidence_assigned_label = QLabel("-")

        self.description_box = QPlainTextEdit()
        self.description_box.setReadOnly(True)
        self.description_box.setMaximumHeight(110)

        form.addRow("Crime Number:", self.crime_label)
        form.addRow("Status:", self.status_label)
        form.addRow("Incident Date:", self.incident_date_label)
        form.addRow("Police Station:", self.station_label)
        form.addRow("District:", self.district_label)
        form.addRow("Created By:", self.created_by_label)
        form.addRow("Created At:", self.created_at_label)
        form.addRow("Evidence Folder:", self.evidence_folder_label)
        form.addRow("Folder Assigned:", self.evidence_assigned_label)
        form.addRow("Description:", self.description_box)

        history_group = QGroupBox("Case Status History")
        history_layout = QVBoxLayout(history_group)
        self.history_table = QTableWidget(0, 5)
        self.history_table.setHorizontalHeaderLabels(
            ["Timestamp", "Previous Status", "New Status", "Changed By", "Reason"]
        )
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        history_layout.addWidget(self.history_table)

        btn_row = QHBoxLayout()
        self.investigate_btn = QPushButton("Mark Under Investigation")
        self.close_case_btn = QPushButton("Close Case")
        self.reopen_case_btn = QPushButton("Reopen Case")
        self.reopen_case_btn.setObjectName("PrimaryButton")
        self.done_btn = QPushButton("Done")

        self.investigate_btn.clicked.connect(
            lambda: self._transition(CaseStatus.UNDER_INVESTIGATION)
        )
        self.close_case_btn.clicked.connect(lambda: self._transition(CaseStatus.CLOSED))
        self.reopen_case_btn.clicked.connect(lambda: self._transition(CaseStatus.REOPENED))
        self.done_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.investigate_btn)
        btn_row.addWidget(self.close_case_btn)
        btn_row.addWidget(self.reopen_case_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.done_btn)

        layout.addWidget(info_group)
        layout.addWidget(history_group, 1)
        layout.addLayout(btn_row)
        self._update_action_buttons(None)

    def _load_details(self) -> None:
        run_in_background(
            self,
            self._case_service.get_case_details,
            args=(self._session,),
            kwargs={"case_id": self._case_id},
            on_success=self._on_loaded,
            on_error=self._on_error,
        )

    def _on_loaded(self, payload: tuple[Case, list[CaseStatusHistoryEntry]]) -> None:
        case, history = payload
        self._current_case = case
        self.setWindowTitle(f"Case Details — {case.crime_number}")
        self.crime_label.setText(case.crime_number)
        self.status_label.setText(case.status.value)
        self.incident_date_label.setText(case.incident_date.isoformat())
        self.station_label.setText(case.police_station)
        self.district_label.setText(case.district)
        self.created_by_label.setText(case.created_by_username)
        self.created_at_label.setText(case.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"))
        self.evidence_folder_label.setText(case.evidence_folder_path)
        self.evidence_assigned_label.setText(
            f"{case.evidence_folder_assigned_by_username} at "
            f"{case.evidence_folder_assigned_at.astimezone().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        self.description_box.setPlainText(case.description)

        self.history_table.setRowCount(len(history))
        for row_idx, entry in enumerate(history):
            self.history_table.setItem(
                row_idx,
                0,
                QTableWidgetItem(entry.changed_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")),
            )
            self.history_table.setItem(
                row_idx,
                1,
                QTableWidgetItem(entry.previous_status.value if entry.previous_status else "-"),
            )
            self.history_table.setItem(row_idx, 2, QTableWidgetItem(entry.new_status.value))
            self.history_table.setItem(row_idx, 3, QTableWidgetItem(entry.changed_by_username))
            self.history_table.setItem(row_idx, 4, QTableWidgetItem(entry.reason or "-"))

        self._update_action_buttons(case.status)

    def _update_action_buttons(self, status: CaseStatus | None) -> None:
        self.investigate_btn.setVisible(
            status in {CaseStatus.OPEN, CaseStatus.REOPENED}
        )
        self.close_case_btn.setVisible(
            status in {CaseStatus.OPEN, CaseStatus.UNDER_INVESTIGATION, CaseStatus.REOPENED}
        )
        self.reopen_case_btn.setVisible(status == CaseStatus.CLOSED)

    def _transition(self, target_status: CaseStatus) -> None:
        reason, ok = QInputDialog.getText(
            self,
            f"Transition Case to {target_status.value}",
            "Optional reason for status change:",
        )
        if not ok:
            return
        if target_status == CaseStatus.REOPENED:
            fn = self._case_service.reopen_case
            kwargs = {"case_id": self._case_id, "reason": reason.strip() or None}
        else:
            fn = self._case_service.transition_case_status
            kwargs = {
                "case_id": self._case_id,
                "new_status": target_status,
                "reason": reason.strip() or None,
            }

        run_in_background(
            self,
            fn,
            args=(self._session,),
            kwargs=kwargs,
            on_success=self._on_transitioned,
            on_error=self._on_error,
        )

    def _on_transitioned(self, updated_case: Case) -> None:
        self.case_updated.emit(updated_case)
        self._load_details()

    def _on_error(self, exc: Exception) -> None:
        msg = str(exc) if isinstance(exc, AppError) else "Failed to load or update case."
        QMessageBox.critical(self, "Case Error", msg)
