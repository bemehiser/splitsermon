"""The editing view: waveform timeline, playback, zoom, edit controls and track metadata."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)

from splitservice.config import DEFAULTS, Config
from splitservice.edits import EditError, EditSession, Track, edits_path_for
from splitservice.export import export_tracks, safe_name
from splitservice.metadata import default_metadata, effective_metadata, service_datetime
from splitservice.peaks import compute_peaks
from splitservice.player import QtPlayer
from splitservice.timeline import TimelineWidget, format_time
from splitservice.widgets import make_revert_button

END_OF_AUDIO_TOLERANCE = 0.05  # seconds
NUDGE_FRACTION = 0.01  # arrow keys move the playhead by this fraction of the visible span


class PeaksWorker(QThread):
    """Decodes the waveform off the UI thread."""

    loaded = Signal(object, object, float)  # path, peaks, duration
    failed = Signal(object, str)  # path, message

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path

    def run(self) -> None:
        try:
            peaks, duration = compute_peaks(self.path)
        except Exception as exc:
            self.failed.emit(self.path, str(exc))
        else:
            self.loaded.emit(self.path, peaks, duration)


class ExportWorker(QThread):
    """Encodes the tracks off the UI thread."""

    done = Signal(object)  # the files written
    failed = Signal(str)

    def __init__(self, source: Path, tracks: list[Track], metadata: list[dict], folder: Path, bitrate: int) -> None:
        super().__init__()
        self._arguments = (source, tracks, metadata, folder, bitrate)

    def run(self) -> None:
        try:
            paths = export_tracks(*self._arguments)
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.done.emit(paths)


class EditorView(QWidget):
    back_requested = Signal()
    exit_requested = Signal()

    def __init__(
        self,
        player_factory: Callable[[], object] = QtPlayer,
        config: Config | None = None,
        exports_dir: Callable[[], Path] | None = None,
    ) -> None:
        super().__init__()
        self.config = config  # the project's settings; the built-in defaults are used without it
        self.exports_dir = exports_dir  # where the tracks are exported; exporting is off without it
        self._export_worker: ExportWorker | None = None
        self._export_session: EditSession | None = None
        self._export_revision = 0
        self._export_folder: Path | None = None
        self._exporting = False
        self._exit_after_export = False
        self._service_when = datetime.now()
        self._shown_track: int | None = None  # the track whose metadata the form shows
        self._player_factory = player_factory
        self._player = None
        self._worker: PeaksWorker | None = None
        self.path: Path | None = None
        self.session: EditSession | None = None
        self._dragging = False

        self.back_button = QPushButton("Back to recording")
        self.back_button.setToolTip("Return to the recording controls.")
        self.file_label = QLabel("No audio loaded")
        self.play_button = QPushButton("Play")
        self.play_button.setToolTip("Play or pause from the position marked in red. Shortcut: Space.")
        self.time_label = QLabel(f"{format_time(0)} / {format_time(0)}")
        self.time_label.setStyleSheet("font-size: 18px; font-family: monospace;")
        self.zoom_out_button = QPushButton("Zoom out")
        self.zoom_in_button = QPushButton("Zoom in")
        self.zoom_fit_button = QPushButton("Show all")
        for button, tip in (
            (self.zoom_out_button, "Show more of the recording. The mouse wheel zooms too."),
            (self.zoom_in_button, "Show less of the recording in more detail. The mouse wheel zooms too."),
            (self.zoom_fit_button, "Fit the whole recording in the window."),
        ):
            button.setToolTip(tip)
        self.status_label = QLabel("Open a recording to edit it.")
        self.timeline = TimelineWidget()

        self.cut_track_button = QPushButton("Cut track")
        self.cut_track_button.setToolTip(
            "First click: mark where a track begins at the red playhead. Move to where it ends and click again "
            "to finish the track. Shortcut: C, which also works for Cut out."
        )
        self.cut_out_button = QPushButton("Cut out")
        self.cut_out_button.setToolTip(
            "Cut a section out of a track, for example a glitch in the audio. First click: mark where the "
            "section begins. Move to where it ends and click again. Shortcut: C, which also works for Cut track."
        )
        self.restore_button = QPushButton("Restore section")
        self.restore_button.setToolTip("Put back the removed section at the playhead.")
        self.delete_button = QPushButton("Delete track")
        self.delete_button.setToolTip("Delete the track at the playhead. The audio itself is not changed. Shortcut: D.")
        self.undo_button = QPushButton("Undo")
        self.redo_button = QPushButton("Redo")
        self.export_button = QPushButton("Export tracks")
        self.export_button.setToolTip(
            "Save every track as an mp3 in the exports folder, with its metadata. "
            "When the project is closed, the full recording and the edits of exported services are deleted."
        )
        self.save_exit_button = QPushButton("Save and exit")
        self.save_exit_button.setToolTip("Export the tracks, then close the application.")
        self.edit_buttons = (
            self.cut_track_button, self.cut_out_button,
            self.restore_button, self.delete_button, self.undo_button, self.redo_button,
        )
        self.track_list = QListWidget()
        self.track_list.setToolTip("The tracks that will be exported. Click one to jump to its start.")
        self.timeline.setFocusPolicy(Qt.ClickFocus)  # so clicking it takes the keyboard back from a metadata field
        self.metadata_box = QGroupBox("Metadata")
        grid = QGridLayout(self.metadata_box)
        self.metadata_edits: dict[str, QLineEdit] = {}
        self.metadata_reverts = {}
        for row, (name, label, tip) in enumerate((
            ("title", "Title", "The title of the track under the playhead. It starts as a name plus the date."),
            ("artist", "Artist", "Who speaks on the track under the playhead."),
            ("album", "Album", "The same for every track. It starts as the name of the service folder."),
            ("year", "Year", "The year of the track under the playhead. It starts as the year of the service."),
            ("comment", "Comment", "A note saved in the track under the playhead. It starts blank."),
        )):
            edit = QLineEdit()
            edit.setToolTip(tip)
            edit.textEdited.connect(lambda text, name=name: self._metadata_edited(name, text))
            edit.returnPressed.connect(edit.clearFocus)
            revert = make_revert_button()
            revert.clicked.connect(lambda _=False, name=name: self._metadata_reverted(name))
            grid.addWidget(QLabel(label), row, 0)
            grid.addWidget(edit, row, 1)
            grid.addWidget(revert, row, 2)
            self.metadata_edits[name] = edit
            self.metadata_reverts[name] = revert
        self.scrollbar = QScrollBar(Qt.Horizontal)
        self.scrollbar.setToolTip("Move through the recording.")

        # Above the timeline. The main window shows it only while editing.
        self.top_bar = QWidget()
        top = QHBoxLayout(self.top_bar)
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.back_button)
        top.addWidget(self.file_label, stretch=1)
        self.keys_box = QGroupBox("Keyboard shortcuts")
        keys = QVBoxLayout(self.keys_box)
        keys.addWidget(QLabel(
            "Space: play or pause\n"
            "C: cut track or cut out\n"
            "D: delete track\n"
            "Left or J: move back\n"
            "Right or K: move forward\n"
            "H or L: page back or forward"
        ))
        keys.addStretch()
        transport = QHBoxLayout()
        transport.addWidget(self.play_button)
        transport.addWidget(self.time_label)
        transport.addStretch()
        transport.addWidget(self.zoom_out_button)
        transport.addWidget(self.zoom_in_button)
        transport.addWidget(self.zoom_fit_button)
        # Everything below the timeline. The main window hides it while recording.
        self.controls = QWidget()
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addWidget(self.status_label)
        controls.addLayout(transport)
        edit_row = QHBoxLayout()
        for button in self.edit_buttons:
            edit_row.addWidget(button)
        edit_row.addStretch()
        edit_row.addWidget(self.export_button)
        controls.addLayout(edit_row)
        bottom = QHBoxLayout()
        bottom.addWidget(self.track_list, stretch=1)
        bottom.addWidget(self.metadata_box, stretch=1)
        controls.addLayout(bottom)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.top_bar)
        layout.addWidget(self.timeline, stretch=1)
        layout.addWidget(self.scrollbar)
        layout.addWidget(self.controls)

        self._poll = QTimer(self)
        self._poll.setInterval(30)
        self._poll.timeout.connect(self._update_playhead)

        self.back_button.clicked.connect(self.back_requested)
        self.play_button.clicked.connect(self.toggle_playback)
        self.zoom_in_button.clicked.connect(self.timeline.zoom_in)
        self.zoom_out_button.clicked.connect(self.timeline.zoom_out)
        self.zoom_fit_button.clicked.connect(self.timeline.zoom_fit)
        self.cut_track_button.clicked.connect(self._cut_track)
        self.cut_out_button.clicked.connect(self._cut_out)
        self.export_button.clicked.connect(self._export)
        self.save_exit_button.clicked.connect(self._save_and_exit)
        self.restore_button.clicked.connect(self._restore_section)
        self.delete_button.clicked.connect(self._delete_track)
        self.undo_button.clicked.connect(lambda: self._change(lambda: self.session.undo()))
        self.redo_button.clicked.connect(lambda: self._change(lambda: self.session.redo()))
        self.track_list.itemClicked.connect(lambda item: self._seek(self.session.tracks[self.track_list.row(item)].start))
        self.timeline.edge_dragged.connect(self._edge_dragged)
        self.timeline.edge_drag_finished.connect(self._edge_drag_finished)
        self.timeline.seek_requested.connect(self._seek)
        self.timeline.view_changed.connect(self._sync_scrollbar)
        self.scrollbar.valueChanged.connect(lambda ms: self.timeline.set_view_start(ms / 1000))

        self._shortcuts = []
        for keys, action in (
            ("Space", self.toggle_playback),
            ("C", self._cut),
            ("D", self._delete_track),
            ("Left", lambda: self._nudge(-1)),
            ("J", lambda: self._nudge(-1)),
            ("Right", lambda: self._nudge(1)),
            ("K", lambda: self._nudge(1)),
            ("H", lambda: self._page(-1)),
            ("L", lambda: self._page(1)),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setAutoRepeat(keys in ("Left", "J", "Right", "K"))
            shortcut.activated.connect(action)
            self._shortcuts.append(shortcut)

        self._set_loaded(False)
        self._fill_metadata()
        self._update_export_enabled()

    # --- loading --------------------------------------------------------
    @property
    def duration(self) -> float:
        return self.timeline.duration

    def load(self, path: Path) -> None:
        self.unload()
        self.path = Path(path)
        self.file_label.setText(str(self.path))
        self.status_label.setText(f"Loading {self.path.name}...")
        self._worker = PeaksWorker(self.path)
        self._worker.loaded.connect(self._loaded)
        self._worker.failed.connect(self._load_failed)
        self._worker.start()

    def unload(self) -> None:
        self.wait_for_loading()
        self.wait_for_export()
        self._exporting = False
        self._stop_playback()
        if self._player is not None:
            self._player.unload()
        self.path = None
        self.session = None
        self.timeline.clear()
        self.file_label.setText("No audio loaded")
        self.status_label.setText("Open a recording to edit it.")
        self._set_loaded(False)
        self._update_time_label()
        self._refresh_edits()

    def wait_for_loading(self) -> None:
        if self._worker is not None:
            self._worker.wait()

    def _loaded(self, path: Path, peaks, duration: float) -> None:
        if path != self.path:  # a result for a file that has since been closed
            return
        self.timeline.set_audio(peaks, duration)
        self._service_when = service_datetime(self.path)
        if self._player is None:
            self._player = self._player_factory()
            self._player.playing_changed.connect(self._playing_changed)
        self._player.load(self.path)
        self.session = EditSession(duration, edits_path_for(self.path))
        restored = len(self.session.tracks)
        self.status_label.setText(
            f"Restored {restored} track{'s' if restored != 1 else ''} from the saved edits."
            if restored
            else "Click the waveform to move the playhead, then press Play."
        )
        self._set_loaded(True)
        self._update_time_label()
        self._refresh_edits()

    def _load_failed(self, path: Path, message: str) -> None:
        if path != self.path:
            return
        self.path = None
        self.file_label.setText("No audio loaded")
        self.status_label.setText(f"Could not open the file. {message}")

    def _set_loaded(self, loaded: bool) -> None:
        for widget in (self.play_button, self.zoom_in_button, self.zoom_out_button, self.zoom_fit_button):
            widget.setEnabled(loaded)
        for button in self.edit_buttons:
            button.setEnabled(loaded)
        for shortcut in self._shortcuts:
            shortcut.setEnabled(loaded)

    # --- playback -------------------------------------------------------
    @property
    def is_playing(self) -> bool:
        return self._player is not None and self._player.is_playing

    def toggle_playback(self) -> None:
        if self._player is None:
            return
        if self._player.is_playing:
            self._player.pause()
            return
        if self.timeline.playhead >= self.duration - END_OF_AUDIO_TOLERANCE:
            self._seek(0.0)
        self._player.play()

    def _stop_playback(self) -> None:
        self._poll.stop()
        if self._player is not None and self._player.is_playing:
            self._player.pause()
        self.play_button.setText("Play")

    def _playing_changed(self, playing: bool) -> None:
        self.play_button.setText("Pause" if playing else "Play")
        if playing:
            self._poll.start()
        else:
            self._poll.stop()
            self._update_playhead()

    def _seek(self, seconds: float, *, follow: bool = False) -> None:
        self.timeline.set_playhead(seconds, follow=follow)
        if self._player is not None:
            self._player.seek(self.timeline.playhead)
        self._update_time_label()
        self._update_selection()

    def _update_playhead(self) -> None:
        if self._player is None:
            return
        self.timeline.set_playhead(self._player.position, follow=True)
        self._update_time_label()
        self._update_selection()

    def _update_time_label(self) -> None:
        self.time_label.setText(f"{format_time(self.timeline.playhead)} / {format_time(self.duration)}")

    # --- keyboard -------------------------------------------------------
    def _nudge(self, direction: int) -> None:
        """Move the playhead by a small fraction of what is visible, so zooming in gives finer steps."""
        step = self.timeline.view_span * NUDGE_FRACTION
        self._seek(self.timeline.playhead + direction * step, follow=True)

    def _page(self, direction: int) -> None:
        """Jump a whole visible frame, taking the view along."""
        timeline = self.timeline
        span = timeline.view_span
        timeline.set_view_start(timeline.view_start + direction * span)
        self._seek(timeline.playhead + direction * span, follow=True)

    # --- scrolling ------------------------------------------------------
    def _sync_scrollbar(self) -> None:
        timeline = self.timeline
        self.scrollbar.blockSignals(True)
        self.scrollbar.setPageStep(int(timeline.view_span * 1000))
        self.scrollbar.setRange(0, max(int((timeline.max_span - timeline.view_span) * 1000), 0))
        self.scrollbar.setValue(int(timeline.view_start * 1000))
        self.scrollbar.blockSignals(False)

    # --- editing --------------------------------------------------------
    def _change(self, action: Callable[[], object]) -> object:
        """Run an edit. A refused edit shows its reason in the status line instead of raising."""
        if self.session is None:
            return None
        try:
            result = action()
        except EditError as error:
            self.status_label.setText(str(error))
            return None
        self._refresh_edits()
        return result

    def _cut(self) -> None:
        """The C key: finish whatever is started, else cut out inside a track, else start a track."""
        session = self.session
        if session is None:
            return
        if session.pending_removal_start is not None:
            self._remove_end()
        elif session.pending_track_start is not None:
            self._track_end()
        elif session.index_at(self.timeline.playhead) is not None:
            self._remove_start()
        else:
            self._track_start()

    def _cut_track(self) -> None:
        """Mark the start of a track, or its end when a start is already marked."""
        if self.session is not None and self.session.pending_track_start is not None:
            self._track_end()
        else:
            self._track_start()

    def _cut_out(self) -> None:
        """Mark the start of a section to remove, or its end when a start is already marked."""
        if self.session is not None and self.session.pending_removal_start is not None:
            self._remove_end()
        else:
            self._remove_start()

    def _track_start(self) -> None:
        playhead = self.timeline.playhead
        if self._change(lambda: self.session.track_start(playhead)) is None and self.session.pending_track_start == playhead:
            self.status_label.setText(
                f"Track start marked at {format_time(playhead)}. Move to where it ends and click Cut track again."
            )

    def _track_end(self) -> None:
        playhead = self.timeline.playhead
        index = self._change(lambda: self.session.track_end(playhead))
        if index is not None:
            track = self.session.tracks[index]
            self.status_label.setText(f"Track {index + 1} created, {format_time(track.length)} long.")

    def _remove_start(self) -> None:
        playhead = self.timeline.playhead
        self._change(lambda: self.session.removal_start(playhead))
        if self.session is not None and self.session.pending_removal_start == playhead:
            self.status_label.setText(
                f"Removal start marked at {format_time(playhead)}. Move to where it ends and click Cut out again."
            )

    def _remove_end(self) -> None:
        playhead = self.timeline.playhead
        start = self.session.pending_removal_start if self.session else None
        self._change(lambda: self.session.removal_end(playhead))
        if self.session is not None and start is not None and self.session.pending_removal_start is None:
            self.status_label.setText(f"Removed {format_time(start)} to {format_time(playhead)} from the track.")

    def _restore_section(self) -> None:
        playhead = self.timeline.playhead
        self._change(lambda: self.session.restore_section(playhead))

    def _delete_track(self) -> None:
        if self.session is None:
            return
        index = self.session.index_at(self.timeline.playhead)
        if index is None:
            self.status_label.setText("Move the playhead inside the track you want to delete.")
            return
        self._change(lambda: self.session.delete_track(index))
        self.status_label.setText(f"Track {index + 1} deleted. Undo brings it back.")

    def _edge_dragged(self, index: int, edge: str, seconds: float) -> None:
        if self.session is None:
            return
        if not self._dragging:
            self._dragging = True
            self.session.begin_change()
        self.session.resize_track(index, edge, seconds, interactive=True)
        self._refresh_edits(rebuild_list=False)

    def _edge_drag_finished(self) -> None:
        if self.session is not None and self._dragging:
            self.session.save()
        self._dragging = False
        self._refresh_edits()

    # --- exporting ------------------------------------------------------
    def wait_for_export(self) -> None:
        if self._export_worker is not None:
            self._export_worker.wait()

    def _update_export_enabled(self) -> None:
        session = self.session
        can_export = session is not None and bool(session.tracks) and self.exports_dir is not None
        self.export_button.setEnabled(can_export and not self._exporting)
        self.save_exit_button.setEnabled(session is not None and not self._exporting)
        self.back_button.setEnabled(not self._exporting)

    def _save_and_exit(self) -> None:
        """Edits are saved as they are made, so only the tracks need exporting before the application closes."""
        session = self.session
        if session is None or self._exporting:
            return
        if not session.tracks or self.exports_dir is None:
            self.exit_requested.emit()
            return
        self._exit_after_export = True
        self._export()

    def _export(self) -> None:
        session = self.session
        if session is None or not session.tracks or self._exporting or self.exports_dir is None:
            return
        metadata = [effective_metadata(session, i, self.metadata_defaults(i)) for i in range(len(session.tracks))]
        self._export_folder = self.exports_dir() / safe_name(metadata[0]["album"])
        bitrate = (self.config.get if self.config else DEFAULTS.get)("mp3_bitrate_kbps")
        self.wait_for_export()  # the previous worker has finished; make sure it is gone before replacing it
        self._export_session, self._export_revision = session, session.revision
        self._export_worker = ExportWorker(
            self.path, [t.copy() for t in session.tracks], metadata, self._export_folder, bitrate
        )
        self._export_worker.done.connect(self._export_done)
        self._export_worker.failed.connect(self._export_failed)
        self._exporting = True
        self._export_worker.start()
        count = len(session.tracks)
        self.status_label.setText(f"Exporting {count} track{'s' if count != 1 else ''}...")
        self._update_export_enabled()

    def _export_done(self, paths: list[Path]) -> None:
        self._exporting = False
        exit_after, self._exit_after_export = self._exit_after_export, False
        self._update_export_enabled()
        session = self._export_session
        if session is None or session is not self.session:  # the file was closed meanwhile
            return
        if session.revision != self._export_revision:
            self.status_label.setText("The edits changed during the export. Export again to include the changes.")
            return
        session.mark_exported()
        count = len(paths)
        self.status_label.setText(f"Exported {count} track{'s' if count != 1 else ''} to {self._export_folder}.")
        if exit_after:
            self.exit_requested.emit()

    def _export_failed(self, message: str) -> None:
        self._exporting = False
        self._exit_after_export = False
        self._update_export_enabled()
        if self._export_session is not None and self._export_session is self.session:
            self.status_label.setText(f"Could not export the tracks. {message}")

    # --- metadata -------------------------------------------------------
    def metadata_defaults(self, index: int) -> dict[str, str]:
        source = self.config.get if self.config else DEFAULTS.get
        return default_metadata(index, self._service_when, source("metadata_titles"))

    def _metadata_state(self, name: str) -> tuple[str, bool]:
        """The value of a field for the shown track, and whether the user changed it from the default."""
        index = self._shown_track
        override = self.session.album if name == "album" else self.session.tracks[index].metadata.get(name)
        if override is None:
            return self.metadata_defaults(index or 0)[name], False
        return override, True

    def _fill_metadata(self) -> None:
        """Show the metadata of the track under the playhead; the album is shown whenever audio is loaded."""
        for name, edit in self.metadata_edits.items():
            usable = self.session is not None and (name == "album" or self._shown_track is not None)
            edit.setEnabled(usable)
            value, changed = self._metadata_state(name) if usable else ("", False)
            edit.setText(value)
            self.metadata_reverts[name].setEnabled(changed)

    def _metadata_edited(self, name: str, text: str) -> None:
        """Saved straight away, so changing the selected track never loses what was typed."""
        if self.session is None:
            return
        value = None if text == self.metadata_defaults(self._shown_track or 0)[name] else text
        if name == "album":
            self.session.set_album(value)
        else:
            self.session.set_metadata(self._shown_track, name, value)
        self.metadata_reverts[name].setEnabled(value is not None)

    def _metadata_reverted(self, name: str) -> None:
        if name == "album":
            self.session.set_album(None)
        else:
            self.session.set_metadata(self._shown_track, name, None)
        self._fill_metadata()

    def _refresh_edits(self, *, rebuild_list: bool = True) -> None:
        session = self.session
        if session is None:
            self.timeline.set_edits([], None, None, None)
            self.track_list.clear()
            self._shown_track = None
            self._fill_metadata()
            self._update_export_enabled()
            return
        if rebuild_list:
            self.track_list.clear()
            for i, track in enumerate(session.tracks):
                removed = f", {len(track.removed)} removed" if track.removed else ""
                self.track_list.addItem(
                    f"Track {i + 1}   {format_time(track.start)} to {format_time(track.end)}"
                    f"   ({format_time(track.length)} long{removed})"
                )
        self.undo_button.setEnabled(session.can_undo)
        self.redo_button.setEnabled(session.can_redo)
        self._update_export_enabled()
        self._update_selection(force_metadata=rebuild_list)

    def _update_selection(self, *, force_metadata: bool = False) -> None:
        """The track under the playhead is the selected one."""
        session = self.session
        selected = session.index_at(self.timeline.playhead) if session else None
        self.track_list.blockSignals(True)
        self.track_list.setCurrentRow(selected if selected is not None else -1)
        if selected is None:
            self.track_list.clearSelection()
        self.track_list.blockSignals(False)
        if session is None:
            return
        self.timeline.set_edits(session.tracks, selected, session.pending_track_start, session.pending_removal_start)
        if force_metadata or selected != self._shown_track:
            self._shown_track = selected
            self._fill_metadata()
