"""Voice stamps: who a speaker is, from three short samples of a track.

A stamp is the speaker embedding of a sample of a person's voice, saved under their name in voices.db
in the project root. It never leaves the machine. To recognise a track, three samples are taken
throughout it and the speaker is accepted only when all three agree (section 6 of
docs/auto-edit-design.md).
"""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from splitservice import audio_features as features
from splitservice import speakers
from splitservice.edits import Track
from splitservice.models import SPEAKER_MODEL_ID

VOICES_FILENAME = "voices.db"
SCHEMA_VERSION = 1
PROBE_POINTS = (0.2, 0.5, 0.8)  # where in the speech of a track the samples are taken
PROBE_SECONDS = 25.0
MIN_VOICED_WINDOWS = 5  # a sample with less speech than this is not used
VOICED = 0.5  # speech probability from which a window counts as someone speaking

_SCHEMA = """
CREATE TABLE speaker (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE voice_stamp (
    id INTEGER PRIMARY KEY,
    speaker_id INTEGER NOT NULL REFERENCES speaker(id) ON DELETE CASCADE,
    embedding BLOB NOT NULL,
    model TEXT NOT NULL,
    created TEXT NOT NULL,
    source TEXT
);
"""


class VoiceError(Exception):
    """A problem with the voice database; the message is meant for the user."""


@dataclass(frozen=True)
class Speaker:
    id: int
    name: str
    stamps: int  # usable stamps, made with the current model
    outdated: int  # stamps made with another model, which are ignored


@dataclass(frozen=True)
class Stamp:
    speaker_id: int
    name: str
    embedding: np.ndarray


class VoiceDatabase:
    """The speakers and stamps of a project. The file is only created when something is saved."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _connect(self, create: bool = False) -> sqlite3.Connection | None:
        if not create and not self.path.exists():
            return None
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA foreign_keys = ON")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            connection.close()
            raise VoiceError(f"{self.path.name} was made by a newer version of SplitService.")
        if version == 0:
            connection.executescript(_SCHEMA)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            connection.commit()
        return connection

    def speakers(self) -> list[Speaker]:
        connection = self._connect()
        if connection is None:
            return []
        with closing(connection):
            rows = connection.execute(
                "SELECT s.id, s.name, COALESCE(SUM(v.model = ?), 0), COALESCE(SUM(v.model != ?), 0) "
                "FROM speaker s LEFT JOIN voice_stamp v ON v.speaker_id = s.id "
                "GROUP BY s.id ORDER BY s.name COLLATE NOCASE",
                (SPEAKER_MODEL_ID, SPEAKER_MODEL_ID),
            ).fetchall()
        return [Speaker(*row) for row in rows]

    def stamps(self) -> list[Stamp]:
        """The stamps that can be compared: those made with the current model."""
        connection = self._connect()
        if connection is None:
            return []
        with closing(connection):
            rows = connection.execute(
                "SELECT s.id, s.name, v.embedding FROM voice_stamp v JOIN speaker s ON s.id = v.speaker_id "
                "WHERE v.model = ?", (SPEAKER_MODEL_ID,),
            ).fetchall()
        return [Stamp(i, name, np.frombuffer(blob, dtype=np.float32)) for i, name, blob in rows]

    def add_stamps(self, name: str, embeddings: np.ndarray, source: str = "") -> None:
        """Save embeddings as stamps of the speaker with this name, who is added when new."""
        name = name.strip()
        if not name:
            raise VoiceError("A voice needs a name.")
        with closing(self._connect(create=True)) as connection, connection:
            connection.execute("INSERT OR IGNORE INTO speaker (name) VALUES (?)", (name,))
            speaker_id = connection.execute("SELECT id FROM speaker WHERE name = ?", (name,)).fetchone()[0]
            connection.executemany(
                "INSERT INTO voice_stamp (speaker_id, embedding, model, created, source) VALUES (?, ?, ?, ?, ?)",
                [
                    (speaker_id, np.asarray(e, dtype=np.float32).tobytes(), SPEAKER_MODEL_ID, date.today().isoformat(), source)
                    for e in embeddings
                ],
            )

    def rename(self, speaker_id: int, name: str) -> None:
        name = name.strip()
        if not name:
            raise VoiceError("A voice needs a name.")
        try:
            with closing(self._connect(create=True)) as connection, connection:
                connection.execute("UPDATE speaker SET name = ? WHERE id = ?", (name, speaker_id))
        except sqlite3.IntegrityError:
            raise VoiceError(f"There is already a voice called {name}.") from None

    def delete(self, speaker_id: int) -> None:
        """Remove a speaker and all their stamps."""
        connection = self._connect()
        if connection is not None:
            with closing(connection), connection:
                connection.execute("DELETE FROM speaker WHERE id = ?", (speaker_id,))


def decide(probes: np.ndarray, stamps: list[Stamp], threshold: float, margin: float) -> str | None:
    """The name of the speaker all the probes agree on, or None.

    Every probe must be most like the same speaker, at least threshold similar to them (cosine
    similarity of their best stamp), and ahead of the next speaker by margin.
    """
    if len(probes) == 0 or not stamps:
        return None
    names = sorted({s.name for s in stamps})
    chosen = set()
    for probe in probes:
        best = {name: max(float(probe @ s.embedding) for s in stamps if s.name == name) for name in names}
        ranked = sorted(best.items(), key=lambda item: item[1], reverse=True)
        name, similarity = ranked[0]
        if similarity < threshold or (len(ranked) > 1 and similarity - ranked[1][1] < margin):
            return None
        chosen.add(name)
    return chosen.pop() if len(chosen) == 1 else None


AudioSource = Callable[[float, float], np.ndarray]  # (start, length in seconds) to int16 samples


def probe_spans(track: Track, seconds: float = PROBE_SECONDS) -> list[tuple[float, float]]:
    """(start, length) of the samples to take: at 20%, 50% and 80% of the track's kept audio, inside it."""
    parts = track.segments()
    total = sum(b - a for a, b in parts)
    spans = []
    for point in PROBE_POINTS:
        left = point * total
        for a, b in parts:  # the part of the track the point falls in
            if left <= b - a:
                break
            left -= b - a
        length = min(seconds, b - a)
        start = min(max(a + left - length / 2, a), b - length)
        spans.append((start, length))
    return spans


def probe_embeddings(
    track: Track, audio: AudioSource, embedder: "speakers.SpeakerEmbedder | None" = None
) -> np.ndarray:
    """One embedding per sample with enough speech in it (fewer than three if the track is quiet)."""
    embedder = embedder or speakers.SpeakerEmbedder()
    found = []
    for start, length in probe_spans(track):
        samples = audio(start, length)
        speech, _ = features.classify(samples)
        times, group, embeddings = speakers.embed_speech(samples, [(0.0, len(samples) / features.SAMPLERATE)], embedder)
        centres = (np.arange(len(speech)) + 1) * features.FRAME_SECONDS
        voiced = embeddings[np.interp(times, centres, speech) >= VOICED] if len(times) else embeddings
        if len(voiced) >= MIN_VOICED_WINDOWS:
            mean = voiced.mean(axis=0)
            found.append(mean / (np.linalg.norm(mean) + 1e-9))
    return np.array(found, dtype=np.float32).reshape(-1, speakers.EMBEDDING_SIZE)


def audio_from(path: Path) -> AudioSource:
    return lambda start, length: features.decode(path, start=start, length=length)


def identify(
    path: Path, track: Track, database: VoiceDatabase, threshold: float, margin: float,
    embedder: "speakers.SpeakerEmbedder | None" = None,
) -> str | None:
    """The saved speaker the track's voice belongs to, or None when it is not certain."""
    stamps = database.stamps()
    if not stamps:
        return None
    probes = probe_embeddings(track, audio_from(path), embedder)
    return decide(probes, stamps, threshold, margin) if len(probes) == len(PROBE_POINTS) else None


def save_voice(
    path: Path, track: Track, name: str, database: VoiceDatabase, source: str = "",
    embedder: "speakers.SpeakerEmbedder | None" = None,
) -> int:
    """Save samples of the track's voice under a name. Returns how many were saved."""
    probes = probe_embeddings(track, audio_from(path), embedder)
    if len(probes) == 0:
        raise VoiceError("There is not enough speech on this track to save a voice.")
    database.add_stamps(name, probes, source)
    return len(probes)
