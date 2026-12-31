"""A one-off scheduled recording: when to start and, optionally, when to stop."""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Schedule:
    start: datetime
    max_length: timedelta | None = None  # stop this long after recording starts
    stop_at: datetime | None = None  # or stop at this time; only one of the two is used

    def validate(self, now: datetime) -> str | None:
        """Return a message describing what is wrong, or None if the schedule is usable."""
        if self.start <= now:
            return "The start time must be in the future."
        if self.max_length is not None and self.max_length <= timedelta(0):
            return "The maximum length must be longer than zero."
        if self.stop_at is not None and self.stop_at <= self.start:
            return "The stop time must be after the start time."
        return None

    def stop_deadline(self, started: datetime) -> datetime | None:
        """When the recording that started at `started` should be stopped automatically."""
        if self.max_length is not None:
            return started + self.max_length
        return self.stop_at
