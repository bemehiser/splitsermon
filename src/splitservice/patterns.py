"""The orders a service can have, and the matcher that finds which one a list of segments follows.

A service is a list of songs, prayers and talks (section 2 of docs/auto-edit-design.md). The matcher
lines the segments found in a recording up with each template and keeps the cheapest alignment. It
knows nothing about audio, so it is tested with hand-written segment lists.

Everything is measured in "cost": 0 is a perfect fit and every oddity adds to it, so a skipped
announcement of a minute from the host costs little and a missing sermon costs a lot.
"""

from dataclasses import dataclass, field

from splitservice.segments import MUSIC, SPEECH, Segment

SONG = "song"
PRAYER = "prayer"
SERMONETTE = "sermonette"
ANNOUNCEMENTS = "announcements"
SERMON = "sermon"
LOCAL = "local_announcements"

# Pattern 6 is not in the design's list of five, but real recordings show it: the songs of pattern 3
# followed by local announcements after the closing prayer.
TEMPLATES: dict[int, tuple[str, ...]] = {
    1: (SONG, SONG, SONG, PRAYER, SERMONETTE, ANNOUNCEMENTS, SERMON, SONG, PRAYER),
    2: (SONG, SONG, SONG, PRAYER, SERMONETTE, SONG, ANNOUNCEMENTS, SERMON, SONG, PRAYER),
    3: (SONG, SONG, SONG, PRAYER, SERMONETTE, SONG, ANNOUNCEMENTS, SONG, SERMON, SONG, PRAYER),
    4: (SONG, SONG, SONG, PRAYER, SERMONETTE, ANNOUNCEMENTS, SERMON, SONG, PRAYER, LOCAL),
    5: (SONG, SONG, SONG, PRAYER, SERMONETTE, ANNOUNCEMENTS, SONG, SERMON, SONG, PRAYER, LOCAL),
    6: (SONG, SONG, SONG, PRAYER, SERMONETTE, SONG, ANNOUNCEMENTS, SONG, SERMON, SONG, PRAYER, LOCAL),
}

KEPT = (SERMONETTE, ANNOUNCEMENTS, SERMON, LOCAL)  # the items that become tracks, in the order they occur

# Usual length of each item in seconds. Outside the range costs more the further away it is.
PRIORS: dict[str, tuple[float, float]] = {
    SONG: (60, 420),
    PRAYER: (20, 240),
    SERMONETTE: (600, 1200),
    ANNOUNCEMENTS: (120, 720),
    SERMON: (2700, 5400),
    LOCAL: (30, 600),
}
# What it costs when an item of the template is not found at all.
MISSING_COST = {SONG: 1.5, PRAYER: 1.5, SERMONETTE: 6.0, ANNOUNCEMENTS: 5.0, SERMON: 8.0, LOCAL: 3.0}
LENGTH_COST = 4.0  # cost of being a whole usual length too short or too long
MAX_LENGTH_COST = 8.0
SHORT_TURN = 45.0  # seconds; a shorter stretch of speech at the edge of an item is probably the host talking
EDGE_COST = 1.0  # taking such a stretch into the item
EXTRA_UNIT_COST = 0.002  # per extra stretch of speech inside an item, so that equal fits take the fewest
FOREIGN_COST = {PRAYER: 0.1}  # per second of other voices (in stretches over FOREIGN_MIN) inside an item
FOREIGN_MIN = 10.0
TALK_FREE = 25.0  # seconds of the host talking between items that cost almost nothing to ignore
TAIL_FREE = 10.0  # seconds of speech after the last item that cost almost nothing to ignore
HEARD_BEFORE_COST = 0.6  # local announcements by a voice that was heard earlier in the service
LOCAL_MARGIN = 1.0  # cost the local announcements must win by to be sure
DOUBTFUL_LENGTH_COST = 1.0  # an item whose length costs this much is flagged


@dataclass(frozen=True)
class Item:
    label: str
    first: int  # index of the first and last segment of the item
    last: int
    start: float
    end: float
    length_cost: float

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass
class Fit:
    pattern: int
    cost: float
    items: list[Item] = field(default_factory=list)

    @property
    def kept(self) -> list[Item]:
        return [i for i in self.items if i.label in KEPT]


@dataclass
class Match:
    best: Fit | None
    fits: list[Fit]  # every template, cheapest first
    confidence: float
    notes: list[str] = field(default_factory=list)
    local_unsure: bool = False  # the other templates differ only in whether local announcements exist


def length_cost(label: str, seconds: float) -> float:
    low, high = PRIORS[label]
    if seconds < low:
        deviation = (low - seconds) / low
    elif seconds > high:
        deviation = (seconds - high) / high
    else:
        return 0.0
    return min(MAX_LENGTH_COST, LENGTH_COST * deviation)


def _skip_cost(segment: Segment, before_first_music: bool) -> float:
    if segment.kind == MUSIC:
        return 1.5 if segment.length >= 60 else 0.3
    if before_first_music or segment.speaker is None:  # nobody is speaking: applause, noise
        return 0.1
    return 0.05 + max(0.0, segment.length - TALK_FREE) / 30.0


def _tail_skip_cost(segment: Segment) -> float:
    """Skipping speech after the last item: more than a few seconds is probably something that was missed."""
    if segment.kind == MUSIC:
        return _skip_cost(segment, False)
    if segment.speaker is None:
        return 0.1
    return 0.05 + max(0.0, segment.length - TAIL_FREE) / 10.0


def _align(template: tuple[str, ...], segments: list[Segment]) -> Fit:
    n, m = len(template), len(segments)
    first_music = next((j for j, s in enumerate(segments) if s.kind == MUSIC), m)
    skip = [_skip_cost(s, j < first_music) for j, s in enumerate(segments)]
    heard_before = []  # whether the speaker of each segment was heard in an earlier segment
    seen: set[int] = set()
    for s in segments:
        heard_before.append(s.speaker in seen)
        if s.speaker is not None:
            seen.add(s.speaker)
    inf = float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    came_from: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0

    def relax(i: int, j: int, value: float, origin: tuple) -> None:
        if value < cost[i][j]:
            cost[i][j] = value
            came_from[i][j] = origin

    for i in range(n + 1):
        for j in range(m + 1):
            here = cost[i][j]
            if here == inf:
                continue
            if j < m:
                step = _tail_skip_cost(segments[j]) if i == n else skip[j]
                relax(i, j + 1, here + step, ("skip_segment", i, j))
            if i == n:
                continue
            label = template[i]
            relax(i + 1, j, here + MISSING_COST[label], ("skip_token", i, j))
            if j >= m:
                continue
            if label == SONG:
                if segments[j].kind == MUSIC:
                    relax(i + 1, j + 1, here + length_cost(label, segments[j].length), ("match", i, j, j))
                continue
            top = PRIORS[label][1] * 2
            main = segments[j]
            heard: dict[int | None, float] = {}  # speech per voice, in stretches long enough to be someone talking
            for k in range(j, m):
                segment = segments[k]
                if segment.kind != SPEECH:
                    break
                span = segment.end - segments[j].start
                if span > top:
                    break
                if segment.length > main.length:
                    main = segment
                if segment.length >= FOREIGN_MIN:
                    heard[segment.speaker] = heard.get(segment.speaker, 0.0) + segment.length
                extra = EXTRA_UNIT_COST * (k - j)
                if k > j:
                    for edge in (segments[j], segment):
                        if edge.length < SHORT_TURN and edge.speaker != main.speaker:
                            extra += EDGE_COST
                if label in FOREIGN_COST:
                    foreign = sum(heard.values()) - heard.get(main.speaker, 0.0)
                    extra += FOREIGN_COST[label] * foreign
                if label == LOCAL and heard_before[segments.index(main, j, k + 1)]:
                    extra += HEARD_BEFORE_COST
                relax(i + 1, k + 1, here + length_cost(label, span) + extra, ("match", i, j, k))

    items: list[Item] = []
    i, j = n, m
    while (i, j) != (0, 0):
        step = came_from[i][j]
        if step[0] == "skip_segment":
            j -= 1
        elif step[0] == "skip_token":
            i -= 1
        else:
            _, token, first, last = step
            label = template[token]
            start, end = segments[first].start, segments[last].end
            items.append(Item(label, first, last, start, end, length_cost(label, end - start)))
            i, j = token, first
    items.reverse()
    return Fit(0, cost[n][m], items)


def match(segments: list[Segment]) -> Match:
    """Find the template the segments follow best, and how sure that is."""
    if not segments:
        return Match(None, [], 0.0, ["There is no audio to look at."])
    fits = []
    for number, template in TEMPLATES.items():
        fit = _align(template, segments)
        fit.pattern = number
        fits.append(fit)
    fits.sort(key=lambda f: f.cost)
    best = fits[0]
    kept = {item.label for item in best.items}
    needed = {SERMONETTE, ANNOUNCEMENTS, SERMON}
    if not needed <= kept:
        missing = ", ".join(sorted(needed - kept))
        return Match(None, fits, 0.0, [f"Could not find the {missing} in this recording."])
    # Two templates that give the same tracks do not make the answer less certain, and neither does
    # a template that only adds or drops the local announcements: that is reported on its own.
    def outcome(fit: Fit, with_local: bool) -> list[tuple[str, int, int]]:
        return [(i.label, round(i.start), round(i.end)) for i in fit.kept if with_local or i.label != LOCAL]

    rivals = [f for f in fits[1:] if outcome(f, False) != outcome(best, False)]
    margin = (rivals[0].cost - best.cost) if rivals else 2.0
    local_rivals = [f for f in fits[1:] if outcome(f, False) == outcome(best, False) and outcome(f, True) != outcome(best, True)]
    local_unsure = bool(local_rivals) and local_rivals[0].cost - best.cost < LOCAL_MARGIN
    fit_quality = max(0.0, 1.0 - best.cost / 8.0)
    confidence = round(min(1.0, margin / 2.0) * 0.5 + fit_quality * 0.5, 2)
    notes: list[str] = []
    for item in best.kept:
        if item.length_cost > 0:
            low, high = PRIORS[item.label]
            word = "shorter" if item.length < low else "longer"
            notes.append(f"The {item.label.replace('_', ' ')} is {item.length / 60:.0f} min, {word} than usual.")
    return Match(best, fits, confidence, notes, local_unsure)
