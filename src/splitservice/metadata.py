"""Track metadata: the defaults, and the values after the user's changes."""

import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from splitservice.edits import EditSession
from splitservice.recorder import STAMP_PATTERN, format_stamp, parse_stamp

FIELDS = ("title", "artist", "album", "year", "comment")
TRACK_FIELDS = ("title", "artist", "year", "comment")  # the album is the same for every track
_SERVICE_FOLDER = re.compile(rf"^service_({STAMP_PATTERN})$")


def service_datetime(audio: Path) -> datetime:
    """When the service was recorded: from its service folder's name, else the file's modified time."""
    match = _SERVICE_FOLDER.match(Path(audio).parent.name)
    if match:
        return parse_stamp(match.group(1))
    return datetime.fromtimestamp(Path(audio).stat().st_mtime)


def default_metadata(index: int, when: datetime, titles: list[str]) -> dict[str, str]:
    """The metadata a track gets before the user changes anything. index counts from 0."""
    name = titles[index] if index < len(titles) else f"track_{index + 1}"
    return {
        "title": f"{name}_{when:%Y_%m_%d}",
        "artist": "",
        "album": f"service_{format_stamp(when)}",
        "year": f"{when.year}",
        "comment": "",
    }


def effective_metadata(session: EditSession, index: int, defaults: Mapping[str, str]) -> dict[str, str]:
    """The metadata to export for a track: the defaults with the user's changes applied."""
    changes = {name: value for name, value in session.tracks[index].metadata.items() if name in FIELDS}
    values = {**defaults, **changes}
    if session.album is not None:
        values["album"] = session.album
    return values
