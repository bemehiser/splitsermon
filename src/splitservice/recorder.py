"""Records audio from the input device straight to a WAV file."""

import array
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from splitservice.wav import WavWriter

BLOCKSIZE = 1024  # frames per audio callback; also the frames covered by one waveform peak
RECORDING_PREFIX = "recording_"
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"  # ISO 8601 basic, in UTC
STAMP_PATTERN = r"\d{8}T\d{6}Z"


def format_stamp(when: datetime) -> str:
    """The UTC stamp used in file and folder names. A naive datetime is taken as local time."""
    return when.astimezone(timezone.utc).strftime(STAMP_FORMAT)


def parse_stamp(text: str) -> datetime:
    """The local (naive) time a stamp stands for."""
    return datetime.strptime(text, STAMP_FORMAT).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def recording_filename(when: datetime) -> str:
    return f"{RECORDING_PREFIX}{format_stamp(when)}.wav"


@dataclass(frozen=True)
class InputDevice:
    index: int
    name: str
    max_input_channels: int
    default_samplerate: int


def list_input_devices() -> list[InputDevice]:
    """Return available audio input devices."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
    except Exception:
        return []
    return [
        InputDevice(
            index=int(info["index"]),
            name=str(info["name"]),
            max_input_channels=int(info["max_input_channels"]),
            default_samplerate=int(info["default_samplerate"]),
        )
        for info in devices
        if int(info["max_input_channels"]) > 0
    ]


def default_input_settings(device: int | str | None = None) -> tuple[int, int]:
    """Return (samplerate, input_channels) of the given input device, or the default."""
    import sounddevice as sd

    info = sd.query_devices(device, kind="input")
    return int(info["default_samplerate"]), min(2, int(info["max_input_channels"]))


def _open_sounddevice_stream(**kwargs):
    import sounddevice as sd

    return sd.InputStream(**kwargs)


class Recorder:
    """Streams input audio to disk on a writer thread.

    With mono=True the channels are averaged into one. Pausing keeps the input
    stream open and drops the audio until resumed.
    """

    def __init__(
        self,
        path: Path,
        *,
        mono: bool,
        samplerate: int,
        input_channels: int,
        device: int | str | None = None,
        open_stream: Callable = _open_sounddevice_stream,
    ) -> None:
        self.path = Path(path)
        self.samplerate = samplerate
        self.input_channels = input_channels
        self.channels = 1 if mono or input_channels == 1 else 2
        self.error: Exception | None = None
        self.paused = False
        self._queue: queue.Queue[np.ndarray | None] = queue.Queue()
        self._peaks = array.array("h")  # min, max pairs, one per audio block
        self._peaks_lock = threading.Lock()
        self._writer = WavWriter(self.path, samplerate, self.channels)
        self._thread = threading.Thread(target=self._write_loop, daemon=True)
        stream_options = {
            "samplerate": samplerate,
            "channels": input_channels,
            "dtype": "int16",
            "blocksize": BLOCKSIZE,
            "callback": self._on_audio,
        }
        if device is not None:
            stream_options["device"] = device
        self._stream = open_stream(**stream_options)

    def start(self) -> None:
        self._thread.start()
        self._stream.start()

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def stop(self) -> Path:
        self._stream.stop()
        self._stream.close()
        self._queue.put(None)
        self._thread.join()
        self._writer.close()
        return self.path

    @property
    def elapsed_seconds(self) -> float:
        return self._writer.frames / self.samplerate

    def peaks(self) -> np.ndarray:
        """Return (blocks, 2) int16 array of min/max sample values for the waveform."""
        with self._peaks_lock:
            return np.array(self._peaks, dtype=np.int16).reshape(-1, 2)

    def _on_audio(self, indata: np.ndarray, frames: int, time, status) -> None:
        if not self.paused:
            self._queue.put(indata.copy())

    def _write_loop(self) -> None:
        while (block := self._queue.get()) is not None:
            if self.error is not None:
                continue
            try:
                if self.channels == 1 and block.shape[1] > 1:
                    block = block.astype(np.int32).mean(axis=1, keepdims=True).astype(np.int16)
                self._writer.write(block)
                with self._peaks_lock:
                    self._peaks.extend((int(block.min()), int(block.max())))
            except Exception as exc:  # e.g. disk full; reported to the UI by polling
                self.error = exc
