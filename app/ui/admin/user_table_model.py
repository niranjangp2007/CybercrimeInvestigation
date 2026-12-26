"""Qt AbstractTableModel for paginated Investigating Officer and Administrator accounts."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

from app.models.user import User

_ROOT_INDEX = QModelIndex()


class UserTableModel(QAbstractTableModel):
    """Tabular Qt model backed by paginated User records."""

    HEADERS = ("Username", "Role", "Status", "Failed Logins", "Created At")

    def __init__(self, users: list[User] | None = None) -> None:
        super().__init__()
        self._users: list[User] = list(users or [])

    def set_users(self, users: list[User]) -> None:
        self.beginResetModel()
        self._users = list(users)
        self.endResetModel()

    def user_at(self, row: int) -> User | None:
        if 0 <= row < len(self._users):
            return self._users[row]
        return None

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._users)

    def columnCount(
        self, parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX
    ) -> int:
        if parent.isValid():
            return 0
        return len(self.HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Horizontal
            and 0 <= section < len(self.HEADERS)
        ):
            return self.HEADERS[section]
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        user = self._users[index.row()]
        col = index.column()
        if col == 0:
            return user.username
        if col == 1:
            return user.role.value
        if col == 2:
            return "Active" if user.is_active else "Inactive"
        if col == 3:
            return str(user.failed_login_attempts)
        if col == 4:
            return user.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
        return None
