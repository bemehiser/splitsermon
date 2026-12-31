import wave

import numpy as np

from splitservice.wav import HEADER_SIZE, WavWriter, repair_wav_header


def tone(frames, channels=1):
    return (np.sin(np.arange(frames) / 10) * 10000).astype(np.int16).reshape(-1, 1).repeat(channels, axis=1)


def test_closed_file_is_a_valid_wav(tmp_path):
    path = tmp_path / "a.wav"
    writer = WavWriter(path, 48000, 2)
    writer.write(tone(1000, 2))
    writer.close()
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getnframes(), w.getsampwidth()) == (2, 48000, 1000, 2)


def test_header_is_updated_while_recording(tmp_path):
    path = tmp_path / "a.wav"
    writer = WavWriter(path, 8000, 1)
    writer.write(tone(8000))  # one second triggers a header update
    writer.write(tone(100))  # not yet in the header
    crashed = tmp_path / "crashed.wav"
    crashed.write_bytes(path.read_bytes())  # copy as it is on disk, without closing
    with wave.open(str(crashed)) as w:
        assert w.getnframes() == 8000


def test_repair_uses_real_length_and_drops_partial_frame(tmp_path):
    path = tmp_path / "a.wav"
    writer = WavWriter(path, 8000, 2)
    writer.write(tone(500, 2))
    writer._file.flush()
    with open(path, "ab") as f:
        f.write(b"\x01\x02\x03")  # partial frame from an interrupted write
    repair_wav_header(path)
    assert path.stat().st_size == HEADER_SIZE + 500 * 4
    with wave.open(str(path)) as w:
        assert w.getnframes() == 500
