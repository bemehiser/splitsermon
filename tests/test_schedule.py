from datetime import datetime, timedelta

from splitservice.schedule import Schedule

NOW = datetime(2026, 12, 30, 9, 0)


def test_valid_schedule_has_no_error():
    assert Schedule(start=NOW + timedelta(minutes=1)).validate(NOW) is None


def test_start_must_be_in_the_future():
    assert "future" in Schedule(start=NOW).validate(NOW)
    assert "future" in Schedule(start=NOW - timedelta(hours=1)).validate(NOW)


def test_stop_time_must_be_after_start():
    start = NOW + timedelta(hours=1)
    assert "after the start" in Schedule(start=start, stop_at=start).validate(NOW)
    assert Schedule(start=start, stop_at=start + timedelta(minutes=1)).validate(NOW) is None


def test_max_length_must_be_positive():
    start = NOW + timedelta(hours=1)
    assert "longer than zero" in Schedule(start=start, max_length=timedelta(0)).validate(NOW)


def test_stop_deadline():
    start = NOW + timedelta(hours=1)
    assert Schedule(start=start).stop_deadline(start) is None
    assert Schedule(start=start, max_length=timedelta(hours=2)).stop_deadline(start) == start + timedelta(hours=2)
    # The length counts from when recording really started, which can be a little after the schedule.
    late = start + timedelta(seconds=3)
    assert Schedule(start=start, max_length=timedelta(hours=2)).stop_deadline(late) == late + timedelta(hours=2)
    stop_at = start + timedelta(hours=3)
    assert Schedule(start=start, stop_at=stop_at).stop_deadline(late) == stop_at
