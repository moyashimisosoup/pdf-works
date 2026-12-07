"""System typography: no font downloads or embedded UI font dependency."""
from __future__ import annotations
import sys
from PySide6.QtGui import QFont, QFontDatabase

# Legacy preset identifiers remain readable, but startup uses regular weight.
PRESETS = {"gentle": "標準 400", "standard": "標準 400", "clear": "太字 600"}
WEIGHTS = {"gentle": QFont.Weight.Normal, "standard": QFont.Weight.Normal,
           "clear": QFont.Weight.DemiBold}


def load_local_fonts(preset="standard"):
    """Compatibility entry point; system fonts require no registration."""
    return False


def font_for_preset(preset="standard"):
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    if sys.platform == "win32":
        installed = set(QFontDatabase.families())
        families = [name for name in ("Segoe UI", "Yu Gothic UI", "Meiryo")
                    if name in installed]
        if families:
            font.setFamilies(families)
    font.setPointSizeF(10.0)
    font.setWeight(WEIGHTS.get(preset, QFont.Weight.Normal))
    font.setStyleHint(QFont.StyleHint.SansSerif)
    return font


def font_status():
    return {"embedded": False, "complete": True,
            "family": font_for_preset().family(), "loaded_weights": 0}
