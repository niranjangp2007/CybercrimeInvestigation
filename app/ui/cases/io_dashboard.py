"""Investigating Officer dashboard with case search, Model/View list, and recent activity."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.core.constants import CaseStatus
from app.core.exceptions import AppError
from app.models.audit import PageResult
from app.models.case import Case, CaseActivitySummary
from app.models.user import SessionContext
from app.services.case_service import CaseService
from app.ui.cases.case_create_dialog import CaseCreateDialog
from app.ui.cases.case_details_dialog import CaseDetailsDialog
from app.ui.cases.case_table_model import CaseTableModel
from app.ui.widgets.pagination import PaginationWidget
from app.ui.widgets.worker import run_in_background


class IODashboard(QWidget):
    """Dashboard dedicated exclusively to Investigating Officers."""

    def __init__(
        self,
        case_service: CaseService,
        session: SessionContext,
        *,
        page_size: int = 25,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._case_service = case_service
        self._session = session
        self._page_size = page_size
        self._current_page = 1

        self._model = CaseTableModel()
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Welcome section
        welcome_card = QFrame()
        welcome_card.setObjectName("CardPanel")
        welcome_layout = QHBoxLayout(welcome_card)
        welcome_layout.setContentsMargins(16, 12, 16, 12)

        text_col = QVBoxLayout()
        welcome_title = QLabel(f"Welcome, {self._session.username}")
        welcome_title.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0f172a;")
        welcome_sub = QLabel(
            "Authorised Investigation Cases — Select a case to view details or create a new case."
        )
        welcome_sub.setStyleSheet("color: #475569;")
        text_col.addWidget(welcome_title)
        text_col.addWidget(welcome_sub)

        self.create_case_btn = QPushButton("+ Create Case")
        self.create_case_btn.setObjectName("PrimaryButton")
        self.create_case_btn.clicked.connect(self._open_create_case)

        welcome_layout.addLayout(text_col, 1)
        welcome_layout.addWidget(self.create_case_btn)

        # Search and filter toolbar
        toolbar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by crime number, station, or district...")
        self.search_input.returnPressed.connect(self._on_search_triggered)

        self.status_combo = QComboBox()
        self.status_combo.addItem("All Statuses", None)
        for status in CaseStatus:
            self.status_combo.addItem(status.value, status)
        self.status_combo.currentIndexChanged.connect(self._on_search_triggered)

        self.search_btn = QPushButton("Search")
        self.search_btn.clicked.connect(self._on_search_triggered)

        self.view_details_btn = QPushButton("View Details")
        self.view_details_btn.setEnabled(False)
        self.view_details_btn.clicked.connect(self._open_selected_case)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_data)

        toolbar.addWidget(self.search_input, 1)
        toolbar.addWidget(self.status_combo)
        toolbar.addWidget(self.search_btn)
        toolbar.addWidget(self.view_details_btn)
        toolbar.addWidget(self.refresh_btn)

        # Main split: table + recent activity
        content_row = QHBoxLayout()

        left_col = QVBoxLayout()
        self.case_table = QTableView()
        self.case_table.setModel(self._model)
        self.case_table.setAlternatingRowColors(True)
        self.case_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.case_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.case_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.case_table.verticalHeader().setVisible(False)
        self.case_table.doubleClicked.connect(self._on_row_double_clicked)
        self.case_table.selectionModel().selectionChanged.connect(self._on_selection_changed)

        self.pagination = PaginationWidget()
        self.pagination.page_changed.connect(self._on_page_changed)

        left_col.addWidget(self.case_table, 1)
        left_col.addWidget(self.pagination)

        activity_card = QFrame()
        activity_card.setObjectName("CardPanel")
        activity_card.setFixedWidth(300)
        act_layout = QVBoxLayout(activity_card)
        act_layout.setContentsMargins(12, 12, 12, 12)
        act_header = QLabel("Recent Case Activity")
        act_header.setStyleSheet("font-weight: 700; font-size: 10.5pt; color: #0f172a;")
        self.activity_list = QListWidget()
        self.activity_list.setWordWrap(True)
        act_layout.addWidget(act_header)
        act_layout.addWidget(self.activity_list, 1)

        content_row.addLayout(left_col, 1)
        content_row.addWidget(activity_card)

        root.addWidget(welcome_card)
        root.addLayout(toolbar)
        root.addLayout(content_row, 1)

    def refresh_data(self) -> None:
        self._load_cases()
        self._load_recent_activity()

    def _on_search_triggered(self) -> None:
        self._current_page = 1
        self._load_cases()

    def _on_page_changed(self, page: int) -> None:
        self._current_page = page
        self._load_cases()

    def _load_cases(self) -> None:
        search = self.search_input.text().strip() or None
        status_filter = self.status_combo.currentData()
        run_in_background(
            self,
            self._case_service.list_authorized_cases,
            args=(self._session,),
            kwargs={
                "search": search,
                "status_filter": status_filter,
                "page": self._current_page,
                "page_size": self._page_size,
            },
            on_success=self._on_cases_loaded,
            on_error=self._on_error,
        )

    def _on_cases_loaded(self, page_result: PageResult[Case]) -> None:
        self._model.set_cases(page_result.items)
        self.pagination.update_state(
            page=page_result.page,
            total_pages=page_result.total_pages,
            total_count=page_result.total_count,
        )
        self.view_details_btn.setEnabled(False)

    def _load_recent_activity(self) -> None:
        run_in_background(
            self,
            self._case_service.list_recent_activity,
            args=(self._session,),
            kwargs={"limit": 10},
            on_success=self._on_activity_loaded,
            on_error=self._on_error,
        )

    def _on_activity_loaded(self, items: list[CaseActivitySummary]) -> None:
        self.activity_list.clear()
        if not items:
            empty_item = QListWidgetItem("No recent case activity recorded.")
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.activity_list.addItem(empty_item)
            return
        for item in items:
            ts = item.changed_at.astimezone().strftime("%Y-%m-%d %H:%M")
            transition = (
                f"{item.previous_status.value} -> {item.new_status.value}"
                if item.previous_status
                else f"Created ({item.new_status.value})"
            )
            text = f"{ts} | {item.crime_number}\n{transition} by {item.changed_by_username}"
            self.activity_list.addItem(QListWidgetItem(text))

    def _on_selection_changed(self) -> None:
        has_sel = bool(self.case_table.selectionModel().selectedRows())
        self.view_details_btn.setEnabled(has_sel)

    def _on_row_double_clicked(self, index: QModelIndex) -> None:
        case = self._model.case_at(index.row())
        if case is not None:
            self._show_case_details(case)

    def _open_selected_case(self) -> None:
        rows = self.case_table.selectionModel().selectedRows()
        if not rows:
            return
        case = self._model.case_at(rows[0].row())
        if case is not None:
            self._show_case_details(case)

    def _show_case_details(self, case: Case) -> None:
        dialog = CaseDetailsDialog(self._case_service, self._session, case.id, parent=self)
        dialog.case_updated.connect(lambda _c: self.refresh_data())
        dialog.exec()
        self.refresh_data()

    def _open_create_case(self) -> None:
        dialog = CaseCreateDialog(self._case_service, self._session, parent=self)
        dialog.case_created.connect(lambda _c: self.refresh_data())
        dialog.exec()

    def _on_error(self, exc: Exception) -> None:
        msg = str(exc) if isinstance(exc, AppError) else "Failed to load case data."
        QMessageBox.warning(self, "Case Management", msg)
