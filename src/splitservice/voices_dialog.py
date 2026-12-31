"""The Manage voices dialog: lists the saved voices, and renames or deletes them."""

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from splitservice.voices import VoiceDatabase, VoiceError


class VoicesDialog(QDialog):
    def __init__(self, database: VoiceDatabase, parent=None) -> None:
        super().__init__(parent)
        self.database = database
        self.setWindowTitle("Manage voices")
        self.resize(420, 320)
        note = QLabel(
            "Saved voices are used to fill in the Artist of a track. They stay on this computer, "
            "in this project's folder."
        )
        note.setWordWrap(True)
        self.voice_list = QListWidget()
        self.rename_button = QPushButton("Rename")
        self.delete_button = QPushButton("Delete")
        close_button = QPushButton("Close")
        buttons = QHBoxLayout()
        buttons.addWidget(self.rename_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch()
        buttons.addWidget(close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addWidget(self.voice_list, stretch=1)
        layout.addLayout(buttons)
        self.rename_button.clicked.connect(self._rename)
        self.delete_button.clicked.connect(self._delete)
        close_button.clicked.connect(self.accept)
        self.voice_list.currentRowChanged.connect(self._update_buttons)
        self._refresh()

    def _refresh(self) -> None:
        self._speakers = self.database.speakers()
        self.voice_list.clear()
        for speaker in self._speakers:
            text = f"{speaker.name}   ({speaker.stamps} sample{'s' if speaker.stamps != 1 else ''})"
            if speaker.outdated:
                text += f", {speaker.outdated} from an older version that cannot be used"
            self.voice_list.addItem(text)
        self._update_buttons()

    def _update_buttons(self) -> None:
        chosen = self.voice_list.currentRow() >= 0
        self.rename_button.setEnabled(chosen)
        self.delete_button.setEnabled(chosen)

    def _rename(self) -> None:
        speaker = self._speakers[self.voice_list.currentRow()]
        name, accepted = QInputDialog.getText(self, "Rename voice", "Name:", text=speaker.name)
        if not accepted:
            return
        try:
            self.database.rename(speaker.id, name)
        except VoiceError as error:
            QMessageBox.warning(self, "Manage voices", str(error))
        self._refresh()

    def _delete(self) -> None:
        speaker = self._speakers[self.voice_list.currentRow()]
        answer = QMessageBox.question(
            self, "Delete voice", f"Delete the saved voice of {speaker.name}? Tracks keep their Artist."
        )
        if answer == QMessageBox.Yes:
            self.database.delete(speaker.id)
            self._refresh()
