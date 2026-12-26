"""Background QRunnable worker to keep database and Argon2id work off the GUI thread."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot


class WorkerSignals(QObject):
    """Qt signals emitted when a background task finishes or errors."""

    finished = Signal(object)
    error = Signal(object)


class FunctionWorker(QRunnable):
    """Executes a callable on Qt's global thread pool and relays its result safely."""

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001 - relayed to UI error handler
            self.signals.error.emit(exc)
        else:
            self.signals.finished.emit(result)


def run_in_background(
    owner: QObject,
    fn: Callable[..., Any],
    *,
    on_success: Callable[[Any], None],
    on_error: Callable[[Exception], None],
    args: tuple[Any, ...] = (),
    kwargs: dict[str, Any] | None = None,
) -> FunctionWorker:
    """Schedule fn on QThreadPool while retaining a reference until completion."""
    worker = FunctionWorker(fn, *args, **(kwargs or {}))
    active_list: list[FunctionWorker] = getattr(owner, "_active_workers", [])
    if not hasattr(owner, "_active_workers"):
        owner._active_workers = active_list  # type: ignore[attr-defined]
    active_list.append(worker)

    def _cleanup() -> None:
        if worker in active_list:
            active_list.remove(worker)

    def _handle_success(res: Any) -> None:
        _cleanup()
        on_success(res)

    def _handle_error(exc: Any) -> None:
        _cleanup()
        on_error(exc)

    worker.signals.finished.connect(_handle_success)
    worker.signals.error.connect(_handle_error)
    QThreadPool.globalInstance().start(worker)
    return worker
