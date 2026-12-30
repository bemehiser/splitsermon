import json

import numpy as np
import pytest
from fakes import FakePlayer
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from splitsermon.editor_view import EditorView
from splitsermon.wav import WavWriter


def make_editor(qtbot, tmp_path, seconds=60, name="service.wav"):
    path = tmp_path / name
    if not path.exists():
        writer = WavWriter(path, 8000, 1)
        writer.write(np.full((seconds * 8000, 1), 3000, dtype=np.int16))
        writer.close()
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    editor.resize(1000, 700)
    editor.show()
    editor.load(path)
    qtbot.waitUntil(lambda: editor.session is not None, timeout=10000)
    return editor


def goto(editor, seconds):
    editor._seek(seconds)


def make_track(editor, start, end):
    goto(editor, start)
    editor.track_start_button.click()
    goto(editor, end)
    editor.track_end_button.click()


def spans(editor):
    return [(round(t.start, 2), round(t.end, 2)) for t in editor.session.tracks]


def mouse(widget, kind, x, buttons=Qt.LeftButton):
    button = Qt.LeftButton if kind != QEvent.MouseMove else Qt.NoButton
    event = QMouseEvent(kind, QPointF(x, 100), QPointF(x, 100), button, buttons, Qt.NoModifier)
    QApplication.sendEvent(widget, event)


def test_buttons_create_a_track_and_show_it_in_the_list(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    goto(editor, 10)
    editor.track_start_button.click()
    assert "Track start marked at 0:00:10" in editor.status_label.text()
    assert editor.timeline.pending_track_start == pytest.approx(10)

    goto(editor, 25)
    editor.track_end_button.click()
    assert spans(editor) == [(10, 25)]
    assert "Track 1 created, 0:00:15 long" in editor.status_label.text()
    assert editor.timeline.pending_track_start is None
    assert editor.track_list.count() == 1
    assert "0:00:10 to 0:00:25" in editor.track_list.item(0).text()
    assert editor.timeline.tracks == editor.session.tracks


def test_refused_edits_explain_themselves(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    goto(editor, 5)
    editor.track_end_button.click()
    assert "Mark the start" in editor.status_label.text()

    make_track(editor, 10, 20)
    goto(editor, 15)
    editor.track_start_button.click()
    assert "inside track 1" in editor.status_label.text()

    goto(editor, 40)
    editor.delete_button.click()
    assert "inside the track you want to delete" in editor.status_label.text()
    goto(editor, 40)
    editor.remove_start_button.click()
    assert "inside a track" in editor.status_label.text()
    assert len(editor.session.tracks) == 1


def test_removing_and_restoring_a_section(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    make_track(editor, 10, 50)
    goto(editor, 20)
    editor.remove_start_button.click()
    assert "Removal start marked" in editor.status_label.text()
    assert editor.timeline.pending_removal_start == pytest.approx(20)
    goto(editor, 30)
    editor.remove_end_button.click()
    assert editor.session.tracks[0].removed == [(20, 30)]
    assert "1 removed" in editor.track_list.item(0).text()
    assert "0:00:30 long" in editor.track_list.item(0).text()

    goto(editor, 25)
    editor.restore_button.click()
    assert editor.session.tracks[0].removed == []
    assert "0:00:40 long" in editor.track_list.item(0).text()


def test_delete_track_at_the_playhead_and_undo(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    make_track(editor, 5, 15)
    make_track(editor, 30, 45)
    assert not editor.redo_button.isEnabled()
    goto(editor, 35)
    editor.delete_button.click()
    assert spans(editor) == [(5, 15)]
    assert editor.track_list.count() == 1

    editor.undo_button.click()
    assert spans(editor) == [(5, 15), (30, 45)]
    assert editor.redo_button.isEnabled()
    editor.redo_button.click()
    assert spans(editor) == [(5, 15)]
    editor.undo_button.click()
    editor.undo_button.click()
    editor.undo_button.click()
    assert editor.session.tracks == [] and not editor.undo_button.isEnabled()


def test_the_track_under_the_playhead_is_selected_and_the_list_jumps(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    make_track(editor, 5, 15)
    make_track(editor, 30, 45)
    goto(editor, 40)
    assert editor.track_list.currentRow() == 1
    assert editor.timeline.selected_track == 1
    goto(editor, 20)
    assert editor.track_list.currentRow() == -1
    assert editor.timeline.selected_track is None

    qtbot.mouseClick(
        editor.track_list.viewport(), Qt.LeftButton, pos=editor.track_list.visualItemRect(editor.track_list.item(0)).center()
    )
    assert editor.timeline.playhead == pytest.approx(5)
    assert editor._player.seeks[-1] == pytest.approx(5)
    assert editor.track_list.currentRow() == 0


def test_dragging_a_track_edge_resizes_it_as_one_undo_step(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    timeline = editor.timeline
    make_track(editor, 10, 20)
    end_x = timeline.x_at(20)
    target = timeline.x_at(32)
    assert timeline.edge_at(end_x) == (0, "end")

    mouse(timeline, QEvent.MouseButtonPress, end_x)
    for x in (end_x + 20, target - 10, target):
        mouse(timeline, QEvent.MouseMove, x)
    mouse(timeline, QEvent.MouseButtonRelease, target, buttons=Qt.NoButton)

    assert spans(editor)[0][0] == 10
    assert spans(editor)[0][1] == pytest.approx(32, abs=0.1)
    assert timeline.playhead == pytest.approx(20, abs=0.1)  # dragging an edge does not move the playhead

    editor.undo_button.click()
    assert spans(editor) == [(10, 20)]


def test_dragging_the_start_edge_earlier_extends_the_track(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    timeline = editor.timeline
    make_track(editor, 30, 40)
    start_x = timeline.x_at(30)
    mouse(timeline, QEvent.MouseButtonPress, start_x)
    mouse(timeline, QEvent.MouseMove, timeline.x_at(12))
    mouse(timeline, QEvent.MouseButtonRelease, timeline.x_at(12), buttons=Qt.NoButton)
    assert spans(editor)[0][0] == pytest.approx(12, abs=0.1)


def test_pressing_away_from_an_edge_still_moves_the_playhead(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    make_track(editor, 10, 20)
    assert editor.timeline.edge_at(editor.timeline.x_at(40)) is None
    mouse(editor.timeline, QEvent.MouseButtonPress, editor.timeline.x_at(40))
    mouse(editor.timeline, QEvent.MouseButtonRelease, editor.timeline.x_at(40), buttons=Qt.NoButton)
    assert editor.timeline.playhead == pytest.approx(40, abs=0.1)
    assert spans(editor) == [(10, 20)]


def test_edits_are_saved_next_to_the_audio_and_restored(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    make_track(editor, 10, 50)
    goto(editor, 20)
    editor.remove_start_button.click()
    goto(editor, 30)
    editor.remove_end_button.click()

    saved = json.loads((tmp_path / "service.wav.edits.json").read_text())
    assert saved["tracks"] == [{"start": 10, "end": 50, "removed": [[20, 30]]}]

    again = make_editor(qtbot, tmp_path)
    assert spans(again) == [(10, 50)]
    assert again.session.tracks[0].removed == [(20, 30)]
    assert "Restored 1 track" in again.status_label.text()
    assert again.track_list.count() == 1


def test_a_service_source_file_saves_edits_json(qtbot, tmp_path):
    service = tmp_path / "service_20261230_100000"
    service.mkdir()
    editor = make_editor(qtbot, service, name="source.wav")
    make_track(editor, 1, 5)
    assert (service / "edits.json").exists()


def test_edit_buttons_are_off_until_audio_is_loaded_and_after_unload(qtbot, tmp_path):
    editor = EditorView(player_factory=FakePlayer)
    qtbot.addWidget(editor)
    assert not any(button.isEnabled() for button in editor.edit_buttons)
    editor = make_editor(qtbot, tmp_path)
    assert editor.track_start_button.isEnabled()
    assert not editor.undo_button.isEnabled()  # nothing to undo yet
    editor.unload()
    assert not any(button.isEnabled() for button in editor.edit_buttons)
    assert editor.session is None and editor.track_list.count() == 0


def test_tracks_and_removed_sections_are_drawn(qtbot, tmp_path):
    editor = make_editor(qtbot, tmp_path)
    make_track(editor, 10, 50)
    goto(editor, 20)
    editor.remove_start_button.click()
    goto(editor, 30)
    editor.remove_end_button.click()
    timeline = editor.timeline
    image = timeline.grab().toImage()
    dpr = timeline.devicePixelRatio()
    y = int((timeline.height() - 4) * dpr)  # near the bottom, below the waveform
    outside = image.pixelColor(int(timeline.x_at(5) * dpr), y)
    inside = image.pixelColor(int(timeline.x_at(40) * dpr), y)
    removed = image.pixelColor(int(timeline.x_at(25) * dpr), y)
    assert inside != outside
    assert removed != inside
