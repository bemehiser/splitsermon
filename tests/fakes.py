"""Test doubles shared by the tests."""

from PySide6.QtCore import QObject, Signal


class FakeStream:
    """Stands in for the sounddevice input stream; tests call feed() to deliver audio."""

    def __init__(self, **kwargs):
        self.callback = kwargs["callback"]

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass

    def feed(self, block):
        self.callback(block, len(block), None, None)


class FakePlayer(QObject):
    """Stands in for QtPlayer; tests move time forward with advance()."""

    playing_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.loaded = None
        self.position = 0.0
        self.is_playing = False
        self.seeks = []

    def load(self, path):
        self.loaded = path
        self.position = 0.0

    def unload(self):
        self.loaded = None
        self.position = 0.0

    def play(self):
        self.is_playing = True
        self.playing_changed.emit(True)

    def pause(self):
        self.is_playing = False
        self.playing_changed.emit(False)

    def seek(self, seconds):
        self.seeks.append(seconds)
        self.position = seconds

    def advance(self, seconds):
        self.position += seconds

    def finish(self):
        """Playback reached the end of the audio."""
        self.is_playing = False
        self.playing_changed.emit(False)
