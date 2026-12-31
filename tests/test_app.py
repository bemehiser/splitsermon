from splitservice.app import APP_NAME, MainWindow
from splitservice.project import Project
from splitservice.user_settings import load_last_project


def make_window(qtbot, tmp_path):
    window = MainWindow(Project(tmp_path / "church"), tmp_path / "user")
    qtbot.addWidget(window)
    window.show()
    return window


def test_window_shows_project_and_remembers_it(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    assert window.isVisible()
    assert window.windowTitle() == f"{APP_NAME} - church"
    assert load_last_project(tmp_path / "user") == window.project.root


def test_panel_shows_paths_and_config_tooltip(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    panel = window.paths_panel
    root = panel.project.root
    assert panel.config_field.edit.text() == str(root / "config.json")
    assert "copy" in panel.config_field.edit.toolTip().lower()
    assert panel.recordings_field.edit.text() == str(root / "recordings")
    assert panel.exports_field.edit.text() == str(root / "exports")


def test_revert_button_resets_changed_path(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    panel = window.paths_panel
    revert = panel.exports_field.revert_button
    assert not revert.isEnabled()

    panel.project.set_dir("exports_dir", panel.project.root / "mp3")
    panel.refresh()
    assert revert.isEnabled()
    assert panel.exports_field.edit.text() == str(panel.project.root / "mp3")

    revert.click()
    assert panel.project.config.is_default("exports_dir")
    assert panel.exports_field.edit.text() == str(panel.project.root / "exports")
    assert not revert.isEnabled()


def test_switching_project_uses_separate_config(qtbot, tmp_path):
    window = make_window(qtbot, tmp_path)
    window.project.set_dir("exports_dir", window.project.root / "mp3")

    window.open_project(tmp_path / "event")

    assert window.windowTitle() == f"{APP_NAME} - event"
    assert window.project.config.is_default("exports_dir")
    assert window.paths_panel.config_field.edit.text() == str(window.project.root / "config.json")
    assert load_last_project(tmp_path / "user") == window.project.root


def test_start_shows_the_window_after_the_splash(qtbot, tmp_path):
    from splitservice.app import start

    window = start(Project(tmp_path / "church"), tmp_path / "user", splash_ms=0)
    qtbot.addWidget(window)
    qtbot.waitUntil(window.isVisible, timeout=5000)
    assert window.windowTitle() == "SplitService - church"
