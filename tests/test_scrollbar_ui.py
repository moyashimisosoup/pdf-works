"""Soft Outline scrollbar geometry and standard track interaction."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication, QScrollBar, QStyle, QStyleOptionSlider
from PySide6.QtTest import QTest
from pdf_works.ui.button_theme import SCROLL_STYLE


@pytest.mark.parametrize("orientation", [Qt.Orientation.Vertical, Qt.Orientation.Horizontal])
def test_arrowless_track_and_click(orientation):
    app = QApplication.instance() or QApplication([])
    bar = QScrollBar(orientation)
    bar.setStyleSheet(SCROLL_STYLE)
    vertical = orientation == Qt.Orientation.Vertical
    bar.resize(14, 240) if vertical else bar.resize(240, 14)
    bar.setRange(0, 100)
    bar.setPageStep(20)
    bar.show()
    app.processEvents()
    try:
        option = QStyleOptionSlider()
        bar.initStyleOption(option)
        style = bar.style()
        get = lambda control: style.subControlRect(QStyle.ComplexControl.CC_ScrollBar, option, control, bar)
        thumb = get(QStyle.SubControl.SC_ScrollBarSlider)
        groove = get(QStyle.SubControl.SC_ScrollBarGroove)
        assert thumb.isValid() and groove.isValid()
        assert (groove.height() if vertical else groove.width()) >= 220
        assert (thumb.height() if vertical else thumb.width()) >= 28
        point = QPoint(7, 200) if vertical else QPoint(200, 7)
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=point)
        app.processEvents()
        assert bar.value() > 0
    finally:
        bar.close()
