"""Case creation dialog enforcing manual existing evidence folder & duplicate warnings."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.exceptions import AppError
from app.models.case import Case, CaseCreateRequest, DuplicateCrimeWarning
from app.models.user import SessionContext
from app.services.case_service import CaseService
from app.ui.widgets.worker import run_in_background


class CaseCreateDialog(QDialog):
    """Modal dialog for registering a new cybercrime investigation case."""

    case_created = Signal(object)

    def __init__(
        self,
        case_service: CaseService,
        session: SessionContext,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._case_service = case_service
        self._session = session
        self._busy = False
        self._pending_request: CaseCreateRequest | None = None

        self.setWindowTitle("Create Investigation Case")
        self.setMinimumWidth(560)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.crime_number_input = QLineEdit()
        self.crime_number_input.setPlaceholderText("e.g., Cr.No. 42/2026")
        self.crime_number_input.setMaxLength(100)

        self.incident_date_input = QDateEdit()
        self.incident_date_input.setCalendarPopup(True)
        self.incident_date_input.setDisplayFormat("yyyy-MM-dd")
        self.incident_date_input.setMaximumDate(QDate.currentDate())
        self.incident_date_input.setDate(QDate.currentDate())

        self.police_station_input = QLineEdit()
        self.police_station_input.setPlaceholderText("Enter police station name")
        self.police_station_input.setMaxLength(150)

        self.district_input = QLineEdit()
        self.district_input.setPlaceholderText("Enter district name")
        self.district_input.setMaxLength(150)

        self.description_input = QPlainTextEdit()
        self.description_input.setPlaceholderText("Enter brief case summary and incident details")
        self.description_input.setMinimumHeight(100)

        folder_row = QHBoxLayout()
        self.evidence_folder_input = QLineEdit()
        self.evidence_folder_input.setReadOnly(True)
        self.evidence_folder_input.setPlaceholderText(
            "Select an existing folder (never auto-created)"
        )
        self.browse_folder_button = QPushButton("Select Folder...")
        self.browse_folder_button.clicked.connect(self._on_browse_folder)
        folder_row.addWidget(self.evidence_folder_input, 1)
        folder_row.addWidget(self.browse_folder_button)

        form.addRow("Crime Number *:", self.crime_number_input)
        form.addRow("Incident Date *:", self.incident_date_input)
        form.addRow("Police Station *:", self.police_station_input)
        form.addRow("District *:", self.district_input)
        form.addRow("Description *:", self.description_input)
        form.addRow("Evidence Folder *:", folder_row)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.submit_button = QPushButton("Create Case")
        self.submit_button.setObjectName("PrimaryButton")
        self.submit_button.clicked.connect(self._on_submit)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.submit_button)

        layout.addLayout(form)
        layout.addWidget(self.error_label)
        layout.addLayout(buttons)

    def _on_browse_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Select Existing Evidence Folder",
            self.evidence_folder_input.text().strip(),
            QFileDialog.Option.ShowDirsOnly,
        )
        if selected:
            self.evidence_folder_input.setText(selected)
            self.error_label.hide()

    def build_validated_request(self) -> CaseCreateRequest | None:
        """Validate UI form inputs and return a CaseCreateRequest or display an error."""
        self.error_label.hide()
        crime_number = self.crime_number_input.text().strip()
        police_station = self.police_station_input.text().strip()
        district = self.district_input.text().strip()
        description = self.description_input.toPlainText().strip()
        folder_raw = self.evidence_folder_input.text().strip()

        qdate = self.incident_date_input.date()
        incident_dt = date(qdate.year(), qdate.month(), qdate.day())

        if not crime_number:
            self._show_error("Crime number is required.")
            return None
        if incident_dt > date.today():
            self._show_error("Incident date cannot be in the future.")
            return None
        if not police_station:
            self._show_error("Police station is required.")
            return None
        if not district:
            self._show_error("District is required.")
            return None
        if not description:
            self._show_error("Description is required.")
            return None
        if not folder_raw:
            self._show_error("You must manually select an existing evidence folder.")
            return None
        folder_path = Path(folder_raw)
        if not folder_path.exists() or not folder_path.is_dir():
            self._show_error("Selected evidence folder does not exist or is not a directory.")
            return None

        return CaseCreateRequest(
            crime_number=crime_number,
            incident_date=incident_dt,
            police_station=police_station,
            district=district,
            description=description,
            evidence_folder_path=str(folder_path),
        )

    def _show_error(self, msg: str) -> None:
        self.error_label.setText(msg)
        self.error_label.show()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.submit_button.setEnabled(not busy)
        self.browse_folder_button.setEnabled(not busy)
        self.cancel_button.setEnabled(not busy)
        self.submit_button.setText("Saving..." if busy else "Create Case")

    def _on_submit(self) -> None:
        if self._busy:
            return
        req = self.build_validated_request()
        if req is None:
            return
        self._pending_request = req
        self._set_busy(True)
        run_in_background(
            self,
            self._case_service.check_duplicate_crime_number,
            args=(self._session,),
            kwargs={
                "crime_number": req.crime_number,
                "police_station": req.police_station,
            },
            on_success=self._on_duplicate_checked,
            on_error=self._on_error,
        )

    def _on_duplicate_checked(self, warning: DuplicateCrimeWarning) -> None:
        assert self._pending_request is not None
        if warning.match_count > 0:
            answer = QMessageBox.warning(
                self,
                "Duplicate Crime Number Warning",
                (
                    f"Crime number '{warning.crime_number}' already exists in "
                    f"{warning.match_count} case(s) "
                    f"({warning.same_station_count} at "
                    f"'{self._pending_request.police_station}').\n\n"
                    "Crime numbers are not required to be globally unique. "
                    "Do you want to proceed with creating this case?"
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._set_busy(False)
                return

        run_in_background(
            self,
            self._case_service.create_case,
            args=(self._session, self._pending_request),
            on_success=self._on_created,
            on_error=self._on_error,
        )

    def _on_created(self, created_case: Case) -> None:
        self._set_busy(False)
        self.case_created.emit(created_case)
        self.accept()

    def _on_error(self, exc: Exception) -> None:
        self._set_busy(False)
        if isinstance(exc, AppError):
            self._show_error(str(exc))
        else:
            self._show_error("Failed to create case due to an unexpected system error.")
