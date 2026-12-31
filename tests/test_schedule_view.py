from datetime import datetime, timedelta

import numpy as np
from fakes import FakePlayer, FakeStream
from PySide6.QtCore import QTime

from splitservice.app import MainWindow
from splitservice.project import Project
from splitservice.schedule_panel import to_qdatetime

START_CLOCK = datetime(2026, 12, 30, 9, 0, 30)


class Clock:
    def __init__(self, value=START_CLOCK):
        self.value = value

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


def make_window(qtbot, tmp_path):
    clock = Clock()
    streams = []

    def open_stream(**kwargs):
        streams.append(FakeStream(**kwargs))
        return streams[-1]

    window = MainWindow(
        Project(tmp_path / "church"),
        tmp_path / "user",
        input_settings=lambda: (16000, 2),
        open_stream=open_stream,
        player_factory=FakePlayer,
        now=clock,
    )
    qtbot.addWidget(window)
    window.show()
    return window, clock, streams


def arm(window, start, stop=None, length=None):
    """Fill in the schedule fields like a user would and press Set schedule."""
    view = window.recording_view
    view.schedule_button.click()
    panel = view.schedule_panel
    panel.start_edit.setDateTime(to_qdatetime(start))
    if stop is not None:
        panel.stop_combo.setCurrentIndex(panel.stop_combo.findData("at"))
        panel.stop_at_edit.setDateTime(to_qdatetime(stop))
    if length is not None:
        panel.stop_combo.setCurrentIndex(panel.stop_combo.findData("after"))
        panel.length_edit.setTime(QTime(length // 60, length % 60))
    panel.set_button.click()


def test_schedule_fields_appear_when_button_is_clicked(qtbot, tmp_path):
    window, clock, _ = make_window(qtbot, tmp_path)
    view = window.recording_view
    assert not view.schedule_panel.isVisible()
    view.schedule_button.click()
    assert view.schedule_panel.isVisible()
    assert view.schedule_panel.start_edit.isVisible()
    assert not view.schedule_panel.length_edit.isVisible()
    assert not view.schedule_panel.stop_at_edit.isVisible()
    # the default start is in the future
    assert view.schedule_panel.build_schedule().validate(clock()) is None


def test_stop_fields_follow_the_stop_choice(qtbot, tmp_path):
    window, _, _ = make_window(qtbot, tmp_path)
    panel = window.recording_view.schedule_panel
    window.recording_view.schedule_button.click()
    panel.stop_combo.setCurrentIndex(panel.stop_combo.findData("after"))
    assert panel.length_edit.isVisible() and not panel.stop_at_edit.isVisible()
    panel.stop_combo.setCurrentIndex(panel.stop_combo.findData("at"))
    assert panel.stop_at_edit.isVisible() and not panel.length_edit.isVisible()


def test_past_start_is_rejected_with_a_message(qtbot, tmp_path):
    window, clock, _ = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() - timedelta(minutes=10))
    assert view._schedule is None
    assert "future" in view.schedule_panel.error_label.text()
    assert window.paths_panel.isEnabled()


def test_recording_starts_automatically_at_the_scheduled_time(qtbot, tmp_path):
    window, clock, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() + timedelta(minutes=10))

    assert not view.is_recording
    assert "starts in 0:09:" in view.schedule_label.text()
    assert not window.paths_panel.isEnabled()  # locked while waiting
    assert view.schedule_panel.set_button.text() == "Cancel schedule"

    clock.advance(minutes=5)
    qtbot.wait(300)
    assert not view.is_recording
    assert "starts in 0:04:" in view.schedule_label.text()

    clock.advance(minutes=6)
    qtbot.waitUntil(lambda: view.is_recording)
    assert not window.paths_panel.isEnabled()  # never unlocked in between
    assert not view.schedule_panel.isVisible()
    assert not view.schedule_button.isChecked()
    assert view._schedule is None
    view.abort_recording()  # otherwise closing the window at teardown asks for confirmation


def test_cancelling_the_schedule_prevents_the_recording(qtbot, tmp_path):
    window, clock, _ = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() + timedelta(minutes=10))
    view.schedule_panel.set_button.click()  # now says "Cancel schedule"
    assert view._schedule is None
    assert view.schedule_label.text() == ""
    assert window.paths_panel.isEnabled()

    clock.advance(minutes=20)
    qtbot.wait(400)
    assert not view.is_recording


def test_unchecking_the_schedule_button_cancels_it(qtbot, tmp_path):
    window, clock, _ = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() + timedelta(minutes=10))
    view.schedule_button.click()
    assert view._schedule is None
    assert not view.schedule_panel.isVisible()
    assert window.paths_panel.isEnabled()


def test_max_length_stops_the_recording(qtbot, tmp_path):
    window, clock, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() + timedelta(minutes=1), length=90)
    clock.advance(minutes=1)
    qtbot.waitUntil(lambda: view.is_recording)
    streams[0].feed(np.zeros((16000, 2), dtype=np.int16))
    assert view._stop_deadline == clock() + timedelta(minutes=90)
    qtbot.waitUntil(lambda: "stops automatically in 1:30:" in view.schedule_label.text())

    clock.advance(minutes=89)
    qtbot.wait(300)
    assert view.is_recording

    with qtbot.waitSignal(view.service_saved, timeout=20000):
        clock.advance(minutes=2)
    assert not view.is_recording
    assert view.schedule_label.text() == ""
    assert list((window.project.root / "recordings").glob("service_*/full_service.mp3"))


def test_stop_time_stops_the_recording(qtbot, tmp_path):
    window, clock, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    start = clock() + timedelta(minutes=1)
    arm(window, start, stop=start + timedelta(hours=1))
    clock.advance(minutes=1)
    qtbot.waitUntil(lambda: view.is_recording)
    streams[0].feed(np.zeros((16000, 2), dtype=np.int16))

    with qtbot.waitSignal(view.service_saved, timeout=20000):
        clock.advance(hours=1)
    assert not view.is_recording

def test_the_automatic_stop_can_be_cancelled_to_keep_recording(qtbot, tmp_path):
    window, clock, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    assert not view.keep_recording_button.isVisible()
    arm(window, clock() + timedelta(minutes=1), length=90)
    clock.advance(minutes=1)
    qtbot.waitUntil(lambda: view.is_recording)
    streams[0].feed(np.zeros((16000, 2), dtype=np.int16))
    assert view.keep_recording_button.isVisible()

    view.keep_recording_button.click()
    assert not view.keep_recording_button.isVisible()
    assert view._stop_deadline is None
    clock.advance(minutes=120)  # well past the original stop time
    qtbot.wait(300)
    assert view.is_recording

    with qtbot.waitSignal(view.service_saved, timeout=20000):
        view.record_button.click()  # a manual stop still works
    assert not view.is_recording
    assert view.schedule_label.text() == ""


def test_the_keep_recording_button_is_only_shown_when_there_is_an_automatic_stop(qtbot, tmp_path):
    window, clock, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() + timedelta(minutes=1))  # no stop time
    clock.advance(minutes=1)
    qtbot.waitUntil(lambda: view.is_recording)
    assert not view.keep_recording_button.isVisible()
    view.abort_recording()


def test_scheduled_start_is_skipped_if_already_recording(qtbot, tmp_path):
    window, clock, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    arm(window, clock() + timedelta(minutes=1))
    view.record_button.click()  # started by hand first
    assert view.is_recording
    clock.advance(minutes=2)
    qtbot.waitUntil(lambda: "skipped" in view.status_label.text())
    assert len(streams) == 1
    assert view.is_recording
    assert not window.paths_panel.isEnabled()  # still recording
    view.abort_recording()
