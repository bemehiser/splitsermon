import numpy as np

from splitservice.segments import (
    MUSIC, SPEECH, Segment, absorb_interruptions, merge_neighbours, remove_short_runs, runs, segments_from_scores,
)


def test_neighbours_of_the_same_kind_and_speaker_are_joined():
    joined = merge_neighbours([Segment(0, 5, SPEECH, 1), Segment(5, 9, SPEECH, 1), Segment(9, 12, SPEECH, 2)])
    assert joined == [Segment(0, 9, SPEECH, 1), Segment(9, 12, SPEECH, 2)]


def test_a_gap_is_only_bridged_when_allowed():
    pair = [Segment(0, 5, MUSIC), Segment(6, 9, MUSIC)]
    assert len(merge_neighbours(pair)) == 2
    assert merge_neighbours(pair, max_gap=1.0) == [Segment(0, 9, MUSIC)]


def test_runs_lists_every_stretch_of_equal_labels():
    assert runs(np.array([1, 1, 2, 2, 2, 1])) == [(1, 0, 2), (2, 2, 5), (1, 5, 6)]
    assert runs(np.array([], dtype=int)) == []


def test_a_short_run_goes_to_the_longer_neighbour():
    labels = np.array([1, 1, 1, 1, 2, 1, 1, 3, 3, 3, 3, 3])
    assert list(remove_short_runs(labels, {2: 2})) == [1] * 7 + [3] * 5


def test_a_single_run_is_kept_however_short():
    assert list(remove_short_runs(np.array([2, 2]), {2: 10})) == [2, 2]


def test_scores_become_speech_and_music_that_cover_the_whole_recording():
    speech = np.array([0.9] * 30 + [0.05] * 40 + [0.9] * 30)
    music = np.array([0.05] * 30 + [0.9] * 40 + [0.05] * 30)
    found = segments_from_scores(speech, music, 0.48, 0.24, 48.0)
    assert [(s.kind, s.start == 0.0 or s.end == 48.0) for s in found if s.kind == SPEECH] == [(SPEECH, True), (SPEECH, True)]
    assert [s.kind for s in found] == [SPEECH, MUSIC, SPEECH]
    assert found[-1].end == 48.0


def test_a_short_shout_in_a_song_does_not_split_it():
    speech = np.array([0.05] * 40 + [0.9] * 3 + [0.05] * 40)
    music = np.array([0.9] * 40 + [0.05] * 3 + [0.9] * 40)
    assert [s.kind for s in segments_from_scores(speech, music, 0.48, 0.24, 40.0)] == [MUSIC]


def test_a_cough_inside_a_talk_does_not_change_the_speaker():
    talk = [Segment(0, 100, SPEECH, 1), Segment(100, 104, SPEECH, None), Segment(104, 200, SPEECH, 1)]
    assert absorb_interruptions(talk) == [Segment(0, 200, SPEECH, 1)]


def test_a_short_stretch_between_two_different_speakers_is_kept():
    talk = [Segment(0, 100, SPEECH, 1), Segment(100, 104, SPEECH, None), Segment(104, 200, SPEECH, 2)]
    assert absorb_interruptions(talk) == talk


def test_a_song_between_two_stretches_of_the_same_voice_keeps_them_apart():
    parts = [Segment(0, 100, SPEECH, 1), Segment(100, 104, MUSIC), Segment(104, 200, SPEECH, 1)]
    assert absorb_interruptions(parts) == parts
