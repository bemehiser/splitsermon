"""The edit list: tracks cut from a recording, with sections removed from inside them.

The audio file is never changed. The edit list is saved next to it (as edits.json for a
service's source.wav) every time it changes, so editing can be resumed later.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from splitsermon.recordings import SOURCE_FILENAME

EDITS_VERSION = 1
MIN_LENGTH = 0.1  # seconds; shortest track or removed section
HISTORY_LIMIT = 200


class EditError(Exception):
    """An edit that cannot be made; the message is meant for the user."""


@dataclass
class Track:
    start: float
    end: float
    removed: list[tuple[float, float]] = field(default_factory=list)  # sorted, inside start..end

    @property
    def length(self) -> float:
        """Duration of the exported track, with the removed sections taken out."""
        return self.end - self.start - sum(b - a for a, b in self.removed)

    def copy(self) -> "Track":
        return Track(self.start, self.end, list(self.removed))


def edits_path_for(audio: Path) -> Path:
    audio = Path(audio)
    if audio.name == SOURCE_FILENAME:
        return audio.with_name("edits.json")
    return audio.with_name(audio.name + ".edits.json")


def _merge(ranges: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _clip_removed(removed: list[tuple[float, float]], start: float, end: float) -> list[tuple[float, float]]:
    clipped = [(max(a, start), min(b, end)) for a, b in removed]
    return [(a, b) for a, b in clipped if b - a > 0]


class EditSession:
    def __init__(self, duration: float, path: Path | None = None) -> None:
        self.duration = duration
        self.path = Path(path) if path else None
        self.tracks: list[Track] = []
        self.pending_track_start: float | None = None
        self.pending_removal_start: float | None = None
        self._undo: list[list[Track]] = []
        self._redo: list[list[Track]] = []
        if self.path and self.path.exists():
            self._load()

    # --- queries --------------------------------------------------------
    def index_at(self, seconds: float) -> int | None:
        """Index of the track that contains this time, if any."""
        for i, track in enumerate(self.tracks):
            if track.start <= seconds <= track.end:
                return i
        return None

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    # --- creating tracks ------------------------------------------------
    def track_start(self, seconds: float) -> None:
        """Mark where a new track begins. Finish it with track_end()."""
        seconds = self._clamp(seconds)
        inside = self.index_at(seconds)
        if inside is not None:
            raise EditError(
                f"The playhead is inside track {inside + 1}. "
                "Move it to the gap before a track, or drag the edge of the track to resize it."
            )
        self.pending_track_start = seconds

    def track_end(self, seconds: float) -> int:
        """Create the track from the marked start to here. Returns the new track's index."""
        if self.pending_track_start is None:
            raise EditError("Mark the start of the track first.")
        start, end = self.pending_track_start, self._clamp(seconds)
        if end - start < MIN_LENGTH:
            raise EditError("The end of a track must be after its start.")
        for i, track in enumerate(self.tracks):
            if start < track.end and end > track.start:
                raise EditError(f"That would overlap track {i + 1}.")
        self.begin_change()
        self.tracks.append(Track(start, end))
        self.tracks.sort(key=lambda t: t.start)
        self.pending_track_start = None
        self.save()
        return self.index_at(start)

    def delete_track(self, index: int) -> None:
        self.begin_change()
        del self.tracks[index]
        self.save()

    # --- removing sections inside a track -------------------------------
    def removal_start(self, seconds: float) -> None:
        """Mark where a section to remove from a track begins. Finish it with removal_end()."""
        seconds = self._clamp(seconds)
        index = self.index_at(seconds)
        if index is None or not self.tracks[index].start < seconds < self.tracks[index].end:
            raise EditError("Move the playhead inside a track to remove part of it.")
        self.pending_removal_start = seconds

    def removal_end(self, seconds: float) -> None:
        if self.pending_removal_start is None:
            raise EditError("Mark the start of the section to remove first.")
        start, end = self.pending_removal_start, self._clamp(seconds)
        index = self.index_at(start)
        if index is None:
            raise EditError("The marked start is no longer inside a track.")
        track = self.tracks[index]
        if end - start < MIN_LENGTH:
            raise EditError("The end of the section must be after its start.")
        if end > track.end:
            raise EditError("The section must be inside a single track.")
        self.begin_change()
        track.removed = _merge(track.removed + [(start, end)])
        self.pending_removal_start = None
        self.save()

    def restore_section(self, seconds: float) -> None:
        """Put back the removed section at this time."""
        for track in self.tracks:
            for i, (a, b) in enumerate(track.removed):
                if a <= seconds <= b:
                    self.begin_change()
                    del track.removed[i]
                    self.save()
                    return
        raise EditError("There is no removed section at the playhead.")

    # --- resizing -------------------------------------------------------
    def resize_track(self, index: int, edge: str, seconds: float, *, interactive: bool = False) -> None:
        """Move the "start" or "end" of a track, staying clear of its neighbours.

        interactive=True is for dragging: the caller calls begin_change() once before the
        first move and save() when the drag ends.
        """
        track = self.tracks[index]
        before = self.tracks[index - 1].end if index > 0 else 0.0
        after = self.tracks[index + 1].start if index + 1 < len(self.tracks) else self.duration
        if edge == "start":
            seconds = min(max(seconds, before), track.end - MIN_LENGTH)
        else:
            seconds = min(max(seconds, track.start + MIN_LENGTH), after)
        if not interactive:
            self.begin_change()
        if edge == "start":
            track.start = seconds
        else:
            track.end = seconds
        track.removed = _clip_removed(track.removed, track.start, track.end)
        if not interactive:
            self.save()

    # --- history --------------------------------------------------------
    def begin_change(self) -> None:
        """Remember the current tracks so the change that follows can be undone."""
        self._undo.append([t.copy() for t in self.tracks])
        del self._undo[:-HISTORY_LIMIT]
        self._redo.clear()

    def undo(self) -> None:
        if self._undo:
            self._redo.append([t.copy() for t in self.tracks])
            self.tracks = self._undo.pop()
            self.save()

    def redo(self) -> None:
        if self._redo:
            self._undo.append([t.copy() for t in self.tracks])
            self.tracks = self._redo.pop()
            self.save()

    # --- saving ---------------------------------------------------------
    def save(self) -> None:
        if self.path is None:
            return
        data = {
            "edits_version": EDITS_VERSION,
            "duration": self.duration,
            "tracks": [
                {"start": t.start, "end": t.end, "removed": [list(r) for r in t.removed]} for t in self.tracks
            ],
        }
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            tracks = [
                Track(float(t["start"]), float(t["end"]), [(float(a), float(b)) for a, b in t["removed"]])
                for t in data["tracks"]
            ]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            # Keep the unreadable file instead of overwriting it.
            self.path.replace(self.path.with_name(self.path.name + ".corrupt"))
            return
        previous_end = 0.0
        for track in sorted(tracks, key=lambda t: t.start):
            start, end = max(track.start, previous_end), min(track.end, self.duration)
            if end - start >= MIN_LENGTH:
                removed = _merge(_clip_removed(track.removed, start, end))
                self.tracks.append(Track(start, end, removed))
                previous_end = end

    def _clamp(self, seconds: float) -> float:
        return min(max(seconds, 0.0), self.duration)
