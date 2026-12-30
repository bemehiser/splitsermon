"""Audio playback for the editor, using Qt Multimedia (streams from the file and seeks quickly)."""

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal


class QtPlayer(QObject):
    playing_changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        self._pending_seek: float | None = None  # a seek made while stopped, applied when playing starts

        self._player = QMediaPlayer()
        self._output = QAudioOutput()
        self._player.setAudioOutput(self._output)
        self._player.playbackStateChanged.connect(lambda _state: self.playing_changed.emit(self.is_playing))

    def load(self, path: Path) -> None:
        self._pending_seek = None
        self._player.setSource(QUrl.fromLocalFile(str(path)))

    def unload(self) -> None:
        self._pending_seek = None
        self._player.stop()
        self._player.setSource(QUrl())

    def play(self) -> None:
        self._player.play()
        if self._pending_seek is not None:
            self._player.setPosition(int(self._pending_seek * 1000))
            self._pending_seek = None

    def pause(self) -> None:
        self._player.pause()

    def seek(self, seconds: float) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        self._player.setPosition(int(seconds * 1000))
        stopped = self._player.playbackState() == QMediaPlayer.StoppedState
        self._pending_seek = seconds if stopped else None

    @property
    def position(self) -> float:
        if self._pending_seek is not None:
            return self._pending_seek
        return self._player.position() / 1000

    @property
    def is_playing(self) -> bool:
        from PySide6.QtMultimedia import QMediaPlayer

        return self._player.playbackState() == QMediaPlayer.PlayingState
