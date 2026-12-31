import numpy as np

from splitservice import speakers
from splitservice.segments import SPEECH


def voice(direction, count, noise=0.02, seed=0):
    rng = np.random.default_rng(seed)
    base = np.zeros(speakers.EMBEDDING_SIZE)
    base[direction] = 1.0
    return base + rng.normal(0, noise, (count, speakers.EMBEDDING_SIZE))


def test_fbank_gives_80_features_per_10_ms_frame():
    features = speakers.fbank(np.random.default_rng(0).normal(0, 1000, 16000))
    assert features.shape == (98, 80)
    assert np.isfinite(features).all()


def test_fbank_of_less_than_one_frame_is_empty():
    assert speakers.fbank(np.zeros(100)).shape == (0, 80)


def test_a_change_of_voice_is_found_where_it_happens():
    embeddings = np.vstack([voice(0, 20), voice(1, 20, seed=1)])
    assert speakers.change_points(embeddings) == [20]


def test_one_voice_has_no_change_points():
    assert speakers.change_points(voice(0, 30)) == []
    assert speakers.change_points(voice(0, 1)) == []


def test_clustering_joins_the_same_voice_and_keeps_others_apart():
    vectors = np.vstack([voice(0, 1)[0], voice(1, 1, seed=1)[0], voice(0, 1, seed=2)[0]])
    labels = speakers.cluster(vectors, np.array([10.0, 10.0, 5.0]))
    assert labels[0] == labels[2] != labels[1]


def test_windows_get_the_voice_they_belong_to_and_noise_gets_none():
    embeddings = np.vstack([voice(0, 20), voice(1, 20, seed=1), voice(0, 20, seed=2)])
    group = np.zeros(60, dtype=int)
    voiced = np.ones(60, dtype=bool)
    voiced[45:50] = False
    labels = speakers.label_windows(embeddings, group, voiced)
    assert len(set(labels[:20])) == 1 and len(set(labels[20:40])) == 1
    assert labels[0] == labels[50] != labels[25]
    assert (labels[45:50] == -1).all()


def test_no_windows_means_no_labels():
    assert len(speakers.label_windows(np.zeros((0, speakers.EMBEDDING_SIZE)), np.zeros(0, dtype=int))) == 0


def test_speaker_segments_number_the_voices_in_the_order_they_are_heard_and_cover_the_speech():
    times = np.arange(0, 60, 1.0) + 0.75
    group = np.zeros(60, dtype=int)
    labels = np.array([3] * 30 + [1] * 30)
    found = speakers.speaker_segments(times, group, labels, [(0.0, 60.5)])
    assert [(s.kind, s.speaker) for s in found] == [(SPEECH, 0), (SPEECH, 1)]
    assert found[0].start == 0.0 and found[-1].end == 60.5
    assert found[0].end == found[1].start


def test_windows_with_no_voice_become_a_segment_without_a_speaker():
    times = np.arange(0, 20, 1.0) + 0.75
    labels = np.array([-1] * 20)
    found = speakers.speaker_segments(times, np.zeros(20, dtype=int), labels, [(0.0, 20.5)])
    assert [s.speaker for s in found] == [None]
