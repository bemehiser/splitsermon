"""Auto-edit: find the sermonette, announcements, sermon and local announcements in a full recording.

The pipeline (section 5 of docs/auto-edit-design.md): decode the audio, tell speech from music, tell
the speakers apart, match the result against the known orders of service and turn the match into tracks.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from splitservice import audio_features as features
from splitservice import patterns, speakers
from splitservice.edits import MIN_LENGTH, Track
from splitservice.segments import MUSIC, SPEECH, Segment, segments_from_scores

DEFAULT_START_PAD = 0.5  # seconds after the host has finished introducing an item
DEFAULT_END_PAD = 0.5  # seconds after the speaker has stopped
LOW_CONFIDENCE = 0.5
VOICED = 0.5  # speech probability from which a window counts as someone speaking

Progress = Callable[[float, str], None]


@dataclass
class AutoEditResult:
    pattern: int  # 1..6, or 0 when nothing fits
    tracks: list[Track]  # start and end only
    confidence: float  # 0..1
    notes: list[str] = field(default_factory=list)  # shown in the status line
    doubtful: set[int] = field(default_factory=set)  # indexes of tracks the user should check
    labels: list[str] = field(default_factory=list)  # what each track is: "sermon", ...
    artists: dict[int, str] = field(default_factory=dict)  # track index to the saved voice recognised on it
    segments: list[Segment] = field(default_factory=list)  # for the review script
    match: patterns.Match | None = None  # for the review script


def _stage(progress: Progress, first: float, last: float) -> Progress:
    """A progress callback that reports its 0..1 as a part of the whole."""
    return lambda fraction, message: progress(first + (last - first) * fraction, message)


def find_segments(samples: np.ndarray, progress: Progress, embedder: "speakers.SpeakerEmbedder | None" = None) -> list[Segment]:
    """Music and speech segments of a recording; the speech is split wherever the speaker changes."""
    duration = len(samples) / features.SAMPLERATE
    speech, music = features.classify(samples, _stage(progress, 0.05, 0.2))
    found = segments_from_scores(speech, music, features.FRAME_SECONDS, features.FRAME_SECONDS / 2, duration)
    talks = [s for s in found if s.kind == SPEECH]
    bounds = [(s.start, s.end) for s in talks]
    times, group, embeddings = speakers.embed_speech(
        samples, bounds, embedder or speakers.SpeakerEmbedder(), _stage(progress, 0.2, 0.9)
    )
    centres = (np.arange(len(speech)) + 1) * features.FRAME_SECONDS
    voiced = np.interp(times, centres, speech) >= VOICED
    labels = speakers.label_windows(embeddings, group, voiced)
    return with_turns(found, speakers.speaker_segments(times, group, labels, bounds))


def with_turns(found: list[Segment], turns: list[Segment]) -> list[Segment]:
    """Replace every speech segment by the turns of the speakers inside it."""
    remaining = iter(turns)
    pending = next(remaining, None)
    result: list[Segment] = []
    for segment in found:
        if segment.kind == MUSIC:
            result.append(segment)
            continue
        while pending is not None and pending.end <= segment.end + 1e-6:
            result.append(pending)
            pending = next(remaining, None)
    return result


def tracks_from_match(
    fit: patterns.Fit, segments: list[Segment], loudness: np.ndarray, duration: float,
    start_pad: float = DEFAULT_START_PAD, end_pad: float = DEFAULT_END_PAD,
) -> tuple[list[Track], list[str]]:
    """The tracks for the kept items of a fit, with the cuts placed in the pauses between voices."""
    tracks: list[Track] = []
    labels: list[str] = []
    for item in fit.kept:
        start, end = item.start, item.end
        before = segments[item.first - 1] if item.first > 0 else None
        after = segments[item.last + 1] if item.last + 1 < len(segments) else None
        if before is not None and before.kind == SPEECH:
            pause = features.find_pause(loudness, start)
            if pause:
                start = pause[1] if item.label == patterns.LOCAL else min(pause[0] + start_pad, pause[1])
        if after is not None and after.kind == SPEECH:
            pause = features.find_pause(loudness, end)
            if pause:
                end = min(pause[0] + end_pad, pause[1])
        start, end = max(0.0, start), min(duration, end)
        if tracks:
            start = max(start, tracks[-1].end)
        if end - start >= MIN_LENGTH:
            tracks.append(Track(start, end))
            labels.append(item.label)
    return tracks, labels


def analyse(
    path: Path, progress: Progress = lambda fraction, message: None, *,
    start_pad: float = DEFAULT_START_PAD, end_pad: float = DEFAULT_END_PAD,
    embedder: "speakers.SpeakerEmbedder | None" = None,
) -> AutoEditResult:
    progress(0.0, "Reading the audio...")
    samples = features.decode(path)
    duration = len(samples) / features.SAMPLERATE
    segments = find_segments(samples, progress, embedder)
    progress(0.95, "Matching the order of service...")
    match = patterns.match(segments)
    if match.best is None:
        return AutoEditResult(0, [], 0.0, match.notes, segments=segments, match=match)
    tracks, labels = tracks_from_match(match.best, segments, features.energy(samples), duration, start_pad, end_pad)
    doubtful = {i for i, item in enumerate(match.best.kept) if item.length_cost >= patterns.DOUBTFUL_LENGTH_COST}
    if match.local_unsure:
        doubtful |= {i for i, label in enumerate(labels) if label == patterns.LOCAL}
    if match.confidence < LOW_CONFIDENCE:
        doubtful = set(range(len(tracks)))
    return AutoEditResult(
        match.best.pattern, tracks, match.confidence, match.notes,
        doubtful=doubtful, labels=labels, segments=segments, match=match,
    )
