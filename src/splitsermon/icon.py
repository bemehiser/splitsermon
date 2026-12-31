"""The application icon, drawn in code so it is sharp at every size.

A dark, glassy timeline clip bent into an S, with a waveform following it and a short cut line that
splits the S into two rounded pieces. The geometry is plain Python, shared by the Qt drawing
(render_icon) and the SVG export (icon_svg).
"""

import math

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
    QPolygonF,
)

SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
DESIGN_SIZE = 512.0  # the drawing is made on a 512 x 512 canvas and scaled
HALF_WIDTH = 52.0  # half the thickness of the clip
RADIUS = 26.0  # corner rounding
SMALL = 48  # below this size: fewer, thicker bars, a wider gap and no shadow
SPLASH_INCHES = 2.0

# The S as cubic Bezier curves; the fourth one starts at the middle of the S.
CURVES = (
    ((372, 122), (342, 90), (302, 76), (256, 76)),
    ((256, 76), (184, 76), (132, 116), (132, 170)),
    ((132, 170), (132, 228), (196, 241), (256, 256)),
    ((256, 256), (316, 271), (380, 284), (380, 342)),
    ((380, 342), (380, 396), (328, 436), (256, 436)),
    ((256, 436), (210, 436), (170, 422), (140, 390)),
)
STEPS = 200  # points per curve
MIDDLE = 3 * STEPS

# Gradients: (start, end, ((position, "#rrggbb", opacity), ...))
BODY = ((100, 20), (412, 490), ((0, "#34466e", 1), (0.5, "#141d36", 1), (1, "#070b18", 1)))
RIM = ((100, 20), (412, 490), ((0, "#ffffff", 0.95), (0.45, "#7fa4e8", 0.55), (1, "#8ff3ff", 0.85)))
WAVE = ((120, 60), (390, 450), ((0, "#8ff6ff", 1), (0.5, "#3fc4ff", 1), (1, "#9a8cff", 1)))

CUT = ((273.5, 186.0), (238.5, 326.0))  # upper right to lower left, square across the S
SHADOW = ((18, 0.07), (10, 0.10), (2, 0.16))  # (extra width, opacity)
SHADOW_DROP = 10


def _points() -> list[tuple[float, float]]:
    points = []
    for a, b, c, d in CURVES:
        for i in range(STEPS):
            t = i / STEPS
            u = 1 - t
            points.append(tuple(u**3 * a[k] + 3 * u * u * t * b[k] + 3 * u * t * t * c[k] + t**3 * d[k]
                                for k in (0, 1)))
    points.append(CURVES[-1][-1])
    return points


def _normal(points, i) -> tuple[float, float]:
    a, b = points[max(i - 3, 0)], points[min(i + 3, len(points) - 1)]
    x, y = b[0] - a[0], b[1] - a[1]
    length = math.hypot(x, y)
    return -y / length, x / length


def _cores(small: bool) -> list[list[tuple[float, float]]]:
    """The two pieces of the S, shrunk by RADIUS; growing them again rounds their corners."""
    points = _points()
    gap = (40 if small else 22) + RADIUS
    cores = []
    for indices in (range(0, MIDDLE + 1), range(len(points) - 1, MIDDLE - 1, -1)):
        indices = list(indices)
        travelled, start = 0.0, 0
        while travelled < RADIUS:  # pull the outer end in
            start += 1
            travelled += math.dist(points[indices[start]], points[indices[start - 1]])
        kept = [i for i in indices[start:]
                if abs(i - MIDDLE) > STEPS or math.dist(points[i], points[MIDDLE]) > gap]
        sides = []
        for sign in (1, -1):
            side = []
            for i in kept[::3] + kept[-1:]:
                nx, ny = _normal(points, i)
                reach = sign * (HALF_WIDTH - RADIUS)
                side.append((points[i][0] + nx * reach, points[i][1] + ny * reach))
            sides.append(side)
        cores.append(sides[0] + sides[1][::-1])
    return cores


def _bars(small: bool):
    """Waveform bars standing across the clip, as pairs of end points."""
    points = _points()
    spacing = 46 if small else 11
    travelled, next_at, number, bars = 0.0, 8.0, 0, []
    for i in range(1, len(points)):
        travelled += math.dist(points[i], points[i - 1])
        if travelled >= next_at:
            next_at += spacing
            number += 1
            step = number * (4 if small else 1)
            reach = 5 + 29 * abs(math.sin(step * 0.83) * 0.65 + math.sin(step * 0.29 + 1) * 0.35)
            x, y = points[i]
            nx, ny = _normal(points, i)
            bars.append(((x - nx * reach, y - ny * reach), (x + nx * reach, y + ny * reach)))
    return bars


def icon_svg(size: int = 512) -> str:
    """The icon as an SVG document."""
    small = size < SMALL
    cores = _cores(small)

    def line(a, b):
        return f"M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}"

    def shape(paint, width):
        return "".join(
            f'<path d="M{"L".join(f"{x:.1f} {y:.1f}" for x, y in core)}Z" fill="{paint}" stroke="{paint}" '
            f'stroke-width="{width:g}" stroke-linejoin="round"/>' for core in cores)

    def stroke(d, color, width, opacity=1, extra=""):
        return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width:g}" '
                f'stroke-opacity="{opacity:g}" stroke-linecap="round"{extra}/>')

    defs = ""
    for name, (start, end, stops) in (("body", BODY), ("rim", RIM), ("wave", WAVE)):
        defs += (f'<linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="{start[0]}" y1="{start[1]}" '
                 f'x2="{end[0]}" y2="{end[1]}">'
                 + "".join(f'<stop offset="{p}" stop-color="{c}" stop-opacity="{o}"/>' for p, c, o in stops)
                 + "</linearGradient>")
    defs += ('<mask id="clip" maskUnits="userSpaceOnUse" x="0" y="0" width="512" height="512">'
             + shape("#fff", 2 * RADIUS) + "</mask>")

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 512 512">',
           f"<defs>{defs}</defs>"]
    if not small:
        for extra, opacity in SHADOW:
            out.append(f'<g opacity="{opacity}" transform="translate(0 {SHADOW_DROP})">'
                       + shape("#050a1e", 2 * RADIUS + extra) + "</g>")
    out.append(shape("url(#rim)", 2 * RADIUS))
    out.append(shape("url(#body)", 2 * RADIUS - (18 if small else 10)))
    out.append('<g mask="url(#clip)">')
    if not small:
        gloss = "M372 122" + "".join("C" + " ".join(f"{x} {y}" for x, y in c[1:]) for c in CURVES)
        out.append(stroke(gloss, "#ffffff", 26, 0.11, ' transform="translate(-9 -22)"'))
    out.append(stroke("".join(line(a, b) for a, b in _bars(small)), "url(#wave)", 20 if small else 6))
    out.append("</g>")
    cut = line(*CUT)
    if not small:
        out.append(stroke(cut, "#ffb340", 14, 0.35))
    out.append(stroke(cut, "#f59e0b" if small else "#fff4d6", 28 if small else 7))
    out.append("</svg>")
    return "".join(out) + "\n"


def _color(value: str, opacity: float = 1) -> QColor:
    color = QColor(value)
    color.setAlphaF(opacity)
    return color


def _gradient(spec) -> QLinearGradient:
    start, end, stops = spec
    gradient = QLinearGradient(QPointF(*start), QPointF(*end))
    for position, color, opacity in stops:
        gradient.setColorAt(position, _color(color, opacity))
    return gradient


def _outline(cores, width: float) -> QPainterPath:
    """The pieces grown by width / 2 with round corners, as one path."""
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setJoinStyle(Qt.RoundJoin)
    outline = QPainterPath()
    for core in cores:
        piece = QPainterPath()
        piece.setFillRule(Qt.WindingFill)
        piece.addPolygon(QPolygonF([QPointF(*p) for p in core]))
        piece.closeSubpath()
        grown = stroker.createStroke(piece)
        grown.setFillRule(Qt.WindingFill)
        outline = outline.united(piece.united(grown))
    return outline


def render_icon(size: int) -> QImage:
    """The icon at size x size pixels with a transparent background."""
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    painter.scale(size / DESIGN_SIZE, size / DESIGN_SIZE)

    small = size < SMALL
    cores = _cores(small)
    shape = _outline(cores, 2 * RADIUS)

    if not small:  # a soft shadow under the clip
        painter.translate(0, SHADOW_DROP)
        for extra, opacity in SHADOW:
            painter.fillPath(_outline(cores, 2 * RADIUS + extra), _color("#050a1e", opacity))
        painter.translate(0, -SHADOW_DROP)

    painter.fillPath(shape, _gradient(RIM))
    painter.fillPath(_outline(cores, 2 * RADIUS - (18 if small else 10)), _gradient(BODY))

    painter.save()
    painter.setClipPath(shape)
    if not small:  # the glassy highlight
        gloss = QPainterPath(QPointF(*CURVES[0][0]))
        for _, b, c, d in CURVES:
            gloss.cubicTo(QPointF(*b), QPointF(*c), QPointF(*d))
        painter.translate(-9, -22)
        painter.strokePath(gloss, QPen(_color("#ffffff", 0.11), 26, Qt.SolidLine, Qt.RoundCap))
        painter.translate(9, 22)
    painter.setPen(QPen(_gradient(WAVE), 20 if small else 6, Qt.SolidLine, Qt.RoundCap))
    for a, b in _bars(small):
        painter.drawLine(QPointF(*a), QPointF(*b))
    painter.restore()

    top, bottom = QPointF(*CUT[0]), QPointF(*CUT[1])
    if not small:
        painter.setPen(QPen(_color("#ffb340", 0.35), 14, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(top, bottom)
    painter.setPen(QPen(_color("#f59e0b" if small else "#fff4d6"), 28 if small else 7, Qt.SolidLine, Qt.RoundCap))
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
