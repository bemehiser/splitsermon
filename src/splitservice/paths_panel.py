"""Permanent right-hand panel showing the project and the paths it uses."""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from splitservice.project import Project
from splitservice.widgets import make_revert_button

CONFIG_TOOLTIP = (
    "The configuration is stored at this path. "
    "Copy this file to another system to use the same settings there."
)


class PathField(QWidget):
    """A read-only path with an optional browse button and a revert button."""

    browse_clicked = Signal()
    revert_clicked = Signal()

    def __init__(self, label: str, tooltip: str, *, browse: bool, revert: bool) -> None:
        super().__init__()
        self.edit = QLineEdit()
        self.edit.setReadOnly(True)
        self.edit.setToolTip(tooltip)
        self.browse_button: QPushButton | None = None
        self.revert_button: QToolButton | None = None

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.edit)
        if browse:
            self.browse_button = QPushButton("Browse...")
            self.browse_button.setToolTip(f"Choose a different folder. {tooltip}")
            self.browse_button.clicked.connect(self.browse_clicked)
            row.addWidget(self.browse_button)
        if revert:
            self.revert_button = make_revert_button()
            self.revert_button.clicked.connect(self.revert_clicked)
            row.addWidget(self.revert_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(label))
        layout.addLayout(row)

    def set_value(self, text: str, *, is_default: bool = True) -> None:
        self.edit.setText(text)
        self.edit.setCursorPosition(0)
        if self.revert_button is not None:
            self.revert_button.setEnabled(not is_default)


class PathsPanel(QWidget):
    project_requested = Signal(Path)

    def __init__(self, project: Project) -> None:
        super().__init__()
        self.project = project
        self.setMinimumWidth(320)

        self.project_field = PathField(
            "Project folder",
            "All files for this project are stored under this folder.",
            browse=True,
            revert=False,
        )
        self.project_field.browse_button.setText("Open...")
        self.project_field.browse_button.setToolTip(
            "Open another project folder. Each project folder has its own configuration."
        )
        self.config_field = PathField("Configuration", CONFIG_TOOLTIP, browse=False, revert=False)
        self.recordings_field = PathField(
            "Recordings folder", "Full-service recordings are saved here.", browse=True, revert=True
        )
        self.exports_field = PathField(
            "Exports folder", "Edited tracks are exported here.", browse=True, revert=True
        )
        self.temp_field = PathField(
            "Temporary recordings folder",
            "Recordings are written here while recording, so they can be recovered after a crash.",
            browse=True,
            revert=True,
        )

        self.project_field.browse_clicked.connect(self._open_project)
        for field, key in (
            (self.recordings_field, "recordings_dir"),
            (self.exports_field, "exports_dir"),
            (self.temp_field, "temp_dir"),
        ):
            field.browse_clicked.connect(lambda key=key: self._browse(key))
            field.revert_clicked.connect(lambda key=key: self._revert(key))

        layout = QVBoxLayout(self)
        for field in (
            self.project_field,
            self.config_field,
            self.recordings_field,
            self.exports_field,
            self.temp_field,
        ):
            layout.addWidget(field)
        layout.addStretch()

        self.set_project(project)

    def set_project(self, project: Project) -> None:
        self.project = project
        self.refresh()

    def refresh(self) -> None:
        config = self.project.config
        self.project_field.set_value(str(self.project.root))
        self.config_field.set_value(str(config.path))
        self.recordings_field.set_value(
            str(self.project.resolve("recordings_dir")), is_default=config.is_default("recordings_dir")
        )
        self.exports_field.set_value(
            str(self.project.resolve("exports_dir")), is_default=config.is_default("exports_dir")
        )
        self.temp_field.set_value(
            str(self.project.resolve("temp_dir")), is_default=config.is_default("temp_dir")
        )

    def _open_project(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Open project folder", str(self.project.root))
        if chosen:
            self.project_requested.emit(Path(chosen))

    def _browse(self, key: str) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose folder", str(self.project.resolve(key)))
        if chosen:
            self.project.set_dir(key, Path(chosen))
            self.refresh()

    def _revert(self, key: str) -> None:
        self.project.config.reset(key)
        self.refresh()
