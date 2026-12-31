"""Finding and finishing recordings: temp files become service folders."""

import re
import shutil
from datetime import datetime
from pathlib import Path

from splitservice.mp3 import export_mp3
from splitservice.recorder import RECORDING_PREFIX, STAMP_PATTERN, format_stamp
from splitservice.wav import repair_wav_header

SOURCE_FILENAME = "source.wav"
FULL_SERVICE_FILENAME = "full_service.mp3"
_STAMP = re.compile(rf"^{RECORDING_PREFIX}({STAMP_PATTERN})\.wav$")


def find_unfinished(temp_dir: Path) -> list[Path]:
    """Recordings left in the temp folder, oldest first (the names sort by date)."""
    if not temp_dir.is_dir():
        return []
    return sorted(p for p in temp_dir.iterdir() if _STAMP.match(p.name))


def finish_recording(wav_path: Path, recordings_dir: Path, bitrate_kbps: int) -> Path:
    """Move a raw recording into its service folder and export the full-service mp3.

    The wav is moved before the export so the audio is safe even if encoding fails.
    Returns the service folder.
    """
    repair_wav_header(wav_path)
    match = _STAMP.match(wav_path.name)
    stamp = match.group(1) if match else format_stamp(datetime.fromtimestamp(wav_path.stat().st_mtime))
    service_dir = recordings_dir / f"service_{stamp}"
    service_dir.mkdir(parents=True, exist_ok=True)
    source = service_dir / SOURCE_FILENAME
    shutil.move(wav_path, source)
    export_mp3(source, service_dir / FULL_SERVICE_FILENAME, bitrate_kbps)
    return service_dir
