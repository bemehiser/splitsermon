import json

from splitservice.config import CONFIG_VERSION, DEFAULTS, Config


def test_new_config_is_written_with_defaults(tmp_path):
    path = tmp_path / "config.json"
    Config(path)
    data = json.loads(path.read_text())
    assert data == {**DEFAULTS, "config_version": CONFIG_VERSION}


def test_set_is_saved_immediately_and_reloaded(tmp_path):
    path = tmp_path / "config.json"
    Config(path).set("exports_dir", "out")
    assert json.loads(path.read_text())["exports_dir"] == "out"
    assert Config(path).get("exports_dir") == "out"


def test_reset_restores_default(tmp_path):
    config = Config(tmp_path / "config.json")
    config.set("recordings_dir", "elsewhere")
    assert not config.is_default("recordings_dir")
    config.reset("recordings_dir")
    assert config.is_default("recordings_dir")
    assert config.get("recordings_dir") == DEFAULTS["recordings_dir"]


def test_missing_keys_get_defaults_and_unknown_keys_are_kept(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"config_version": 7, "future_setting": True}))
    config = Config(path)
    assert config.get("recordings_dir") == DEFAULTS["recordings_dir"]
    assert config.get("future_setting") is True
    assert config.get("config_version") == 7


def test_corrupt_file_is_kept_and_replaced(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json")
    config = Config(path)
    assert (tmp_path / "config.json.corrupt").read_text() == "{not json"
    assert config.is_default("exports_dir")
