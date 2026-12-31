# PyInstaller spec for every platform. Build from the repository root:
#
#     pyinstaller --noconfirm platforms/splitservice.spec
#
# The result is a folder (dist/<name>/) on Linux and Windows and an app (dist/SplitService.app) on macOS.
# The platforms/<os>/ scripts turn that into the installers.
import re
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH is provided by PyInstaller)
sys.path.insert(0, str(ROOT / "src"))
from splitservice import __version__  # noqa: E402

NAME = "splitservice" if sys.platform.startswith("linux") else "SplitService"
ICONS = {"darwin": ROOT / "platforms/macos/splitservice.icns", "win32": ROOT / "platforms/windows/splitservice.ico"}
icon = str(ICONS[sys.platform]) if sys.platform in ICONS else None

binaries = [
    # ffmpeg does the mp3 encoding and cutting. imageio_ffmpeg looks for it in this folder.
    (imageio_ffmpeg.get_ffmpeg_exe(), "imageio_ffmpeg/binaries"),
]
# Auto-edit's models are not kept in git. Stop here rather than build an app that cannot use them.
MODELS = ROOT / "src/splitservice/model_files"
for model in ("yamnet.onnx", "wespeaker.onnx"):
    if not (MODELS / model).is_file():
        raise SystemExit(f"{model} is missing. Run: python tools/fetch_models.py")
runtime_hooks = []
if sys.platform.startswith("linux"):
    # sounddevice ships PortAudio on macOS and Windows but uses the system copy on Linux, so bring it along.
    listing = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
    found = re.search(r"libportaudio\.so\.2 .*=> (\S+)", listing)
    if not found:
        raise SystemExit("libportaudio.so.2 was not found. Install it first (Debian/Ubuntu: apt install libportaudio2).")
    binaries.append((found.group(1), "."))
    runtime_hooks.append(str(ROOT / "platforms/linux/runtime_hook_portaudio.py"))

a = Analysis(  # noqa: F821
    [str(ROOT / "platforms/launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=[(str(MODELS), "splitservice/model_files")],
    hiddenimports=[],
    runtime_hooks=runtime_hooks,
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQuick", "PySide6.QtQml"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    console=False,
    icon=icon,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME)  # noqa: F821

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="SplitService.app",
        icon=icon,
        bundle_identifier="org.splitservice.SplitService",
        version=__version__,
        info_plist={
            "CFBundleDisplayName": "SplitService",
            "CFBundleShortVersionString": __version__,
            "LSApplicationCategoryType": "public.app-category.music",
            "NSHighResolutionCapable": True,
            # macOS shows this when the app first asks to use the microphone.
            "NSMicrophoneUsageDescription": "SplitService records the church service from your microphone or mixer.",
        },
    )
