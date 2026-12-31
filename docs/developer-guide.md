# SplitService Developer Guide

This guide covers setting up a development environment, running tests, understanding the codebase architecture, regenerating icon assets, and building platform installers.

---

## 1. Tech Stack and Prerequisites

- **Python:** `>=3.11,<3.14` (configured in `pyproject.toml`, tested in CI on Python 3.13)
- **Package/environment manager:** [`uv`](https://docs.astral.sh/uv/)
- **GUI & Multimedia:** `PySide6 >= 6.7` (Qt widgets, `QMediaPlayer`/`QAudioOutput`)
- **Audio capture:** `sounddevice >= 0.4.6` (PortAudio) + `numpy >= 1.26`
- **Audio decoding & MP3 encoding:** `imageio-ffmpeg >= 0.5` (bundles `ffmpeg` with `libmp3lame`)
- **ID3 tagging:** `mutagen >= 1.48.1`
- **Auto-edit models:** `onnxruntime` running two bundled ONNX models (see [Auto-edit](#auto-edit))
- **Testing:** `pytest >= 8`, `pytest-qt >= 4.4`
- **Packaging:** `pyinstaller >= 6.10` (optional `build` extra)

### Linux system libraries

On Linux, `sounddevice` uses the system PortAudio library and Qt requires standard X11/OpenGL/Wayland runtime libraries. On Debian/Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libportaudio2
```

---

## 2. Development Setup

SplitService runs from source and has no separate build step: installing the project into a virtual environment is the build. `ffmpeg` is bundled through `imageio-ffmpeg`, so you don't need to install it. On macOS, install `uv` with `brew install uv`; `uv` downloads Python 3.11 to 3.13 if you don't have a suitable version.

1. Clone the repository and enter it:

   ```bash
   git clone <repository-url> splitservice
   cd splitservice
   ```

2. Create the virtual environment and install runtime + development dependencies:

   ```bash
   uv sync --extra dev
   ```

3. Run the application from source:

   ```bash
   uv run splitservice
   ```

   Alternatively, activate `.venv` and run `python -m splitservice`.

3. Download the Auto-edit models. They are large, so they are not kept in git:

   ```bash
   uv run python tools/fetch_models.py
   ```

   Without them the app runs, but **Auto-edit** and the voice buttons report that a model file is missing. The tests do not need them.

### macOS microphone permission during development

When running from source on macOS, the OS attributes microphone access to the parent application (Terminal, iTerm2, VS Code, etc.). Grant microphone access to that app under **System Settings > Privacy & Security > Microphone** and restart it if recordings capture silence.

---

## 3. Running Tests

Run the full test suite headlessly using Qt's `offscreen` platform plugin:

```bash
QT_QPA_PLATFORM=offscreen uv run pytest
```

### Testing conventions

- **No hardware required:** `tests/fakes.py` provides fakes for audio playback (`FakePlayer`), audio input streams, and clocks (`now` callables), allowing `RecordingView`, `EditorView`, `MainWindow`, and `SchedulePanel` to be tested without a microphone or audio output device.
- **CI:** `.github/workflows/ci.yml` runs `pytest` with `QT_QPA_PLATFORM=offscreen` on `ubuntu-latest`, `macos-latest`, and `windows-latest` on every push to `main` and every pull request.

---

## 4. Architecture and Module Map

The package lives under `src/splitservice/`. `MainWindow` (`app.py`) hosts a shared `TimelineWidget` (`timeline.py`) and swaps between **Recording** mode (`RecordingView`) and **Editing** mode (`EditorView`) by animating/toggling the surrounding control panels, while keeping `PathsPanel` visible on the right.

| Module | Responsibility |
| --- | --- |
| `__main__.py` | Entry point for `python -m splitservice`. |
| `app.py` | `MainWindow`, splash screen (`QSplashScreen`), mode switching (`RECORDING` / `EDITING`), project switching, crash-recovery prompt on startup/open, and cleanup of exported services on close. |
| `project.py` | `Project` class wrapping a project root directory, its `Config`, and relative/absolute directory resolution (`resolve`, `set_dir`). |
| `config.py` | `Config` class reading/writing `config.json` atomically (`config_version: 1`). |
| `user_settings.py` | Reads/writes `last_project.json` in `QStandardPaths.AppConfigLocation`. |
| `paths_panel.py` | Right-hand `PathsPanel` UI for switching projects and browsing/reverting `recordings_dir`, `exports_dir`, and `temp_dir`. |
| `recording_view.py` | `RecordingView` UI, `FinishWorker` (`QThread`), channel/bitrate settings, live waveform updates, and scheduled recording state machine. |
| `recorder.py` | `Recorder` class streaming `int16` audio from `sounddevice.InputStream` through a queue to a writer thread, computing live min/max peaks per `BLOCKSIZE` (1024 frames). |
| `wav.py` | Crash-safe `WavWriter` (16-bit PCM WAV; updates RIFF/data sizes roughly once per second) and `repair_wav_header()`. |
| `recordings.py` | `find_unfinished()` (scans `temp_dir` for `recording_YYYYMMDDTHHMMSSZ.wav`) and `finish_recording()` (repairs header, moves to `recordings/service_<stamp>/source.wav`, exports `full_service.mp3`). |
| `schedule.py` | `Schedule` dataclass (`start`, `max_length`, `stop_at`), validation, and `stop_deadline()`. |
| `schedule_panel.py` | `SchedulePanel` widget for configuring and arming/canceling a scheduled recording. |
| `recovery_dialog.py` | `RecoveryDialog` modal prompting to recover, delete, or defer unfinished temp recordings. |
| `editor_view.py` | `EditorView` UI, `PeaksWorker`, `AutoEditWorker` and `ExportWorker` (`QThread`), playback polling, keyboard shortcuts, edit actions, Auto-edit and the voice buttons, metadata form, and export orchestration. |
| `timeline.py` | `TimelineWidget` custom `QPainter` widget: time ruler, peak-reduced waveform, track/removal overlays, edge-drag resizing, playhead scrubbing, and cursor-anchored wheel zoom. |
| `peaks.py` | `compute_peaks()` streaming audio through `ffmpeg` (`s16le`, `8000 Hz`, mono) and reducing every `16` samples into `(min, max)` pairs (`500` peaks/sec). |
| `player.py` | `QtPlayer` wrapper around `QMediaPlayer` / `QAudioOutput` with deferred seek handling when stopped. |
| `edits.py` | `EditSession` and `Track` data model: non-destructive track cuts, interior removals, edge resizing, `replace_tracks()` (Auto-edit, one undo step), 200-step undo/redo, atomic `edits.json` persistence, and `clean_up_exported()`. |
| `autoedit.py` | `analyse()`: decodes a full recording, finds the speech and music segments and speaker turns, matches them to a service template and returns an `AutoEditResult` (tracks, labels, confidence, doubtful tracks, notes). |
| `patterns.py` | The service templates (`TEMPLATES`), duration priors (`PRIORS`), the aligner that fits segments to a template and `match()`, which scores every template and reports a confidence. Pure, no audio. |
| `segments.py` | `Segment` and the helpers that turn per-frame speech/music scores into segments. Pure. |
| `audio_features.py` | `decode()` (ffmpeg to 16 kHz mono), `classify()` (YAMNet speech and music probabilities), `energy()` and `find_pause()` for placing cuts in a pause. |
| `speakers.py` | Kaldi-style `fbank`, the WeSpeaker `SpeakerEmbedder`, and the pure change-point, clustering and labelling code that turns embeddings into speaker turns. |
| `models.py` | Locations of the bundled ONNX models, `load_session()` and `ModelMissing`. |
| `voices.py` | `VoiceDatabase` (SQLite `voices.db` next to `config.json`), the 3-probe `identify()` and `save_voice()`. |
| `voices_dialog.py` | The **Manage voices** dialog. |
| `metadata.py` | `service_datetime()`, `default_metadata()`, and `effective_metadata()` merging user overrides with defaults. |
| `export.py` | `export_tracks()` and `safe_name()`, writing `01_<title>.mp3`, `02_<title>.mp3`, etc. |
| `mp3.py` | `export_mp3()` invoking bundled `ffmpeg` (`libmp3lame`, ABR, mono, `atrim`+`concat` filtergraph for removed sections) and `mutagen` for ID3v2.3 `COMM` frames. |
| `widgets.py` | Shared UI helpers (`make_revert_button()`). |
| `icon.py` | Procedural vector/raster icon renderer (`render_icon()`, `icon_svg()`, `app_icon()`, `splash_pixmap()`). |

---

## 5. Key Design Details and Data Formats

### Project configuration (`config.json`)

Stored at `<project_root>/config.json` with `config_version: 1`. Defaults in `src/splitservice/config.py`:

```json
{
  "recordings_dir": "recordings",
  "exports_dir": "exports",
  "temp_dir": "temp",
  "recording_channels": "mono",
  "mp3_bitrate_kbps": 128,
  "metadata_titles": ["sermonette", "announcements", "sermon", "local_announcements"],
  "auto_edit_start_pad_seconds": 0.5,
  "auto_edit_end_pad_seconds": 0.5,
  "speaker_recognition": true,
  "speaker_match_threshold": 0.6,
  "speaker_match_margin": 0.1,
  "config_version": 1
}
```

- Directory settings inside the project root are stored as POSIX relative paths; directories outside the project root are stored as absolute paths.
- Corrupt `config.json` files are preserved by renaming to `config.json.corrupt` before writing defaults.

### Edit session persistence (`edits.json`)

- For a recorded service (`source.wav`), edits are stored alongside it as `edits.json`. For external audio files, edits are stored as `<filename>.edits.json`.
- Writes are atomic: serialized to `*.tmp` and moved into place with `os.replace()`.
- Corrupt edit files are preserved as `*.corrupt`.
- When `Export tracks` completes without subsequent edits (`session.revision` unchanged), `exported` is set to `true`. On project switch or window close, `clean_up_exported()` deletes `source.wav` and `edits.json` for services marked `"exported": true`.

### Background threads and project locking

Long-running work runs off the Qt UI thread via `QThread` subclasses:
- `FinishWorker` (`recording_view.py`) — finalizes WAVs and encodes `full_service.mp3`.
- `PeaksWorker` (`editor_view.py`) — decodes waveform peaks via `ffmpeg`.
- `AutoEditWorker` (`editor_view.py`) — runs `autoedit.analyse()` and then names the voices; it is cancelled when the file is closed.
- `ExportWorker` (`editor_view.py`) — encodes split MP3 tracks via `ffmpeg` + `mutagen`.

While recording, armed on a schedule, or exporting, `RecordingView.busy_changed` disables `PathsPanel` so the active project cannot be changed mid-operation.

### Auto-edit

The design and its reasoning are in [`auto-edit-design.md`](auto-edit-design.md). In short:

1. `audio_features.decode()` reads the recording as 16 kHz mono; `classify()` gives a speech and a music probability every 0.48 s (YAMNet).
2. `segments.segments_from_scores()` makes speech and music segments. `speakers.embed_speech()` embeds 1.5 s windows of the speech (WeSpeaker) and `label_windows()`/`speaker_segments()` split the speech into turns by voice.
3. `patterns.match()` aligns the segments to every template in `TEMPLATES` (a dynamic programme that may skip segments at a cost), scores the durations against `PRIORS`, and picks the cheapest. The confidence combines the fit with the margin to the best rival that gives different tracks. A rival that only adds or drops the local announcements sets `local_unsure` instead.
4. `autoedit.tracks_from_match()` turns the chosen items into tracks, moving each cut into the nearest pause.
5. `EditorView._auto_edit_done()` replaces the tracks with `EditSession.replace_tracks()` (one undo step) and sets the title of a fourth track explicitly, because old project configs have only three titles.

The speaker model is not used to tell who is who from the speaker alone: the announcements are usually given by the host, who can also be the sermon speaker. Voices are used to cut turns at the right place, and the matching relies on music/speech structure and durations.

**Models.** `tools/fetch_models.py` downloads `yamnet.onnx` and `wespeaker.onnx` into `src/splitservice/model_files/` and checks their SHA-256. They are ignored by git. `platforms/splitservice.spec` refuses to build without them and bundles the folder as data; the build workflow runs the fetch script first. If you replace a speaker model, change `SPEAKER_MODEL_ID` in `models.py`: voice stamps made with another model id are ignored.

**Voice stamps.** `voices.db` lives in the project root. Recognition takes three 25 s samples at 20%, 50% and 80% of a track's kept audio, averages the speech windows in each, and accepts a speaker only when all three agree, each at least `speaker_match_threshold` similar to the speaker's best stamp and `speaker_match_margin` ahead of the next speaker. On the real recordings, the same person scored about 0.85 to 0.96 and different people stayed below 0.5, so 0.6 sits in the gap.

**Reviewing results.** `tools/review_autoedit.py` runs `analyse()` over a folder of full recordings and writes a report per file (segments, all template costs, chosen tracks) and, with `--clips`, short audio clips around every cut to listen to:

```bash
uv run python tools/review_autoedit.py messages/ review/ --clips
```

---

## 6. Regenerating Icons

The application icon and splash screen are drawn procedurally in `src/splitservice/icon.py`. If you modify the icon drawing, regenerate all static icon assets (`icon/splitservice.svg`, `icon/splitservice.png`, Linux `hicolor` PNGs/SVG, `platforms/macos/splitservice.icns`, and `platforms/windows/splitservice.ico`) and commit them:

```bash
QT_QPA_PLATFORM=offscreen uv run python tools/make_icons.py
```

---

## 7. Building Installers

Installers are built with PyInstaller using `platforms/splitservice.spec` (which bundles `imageio-ffmpeg`'s `ffmpeg` binary, the Auto-edit models from `src/splitservice/model_files/` and, on Linux, `libportaudio.so.2`). Run `python tools/fetch_models.py` first; the spec stops without the models. Output is written to `dist/`. PyInstaller cannot cross-compile, so run each build on its target OS.

The macOS build has been run and checked. The Linux and Windows scripts are written but haven't been run yet.

| Platform | Command | Output | Additional requirements |
| --- | --- | --- | --- |
| **macOS** | `platforms/macos/build.sh` | `dist/SplitService-<version>-macos-<arch>.dmg` | `uv` (uses built-in `hdiutil`) |
| **Linux** | `platforms/linux/build.sh` | `.deb`, `.rpm`, and `.AppImage` | `uv`, `libportaudio2` (or `portaudio`), [`fpm`](https://fpm.readthedocs.io) for `.deb`/`.rpm`, [`appimagetool`](https://github.com/AppImage/appimagetool) for AppImage (missing tools skip their target) |
| **Windows** | `platforms\windows\build.ps1` | `dist\SplitService-<version>-windows-setup.exe` | `uv`, [Inno Setup 6](https://jrsoftware.org/isinfo.php) with `iscc` on `PATH` |
