from datetime import datetime

from splitservice.config import DEFAULTS
from splitservice.edits import EditSession
from splitservice.recorder import format_stamp
from splitservice.metadata import default_metadata, effective_metadata, service_datetime

WHEN = datetime(2026, 12, 30, 15, 14, 42)
TITLES = DEFAULTS["metadata_titles"]


def defaults(index):
    return default_metadata(index, WHEN, TITLES)


def test_default_titles_follow_the_service_order_with_a_date():
    assert [defaults(i)["title"] for i in range(5)] == [
        "sermonette_2026_12_30",
        "announcements_2026_12_30",
        "sermon_2026_12_30",
        "local_announcements_2026_12_30",
        "track_5_2026_12_30",
    ]


def test_the_default_album_matches_the_service_folder_the_year_is_the_services_and_there_is_no_genre():
    assert defaults(0)["album"] == f"service_{format_stamp(WHEN)}"
    assert defaults(0)["year"] == "2026"
    assert defaults(0)["artist"] == ""
    assert defaults(0)["comment"] == ""
    assert "genre" not in defaults(0)


def test_the_service_time_comes_from_the_folder_name(tmp_path):
    folder = tmp_path / f"service_{format_stamp(WHEN)}"
    folder.mkdir()
    assert service_datetime(folder / "source.wav") == WHEN


def test_the_service_time_of_any_other_file_is_its_modified_time(tmp_path):
    audio = tmp_path / "old.mp3"
    audio.write_bytes(b"x")
    assert abs((service_datetime(audio) - datetime.now()).total_seconds()) < 60


def test_effective_metadata_applies_the_changes_over_the_defaults():
    session = EditSession(1000.0)
    session.track_start(10)
    session.track_end(100)
    assert effective_metadata(session, 0, defaults(0)) == defaults(0)
    session.set_metadata(0, "artist", "someone")
    session.set_album("my_album")
    values = effective_metadata(session, 0, defaults(0))
    assert values["artist"] == "someone" and values["album"] == "my_album"
    assert values["title"] == "sermonette_2026_12_30"


def test_a_genre_saved_by_an_older_version_is_not_exported():
    session = EditSession(1000.0)
    session.track_start(10)
    session.track_end(100)
    session.set_metadata(0, "genre", "Other")
    assert "genre" not in effective_metadata(session, 0, defaults(0))
