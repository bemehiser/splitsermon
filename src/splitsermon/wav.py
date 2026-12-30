"""Crash-safe streaming WAV writer (16-bit PCM).

The header is rewritten with the real sizes about once per second of audio, so a
file left behind by a crash is playable up to that point. repair_wav_header()
fixes the sizes from the actual file length for files that were never closed.
"""

import struct
from pathlib import Path

import numpy as np

HEADER_SIZE = 44
BYTES_PER_SAMPLE = 2


def _header(samplerate: int, channels: int, data_bytes: int) -> bytes:
    block_align = channels * BYTES_PER_SAMPLE
    return (
        b"RIFF"
        + struct.pack("<I", 36 + data_bytes)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, channels, samplerate, samplerate * block_align, block_align, 16)
        + b"data"
        + struct.pack("<I", data_bytes)
    )


class WavWriter:
    def __init__(self, path: Path, samplerate: int, channels: int) -> None:
        self.path = Path(path)
        self.samplerate = samplerate
        self.channels = channels
        self.frames = 0
        self._frames_at_last_header = 0
        self._file = open(self.path, "wb")
        self._file.write(_header(samplerate, channels, 0))
        self._file.flush()

    def write(self, data: np.ndarray) -> None:
        """Append int16 samples shaped (frames, channels)."""
        self._file.write(np.ascontiguousarray(data, dtype="<i2").tobytes())
        self.frames += len(data)
        if self.frames - self._frames_at_last_header >= self.samplerate:
            self.update_header()

    def update_header(self) -> None:
        data_bytes = self.frames * self.channels * BYTES_PER_SAMPLE
        end = self._file.tell()
        self._file.seek(0)
        self._file.write(_header(self.samplerate, self.channels, data_bytes))
        self._file.seek(end)
        self._file.flush()
        self._frames_at_last_header = self.frames

    def close(self) -> None:
        if not self._file.closed:
            self.update_header()
            self._file.close()


def repair_wav_header(path: Path) -> None:
    """Rewrite the sizes in the header from the real file length."""
    path = Path(path)
    with open(path, "r+b") as f:
        header = f.read(HEADER_SIZE)
        channels, samplerate = struct.unpack("<HI", header[22:28])
        frame_bytes = channels * BYTES_PER_SAMPLE
        data_bytes = (path.stat().st_size - HEADER_SIZE) // frame_bytes * frame_bytes
        f.seek(0)
        f.write(_header(samplerate, channels, data_bytes))
        f.truncate(HEADER_SIZE + data_bytes)
