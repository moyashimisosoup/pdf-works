"""Original lightweight Soft Outline icons drawn at runtime (24px grid).

No external artwork, font icons, network assets or Qt SVG plugin required.
The path definitions are reusable icon assets for native controls.
"""
from functools import lru_cache
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


ICON_NAMES = ("open", "save", "left", "right", "tilt", "delete", "undo",
              "up", "down", "align", "extract", "split", "crop", "grid",
              "compress", "update", "crop_clear", "chevron_left", "chevron_right", "info", "license", "number_sort")


def _render(name, size, color):
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24.0, size / 24.0)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def line(*points):
        for a, b in zip(points, points[1:]):
            p.drawLine(QPointF(*a), QPointF(*b))

    def rect(x, y, w, h):
        p.drawRoundedRect(QRectF(x, y, w, h), 2, 2)

    def arc(x, y, w, h, start, span):
        p.drawArc(QRectF(x, y, w, h), int(start * 16), int(span * 16))

    if name == "open":
        # Approved A: one closed-folder silhouette, rounded corners.
        path = QPainterPath(QPointF(3.4, 6.75))
        path.quadTo(3.4, 4.9, 5.25, 4.9)
        path.lineTo(9.4, 4.9)
        path.lineTo(12.4, 7.9)
        path.lineTo(18.75, 7.9)
        path.quadTo(20.6, 7.9, 20.6, 9.75)
        path.lineTo(20.6, 17.6)
        path.quadTo(20.6, 19.5, 18.75, 19.5)
        path.lineTo(5.25, 19.5)
        path.quadTo(3.4, 19.5, 3.4, 17.6)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "crop_clear":
        rect(4, 4, 16, 16)
        line((9, 9), (15, 15))
        line((15, 9), (9, 15))
    elif name in ("chevron_left", "chevron_right"):
        if name == "chevron_left":
            line((14.5, 5.5), (8, 12), (14.5, 18.5))
        else:
            line((9.5, 5.5), (16, 12), (9.5, 18.5))
    elif name == "info":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        line((12, 11), (12, 17))
        p.drawEllipse(QPointF(12, 7.5), .65, .65)
    elif name == "license":
        rect(5, 3, 14, 18)
        line((8, 8), (16, 8))
        line((8, 12), (16, 12))
        line((8, 16), (14, 16))
    elif name == "number_sort":
        line((3, 3), (5, 2), (5, 7))
        line((3, 10), (6, 10), (6, 12), (3, 14), (6, 14))
        line((3, 17), (6, 17), (6, 21), (3, 21))
        line((4, 19), (6, 19))
        for y in (4.5, 12, 19):
            line((10, y), (15, y))
        line((20, 3), (20, 21))
        line((17, 18), (20, 21), (23, 18))
    elif name == "save":
        line((12, 3), (12, 14))
        line((8, 10), (12, 14), (16, 10))
        line((4, 15), (4, 20), (20, 20), (20, 15))
    elif name in ("left", "right"):
        # The arc starts exactly at the arrow tip; mirror the entire path.
        if name == "right":
            p.translate(24, 0)
            p.scale(-1, 1)
        path = QPainterPath(QPointF(5, 10))
        path.cubicTo(6, 5, 11, 3, 15.5, 5)
        path.cubicTo(20.5, 7, 22, 13, 18.8, 17.2)
        path.cubicTo(15.5, 21.5, 9, 21, 5.8, 17)
        p.drawPath(path)
        line((5, 4.5), (5, 10), (10.5, 10))
    elif name in ("undo", "redo"):
        if name == "redo":
            p.translate(24, 0)
            p.scale(-1, 1)
        path = QPainterPath(QPointF(4, 10))
        path.lineTo(13, 10)
        path.cubicTo(18, 10, 20, 13, 20, 19)
        p.drawPath(path)
        line((9, 5), (4, 10), (9, 15))
    elif name == "update":
        path = QPainterPath(QPointF(19, 9))
        path.cubicTo(17, 3, 7, 3, 4, 10)
        p.drawPath(path)
        line((19, 3.5), (19, 9), (13.5, 9))
        path = QPainterPath(QPointF(5, 15))
        path.cubicTo(7, 21, 17, 21, 20, 14)
        p.drawPath(path)
        line((5, 20.5), (5, 15), (10.5, 15))
    elif name == "tilt":
        line((4, 6), (20, 6))
        line((4, 12), (20, 12))
        line((4, 18), (20, 18))
        p.setBrush(QColor("#FFFFFF"))
        for x, y in ((9, 6), (15, 12), (8, 18)):
            p.drawEllipse(QPointF(x, y), 2.2, 2.2)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif name == "delete":
        line((4, 6), (20, 6))
        line((9, 6), (9, 3), (15, 3), (15, 6))
        line((6, 6), (7, 21), (17, 21), (18, 6))
        line((10, 10), (10, 17))
        line((14, 10), (14, 17))
    elif name in ("up", "down"):
        if name == "up":
            line((6, 13), (12, 7), (18, 13))
            line((12, 7), (12, 20))
        else:
            line((6, 11), (12, 17), (18, 11))
            line((12, 4), (12, 17))
    elif name == "panel":
        rect(3, 4, 18, 16)
        line((14, 4), (14, 20))
        line((16.5, 9), (18.5, 9))
        line((16.5, 13), (18.5, 13))
    elif name == "add":
        rect(4, 3, 12, 16)
        line((19, 14), (19, 21))
        line((15.5, 17.5), (22.5, 17.5))
    elif name == "align":
        rect(3, 3, 12, 14)
        rect(9, 7, 12, 14)
    elif name == "extract":
        rect(3, 3, 10, 18)
        line((11, 12), (21, 12))
        line((17, 8), (21, 12), (17, 16))
    elif name == "split":
        rect(3, 3, 7, 18)
        rect(14, 3, 7, 18)
    elif name == "crop":
        line((7, 3), (7, 17), (21, 17))
        line((3, 7), (17, 7), (17, 21))
    elif name == "grid":
        for x in (4, 13):
            for y in (4, 13):
                rect(x, y, 7, 7)
    elif name == "compress":
        # Approved concept B: small document and four inward arrows.
        # Simplified to remain readable at the 18px toolbar size.
        p.setPen(QPen(QColor(color), 1.25,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        line((9, 6), (13, 6), (16, 9), (16, 18), (8, 18), (8, 7), (9, 6))
        line((13, 6), (13, 9), (16, 9))
        line((10, 12), (14, 12))
        line((10, 15), (14, 15))
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            x = 3 if sx == 1 else 21
            y = 3 if sy == 1 else 21
            line((x, y + 3 * sy), (x, y), (x + 3 * sx, y))
            tx, ty = x + 3 * sx, y + 3 * sy
            line((x + 1.5 * sx, y + 1.5 * sy), (tx, ty))
            line((tx - 1.6 * sx, ty), (tx, ty), (tx, ty - 1.6 * sy))
    else:
        p.end()
        raise ValueError(f"Unknown workspace icon: {name}")
    p.end()
    return pix


@lru_cache(maxsize=32)
def icon(name):
    result = QIcon()
    for size in (16, 18, 20, 24, 32, 36, 40, 48, 64, 72, 96):
        result.addPixmap(_render(name, size, "#351F39"))
        result.addPixmap(_render(name, size, "#89818E"), QIcon.Mode.Disabled)
    return result
