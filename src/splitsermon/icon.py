"""The application icon, drawn in code so it is sharp at every size.

A dark, glassy timeline band bent into an S, with a waveform following the band and a cut line
through the middle. Based on icon/example_icon_short_slash.png.
"""

import math
import random

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
)

SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
DESIGN_SIZE = 1000.0  # the drawing is made on a 1000 x 1000 canvas and scaled
BAND_WIDTH = 175.0
SMALL = 48  # below this size the waveform is drawn with fewer, thicker bars
SPLASH_INCHES = 2.0


def _centerline() -> QPainterPath:
    """Two stacked half-ellipses joined in the middle make the S."""
    rx, ry, upper_y = 225.0, 176.0, 323.5
    upper = (500.0 - rx, upper_y - ry, 2 * rx, 2 * ry)
    lower = (500.0 - rx, upper_y + ry, 2 * rx, 2 * ry)
    path = QPainterPath()
    path.arcMoveTo(*upper, 25)
    path.arcTo(*upper, 25, 245)
    path.arcTo(*lower, 90, -245)
    return path


def _bars(path: QPainterPath, count: int) -> list[tuple[QPointF, QPointF, float]]:
    """Waveform bars standing across the band: (one end, other end, loudness 0..1)."""
    rng = random.Random(7)
    bars = []
    level = 0.5
    for i in range(count):
        t = path.percentAtLength(path.length() * (i + 0.5) / count)
        point = path.pointAtPercent(t)
        angle = math.radians(path.angleAtPercent(t))
        normal = QPointF(math.sin(angle), math.cos(angle))  # perpendicular to the direction of the band
        level = min(1.0, max(0.22, level + rng.uniform(-0.45, 0.45)))
        reach = BAND_WIDTH * 0.43 * level
        bars.append((point + normal * reach, point - normal * reach, level))
    return bars


def render_icon(size: int) -> QImage:
    """The icon at size x size pixels with a transparent background."""
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    painter.scale(size / DESIGN_SIZE, size / DESIGN_SIZE)

    center = _centerline()
    stroker = QPainterPathStroker()
    stroker.setWidth(BAND_WIDTH)
    stroker.setCapStyle(Qt.FlatCap)
    stroker.setJoinStyle(Qt.RoundJoin)
    band = stroker.createStroke(center)

    if size >= SMALL:  # a soft shadow under the band
        for spread, alpha in ((26, 14), (16, 22), (8, 34)):
            shadow = QPainterPathStroker()
            shadow.setWidth(BAND_WIDTH + spread)
            shadow.setCapStyle(Qt.FlatCap)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 10, 30, alpha))
            painter.translate(0, 14)
            painter.drawPath(shadow.createStroke(center))
            painter.translate(0, -14)

    body = QLinearGradient(0, 60, 0, 940)
    body.setColorAt(0.0, QColor("#39425c"))
    body.setColorAt(0.5, QColor("#1b2238"))
    body.setColorAt(1.0, QColor("#0d1222"))
    painter.setBrush(body)
    painter.setPen(QPen(QColor(150, 215, 255, 215), 9 if size >= SMALL else 22, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
    painter.drawPath(band)

    # The glassy highlight on the upper part of the band.
    painter.save()
    painter.setClipPath(band)
    gloss = QLinearGradient(0, 60, 0, 520)
    gloss.setColorAt(0.0, QColor(255, 255, 255, 70))
    gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(gloss)
    painter.drawRect(0, 0, 1000, 520)
    painter.restore()

    colors = QLinearGradient(0, 150, 0, 850)
    colors.setColorAt(0.0, QColor("#6fe6ff"))
    colors.setColorAt(0.5, QColor("#58a6ff"))
    colors.setColorAt(1.0, QColor("#8e80ff"))
    small = size < SMALL
    for a, b, level in _bars(center, 15 if small else 68):
        pen = QPen(colors, 36 if small else 15, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawLine(a, b)

    # The cut line: from upper right to lower left through the middle of the S.
    top, bottom = QPointF(540, 345), QPointF(460, 655)
    if size >= SMALL:
        for width, alpha in ((54, 45), (36, 80)):
            painter.setPen(QPen(QColor(255, 214, 140, alpha), width, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(top, bottom)
    cut = QLinearGradient(top, bottom)
    cut.setColorAt(0.0, QColor("#fff6dc"))
    cut.setColorAt(1.0, QColor("#ffd48a"))
    painter.setPen(QPen(cut, 24 if size >= SMALL else 44, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(top, bottom)

    painter.end()
    return image


def app_icon() -> QIcon:
    """The icon at every size, for windows and launchers. Needs a QGuiApplication."""
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(QPixmap.fromImage(render_icon(size)))
    return icon


def splash_pixmap() -> QPixmap:
    """The icon at about 2 inches tall on this screen, sharp on high-density displays."""
    screen = QGuiApplication.primaryScreen()
    ratio = screen.devicePixelRatio()
    pixmap = QPixmap.fromImage(render_icon(round(SPLASH_INCHES * screen.logicalDotsPerInch() * ratio)))
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
