"""Qt AbstractTableModel for paginated append-only audit records."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

from app.models.audit import AuditLogRecord

_ROOT_INDEX = QModelIndex()


class AuditTableModel(QAbstractTableModel):
    """Tabular Qt model backed by paginated AuditLogRecord rows."""

    HEADERS = (
        "Timestamp",
        "Actor",
        "Action",
        "Result",
        "Entity Type",
        "Entity ID",
        "Computer",
        "Details",
    )

    def __init__(self, records: list[AuditLogRecord] | None = None) -> None:
        super().__init__()
        self._records: list[AuditLogRecord] = list(records or [])

    def set_records(self, records: list[AuditLogRecord]) -> None:
        self.beginResetModel()
        self._records = list(records)
        self.endResetModel()

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._records)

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
        rec = self._records[index.row()]
        col = index.column()
        if col == 0:
            return rec.occurred_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        if col == 1:
            return rec.actor_username or (str(rec.actor_id) if rec.actor_id else "anonymous")
        if col == 2:
            return str(rec.action)
        if col == 3:
            return rec.result.value
        if col == 4:
            return rec.entity_type
        if col == 5:
            return rec.entity_id or "-"
        if col == 6:
            return rec.computer_name
        if col == 7:
            return json.dumps(rec.details, separators=(",", ":")) if rec.details else "{}"
        return None
