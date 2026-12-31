from splitservice import patterns
from splitservice.patterns import (
    ANNOUNCEMENTS, LOCAL, PRAYER, SERMON, SERMONETTE, SONG, TEMPLATES, length_cost, match,
)
from splitservice.segments import MUSIC, SPEECH, Segment

HOST = 0
LENGTHS = {SONG: 120, PRAYER: 60, SERMONETTE: 900, ANNOUNCEMENTS: 400, SERMON: 3300, LOCAL: 120}


def service(labels, lengths=None, speakers=None):
    """Segments for a service made of these items, with the host introducing every talk but the local announcements.

    Returns the segments and the (start, end) of every item.
    """
    lengths = {**LENGTHS, **(lengths or {})}
    segments, spans = [], []
    clock = 0.0
    voice = 10  # every talk has a voice of its own unless speakers says otherwise

    def add(kind, seconds, speaker):
        nonlocal clock
        segments.append(Segment(clock, clock + seconds, kind, speaker))
        clock += seconds
        return segments[-1]

    for position, label in enumerate(labels):
        if label == SONG:
            add(MUSIC, lengths[SONG], None)
            spans.append((segments[-1].start, segments[-1].end))
            continue
        if label != LOCAL:
            add(SPEECH, 12, HOST)  # the host introduces the talk
        voice += 1
        talk = add(SPEECH, lengths[label], (speakers or {}).get(label, voice))
        spans.append((talk.start, talk.end))
    return segments, spans


def kept(result):
    return [(item.label, round(item.start), round(item.end)) for item in result.best.kept]


def test_every_template_is_recognised():
    for number, labels in TEMPLATES.items():
        segments, spans = service(labels)
        result = match(segments)
        assert result.best.pattern == number, number
        expected = [(label, round(a), round(b)) for label, (a, b) in zip(labels, spans) if label in patterns.KEPT]
        assert kept(result) == expected, number
        assert result.confidence >= 0.5, number


def test_the_hosts_introductions_are_not_part_of_the_talks():
    segments, spans = service(TEMPLATES[3])
    sermon = next(i for i in match(segments).best.kept if i.label == SERMON)
    assert sermon.length == LENGTHS[SERMON]
    assert segments[sermon.first - 1].speaker == HOST


def test_a_sermon_that_is_shorter_than_usual_still_matches_but_is_flagged():
    segments, _ = service(TEMPLATES[3], {SERMON: 38 * 60})
    result = match(segments)
    assert result.best.pattern == 3
    assert any("sermon is 38 min, shorter than usual" in note for note in result.notes)


def test_a_sermon_that_is_longer_than_usual_is_flagged():
    segments, _ = service(TEMPLATES[1], {SERMON: 100 * 60})
    assert any("sermon is 100 min, longer than usual" in note for note in match(segments).notes)


def test_a_missing_song_lowers_the_confidence_but_the_pattern_is_still_found():
    segments, _ = service(TEMPLATES[3])
    whole = match(segments)
    without = match([s for i, s in enumerate(segments) if i != 2])  # the first songs are 0, 2 and 4 (the host is between)
    assert without.best.pattern == 3
    assert without.confidence < whole.confidence


def test_an_extra_short_block_of_speech_is_ignored():
    segments, spans = service(TEMPLATES[2])
    extra = Segment(segments[0].start, segments[0].start + 8, SPEECH, HOST)
    shifted = [extra] + [Segment(s.start + 8, s.end + 8, s.kind, s.speaker) for s in segments]
    result = match(shifted)
    assert result.best.pattern == 2
    assert kept(result)[0][1] == round(spans[4][0] + 8)


def test_local_announcements_by_a_voice_heard_earlier_are_less_likely():
    labels = TEMPLATES[6]
    new, _ = service(labels)
    heard, _ = service(labels, speakers={LOCAL: HOST})
    assert match(new).best.pattern == 6
    assert match(heard).fits[0].cost > match(new).fits[0].cost


def test_without_a_final_new_speaker_there_are_no_local_announcements():
    segments, _ = service(TEMPLATES[3])
    assert LOCAL not in [i.label for i in match(segments).best.items]


def test_local_announcements_that_are_hard_to_tell_from_nothing_do_not_lower_the_confidence_of_the_rest():
    segments, _ = service(TEMPLATES[6])
    clear = match(segments)
    assert not clear.local_unsure
    # The same voice as the host and a very short talk: pattern 3 is nearly as good as pattern 6.
    heard, _ = service(TEMPLATES[6], {LOCAL: 25}, {LOCAL: HOST})
    result = match(heard)
    assert result.local_unsure
    assert result.confidence >= 0.5


def test_a_recording_that_does_not_look_like_a_service_has_no_match():
    result = match([Segment(0, 600, SPEECH, 1)])
    assert result.best is None
    assert "Could not find" in result.notes[0]


def test_no_segments_means_no_match():
    assert match([]).best is None


def test_lengths_inside_the_usual_range_cost_nothing_and_outside_cost_more_the_further_away():
    assert length_cost(SERMON, 3000) == 0
    assert 0 < length_cost(SERMON, 2400) < length_cost(SERMON, 1200)
    assert length_cost(SERMON, 100000) == patterns.MAX_LENGTH_COST
