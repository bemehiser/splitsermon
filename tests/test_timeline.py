import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QWheelEvent
from PySide6.QtWidgets import QApplication

from splitservice.peaks import PEAKS_PER_SECOND
from splitservice.timeline import MIN_SPAN_SECONDS, TimelineWidget


def make_timeline(qtbot, seconds=100, width=1000, level=8000):
    timeline = TimelineWidget()
    qtbot.addWidget(timeline)
    timeline.resize(width, 240)
    peaks = np.tile(np.array([[-level, level]], dtype=np.int16), (seconds * PEAKS_PER_SECOND, 1))
    timeline.set_audio(peaks, float(seconds))
    return timeline


def test_whole_recording_is_shown_at_first(qtbot):
    timeline = make_timeline(qtbot)
    assert (timeline.view_start, timeline.view_span) == (0, 100)
    assert timeline.time_at(500) == pytest.approx(50)
    assert timeline.x_at(25) == pytest.approx(250)


def test_zoom_keeps_the_anchor_under_the_cursor(qtbot):
    timeline = make_timeline(qtbot)
    x = timeline.x_at(30)
    timeline.zoom(4, anchor=30)
    assert timeline.view_span == pytest.approx(25)
    assert timeline.x_at(30) == pytest.approx(x)


def test_zoom_is_limited(qtbot):
    timeline = make_timeline(qtbot)
    timeline.zoom(1000, anchor=10)
    assert timeline.view_span == MIN_SPAN_SECONDS
    timeline.zoom(1 / 1000, anchor=10)
    assert timeline.view_span == 100 and timeline.view_start == 0


def test_view_cannot_scroll_past_the_ends(qtbot):
    timeline = make_timeline(qtbot)
    timeline.zoom(4)
    timeline.set_view_start(-5)
    assert timeline.view_start == 0
    timeline.set_view_start(500)
    assert timeline.view_start == pytest.approx(75)


def test_zoom_fit_shows_everything(qtbot):
    timeline = make_timeline(qtbot)
    timeline.zoom(8, anchor=70)
    timeline.zoom_fit()
    assert (timeline.view_start, timeline.view_span) == (0, 100)


def test_click_and_drag_move_the_playhead_and_request_a_seek(qtbot):
    timeline = make_timeline(qtbot)
    with qtbot.waitSignal(timeline.seek_requested) as signal:
        qtbot.mouseClick(timeline, Qt.LeftButton, pos=QPoint(250, 100))
    assert signal.args[0] == pytest.approx(25, abs=0.2)
    assert timeline.playhead == pytest.approx(25, abs=0.2)


def test_playhead_scrolls_into_view_when_following(qtbot):
    timeline = make_timeline(qtbot)
    timeline.zoom(10, anchor=5)  # shows about 0 to 10 seconds
    timeline.set_playhead(60, follow=True)
    assert timeline.view_start <= 60 <= timeline.view_start + timeline.view_span
    timeline.set_playhead(0, follow=False)
    assert timeline.view_start > 0  # not following, so the view stays


def test_mouse_wheel_zooms_around_the_cursor(qtbot):
    timeline = make_timeline(qtbot)
    anchor = timeline.time_at(300)
    event = QWheelEvent(
        QPointF(300, 100), QPointF(300, 100), QPoint(0, 0), QPoint(0, 120),
        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
    )
    QApplication.sendEvent(timeline, event)
    assert timeline.view_span < 100
    assert timeline.time_at(300) == pytest.approx(anchor)


def test_waveform_is_drawn(qtbot):
    timeline = make_timeline(qtbot)
    image = timeline.grab().toImage()
    wave_color = QColor("#4fc3f7").rgb()
    dpr = timeline.devicePixelRatio()
    y = int(120 * dpr)
    step = max(1, int(7 * dpr))
    assert any(image.pixel(x, y) == wave_color for x in range(0, image.width(), step))


def test_empty_timeline_draws_without_error(qtbot):
    timeline = TimelineWidget()
    qtbot.addWidget(timeline)
    timeline.resize(400, 200)
    timeline.grab()
    qtbot.mouseClick(timeline, Qt.LeftButton, pos=QPoint(10, 10))
    assert timeline.playhead == 0
