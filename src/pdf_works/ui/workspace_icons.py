"""Original lightweight Soft Outline icons drawn at runtime (24px grid).

No external artwork, font icons, network assets or Qt SVG plugin required.
The path definitions are reusable icon assets for native controls.
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


def icon(name):
    pix = QPixmap(48, 48)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#351F39"), 1.8)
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
        line((3, 19), (3, 6), (9, 6), (11, 9), (21, 9), (18, 19), (3, 19))
    elif name == "save":
        line((12, 3), (12, 14))
        line((8, 10), (12, 14), (16, 10))
        line((4, 15), (4, 20), (20, 20), (20, 15))
    elif name in ("left", "right", "undo", "update"):
        if name in ("left", "undo"):
            arc(5, 5, 14, 14, 40, -270)
            line((3, 5), (3, 11), (9, 11))
        else:
            arc(5, 5, 14, 14, 140, 270)
            line((21, 5), (21, 11), (15, 11))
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
        p.setPen(QPen(QColor("#351F39"), 1.25,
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
    p.end()
    return QIcon(pix)
