# SplitSermon implementation plan

Source spec: [`design.md`](../design.md)

Answers to the questions in section 4 are summarized in section 3a.

## 1. Stack

**Decided: Python + PySide6** (Qt for Python, LGPL, compatible with the GPL license). The whole codebase is Python. Electron and Tauri were considered and not chosen.

| Need | Library |
|---|---|
| GUI | PySide6 (Qt Widgets, or QML for the sliding timeline animation) |
| Mic capture | `sounddevice` (PortAudio), streaming 16-bit PCM chunks to a WAV file with a small custom writer that keeps the header valid for crash recovery |
| Waveform and timeline | `pyqtgraph`, or a custom `QWidget` painting precomputed min/max peaks |
| Playback | Qt Multimedia (`QMediaPlayer`), which streams from the file and seeks quickly |
| MP3 encoding and cutting | `ffmpeg` with `libmp3lame`, bundled through the `imageio-ffmpeg` pip package. It handles cutting, concatenating and encoding in one pass. |
| ID3 tags | `mutagen` |
| Scheduling | `QTimer` |
| Config | `json` and `pathlib` |
| Packaging | PyInstaller (or Nuitka), plus per-OS installer tools: AppImage, `fpm` for deb/rpm, `create-dmg`, Inno Setup or NSIS |
| Tests | `pytest` and `pytest-qt` |

**Known tradeoffs:**
- There is no auto-update. Users download a new package and install it over the old one (see question 6).
- Each installer type needs its own build step in CI.
- Speaker-recognition libraries (PyTorch based) are large, so the stretch goal should be an optional download.

## 2. Architecture

```mermaid
flowchart LR
  UI[PySide6 single-window UI] --> Rec[Recorder: sounddevice, WAV streaming to temp dir]
  UI --> Proj[Project/config store: JSON files]
  UI --> Exp[Exporter: ffmpeg + mutagen]
  UI --> Sched[Scheduler: QTimer]
```

Recording and export run on worker threads (`QThread`) so the UI never blocks.

**Key design choices:**
1. **Non-destructive editing.** The source WAV is never modified. The project stores an edit list of tracks. Each track has `start`, `end`, a list of `removed[]` ranges inside it, and its metadata. Export just applies the edit list. Auto-edit later writes into the same structure, so "edit as though a user did it" comes for free.
2. **Crash-safe recording.** Write PCM to `recording_<YYYYMMDD_HHMMSS>.wav` in a temp dir as you record. Write a provisional header so a crashed file is still playable or repairable. Patch the header on stop. On startup, scan the temp dir and show the recovery dialog.
3. **Two UI states.** `recording` and `editing`. Each state shows all of its controls at once. The timeline slides from the bottom to the top when you switch. A permanent right-hand panel shows the paths.
4. **Everything is files.** The `config.json` per project holds settings and metadata templates. A small per-user file stores the last-opened project path. There is no database, except possibly the single `voice_stamps` file in the project folder for the stretch goal.

**Proposed project layout:**
```
<project_root>/
  config.json
  voice_stamps.<ext>      (stretch goal)
  temp/         recording_<datetime>.wav   (raw recordings in progress, recovered after a crash)
  recordings/   service_<datetime>/  full_service.mp3, source.wav, edits.json
  exports/      service_<datetime>/  01_sermonette.mp3, 02_announcements.mp3, 03_sermon.mp3
```
All paths in config are stored relative to `<project_root>`, which meets the "standardized around a root directory" rule.

**Proposed repo layout (mono-repo):**
```
docs/            design + plan
src/splitsermon/ app code (ui, audio, project, export, scheduler)
tests/           pytest tests
platforms/{windows,macos,linux}/   installer configs, icons, entitlements
icon/            source artwork
.github/workflows/  build + release
```

## 3. Milestones

1. **Scaffold (done):** repo layout, GPL license, a Python + PySide6 app that opens one window, `pyproject.toml`, `pytest` setup, and CI that runs tests on all three OSes.
2. **Project and config (done):** the project directory, `config.json` that updates live, reopening the last project, the paths panel with tooltips, and per-field revert buttons.
3. **Recording (done):** record/stop, pause/resume, a mono/stereo setting (default mono, channels averaged), a live waveform, streaming WAV to temp, the recovery dialog, and an automatic full-service MP3 export on stop.
4. **Scheduling (done):** scheduled start, a max length or stop time, and a countdown.
5. **Timeline editing**, in three parts:
   - **5a (done):** load a WAV or MP3, plus a waveform with zoom, scrub and playback.
   - **5b (done):** track start and end buttons, removing and restoring sections inside a track, dragging track edges to resize, undo and redo, a track list, and the edit list saved next to the audio (`edits.json` for a service's `source.wav`). Dead space between tracks is simply the audio outside any track.
   - **5c (done):** the two-state window layout. One timeline is shared: it draws the live waveform while recording. When a recording is saved (or a file is opened) the recording controls collapse, the timeline slides to the top and the editing controls slide in at the bottom (an animated height change; `MainWindow.animation_ms`, 0 for none). "Back to recording" unloads the editor (edits are already saved). A scheduled recording that starts while editing switches back to recording mode. "Open audio file..." is disabled while recording.
     - **Keyboard:** Space plays/pauses. `C` marks the track start, or the track end when a start is pending. Left/Right and `J`/`K` move the playhead by 1% of the visible span (so zooming in gives finer steps). `H`/`L` jump a whole visible frame, taking the view along.
     - **Zoom precision:** waveform peaks are 2 ms each (16 samples at 8 kHz) and the closest zoom shows 0.5 s. The reduced columns are cached, so painting a 90 minute recording stays around 2 ms while the playhead moves.
6. **Metadata (done):** a metadata form next to the track list, filled in for the track under the playhead (title, artist, genre) plus the album, which is the same for every track. Defaults come from `config.json` (`metadata_titles`, `metadata_genre`). Changes are kept in `edits.json` as differences from the defaults, with a revert button on each field. See section 3a for the defaults.
7. **Export (done):** an "Export tracks" button writes every track as a mono mp3 at the configured bitrate (average bitrate) into `<exports_dir>/<album>/NN_<title>.mp3`. A track is its range with the removed sections cut out and the rest joined. Each file gets ID3v2.3 tags (title, artist, album, genre, track number) and an ID3v1 tag, where `Speech` is genre 101. The encoding runs on a background thread, files are written as `.part` and renamed so a failed export never replaces a good file, and the Back button is disabled while it runs. Exporting again overwrites the same names.
8. **Polish and release**, in two parts:
   - **8a (done): icon and launcher.** The icon is drawn in code (`src/splitsermon/icon.py`) from the short-slash draft, so it is sharp at every size, and it is also the window icon and the startup splash (about 2 inches tall, shown for at least a second). `python tools/make_icons.py` writes the files each platform needs from that drawing: `icon/splitsermon.png` (1024 px master), `platforms/linux/icons/hicolor/<size>/apps/splitsermon.png`, `platforms/macos/splitsermon.icns` and `platforms/windows/splitsermon.ico`. `platforms/linux/splitsermon.desktop` is the Linux launcher; the app sets the matching desktop file name so desktops tie the window to it. Rerun the tool after changing the drawing and commit the files.
   - **8b (done, except the workflow): bundles and installers.** `platforms/splitsermon.spec` is one PyInstaller spec for all platforms (entry script `platforms/launcher.py`). It bundles ffmpeg, and on Linux the system PortAudio, which the `sounddevice` wheel doesn't include (`platforms/linux/runtime_hook_portaudio.py` points `ctypes` at the bundled copy). Each platform has a build script that makes the installer: `platforms/macos/build.sh` (`.dmg` with an Applications shortcut), `platforms/linux/build.sh` (`.deb` and `.rpm` through `fpm`, AppImage through `appimagetool`) and `platforms/windows/build.ps1` (Inno Setup script `splitsermon.iss`). Project data lives outside the install folder, so installing over an old version keeps it. Builds are unsigned and not notarized. **Status:** the macOS build was run here and checked (the `.dmg`, the app's `codesign -v`, and ffmpeg export, PortAudio, playback and the icon inside the frozen app). The Linux and Windows scripts are written but untested, because they can't be built on this machine. `tests/test_packaging.py` checks what can be checked without building: matching versions, the spec and the files it names, the Inno Setup GUID, script syntax and the runtime hook. **Deferred:** the GitHub Actions workflow that builds and publishes on tags, with places for signing and notarization steps. Run it first on Linux and Windows to find any problems in those scripts.
9. **Stretch, auto-edit:** start with a heuristic based on silence, length and the known service-order patterns. Add speaker-change detection and speaker recognition later, with voiceprints stored in `voice_stamps.<ext>` in the project folder. This is the riskiest part, so keep it separate.

## 3a. Decisions from the answers in section 4

- **MP3 export:** mono, default 128 kbps average bitrate (ffmpeg `libmp3lame -abr 1 -b:a 128k`). The bitrate is a setting in `config.json` and in the UI. It applies to both the full-service file and the track files.
- **Recording channels:** selectable mono or stereo, default mono. Mono mixes left and right into one channel by averaging them.
- **Voice stamps:** a single file named `voice_stamps.<ext>` next to `config.json` in the project folder. SQLite (`voice_stamps.db`) is the likely format, to be confirmed in milestone 9.
- **Default metadata:**
  - **Title:** by position in the service, `sermonette`, `announcements`, `sermon`, then `track_4`, `track_5` and so on. Lowercase with underscores, followed by the service date (for example `sermon_2026_12_30`). The names are the `metadata_titles` list in `config.json`.
  - **Artist:** per track, empty by default. Speaker recognition (milestone 9) can fill it in.
  - **Album:** the same for every track in the edit, `service_<datetime>`, the same as the service folder name. A file that is not in a service folder uses its modified time.
  - **Genre:** `Speech` (ID3v1 genre 101), set by `metadata_genre` in `config.json`. Export (milestone 7) should write it as the genre text, `Speech`.
  - **Where changes live:** per-track metadata stays in `edits.json` until export, and only values that differ from the defaults are stored. Defaults that depend on position (the title) therefore follow a track if tracks are added before it, unless the user typed a title.
- **Temporary files:** `source.wav` and `edits.json` of a service are temporary. They are deleted when the project is closed (the window is closed, or another project is opened), but only for services whose edits were exported and not changed since. `edits.json` records this with `"exported": true`, and any change to the tracks or metadata clears it. A service that was never exported, or was edited after exporting, keeps its files so no work is lost. `full_service.mp3` is never deleted. The edits of audio files opened outside the recordings folder are not cleaned up.
- **Updating:** no auto-updater and no update check. Users download a new package and install or replace the old one. To keep project state safe, the application never stores project data inside its install location, and `config.json` carries a `config_version` so a newer app can migrate an older file.
- **Icon:** the final icons can differ from the drafts. The short-slash draft (`icon/example_icon_short_slash.png`) is the design basis. The final icon is drawn in code (see milestone 8a); the drafts are kept for reference.
- **Signing:** no certificates for now. The release workflow should leave room to add signing and notarization steps later. Until then, macOS and Windows users will see Gatekeeper and SmartScreen warnings.

## 4. Questions

### 1. "192 kbps variable bitrate"
LAME VBR is quality-based (`-V`), not a target bitrate. Do you want true ABR averaging about 192 kbps (`-abr`), or VBR quality about V2? ABR is closest to what the spec says.

**Answer:**
I changed my mind - it should be 128 kbps mono. I think that a quality based average bitrate probably makes the most sense. The setting should default to whatever makes the smallest file size with decent sounding spoken audio. I want the setting to be configurable if someone wants to set a different bitrate.

### 2. Mono or stereo recording
Should the recording be mono or stereo? The exports are mono either way. Mono WAV halves the disk usage and sounds the same, but stereo keeps your options open. What is your input source, a mixer or a single mic?

**Answer:**

Audio input is usually from a mixer, but a mono recording should be acceptable. This should be selectable mono/stereo with default of mono. Mono recordings should blend the left/right channels into a single mono channel.

### 3. Voice stamps vs. "no database"
Proposal: store voiceprints as per-speaker files in a shared user-level folder. That is not a project folder, so the same speakers work across projects. Is that OK?

**Answer:**

A database could be used for the database stamps, if required. Ideally it would also be a single file, have a meaningful name like voice_stamps.<ext> and be stored along side the configuration in the project folder.

### 4. Framework
Decided: Python + PySide6.

**Answer:** Python + PySide6

### 5. Default metadata
What are the defaults for Artist, Album, Genre and the title pattern? A guess would be `sermon`, `sermonette` and `announcements`, in lowercase with underscores, per the design standard.

**Answer:**

yes, but also with an date suffix.

### 6. Updating
PySide6 has no built-in auto-updater. Proposal: on startup the app checks the latest GitHub Release and shows a notice with a download link. Fully automatic replacement could be added later (e.g. with `tufup`, or AppImageUpdate for the Linux AppImage). deb and rpm would update only if you set up a package repo. Is a notify-and-download update acceptable?

**Answer:**

Auto-updating isn't necessary. I just want to be able to update easily without destroying the project state. If a user has to download a new package and run/replace the original, that's fine. Remove the auto-updater requirement.

### 7. Icon
Use the drafts in `icon/` as a base and make the final vector icon set, or only do the sizing and format conversion? Which of the two drafts do you prefer (`example_icon_long_slash.png` or `example_icon_short_slash.png`)?

**Answer:**

Use the drafts as a design basis, but the final icons can look different. Those were just preliminary designs. I prefer the one with the short slash

### 8. Code signing
Do you have an Apple Developer account and a Windows code-signing certificate? macOS auto-update needs signing and notarization. Without one, users get Gatekeeper and SmartScreen warnings.

**Answer:**

I don't have signing certificates. Tooling can be added in the build pipelines which supports signing and notarization, but for now it isn't possible.
