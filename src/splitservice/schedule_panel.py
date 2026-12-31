"""The fields that appear when "Schedule start" is clicked."""

from collections.abc import Callable
from datetime import datetime, timedelta

from PySide6.QtCore import QDate, QDateTime, QTime, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from splitservice.schedule import Schedule

DATETIME_FORMAT = "yyyy-MM-dd HH:mm"
DEFAULT_START_DELAY = timedelta(minutes=5)
DEFAULT_LENGTH = timedelta(hours=2)


def to_qdatetime(value: datetime) -> QDateTime:
    return QDateTime(QDate(value.year, value.month, value.day), QTime(value.hour, value.minute))


def to_datetime(value: QDateTime) -> datetime:
    date, time = value.date(), value.time()
    return datetime(date.year(), date.month(), date.day(), time.hour(), time.minute())


class SchedulePanel(QWidget):
    schedule_requested = Signal(Schedule)
    cancel_requested = Signal()

    def __init__(self, now: Callable[[], datetime] = datetime.now) -> None:
        super().__init__()
        self._now = now
        self._armed = False

        self.start_edit = QDateTimeEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat(DATETIME_FORMAT)
        self.start_edit.setToolTip("Recording starts automatically at this time.")

        self.stop_combo = QComboBox()
        self.stop_combo.addItem("Do not stop automatically", None)
        self.stop_combo.addItem("Stop after", "after")
        self.stop_combo.addItem("Stop at", "at")
        self.stop_combo.setToolTip("Optionally stop the recording automatically.")
        self.length_edit = QTimeEdit()
        self.length_edit.setDisplayFormat("H:mm")
        self.length_edit.setToolTip("Maximum recording length in hours and minutes.")
        self.stop_at_edit = QDateTimeEdit()
        self.stop_at_edit.setCalendarPopup(True)
        self.stop_at_edit.setDisplayFormat(DATETIME_FORMAT)
        self.stop_at_edit.setToolTip("Recording stops automatically at this time.")

        self.set_button = QPushButton("Set schedule")
        self.set_button.setToolTip("Start recording automatically at the chosen time.")
        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #c0392b;")

        row = QHBoxLayout()
        row.addWidget(QLabel("Start at"))
        row.addWidget(self.start_edit)
        row.addWidget(self.stop_combo)
        row.addWidget(self.length_edit)
        row.addWidget(self.stop_at_edit)
        row.addWidget(self.set_button)
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.error_label)

        self.stop_combo.currentIndexChanged.connect(self._update_stop_fields)
        self.set_button.clicked.connect(self._set_clicked)
        self.prepare()

    def prepare(self) -> None:
        """Fill the fields with sensible values relative to the current time."""
        start = self._now().replace(second=0, microsecond=0) + DEFAULT_START_DELAY
        self.start_edit.setDateTime(to_qdatetime(start))
        self.stop_at_edit.setDateTime(to_qdatetime(start + DEFAULT_LENGTH))
        self.length_edit.setTime(QTime(2, 0))
        self.error_label.clear()
        self._update_stop_fields()

    def set_armed(self, armed: bool) -> None:
        self._armed = armed
        self.set_button.setText("Cancel schedule" if armed else "Set schedule")
        self.set_button.setToolTip(
            "Cancel the scheduled recording." if armed else "Start recording automatically at the chosen time."
        )
        for widget in (self.start_edit, self.stop_combo, self.length_edit, self.stop_at_edit):
            widget.setEnabled(not armed)
        if not armed:
            self._update_stop_fields()

    def build_schedule(self) -> Schedule:
        mode = self.stop_combo.currentData()
        time = self.length_edit.time()
        return Schedule(
            start=to_datetime(self.start_edit.dateTime()),
            max_length=timedelta(hours=time.hour(), minutes=time.minute()) if mode == "after" else None,
            stop_at=to_datetime(self.stop_at_edit.dateTime()) if mode == "at" else None,
        )

    def _update_stop_fields(self) -> None:
        mode = self.stop_combo.currentData()
        self.length_edit.setVisible(mode == "after")
        self.stop_at_edit.setVisible(mode == "at")

    def _set_clicked(self) -> None:
        if self._armed:
            self.cancel_requested.emit()
            return
        schedule = self.build_schedule()
        error = schedule.validate(self._now())
        self.error_label.setText(error or "")
        if error is None:
            self.schedule_requested.emit(schedule)
