import numpy as np
import pytest
from mutagen.id3 import ID3

from splitservice.edits import Track
from splitservice.export import export_tracks, safe_name
from splitservice.mp3 import export_mp3
from splitservice.peaks import compute_peaks
from splitservice.wav import WavWriter

RATE = 16000


def make_levels(path, levels):
    """A mono wav with one second at each level."""
    writer = WavWriter(path, RATE, 1)
    for level in levels:
        writer.write(np.full((RATE, 1), level, dtype=np.int16))
    writer.close()
    return path


def loudness(peaks, start, end):
    from splitservice.peaks import PEAKS_PER_SECOND

    return int(np.abs(peaks[int(start * PEAKS_PER_SECOND):int(end * PEAKS_PER_SECOND)]).max())




def test_segments_are_cut_out_and_joined(tmp_path):
    source = make_levels(tmp_path / "s.wav", [0, 20000, 0, 0, 8000, 0])
    export_mp3(source, tmp_path / "out.mp3", 128, segments=[(1, 2), (4, 5)])
    peaks, duration = compute_peaks(tmp_path / "out.mp3")
    assert duration == pytest.approx(2, abs=0.15)
    assert loudness(peaks, 0.2, 0.8) > 15000  # the loud second first
    assert 5000 < loudness(peaks, 1.2, 1.8) < 12000  # then the quieter one
    assert not list(tmp_path.glob("*.part"))


def test_a_failed_export_leaves_no_partial_file_and_keeps_an_existing_one(tmp_path):
    destination = tmp_path / "out.mp3"
    destination.write_bytes(b"good")
    with pytest.raises(RuntimeError):
        export_mp3(tmp_path / "missing.wav", destination, 128)
    assert destination.read_bytes() == b"good"
    assert not list(tmp_path.glob("*.part"))


def test_tags_are_written_as_id3v2_and_id3v1(tmp_path):
    source = make_levels(tmp_path / "s.wav", [3000, 3000])
    export_mp3(source, tmp_path / "out.mp3", 128, tags={"title": "sermon_2026_12_30", "artist": "", "date": "2026"})
    data = (tmp_path / "out.mp3").read_bytes()
    assert data[:3] == b"ID3"
    assert b"sermon_2026_12_30" in data[:2000] and b"TYER" in data[:2000]
    assert b"TPE1" not in data[:2000]  # the empty artist is left out
    assert data[-128:-125] == b"TAG"
    assert data[-128 + 93:-128 + 97] == b"2026"  # the ID3v1 year


def test_the_year_and_comment_are_written_and_there_is_no_genre(tmp_path):
    source = make_levels(tmp_path / "s.wav", [5000] * 4)
    metadata = [{"title": "sermon", "artist": "", "album": "service_x", "year": "2026", "comment": "recorded live"}]
    [path] = export_tracks(source, [Track(0, 3)], metadata, tmp_path / "out", 128)
    data = path.read_bytes()
    assert data[:4] == b"ID3\x03"
    tags = ID3(path)
    assert str(tags["COMM::eng"]) == "recorded live" and str(tags["TDRC"]) == "2026"  # mutagen reads TYER as TDRC
    assert b"TYER" in data[:2000] and b"TXXX" not in data[:2000] and b"TCON" not in data[:2000]
    assert data[-128:-125] == b"TAG" and data[-128 + 93:-128 + 97] == b"2026"
    assert data[-1] == 255  # no ID3v1 genre


def test_tracks_are_exported_in_order_with_their_metadata(tmp_path):
    source = make_levels(tmp_path / "s.wav", [5000] * 10)
    tracks = [Track(1, 4), Track(5, 9, removed=[(6, 7)])]
    metadata = [
        {"title": "sermonette_2026_12_30", "artist": "a", "album": "service_x", "year": "2026", "comment": ""},
        {"title": "sermon: part/2", "artist": "", "album": "service_x", "year": "2026", "comment": ""},
    ]
    paths = export_tracks(source, tracks, metadata, tmp_path / "out" / "service_x", 128)
    assert [p.name for p in paths] == ["01_sermonette_2026_12_30.mp3", "02_sermon_part_2.mp3"]
    assert compute_peaks(paths[0])[1] == pytest.approx(3, abs=0.15)
    assert compute_peaks(paths[1])[1] == pytest.approx(3, abs=0.15)  # 4 seconds less the removed one
    assert b"1/2" in paths[0].read_bytes()[:2000] and b"2/2" in paths[1].read_bytes()[:2000]


def test_safe_names():
    assert safe_name("sermon: part/2") == "sermon_part_2"
    assert safe_name("...") == "track"
    assert safe_name("ünï_ok-1.2") == "ünï_ok-1.2"
