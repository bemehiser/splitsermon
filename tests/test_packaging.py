import ctypes.util
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path

import pytest

import splitservice

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ROOT / "platforms"
SPEC = PLATFORMS / "splitservice.spec"


def test_the_version_is_the_same_in_the_package_and_in_pyproject():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["version"] == splitservice.__version__


def test_the_spec_is_valid_python_and_every_file_it_names_exists():
    text = SPEC.read_text()
    compile(text, str(SPEC), "exec")
    named = re.findall(r'ROOT / "([^"]+)"|ROOT / "(platforms/[^"]+)"', text)
    files = {a or b for a, b in named} - {"src"}
    assert files, "the spec should name some files"
    for name in files:
        assert (ROOT / name).exists(), name


def test_the_windows_installer_matches_the_other_files():
    text = (PLATFORMS / "windows" / "splitservice.iss").read_text()
    app_id = re.search(r"AppId=\{\{([0-9A-F-]+)\}", text).group(1)
    assert str(uuid.UUID(app_id)).upper() == app_id  # a real GUID, kept the same for every version
    for name in re.findall(r"^(?:SetupIconFile|LicenseFile)=(.+)$", text, re.M):
        assert (PLATFORMS / "windows" / name.replace("\\", "/")).exists(), name
    assert "SplitService.exe" in text  # the name the spec gives the program on Windows


# Not on Windows: it has no executable bit, and the bash there can be the WSL launcher, not a real shell.
@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="needs bash")
@pytest.mark.parametrize("script", ["macos/build.sh", "linux/build.sh"])
def test_the_build_scripts_are_runnable_and_valid(script):
    path = PLATFORMS / script
    assert path.stat().st_mode & 0o111, "the script is not executable"
    assert subprocess.run(["bash", "-n", str(path)], capture_output=True).returncode == 0


def test_the_linux_runtime_hook_points_portaudio_at_the_bundled_copy(tmp_path, monkeypatch):
    hook = PLATFORMS / "linux" / "runtime_hook_portaudio.py"
    bundled = tmp_path / "libportaudio.so.2"
    bundled.write_bytes(b"")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    original = ctypes.util.find_library
    monkeypatch.setattr(ctypes.util, "find_library", original)  # puts the original back after the test
    runpy.run_path(str(hook))
    assert ctypes.util.find_library("portaudio") == str(bundled)
    assert ctypes.util.find_library("splitservice-no-such-library") is None  # anything else is looked up as usual

    bundled.unlink()  # without the bundled copy, the normal lookup is used
    monkeypatch.setattr(ctypes.util, "find_library", original)
    runpy.run_path(str(hook))
    assert ctypes.util.find_library("portaudio") == original("portaudio")


def load_fetch_models():
    import importlib.util

    spec = importlib.util.spec_from_file_location("fetch_models", ROOT / "tools" / "fetch_models.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_model_download_checks_the_checksum_and_keeps_good_files(tmp_path, monkeypatch):
    import hashlib
    import urllib.request

    fetch_models = load_fetch_models()
    content = b"model"
    monkeypatch.setitem(fetch_models.MODELS, "yamnet.onnx", ("http://example/yamnet.onnx", hashlib.sha256(content).hexdigest()))
    downloads = []
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda url, target: downloads.append(url) or Path(target).write_bytes(content))
    assert fetch_models.fetch("yamnet.onnx", tmp_path).read_bytes() == content
    fetch_models.fetch("yamnet.onnx", tmp_path)
    assert len(downloads) == 1  # the second call found the file


def test_a_download_with_the_wrong_checksum_is_refused_and_not_kept(tmp_path, monkeypatch):
    import urllib.request

    fetch_models = load_fetch_models()
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda url, target: Path(target).write_bytes(b"something else"))
    with pytest.raises(SystemExit, match="checksum"):
        fetch_models.fetch("yamnet.onnx", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_the_spec_bundles_the_models_that_the_code_loads():
    from splitservice import models

    text = SPEC.read_text()
    assert 'model_files' in text and models.YAMNET in text and models.SPEAKER in text
