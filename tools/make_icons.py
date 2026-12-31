"""Generate the icon files for every platform from the drawing in splitservice.icon.

Run it from the repository root after changing the drawing:

    python tools/make_icons.py

It writes icon/splitservice.svg, icon/splitservice.png (the 1024 pixel master), the Linux icon theme PNGs
and SVG, the macOS .icns and the Windows .ico. The .icns and .ico files are built here from PNG images,
so no other tools are needed.
"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QGuiApplication

from splitservice.icon import icon_svg, render_icon

LINUX_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
# macOS icon types and the pixel size of the PNG each one holds.
ICNS_TYPES = {
    b"icp4": 16, b"icp5": 32, b"icp6": 64, b"ic07": 128, b"ic08": 256, b"ic09": 512, b"ic10": 1024,
    b"ic11": 32, b"ic12": 64, b"ic13": 256, b"ic14": 512,  # the same pictures for 2x displays
}


def png_bytes(size: int) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    render_icon(size).save(buffer, "PNG")
    return bytes(data)


def ico_bytes() -> bytes:
    images = [(size, png_bytes(size)) for size in ICO_SIZES]
    offset = 6 + 16 * len(images)
    header = struct.pack("<HHH", 0, 1, len(images))
    entries, payload = b"", b""
    for size, data in images:
        side = 0 if size >= 256 else size  # 0 means 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset + len(payload))
        payload += data
    return header + entries + payload


def icns_bytes() -> bytes:
    cache = {size: png_bytes(size) for size in set(ICNS_TYPES.values())}
    chunks = b"".join(kind + struct.pack(">I", 8 + len(cache[size])) + cache[size] for kind, size in ICNS_TYPES.items())
    return b"icns" + struct.pack(">I", 8 + len(chunks)) + chunks


def generate(root: Path) -> list[Path]:
    """Write all icon files under root and return them."""
    written = []

    def write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written.append(path)

    svg = icon_svg().encode()
    hicolor = root / "platforms" / "linux" / "icons" / "hicolor"
    write(root / "icon" / "splitservice.svg", svg)
    write(root / "icon" / "splitservice.png", png_bytes(1024))
    write(hicolor / "scalable" / "apps" / "splitservice.svg", svg)
    for size in LINUX_SIZES:
        write(hicolor / f"{size}x{size}" / "apps" / "splitservice.png", png_bytes(size))
    write(root / "platforms" / "macos" / "splitservice.icns", icns_bytes())
    write(root / "platforms" / "windows" / "splitservice.ico", ico_bytes())
    return written


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    for path in generate(Path(__file__).resolve().parents[1]):
        print(path)
