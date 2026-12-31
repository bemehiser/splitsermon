"""Zoomable, scrollable waveform with a time ruler and a playhead."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from splitservice.edits import Track
from splitservice.peaks import PEAKS_PER_SECOND


RULER_HEIGHT = 22
MIN_SPAN_SECONDS = 0.5
ZOOM_FACTOR = 1.5
TICK_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600)
MIN_TICK_PIXELS = 90
EDGE_GRAB_PIXELS = 6


def format_time(seconds: float) -> str:
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours:d}:{rest // 60:02d}:{rest % 60:02d}"


def reduce_peaks(peaks: np.ndarray, columns: int) -> tuple[np.ndarray, np.ndarray]:
    """Combine (min, max) peaks into `columns` (min, max) pairs; columns must not exceed len(peaks)."""
    starts = np.linspace(0, len(peaks), columns + 1).astype(int)[:-1]
    return np.minimum.reduceat(peaks[:, 0], starts), np.maximum.reduceat(peaks[:, 1], starts)


class TimelineWidget(QWidget):
    seek_requested = Signal(float)  # the user clicked or dragged to this time (seconds)
    view_changed = Signal()  # zoom or scroll changed
    edge_dragged = Signal(int, str, float)  # track index, "start" or "end", new time
    edge_drag_finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self.peaks = np.zeros((0, 2), dtype=np.int16)
        self.peaks_per_second = float(PEAKS_PER_SECOND)
        self.live = False  # showing a recording in progress: the view fits everything and cannot be moved
        self.duration = 0.0
        self.view_start = 0.0
        self.view_span = 1.0
        self.playhead = 0.0
        self.tracks: list[Track] = []
        self.selected_track: int | None = None
        self.pending_track_start: float | None = None
        self.pending_removal_start: float | None = None
        self._drag: tuple[int, str] | None = None
        self._columns_key = None  # which reduced columns are cached in _columns
        self._columns = None

    # --- data -----------------------------------------------------------
    def set_audio(self, peaks: np.ndarray, duration: float, peaks_per_second: float = PEAKS_PER_SECOND) -> None:
        self.live = False
        self._columns_key = None
        self.peaks = peaks
        self.peaks_per_second = peaks_per_second
        self.duration = duration
        self.playhead = 0.0
        self.view_start = 0.0
        self.view_span = max(duration, MIN_SPAN_SECONDS)
        self.view_changed.emit()
        self.update()

    def set_live(self, peaks: np.ndarray, duration: float, peaks_per_second: float) -> None:
        """Show a recording in progress: everything so far fits the view, the playhead is at the end."""
        self.set_audio(peaks, duration, peaks_per_second)
        self.live = True
        self.playhead = duration

    def clear(self) -> None:
        self.set_edits([], None, None, None)
        self.set_audio(np.zeros((0, 2), dtype=np.int16), 0.0)

    def set_edits(
        self,
        tracks: list[Track],
        selected: int | None,
        pending_track_start: float | None,
        pending_removal_start: float | None,
    ) -> None:
        self.tracks = tracks
        self.selected_track = selected
        self.pending_track_start = pending_track_start
        self.pending_removal_start = pending_removal_start
        self.update()

    def set_playhead(self, seconds: float, *, follow: bool = False) -> None:
        self.playhead = min(max(seconds, 0.0), self.duration)
        if follow and not self.view_start <= self.playhead <= self.view_start + self.view_span:
            self.set_view_start(self.playhead - self.view_span * 0.1)
        self.update()

    # --- view -----------------------------------------------------------
    @property
    def max_span(self) -> float:
        return max(self.duration, MIN_SPAN_SECONDS)

    def set_view_start(self, seconds: float) -> None:
        start = min(max(seconds, 0.0), max(self.max_span - self.view_span, 0.0))
        if start != self.view_start:
            self.view_start = start
            self.view_changed.emit()
            self.update()

    def zoom(self, factor: float, anchor: float | None = None) -> None:
        """Zoom by `factor` (>1 zooms in), keeping the time `anchor` at the same screen position."""
        if anchor is None:
            anchor = self.view_start + self.view_span / 2
        fraction = (anchor - self.view_start) / self.view_span
        span = min(max(self.view_span / factor, MIN_SPAN_SECONDS), self.max_span)
        self.view_span = span
        self.view_start = min(max(anchor - fraction * span, 0.0), max(self.max_span - span, 0.0))
        self.view_changed.emit()
        self.update()

    def zoom_in(self) -> None:
        self.zoom(ZOOM_FACTOR, self.playhead if self._playhead_visible() else None)

    def zoom_out(self) -> None:
        self.zoom(1 / ZOOM_FACTOR, self.playhead if self._playhead_visible() else None)

    def zoom_fit(self) -> None:
        self.view_span = self.max_span
        self.view_start = 0.0
        self.view_changed.emit()
        self.update()

    def _playhead_visible(self) -> bool:
        return self.view_start <= self.playhead <= self.view_start + self.view_span

    # --- coordinates ----------------------------------------------------
    def time_at(self, x: float) -> float:
        return self.view_start + x / max(self.width(), 1) * self.view_span

    def x_at(self, seconds: float) -> float:
        return (seconds - self.view_start) / self.view_span * self.width()

    # --- input ----------------------------------------------------------
    def edge_at(self, x: float) -> tuple[int, str] | None:
        """The track edge within grabbing distance of x, if any."""
        best = None
        for i, track in enumerate(self.tracks):
            for edge, seconds in (("start", track.start), ("end", track.end)):
                distance = abs(self.x_at(seconds) - x)
                if distance <= EDGE_GRAB_PIXELS and (best is None or distance < best[0]):
                    best = (distance, i, edge)
        return (best[1], best[2]) if best else None

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self.live:
            return
        self._drag = self.edge_at(event.position().x())
        if self._drag is None:
            self._seek_to(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if self.live:
            return
        x = event.position().x()
        if event.buttons() & Qt.LeftButton:
            if self._drag is not None:
                index, edge = self._drag
                self.edge_dragged.emit(index, edge, min(max(self.time_at(x), 0.0), self.duration))
            else:
                self._seek_to(x)
        else:
            self.setCursor(Qt.SizeHorCursor if self.edge_at(x) else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag is not None:
            self._drag = None
            self.edge_drag_finished.emit()

    def wheelEvent(self, event) -> None:
        if self.duration <= 0 or self.live:
            return
        steps = event.angleDelta().y() / 120
        if steps:
            self.zoom(ZOOM_FACTOR**steps, self.time_at(event.position().x()))
        event.accept()

    def _seek_to(self, x: float) -> None:
        if self.duration <= 0:
            return
        seconds = min(max(self.time_at(x), 0.0), self.duration)
        self.set_playhead(seconds)
        self.seek_requested.emit(seconds)

    # --- painting -------------------------------------------------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1e2530"))
        if self.duration <= 0:
            if not self.live:
                painter.setPen(QColor("#8a97a8"))
                painter.drawText(self.rect(), Qt.AlignCenter, "No audio loaded")
            return
        self._paint_tracks(painter)
        self._paint_waveform(painter)
        self._paint_ruler(painter)
        self._paint_edges(painter)
        x = self.x_at(self.playhead)
        if 0 <= x <= self.width():
            painter.setPen(QPen(QColor("#ff5252"), 2))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _paint_waveform(self, painter: QPainter) -> None:
        top = RULER_HEIGHT
        mid = top + (self.height() - top) / 2
        half = (self.height() - top) / 2
        painter.setPen(QPen(QColor("#3a4556"), 1))
        painter.drawLine(0, int(mid), self.width(), int(mid))

        rate = self.peaks_per_second
        first = max(int(self.view_start * rate), 0)
        last = min(int(np.ceil((self.view_start + self.view_span) * rate)), len(self.peaks))
        visible = self.peaks[first:last]
        if len(visible) == 0:
            return
        columns = min(self.width(), len(visible))
        # Reducing millions of peaks is slow when zoomed out, and the playhead repaints often.
        key = (id(self.peaks), len(self.peaks), first, last, columns)
        if self._columns_key != key:
            lows, highs = reduce_peaks(visible, columns)
            self._columns, self._columns_key = (lows / 32768, highs / 32768), key
        lows, highs = self._columns
        step = self.width() / columns
        offset = (first / rate - self.view_start) / self.view_span * self.width()
        painter.setPen(QPen(QColor("#4fc3f7"), max(1.0, step), Qt.SolidLine, Qt.FlatCap))
        for i in range(columns):
            x = offset + i * step + step / 2
            painter.drawLine(int(x), int(mid - highs[i] * half), int(x), int(mid - lows[i] * half) + 1)

    def _paint_tracks(self, painter: QPainter) -> None:
        height = self.height() - RULER_HEIGHT
        for i, track in enumerate(self.tracks):
            color = QColor("#66bb6a")
            color.setAlpha(90 if i == self.selected_track else 45)
            painter.fillRect(QRectF(self.x_at(track.start), RULER_HEIGHT, self.x_at(track.end) - self.x_at(track.start), height), color)
            for a, b in track.removed:
                rect = QRectF(self.x_at(a), RULER_HEIGHT, self.x_at(b) - self.x_at(a), height)
                painter.fillRect(rect, QColor("#1e2530"))
                painter.fillRect(rect, QBrush(QColor("#ef5350"), Qt.BDiagPattern))

    def _paint_edges(self, painter: QPainter) -> None:
        for track in self.tracks:
            for seconds, color in ((track.start, "#66bb6a"), (track.end, "#ffa726")):
                x = self.x_at(seconds)
                painter.setPen(QPen(QColor(color), 3))
                painter.drawLine(QPointF(x, RULER_HEIGHT), QPointF(x, self.height()))
        for seconds, color in ((self.pending_track_start, "#ffee58"), (self.pending_removal_start, "#ec407a")):
            if seconds is not None:
                x = self.x_at(seconds)
                painter.setPen(QPen(QColor(color), 2, Qt.DashLine))
                painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _paint_ruler(self, painter: QPainter) -> None:
        painter.fillRect(0, 0, self.width(), RULER_HEIGHT, QColor("#151a22"))
        pixels_per_second = self.width() / self.view_span
        step = next((s for s in TICK_STEPS if s * pixels_per_second >= MIN_TICK_PIXELS), TICK_STEPS[-1])
        painter.setPen(QColor("#8a97a8"))
        tick = int(self.view_start // step) * step
        while tick <= self.view_start + self.view_span:
            x = int(self.x_at(tick))
            if x >= 0:
                painter.drawLine(x, RULER_HEIGHT - 6, x, RULER_HEIGHT)
                painter.drawText(x + 3, RULER_HEIGHT - 8, format_time(tick))
            tick += step
