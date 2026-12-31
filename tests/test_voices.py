import sqlite3

import numpy as np
import pytest

from splitservice import voices
from splitservice.edits import Track
from splitservice.models import SPEAKER_MODEL_ID
from splitservice.voices import Stamp, VoiceDatabase, VoiceError, decide, probe_spans


def unit(direction, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    vector = np.zeros(256, dtype=np.float32)
    vector[direction] = 1.0
    vector += rng.normal(0, noise, 256).astype(np.float32)
    return vector / np.linalg.norm(vector)


@pytest.fixture
def database(tmp_path):
    return VoiceDatabase(tmp_path / "voices.db")


def test_a_project_without_voices_has_no_speakers_and_no_file(database):
    assert database.speakers() == [] and database.stamps() == []
    assert not database.path.exists()


def test_saved_stamps_are_listed_under_the_speakers_name(database):
    database.add_stamps("Mr. Smith", np.stack([unit(0), unit(0, 0.02, 1)]), "2026.01.03")
    database.add_stamps("Mr. Smith", np.stack([unit(0, 0.02, 2)]))
    database.add_stamps("Ana", np.stack([unit(1)]))
    assert [(s.name, s.stamps) for s in database.speakers()] == [("Ana", 1), ("Mr. Smith", 3)]
    assert sorted(s.name for s in database.stamps()) == ["Ana", "Mr. Smith", "Mr. Smith", "Mr. Smith"]
    assert np.allclose(database.stamps()[0].embedding.shape, (256,))


def test_a_voice_needs_a_name(database):
    with pytest.raises(VoiceError):
        database.add_stamps("  ", np.stack([unit(0)]))


def test_renaming_changes_the_name_and_cannot_clash(database):
    database.add_stamps("A", np.stack([unit(0)]))
    database.add_stamps("B", np.stack([unit(1)]))
    first, second = database.speakers()
    database.rename(first.id, "Carl")
    assert [s.name for s in database.speakers()] == ["B", "Carl"]
    with pytest.raises(VoiceError, match="already"):
        database.rename(second.id, "Carl")


def test_deleting_a_speaker_deletes_their_stamps(database):
    database.add_stamps("A", np.stack([unit(0), unit(0)]))
    database.add_stamps("B", np.stack([unit(1)]))
    database.delete(database.speakers()[0].id)
    assert [s.name for s in database.stamps()] == ["B"]


def test_stamps_from_another_model_are_ignored_but_counted(database):
    database.add_stamps("A", np.stack([unit(0)]))
    with sqlite3.connect(database.path) as connection:
        connection.execute("UPDATE voice_stamp SET model = 'older-model'")
    assert database.stamps() == []
    assert [(s.stamps, s.outdated) for s in database.speakers()] == [(0, 1)]
    assert SPEAKER_MODEL_ID != "older-model"


def test_a_database_from_a_newer_version_is_refused(database):
    with sqlite3.connect(database.path) as connection:
        connection.execute(f"PRAGMA user_version = {voices.SCHEMA_VERSION + 1}")
    with pytest.raises(VoiceError, match="newer version"):
        database.speakers()


STAMPS = [Stamp(1, "Smith", unit(0)), Stamp(2, "Jones", unit(1)), Stamp(1, "Smith", unit(0, 0.03, 5))]


def probes(*directions):
    return np.stack([unit(d, 0.02, seed) for seed, d in enumerate(directions)])


def test_three_probes_that_agree_give_the_speaker():
    assert decide(probes(0, 0, 0), STAMPS, 0.6, 0.1) == "Smith"


def test_one_probe_that_disagrees_rejects_the_speaker():
    assert decide(probes(0, 1, 0), STAMPS, 0.6, 0.1) is None


def test_a_probe_that_is_like_nobody_rejects_the_speaker():
    assert decide(probes(0, 0, 7), STAMPS, 0.6, 0.1) is None


def test_a_probe_between_two_speakers_is_rejected_by_the_margin():
    between = (unit(0) + unit(1)) / np.sqrt(2)
    assert decide(np.stack([between] * 3), STAMPS, 0.5, 0.1) is None
    assert decide(np.stack([between] * 3), STAMPS, 0.5, 0.0) in ("Smith", "Jones")


def test_nothing_is_recognised_without_stamps_or_probes():
    assert decide(probes(0, 0, 0), [], 0.6, 0.1) is None
    assert decide(np.zeros((0, 256)), STAMPS, 0.6, 0.1) is None


def test_the_best_stamp_of_a_speaker_counts():
    stamps = [Stamp(1, "Smith", unit(5)), Stamp(1, "Smith", unit(0)), Stamp(2, "Jones", unit(1))]
    assert decide(probes(0, 0, 0), stamps, 0.6, 0.1) == "Smith"


def test_probes_are_taken_at_20_50_and_80_percent_inside_the_track():
    spans = probe_spans(Track(100, 1100))
    assert [round(start + length / 2) for start, length in spans] == [300, 600, 900]
    assert all(length == voices.PROBE_SECONDS for _, length in spans)


def test_probes_skip_removed_sections():
    track = Track(0, 200, removed=[(40, 100)])  # 140 s are kept; 20% is 28 s, 50% is 70 s in, which is at 130
    spans = probe_spans(track)
    assert round(spans[0][0] + spans[0][1] / 2) == 28
    assert round(spans[1][0] + spans[1][1] / 2) == 130
    for start, length in spans:
        assert not (start < 100 and start + length > 40)  # no sample runs over the removed part


def test_a_short_track_is_sampled_whole():
    assert probe_spans(Track(10, 20)) == [(10, 10)] * 3


class FakeEmbedder:
    """Gives every clip the voice it is told to: the direction chosen by the clip's loudness."""

    def embed_many(self, clips):
        return np.stack([unit(0 if np.abs(c).mean() < 0.2 else 1) for c in clips]) if clips else np.zeros((0, 256))


def fake_audio(level):
    return lambda start, length: np.full(int(length * 16000), int(level * 32768), dtype=np.int16)


@pytest.fixture
def speech_everywhere(monkeypatch):
    monkeypatch.setattr(voices.features, "classify", lambda samples: (np.ones(len(samples) // 7680), np.zeros(len(samples) // 7680)))


def test_a_track_of_a_saved_voice_is_recognised(tmp_path, monkeypatch, speech_everywhere):
    database = VoiceDatabase(tmp_path / "voices.db")
    monkeypatch.setattr(voices, "audio_from", lambda path: fake_audio(0.1))
    track = Track(0, 600)
    assert voices.save_voice(tmp_path / "a.wav", track, "Mr. Smith", database, "service", FakeEmbedder()) == 3
    assert voices.identify(tmp_path / "a.wav", track, database, 0.6, 0.1, FakeEmbedder()) == "Mr. Smith"
    monkeypatch.setattr(voices, "audio_from", lambda path: fake_audio(0.5))  # another voice
    assert voices.identify(tmp_path / "a.wav", track, database, 0.6, 0.1, FakeEmbedder()) is None


def test_nobody_is_recognised_when_no_voice_is_saved(tmp_path, monkeypatch, speech_everywhere):
    monkeypatch.setattr(voices, "audio_from", lambda path: fake_audio(0.1))
    assert voices.identify(tmp_path / "a.wav", Track(0, 600), VoiceDatabase(tmp_path / "voices.db"), 0.6, 0.1) is None


def test_a_track_without_speech_cannot_be_saved_as_a_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(voices.features, "classify", lambda samples: (np.zeros(len(samples) // 7680), np.ones(len(samples) // 7680)))
    monkeypatch.setattr(voices, "audio_from", lambda path: fake_audio(0.1))
    with pytest.raises(VoiceError, match="not enough speech"):
        voices.save_voice(tmp_path / "a.wav", Track(0, 600), "X", VoiceDatabase(tmp_path / "voices.db"), "", FakeEmbedder())
