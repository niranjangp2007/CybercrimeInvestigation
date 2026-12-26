"""Main desktop application window with role routing and 30-minute inactivity timeout."""

from __future__ import annotations

import time
from datetime import timedelta

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config.settings import Settings
from app.core.constants import APP_NAME, RoleName
from app.models.user import SessionContext
from app.security.authentication import utc_now
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.case_service import CaseService
from app.services.user_service import UserService
from app.ui.admin.admin_dashboard import AdminDashboard
from app.ui.cases.io_dashboard import IODashboard
from app.ui.login.login_view import LoginView


class _ActivityEventFilter(QObject):
    """Global Qt event filter updating session activity timestamp on user interaction."""

    _ACTIVITY_EVENTS = frozenset(
        {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.KeyPress,
            QEvent.Type.Wheel,
            QEvent.Type.MouseMove,
        }
    )

    def __init__(self, on_activity_cb, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._on_activity = on_activity_cb
        self._last_ping = 0.0

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in self._ACTIVITY_EVENTS:
            now_mono = time.monotonic()
            if now_mono - self._last_ping >= 5.0:
                self._last_ping = now_mono
                self._on_activity()
        return super().eventFilter(watched, event)


class MainWindow(QMainWindow):
    """Top-level window switching between Login, IO Dashboard, and Admin Dashboard."""

    def __init__(
        self,
        *,
        settings: Settings,
        auth_service: AuthService,
        user_service: UserService,
        case_service: CaseService,
        audit_service: AuditService,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._auth_service = auth_service
        self._user_service = user_service
        self._case_service = case_service
        self._audit_service = audit_service

        self._session: SessionContext | None = None
        self._dashboard_widget: QWidget | None = None

        self.setWindowTitle(APP_NAME)
        self.resize(1120, 740)

        self._build_ui()
        self._setup_inactivity_monitor()

    def _build_ui(self) -> None:
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header_bar = QFrame()
        self.header_bar.setObjectName("HeaderBar")
        self.header_bar.setFixedHeight(52)
        header_layout = QHBoxLayout(self.header_bar)
        header_layout.setContentsMargins(16, 8, 16, 8)

        self.header_title = QLabel(APP_NAME)
        self.header_title.setStyleSheet("font-size: 11.5pt; font-weight: 700;")

        self.session_label = QLabel("")
        self.session_label.setStyleSheet("color: #cbd5e1;")

        self.logout_btn = QPushButton("Log Out")
        self.logout_btn.setObjectName("DangerButton")
        self.logout_btn.clicked.connect(lambda: self._perform_logout(timed_out=False))

        header_layout.addWidget(self.header_title)
        header_layout.addStretch()
        header_layout.addWidget(self.session_label)
        header_layout.addSpacing(12)
        header_layout.addWidget(self.logout_btn)
        self.header_bar.hide()

        self.stack = QStackedWidget()
        self.login_view = LoginView(self._auth_service)
        self.login_view.login_succeeded.connect(self._on_login_succeeded)
        self.stack.addWidget(self.login_view)

        root.addWidget(self.header_bar)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(container)

    def _setup_inactivity_monitor(self) -> None:
        self._event_filter = _ActivityEventFilter(self._touch_session, self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._event_filter)

        self._inactivity_timer = QTimer(self)
        self._inactivity_timer.setInterval(15_000)
        self._inactivity_timer.timeout.connect(self._check_inactivity)
        self._inactivity_timer.start()

    def _touch_session(self) -> None:
        if self._session is not None and self._session.is_active_session:
            self._session.last_activity_at = utc_now()

    def _check_inactivity(self) -> None:
        if self._session is None or not self._session.is_active_session:
            return
        timeout = timedelta(minutes=self._settings.security.inactivity_timeout_minutes)
        if (utc_now() - self._session.last_activity_at) >= timeout:
            self._perform_logout(timed_out=True)

    def _on_login_succeeded(self, session: SessionContext) -> None:
        self._session = session
        self._remove_dashboard_widget()

        if session.role == RoleName.ADMINISTRATOR:
            dashboard: QWidget = AdminDashboard(
                self._user_service,
                self._audit_service,
                session,
                page_size=self._settings.page_size,
            )
            role_display = "Administrator"
        else:
            dashboard = IODashboard(
                self._case_service,
                session,
                page_size=self._settings.page_size,
            )
            role_display = "Investigating Officer"

        self._dashboard_widget = dashboard
        self.stack.addWidget(dashboard)
        self.stack.setCurrentWidget(dashboard)
        self.session_label.setText(f"{session.username} ({role_display})")
        self.header_bar.show()

    def _remove_dashboard_widget(self) -> None:
        if self._dashboard_widget is not None:
            self.stack.removeWidget(self._dashboard_widget)
            self._dashboard_widget.deleteLater()
            self._dashboard_widget = None

    def _perform_logout(self, *, timed_out: bool) -> None:
        session = self._session
        self._session = None
        if session is not None:
            self._auth_service.logout(session, timed_out=timed_out)

        self.header_bar.hide()
        self.session_label.clear()
        self._remove_dashboard_widget()
        self.login_view.clear_inputs()
        if timed_out:
            self.login_view.show_notice(
                "Your session was logged out after 30 minutes of inactivity."
            )
        self.stack.setCurrentWidget(self.login_view)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._session is not None and self._session.is_active_session:
            self._auth_service.logout(self._session, timed_out=False)
            self._session = None
        super().closeEvent(event)
