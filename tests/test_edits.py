import json

import pytest

from splitservice.edits import MIN_LENGTH, EditError, EditSession, Track, edits_path_for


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


def test_replacing_the_tracks_is_one_undo_step_that_brings_the_old_tracks_back():
    session = session_with_tracks((100, 400))
    session.set_metadata(0, "artist", "someone")
    session.replace_tracks([Track(500, 600), Track(10, 90)])
    assert spans(session) == [(10, 90), (500, 600)]
    session.undo()
    assert spans(session) == [(100, 400)]
    assert session.tracks[0].metadata == {"artist": "someone"}
    session.redo()
    assert spans(session) == [(10, 90), (500, 600)]


def test_replacing_the_tracks_is_saved_and_clears_the_exported_flag(tmp_path):
    path = tmp_path / "edits.json"
    session = session_with_tracks((10, 100), path=path)
    session.mark_exported()
    revision = session.revision
    session.replace_tracks([Track(20, 30)])
    assert session.revision == revision + 1 and not session.exported
    assert spans(EditSession(1000.0, path)) == [(20, 30)]


def test_replacing_the_tracks_leaves_the_callers_tracks_alone():
    session = EditSession(1000)
    track = Track(20, 30)
    session.replace_tracks([track])
    session.set_metadata(0, "artist", "someone")
    assert track.metadata == {}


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


# --- metadata ----------------------------------------------------------------------------

def test_metadata_is_saved_with_the_edits_and_reloaded(tmp_path):
    path = tmp_path / "edits.json"
    session = session_with_tracks((10, 100), (200, 300), path=path)
    session.set_metadata(1, "artist", "someone")
    session.set_album("my_album")
    saved = json.loads(path.read_text())
    assert "metadata" not in saved["tracks"][0]
    assert saved["tracks"][1]["metadata"] == {"artist": "someone"}
    assert saved["album"] == "my_album"

    again = EditSession(1000.0, path)
    assert [t.metadata for t in again.tracks] == [{}, {"artist": "someone"}]
    assert again.album == "my_album"


def test_a_metadata_value_goes_back_to_the_default(tmp_path):
    path = tmp_path / "edits.json"
    session = session_with_tracks((10, 100), path=path)
    session.set_metadata(0, "title", "x")
    session.set_metadata(0, "title", None)
    session.set_album("x")
    session.set_album(None)
    assert session.tracks[0].metadata == {} and session.album is None
    assert "album" not in json.loads(path.read_text())


def test_metadata_survives_undo_and_resizing():
    session = session_with_tracks((10, 100), (200, 300))
    session.set_metadata(0, "artist", "someone")
    session.resize_track(0, "end", 150)
    assert session.tracks[0].metadata == {"artist": "someone"}
    session.delete_track(0)
    session.undo()
    assert session.tracks[0].metadata == {"artist": "someone"}
    session.undo()  # undoes the resize; the metadata was not part of it
    assert session.tracks[0].metadata == {"artist": "someone"}


def test_unreadable_metadata_keeps_the_file_aside(tmp_path):
    path = tmp_path / "edits.json"
    path.write_text(json.dumps({"tracks": [{"start": 1, "end": 5, "removed": [], "metadata": ["nope"]}]}))
    assert EditSession(100.0, path).tracks == []
    assert (tmp_path / "edits.json.corrupt").exists()


# --- exporting and cleaning up ----------------------------------------------------------

def test_a_track_is_exported_as_the_parts_around_its_removed_sections():
    session = session_with_tracks((10, 100))
    assert session.tracks[0].segments() == [(10, 100)]
    session.removal_start(20)
    session.removal_end(30)
    session.removal_start(90)
    session.removal_end(100)
    assert session.tracks[0].segments() == [(10, 20), (30, 90)]
    assert sum(b - a for a, b in session.tracks[0].segments()) == session.tracks[0].length


def test_the_exported_flag_is_saved_and_any_change_clears_it(tmp_path):
    path = tmp_path / "edits.json"
    session = session_with_tracks((10, 100), path=path)
    session.mark_exported()
    assert json.loads(path.read_text())["exported"] is True
    assert EditSession(1000.0, path).exported

    revision = session.revision
    session.set_metadata(0, "artist", "someone")
    assert not session.exported and session.revision == revision + 1
    assert "exported" not in json.loads(path.read_text())


def make_service(recordings, name, exported):
    service = recordings / name
    service.mkdir(parents=True)
    (service / "source.wav").write_bytes(b"wav")
    (service / "full_service.mp3").write_bytes(b"mp3")
    session = session_with_tracks((10, 100), path=service / "edits.json")
    if exported:
        session.mark_exported()
    return service


def test_cleaning_up_removes_only_what_belongs_to_exported_services(tmp_path):
    from splitservice.edits import clean_up_exported

    recordings = tmp_path / "recordings"
    done = make_service(recordings, "service_20261220T100000Z", exported=True)
    pending = make_service(recordings, "service_20261227T100000Z", exported=False)
    (recordings / "notes.txt").write_text("keep")

    removed = clean_up_exported(recordings)
    assert sorted(p.name for p in removed) == ["edits.json", "source.wav"]
    assert [p.name for p in done.iterdir()] == ["full_service.mp3"]
    assert sorted(p.name for p in pending.iterdir()) == ["edits.json", "full_service.mp3", "source.wav"]
    assert (recordings / "notes.txt").exists()
    assert clean_up_exported(recordings) == []  # nothing left to do
    assert clean_up_exported(tmp_path / "missing") == []


def test_cleaning_up_skips_unreadable_edits(tmp_path):
    from splitservice.edits import clean_up_exported

    service = tmp_path / "recordings" / "service_20261220T100000Z"
    service.mkdir(parents=True)
    (service / "source.wav").write_bytes(b"wav")
    (service / "edits.json").write_text("[1, 2")
    assert clean_up_exported(tmp_path / "recordings") == []
    assert (service / "source.wav").exists()
