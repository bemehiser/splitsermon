"""Recording controls. The live waveform is drawn by the shared timeline."""

import inspect
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from splitservice.project import Project
from splitservice.recorder import (
    BLOCKSIZE,
    InputDevice,
    Recorder,
    default_input_settings,
    list_input_devices,
    recording_filename,
)
from splitservice.recordings import SOURCE_FILENAME, finish_recording
from splitservice.schedule import Schedule
from splitservice.schedule_panel import SchedulePanel
from splitservice.widgets import make_revert_button


BITRATES_KBPS = {
    "mono": [32, 48, 64, 80, 96, 112, 128, 160, 192],
    "stereo": [64, 96, 128, 160, 192, 224, 256, 320],
}


def format_elapsed(seconds: float) -> str:
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours:d}:{rest // 60:02d}:{rest % 60:02d}"


class FinishWorker(QThread):
    """Moves recordings into service folders and exports their mp3 files off the UI thread."""

    finished_service = Signal(Path)
    failed = Signal(str)

    def __init__(self, files: list[Path], recordings_dir: Path, bitrate_kbps: int) -> None:
        super().__init__()
        self.files = files
        self.recordings_dir = recordings_dir
        self.bitrate_kbps = bitrate_kbps

    def run(self) -> None:
        for wav in self.files:
            try:
                self.finished_service.emit(finish_recording(wav, self.recordings_dir, self.bitrate_kbps))
            except Exception as exc:
                self.failed.emit(f"{wav.name}: {exc}")


class _DeviceComboBox(QComboBox):
    """Refreshes the device list whenever the dropdown is opened."""

    def __init__(self, on_popup: Callable[[], None]) -> None:
        super().__init__()
        self._on_popup = on_popup

    def showPopup(self) -> None:
        self._on_popup()
        super().showPopup()


class RecordingView(QWidget):
    busy_changed = Signal(bool)  # True while recording or exporting, when the project must not change
    service_saved = Signal(Path)  # the service folder that was created
    edit_requested = Signal(Path)  # audio file to open in the editor
    recording_started = Signal()
    live_audio = Signal(object, float, float)  # peaks so far, seconds recorded, peaks per second

    def __init__(
        self,
        project: Project,
        input_settings: Callable[..., tuple[int, int]] = default_input_settings,
        open_stream: Callable | None = None,
        now: Callable[[], datetime] = datetime.now,
        input_devices: Callable[[], list[InputDevice]] = list_input_devices,
    ) -> None:
        super().__init__()
        self.project = project
        self._input_settings = input_settings
        self._open_stream = open_stream
        self._now = now
        self._input_devices = input_devices
        self.recorder: Recorder | None = None
        self._worker: FinishWorker | None = None
        self._exporting = False
        self._schedule: Schedule | None = None
        self._stop_deadline: datetime | None = None
        self._busy = False
        self._edit_when_done = False
        self._last_edited: Path | None = None

        self.record_button = QPushButton("Record")
        self.record_button.setToolTip("Start a new recording of the whole service.")
        self.pause_button = QPushButton("Pause")
        self.pause_button.setToolTip("Pause the recording. Audio is skipped until you resume.")
        self.pause_button.setEnabled(False)
        self.open_button = QPushButton("Open audio file...")
        self.open_button.setToolTip("Load an existing mp3 or wav file to edit it.")
        self.edit_button = QPushButton("Edit recording")
        self.edit_button.setToolTip("Go back to editing the file you last edited, with its saved edits.")
        self.edit_button.setEnabled(False)
        self.schedule_button = QPushButton("Schedule start")
        self.schedule_button.setCheckable(True)
        self.schedule_button.setToolTip("Start recording automatically at a future time.")
        self.schedule_panel = SchedulePanel(now)
        self.schedule_panel.setVisible(False)
        self.schedule_label = QLabel()
        self.keep_recording_button = QPushButton("Keep recording")
        self.keep_recording_button.setToolTip(
            "Cancel the automatic stop and keep recording until you click Stop, for example when the service runs long."
        )
        self.keep_recording_button.setVisible(False)
        self.elapsed_label = QLabel(format_elapsed(0))
        self.elapsed_label.setStyleSheet("font-size: 24px; font-family: monospace;")

        self.device_combo = _DeviceComboBox(self.refresh_devices)
        self.device_combo.setToolTip("Audio input device to record from.")
        self.device_revert = make_revert_button()
        self.channels_combo = QComboBox()
        self.channels_combo.addItem("Mono", "mono")
        self.channels_combo.addItem("Stereo", "stereo")
        self.channels_combo.setToolTip(
            "Mono blends the left and right channels into one. Exported mp3 files are always mono."
        )
        self.channels_revert = make_revert_button()
        self.bitrate_combo = QComboBox()
        self.bitrate_combo.setToolTip(
            "Average bitrate of the exported mp3 files. The choices depend on the channels setting."
        )
        self.bitrate_revert = make_revert_button()

        self.status_label = QLabel("Ready to record.")

        controls = QHBoxLayout()
        controls.addWidget(self.record_button)
        controls.addWidget(self.pause_button)
        controls.addWidget(self.schedule_button)
        controls.addWidget(self.open_button)
        controls.addWidget(self.edit_button)
        controls.addWidget(self.elapsed_label)
        controls.addStretch()
        settings = QHBoxLayout()
        settings.addWidget(QLabel("Input"))
        settings.addWidget(self.device_combo)
        settings.addWidget(self.device_revert)
        settings.addWidget(QLabel("Channels"))
        settings.addWidget(self.channels_combo)
        settings.addWidget(self.channels_revert)
        settings.addWidget(QLabel("MP3 bitrate"))
        settings.addWidget(self.bitrate_combo)
        settings.addWidget(self.bitrate_revert)
        settings.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addLayout(settings)
        layout.addWidget(self.schedule_panel)
        stop_row = QHBoxLayout()
        stop_row.addWidget(self.schedule_label)
        stop_row.addWidget(self.keep_recording_button)
        stop_row.addStretch()
        layout.addLayout(stop_row)
        layout.addWidget(self.status_label)

        self.record_button.clicked.connect(self._toggle_recording)
        self.pause_button.clicked.connect(self._toggle_pause)
        self.open_button.clicked.connect(self._choose_audio_file)
        self.edit_button.clicked.connect(lambda: self.edit_requested.emit(self._last_edited))
        self.keep_recording_button.clicked.connect(self._cancel_auto_stop)
        self.schedule_button.toggled.connect(self._schedule_button_toggled)
        self.schedule_panel.schedule_requested.connect(self._arm_schedule)
        self.schedule_panel.cancel_requested.connect(self._disarm_schedule)
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        self.channels_combo.currentIndexChanged.connect(self._channels_changed)
        self.bitrate_combo.currentIndexChanged.connect(self._bitrate_changed)
        self.device_revert.clicked.connect(lambda: self._revert("input_device"))
        self.channels_revert.clicked.connect(lambda: self._revert("recording_channels"))
        self.bitrate_revert.clicked.connect(lambda: self._revert("mp3_bitrate_kbps"))

        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._refresh)
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(250)
        self._schedule_timer.timeout.connect(self._schedule_tick)

        self.set_project(project)

    @property
    def is_recording(self) -> bool:
        return self.recorder is not None

    def set_project(self, project: Project) -> None:
        self.project = project
        self._load_settings()

    def refresh_devices(self) -> None:
        """Reload available audio input devices while keeping the configured selection if present."""
        selected = self.project.config.get("input_device")
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        self.device_combo.addItem("System default", None)
        for device in self._input_devices():
            self.device_combo.addItem(device.name, device.name)
        index = self.device_combo.findData(selected)
        self.device_combo.setCurrentIndex(index if index >= 0 else 0)
        self.device_combo.blockSignals(False)

    def _load_settings(self) -> None:
        config = self.project.config
        self.refresh_devices()
        self.channels_combo.blockSignals(True)
        self.channels_combo.setCurrentIndex(self.channels_combo.findData(config.get("recording_channels")))
        self.channels_combo.blockSignals(False)
        self._fill_bitrates(config.get("recording_channels"), config.get("mp3_bitrate_kbps"))
        self._update_revert_buttons()

    def _fill_bitrates(self, channels: str, wanted_kbps: int) -> None:
        """List the bitrates for channels and select the one closest to wanted_kbps."""
        rates = BITRATES_KBPS[channels]
        self.bitrate_combo.blockSignals(True)
        self.bitrate_combo.clear()
        for rate in rates:
            self.bitrate_combo.addItem(f"{rate} kbps", rate)
        self.bitrate_combo.setCurrentIndex(self.bitrate_combo.findData(min(rates, key=lambda r: abs(r - wanted_kbps))))
        self.bitrate_combo.blockSignals(False)

    def _update_revert_buttons(self) -> None:
        config = self.project.config
        self.device_revert.setEnabled(not config.is_default("input_device"))
        self.channels_revert.setEnabled(not config.is_default("recording_channels"))
        self.bitrate_revert.setEnabled(not config.is_default("mp3_bitrate_kbps"))

    def _device_changed(self) -> None:
        self.project.config.set("input_device", self.device_combo.currentData())
        self._update_revert_buttons()

    def _channels_changed(self) -> None:
        channels = self.channels_combo.currentData()
        self.project.config.set("recording_channels", channels)
        self._fill_bitrates(channels, self.project.config.get("mp3_bitrate_kbps"))
        self.project.config.set("mp3_bitrate_kbps", self.bitrate_combo.currentData())
        self._update_revert_buttons()

    def _bitrate_changed(self) -> None:
        self.project.config.set("mp3_bitrate_kbps", self.bitrate_combo.currentData())
        self._update_revert_buttons()

    def _revert(self, key: str) -> None:
        self.project.config.reset(key)
        self._load_settings()

    def set_last_edited(self, path: Path | None) -> None:
        """The file the "Edit recording" button goes back to."""
        self._last_edited = path
        self.edit_button.setEnabled(path is not None and not self.is_recording)

    def _choose_audio_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Open audio file", str(self.project.resolve("recordings_dir")), "Audio files (*.mp3 *.wav)"
        )
        if chosen:
            self.edit_requested.emit(Path(chosen))

    def _toggle_recording(self) -> None:
        if self.is_recording:
            self.stop_recording()
        else:
            self.start_recording()

    def _get_input_settings(self, device: str | None) -> tuple[int, int]:
        if device is not None and len(inspect.signature(self._input_settings).parameters) > 0:
            return self._input_settings(device)
        return self._input_settings()

    def start_recording(self) -> None:
        temp_dir = self.project.resolve("temp_dir")
        temp_dir.mkdir(parents=True, exist_ok=True)
        device = self.device_combo.currentData()
        try:
            samplerate, input_channels = self._get_input_settings(device)
            options = {}
            if self._open_stream:
                options["open_stream"] = self._open_stream
            if device is not None:
                options["device"] = device
            self.recorder = Recorder(
                temp_dir / recording_filename(datetime.now()),
                mono=self.project.config.get("recording_channels") == "mono",
                samplerate=samplerate,
                input_channels=input_channels,
                **options,
            )
            self.recorder.start()
        except Exception as exc:
            self.recorder = None
            self.status_label.setText(f"Could not start recording: {exc}")
            return
        self._set_recording_ui(True)
        self._update_busy()
        self.status_label.setText(f"Recording to {self.recorder.path.name}")
        self.recording_started.emit()
        self._refresh_from(self.recorder)
        self._timer.start()

    def stop_recording(self) -> None:
        recorder, self.recorder = self.recorder, None
        self._timer.stop()
        self._stop_deadline = None
        self.keep_recording_button.setVisible(False)
        if self._schedule is None:
            self.schedule_label.clear()
        path = recorder.stop()
        self._refresh_from(recorder)
        self._set_recording_ui(False)
        self.finish_files([path], edit_when_done=True)

    def abort_recording(self) -> None:
        """Stop without exporting. The raw file stays in the temp folder for recovery."""
        if self.recorder is not None:
            self._timer.stop()
            self.recorder.stop()
            self.recorder = None
            self._stop_deadline = None
            self.keep_recording_button.setVisible(False)
            self.schedule_label.clear()
            self._set_recording_ui(False)
            self._update_busy()

    def finish_files(self, files: list[Path], *, edit_when_done: bool = False) -> None:
        """Save raw recordings as services. With edit_when_done the saved recording is opened for editing."""
        self._edit_when_done = edit_when_done
        self.record_button.setEnabled(False)
        self._exporting = True
        self._update_busy()
        self.status_label.setText("Saving the recording and exporting the mp3...")
        config = self.project.config
        self._worker = FinishWorker(files, self.project.resolve("recordings_dir"), config.get("mp3_bitrate_kbps"))
        self._worker.finished_service.connect(self._service_finished)
        self._worker.failed.connect(self._finish_failed)
        self._worker.finished.connect(self._worker_done)
        self._worker.start()

    def _worker_done(self) -> None:
        self.record_button.setEnabled(True)
        self._exporting = False
        self._update_busy()

    def _update_busy(self) -> None:
        busy = self.is_recording or self._exporting or self._schedule is not None
        if busy != self._busy:
            self._busy = busy
            self.busy_changed.emit(busy)

    def _schedule_button_toggled(self, checked: bool) -> None:
        if checked:
            if self._schedule is None:
                self.schedule_panel.prepare()
        else:
            self._disarm_schedule()
        self.schedule_panel.setVisible(checked)

    def _arm_schedule(self, schedule: Schedule) -> None:
        self._schedule = schedule
        self.schedule_panel.set_armed(True)
        self._schedule_timer.start()
        self._update_busy()
        self._schedule_tick()

    def _clear_schedule(self) -> None:
        self._schedule = None
        self._schedule_timer.stop()
        self.schedule_panel.set_armed(False)
        if self._stop_deadline is None:
            self.schedule_label.clear()

    def _disarm_schedule(self) -> None:
        self._clear_schedule()
        self._update_busy()

    def _schedule_tick(self) -> None:
        schedule = self._schedule
        if schedule is None:
            return
        now = self._now()
        if now < schedule.start:
            self.schedule_label.setText(
                f"Recording starts in {format_elapsed((schedule.start - now).total_seconds())} "
                f"(at {schedule.start:%Y-%m-%d %H:%M})"
            )
            return
        if self._exporting:
            self.schedule_label.setText("Waiting for the previous recording to finish exporting...")
            return
        # Clear the schedule without announcing "not busy", so the project stays locked
        # between the schedule ending and the recording starting.
        self._clear_schedule()
        self.schedule_button.blockSignals(True)
        self.schedule_button.setChecked(False)
        self.schedule_button.blockSignals(False)
        self.schedule_panel.setVisible(False)
        if self.is_recording:
            self.status_label.setText("The scheduled start was skipped because a recording was already running.")
            return
        self.start_recording()
        if self.is_recording:
            self._stop_deadline = schedule.stop_deadline(now)
            self.keep_recording_button.setVisible(self._stop_deadline is not None)
            self._show_stop_countdown()
        else:
            self._update_busy()

    def _cancel_auto_stop(self) -> None:
        """Let the recording run past its automatic stop time; it then ends only when the user stops it."""
        self._stop_deadline = None
        self.keep_recording_button.setVisible(False)
        self.schedule_label.setText("Automatic stop cancelled. The recording continues until you click Stop.")

    def _show_stop_countdown(self) -> None:
        if self._stop_deadline is None:
            return
        remaining = (self._stop_deadline - self._now()).total_seconds()
        self.schedule_label.setText(
            f"Recording stops automatically in {format_elapsed(max(remaining, 0))} "
            f"(at {self._stop_deadline:%Y-%m-%d %H:%M})"
        )

    def _service_finished(self, service_dir: Path) -> None:
        self.status_label.setText(f"Saved {service_dir.name} in {service_dir.parent}")
        self.service_saved.emit(service_dir)
        if self._edit_when_done:
            self.edit_requested.emit(service_dir / SOURCE_FILENAME)

    def _finish_failed(self, message: str) -> None:
        self.status_label.setText(f"Export failed, the recording was kept. {message}")

    def _toggle_pause(self) -> None:
        recorder = self.recorder
        if recorder.paused:
            recorder.resume()
            self.pause_button.setText("Pause")
            self.status_label.setText(f"Recording to {recorder.path.name}")
        else:
            recorder.pause()
            self.pause_button.setText("Resume")
            self.status_label.setText("Paused")

    def _set_recording_ui(self, recording: bool) -> None:
        self.record_button.setText("Stop" if recording else "Record")
        self.record_button.setToolTip("Stop and save the recording." if recording else "Start a new recording of the whole service.")
        self.pause_button.setEnabled(recording)
        self.open_button.setEnabled(not recording)
        self.edit_button.setEnabled(self._last_edited is not None and not recording)
        self.pause_button.setText("Pause")
        self.device_combo.setEnabled(not recording)
        self.device_revert.setEnabled(not recording and not self.project.config.is_default("input_device"))
        self.channels_combo.setEnabled(not recording)
        self.channels_revert.setEnabled(not recording and not self.project.config.is_default("recording_channels"))

    def _refresh(self) -> None:
        recorder = self.recorder
        if recorder is None:
            return
        self._refresh_from(recorder)
        if self._stop_deadline is not None:
            if self._now() >= self._stop_deadline:
                self.stop_recording()
                return
            self._show_stop_countdown()
        if recorder.error is not None:
            error = recorder.error
            self.stop_recording()
            QMessageBox.warning(self, "Recording problem", f"Recording stopped because of an error: {error}")

    def _refresh_from(self, recorder: Recorder) -> None:
        self.elapsed_label.setText(format_elapsed(recorder.elapsed_seconds))
        self.live_audio.emit(recorder.peaks(), recorder.elapsed_seconds, recorder.samplerate / BLOCKSIZE)

    def wait_for_export(self) -> None:
        if self._worker is not None:
            self._worker.wait()
