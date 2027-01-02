import numpy as np
from fakes import FakePlayer, FakeStream

from splitservice.app import MainWindow
from splitservice.project import Project
from splitservice.recorder import BLOCKSIZE, InputDevice
from splitservice.recordings import FULL_SERVICE_FILENAME, SOURCE_FILENAME
from splitservice.recovery_dialog import RECOVER, RecoveryDialog


def make_window(qtbot, tmp_path, input_channels=2, devices=(), input_settings=None):
    streams = []

    def open_stream(**kwargs):
        stream = FakeStream(**kwargs)
        stream.options = kwargs
        streams.append(stream)
        return streams[-1]

    window = MainWindow(
        Project(tmp_path / "church"),
        tmp_path / "user",
        input_settings=input_settings or (lambda: (16000, input_channels)),
        input_devices=lambda: list(devices),
        open_stream=open_stream,
        player_factory=FakePlayer,
        animation_ms=0,
    )
    qtbot.addWidget(window)
    window.show()
    return window, streams


def noise(frames=BLOCKSIZE):
    return np.random.default_rng(2).normal(0, 3000, (frames, 2)).astype(np.int16)


def test_record_pause_stop_saves_service_with_mp3(qtbot, tmp_path):
    window, streams = make_window(qtbot, tmp_path)
    view = window.recording_view

    view.record_button.click()
    assert view.is_recording
    assert view.record_button.text() == "Stop"
    assert not window.paths_panel.isEnabled()
    temp_files = list((window.project.root / "temp").glob("recording_*.wav"))
    assert len(temp_files) == 1

    streams[0].feed(noise(16000))
    view.pause_button.click()
    assert view.pause_button.text() == "Resume"
    streams[0].feed(noise(16000))  # dropped while paused
    view.pause_button.click()
    streams[0].feed(noise(16000))
    qtbot.waitUntil(lambda: view.elapsed_label.text() == "0:00:02")
    assert len(window.editor_view.timeline.peaks) == 2

    with qtbot.waitSignal(view.service_saved, timeout=20000) as saved:
        view.record_button.click()
    service_dir = saved.args[0]

    assert (service_dir / SOURCE_FILENAME).exists()
    assert (service_dir / FULL_SERVICE_FILENAME).stat().st_size > 0
    assert not temp_files[0].exists()
    assert service_dir.parent == window.project.root / "recordings"
    qtbot.waitUntil(lambda: window.paths_panel.isEnabled())
    assert view.record_button.text() == "Record"
    assert window.mode == "editing"  # a finished recording opens for editing
    assert window.editor_view.path == service_dir / SOURCE_FILENAME

def test_edit_recording_goes_back_to_the_last_edited_file(qtbot, tmp_path):
    window, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    assert not view.edit_button.isEnabled()  # nothing has been edited yet

    view.record_button.click()
    streams[0].feed(noise(16000))
    assert not view.edit_button.isEnabled()
    with qtbot.waitSignal(view.service_saved, timeout=20000) as saved:
        view.record_button.click()
    source = saved.args[0] / SOURCE_FILENAME
    qtbot.waitUntil(lambda: window.editor_view.duration > 0, timeout=10000)
    assert view.edit_button.isEnabled()

    window.editor_view.back_button.click()
    assert window.mode == "recording" and window.editor_view.path is None
    assert view.edit_button.isEnabled()
    view.edit_button.click()
    assert window.mode == "editing" and window.editor_view.path == source

    window.editor_view.back_button.click()
    view.record_button.click()
    assert not view.edit_button.isEnabled()  # disabled while recording
    view.abort_recording()
    assert view.edit_button.isEnabled()


def test_edit_recording_is_cleared_when_the_project_changes(qtbot, tmp_path):
    window, _ = make_window(qtbot, tmp_path)
    window.edit_file(tmp_path / "a.wav")
    assert window.recording_view.edit_button.isEnabled()
    window.open_project(tmp_path / "other")
    assert not window.recording_view.edit_button.isEnabled()


def test_recording_failure_is_reported_not_raised(qtbot, tmp_path):
    window, _ = make_window(qtbot, tmp_path)

    def no_device():
        raise RuntimeError("no microphone")

    window.recording_view._input_settings = no_device
    window.recording_view.record_button.click()
    assert not window.recording_view.is_recording
    assert "no microphone" in window.recording_view.status_label.text()


def test_settings_are_saved_and_can_be_reverted(qtbot, tmp_path):
    window, _ = make_window(qtbot, tmp_path)
    view = window.recording_view
    config = window.project.config
    assert config.get("recording_channels") == "mono"
    assert config.get("mp3_bitrate_kbps") == 128
    assert not view.channels_revert.isEnabled()

    view.channels_combo.setCurrentIndex(view.channels_combo.findData("stereo"))
    view.bitrate_combo.setCurrentIndex(view.bitrate_combo.findData(96))
    assert config.get("recording_channels") == "stereo"
    assert config.get("mp3_bitrate_kbps") == 96
    assert view.channels_revert.isEnabled() and view.bitrate_revert.isEnabled()

    view.channels_revert.click()
    view.bitrate_revert.click()
    assert config.get("recording_channels") == "mono"
    assert view.channels_combo.currentData() == "mono"
    assert config.get("mp3_bitrate_kbps") == 128
    assert view.bitrate_combo.currentData() == 128


def test_bitrate_choices_follow_channels(qtbot, tmp_path):
    window, _ = make_window(qtbot, tmp_path)
    view = window.recording_view
    config = window.project.config
    choices = lambda: [view.bitrate_combo.itemData(i) for i in range(view.bitrate_combo.count())]
    assert 32 in choices() and 320 not in choices()

    view.bitrate_combo.setCurrentIndex(view.bitrate_combo.findData(32))
    view.channels_combo.setCurrentIndex(view.channels_combo.findData("stereo"))
    assert 32 not in choices() and 320 in choices()
    assert view.bitrate_combo.currentData() == 64  # nearest stereo choice
    assert config.get("mp3_bitrate_kbps") == 64

    view.channels_combo.setCurrentIndex(view.channels_combo.findData("mono"))
    assert 320 not in choices()
    assert view.bitrate_combo.currentData() == 64


def test_stereo_setting_records_two_channels(qtbot, tmp_path):
    import wave

    window, streams = make_window(qtbot, tmp_path)
    view = window.recording_view
    view.channels_combo.setCurrentIndex(view.channels_combo.findData("stereo"))
    view.start_recording()
    streams[0].feed(noise())
    path = view.recorder.path
    view.abort_recording()
    with wave.open(str(path)) as w:
        assert w.getnchannels() == 2


def test_closing_while_recording_keeps_the_file_for_recovery(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    window, streams = make_window(qtbot, tmp_path)
    window.recording_view.start_recording()
    streams[0].feed(noise())

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    assert not window.close()
    assert window.recording_view.is_recording

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    assert window.close()
    assert len(list((window.project.root / "temp").glob("recording_*.wav"))) == 1


def test_unfinished_recordings_are_offered_for_recovery(qtbot, tmp_path, monkeypatch):
    window, streams = make_window(qtbot, tmp_path)
    window.recording_view.start_recording()
    streams[0].feed(noise(16000))
    window.recording_view.abort_recording()  # leaves the file behind, like a crash
    leftover = next((window.project.root / "temp").glob("recording_*.wav"))

    shown = []

    def fake_exec(dialog):
        shown.append([i for i in range(dialog.list.count())])
        dialog.action = RECOVER
        return 1

    monkeypatch.setattr(RecoveryDialog, "exec", fake_exec)
    with qtbot.waitSignal(window.recording_view.service_saved, timeout=20000):
        window.check_for_unfinished_recordings()

    assert shown == [[0]]
    assert window.mode == "recording"  # recovering does not jump to the editor
    assert not leftover.exists()
    assert len(list((window.project.root / "recordings").glob("service_*/full_service.mp3"))) == 1


def test_no_recovery_dialog_when_temp_folder_is_empty(qtbot, tmp_path, monkeypatch):
    window, _ = make_window(qtbot, tmp_path)
    monkeypatch.setattr(RecoveryDialog, "exec", lambda self: (_ for _ in ()).throw(AssertionError("shown")))
    window.check_for_unfinished_recordings()


def test_input_device_selection_is_saved_reverted_and_used_to_record(qtbot, tmp_path):
    devices = [
        InputDevice(index=1, name="Built-in Mic", max_input_channels=1, default_samplerate=48000),
        InputDevice(index=2, name="USB Interface", max_input_channels=2, default_samplerate=44100),
    ]
    queried = []

    def fake_settings(device=None):
        queried.append(device)
        return (44100, 2) if device == "USB Interface" else (48000, 1)

    window, streams = make_window(qtbot, tmp_path, devices=devices, input_settings=fake_settings)
    view = window.recording_view
    config = window.project.config

    assert [view.device_combo.itemText(i) for i in range(view.device_combo.count())] == [
        "System default",
        "Built-in Mic",
        "USB Interface",
    ]
    assert config.get("input_device") is None
    assert not view.device_revert.isEnabled()

    view.device_combo.setCurrentIndex(view.device_combo.findData("USB Interface"))
    assert config.get("input_device") == "USB Interface"
    assert view.device_revert.isEnabled()

    view.start_recording()
    assert queried == ["USB Interface"]
    assert streams[0].options["device"] == "USB Interface"
    assert streams[0].options["samplerate"] == 44100
    assert not view.device_combo.isEnabled()
    assert not view.device_revert.isEnabled()
    view.abort_recording()
    assert view.device_combo.isEnabled()
    assert view.device_revert.isEnabled()

    view.device_revert.click()
    assert config.get("input_device") is None
    assert view.device_combo.currentData() is None
    assert not view.device_revert.isEnabled()


def test_missing_saved_device_falls_back_to_system_default_and_refresh_finds_new_device(qtbot, tmp_path):
    available = [InputDevice(index=1, name="Built-in Mic", max_input_channels=1, default_samplerate=48000)]
    window, _ = make_window(qtbot, tmp_path, devices=[])
    view = window.recording_view
    view._input_devices = lambda: list(available)

    window.project.config.set("input_device", "USB Mic")
    view.refresh_devices()
    assert view.device_combo.currentData() is None  # falls back to System default when unplugged

    available.append(InputDevice(index=2, name="USB Mic", max_input_channels=2, default_samplerate=48000))
    view.refresh_devices()
    assert view.device_combo.currentData() == "USB Mic"
