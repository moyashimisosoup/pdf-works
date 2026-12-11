"""Soft Outline 2: flat, stable geometry and quiet interaction states."""

from pathlib import Path

_CHECK_IMAGE = (Path(__file__).resolve().parents[1] / "resources" / "icons" / "menu-check.png").as_posix()

BUTTON_STYLE = """
QPushButton {
    color: #351F39;
    background-color: #FFFFFF;
    border: 1px solid #BDB1C3;
    border-radius: 8px;
    min-height: 22px;
    padding: 5px 9px;
}
QPushButton:hover { background-color: #F0EDF5; border-color: #C4B9D0; }
QPushButton:pressed { background-color: #E7E1EF; border-color: #A89ABB; }
QPushButton:checked { background-color: #EEEAF4; border-color: #C9BED4; }
QPushButton:checked:hover { background-color: #E9E3F0; border-color: #BBAEC9; }
QPushButton:checked:focus { border-color: #726A95; }
QPushButton:focus { border-color: #726A95; }
QPushButton:disabled { color: #99939D; background-color: #EFEDF0; border-color: transparent; }
QPushButton#primary { background-color: #E9F1F3; border-color: #9BB9C3; }
QPushButton#primary:hover { background-color: #DDECF0; border-color: #709FB0; }
QPushButton#primary:pressed { background-color: #CDDFE5; border-color: #527F91; }
QPushButton#primary:disabled { color: #99939D; background-color: #EFEDF0; border-color: transparent; }
QPushButton#danger { color: #AB535B; background-color: #FCF4F1; border-color: #E0C9C6; }
QPushButton#danger:hover { background-color: #F8E9E7; }
QPushButton#danger:pressed { background-color: #F0DAD7; border-color: #C5A49C; }
QPushButton#danger:disabled { color: #99939D; background-color: #EFEDF0; border-color: transparent; }
QPushButton[compact="true"] { min-height: 0; padding: 0; }
QAbstractSpinBox, QLineEdit {
    color: #351F39; background: #FFFFFF; border: 1px solid #D8D1DC;
    border-radius: 7px; padding: 4px 7px; min-height: 22px;
}
QAbstractSpinBox:focus, QLineEdit:focus { border-color: #726A95; }
QAbstractSpinBox:disabled, QLineEdit:disabled { color: #99939D; background: #EFEDF0; border-color: transparent; }
QAbstractSpinBox { padding-right: 22px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border; width: 20px; border: none; background: transparent;
}
QAbstractSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 7px; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 7px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: #E7E1EF; }
QAbstractSpinBox::up-button:pressed, QAbstractSpinBox::down-button:pressed { background: #D4CADF; }
QAbstractSpinBox::up-button:disabled, QAbstractSpinBox::down-button:disabled { background: transparent; }
QAbstractSpinBox::up-arrow, QAbstractSpinBox::down-arrow { width: 9px; height: 6px; }
QAbstractSpinBox[externalSteps="true"] { padding-right: 7px; }
QMenu { background: #FFFFFF; border: 1px solid #D8D1DC; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 30px; border-radius: 7px; }
QMenu::indicator { width: 16px; height: 16px; margin-left: 5px; }
QMenu::indicator:checked { image: url("__CHECK_IMAGE__"); }
QMenu::indicator:unchecked { image: none; }
QMenu::indicator:checked:disabled { image: url("__CHECK_IMAGE__"); }
QMenu::item:selected { background: #EEEAF4; color: #351F39; }
QMenu::item:disabled { color: #89818E; }
QMenu::separator { height: 1px; background: #E8E3E8; margin: 4px 8px; }
QMenuBar::item { padding: 4px 8px; }
QMenuBar::item:selected { background: #EEEAF4; }
""".replace("__CHECK_IMAGE__", _CHECK_IMAGE)

# Arrowless scrollbars: full-width quiet hit area, narrower rounded thumb.
# Native wheel, drag, keyboard and track/page clicks remain available.
SCROLL_STYLE = """
QScrollBar:vertical { background: #F4F1F4; border: none; width: 14px; margin: 0; border-radius: 7px; }
QScrollBar:horizontal { background: #F4F1F4; border: none; height: 14px; margin: 0; border-radius: 7px; }
QScrollBar::handle:vertical { background: #BCB3C1; border: none; border-radius: 5px; min-height: 28px; margin: 2px; }
QScrollBar::handle:horizontal { background: #BCB3C1; border: none; border-radius: 5px; min-width: 28px; margin: 2px; }
QScrollBar::handle:hover { background: #A79AAD; }
QScrollBar::handle:pressed { background: #82768D; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; border: none; background: transparent; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; border: none; background: transparent; }
QScrollBar::up-arrow, QScrollBar::down-arrow, QScrollBar::left-arrow, QScrollBar::right-arrow { image: none; width: 0px; height: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; border: none; }
QAbstractScrollArea::corner { background: #FCFBF7; border: none; }
"""
BUTTON_STYLE += SCROLL_STYLE

DIALOG_STYLE = """
QDialog { background:#FCFBF7; color:#351F39; }
QGroupBox { border:1px solid #D8D1DC; border-radius:8px; margin-top:12px; padding:10px 7px 7px 7px; }
QGroupBox::title { subcontrol-origin: margin; left:10px; padding:0 4px; color:#351F39; }
QTabWidget::pane { border:1px solid #D8D1DC; border-radius:8px; background:#FCFBF7; }
QTabBar::tab { background:#F3F0F4; color:#351F39; border:1px solid #D8D1DC; border-top-left-radius:6px; border-top-right-radius:6px; padding:6px 10px; margin-right:3px; }
QTabBar::tab:selected { background:#FFFFFF; border-color:#A99AB2; }
QLabel[previewSurface="true"] { background:#FFFFFF; border:1px solid #D8D1DC; border-radius:8px; }
"""
