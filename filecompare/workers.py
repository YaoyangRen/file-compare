from __future__ import annotations

from threading import Event

from PySide6.QtCore import QThread, Signal

from .diff_engine import ComparisonCancelled, add_intraline, compare_files
from .domain import CompareOptions, PairItem


class CompareWorker(QThread):
    result_ready = Signal(str, object)
    failure = Signal(str, str)
    progress = Signal(int, int)

    def __init__(self, tasks: list[PairItem], options: CompareOptions, detailed: bool = False, parent=None):
        super().__init__(parent)
        self.tasks = [task.clone() for task in tasks]
        self.options = options
        self.detailed = detailed
        self.cancel_event = Event()
        self.cancelled = False

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        for index, task in enumerate(self.tasks):
            if self.cancel_event.is_set():
                self.cancelled = True
                break
            try:
                if self.detailed and task.result is not None:
                    result = add_intraline(task.result, self.options, self.cancel_event)
                else:
                    result = compare_files(task.old, task.new, self.options, self.cancel_event, self.detailed)
                self.result_ready.emit(task.uid, result)
            except ComparisonCancelled:
                self.cancelled = True
                break
            except Exception as exc:
                self.failure.emit(task.uid, f"{type(exc).__name__}：{exc}")
            self.progress.emit(index + 1, len(self.tasks))
