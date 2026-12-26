"""Reusable pagination bar widget for Qt Model/View tables."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget


class PaginationWidget(QWidget):
    """Displays current page state and emits page_changed(new_page)."""

    page_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._page = 1
        self._total_pages = 1

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)

        self._info_label = QLabel("Page 1 of 1 (0 records)")
        self._prev_btn = QPushButton("Previous")
        self._next_btn = QPushButton("Next")

        self._prev_btn.clicked.connect(self._go_prev)
        self._next_btn.clicked.connect(self._go_next)

        layout.addWidget(self._info_label)
        layout.addStretch()
        layout.addWidget(self._prev_btn)
        layout.addWidget(self._next_btn)
        self._refresh_buttons()

    def update_state(self, *, page: int, total_pages: int, total_count: int) -> None:
        self._page = max(1, page)
        self._total_pages = max(1, total_pages)
        self._info_label.setText(
            f"Page {self._page} of {self._total_pages} ({total_count} records)"
        )
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        self._prev_btn.setEnabled(self._page > 1)
        self._next_btn.setEnabled(self._page < self._total_pages)

    def _go_prev(self) -> None:
        if self._page > 1:
            self.page_changed.emit(self._page - 1)

    def _go_next(self) -> None:
        if self._page < self._total_pages:
            self.page_changed.emit(self._page + 1)
