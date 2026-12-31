import subprocess

import imageio_ffmpeg
import numpy as np

from splitservice.recordings import FULL_SERVICE_FILENAME, SOURCE_FILENAME, find_unfinished, finish_recording
from splitservice.wav import WavWriter

SAMPLERATE = 16000


def make_recording(temp_dir, channels=2, seconds=2, close=True):
    temp_dir.mkdir(exist_ok=True)
    path = temp_dir / "recording_20261230T100000Z.wav"
    writer = WavWriter(path, SAMPLERATE, channels)
    noise = np.random.default_rng(1).normal(0, 3000, (seconds * SAMPLERATE, channels))
    writer.write(noise.astype(np.int16))
    if close:
        writer.close()
    return path


def probe(path):
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True)
    return result.stderr


def test_find_unfinished_lists_only_recordings_oldest_first(tmp_path):
    (tmp_path / "recording_20261230T110000Z.wav").touch()
    (tmp_path / "recording_20261229T090000Z.wav").touch()
    (tmp_path / "notes.txt").touch()
    assert [p.name for p in find_unfinished(tmp_path)] == [
        "recording_20261229T090000Z.wav",
        "recording_20261230T110000Z.wav",
    ]
    assert find_unfinished(tmp_path / "missing") == []


def test_finish_recording_moves_wav_and_exports_mono_mp3(tmp_path):
    wav = make_recording(tmp_path / "temp")
    recordings = tmp_path / "recordings"

    service_dir = finish_recording(wav, recordings, 128)

    assert service_dir == recordings / "service_20261230T100000Z"
    assert not wav.exists()
    assert (service_dir / SOURCE_FILENAME).exists()
    info = probe(service_dir / FULL_SERVICE_FILENAME)
    assert "Audio: mp3" in info and "mono" in info


def test_finish_recording_recovers_file_that_was_never_closed(tmp_path):
    wav = make_recording(tmp_path / "temp", close=False)  # header still says zero length, like after a crash
    service_dir = finish_recording(wav, tmp_path / "recordings", 128)
    assert abs(duration_seconds(probe(service_dir / FULL_SERVICE_FILENAME)) - 2) < 0.2


def test_bitrate_setting_is_the_average_bitrate(tmp_path):
    sizes = {}
    for kbps in (64, 128):
        wav = make_recording(tmp_path / f"temp{kbps}", channels=1, seconds=10)
        mp3 = finish_recording(wav, tmp_path / f"recordings{kbps}", kbps) / FULL_SERVICE_FILENAME
        sizes[kbps] = mp3.stat().st_size * 8 / 10 / 1000  # average kbps over the 10 seconds
    # ABR is approximate on white noise, and the ffmpeg builds differ: the Linux one gives 48 kbps for 64
    # and 70 kbps for 128, the macOS one 62 and 109. So check the range and that the setting has an effect.
    for kbps, average in sizes.items():
        assert 0.4 * kbps < average < 1.2 * kbps
    assert sizes[128] > 1.3 * sizes[64]


def duration_seconds(ffmpeg_info):
    stamp = ffmpeg_info.split("Duration: ")[1].split(",")[0]  # h:mm:ss.cc
    hours, minutes, seconds = stamp.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
