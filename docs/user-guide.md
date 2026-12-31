# SplitService User Guide

SplitService lets you record an entire church service to disk, visually split the recording into individual tracks, cut out unwanted sections (such as silences or audio glitches), fill in track metadata, and export each track as an MP3 file.

---

## 1. Installing and Launching

### First-run OS security warnings

Pre-built installers are not code-signed or notarized, so your operating system may warn you the first time you open SplitService:

- **macOS:** Right-click (or Control-click) **SplitService.app** and choose **Open**, then confirm **Open** in the dialog.
- **Windows:** In the Windows SmartScreen prompt, choose **More info** > **Run anyway**.
- **Linux:** Install via the `.deb` or `.rpm` package, or mark the `.AppImage` executable (`chmod +x SplitService-*.AppImage`) and run it.

Your projects live in your home folder, not the install folder, so installing a newer version over an older one keeps them. SplitService doesn't update itself.

### Microphone access (macOS)

The first time you start a recording on macOS, the system asks whether SplitService (or the terminal/IDE you launched it from) may use the microphone. Choose **Allow**.

If you previously chose **Don't Allow**, or if recordings capture only silence, open **System Settings > Privacy & Security > Microphone**, enable the app, and restart SplitService.

---

## 2. Projects and Folders

SplitService organizes your work into **projects**. A project is simply a folder on your computer that contains a `config.json` file and subfolders for recordings, exports, and temporary files.

By default, SplitService opens `~/SplitService` (a `SplitService` folder in your home directory) and remembers the last project you had open.

The **Project** panel on the right side of the window shows all active paths:

| Field | Default | Purpose |
| --- | --- | --- |
| **Project folder** | `~/SplitService` | Root folder for the current project. Click **Open...** to switch to or create another project folder. |
| **Configuration** | `<project>/config.json` | Read-only path to the project's settings file. You can copy this file to another computer to reuse the same settings. |
| **Recordings folder** | `<project>/recordings` | Stores full-service recordings (`service_YYYYMMDDTHHMMSSZ/source.wav` and `full_service.mp3`). |
| **Exports folder** | `<project>/exports` | Stores the individual split MP3 tracks inside an album subfolder. |
| **Temporary recordings folder** | `<project>/temp` | Stores raw WAV files while a recording is in progress so they can be recovered if the app or computer stops unexpectedly. |

- Click **Browse...** next to **Recordings folder**, **Exports folder**, or **Temporary recordings folder** to move that folder elsewhere.
- Click the **Reset** button (`↺`) next to a customized folder to restore its default location inside the project folder.
- You cannot switch projects while a recording, scheduled recording, or export is in progress.

---

## 3. Recording a Service

When SplitService opens, it starts in **Recording** mode.

### Audio settings

Before you start recording, you can adjust the project's recording settings on the right side of the recording toolbar:

- **Channels:** Choose **Mono** (default) or **Stereo**.
  - **Mono** averages stereo input channels into a single channel while recording.
  - Exported MP3 files are always encoded as mono.
- **MP3 bitrate:** Choose the average bitrate (ABR) in kbps for exported MP3 files (default: `128 kbps`). Available choices depend on the **Channels** setting (`32–192 kbps` for Mono, `64–320 kbps` for Stereo).
- Click the **Reset** button (`↺`) next to either setting to restore its default.

### Manual recording

1. Click **Record** to start recording from your system's default input device.
   - The button changes to **Stop**, the elapsed timer (`0:00:00`) begins counting, and the live waveform scrolls in the timeline below.
   - Audio is written continuously to `temp/recording_YYYYMMDDTHHMMSSZ.wav`.
2. Click **Pause** at any time to skip incoming audio without ending the recording. Click **Resume** to continue recording into the same file.
3. Click **Stop** when the service ends.
   - SplitService finalizes the WAV file, moves it to `<recordings>/service_YYYYMMDDTHHMMSSZ/source.wav`, exports `<recordings>/service_YYYYMMDDTHHMMSSZ/full_service.mp3`, and automatically opens `source.wav` in the **Editor** view.

### Scheduling a recording

You can schedule a one-off recording to start automatically at a future date and time:

1. Click **Schedule start** to open the schedule panel.
2. Set **Start at** to the desired date and time (defaults to 5 minutes from now).
3. Choose an automatic stop option:
   - **Do not stop automatically** — records until you click **Stop**.
   - **Stop after** — stops automatically after a set duration (`H:mm`, defaults to `2:00`).
   - **Stop at** — stops automatically at a specific date and time.
4. Click **Set schedule**. A countdown appears below the controls.
   - Click **Cancel schedule** (or toggle **Schedule start** off) to disarm the schedule before it begins.
   - If you are editing a file when the scheduled start time arrives, SplitService automatically switches back to Recording mode and starts recording.
   - Once a scheduled recording with an automatic stop is running, a **Keep recording** button appears next to the stop countdown. Click **Keep recording** if the service runs long and you want to stop it manually instead.

### Crash recovery

While recording, SplitService updates the WAV file header roughly once per second. If the application or computer stops unexpectedly, the unfinished recording remains in the project's **Temporary recordings folder**.

The next time you start SplitService or open that project, an **Unfinished recordings** dialog lists any leftover files and offers three choices:

- **Recover selected** — repairs the WAV headers, moves the selected recordings into service folders, and exports their `full_service.mp3` files.
- **Delete selected** — permanently deletes the selected temporary files.
- **Decide later** — closes the dialog and leaves the files in the temp folder until next time.

---

## 4. Opening an Existing Audio File

You do not have to record inside SplitService to split a file:

- Click **Open audio file...** and select any `.mp3` or `.wav` file (the file picker opens in the project's Recordings folder by default).
- If you previously edited a file during the current session and returned to Recording mode, click **Edit recording** to jump straight back to that file with its saved edits.

---

## 5. Editing and Splitting Tracks

In **Editor** mode, the shared timeline displays the audio waveform with a time ruler at the top and a red vertical **playhead** line.

### Navigating and zooming the timeline

- **Move the playhead:** Click anywhere on the waveform, or click and drag across it.
- **Play / Pause:** Click **Play** (or press `Space`). When paused near the end of the file, pressing Play restarts from `0:00:00`.
- **Zoom:** Click **Zoom in**, **Zoom out**, or **Show all**, or scroll the **mouse wheel** over the waveform to zoom in and out centered on the cursor.
- **Scroll:** Drag the horizontal scrollbar below the timeline when zoomed in.
- **Jump to a track:** Click any track in the **Track list** on the bottom left to move the playhead to that track's start.

### Auto-edit

Click **Auto-edit** to let SplitService find the tracks in a full service recording. It looks for the sermonette, the announcements and the sermon, and for local announcements after the closing prayer when there are any. Songs, prayers and introductions are left out. Each track starts half a second after the host has introduced it and ends half a second after the speaker stops. The local announcements start where the closing prayer ends.

- It takes a minute or two for a long recording. The edit buttons wait while it runs, and closing the file cancels it.
- Any tracks you had already made are replaced. Click **Undo** to bring them back.
- The status line says which service layout was recognised, how sure SplitService is (**high**, **medium** or **low**), and which tracks to check. Tracks that need a look are marked "please check" in the track list until you change them.
- If no layout fits, no tracks are made and the status line says why.
- Auto-edit is a first draft. Listen to the start and end of each track and fine-tune them by dragging the edges.

### Creating tracks

1. Move the playhead to where a track should begin (outside any existing track).
2. Click **Cut track** (or press `C`). A yellow dashed line marks the pending track start.
3. Move the playhead to where the track should end and click **Cut track** (or press `C`) again.
   - The new track appears shaded green on the timeline (brighter green when the playhead is inside it), with a green start edge and an orange end edge, and is added to the track list.
   - Tracks cannot overlap each other and must be at least `0.1` seconds long.

### Resizing and deleting tracks

- **Resize a track:** Hover over the green start edge or orange end edge of any track on the timeline until the cursor changes to a horizontal resize arrow (`↔`), then drag the edge left or right. Edges stop automatically at neighboring tracks.
- **Delete a track:** Place the playhead inside a track and click **Delete track** (or press `D`). Deleting a track only removes the split marker—it does not alter the underlying audio file.

### Removing sections inside a track

To cut out a section inside a track (for example, a cough, dead air, or an audio glitch):

1. Move the playhead inside the track where the unwanted section begins.
2. Click **Cut out** (or press `C` while the playhead is inside a track). A pink dashed line marks the pending removal start.
3. Move the playhead to where the unwanted section ends (within the same track) and click **Cut out** (or press `C`) again.
   - The removed section appears shaded with red diagonal stripes. When exported, that section is omitted and the surrounding audio is joined seamlessly.
4. To undo a single removal later, move the playhead inside the red-striped region and click **Restore section**.

### Undo and Redo

- Click **Undo** or **Redo** to step backward or forward through track creations, deletions, resizes, removals, and restorations (up to 200 steps).
- Edits are automatically saved to disk as you make them (`edits.json` next to `source.wav`, or `<filename>.edits.json` for external files), so closing and reopening the file restores your work. (Metadata changes are also saved immediately, though they are not part of the Undo/Redo stack.)

### Keyboard shortcuts

| Key | Action |
| --- | --- |
| `Space` | Play or pause |
| `C` | Cut track (outside a track), Cut out (inside a track), or finish a pending cut |
| `D` | Delete the track under the playhead |
| `Left` or `J` | Nudge the playhead backward (step scales with zoom level) |
| `Right` or `K` | Nudge the playhead forward (step scales with zoom level) |
| `H` | Page backward one full visible screen |
| `L` | Page forward one full visible screen |

> **Tip:** If you are typing in a metadata text field, press `Enter` or click on the waveform to return keyboard focus to the timeline shortcuts.

---

## 6. Track Metadata and Exporting

### Editing metadata

The **Metadata** panel displays tags for the track currently under the playhead (except **Album**, which applies to all tracks in the session):

| Field | Default value |
| --- | --- |
| **Title** | `<name>_YYYY_MM_DD`, where `<name>` defaults to `sermonette` (track 1), `announcements` (track 2), `sermon` (track 3), and `track_<n>` for later tracks |
| **Artist** | Blank |
| **Album** | `service_YYYYMMDDTHHMMSSZ` (matching the service folder or file timestamp) |
| **Year** | Four-digit year of the recording (`YYYY`) |
| **Comment** | Blank |

The fourth track made by Auto-edit is titled `local_announcements_YYYY_MM_DD`.

Click the **Reset** button (`↺`) next to any field to revert it to its default value.

### Voices

SplitService can fill in the **Artist** of a track when it recognises the speaker's voice.

1. Type the speaker's name in **Artist** on one of their tracks and click **Save voice**. SplitService keeps three short samples of the voice.
2. From then on, **Auto-edit** fills in the Artist of tracks with that voice. To do it for a single track, put the playhead on the track and click **Identify speaker**. It never replaces an Artist you typed; it only tells you what it heard.
3. Click **Manage voices** to rename or delete saved voices. Save voices from a few different days to make recognition more reliable.

A voice is only recognised when three samples taken throughout the track all match the same saved speaker. Voices are stored in `voices.db` in the project folder and never leave your computer. Set `speaker_recognition` to `false` in `config.json` to turn this off.

### Exporting tracks

1. Click **Export tracks** (or **Save and exit** in the bottom-right corner to export and then close SplitService).
2. SplitService writes each track as a mono MP3 file into `<exports_dir>/<album>/` named:
   - `01_<title>.mp3`
   - `02_<title>.mp3`
   - `03_<title>.mp3` (and so on)
3. Each MP3 is tagged with ID3v2.3 and ID3v1 metadata (`title`, `artist`, `album`, `date`/`year`, `track` as `N/Total`, and `comment`).

### Automatic cleanup of exported services

Once a service's tracks have been exported without subsequent edits, closing the project or quitting SplitService automatically deletes that service's large raw `source.wav` and temporary `edits.json` file to save disk space, while keeping `full_service.mp3` and your exported track MP3s. Services that have not been exported (or were edited after their last export) keep their `source.wav` and `edits.json`.
