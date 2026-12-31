import sys
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPropertyAnimation, QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QSplashScreen,
    QVBoxLayout,
    QWidget,
)

from splitservice.editor_view import EditorView
from splitservice.edits import clean_up_exported
from splitservice.icon import app_icon, splash_pixmap
from splitservice.paths_panel import PathsPanel
from splitservice.project import Project
from splitservice.recording_view import RecordingView
from splitservice.recordings import find_unfinished
from splitservice.recovery_dialog import DELETE, RECOVER, RecoveryDialog
from splitservice.user_settings import load_last_project, save_last_project

APP_NAME = "SplitService"
DESKTOP_FILE_NAME = "splitservice"  # matches platforms/linux/splitservice.desktop
SPLASH_MS = 1000  # the splash screen stays at least this long
RECORDING = "recording"
EDITING = "editing"
UNLIMITED_HEIGHT = 16777215  # QWIDGETSIZE_MAX


class MainWindow(QMainWindow):
    def __init__(
        self, project: Project, user_dir: Path, *, player_factory=None, animation_ms: int = 250, **recording_options
    ) -> None:
        super().__init__()
        self.user_dir = user_dir
        self.animation_ms = animation_ms  # 0 switches modes immediately
        self.mode = RECORDING
        self._transition: tuple[QParallelAnimationGroup, QWidget, QWidget] | None = None
        self.resize(1100, 700)

        self.recording_view = RecordingView(project, **recording_options)
        self.editor_view = EditorView(
            **({"player_factory": player_factory} if player_factory else {}),
            config=project.config,
            exports_dir=lambda: self.project.resolve("exports_dir"),
        )
        self.editor_view.controls.setVisible(False)  # the timeline is shared; its controls show only when editing
        self.editor_view.top_bar.setVisible(False)
        self.editor_view.keys_box.setVisible(False)
        self.editor_view.save_exit_button.setVisible(False)
        self.paths_panel = PathsPanel(project)
        self.paths_panel.project_requested.connect(self.open_project)
        # The project must not change while recording or exporting.
        self.recording_view.busy_changed.connect(lambda busy: self.paths_panel.setEnabled(not busy))
        self.recording_view.edit_requested.connect(self.edit_file)
        self.recording_view.recording_started.connect(self._recording_started)
        self.recording_view.live_audio.connect(self.editor_view.timeline.set_live)
        self.editor_view.back_requested.connect(self.show_recording)
        self.editor_view.exit_requested.connect(self.close)

        left = QVBoxLayout()
        left.addWidget(self.recording_view)
        left.addWidget(self.editor_view, stretch=1)
        central = QWidget()
        columns = QHBoxLayout()
        columns.addLayout(left, stretch=1)
        right = QVBoxLayout()
        right.addWidget(self.paths_panel)
        right.addWidget(self.editor_view.keys_box)
        right.addStretch()
        columns.addLayout(right)
        bottom_row = QHBoxLayout()  # the save and exit button sits in the window's bottom right corner
        bottom_row.addStretch()
        bottom_row.addWidget(self.editor_view.save_exit_button)
        layout = QVBoxLayout(central)
        layout.addLayout(columns, stretch=1)
        layout.addLayout(bottom_row)
        self.setCentralWidget(central)

        self._show_project(project)

    def edit_file(self, path: Path) -> None:
        self.editor_view.load(path)
        self.recording_view.set_last_edited(path)
        self._set_mode(EDITING)

    def show_recording(self) -> None:
        """Leave the editor. Edits are saved as they are made."""
        self.editor_view.unload()
        self._set_mode(RECORDING)

    def _recording_started(self) -> None:
        if self.mode == EDITING:  # a scheduled recording began while editing
            self.show_recording()

    def _set_mode(self, mode: str) -> None:
        """Swap the recording controls and the editing controls around the shared timeline."""
        self._finish_transition()
        if mode == self.mode:
            return
        self.mode = mode
        self.editor_view.top_bar.setVisible(mode == EDITING)
        self.editor_view.keys_box.setVisible(mode == EDITING)
        self.editor_view.save_exit_button.setVisible(mode == EDITING)
        hiding, showing = self.recording_view, self.editor_view.controls
        if mode == RECORDING:
            hiding, showing = showing, hiding
        if self.animation_ms <= 0:
            hiding.setVisible(False)
            showing.setVisible(True)
            return
        target = showing.sizeHint().height()
        start = hiding.height()
        showing.setMaximumHeight(0)
        showing.setVisible(True)
        group = QParallelAnimationGroup(self)
        for widget, begin, end in ((hiding, start, 0), (showing, 0, target)):
            animation = QPropertyAnimation(widget, b"maximumHeight", group)
            animation.setDuration(self.animation_ms)
            animation.setStartValue(begin)
            animation.setEndValue(end)
            animation.setEasingCurve(QEasingCurve.InOutCubic)
            group.addAnimation(animation)
        self._transition = (group, hiding, showing)
        group.finished.connect(self._finish_transition)
        group.start()

    def _finish_transition(self) -> None:
        if self._transition is None:
            return
        group, hiding, showing = self._transition
        self._transition = None
        group.stop()
        group.deleteLater()
        hiding.setVisible(False)
        hiding.setMaximumHeight(UNLIMITED_HEIGHT)
        showing.setVisible(True)
        showing.setMaximumHeight(UNLIMITED_HEIGHT)

    def open_project(self, root: Path) -> None:
        self.show_recording()
        self.recording_view.set_last_edited(None)  # it belongs to the project being left
        self._clean_up_temporary_files()
        self._show_project(Project(root))
        self.editor_view.config = self.project.config
        self.paths_panel.set_project(self.project)
        self.recording_view.set_project(self.project)
        self.check_for_unfinished_recordings()

    def check_for_unfinished_recordings(self) -> None:
        """Offer to recover recordings left in the temp folder, e.g. after a crash."""
        files = find_unfinished(self.project.resolve("temp_dir"))
        if not files:
            return
        dialog = RecoveryDialog(files, self)
        if not dialog.exec():
            return
        chosen = dialog.selected_files()
        if dialog.action == RECOVER:
            self.recording_view.finish_files(chosen)
        elif dialog.action == DELETE:
            for path in chosen:
                path.unlink()

    def closeEvent(self, event) -> None:
        if self.recording_view.is_recording:
            answer = QMessageBox.question(
                self,
                "Recording in progress",
                "A recording is in progress. Stop it and quit?\n\n"
                "The recording is kept and can be recovered the next time the application starts.",
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.recording_view.abort_recording()
        self.recording_view.wait_for_export()
        self.editor_view.unload()
        self._clean_up_temporary_files()
        super().closeEvent(event)

    def _clean_up_temporary_files(self) -> None:
        """When a project is closed, the exported services no longer need their full recording or edits."""
        clean_up_exported(self.project.resolve("recordings_dir"))

    def _show_project(self, project: Project) -> None:
        self.project = project
        save_last_project(self.user_dir, project.root)
        self.setWindowTitle(f"{APP_NAME} - {project.name}")


def default_project_root() -> Path:
    return Path.home() / APP_NAME


def start(project: Project, user_dir: Path, *, splash_ms: int = SPLASH_MS) -> MainWindow:
    """Show the splash screen while the window is made, then the window."""
    began = time.monotonic()
    splash = QSplashScreen(splash_pixmap(), Qt.WindowStaysOnTopHint)
    splash.setAttribute(Qt.WA_TranslucentBackground)
    splash.show()
    QApplication.processEvents()
    window = MainWindow(project, user_dir)

    def show_window() -> None:
        window.show()
        splash.finish(window)
        window.check_for_unfinished_recordings()

    QTimer.singleShot(max(0, splash_ms - round((time.monotonic() - began) * 1000)), show_window)
    return window


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(DESKTOP_FILE_NAME)
    app.setWindowIcon(app_icon())
    user_dir = Path(QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation))
    window = start(Project(load_last_project(user_dir) or default_project_root()), user_dir)
    code = app.exec()
    del window  # kept until here so the window is not garbage collected while the application runs
    return code
