import json
import threading

import numpy as np
import pytest
from fakes import FakePlayer
from PySide6.QtCore import QPoint, Qt

from splitservice.app import MainWindow
from splitservice.autoedit import AutoEditResult
from splitservice.config import Config
from splitservice.edits import Track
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


# --- auto-edit ---------------------------------------------------------------------------

def make_auto_editor(qtbot, tmp_path, analyser, seconds=60):
    editor = EditorView(player_factory=FakePlayer, analyser=analyser)
    qtbot.addWidget(editor)
    editor.resize(900, 500)
    editor.show()
    editor.load(make_wav(tmp_path / "service.wav", seconds))
    qtbot.waitUntil(lambda: editor.duration > 0, timeout=10000)
    return editor


def fake_result(**changes):
    values = dict(
        pattern=3,
        tracks=[Track(5, 20), Track(25, 30), Track(35, 50), Track(52, 58)],
        confidence=0.9,
        labels=["sermonette", "announcements", "sermon", "local_announcements"],
    )
    return AutoEditResult(**{**values, **changes})


def test_the_auto_edit_button_needs_audio(qtbot, tmp_path):
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    assert not editor.auto_edit_button.isEnabled()
    editor = make_auto_editor(qtbot, tmp_path, lambda *a, **k: fake_result())
    assert editor.auto_edit_button.isEnabled()


def test_auto_edit_creates_the_tracks_and_says_what_it_decided(qtbot, tmp_path):
    editor = make_auto_editor(qtbot, tmp_path, lambda *a, **k: fake_result())
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: len(editor.session.tracks) == 4, timeout=10000)
    assert editor.track_list.count() == 4
    assert [(t.start, t.end) for t in editor.session.tracks] == [(5, 20), (25, 30), (35, 50), (52, 58)]
    assert editor.status_label.text() == "Matched pattern 3. Created 4 tracks. Confidence: high."
    assert editor.auto_edit_button.isEnabled() and editor.export_button.isEnabled() is False  # no exports folder
    assert editor.timeline.playhead == 5
    assert json.loads((tmp_path / "service.wav.edits.json").read_text())["tracks"][3]["start"] == 52


def test_auto_edit_is_one_undo_step_and_replaces_the_tracks_the_user_made(qtbot, tmp_path):
    editor = make_auto_editor(qtbot, tmp_path, lambda *a, **k: fake_result())
    make_two_tracks(editor)
    before = [(t.start, t.end) for t in editor.session.tracks]
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: len(editor.session.tracks) == 4, timeout=10000)
    editor.undo_button.click()
    assert [(t.start, t.end) for t in editor.session.tracks] == before
    assert editor.track_list.count() == 2


def test_the_edit_buttons_wait_while_auto_edit_runs_and_progress_is_shown(qtbot, tmp_path):
    proceed = threading.Event()

    def analyser(path, progress, **kwargs):
        progress(0.4, "Finding the songs...")
        proceed.wait(10)
        return fake_result()

    editor = make_auto_editor(qtbot, tmp_path, analyser)
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: "40%" in editor.status_label.text(), timeout=10000)
    assert editor.status_label.text().startswith("Analysing audio... 40%")
    assert not any(button.isEnabled() for button in editor.edit_buttons)
    assert not editor.back_button.isEnabled() and not editor.save_exit_button.isEnabled()
    proceed.set()
    qtbot.waitUntil(lambda: len(editor.session.tracks) == 4, timeout=10000)
    assert editor.auto_edit_button.isEnabled() and editor.back_button.isEnabled()
    assert editor.undo_button.isEnabled() and not editor.redo_button.isEnabled()


def test_the_fourth_track_is_titled_local_announcements_even_when_the_config_has_three_titles(qtbot, tmp_path):
    config = Config(tmp_path / "config.json")
    config.set("metadata_titles", ["sermonette", "announcements", "sermon"])
    editor = EditorView(player_factory=FakePlayer, config=config, analyser=lambda *a, **k: fake_result())
    qtbot.addWidget(editor)
    editor.show()
    editor.load(make_wav(tmp_path / "service.wav", 60))
    qtbot.waitUntil(lambda: editor.duration > 0, timeout=10000)
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: len(editor.session.tracks) == 4, timeout=10000)
    editor._seek(53)
    assert editor.metadata_edits["title"].text().startswith("local_announcements_")
    editor._seek(6)
    assert editor.metadata_edits["title"].text().startswith("sermonette_")


def test_doubtful_tracks_are_flagged_in_the_list_and_named_in_the_status_line(qtbot, tmp_path):
    result = fake_result(confidence=0.6, doubtful={2}, notes=["The sermon is 38 min, shorter than usual."])
    editor = make_auto_editor(qtbot, tmp_path, lambda *a, **k: result)
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: len(editor.session.tracks) == 4, timeout=10000)
    assert [editor.track_list.item(i).text().endswith("please check") for i in range(4)] == [False, False, True, False]
    assert "Confidence: medium." in editor.status_label.text()
    assert "Please check track 3 (sermon)." in editor.status_label.text()
    assert "The sermon is 38 min, shorter than usual." in editor.status_label.text()
    editor._seek(36)
    editor.session.resize_track(2, "end", 49)  # once the user changes the track it is no longer flagged
    editor._refresh_edits()
    assert not editor.track_list.item(2).text().endswith("please check")


def test_when_nothing_fits_no_tracks_are_made_and_the_reason_is_shown(qtbot, tmp_path):
    result = AutoEditResult(0, [], 0.0, ["Could not find the sermon in this recording."])
    editor = make_auto_editor(qtbot, tmp_path, lambda *a, **k: result)
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: "created no tracks" in editor.status_label.text(), timeout=10000)
    assert "Could not find the sermon" in editor.status_label.text()
    assert editor.session.tracks == [] and not editor.session.can_undo
    assert editor.auto_edit_button.isEnabled()


def test_a_failed_auto_edit_is_reported(qtbot, tmp_path):
    def analyser(*args, **kwargs):
        raise RuntimeError("the model file is missing")

    editor = make_auto_editor(qtbot, tmp_path, analyser)
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: "could not analyse" in editor.status_label.text(), timeout=10000)
    assert "the model file is missing" in editor.status_label.text()
    assert editor.auto_edit_button.isEnabled()


def test_closing_the_file_stops_a_running_auto_edit(qtbot, tmp_path):
    started = threading.Event()

    def analyser(path, progress, **kwargs):
        started.set()
        for _ in range(500):
            progress(0.1, "working")  # the editor stops the analysis by raising from here
            threading.Event().wait(0.01)
        return fake_result()

    editor = make_auto_editor(qtbot, tmp_path, analyser)
    editor.auto_edit_button.click()
    assert started.wait(10)
    editor.unload()
    assert editor.session is None and not editor._auto_worker.isRunning()
    qtbot.wait(50)
    assert editor.status_label.text() == "Open a recording to edit it."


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
    done = make_service(window.project, "service_20261220T100000Z", exported=True)
    pending = make_service(window.project, "service_20261227T100000Z", exported=False)
    window.close()
    assert [p.name for p in done.iterdir()] == ["full_service.mp3"]
    assert sorted(p.name for p in pending.iterdir()) == ["edits.json", "full_service.mp3", "source.wav"]


def test_opening_another_project_cleans_up_the_one_that_is_closed(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    old = make_service(window.project, "service_20261220T100000Z", exported=True)
    window.open_project(tmp_path / "event")
    assert [p.name for p in old.iterdir()] == ["full_service.mp3"]


def test_an_exported_service_that_is_open_in_the_editor_is_cleaned_up_on_close(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    service = make_service(window.project, "service_20261220T100000Z", exported=True)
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


# --- voices ------------------------------------------------------------------------------

def make_voice_editor(qtbot, tmp_path, identifier=None, saver=None, saved=True, recognition=True):
    """An editor with the four fake tracks of auto-edit and, when saved, one voice in the project's database."""
    from splitservice.voices import VoiceDatabase

    config = Config(tmp_path / "config.json")
    config.set("speaker_recognition", recognition)
    if saved:
        VoiceDatabase(tmp_path / "voices.db").add_stamps("Mr. Smith", np.ones((1, 256), dtype=np.float32))
    editor = EditorView(
        player_factory=FakePlayer, config=config, analyser=lambda *a, **k: fake_result(),
        identifier=identifier or (lambda *a: None), voice_saver=saver or (lambda *a: 3),
    )
    qtbot.addWidget(editor)
    editor.resize(900, 500)
    editor.show()
    editor.load(make_wav(tmp_path / "service.wav", 60))
    qtbot.waitUntil(lambda: editor.duration > 0, timeout=10000)
    editor.auto_edit_button.click()
    qtbot.waitUntil(lambda: len(editor.session.tracks) == 4, timeout=10000)
    return editor


def test_auto_edit_fills_in_the_artist_of_a_track_with_a_saved_voice(qtbot, tmp_path):
    seen = []

    def identifier(path, track, database, threshold, margin):
        seen.append((path, threshold, margin))
        return "Mr. Smith" if track.start == 35 else None

    editor = make_voice_editor(qtbot, tmp_path, identifier)
    editor._seek(36)
    assert editor.metadata_edits["artist"].text() == "Mr. Smith"
    editor._seek(6)
    assert editor.metadata_edits["artist"].text() == ""
    assert "Track 3 sounds like Mr. Smith." in editor.status_label.text()
    assert seen[0] == (tmp_path / "service.wav", 0.6, 0.1) and len(seen) == 4


def test_auto_edit_does_not_listen_for_voices_when_none_is_saved_or_recognition_is_off(qtbot, tmp_path):
    def identifier(*args):
        raise AssertionError("should not be called")

    make_voice_editor(qtbot, tmp_path, identifier, saved=False)
    (tmp_path / "other").mkdir()
    make_voice_editor(qtbot, tmp_path / "other", identifier, recognition=False)


def test_a_problem_with_voice_recognition_does_not_stop_auto_edit(qtbot, tmp_path):
    def identifier(*args):
        raise RuntimeError("model missing")

    editor = make_voice_editor(qtbot, tmp_path, identifier)
    assert len(editor.session.tracks) == 4
    assert "Speaker recognition did not work. model missing" in editor.status_label.text()


def test_save_voice_needs_an_artist_and_remembers_the_voice_under_that_name(qtbot, tmp_path):
    calls = []
    editor = make_voice_editor(qtbot, tmp_path, saver=lambda *args: calls.append(args) or 3)
    editor._seek(36)
    assert not editor.save_voice_button.isEnabled()
    editor.metadata_edits["artist"].setText("Mr. Jones")
    editor.metadata_edits["artist"].textEdited.emit("Mr. Jones")
    assert editor.save_voice_button.isEnabled()
    editor.save_voice_button.click()
    path, track, name, database, source = calls[0]
    assert (path, (track.start, track.end), name, database.path, source) == (
        tmp_path / "service.wav", (35, 50), "Mr. Jones", tmp_path / "voices.db", tmp_path.name,
    )
    assert editor.status_label.text() == "Saved 3 samples of the voice of Mr. Jones."


def test_save_voice_says_why_it_failed(qtbot, tmp_path):
    from splitservice.voices import VoiceError

    def saver(*args):
        raise VoiceError("There is not enough speech on this track to save a voice.")

    editor = make_voice_editor(qtbot, tmp_path, saver=saver)
    editor._seek(36)
    editor.metadata_edits["artist"].setText("X")
    editor.metadata_edits["artist"].textEdited.emit("X")
    editor.save_voice_button.click()
    assert editor.status_label.text() == "There is not enough speech on this track to save a voice."


def test_identify_speaker_fills_in_a_blank_artist_as_an_edit_that_can_be_undone(qtbot, tmp_path):
    editor = make_voice_editor(qtbot, tmp_path, identifier=lambda *a: "Mr. Smith")
    editor.session.set_metadata(0, "artist", None)
    editor._seek(36)
    assert editor.metadata_edits["artist"].text() == "Mr. Smith"  # auto-edit had already done it
    editor._seek(6)
    editor.identify_button.click()
    assert editor.metadata_edits["artist"].text() == "Mr. Smith"
    assert editor.status_label.text() == "The voice is Mr. Smith."
    editor.undo_button.click()
    assert editor.metadata_edits["artist"].text() == ""


def test_identify_speaker_does_not_overwrite_an_artist_the_user_typed(qtbot, tmp_path):
    editor = make_voice_editor(qtbot, tmp_path, identifier=lambda *a: "Mr. Smith")
    editor._seek(6)
    editor.metadata_edits["artist"].setText("Mr. Jones")
    editor.metadata_edits["artist"].textEdited.emit("Mr. Jones")
    editor.identify_button.click()
    assert editor.metadata_edits["artist"].text() == "Mr. Jones"
    assert "sounds like Mr. Smith, but the Artist is Mr. Jones" in editor.status_label.text()


def test_identify_speaker_reports_when_it_is_not_sure_or_has_nothing_to_go_on(qtbot, tmp_path):
    editor = make_voice_editor(qtbot, tmp_path, identifier=lambda *a: None)
    editor._seek(6)
    editor.identify_button.click()
    assert editor.status_label.text() == "Could not tell whose voice this is."
    editor._seek(31)  # between tracks
    editor.identify_button.click()
    assert editor.status_label.text() == "Move the playhead onto a track first."
    (tmp_path / "other").mkdir()
    editor = make_voice_editor(qtbot, tmp_path / "other", saved=False)
    editor._seek(6)
    editor.identify_button.click()
    assert editor.status_label.text().startswith("No voice is saved yet.")


def test_manage_voices_renames_and_deletes_saved_voices(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from splitservice.voices import VoiceDatabase
    from splitservice.voices_dialog import VoicesDialog

    database = VoiceDatabase(tmp_path / "voices.db")
    database.add_stamps("Mr. Smith", np.ones((2, 256), dtype=np.float32))
    database.add_stamps("Ana", np.ones((1, 256), dtype=np.float32))
    dialog = VoicesDialog(database)
    qtbot.addWidget(dialog)
    assert [dialog.voice_list.item(i).text() for i in range(2)] == ["Ana   (1 sample)", "Mr. Smith   (2 samples)"]
    assert not dialog.rename_button.isEnabled()
    dialog.voice_list.setCurrentRow(0)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Anna", True))
    dialog.rename_button.click()
    assert [s.name for s in database.speakers()] == ["Anna", "Mr. Smith"]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    dialog.voice_list.setCurrentRow(1)
    dialog.delete_button.click()
    assert [s.name for s in database.speakers()] == ["Anna"]


def test_the_manage_voices_button_opens_the_dialog(qtbot, tmp_path, monkeypatch):
    from splitservice.voices_dialog import VoicesDialog

    opened = []
    monkeypatch.setattr(VoicesDialog, "exec", lambda self: opened.append(self.database.path))
    editor = make_voice_editor(qtbot, tmp_path)
    editor.manage_voices_button.click()
    assert opened == [tmp_path / "voices.db"]
