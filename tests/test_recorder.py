import wave

import numpy as np

from fakes import FakeStream
from splitservice.recorder import BLOCKSIZE, Recorder, recording_filename


def make_recorder(tmp_path, *, mono, input_channels):
    streams = []

    def open_stream(**kwargs):
        streams.append(FakeStream(**kwargs))
        return streams[0]

    recorder = Recorder(
        tmp_path / "recording_20261230T100000Z.wav",
        mono=mono,
        samplerate=8000,
        input_channels=input_channels,
        open_stream=open_stream,
    )
    recorder.start()
    return recorder, streams[0]


def block(left, right, frames=BLOCKSIZE):
    return np.array([[left, right]] * frames, dtype=np.int16)


def read_wav(path):
    with wave.open(str(path)) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        return w.getnchannels(), data.reshape(-1, w.getnchannels())


def test_mono_blends_left_and_right(tmp_path):
    recorder, stream = make_recorder(tmp_path, mono=True, input_channels=2)
    stream.feed(block(1000, 3000))
    recorder.stop()
    channels, data = read_wav(recorder.path)
    assert channels == 1
    assert len(data) == BLOCKSIZE
    assert set(data.ravel()) == {2000}


def test_stereo_keeps_both_channels(tmp_path):
    recorder, stream = make_recorder(tmp_path, mono=False, input_channels=2)
    stream.feed(block(1000, 3000))
    recorder.stop()
    channels, data = read_wav(recorder.path)
    assert channels == 2
    assert (data[0] == [1000, 3000]).all()


def test_single_input_channel_is_recorded_as_mono_even_if_stereo_requested(tmp_path):
    recorder, stream = make_recorder(tmp_path, mono=False, input_channels=1)
    stream.feed(np.full((BLOCKSIZE, 1), 500, dtype=np.int16))
    recorder.stop()
    assert read_wav(recorder.path)[0] == 1


def test_pause_drops_audio_until_resumed(tmp_path):
    recorder, stream = make_recorder(tmp_path, mono=True, input_channels=2)
    stream.feed(block(100, 100))
    recorder.pause()
    stream.feed(block(9000, 9000))
    recorder.resume()
    stream.feed(block(200, 200))
    recorder.stop()
    _, data = read_wav(recorder.path)
    assert list(np.unique(data)) == [100, 200]
    assert recorder.elapsed_seconds == 2 * BLOCKSIZE / 8000


def test_peaks_have_one_min_max_pair_per_block(tmp_path):
    recorder, stream = make_recorder(tmp_path, mono=True, input_channels=2)
    stream.feed(block(-500, -500))
    stream.feed(block(700, 700))
    recorder.stop()
    assert recorder.peaks().tolist() == [[-500, -500], [700, 700]]
    assert recorder.error is None


def test_recording_filename_contains_date_and_time():
    from datetime import datetime, timezone

    assert recording_filename(datetime(2026, 12, 30, 14, 5, 9, tzinfo=timezone.utc)) == "recording_20261230T140509Z.wav"


def test_recorder_passes_selected_device_to_stream(tmp_path):
    received = []

    def open_stream(**kwargs):
        received.append(kwargs)
        return FakeStream(**kwargs)

    recorder = Recorder(
        tmp_path / "recording_20261230T100000Z.wav",
        mono=True,
        samplerate=8000,
        input_channels=1,
        device="USB Mic",
        open_stream=open_stream,
    )
    recorder.start()
    recorder.stop()
    assert received[0]["device"] == "USB Mic"


def test_list_input_devices_filters_outputs_and_handles_errors(monkeypatch):
    import sys
    from types import SimpleNamespace

    from splitservice.recorder import InputDevice, list_input_devices

    fake_sd = SimpleNamespace(
        query_devices=lambda: [
            {"index": 0, "name": "Speakers", "max_input_channels": 0, "default_samplerate": 48000.0},
            {"index": 1, "name": "USB Mic", "max_input_channels": 2, "default_samplerate": 44100.0},
        ]
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)
    assert list_input_devices() == [
        InputDevice(index=1, name="USB Mic", max_input_channels=2, default_samplerate=44100)
    ]

    def fail():
        raise RuntimeError("no audio")

    fake_sd.query_devices = fail
    assert list_input_devices() == []
