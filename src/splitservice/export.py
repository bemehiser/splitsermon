"""Exporting the tracks of an edit list as tagged mp3 files."""

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from splitservice.edits import Track
from splitservice.mp3 import export_mp3


def safe_name(text: str) -> str:
    """Make text usable as a file or folder name on every platform."""
    return re.sub(r"[^\w.-]+", "_", text).strip("._") or "track"


def export_tracks(
    source: Path,
    tracks: Sequence[Track],
    metadata: Sequence[Mapping[str, str]],
    folder: Path,
    bitrate_kbps: int,
) -> list[Path]:
    """Write every track to the folder as 01_<title>.mp3, 02_<title>.mp3 and so on."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for number, (track, values) in enumerate(zip(tracks, metadata), start=1):
        path = folder / f"{number:02d}_{safe_name(values['title'])}.mp3"
        tags = {("date" if name == "year" else name): value for name, value in values.items()}  # ffmpeg's name for the year
        export_mp3(
            source, path, bitrate_kbps,
            segments=track.segments(),
            tags={**tags, "track": f"{number}/{len(tracks)}"},
        )
        paths.append(path)
    return paths
