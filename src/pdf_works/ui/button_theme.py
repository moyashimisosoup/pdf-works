"""Soft Outline 2: flat, stable geometry and quiet interaction states."""

BUTTON_STYLE = """
QPushButton {
    color: #351F39;
    background-color: #F9F7FA;
    border: 1px solid #D8D1DC;
    border-radius: 8px;
    min-height: 22px;
    padding: 5px 9px;
}
QPushButton:hover { background-color: #F0EDF5; border-color: #C4B9D0; }
QPushButton:pressed { background-color: #E7E1EF; border-color: #A89ABB; }
QPushButton:checked { background-color: #E7E1EF; border-color: #726A95; }
QPushButton:focus { border-color: #726A95; }
QPushButton:disabled { color: #89818E; background-color: #F2F0F2; border-color: #E1DDE2; }
QPushButton#primary { background-color: #E9F1F3; border-color: #9BB9C3; }
QPushButton#primary:hover { background-color: #DDECF0; border-color: #709FB0; }
QPushButton#primary:pressed { background-color: #CDDFE5; border-color: #527F91; }
QPushButton#primary:disabled { color: #89818E; background-color: #F1F4F4; border-color: #E2E7E8; }
QPushButton#danger { color: #AB535B; background-color: #FCF4F1; border-color: #E0C9C6; }
QPushButton#danger:hover { background-color: #F8E9E7; }
QPushButton#danger:pressed { background-color: #F0DAD7; border-color: #C5A49C; }
QPushButton#danger:disabled { color: #89818E; background-color: #F2F0F2; border-color: #E1DDE2; }
QPushButton[compact="true"] { min-height: 0; padding: 0; }
QAbstractSpinBox, QLineEdit {
    color: #351F39; background: #FFFFFF; border: 1px solid #D8D1DC;
    border-radius: 7px; padding: 4px 7px; min-height: 22px;
}
QAbstractSpinBox:focus, QLineEdit:focus { border-color: #726A95; }
QAbstractSpinBox:disabled, QLineEdit:disabled { color: #89818E; background: #F2F0F2; }
QMenu { background: #FFFFFF; border: 1px solid #D8D1DC; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background: #EEEAF4; color: #351F39; }
QMenu::item:disabled { color: #89818E; }
QMenu::separator { height: 1px; background: #E8E3E8; margin: 4px 8px; }
QMenuBar::item { padding: 4px 8px; }
QMenuBar::item:selected { background: #EEEAF4; }
"""
