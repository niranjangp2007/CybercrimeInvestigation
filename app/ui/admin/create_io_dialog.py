"""Dialog for Administrators to create Investigating Officer accounts."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.exceptions import AppError
from app.models.user import SessionContext, User
from app.security.password_hasher import MIN_PASSWORD_LENGTH
from app.services.user_service import UserService
from app.ui.widgets.worker import run_in_background


class CreateIODialog(QDialog):
    """Modal dialog allowing an Administrator to create an IO account."""

    user_created = Signal(object)

    def __init__(
        self,
        user_service: UserService,
        session: SessionContext,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._user_service = user_service
        self._session = session
        self._busy = False

        self.setWindowTitle("Create Investigating Officer Account")
        self.setMinimumWidth(420)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("3-100 chars (letters, digits, ., _, -)")
        self.username_input.setMaxLength(100)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText(f"Minimum {MIN_PASSWORD_LENGTH} characters")

        self.confirm_input = QLineEdit()
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.setPlaceholderText("Re-enter password")

        form.addRow("IO Username *:", self.username_input)
        form.addRow("Password *:", self.password_input)
        form.addRow("Confirm Password *:", self.confirm_input)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.create_button = QPushButton("Create Account")
        self.create_button.setObjectName("PrimaryButton")
        self.create_button.clicked.connect(self._on_submit)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.create_button)

        layout.addLayout(form)
        layout.addWidget(self.error_label)
        layout.addLayout(buttons)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.create_button.setEnabled(not busy)
        self.cancel_button.setEnabled(not busy)
        self.create_button.setText("Creating..." if busy else "Create Account")

    def _on_submit(self) -> None:
        if self._busy:
            return
        self.error_label.hide()

        username = self.username_input.text().strip()
        password = self.password_input.text()
        confirm = self.confirm_input.text()

        if not username:
            self._show_error("Username is required.")
            return
        if len(password) < MIN_PASSWORD_LENGTH:
            self._show_error(
                f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
            )
            return
        if password != confirm:
            self._show_error("Passwords do not match.")
            return

        self._set_busy(True)
        run_in_background(
            self,
            self._user_service.create_investigating_officer,
            args=(self._session,),
            kwargs={"username": username, "password": password},
            on_success=self._on_created,
            on_error=self._on_error,
        )

    def _on_created(self, user: User) -> None:
        self._set_busy(False)
        self.user_created.emit(user)
        self.accept()

    def _on_error(self, exc: Exception) -> None:
        self._set_busy(False)
        if isinstance(exc, AppError):
            self._show_error(str(exc))
        else:
            self._show_error("Failed to create Investigating Officer account.")
