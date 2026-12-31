import json

import numpy as np
import pytest
from fakes import FakePlayer
from PySide6.QtCore import QPoint, Qt

from splitservice.app import MainWindow
from splitservice.editor_view import EditorView
from splitservice.mp3 import export_mp3
from splitservice.project import Project
from splitservice.wav import WavWriter


def make_wav(path, seconds=10, samplerate=16000):
    writer = WavWriter(path, samplerate, 1)
    writer.write(np.full((seconds * samplerate, 1), 5000, dtype=np.int16))
    writer.close()
    return path


def make_editor(qtbot, tmp_path, seconds=10):
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    editor.resize(900, 500)
    editor.show()
    editor.load(make_wav(tmp_path / "service.wav", seconds))
    qtbot.waitUntil(lambda: editor.duration > 0, timeout=10000)
    return editor


def test_load_shows_the_waveform_and_enables_controls(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    assert editor.duration == pytest.approx(10, abs=0.05)
    assert editor.time_label.text() == "0:00:00 / 0:00:10"
    assert str(tmp_path / "service.wav") == editor.file_label.text()
    assert editor.play_button.isEnabled() and editor.zoom_in_button.isEnabled()
    assert editor._player.loaded == tmp_path / "service.wav"


def test_mp3_files_can_be_loaded(qtbot, tmp_path):
    export_mp3(make_wav(tmp_path / "a.wav", 4), tmp_path / "a.mp3", 128)
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    editor.load(tmp_path / "a.mp3")
    qtbot.waitUntil(lambda: editor.duration > 0, timeout=10000)
    assert editor.duration == pytest.approx(4, abs=0.2)


def test_unreadable_file_shows_a_message(qtbot, tmp_path):
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"nope")
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    editor.load(bad)
    qtbot.waitUntil(lambda: "Could not open" in editor.status_label.text(), timeout=10000)
    assert not editor.play_button.isEnabled()
    assert editor.path is None


def test_play_and_pause(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    editor.play_button.click()
    assert editor.is_playing and editor.play_button.text() == "Pause"
    editor._player.advance(3.2)
    qtbot.waitUntil(lambda: editor.timeline.playhead == pytest.approx(3.2))
    assert editor.time_label.text() == "0:00:03 / 0:00:10"
    editor.play_button.click()
    assert not editor.is_playing and editor.play_button.text() == "Play"


def test_clicking_the_timeline_seeks_the_player(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    qtbot.mouseClick(editor.timeline, Qt.LeftButton, pos=QPoint(editor.timeline.width() // 2, 100))
    assert editor._player.seeks[-1] == pytest.approx(5, abs=0.1)
    assert editor.time_label.text().startswith("0:00:04") or editor.time_label.text().startswith("0:00:05")


def test_play_at_the_end_starts_again_from_the_beginning(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    editor.play_button.click()
    editor._player.advance(10)
    editor._player.finish()
    assert editor.timeline.playhead == pytest.approx(10, abs=0.1)
    assert editor.play_button.text() == "Play"
    editor.play_button.click()
    assert editor._player.seeks[-1] == 0.0
    assert editor.is_playing


def test_zoom_buttons_and_scrollbar_move_the_view(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    timeline = editor.timeline
    assert timeline.view_span == pytest.approx(60, abs=0.1)
    assert editor.scrollbar.maximum() == 0  # everything fits, nothing to scroll

    editor.zoom_in_button.click()
    editor.zoom_in_button.click()
    assert timeline.view_span < 40
    assert editor.scrollbar.maximum() > 0
    assert editor.scrollbar.pageStep() == int(timeline.view_span * 1000)

    editor.scrollbar.setValue(editor.scrollbar.maximum())
    assert timeline.view_start == pytest.approx(timeline.max_span - timeline.view_span, abs=0.01)

    editor.zoom_out_button.click()
    editor.zoom_fit_button.click()
    assert timeline.view_span == pytest.approx(timeline.max_span)
    assert editor.scrollbar.maximum() == 0


def test_unload_clears_everything(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    editor.play_button.click()
    editor.unload()
    assert editor.duration == 0
    assert editor.path is None
    assert not editor.play_button.isEnabled()
    assert not editor.is_playing
    assert editor.time_label.text() == "0:00:00 / 0:00:00"


def test_back_button_signals(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    with qtbot.waitSignal(editor.back_requested):
        editor.back_button.click()


# --- inside the main window ------------------------------------------------------------

def make_window(qtbot, tmp_path):
    window = MainWindow(
        Project(tmp_path / "church"),
        tmp_path / "user",
        player_factory=FakePlayer,
        animation_ms=0,
    )
    qtbot.addWidget(window)
    window.show()
    return window


def test_open_audio_file_button_opens_the_editor(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    audio = make_wav(tmp_path / "old_service.wav", 6)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(audio), ""))
    window = make_window(qtbot, tmp_path)
    assert window.mode == "recording"

    window.recording_view.open_button.click()
    assert window.mode == "editing"
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)
    assert window.editor_view.path == audio


def test_cancelling_the_file_dialog_changes_nothing(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    window = make_window(qtbot, tmp_path)
    window.recording_view.open_button.click()
    assert window.mode == "recording"


def test_back_returns_to_recording_and_switching_project_unloads(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    audio = make_wav(tmp_path / "a.wav", 3)
    window.edit_file(audio)
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)
    window.editor_view.back_button.click()
    assert window.mode == "recording"
    assert window.editor_view.path is None

    window.edit_file(audio)
    window.open_project(tmp_path / "event")
    assert window.mode == "recording"
    assert window.editor_view.path is None


def test_modes_show_the_matching_controls(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    assert window.recording_view.isVisible() and not window.editor_view.controls.isVisible()
    assert window.editor_view.timeline.isVisible()

    window.edit_file(make_wav(tmp_path / "a.wav", 3))
    assert not window.recording_view.isVisible() and window.editor_view.controls.isVisible()

    window.show_recording()
    assert window.recording_view.isVisible() and not window.editor_view.controls.isVisible()


def test_the_mode_switch_animates_and_ends_in_the_right_state(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    window.animation_ms = 50
    window.edit_file(make_wav(tmp_path / "a.wav", 3))
    assert window.mode == "editing"
    qtbot.waitUntil(lambda: window._transition is None)
    assert not window.recording_view.isVisible()
    assert window.editor_view.controls.isVisible()
    assert window.editor_view.controls.maximumHeight() > 10000

    window.show_recording()
    window.edit_file(make_wav(tmp_path / "a.wav", 3))  # interrupts the animation in progress
    qtbot.waitUntil(lambda: window._transition is None)
    assert window.editor_view.controls.isVisible() and not window.recording_view.isVisible()


def test_open_button_is_disabled_while_recording_and_a_scheduled_start_leaves_the_editor(qtbot, tmp_path):
    from fakes import FakeStream

    streams = []
    window = MainWindow(
        Project(tmp_path / "church"),
        tmp_path / "user",
        input_settings=lambda: (16000, 1),
        open_stream=lambda **kwargs: streams.append(FakeStream(**kwargs)) or streams[-1],
        player_factory=FakePlayer,
        animation_ms=0,
    )
    qtbot.addWidget(window)
    window.show()
    window.edit_file(make_wav(tmp_path / "a.wav", 3))
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)

    window.recording_view.start_recording()  # as a scheduled start does
    assert window.mode == "recording"
    assert window.editor_view.path is None
    assert not window.recording_view.open_button.isEnabled()
    streams[0].feed(np.zeros((16000, 1), dtype=np.int16))
    qtbot.waitUntil(lambda: window.editor_view.timeline.duration == pytest.approx(1.0))
    assert window.editor_view.timeline.live
    window.recording_view.abort_recording()
    assert window.recording_view.open_button.isEnabled()


# --- keyboard and zoom ------------------------------------------------------------------

def press(editor, keys):
    """Fire the shortcut bound to a key."""
    from PySide6.QtGui import QKeySequence

    shortcut = next(s for s in editor._shortcuts if s.key() == QKeySequence(keys))
    shortcut.activated.emit()


def test_space_toggles_playback_and_c_marks_a_track(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    press(editor, "Space")
    assert editor.is_playing
    press(editor, "Space")
    assert not editor.is_playing

    editor._seek(2.0)
    press(editor, "C")
    assert editor.session.pending_track_start == 2.0
    editor._seek(5.0)
    press(editor, "C")
    assert editor.session.pending_track_start is None
    assert [(t.start, t.end) for t in editor.session.tracks] == [(2.0, 5.0)]


def test_c_cuts_a_track_then_cuts_a_section_out_of_it(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    for seconds in (10, 40):
        editor._seek(seconds)
        press(editor, "C")
    assert [(t.start, t.end) for t in editor.session.tracks] == [(10.0, 40.0)]
    for seconds in (20, 30):
        editor._seek(seconds)
        press(editor, "C")
    assert editor.session.tracks[0].removed == [(20.0, 30.0)]
    assert editor.session.pending_removal_start is None


def test_d_deletes_the_track_under_the_playhead(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    make_two_tracks(editor)
    editor._seek(10)
    press(editor, "D")
    assert [(t.start, t.end) for t in editor.session.tracks] == [(25.0, 40.0)]


def test_arrows_nudge_by_a_fraction_of_the_view_and_h_l_page(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    timeline = editor.timeline
    timeline.zoom(4)  # 15 seconds visible
    span = timeline.view_span
    editor._seek(timeline.view_start + span / 2)
    start = timeline.playhead
    press(editor, "Right")
    assert timeline.playhead == pytest.approx(start + span / 100)
    press(editor, "J")
    press(editor, "J")
    assert timeline.playhead == pytest.approx(start - span / 100)
    press(editor, "K")
    assert timeline.playhead == pytest.approx(start)
    assert editor._player.seeks[-1] == pytest.approx(start)

    view_start = timeline.view_start
    press(editor, "L")
    assert timeline.view_start == pytest.approx(view_start + span)
    assert timeline.playhead == pytest.approx(start + span)
    press(editor, "H")
    assert timeline.view_start == pytest.approx(view_start)
    assert timeline.playhead == pytest.approx(start)


def test_nudging_stays_inside_the_audio_and_follows_the_playhead(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    timeline = editor.timeline
    press(editor, "H")
    assert timeline.playhead == 0.0
    timeline.zoom(30)  # 2 seconds visible, near the start
    editor._seek(timeline.view_start + timeline.view_span)
    press(editor, "Right")
    assert timeline.view_start <= timeline.playhead <= timeline.view_start + timeline.view_span


def test_shortcuts_are_off_until_audio_is_loaded(qtbot):
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    assert not any(s.isEnabled() for s in editor._shortcuts)


def test_real_key_presses_reach_the_shortcuts(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    editor.activateWindow()
    qtbot.waitUntil(lambda: editor.window().isActiveWindow(), timeout=2000)
    qtbot.keyClick(editor, Qt.Key_Space)
    assert editor.is_playing


def test_zoom_in_reaches_a_half_second(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    for _ in range(30):
        editor.zoom_in_button.click()
    assert editor.timeline.view_span == pytest.approx(0.5)


# --- metadata ---------------------------------------------------------------------------

def make_two_tracks(editor):
    for start, end in ((5, 15), (25, 40)):
        editor._seek(start)
        editor._track_start()
        editor._seek(end)
        editor._track_end()


def test_the_metadata_form_follows_the_track_under_the_playhead(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    edits = editor.metadata_edits
    assert not edits["title"].isEnabled()  # no track under the playhead yet
    assert edits["album"].isEnabled()  # the album belongs to the whole recording

    make_two_tracks(editor)
    editor._seek(30)
    assert edits["title"].text().startswith("announcements_")
    assert edits["artist"].text() == ""
    assert edits["year"].text() == str(editor._service_when.year)
    assert edits["comment"].text() == ""
    assert "genre" not in edits
    assert edits["album"].text().startswith("service_")
    editor._seek(10)
    assert edits["title"].text().startswith("sermonette_")
    editor._seek(20)  # between the tracks
    assert not edits["title"].isEnabled() and edits["album"].isEnabled()
    assert not any(button.isEnabled() for button in editor.metadata_reverts.values())


def test_changes_are_kept_per_track_saved_and_can_be_reverted(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    make_two_tracks(editor)
    editor._seek(10)
    editor.metadata_edits["artist"].setText("someone")
    editor.metadata_edits["artist"].textEdited.emit("someone")
    assert editor.metadata_reverts["artist"].isEnabled()
    assert editor.session.tracks[0].metadata == {"artist": "someone"}

    editor._seek(30)
    assert editor.metadata_edits["artist"].text() == ""
    assert not editor.metadata_reverts["artist"].isEnabled()
    editor._seek(10)
    assert editor.metadata_edits["artist"].text() == "someone"
    saved = json.loads((tmp_path / "service.wav.edits.json").read_text())
    assert saved["tracks"][0]["metadata"] == {"artist": "someone"}

    editor.metadata_reverts["artist"].click()
    assert editor.metadata_edits["artist"].text() == ""
    assert editor.session.tracks[0].metadata == {}


def test_typing_the_default_back_is_not_a_change(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    make_two_tracks(editor)
    editor._seek(10)
    default = editor.metadata_edits["comment"].text()
    editor.metadata_edits["comment"].textEdited.emit("a note")
    assert editor.session.tracks[0].metadata == {"comment": "a note"}
    editor.metadata_edits["comment"].textEdited.emit(default)
    assert editor.session.tracks[0].metadata == {}


def test_the_album_is_shared_by_every_track(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    make_two_tracks(editor)
    editor._seek(10)
    editor.metadata_edits["album"].textEdited.emit("easter_service")
    editor._seek(30)
    assert editor.metadata_edits["album"].text() == "easter_service"
    assert editor.session.album == "easter_service"
    editor.metadata_reverts["album"].click()
    assert editor.metadata_edits["album"].text().startswith("service_")
    assert editor.session.album is None


def test_metadata_is_restored_when_the_file_is_opened_again(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    make_two_tracks(editor)
    editor._seek(30)
    editor.metadata_edits["title"].textEdited.emit("my_title")
    path = editor.path
    editor.unload()
    assert not editor.metadata_edits["title"].isEnabled() and editor.metadata_edits["title"].text() == ""
    editor.load(path)
    qtbot.waitUntil(lambda: editor.duration > 0, timeout=10000)
    editor._seek(30)
    assert editor.metadata_edits["title"].text() == "my_title"


def test_defaults_come_from_the_project_config(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    window.project.config.set("metadata_titles", ["first_part"])
    window.edit_file(make_wav(tmp_path / "a.wav", 30))
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)
    editor = window.editor_view
    editor._seek(5)
    editor._track_start()
    editor._seek(10)
    editor._track_end()
    editor._seek(7)
    assert editor.metadata_edits["title"].text().startswith("first_part_")


def test_typing_in_a_field_does_not_trigger_the_shortcuts(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    make_two_tracks(editor)
    editor._seek(10)
    editor.activateWindow()
    qtbot.waitUntil(lambda: editor.window().isActiveWindow(), timeout=2000)
    field = editor.metadata_edits["artist"]
    field.setFocus()
    playhead = editor.timeline.playhead
    for key in (Qt.Key_J, Qt.Key_Space, Qt.Key_C, Qt.Key_D, Qt.Key_L):
        qtbot.keyClick(field, key)
    assert field.text() == "j cdl"
    assert not editor.is_playing
    assert editor.timeline.playhead == playhead
    assert editor.session.pending_track_start is None
    assert editor.session.tracks[0].metadata == {"artist": "j cdl"}


# --- exporting --------------------------------------------------------------------------

def test_export_needs_a_track_and_an_exports_folder(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    editor._refresh_edits()
    assert not editor.export_button.isEnabled()  # no tracks yet
    make_two_tracks(editor)
    assert editor.export_button.isEnabled()
    editor.exports_dir = None
    editor._refresh_edits()
    assert not editor.export_button.isEnabled()


def test_exporting_writes_the_tracks_and_marks_the_edits_exported(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    editor._seek(10)
    editor.metadata_edits["artist"].textEdited.emit("someone")
    editor.metadata_edits["album"].textEdited.emit("easter/service")

    editor.export_button.click()
    assert not editor.export_button.isEnabled() and not editor.back_button.isEnabled()  # busy
    qtbot.waitUntil(lambda: editor.session.exported, timeout=20000)
    assert editor.export_button.isEnabled() and editor.back_button.isEnabled()
    folder = tmp_path / "exports" / "easter_service"
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 2 and names[0].startswith("01_sermonette_") and names[1].startswith("02_announcements_")
    assert b"someone" in (folder / names[0]).read_bytes()[:2000]
    assert "Exported 2 tracks" in editor.status_label.text()
    assert json.loads((tmp_path / "service.wav.edits.json").read_text())["exported"] is True


def test_changing_the_edits_after_an_export_clears_the_flag(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    editor.export_button.click()
    qtbot.waitUntil(lambda: editor.session.exported, timeout=20000)
    editor._seek(10)
    editor.metadata_edits["artist"].textEdited.emit("someone")
    assert not editor.session.exported
    assert "exported" not in json.loads((tmp_path / "service.wav.edits.json").read_text())


def test_edits_made_during_an_export_are_not_marked_exported(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    editor._seek(10)
    editor.export_button.click()
    editor.metadata_edits["artist"].textEdited.emit("someone")  # before the result is handled
    qtbot.waitUntil(lambda: editor.export_button.isEnabled(), timeout=20000)
    assert not editor.session.exported
    assert "changed during the export" in editor.status_label.text()


def test_a_failed_export_is_reported(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    (tmp_path / "service.wav").unlink()
    editor.export_button.click()
    qtbot.waitUntil(lambda: "Could not export" in editor.status_label.text(), timeout=20000)
    assert editor.export_button.isEnabled() and not editor.session.exported


def test_save_and_exit_exports_the_tracks_then_asks_to_exit(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    with qtbot.waitSignal(editor.exit_requested, timeout=20000):
        editor.save_exit_button.click()
    assert editor.session.exported
    assert len(list((tmp_path / "exports").rglob("*.mp3"))) == 2


def test_save_and_exit_does_not_exit_when_the_export_fails(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    (tmp_path / "service.wav").unlink()
    with qtbot.assertNotEmitted(editor.exit_requested):
        editor.save_exit_button.click()
        qtbot.waitUntil(lambda: "Could not export" in editor.status_label.text(), timeout=20000)


def test_save_and_exit_with_no_tracks_exits_at_once(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    with qtbot.waitSignal(editor.exit_requested, timeout=1000):
        editor.save_exit_button.click()


def test_closing_the_file_waits_for_a_running_export(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path, seconds=60)
    editor.exports_dir = lambda: tmp_path / "exports"
    make_two_tracks(editor)
    editor.export_button.click()
    editor.unload()
    assert len(list((tmp_path / "exports").rglob("*.mp3"))) == 2  # finished before the file was let go
    assert not editor.export_button.isEnabled()


# --- temporary files are cleaned up when the project is closed ---------------------------

def make_service(project, name, exported):
    service = project.root / "recordings" / name
    service.mkdir(parents=True)
    make_wav(service / "source.wav", 3)
    (service / "full_service.mp3").write_bytes(b"mp3")
    from splitservice.edits import EditSession

    session = EditSession(3.0, service / "edits.json")
    session.track_start(0.5)
    session.track_end(2.0)
    if exported:
        session.mark_exported()
    return service


def test_closing_the_window_removes_the_temporary_files_of_exported_services_only(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    done = make_service(window.project, "service_20261220_100000", exported=True)
    pending = make_service(window.project, "service_20261227_100000", exported=False)
    window.close()
    assert [p.name for p in done.iterdir()] == ["full_service.mp3"]
    assert sorted(p.name for p in pending.iterdir()) == ["edits.json", "full_service.mp3", "source.wav"]


def test_opening_another_project_cleans_up_the_one_that_is_closed(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    old = make_service(window.project, "service_20261220_100000", exported=True)
    window.open_project(tmp_path / "event")
    assert [p.name for p in old.iterdir()] == ["full_service.mp3"]


def test_an_exported_service_that_is_open_in_the_editor_is_cleaned_up_on_close(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    service = make_service(window.project, "service_20261220_100000", exported=True)
    window.edit_file(service / "source.wav")
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)
    window.close()
    assert not (service / "source.wav").exists() and not (service / "edits.json").exists()


def test_the_window_exports_into_the_projects_exports_folder(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    window.edit_file(make_wav(tmp_path / "a.wav", 30))
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)
    editor = window.editor_view
    editor._seek(5)
    editor._track_start()
    editor._seek(10)
    editor._track_end()
    editor.export_button.click()
    qtbot.waitUntil(lambda: editor.session.exported, timeout=20000)
    assert len(list((window.project.root / "exports").rglob("01_sermonette_*.mp3"))) == 1
