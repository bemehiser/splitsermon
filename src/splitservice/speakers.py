"""Speaker embeddings: a short clip of speech becomes 256 numbers that are close for the same voice."""

import numpy as np

from splitservice.models import SPEAKER, load_session

SAMPLERATE = 16000
EMBEDDING_SIZE = 256
_FRAME = 400  # 25 ms
_SHIFT = 160  # 10 ms
_FFT = 512
_MELS = 80
_BATCH = 64


def _mel_filters() -> np.ndarray:
    def to_mel(hz):
        return 1127.0 * np.log1p(hz / 700.0)

    low, high = to_mel(20.0), to_mel(SAMPLERATE / 2)
    centres = low + (high - low) * np.arange(_MELS + 2) / (_MELS + 1)
    bins = to_mel(np.arange(_FFT // 2 + 1) * SAMPLERATE / _FFT)
    left, middle, right = centres[:-2, None], centres[1:-1, None], centres[2:, None]
    up = (bins - left) / (middle - left)
    down = (right - bins) / (right - middle)
    return np.maximum(0.0, np.minimum(up, down)).astype(np.float32)


_FILTERS = _mel_filters()
_WINDOW = np.hamming(_FRAME).astype(np.float32)


def fbank(audio: np.ndarray) -> np.ndarray:
    """Log mel filterbank features (frames, 80) like Kaldi, for int16-scaled samples."""
    samples = audio.astype(np.float32)
    if len(samples) < _FRAME:
        return np.zeros((0, _MELS), dtype=np.float32)
    count = 1 + (len(samples) - _FRAME) // _SHIFT
    index = np.arange(_FRAME)[None, :] + _SHIFT * np.arange(count)[:, None]
    frames = samples[index]
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1].copy()  # pre-emphasis
    frames *= _WINDOW
    power = np.abs(np.fft.rfft(frames, n=_FFT, axis=1)) ** 2
    return np.log(np.maximum(power @ _FILTERS.T, np.finfo(np.float32).eps))


class SpeakerEmbedder:
    def __init__(self) -> None:
        self._session = load_session(SPEAKER)

    def embed_many(self, clips: list[np.ndarray]) -> np.ndarray:
        """One unit-length embedding per clip of float audio in -1..1 at 16 kHz; clips of equal length go in batches."""
        result = np.zeros((len(clips), EMBEDDING_SIZE), dtype=np.float32)
        features = [fbank(np.asarray(c) * 32768.0) for c in clips]
        features = [f - f.mean(axis=0, keepdims=True) if len(f) else f for f in features]
        by_length: dict[int, list[int]] = {}
        for i, f in enumerate(features):
            if len(f):
                by_length.setdefault(len(f), []).append(i)
        for indexes in by_length.values():
            for start in range(0, len(indexes), _BATCH):
                chosen = indexes[start:start + _BATCH]
                out = self._session.run(None, {"feats": np.stack([features[i] for i in chosen])})[0]
                result[chosen] = out
        norms = np.linalg.norm(result, axis=1, keepdims=True)
        return result / np.maximum(norms, 1e-9)

    def embed(self, clip: np.ndarray) -> np.ndarray:
        return self.embed_many([clip])[0]


# --- who speaks when ----------------------------------------------------------------------

WINDOW_SECONDS = 1.5  # the audio behind one embedding
HOP_SECONDS = 1.0
CHANGE_THRESHOLD = 0.45  # cosine distance between the voices before and after a point that counts as a change
CHANGE_SPAN = 3  # windows on each side of a point that are compared
MIN_TURN_SECONDS = 5.0  # shorter stretches are not used to find the voices, only given to the nearest one
SAME_VOICE_DISTANCE = 0.5  # voices closer than this are the same speaker
MIN_SIMILARITY = 0.25  # a window less like every voice than this belongs to none of them
SMOOTHING_WINDOWS = 3
MIN_RUN_SECONDS = 2.5


def change_points(embeddings: np.ndarray, threshold: float = CHANGE_THRESHOLD, span: int = CHANGE_SPAN) -> list[int]:
    """Indexes where the voice changes: the distance between the average of the windows before and after peaks."""
    count = len(embeddings)
    if count < 2:
        return []
    distance = np.zeros(count)
    for i in range(1, count):
        a = embeddings[max(0, i - span):i].mean(axis=0)
        b = embeddings[i:i + span].mean(axis=0)
        distance[i] = 1.0 - float(a @ b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)
    points: list[int] = []
    for i in range(1, count):
        near = distance[max(0, i - span):i + span + 1]
        if distance[i] >= threshold and distance[i] == near.max():
            if not points or i - points[-1] >= span:
                points.append(i)
    return points


def cluster(vectors: np.ndarray, weights: np.ndarray, max_distance: float = SAME_VOICE_DISTANCE) -> np.ndarray:
    """Average-linkage clustering by cosine distance. Returns a cluster number per vector."""
    members = [[i] for i in range(len(vectors))]
    centres = [vectors[i] / (np.linalg.norm(vectors[i]) + 1e-9) for i in range(len(vectors))]
    sizes = [float(w) for w in weights]
    while len(members) > 1:
        matrix = np.stack(centres)
        distance = 1.0 - matrix @ matrix.T
        np.fill_diagonal(distance, np.inf)
        a, b = np.unravel_index(np.argmin(distance), distance.shape)
        if distance[a, b] > max_distance:
            break
        merged = (centres[a] * sizes[a] + centres[b] * sizes[b])
        centres[a] = merged / (np.linalg.norm(merged) + 1e-9)
        sizes[a] += sizes[b]
        members[a] += members[b]
        del members[b], centres[b], sizes[b]
    labels = np.zeros(len(vectors), dtype=int)
    for number, indexes in enumerate(members):
        labels[indexes] = number
    return labels


def label_windows(embeddings: np.ndarray, group: np.ndarray, voiced: np.ndarray | None = None) -> np.ndarray:
    """A voice number for every window, -1 for a window with no voice in it (applause, noise).

    group says which stretch of speech a window belongs to, voiced which windows have someone speaking.
    Voices are looked for in the long turns (found by change_points) and every window is then given to
    the voice it is most like.
    """
    count = len(embeddings)
    labels = np.full(count, -1, dtype=int)
    if count == 0:
        return labels
    voiced = np.ones(count, dtype=bool) if voiced is None else voiced
    turns: list[tuple[int, int]] = []  # first and end index of every turn
    for g in np.unique(group):
        indexes = np.flatnonzero((group == g) & voiced)
        edges = [0, *change_points(embeddings[indexes]), len(indexes)]
        turns += [(indexes[a], indexes[b - 1] + 1) for a, b in zip(edges, edges[1:]) if b > a]
    long_turns = [t for t in turns if (t[1] - t[0]) * HOP_SECONDS >= MIN_TURN_SECONDS] or turns
    if not long_turns:
        return labels
    means = np.stack([embeddings[a:b][voiced[a:b]].mean(axis=0) for a, b in long_turns])
    weights = np.array([b - a for a, b in long_turns], dtype=float)
    owners = cluster(means, weights)
    centres = np.zeros((owners.max() + 1, embeddings.shape[1]))
    for owner, mean, weight in zip(owners, means, weights):
        centres[owner] += mean / (np.linalg.norm(mean) + 1e-9) * weight
    centres /= np.linalg.norm(centres, axis=1, keepdims=True) + 1e-9
    similarity = embeddings @ centres.T
    labels = similarity.argmax(axis=1)
    labels[(similarity.max(axis=1) < MIN_SIMILARITY) | ~voiced] = -1
    for g in np.unique(group):  # a median-like filter within each stretch of speech
        indexes = np.flatnonzero(group == g)
        part = labels[indexes]
        padded = np.pad(part, SMOOTHING_WINDOWS // 2, mode="edge")
        votes = [np.bincount(padded[i:i + SMOOTHING_WINDOWS] + 1).argmax() - 1 for i in range(len(part))]
        labels[indexes] = votes
    return labels


def speaker_segments(times: np.ndarray, group: np.ndarray, labels: np.ndarray, bounds: list[tuple[float, float]]) -> list:
    """Segments of speech with a speaker from window labels. times are the centres of the windows.

    bounds holds the start and end of every stretch of speech, in the order of the group numbers. Runs
    shorter than MIN_RUN_SECONDS go to a neighbour. Speakers are numbered as they are first heard; a
    stretch with nobody speaking has the speaker None.
    """
    from splitservice.segments import (
        SPEECH, Segment, absorb_interruptions, merge_neighbours, remove_short_runs, runs,
    )

    minimum = round(MIN_RUN_SECONDS / HOP_SECONDS)
    result: list[Segment] = []
    numbering: dict[int, int] = {}
    for g, (start, end) in enumerate(bounds):
        indexes = np.flatnonzero(group == g)
        if len(indexes) == 0:
            result.append(Segment(start, end, SPEECH, None))
            continue
        part = remove_short_runs(labels[indexes], {int(v): minimum for v in set(labels[indexes])})
        centres = times[indexes]
        for label, a, b in runs(part):
            first = start if a == 0 else (centres[a - 1] + centres[a]) / 2
            last = end if b == len(part) else (centres[b - 1] + centres[b]) / 2
            speaker = None if label < 0 else numbering.setdefault(int(label), len(numbering))
            result.append(Segment(float(first), float(last), SPEECH, speaker))
    return absorb_interruptions(merge_neighbours(result))


def embed_speech(
    samples: np.ndarray, bounds: list[tuple[float, float]], embedder: "SpeakerEmbedder", progress=None
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Embeddings of overlapping windows inside the stretches of speech: (centre times, group, embeddings)."""
    width, hop = round(WINDOW_SECONDS * SAMPLERATE), round(HOP_SECONDS * SAMPLERATE)
    starts, group = [], []
    for g, (a, b) in enumerate(bounds):
        first, last = round(a * SAMPLERATE), min(round(b * SAMPLERATE), len(samples))
        if last - first < width:
            continue
        offsets = np.arange(first, last - width + 1, hop)
        starts += list(offsets)
        group += [g] * len(offsets)
    vectors = []
    step = 512
    for i in range(0, len(starts), step):
        clips = [samples[s:s + width].astype(np.float32) / 32768.0 for s in starts[i:i + step]]
        vectors.append(embedder.embed_many(clips))
        if progress:
            progress(min(1.0, (i + step) / len(starts)), "Telling the voices apart...")
    embeddings = np.concatenate(vectors) if vectors else np.zeros((0, EMBEDDING_SIZE), dtype=np.float32)
    times = (np.array(starts, dtype=float) + width / 2) / SAMPLERATE
    return times, np.array(group, dtype=int), embeddings
