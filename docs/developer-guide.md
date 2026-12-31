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
| `recordings.py` | `find_unfinished()` (scans `temp_dir` for `recording_YYYYMMDD_HHMMSS.wav`) and `finish_recording()` (repairs header, moves to `recordings/service_<stamp>/source.wav`, exports `full_service.mp3`). |
| `schedule.py` | `Schedule` dataclass (`start`, `max_length`, `stop_at`), validation, and `stop_deadline()`. |
| `schedule_panel.py` | `SchedulePanel` widget for configuring and arming/canceling a scheduled recording. |
| `recovery_dialog.py` | `RecoveryDialog` modal prompting to recover, delete, or defer unfinished temp recordings. |
| `editor_view.py` | `EditorView` UI, `PeaksWorker` and `ExportWorker` (`QThread`), playback polling, keyboard shortcuts, edit actions, metadata form, and export orchestration. |
| `timeline.py` | `TimelineWidget` custom `QPainter` widget: time ruler, peak-reduced waveform, track/removal overlays, edge-drag resizing, playhead scrubbing, and cursor-anchored wheel zoom. |
| `peaks.py` | `compute_peaks()` streaming audio through `ffmpeg` (`s16le`, `8000 Hz`, mono) and reducing every `16` samples into `(min, max)` pairs (`500` peaks/sec). |
| `player.py` | `QtPlayer` wrapper around `QMediaPlayer` / `QAudioOutput` with deferred seek handling when stopped. |
| `edits.py` | `EditSession` and `Track` data model: non-destructive track cuts, interior removals, edge resizing, 200-step undo/redo, atomic `edits.json` persistence, and `clean_up_exported()`. |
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
  "metadata_titles": ["sermonette", "announcements", "sermon"],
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
- `ExportWorker` (`editor_view.py`) — encodes split MP3 tracks via `ffmpeg` + `mutagen`.

While recording, armed on a schedule, or exporting, `RecordingView.busy_changed` disables `PathsPanel` so the active project cannot be changed mid-operation.

---

## 6. Regenerating Icons

The application icon and splash screen are drawn procedurally in `src/splitservice/icon.py`. If you modify the icon drawing, regenerate all static icon assets (`icon/splitservice.svg`, `icon/splitservice.png`, Linux `hicolor` PNGs/SVG, `platforms/macos/splitservice.icns`, and `platforms/windows/splitservice.ico`) and commit them:

```bash
QT_QPA_PLATFORM=offscreen uv run python tools/make_icons.py
```

---

## 7. Building Installers

Installers are built with PyInstaller using `platforms/splitservice.spec` (which bundles `imageio-ffmpeg`'s `ffmpeg` binary and, on Linux, `libportaudio.so.2`). Output is written to `dist/`. PyInstaller cannot cross-compile, so run each build on its target OS.

| Platform | Command | Output | Additional requirements |
| --- | --- | --- | --- |
| **macOS** | `platforms/macos/build.sh` | `dist/SplitService-<version>-macos-<arch>.dmg` | `uv` (uses built-in `hdiutil`) |
| **Linux** | `platforms/linux/build.sh` | `.deb`, `.rpm`, and `.AppImage` | `uv`, `libportaudio2` (or `portaudio`), [`fpm`](https://fpm.readthedocs.io) for `.deb`/`.rpm`, [`appimagetool`](https://github.com/AppImage/appimagetool) for AppImage (missing tools skip their target) |
| **Windows** | `platforms\windows\build.ps1` | `dist\SplitService-<version>-windows-setup.exe` | `uv`, [Inno Setup 6](https://jrsoftware.org/isinfo.php) with `iscc` on `PATH` |
