"""Login screen with validation and background authentication."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.constants import APP_NAME, APP_SUBTITLE
from app.core.exceptions import AppError
from app.models.user import SessionContext
from app.services.auth_service import AuthService
from app.ui.widgets.worker import run_in_background


class LoginView(QWidget):
    """Authentication screen shown before role-based dashboards."""

    login_succeeded = Signal(object)

    def __init__(self, auth_service: AuthService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self._busy = False
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.addStretch()

        row = QHBoxLayout()
        row.addStretch()

        card = QFrame()
        card.setObjectName("CardPanel")
        card.setFixedWidth(430)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 28, 28, 28)
        card_layout.setSpacing(14)

        title = QLabel(APP_NAME)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 16pt; font-weight: 700; color: #0f172a;")

        subtitle = QLabel(APP_SUBTITLE)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet("font-size: 9.5pt; color: #475569;")

        self.notice_label = QLabel()
        self.notice_label.setObjectName("InfoBanner")
        self.notice_label.setWordWrap(True)
        self.notice_label.hide()

        form = QFormLayout()
        form.setSpacing(10)

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter username")
        self.username_input.setMaxLength(100)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Enter password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

        form.addRow("Username:", self.username_input)
        form.addRow("Password:", self.password_input)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        self.login_button = QPushButton("Log In")
        self.login_button.setObjectName("PrimaryButton")
        self.login_button.setDefault(True)
        self.login_button.clicked.connect(self._on_login_clicked)
        self.password_input.returnPressed.connect(self._on_login_clicked)
        self.username_input.returnPressed.connect(self._on_login_clicked)

        footer = QLabel(
            "Authorised personnel only. All access attempts are audited locally."
        )
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setWordWrap(True)
        footer.setStyleSheet("font-size: 8.5pt; color: #64748b;")

        card_layout.addWidget(title)
        card_layout.addWidget(subtitle)
        card_layout.addWidget(self.notice_label)
        card_layout.addLayout(form)
        card_layout.addWidget(self.error_label)
        card_layout.addWidget(self.login_button)
        card_layout.addWidget(footer)

        row.addWidget(card)
        row.addStretch()
        outer.addLayout(row)
        outer.addStretch()

    def show_notice(self, message: str) -> None:
        self.notice_label.setText(message)
        self.notice_label.show()

    def clear_inputs(self) -> None:
        self.username_input.clear()
        self.password_input.clear()
        self.error_label.clear()
        self.error_label.hide()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.username_input.setEnabled(not busy)
        self.password_input.setEnabled(not busy)
        self.login_button.setEnabled(not busy)
        self.login_button.setText("Authenticating..." if busy else "Log In")

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _on_login_clicked(self) -> None:
        if self._busy:
            return
        self.error_label.hide()
        self.notice_label.hide()

        username = self.username_input.text().strip()
        password = self.password_input.text()
        if not username:
            self._show_error("Please enter your username.")
            self.username_input.setFocus()
            return
        if not password:
            self._show_error("Please enter your password.")
            self.password_input.setFocus()
            return

        self._set_busy(True)
        run_in_background(
            self,
            self._auth.login,
            args=(username, password),
            on_success=self._handle_login_success,
            on_error=self._handle_login_error,
        )

    def _handle_login_success(self, session: SessionContext) -> None:
        self._set_busy(False)
        self.clear_inputs()
        self.login_succeeded.emit(session)

    def _handle_login_error(self, exc: Exception) -> None:
        self._set_busy(False)
        self.password_input.clear()
        if isinstance(exc, AppError):
            self._show_error(str(exc))
        else:
            self._show_error("Unable to complete login due to a system error.")
