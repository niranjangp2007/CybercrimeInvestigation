"""Qt AbstractTableModel for paginated authorised cases."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

from app.models.case import Case

_ROOT_INDEX = QModelIndex()


class CaseTableModel(QAbstractTableModel):
    """Tabular Qt model backed by paginated Case records."""

    HEADERS = (
        "Crime Number",
        "Incident Date",
        "Police Station",
        "District",
        "Status",
        "Created At",
    )

    def __init__(self, cases: list[Case] | None = None) -> None:
        super().__init__()
        self._cases: list[Case] = list(cases or [])

    def set_cases(self, cases: list[Case]) -> None:
        self.beginResetModel()
        self._cases = list(cases)
        self.endResetModel()

    def case_at(self, row: int) -> Case | None:
        if 0 <= row < len(self._cases):
            return self._cases[row]
        return None

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._cases)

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
        case = self._cases[index.row()]
        col = index.column()
        if col == 0:
            return case.crime_number
        if col == 1:
            return case.incident_date.isoformat()
        if col == 2:
            return case.police_station
        if col == 3:
            return case.district
        if col == 4:
            return case.status.value
        if col == 5:
            return case.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
        return None
