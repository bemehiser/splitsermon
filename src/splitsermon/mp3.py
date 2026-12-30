"""Exports audio files to mp3 with the bundled ffmpeg."""

import os
import subprocess
from pathlib import Path


def export_mp3(source: Path, destination: Path, bitrate_kbps: int) -> None:
    """Encode a mono mp3 averaging bitrate_kbps (ABR)."""
    import imageio_ffmpeg

    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-y", "-loglevel", "error",
        "-i", str(source),
        "-ac", "1",
        "-c:a", "libmp3lame", "-abr", "1", "-b:a", f"{bitrate_kbps}k",
        str(destination),
    ]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    result = subprocess.run(command, capture_output=True, text=True, creationflags=flags)
    if result.returncode != 0:
        raise RuntimeError(f"mp3 export failed: {result.stderr.strip()}")
