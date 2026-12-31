import numpy as np
import pytest

from splitservice.mp3 import export_mp3
from splitservice.peaks import PEAKS_PER_SECOND, compute_peaks
from splitservice.wav import WavWriter


def write_wav(path, seconds_pattern, samplerate=16000, channels=1):
    """seconds_pattern: list of (seconds, amplitude) written as constant-level audio."""
    writer = WavWriter(path, samplerate, channels)
    for seconds, amplitude in seconds_pattern:
        writer.write(np.full((int(seconds * samplerate), channels), amplitude, dtype=np.int16))
    writer.close()
    return path


def test_peaks_follow_the_loudness_and_duration(tmp_path):
    path = write_wav(tmp_path / "a.wav", [(2, 0), (2, 12000), (1, 0)])
    peaks, duration = compute_peaks(path)
    assert duration == pytest.approx(5.0, abs=0.02)
    assert len(peaks) == pytest.approx(5 * PEAKS_PER_SECOND, abs=3)
    per_second = lambda s: peaks[s * PEAKS_PER_SECOND:(s + 1) * PEAKS_PER_SECOND]
    assert np.abs(per_second(0)[PEAKS_PER_SECOND // 10:]).max() < 200
    assert per_second(3)[:, 1].min() > 11000  # resampling keeps a constant level close to constant
    assert np.abs(per_second(4)[PEAKS_PER_SECOND // 10:]).max() < 200  # skip the filter ringing at the loud-to-quiet edge


def test_stereo_is_blended_to_one_channel(tmp_path):
    path = tmp_path / "a.wav"
    writer = WavWriter(path, 16000, 2)
    writer.write(np.tile(np.array([[10000, -10000]], dtype=np.int16), (16000, 1)))
    writer.close()
    peaks, _ = compute_peaks(path)
    assert np.abs(peaks[PEAKS_PER_SECOND // 10:]).max() < 300  # opposite channels cancel


def test_mp3_files_are_supported(tmp_path):
    wav = write_wav(tmp_path / "a.wav", [(3, 8000)])
    export_mp3(wav, tmp_path / "a.mp3", 128)
    peaks, duration = compute_peaks(tmp_path / "a.mp3")
    assert duration == pytest.approx(3.0, abs=0.15)
    assert peaks[:, 1].max() > 6000


def test_unreadable_file_raises(tmp_path):
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"not audio at all")
    with pytest.raises(RuntimeError, match="bad.mp3"):
        compute_peaks(bad)
