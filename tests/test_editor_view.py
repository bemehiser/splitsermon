import numpy as np
import pytest
from fakes import FakePlayer
from PySide6.QtCore import QPoint, Qt

from splitsermon.app import MainWindow
from splitsermon.editor_view import EditorView
from splitsermon.mp3 import export_mp3
from splitsermon.project import Project
from splitsermon.wav import WavWriter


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
