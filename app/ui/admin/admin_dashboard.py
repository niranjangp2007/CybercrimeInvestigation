"""Administrator dashboard: user management & audit logs only (no investigation UI)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.constants import AuditResult, RoleName
from app.core.exceptions import AppError
from app.models.audit import AuditLogRecord, PageResult
from app.models.user import SessionContext, User
from app.services.audit_service import AuditService
from app.services.user_service import UserService
from app.ui.admin.audit_table_model import AuditTableModel
from app.ui.admin.create_io_dialog import CreateIODialog
from app.ui.admin.user_table_model import UserTableModel
from app.ui.widgets.pagination import PaginationWidget
from app.ui.widgets.worker import run_in_background


class AdminDashboard(QWidget):
    """Administrator-only interface: IO account lifecycle and audit log viewer."""

    def __init__(
        self,
        user_service: UserService,
        audit_service: AuditService,
        session: SessionContext,
        *,
        page_size: int = 25,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._user_service = user_service
        self._audit_service = audit_service
        self._session = session
        self._page_size = page_size

        self._users_page = 1
        self._audit_page = 1
        self._user_model = UserTableModel()
        self._audit_model = AuditTableModel()

        self._build_ui()
        self.refresh_users()
        self.refresh_audit_logs()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        banner = QFrame()
        banner.setObjectName("CardPanel")
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(16, 12, 16, 12)
        title = QLabel(f"System Administration — {self._session.username}")
        title.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0f172a;")
        subtitle = QLabel(
            "Manage Investigating Officer accounts and review append-only audit logs. "
            "Ordinary investigation workflows are restricted to Investigating Officers."
        )
        subtitle.setStyleSheet("color: #475569;")
        banner_layout.addWidget(title)
        banner_layout.addWidget(subtitle)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_users_tab(), "User Management")
        self.tabs.addTab(self._build_audit_tab(), "Audit Log Viewer")

        root.addWidget(banner)
        root.addWidget(self.tabs, 1)

    def _build_users_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.create_io_btn = QPushButton("+ Create IO Account")
        self.create_io_btn.setObjectName("PrimaryButton")
        self.create_io_btn.clicked.connect(self._open_create_io_dialog)

        self.toggle_status_btn = QPushButton("Activate / Deactivate IO")
        self.toggle_status_btn.setEnabled(False)
        self.toggle_status_btn.clicked.connect(self._toggle_selected_io_status)

        self.refresh_users_btn = QPushButton("Refresh")
        self.refresh_users_btn.clicked.connect(self.refresh_users)

        toolbar.addWidget(self.create_io_btn)
        toolbar.addWidget(self.toggle_status_btn)
        toolbar.addStretch()
        toolbar.addWidget(self.refresh_users_btn)

        self.user_table = QTableView()
        self.user_table.setModel(self._user_model)
        self.user_table.setAlternatingRowColors(True)
        self.user_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.user_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.user_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.user_table.verticalHeader().setVisible(False)
        self.user_table.selectionModel().selectionChanged.connect(self._on_user_selected)

        self.users_pagination = PaginationWidget()
        self.users_pagination.page_changed.connect(self._on_users_page_changed)

        layout.addLayout(toolbar)
        layout.addWidget(self.user_table, 1)
        layout.addWidget(self.users_pagination)
        return tab

    def _build_audit_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.audit_action_input = QLineEdit()
        self.audit_action_input.setPlaceholderText(
            "Filter by action (e.g., LOGIN, CASE_CREATED)..."
        )
        self.audit_action_input.returnPressed.connect(self._on_audit_filter_changed)

        self.audit_result_combo = QComboBox()
        self.audit_result_combo.addItem("All Results", None)
        for res in AuditResult:
            self.audit_result_combo.addItem(res.value, res)
        self.audit_result_combo.currentIndexChanged.connect(self._on_audit_filter_changed)

        self.refresh_audit_btn = QPushButton("Refresh")
        self.refresh_audit_btn.clicked.connect(self.refresh_audit_logs)

        toolbar.addWidget(self.audit_action_input, 1)
        toolbar.addWidget(self.audit_result_combo)
        toolbar.addWidget(self.refresh_audit_btn)

        self.audit_table = QTableView()
        self.audit_table.setModel(self._audit_model)
        self.audit_table.setAlternatingRowColors(True)
        self.audit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.audit_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.audit_table.verticalHeader().setVisible(False)

        self.audit_pagination = PaginationWidget()
        self.audit_pagination.page_changed.connect(self._on_audit_page_changed)

        layout.addLayout(toolbar)
        layout.addWidget(self.audit_table, 1)
        layout.addWidget(self.audit_pagination)
        return tab

    def refresh_users(self) -> None:
        run_in_background(
            self,
            self._user_service.list_users,
            args=(self._session,),
            kwargs={"page": self._users_page, "page_size": self._page_size},
            on_success=self._on_users_loaded,
            on_error=self._on_error,
        )

    def _on_users_loaded(self, page_result: PageResult[User]) -> None:
        self._user_model.set_users(page_result.items)
        self.users_pagination.update_state(
            page=page_result.page,
            total_pages=page_result.total_pages,
            total_count=page_result.total_count,
        )
        self.toggle_status_btn.setEnabled(False)

    def _on_users_page_changed(self, page: int) -> None:
        self._users_page = page
        self.refresh_users()

    def _selected_user(self) -> User | None:
        rows = self.user_table.selectionModel().selectedRows()
        if not rows:
            return None
        return self._user_model.user_at(rows[0].row())

    def _on_user_selected(self) -> None:
        user = self._selected_user()
        can_toggle = user is not None and user.role == RoleName.INVESTIGATING_OFFICER
        self.toggle_status_btn.setEnabled(can_toggle)
        if user is not None and can_toggle:
            self.toggle_status_btn.setText(
                "Deactivate IO" if user.is_active else "Activate IO"
            )
        else:
            self.toggle_status_btn.setText("Activate / Deactivate IO")

    def _open_create_io_dialog(self) -> None:
        dialog = CreateIODialog(self._user_service, self._session, parent=self)
        dialog.user_created.connect(lambda _u: (self.refresh_users(), self.refresh_audit_logs()))
        dialog.exec()

    def _toggle_selected_io_status(self) -> None:
        user = self._selected_user()
        if user is None or user.role != RoleName.INVESTIGATING_OFFICER:
            return
        new_state = not user.is_active
        verb = "activate" if new_state else "deactivate"
        confirm = QMessageBox.question(
            self,
            "Confirm Account Status Change",
            f"Are you sure you want to {verb} Investigating Officer '{user.username}'?",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        run_in_background(
            self,
            self._user_service.set_user_active_status,
            args=(self._session,),
            kwargs={"target_user_id": user.id, "is_active": new_state},
            on_success=lambda _u: (self.refresh_users(), self.refresh_audit_logs()),
            on_error=self._on_error,
        )

    def _on_audit_filter_changed(self) -> None:
        self._audit_page = 1
        self.refresh_audit_logs()

    def _on_audit_page_changed(self, page: int) -> None:
        self._audit_page = page
        self.refresh_audit_logs()

    def refresh_audit_logs(self) -> None:
        action_filter = self.audit_action_input.text().strip() or None
        result_filter = self.audit_result_combo.currentData()
        run_in_background(
            self,
            self._audit_service.list_audit_logs,
            args=(self._session,),
            kwargs={
                "action_filter": action_filter,
                "result_filter": result_filter,
                "page": self._audit_page,
                "page_size": self._page_size,
            },
            on_success=self._on_audit_loaded,
            on_error=self._on_error,
        )

    def _on_audit_loaded(self, page_result: PageResult[AuditLogRecord]) -> None:
        self._audit_model.set_records(page_result.items)
        self.audit_pagination.update_state(
            page=page_result.page,
            total_pages=page_result.total_pages,
            total_count=page_result.total_count,
        )

    def _on_error(self, exc: Exception) -> None:
        msg = str(exc) if isinstance(exc, AppError) else "Operation failed."
        QMessageBox.warning(self, "Administration", msg)
