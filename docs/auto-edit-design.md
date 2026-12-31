# Automatic Editing: Design (draft)

Status: draft, with open questions (section 10). Nothing here is implemented.

Decided so far: lightweight ONNX models for speech, speaker and music detection, plus optional offline speech-to-text (faster-whisper) on the MC's introductions (Q1).

## 1. Goal

One click on **Auto-edit** in the editor turns a full service recording into the tracks worth keeping: sermonette, announcements, sermon, and, in templates 4 and 5, local announcements. It drops the songs, the prayers and the MC's introductions. The result lands on the timeline as ordinary tracks, so the user can adjust and then export as usual.

A second, optional feature recognises the speaker from saved voice stamps and fills in the track's Artist.

Non-goals: transcribing whole services, editing inside a track (removed sections), or changing recording and export.

## 2. What we know about a service

The order is one of five templates. Every item after the songs is introduced by the MC, who is also the song leader, and the speaker changes at every transition.

| # | Template |
| --- | --- |
| 1 | 3 songs, prayer, sermonette, announcements, sermon, song, prayer |
| 2 | 3 songs, prayer, sermonette, song, announcements, sermon, song, prayer |
| 3 | 3 songs, prayer, sermonette, song, announcements, song, sermon, song, prayer |
| 4 | 3 songs, prayer, sermonette, announcements, sermon, song, prayer, local announcements |
| 5 | 3 songs, prayer, sermonette, announcements, song, sermon, song, prayer, local announcements |

Duration priors: sermonette 10 to 20 min, sermon 45 to 90 min. Songs are about 3 to 5 min each (to confirm). Announcements and prayer lengths are unknown (to confirm).

The kept tracks always come in the order sermonette, announcements, sermon, and then local announcements when the template has them (Q3: kept as a 4th track). The first three match the existing default titles in `config.py` (`metadata_titles`), so their default metadata is already right.

The 4th track needs a title. `metadata_titles` in an existing project's `config.json` has only three entries, because `Config` writes every value to disk, so changing `DEFAULTS` alone would not reach those projects. Auto-edit therefore sets the 4th track's title explicitly with `set_metadata(3, "title", "local_announcements_<date>")` (the same `<name>_<date>` form `default_metadata()` produces), and `DEFAULTS["metadata_titles"]` gains `"local_announcements"` for new projects.

## 3. User experience

- An **Auto-edit** button sits in the edit row of `EditorView`, next to Cut track and Undo. It is enabled once audio is loaded.
- Click: a progress state shows in the status line ("Analysing audio... 40%"), and the edit buttons are disabled while it runs. It runs in a worker thread, like `PeaksWorker`.
- When it finishes, the tracks appear on the timeline exactly as if the user had cut them. The status line says what it decided, for example "Matched pattern 2. Created 3 tracks. Confidence: high."
- The whole auto-edit is **one undo step**. Undo returns the timeline to what it was before the click.
- Afterwards nothing is special. The user can drag edges, cut out sections, delete tracks, edit metadata and export.
- If confidence is low, the tracks are still created, but the status line says which track is doubtful and the track gets a visible flag in the list (the user can check it, not be surprised later). It never refuses silently.
- If the pattern cannot be matched at all, no tracks are created and the status line explains why.

## 4. How it fits the current code

| Concern | Approach |
| --- | --- |
| Applying the edit | New `EditSession.replace_tracks(tracks)`: calls `begin_change()` once, replaces `self.tracks`, calls `save()`. It uses the same history, `edits.json` persistence and `exported` and `revision` handling as every other edit. Undo and redo work with no change. |
| Existing tracks | Decided (Q5): replaced without asking. Undo restores them in one step. Metadata the user set on the old tracks is part of the undo snapshot, so it comes back too; it is not carried over to the new tracks. |
| Background work | `AutoEditWorker(QThread)` in `editor_view.py`, with the same shape as `PeaksWorker` (`done` and `failed` signals, a progress signal). `unload()` must wait for it like it waits for the other workers. |
| UI refresh | After `replace_tracks`, call the existing `_refresh_edits()`. The timeline, track list and metadata form update the usual way. |
| Metadata | The recognised speaker is applied with `session.set_metadata(i, "artist", name)`. It is stored as an override, so the Revert button on the Artist field already works. |
| Audio input | Decoded from `source.wav` (or any opened file) through the bundled ffmpeg to 16 kHz mono `s16le`, streamed, like `compute_peaks()`. |

### New modules (flat, in `src/splitservice/`, matching the current layout)

| Module | Responsibility | Needs Qt or ML? |
| --- | --- | --- |
| `autoedit.py` | Orchestrates the pipeline: audio features, then segments, then pattern match, then `Track` list. Public entry point `analyse(path, progress) -> AutoEditResult`. | No |
| `segments.py` | `Segment` dataclass (`start`, `end`, `kind` = speech or music, `speaker` cluster id), merging and smoothing. | No |
| `patterns.py` | The five templates, duration priors, and the pure matcher that maps a segment list to labelled items with a score. | No |
| `audio_features.py` | Speech vs music vs silence per frame. | numpy, maybe onnxruntime |
| `speakers.py` | Speaker embeddings, change detection, clustering. | onnxruntime |
| `voices.py` | Voice stamp database (SQLite) and the 3-point recogniser. | stdlib sqlite3 |

The pure modules (`segments`, `patterns`) hold the decision logic, so they can be unit tested with hand-written segment lists, with no audio or models. That is where the risk is, so it is where the tests go.

## 5. Pipeline

```mermaid
flowchart LR
    A[source.wav] --> B[ffmpeg decode<br/>16 kHz mono]
    B --> C[Frame classifier<br/>speech / music / silence]
    B --> D[Speaker embeddings<br/>on speech frames]
    C --> E[Segments]
    D --> E
    E --> F[Pattern matcher<br/>5 templates + durations]
    F --> G[Track boundaries<br/>+ confidence]
    G --> H[EditSession.replace_tracks]
    G --> I[Voice recogniser<br/>3 probe points]
    I --> J[set_metadata artist]
```

### 5.1 Frame classification

Label each frame (for example 0.5 s) as speech, music (congregational singing, instruments) or silence. This separates songs from talking. Singing by a crowd and a single person speaking are very different signals, so a small pretrained audio classifier, or even band-energy and spectral-flux heuristics, should do. Which one depends on evaluation against real recordings (section 9).

### 5.2 Speakers

Compute a speaker embedding for each speech window (about 1.5 s, hop about 0.75 s). Cluster by cosine similarity. Where the embedding changes sharply, mark a speaker change. This gives each speech segment a cluster id, for example MC = A, prayer speaker = B, sermonette speaker = C.

The MC cluster is the one that appears in many short speech segments between the songs. Marking it lets the matcher treat "MC, then someone else" as an item boundary.

### 5.3 Segments

Merge neighbouring frames of the same kind and speaker, and absorb tiny gaps (a breath, a clap). The result is an ordered list such as:

```
music 0:00-4:10 | speech(A) 4:10-4:30 | music ... | speech(A) 12:02-12:20 | speech(B) 12:20-14:10 | speech(A) ...
```

### 5.4 Pattern matching

Each template is expanded into the sequence of segments it should produce, including the MC introduction before every non-song item:

```
S S S | MC PRAYER | MC SERMONETTE | MC ANNOUNCEMENTS | MC SERMON | S | MC PRAYER
```

Templates 4 and 5 end with local announcements, which are different. The service is watched as a webcast. The webcast ends after the closing prayer, and then someone from the local congregation, **not heard earlier in the service**, gives the local announcements. So the local announcements have **no MC introduction**; they are a final speech block by a speaker who is new to the recording:

```
... | S | MC PRAYER | (audio cuts directly) | LOCAL (new speaker)
```

The matcher aligns the observed segments to each template with dynamic programming, and scores each alignment:

- the kind agrees (music for songs, speech for the rest);
- the duration fits the prior for that item (sermonette 10 to 20 min, sermon 45 to 90 min, soft limits so a 9 or 95 minute item is penalised, not impossible);
- the MC speaker is the same across all introductions, and consecutive items have different speakers;
- the local announcements speaker is a cluster that appears nowhere earlier in the recording (templates 4 and 5 require it; templates 1 to 3 forbid a final new-speaker block);
- the MC says nothing after the closing prayer and the audio cuts directly to the local announcements, so there is no silence or sign-off to look for. The boundary is an abrupt change in the sound (a different noise floor, level or room acoustics) together with a new speaker, which is extra evidence for the boundary before the local announcements;
- optional: keywords from a short transcript of each MC introduction (section 5.7).

The best-scoring template wins. **Confidence** comes from two numbers: the margin between the best and second-best template, and how well the best one fits in absolute terms. The sermon alone is a strong anchor (it is the longest speech block by a wide margin), so even when songs are detected badly the sermonette and announcements can still be found relative to it.

### 5.5 Track boundaries

For each kept item:

- **start** = the end of the MC's introduction for that item (so the announcement "and now the sermonette" is cut away), **plus 0.5 s**;
- **end** = the moment the speaker stops (the start of the following music or MC introduction), **plus 0.5 s**;
- the two pads are config values (`auto_edit_start_pad_seconds` and `auto_edit_end_pad_seconds`, both default 0.5; Q8). The end pad is clamped so it never runs into the next item's audio (the MC's first words or the music), and tracks never overlap, as `EditSession` already requires (`MIN_LENGTH` and the overlap check).

Prayer, songs and MC introductions are simply not turned into tracks. Local announcements (templates 4 and 5) become the 4th track. There is no MC introduction to cut, so its start is the point where the audio cuts to the new speaker, and its end is where speech stops or the recording ends. Because the cut is direct, the closing prayer's end and the local announcements' start are the same instant, found by the change in sound and speaker rather than by a gap. For this track the start pad is **not** applied inward (the first words come right at the cut and would be clipped); the start is placed at the detected cut and the user can trim by hand. This is an assumption that goes beyond the "0.5 s after the MC finishes" rule, so it is worth confirming against a real recording.

### 5.6 Result type

```python
@dataclass
class AutoEditResult:
    pattern: int                      # 1..5, or 0 when nothing fits
    tracks: list[Track]               # start/end only; metadata filled by the recogniser
    confidence: float                 # 0..1
    notes: list[str]                  # shown in the status line, e.g. "Sermon is 38 min, shorter than usual."
    speakers: dict[int, Embeddings]   # per track, for the recogniser
```

### 5.7 Transcribing the MC introductions (optional, decided in Q1)

The MC announces each item by name ("...the sermonette will be given by..."). An offline speech-to-text model (`faster-whisper`, tiny or base) runs on just the MC's speech segments, 10 to 30 seconds each. It is cheap because it never touches the sermon or the songs.

The transcript is used two ways:

- **Label evidence.** Keywords such as "prayer", "sermonette", "announcements", "sermon", "song" add to or subtract from the matcher's score for a template. It breaks ties when durations alone cannot tell two templates apart (for example template 2 vs 3).
- **Speaker name.** "...by Mr. Smith" can suggest an Artist name when no voice stamp matches. It is only a suggestion and is never written to the track automatically.

It is optional: the matcher works without it, and a setting turns it off. If the model files are missing it is skipped and the status line says so.

## 6. Speaker recognition and voice stamps

### 6.1 Storage

A SQLite database, `voices.db` (stdlib `sqlite3`, no new dependency). Decided (Q6): it lives in the project root, next to `config.json`, so each project has its own voices and they travel with the project. Switching projects (`Project` in `project.py`) switches the database, and a project with no `voices.db` simply has no known speakers; the file is created the first time a voice is saved. The path is not configurable.

```sql
CREATE TABLE speaker (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE          -- what goes into Artist
);
CREATE TABLE voice_stamp (
    id INTEGER PRIMARY KEY,
    speaker_id INTEGER NOT NULL REFERENCES speaker(id) ON DELETE CASCADE,
    embedding BLOB NOT NULL,           -- float32 vector
    model TEXT NOT NULL,               -- embedding model id and version
    created TEXT NOT NULL,             -- ISO date
    source TEXT                        -- service folder, for the user's reference only
);
```

Stamps made with a different `model` are ignored (and offered for re-creation) after a model upgrade, because embeddings from different models cannot be compared. A schema version row follows the project's existing `*_version` habit.

### 6.2 Creating a stamp

Next to the Artist field, a **Save voice** button. It is enabled when the track has an Artist value. It takes probe windows from the track's speech (skipping removed sections), embeds them and stores them under that speaker's name. More stamps for the same person make recognition more robust (different days, different microphones).

### 6.3 Recognising

"Recognised based on 3 points throughout the message":

1. Pick 3 probe windows at about 20%, 50% and 80% of the track's speech-only time (about 20 to 30 s of speech each, from voice-active frames, so a pause or a song snippet is not used).
2. Embed each probe and compare it with every stored speaker (best similarity over that speaker's stamps).
3. A speaker is accepted only if **all 3 probes** pick the same speaker, each above a similarity threshold, and each clearly ahead of the runner-up (a margin).
4. Then set Artist with `set_metadata(i, "artist", name)`. Otherwise leave Artist untouched.

Three independent points protect against a guest voice (or a recording of a different person played in the message) fooling a single sample. The threshold and margin are config values and are tuned on real data.

Rules:

- Never overwrite an Artist the user already set for that track.
- Recognition is **optional**. A project setting turns it off, and it does nothing when the database is empty.
- It runs as part of Auto-edit, and an **Identify speaker** button in the edit row runs the same 3-point recognition on the track under the playhead (Q7). Used on its own, it is a normal edit through `set_metadata`; if the track already has an Artist the user typed, it reports the match in the status line instead of overwriting it, and the user can use the Artist field's own edit to accept it.

### 6.4 Privacy

A voice stamp is biometric data. It stays on the machine, is never uploaded, and a **Manage voices** dialog lists, renames and deletes speakers and their stamps.

## 7. Configuration

New keys in `config.json` (defaults in `config.py`; `config_version` stays 1 because adding keys is backward compatible with the `{**DEFAULTS, **loaded}` merge):

```json
{
  "auto_edit_start_pad_seconds": 0.5,
  "auto_edit_end_pad_seconds": 0.5,
  "speaker_recognition": true,
  "speaker_match_threshold": 0.6,
  "speaker_match_margin": 0.1
}
```

(Values are placeholders until tuned.)

## 8. Dependencies and packaging

The project bundles with PyInstaller for macOS, Windows and Linux (`platforms/splitservice.spec`), and currently ships PySide6, numpy, sounddevice, imageio-ffmpeg and mutagen. Machine-learning dependencies directly affect installer size and build risk.

**Chosen (Q1):** lightweight ONNX, plus optional speech-to-text.

| Part | Adds | Notes |
| --- | --- | --- |
| Voice activity, speaker embedding, music vs speech | `onnxruntime` plus small model files (about 2 MB, 25 MB and 15 MB) | Runs on CPU. No PyTorch. Models are bundled in the installer, so it works offline. |
| Speech-to-text on MC introductions | `faster-whisper` (CTranslate2) plus the tiny or base model, roughly 75 to 150 MB | Optional. Run only on short MC clips. Whether the model ships inside the installer or is a separate download is a packaging decision for phase 4. |

Rejected: PyTorch-based pipelines (pyannote and similar). They add gigabytes to the installer and often need a Hugging Face token.

Processing a 2 to 3 hour service should take on the order of a minute or two on a laptop CPU, because embeddings are computed only on speech frames. To be measured.

## 9. Testing

- `patterns.py` and `segments.py`: pure unit tests from hand-written segment lists. One test per template, plus: sermon shorter or longer than expected, a missing song, an extra short speech block, and no match.
- `EditSession.replace_tracks`: one undo step, persists to `edits.json`, clears `exported`, bumps `revision`, same style as `tests/test_edits.py`.
- `EditorView`: the button runs a fake analyser (injected, like `player_factory` is) and the timeline and track list show the tracks. Follows `tests/fakes.py` conventions, no models needed.
- `voices.py`: temporary SQLite file, enrolment, 3-of-3 acceptance, rejection when one probe disagrees, ignoring stamps from an old model.
- A **review script** (`tools/`, not part of the test suite) that runs the analyser over a folder of real recordings and writes, per recording, a report and audio clips to listen to (Q9: the user has a few recordings but cannot label them, so results are judged by ear, not scored against ground truth). The report lists the segments (kind, speaker cluster, start, end), the chosen template and confidence, and each track's boundaries. For every boundary it saves a short clip (for example 10 s before and 10 s after the cut) so a person can hear whether the cut is right. A second view prints the scores of all five templates, so a wrong choice can be understood.
- Because there is no ground truth, thresholds are chosen **conservatively** and fail safe: when unsure, the matcher lowers confidence and says so, rather than guessing; speaker recognition leaves Artist blank unless all 3 probes agree (6.3).

## 10. Open questions

| # | Question | Why it matters |
| --- | --- | --- |
| Q1 | ~~ONNX and speech-to-text?~~ **Decided:** lightweight ONNX models plus optional faster-whisper on MC introductions. | Resolved. |
| Q2 | ~~Durations?~~ **Decided:** songs 3 to 6 min, prayers 1 to 3 min, webcast announcements 3 to 10 min, local announcements 2 to 10 min (see section 2). | Resolved. |
| Q3 | ~~Local announcements?~~ **Decided:** kept as a 4th track titled `local_announcements`. | Resolved. |
| Q4 | **Mostly decided:** the local announcements are given by a speaker not heard earlier, with no MC introduction, and the MC says nothing after the closing prayer (the audio cuts directly to the local announcements). Still open: who gives the webcast announcements. Until answered, the matcher assumes nothing about that speaker and uses order and duration only. | Speaker rules in the matcher. |
| Q5 | ~~Existing tracks?~~ **Decided:** replaced without asking; Undo restores them. | Resolved. |
| Q6 | ~~Voice database location?~~ **Decided:** per project, `voices.db` next to `config.json`. | Resolved. |
| Q7 | ~~Recognition scope?~~ **Decided:** runs inside Auto-edit, and an **Identify speaker** button runs the same recognition on the track under the playhead. | Resolved. |
| Q8 | ~~Edge padding?~~ **Decided:** start 0.5 s after the MC finishes, end 0.5 s after the speaker stops; the user adjusts by hand. (Local announcements start: see 5.5.) | Resolved. |
| Q9 | ~~Real recordings?~~ **Decided:** a few real recordings exist but cannot be labelled; they are used to check results by ear. | Resolved. |
| Q10 | Same language and microphone setup every week, or do guests, other halls and other languages occur? | Speaker model choice and robustness. |

## 11. Suggested phases

1. **Core, no ML.** `Segment`, `patterns.py` matcher, `EditSession.replace_tracks`, the button, the worker and a fake analyser. Fully testable now.
2. **Audio analysis.** Frame classifier and speaker embeddings, the real analyser, the review script. Check against the real recordings by ear.
3. **Voice stamps.** `voices.py`, Save voice, Manage voices, 3-point recognition into Artist (inside Auto-edit), and the **Identify speaker** button.
4. **Optional.** MC speech-to-text to confirm labels.
o-edit), and the **Identify speaker** button.
4. **Optional.** MC speech-to-text to confirm labels.

## 12. Implementation notes

What was built and where it differs from the plan above. Phases 1 to 3 are done. Phase 4 (speech-to-text on the MC introductions) is **not implemented**: the matcher found the right layout on all 28 real recordings without it, so it was not worth a 75 to 150 MB model.

**Checked against real recordings.** 28 full services (75 to 105 min each, 44.1 kHz mono) were run through the analyser. All 28 matched a template, with confidence from 0.60 to 0.94. Whisper (`tiny.en`) transcripts of the audio around each cut on a sample of files, including the odd ones (a 27 min sermonette, a 36 min sermon, an 8 min sermonette after 9 min of other speech, and a service with a different structure), confirmed that the tracks start at the introductions and end after the speakers, to within a few seconds. Known quirks: a sermon can start a few seconds late or include a short extra announcement before it, and a track end can include some crowd noise.

**Differences from the plan.**

- **Pattern 6.** Almost every real service has the structure of template 3 (the prayer and the sermonette are one block of speech). Many also have local announcements after the closing prayer, which none of the five templates described. `TEMPLATES[6]` is template 3 plus local announcements.
- **Durations.** Real songs are 1.3 to 4 min, prayers 40 to 70 s and local announcements about 1 min, so the priors in `patterns.PRIORS` are wider than in section 2.
- **The announcements are usually given by the host,** who can also be the sermon speaker. A speaker's identity therefore says little about what is being said, and the matcher relies mainly on music/speech structure and durations. Speaker turns are used to place the edges of items. A local announcements speaker who was heard earlier in the recording only costs a little extra; it is not required to be new.
- **No separate voice-activity model.** YAMNet's speech score is used. Windows with a speech score below 0.5 (applause, noise) get no speaker. Short interruptions of a talk by the same voice (a cough, an "amen") are absorbed, but never across a song.
- **Confidence.** It is a mix of the fit cost and the margin to the best rival that gives *different tracks*. A rival that only adds or drops the local announcements does not lower it. Instead the local announcements track is flagged "please check" when the two are close.
- **Models.** `yamnet.onnx` (16 MB, Apache 2.0, from `zeropointnine/yamnet-onnx`) and `wespeaker.onnx` (26 MB, WeSpeaker ResNet34 on VoxCeleb, from sherpa-onnx). They are downloaded by `tools/fetch_models.py` and not kept in git. Decoding plus classifying takes about 7 s, and the embeddings about 1 min, for a 100 min recording.
- **Voice recognition thresholds.** Across the recordings the same speaker scored 0.85 to 0.96 and different speakers stayed under 0.5 (nothing between 0.5 and 0.7), so `speaker_match_threshold` is 0.6 and `speaker_match_margin` 0.1. Recognising or saving a voice decodes three 25 s samples and takes about 2 s.
- **Identify speaker** and **Save voice** run on the UI thread with a wait cursor, since they take about 2 s. Auto-edit does the recognition in its worker, one track at a time, after the analysis.
