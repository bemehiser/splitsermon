from splitservice.project import Project
from splitservice.user_settings import load_last_project, save_last_project


def test_project_creates_its_own_config(tmp_path):
    a = Project(tmp_path / "church")
    b = Project(tmp_path / "event")
    a.set_dir("exports_dir", tmp_path / "church" / "mp3")
    assert (tmp_path / "church" / "config.json").exists()
    assert (tmp_path / "event" / "config.json").exists()
    assert b.config.is_default("exports_dir")


def test_dirs_are_relative_to_root_when_inside(tmp_path):
    project = Project(tmp_path / "church")
    project.set_dir("recordings_dir", project.root / "audio" / "raw")
    assert project.config.get("recordings_dir") == "audio/raw"
    assert project.resolve("recordings_dir") == project.root / "audio" / "raw"


def test_dirs_outside_root_are_absolute(tmp_path):
    project = Project(tmp_path / "church")
    outside = (tmp_path / "usb").resolve()
    project.set_dir("exports_dir", outside)
    assert project.resolve("exports_dir") == outside


def test_default_dirs_resolve_under_root(tmp_path):
    project = Project(tmp_path / "church")
    assert project.resolve("recordings_dir") == project.root / "recordings"


def test_last_project_roundtrip(tmp_path):
    user_dir = tmp_path / "user"
    assert load_last_project(user_dir) is None
    project = Project(tmp_path / "church")
    save_last_project(user_dir, project.root)
    assert load_last_project(user_dir) == project.root


def test_last_project_ignored_when_folder_is_gone(tmp_path):
    user_dir = tmp_path / "user"
    save_last_project(user_dir, tmp_path / "missing")
    assert load_last_project(user_dir) is None
