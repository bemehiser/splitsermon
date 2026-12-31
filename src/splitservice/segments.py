"""Stretches of a recording that are speech or music, with the speaker of each stretch of speech."""

from dataclasses import dataclass, replace

import numpy as np

SPEECH = "speech"
MUSIC = "music"


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    kind: str  # SPEECH or MUSIC
    speaker: int | None = None  # speakers are numbered by the order they are first heard; None for music

    @property
    def length(self) -> float:
        return self.end - self.start


def merge_neighbours(segments: list[Segment], max_gap: float = 0.0) -> list[Segment]:
    """Join neighbouring segments of the same kind and speaker, also across a gap of up to max_gap seconds."""
    merged: list[Segment] = []
    for segment in segments:
        last = merged[-1] if merged else None
        if last and last.kind == segment.kind and last.speaker == segment.speaker \
                and segment.start - last.end <= max_gap:
            merged[-1] = replace(last, end=max(last.end, segment.end))
        else:
            merged.append(segment)
    return merged


def runs(labels: np.ndarray) -> list[tuple[int, int, int]]:
    """(label, first, end) for every run of equal values."""
    if len(labels) == 0:
        return []
    cuts = np.flatnonzero(labels[1:] != labels[:-1]) + 1
    firsts = np.concatenate([[0], cuts])
    ends = np.concatenate([cuts, [len(labels)]])
    return [(int(labels[a]), int(a), int(b)) for a, b in zip(firsts, ends)]


def remove_short_runs(labels: np.ndarray, min_lengths: dict[int, int]) -> np.ndarray:
    """Give every run shorter than its minimum (in frames, by label) to its longer neighbour, shortest first."""
    labels = labels.copy()
    while True:
        found = runs(labels)
        short = [
            (b - a, i) for i, (label, a, b) in enumerate(found)
            if b - a < min_lengths.get(label, 0) and len(found) > 1
        ]
        if not short:
            return labels
        _, i = min(short)
        _, a, b = found[i]
        before = found[i - 1] if i > 0 else None
        after = found[i + 1] if i + 1 < len(found) else None
        choice = max((n for n in (before, after) if n), key=lambda n: n[2] - n[1])
        labels[a:b] = choice[0]


def segments_from_labels(labels: np.ndarray, hop: float, offset: float, kinds: dict[int, str], end: float) -> list[Segment]:
    """Segments for the runs of frame labels; labels not in kinds are left out. Frame i starts at offset + i * hop."""
    result = []
    for label, a, b in runs(labels):
        if label in kinds:
            result.append(Segment(offset + a * hop, min(end, offset + b * hop), kinds[label]))
    return result


MIN_SPEECH_SECONDS = 4.0  # shorter stretches of speech (a shout, an amen) are given to the music around them
MIN_MUSIC_SECONDS = 8.0
QUIET = 0.15  # frames where neither speech nor music is likely take the label of their longer neighbour


def segments_from_scores(speech: np.ndarray, music: np.ndarray, hop: float, offset: float, end: float) -> list[Segment]:
    """Speech and music segments from per-frame probabilities. Frame i starts at offset + i * hop."""
    labels = np.where(speech >= music, 1, 2)
    labels[np.maximum(speech, music) < QUIET] = 0
    labels = remove_short_runs(labels, {
        0: 10 ** 9, 1: round(MIN_SPEECH_SECONDS / hop), 2: round(MIN_MUSIC_SECONDS / hop),
    })
    found = segments_from_labels(labels, hop, offset, {1: SPEECH, 2: MUSIC}, end)
    if found:  # the first and last frames are centred, not at the very start and end
        found[0] = replace(found[0], start=0.0)
        found[-1] = replace(found[-1], end=end)
    return found


def absorb_interruptions(segments: list[Segment], longest: float = 8.0) -> list[Segment]:
    """Join a short stretch of speech into the talk around it when the same voice is on both sides.

    A cough, applause or an "amen" in the middle of a talk is not a change of speaker. The three
    must touch: a song between them keeps them apart.
    """
    result = list(segments)
    changed = True
    while changed:
        changed = False
        for i in range(1, len(result) - 1):
            before, here, after = result[i - 1], result[i], result[i + 1]
            if (here.kind == SPEECH and here.length <= longest and before.kind == SPEECH
                    and after.kind == SPEECH and before.speaker == after.speaker
                    and abs(before.end - here.start) < 1e-6 and abs(here.end - after.start) < 1e-6):
                result[i - 1:i + 2] = [replace(before, end=after.end)]
                changed = True
                break
    return result
