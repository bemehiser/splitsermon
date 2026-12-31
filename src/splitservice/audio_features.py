"""Speech, music and energy over time, for telling the songs from the talking.

The recording is decoded to 16 kHz mono and classified with YAMNet (Google's audio event model, run
with onnxruntime). YAMNet gives, every 0.48 s, the probability of 521 sounds. Only a few matter here:
speech, and singing or any kind of music.
"""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import numpy as np

from splitservice.models import YAMNET, load_session

SAMPLERATE = 16000
FRAME_SECONDS = 0.48  # one YAMNet score every 0.48 s, each looking at 0.96 s of audio
FRAME_SAMPLES = int(FRAME_SECONDS * SAMPLERATE)
ENERGY_SECONDS = 0.05  # resolution of the loudness curve used to place cuts in pauses
ENERGY_SAMPLES = int(ENERGY_SECONDS * SAMPLERATE)
_SPEECH = 0
_MUSIC_CLASSES = [24, 25, *range(132, 277)]  # singing, choir, music, instruments and music genres
_CHUNK_FRAMES = 625  # five minutes per model run, so progress can be reported
_READ_BYTES = 1 << 22

Progress = Callable[[float, str], None]


def _ignore(fraction: float, message: str) -> None:
    pass


def decode(path: Path, progress: Progress = _ignore, *, start: float = 0.0, length: float | None = None) -> np.ndarray:
    """The file (or length seconds of it from start) as 16 kHz mono int16 samples (about 115 MB per hour)."""
    import imageio_ffmpeg

    window = ["-ss", f"{start:.3f}"] if start else []
    window += ["-t", f"{length:.3f}"] if length is not None else []
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", *window,
        "-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLERATE), "-f", "s16le", "-",
    ]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
    parts: list[bytes] = []
    leftover = b""
    while data := process.stdout.read(_READ_BYTES):
        data = leftover + data
        usable = len(data) // 2 * 2
        leftover = data[usable:]
        parts.append(data[:usable])
    error = process.stderr.read().decode(errors="replace").strip()
    if process.wait() != 0:
        raise RuntimeError(f"could not read {Path(path).name}: {error}")
    return np.frombuffer(b"".join(parts), dtype="<i2")


def classify(samples: np.ndarray, progress: Progress = _ignore) -> tuple[np.ndarray, np.ndarray]:
    """(speech, music) probability per frame; frame i covers i * 0.48 s up to 0.96 s later."""
    session = load_session(YAMNET)
    audio = samples.astype(np.float32) / 32768.0
    total = max(1, (len(audio) - 2 * FRAME_SAMPLES) // FRAME_SAMPLES + 1)
    speech = np.zeros(total, dtype=np.float32)
    music = np.zeros(total, dtype=np.float32)
    for first in range(0, total, _CHUNK_FRAMES):
        count = min(_CHUNK_FRAMES, total - first)
        chunk = audio[first * FRAME_SAMPLES:(first + count + 1) * FRAME_SAMPLES]
        if len(chunk) < 2 * FRAME_SAMPLES:  # shorter than one patch: pad with silence
            chunk = np.pad(chunk, (0, 2 * FRAME_SAMPLES - len(chunk)))
        scores = session.run(None, {"waveform": chunk})[0][:count]
        speech[first:first + len(scores)] = scores[:, _SPEECH]
        music[first:first + len(scores)] = scores[:, _MUSIC_CLASSES].max(axis=1)
        progress(min(1.0, (first + count) / total), "Finding the songs and the talking...")
    return speech, music


def energy(samples: np.ndarray) -> np.ndarray:
    """Root mean square loudness per 50 ms."""
    blocks = len(samples) // ENERGY_SAMPLES
    shaped = samples[:blocks * ENERGY_SAMPLES].astype(np.float32).reshape(blocks, ENERGY_SAMPLES)
    return np.sqrt((shaped ** 2).mean(axis=1))


def find_pause(loudness: np.ndarray, seconds: float, radius: float = 2.0) -> tuple[float, float] | None:
    """The quiet gap nearest to a time: (when the voice before stops, when the next sound starts).

    A block is quiet when it is well below the typical loudness around it. Gaps shorter than 0.15 s
    are breaths between words, not a change of speaker.
    """
    centre = int(seconds / ENERGY_SECONDS)
    reach = int(radius / ENERGY_SECONDS)
    around = loudness[max(0, centre - reach - 60):centre + reach + 60]
    if len(around) == 0:
        return None
    quiet = loudness[max(0, centre - reach):centre + reach + 1] < 0.25 * max(float(np.median(around)), 1.0)
    best: tuple[float, int, int] | None = None
    first = max(0, centre - reach)
    index = 0
    while index < len(quiet):
        if quiet[index]:
            end = index
            while end < len(quiet) and quiet[end]:
                end += 1
            if end - index >= 3:
                distance = abs((first + (index + end) / 2) - centre)
                if best is None or distance < best[0]:
                    best = (distance, first + index, first + end)
            index = end
        else:
            index += 1
    if best is None:
        return None
    return best[1] * ENERGY_SECONDS, best[2] * ENERGY_SECONDS
