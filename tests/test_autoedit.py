import numpy as np
import pytest
from test_patterns import service

from splitservice import audio_features as features
from splitservice import autoedit, models, patterns
from splitservice.patterns import LOCAL, TEMPLATES, match
from splitservice.segments import MUSIC, SPEECH, Segment
from splitservice.wav import WavWriter


def loudness_for(seconds, gaps=()):
    """A loudness curve that is steady except for silent gaps given as (start, end) seconds."""
    loudness = np.full(int(seconds / features.ENERGY_SECONDS), 1000.0)
    for start, end in gaps:
        loudness[int(start / features.ENERGY_SECONDS):int(end / features.ENERGY_SECONDS)] = 0.0
    return loudness


def tracks_for(labels, gaps=()):
    segments, spans = service(labels)
    result = match(segments)
    duration = segments[-1].end
    tracks, names = autoedit.tracks_from_match(result.best, segments, loudness_for(duration, gaps), duration)
    return tracks, names, spans


def test_without_pauses_the_tracks_are_exactly_the_matched_items():
    tracks, names, spans = tracks_for(TEMPLATES[3])
    kept = [span for label, span in zip(TEMPLATES[3], spans) if label in patterns.KEPT]
    assert names == ["sermonette", "announcements", "sermon"]
    assert [(round(t.start), round(t.end)) for t in tracks] == [(round(a), round(b)) for a, b in kept]


def test_a_track_starts_half_a_second_after_the_host_in_the_pause_and_never_after_the_pause_ends():
    labels = TEMPLATES[3]
    _, _, spans = tracks_for(labels)
    sermonette = spans[labels.index(patterns.SERMONETTE)]
    start = sermonette[0]
    tracks, _, _ = tracks_for(labels, gaps=[(start - 0.3, start + 0.2)])
    assert tracks[0].start == pytest.approx(start - 0.3 + 0.5, abs=0.06)
    tracks, _, _ = tracks_for(labels, gaps=[(start - 0.3, start + 0.1)])
    assert tracks[0].start == pytest.approx(start + 0.1, abs=0.06)  # the pause is shorter than the pad


def test_a_track_ends_half_a_second_after_the_speaker_stops():
    labels = TEMPLATES[1]  # the host speaks right after the sermonette
    _, _, spans = tracks_for(labels)
    end = spans[labels.index(patterns.SERMONETTE)][1]
    tracks, _, _ = tracks_for(labels, gaps=[(end - 0.1, end + 1.5)])
    assert tracks[0].end == pytest.approx(end - 0.1 + 0.5, abs=0.06)


def test_local_announcements_start_where_the_pause_ends_with_no_inward_pad():
    labels = TEMPLATES[6]
    _, _, spans = tracks_for(labels)
    start = spans[labels.index(LOCAL)][0]
    tracks, names, _ = tracks_for(labels, gaps=[(start - 1.0, start + 0.3)])
    assert names[-1] == "local_announcements"
    assert tracks[-1].start == pytest.approx(start + 0.3, abs=0.06)


def test_turns_replace_the_speech_they_are_inside_and_music_is_kept():
    found = [Segment(0, 100, SPEECH), Segment(100, 200, MUSIC), Segment(200, 300, SPEECH)]
    turns = [Segment(0, 40, SPEECH, 0), Segment(40, 100, SPEECH, 1), Segment(200, 300, SPEECH, 0)]
    assert autoedit.with_turns(found, turns) == [turns[0], turns[1], found[1], turns[2]]


# The whole pipeline with the real models. They are not in git (tools/fetch_models.py downloads them).
needs_models = pytest.mark.skipif(
    not all((models.MODELS_DIR / name).is_file() for name in (models.YAMNET, models.SPEAKER)),
    reason="the models are not downloaded",
)


@needs_models
def test_a_recording_that_is_not_a_service_gives_no_tracks_and_a_reason(tmp_path):
    path = tmp_path / "quiet.wav"
    writer = WavWriter(path, 16000, 1)
    noise = np.random.default_rng(0).normal(0, 300, (60 * 16000, 1)).astype(np.int16)
    writer.write(noise)
    writer.close()
    steps = []
    result = autoedit.analyse(path, lambda fraction, message: steps.append(fraction))
    assert result.tracks == [] and result.pattern == 0
    assert result.notes
    assert steps[0] == 0.0 and steps == sorted(steps)


def test_analyse_returns_a_complete_result_for_a_service_that_matches(monkeypatch, tmp_path):
    segments, _ = service(TEMPLATES[6])
    monkeypatch.setattr(autoedit.features, "decode", lambda path: np.zeros(int(segments[-1].end * features.SAMPLERATE), dtype=np.int16))
    monkeypatch.setattr(autoedit, "find_segments", lambda samples, progress, embedder=None: segments)
    result = autoedit.analyse(tmp_path / "service.mp3")
    assert result.pattern == 6 and len(result.tracks) == 4
    assert result.labels[-1] == "local_announcements"
    assert result.artists == {} and result.segments == segments and result.match is not None
    assert isinstance(result.doubtful, set)
