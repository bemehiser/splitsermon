import json

import pytest

from splitsermon.edits import MIN_LENGTH, EditError, EditSession, Track, edits_path_for


def session_with_tracks(*ranges, duration=1000.0, path=None):
    session = EditSession(duration, path)
    for start, end in ranges:
        session.track_start(start)
        session.track_end(end)
    return session


def spans(session):
    return [(t.start, t.end) for t in session.tracks]


# --- creating tracks ---------------------------------------------------------------------

def test_a_track_is_created_from_a_start_and_an_end():
    session = EditSession(1000)
    session.track_start(100)
    assert session.pending_track_start == 100
    assert session.track_end(250) == 0
    assert spans(session) == [(100, 250)]
    assert session.pending_track_start is None


def test_tracks_are_kept_in_time_order():
    session = session_with_tracks((500, 600), (100, 200), (300, 400))
    assert spans(session) == [(100, 200), (300, 400), (500, 600)]


def test_the_end_needs_a_start():
    with pytest.raises(EditError, match="start of the track first"):
        EditSession(1000).track_end(10)


def test_the_end_must_be_after_the_start():
    session = EditSession(1000)
    session.track_start(100)
    with pytest.raises(EditError, match="after its start"):
        session.track_end(100 + MIN_LENGTH / 2)
    with pytest.raises(EditError, match="after its start"):
        session.track_end(50)
    assert session.tracks == []


def test_tracks_cannot_overlap():
    session = session_with_tracks((100, 200))
    session.track_start(50)
    with pytest.raises(EditError, match="overlap track 1"):
        session.track_end(150)
    session.track_start(150 + 100)
    session.track_end(300)  # fine, in the clear
    assert len(session.tracks) == 2


def test_tracks_may_touch():
    session = session_with_tracks((100, 200), (200.5, 300))
    assert len(session.tracks) == 2


def test_a_track_cannot_start_inside_another_track():
    session = session_with_tracks((100, 200))
    with pytest.raises(EditError, match="inside track 1"):
        session.track_start(150)


def test_times_are_kept_inside_the_recording():
    session = EditSession(100)
    session.track_start(-5)
    session.track_end(500)
    assert spans(session) == [(0, 100)]


def test_delete_track():
    session = session_with_tracks((100, 200), (300, 400))
    session.delete_track(0)
    assert spans(session) == [(300, 400)]


# --- removing sections -------------------------------------------------------------------

def test_a_section_can_be_removed_from_inside_a_track():
    session = session_with_tracks((100, 400))
    session.removal_start(200)
    session.removal_end(230)
    track = session.tracks[0]
    assert track.removed == [(200, 230)]
    assert track.length == pytest.approx(300 - 30)
    assert session.pending_removal_start is None


def test_overlapping_removals_are_merged_and_kept_sorted():
    session = session_with_tracks((100, 400))
    for a, b in ((300, 320), (200, 230), (220, 250)):
        session.removal_start(a)
        session.removal_end(b)
    assert session.tracks[0].removed == [(200, 250), (300, 320)]


def test_removal_must_start_inside_a_track():
    session = session_with_tracks((100, 200))
    with pytest.raises(EditError, match="inside a track"):
        session.removal_start(500)
    with pytest.raises(EditError, match="inside a track"):
        session.removal_start(100)  # exactly on the edge


def test_removal_must_stay_inside_one_track():
    session = session_with_tracks((100, 200), (300, 400))
    session.removal_start(150)
    with pytest.raises(EditError, match="single track"):
        session.removal_end(350)
    with pytest.raises(EditError, match="after its start"):
        session.removal_end(140)
    assert session.tracks[0].removed == []


def test_removal_end_needs_a_start():
    with pytest.raises(EditError, match="first"):
        session_with_tracks((100, 200)).removal_end(150)


def test_restore_section():
    session = session_with_tracks((100, 400))
    session.removal_start(200)
    session.removal_end(230)
    session.restore_section(215)
    assert session.tracks[0].removed == []
    with pytest.raises(EditError, match="no removed section"):
        session.restore_section(215)


# --- resizing ----------------------------------------------------------------------------

def test_resize_moves_either_edge():
    session = session_with_tracks((100, 200))
    session.resize_track(0, "start", 80)
    session.resize_track(0, "end", 260)
    assert spans(session) == [(80, 260)]


def test_resize_stops_at_neighbours_and_the_ends_of_the_recording():
    session = session_with_tracks((100, 200), (300, 400), duration=450)
    session.resize_track(0, "end", 350)
    assert session.tracks[0].end == 300
    session.resize_track(1, "start", 150)
    assert session.tracks[1].start == 300  # blocked by track 1's end, which is at 300
    session.resize_track(0, "start", -50)
    assert session.tracks[0].start == 0
    session.resize_track(1, "end", 999)
    assert session.tracks[1].end == 450


def test_resize_cannot_make_a_track_shorter_than_the_minimum():
    session = session_with_tracks((100, 200))
    session.resize_track(0, "start", 500)
    assert session.tracks[0].end - session.tracks[0].start == pytest.approx(MIN_LENGTH)


def test_shrinking_a_track_trims_the_removed_sections():
    session = session_with_tracks((100, 400))
    for a, b in ((120, 140), (200, 250), (380, 395)):
        session.removal_start(a)
        session.removal_end(b)
    session.resize_track(0, "start", 130)
    session.resize_track(0, "end", 220)
    assert session.tracks[0].removed == [(130, 140), (200, 220)]


# --- undo and redo -----------------------------------------------------------------------

def test_undo_and_redo_every_kind_of_change():
    session = session_with_tracks((100, 400))
    session.removal_start(200)
    session.removal_end(230)
    session.resize_track(0, "end", 350)
    session.delete_track(0)
    assert session.tracks == []

    session.undo()
    assert spans(session) == [(100, 350)]
    session.undo()
    assert spans(session) == [(100, 400)] and session.tracks[0].removed == [(200, 230)]
    session.undo()
    assert session.tracks[0].removed == []
    session.undo()
    assert session.tracks == [] and not session.can_undo

    session.redo()
    assert spans(session) == [(100, 400)]
    assert session.can_redo
    session.undo()
    session.track_start(10)
    session.track_end(20)  # a new change ends the redo history
    assert not session.can_redo


def test_a_drag_is_one_undo_step():
    session = session_with_tracks((100, 400))
    session.begin_change()
    for t in (390, 380, 360, 350):
        session.resize_track(0, "end", t, interactive=True)
    session.save()
    session.undo()
    assert spans(session) == [(100, 400)]


# --- saving ------------------------------------------------------------------------------

def test_edits_path_is_next_to_the_audio(tmp_path):
    assert edits_path_for(tmp_path / "service_1" / "source.wav") == tmp_path / "service_1" / "edits.json"
    assert edits_path_for(tmp_path / "old.mp3") == tmp_path / "old.mp3.edits.json"


def test_changes_are_saved_immediately_and_reloaded(tmp_path):
    path = tmp_path / "edits.json"
    session = session_with_tracks((100, 400), (500, 600), path=path)
    session.removal_start(200)
    session.removal_end(230)

    data = json.loads(path.read_text())
    assert [t["start"] for t in data["tracks"]] == [100, 500]

    again = EditSession(1000, path)
    assert spans(again) == [(100, 400), (500, 600)]
    assert again.tracks[0].removed == [(200, 230)]
    assert again.tracks[1] == Track(500, 600)


def test_loading_fits_saved_edits_to_the_recording(tmp_path):
    path = tmp_path / "edits.json"
    path.write_text(json.dumps({"tracks": [
        {"start": 100, "end": 400, "removed": [[350, 500]]},
        {"start": 380, "end": 700, "removed": []},   # overlaps the first
        {"start": 900, "end": 950, "removed": []},   # beyond the end of a shorter recording
    ]}))
    session = EditSession(600, path)
    assert spans(session) == [(100, 400), (400, 600)]
    assert session.tracks[0].removed == [(350, 400)]


def test_unreadable_edits_are_kept_aside(tmp_path):
    path = tmp_path / "edits.json"
    path.write_text("{broken")
    session = EditSession(1000, path)
    assert session.tracks == []
    assert (tmp_path / "edits.json.corrupt").read_text() == "{broken"
