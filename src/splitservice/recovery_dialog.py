"""Asks what to do with recordings that were left in the temp folder."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

RECOVER = "recover"
DELETE = "delete"
LATER = "later"


class RecoveryDialog(QDialog):
    def __init__(self, files: list[Path], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Unfinished recordings")
        self.action = LATER

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for path in files:
            self.list.addItem(path.name)
            self.list.item(self.list.count() - 1).setData(Qt.UserRole, path)
        self.list.selectAll()

        message = QLabel(
            "These recordings were not finished, for example because the application "
            "or computer stopped during a recording. The names show when each one started."
        )
        message.setWordWrap(True)

        recover = QPushButton("Recover selected")
        recover.setToolTip("Save the selected recordings as services and export their mp3 files.")
        delete = QPushButton("Delete selected")
        later = QPushButton("Decide later")
        recover.clicked.connect(lambda: self._finish(RECOVER))
        delete.clicked.connect(lambda: self._finish(DELETE))
        later.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        for button in (recover, delete, later):
            buttons.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addWidget(message)
        layout.addWidget(self.list)
        layout.addLayout(buttons)

    def selected_files(self) -> list[Path]:
        return [item.data(Qt.UserRole) for item in self.list.selectedItems()]

    def _finish(self, action: str) -> None:
        self.action = action
        self.accept()
