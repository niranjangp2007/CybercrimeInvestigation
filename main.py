"""Desktop entry point for the Cybercrime Investigation System (Phase 1)."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from app.config.logging_config import configure_logging
from app.config.settings import Settings
from app.core.constants import APP_NAME
from app.core.exceptions import AppError
from app.database.connection import DatabaseManager
from app.security.password_hasher import PasswordManager
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.case_service import CaseService
from app.services.user_service import UserService
from app.ui.dashboard.main_window import MainWindow
from app.ui.widgets.theme import APP_STYLESHEET


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(APP_STYLESHEET)

    try:
        settings = Settings.from_env(role="app")
        configure_logging(settings.log_dir)
        db = DatabaseManager(settings.db)
        db.open()
        db.check_connectivity()
    except AppError as exc:
        QMessageBox.critical(
            None,
            f"{APP_NAME} — Startup Error",
            f"Unable to start application:\n\n{exc}",
        )
        return 1

    try:
        password_mgr = PasswordManager.from_config(settings.security)
        timeout = settings.security.inactivity_timeout_minutes
        audit_service = AuditService(db, inactivity_timeout_minutes=timeout)
        auth_service = AuthService(
            db, password_mgr, settings.security, audit_service=audit_service
        )
        user_service = UserService(
            db, password_mgr, audit_service=audit_service, inactivity_timeout_minutes=timeout
        )
        case_service = CaseService(
            db, audit_service=audit_service, inactivity_timeout_minutes=timeout
        )

        window = MainWindow(
            settings=settings,
            auth_service=auth_service,
            user_service=user_service,
            case_service=case_service,
            audit_service=audit_service,
        )
        window.show()
        return app.exec()
    finally:
        logging.getLogger(__name__).info("Shutting down database connection pool.")
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
