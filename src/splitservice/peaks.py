"""Waveform peaks for editing, decoded from any audio file with ffmpeg."""

import os
import subprocess
from pathlib import Path

import numpy as np

PEAK_SAMPLERATE = 8000  # the file is decoded to mono at this rate just for drawing
SAMPLES_PER_PEAK = 16  # 2 ms of audio per (min, max) pair
PEAKS_PER_SECOND = PEAK_SAMPLERATE // SAMPLES_PER_PEAK
_CHUNK_BYTES = 1 << 20


def _block_peaks(samples: np.ndarray) -> np.ndarray:
    """(min, max) per SAMPLES_PER_PEAK samples; the last block may be shorter."""
    whole = len(samples) // SAMPLES_PER_PEAK * SAMPLES_PER_PEAK
    parts = []
    if whole:
        blocks = samples[:whole].reshape(-1, SAMPLES_PER_PEAK)
        parts.append(np.stack([blocks.min(axis=1), blocks.max(axis=1)], axis=1))
    if whole < len(samples):
        tail = samples[whole:]
        parts.append(np.array([[tail.min(), tail.max()]], dtype=np.int16))
    return np.concatenate(parts) if parts else np.zeros((0, 2), dtype=np.int16)


def compute_peaks(path: Path) -> tuple[np.ndarray, float]:
    """Return ((n, 2) int16 min/max peaks, duration in seconds). Streams, so long files stay small."""
    import imageio_ffmpeg

    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error",
        "-i", str(path), "-vn", "-ac", "1", "-ar", str(PEAK_SAMPLERATE), "-f", "s16le", "-",
    ]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
    parts: list[np.ndarray] = []
    pending = np.zeros(0, dtype=np.int16)  # samples not yet forming a whole block
    leftover = b""  # a trailing odd byte from the previous read
    total_samples = 0
    while data := process.stdout.read(_CHUNK_BYTES):
        data = leftover + data
        usable = len(data) // 2 * 2
        leftover = data[usable:]
        samples = np.frombuffer(data[:usable], dtype="<i2")
        total_samples += len(samples)
        samples = np.concatenate([pending, samples])
        whole = len(samples) // SAMPLES_PER_PEAK * SAMPLES_PER_PEAK
        if whole:
            parts.append(_block_peaks(samples[:whole]))
        pending = samples[whole:]
    if len(pending):
        parts.append(_block_peaks(pending))
    error = process.stderr.read().decode(errors="replace").strip()
    if process.wait() != 0:
        raise RuntimeError(f"could not read {Path(path).name}: {error}")
    peaks = np.concatenate(parts) if parts else np.zeros((0, 2), dtype=np.int16)
    return peaks, total_samples / PEAK_SAMPLERATE
