import importlib.util
import struct
import sys
import tomllib
from pathlib import Path

import pytest
from PySide6.QtGui import QGuiApplication, QImage

from splitservice.app import DESKTOP_FILE_NAME
from splitservice.icon import SIZES, SPLASH_INCHES, app_icon, icon_svg, render_icon, splash_pixmap

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def make_icons():
    spec = importlib.util.spec_from_file_location("make_icons", ROOT / "tools" / "make_icons.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_icons"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("size", SIZES)
def test_the_icon_is_drawn_at_every_size_on_a_transparent_background(qapp, size):
    image = render_icon(size)
    assert (image.width(), image.height()) == (size, size)
    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(size - 1, size - 1).alpha() == 0
    opaque = sum(image.pixelColor(x, y).alpha() == 255 for x in range(0, size, max(1, size // 32)) for y in range(size))
    assert opaque > 0


def test_the_icon_has_a_cut_line_through_the_middle(qapp):
    center = render_icon(512).pixelColor(256, 256)
    assert center.red() > 200 and center.green() > 180  # the cream cut line, not the dark band


def test_the_app_icon_has_every_size(qapp):
    sizes = {size.width() for size in app_icon().availableSizes()}
    assert sizes == set(SIZES)


def test_the_splash_is_about_two_inches_tall(qapp):
    pixmap = splash_pixmap()
    inches = pixmap.height() / pixmap.devicePixelRatio() / QGuiApplication.primaryScreen().logicalDotsPerInch()
    assert inches == pytest.approx(SPLASH_INCHES, abs=0.02)


def test_the_icon_renders_to_svg():
    svg = icon_svg()
    assert svg.startswith("<svg") and svg.endswith("</svg>\n")
    assert 'viewBox="0 0 512 512"' in svg


def test_generated_files_are_valid(make_icons, qapp, tmp_path):
    written = make_icons.generate(tmp_path)
    assert QImage(str(tmp_path / "icon" / "splitservice.png")).width() == 1024
    assert (tmp_path / "icon" / "splitservice.svg").stat().st_size > 0
    assert (tmp_path / "platforms" / "linux" / "icons" / "hicolor" / "scalable" / "apps" / "splitservice.svg").stat().st_size > 0
    for size in make_icons.LINUX_SIZES:
        path = tmp_path / "platforms" / "linux" / "icons" / "hicolor" / f"{size}x{size}" / "apps" / "splitservice.png"
        assert QImage(str(path)).width() == size
    assert len(written) == 2 + len(make_icons.LINUX_SIZES) + 1 + 2


def test_the_windows_icon_lists_every_size(make_icons, qapp):
    data = make_icons.ico_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, len(make_icons.ICO_SIZES))
    for i, size in enumerate(make_icons.ICO_SIZES):
        width, height, _, _, planes, bits, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert (width, height) == ((0 if size >= 256 else size),) * 2 and (planes, bits) == (1, 32)
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert QImage.fromData(data[offset:offset + length]).width() == size


def test_the_macos_icon_has_consistent_chunks(make_icons, qapp):
    data = make_icons.icns_bytes()
    assert data[:4] == b"icns" and struct.unpack_from(">I", data, 4)[0] == len(data)
    position, seen = 8, {}
    while position < len(data):
        kind, length = data[position:position + 4], struct.unpack_from(">I", data, position + 4)[0]
        seen[kind] = QImage.fromData(data[position + 8:position + length]).width()
        position += length
    assert position == len(data)
    assert seen == make_icons.ICNS_TYPES


def test_the_committed_icon_files_exist():
    assert (ROOT / "icon" / "splitservice.png").stat().st_size > 0
    assert (ROOT / "icon" / "splitservice.svg").stat().st_size > 0
    assert (ROOT / "platforms" / "windows" / "splitservice.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"
    assert (ROOT / "platforms" / "macos" / "splitservice.icns").read_bytes()[:4] == b"icns"
    assert (ROOT / "platforms" / "linux" / "icons" / "hicolor" / "scalable" / "apps" / "splitservice.svg").stat().st_size > 0
    for size in (16, 32, 48, 128, 256, 512):
        assert (ROOT / "platforms" / "linux" / "icons" / "hicolor" / f"{size}x{size}" / "apps" / "splitservice.png").exists()


def test_the_linux_launcher_matches_the_application():
    desktop = ROOT / "platforms" / "linux" / f"{DESKTOP_FILE_NAME}.desktop"
    entries = dict(line.split("=", 1) for line in desktop.read_text().splitlines() if "=" in line)
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["gui-scripts"]
    assert entries["Exec"] in scripts
    assert entries["Icon"] == "splitservice"
    assert entries["StartupWMClass"] == DESKTOP_FILE_NAME
    assert entries["Terminal"] == "false" and entries["Type"] == "Application"
