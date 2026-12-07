"""System typography with a pinned local Japanese fallback; no runtime network."""
from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtGui import QFont, QFontDatabase, QTextLayout

PRESETS = {"gentle": "標準 400", "standard": "標準 400", "clear": "太字 600"}
WEIGHTS = {"gentle": QFont.Weight.Normal, "standard": QFont.Weight.Normal,
           "clear": QFont.Weight.DemiBold}
PROBE = "PDF Works 0123 開く 保存 ページ 回転 傾き調整 切り出し あア ±"
FALLBACK_PATH = Path(__file__).resolve().parents[1] / "resources" / "fonts" / "ZenMaruGothic-Regular.ttf"
_fallback_family = None


def has_ui_glyphs(font):
    """Check shaped glyphs, including Qt's actual fallback selection."""
    layout = QTextLayout(PROBE, font)
    layout.beginLayout()
    line = layout.createLine()
    if line.isValid():
        line.setLineWidth(10000)
    layout.endLayout()
    runs = layout.glyphRuns()
    return bool(runs) and all(run.glyphIndexes() and
                              all(index != 0 for index in run.glyphIndexes())
                              for run in runs)


def load_local_fonts(preset="standard"):
    global _fallback_family
    if _fallback_family is None and FALLBACK_PATH.is_file():
        font_id = QFontDatabase.addApplicationFont(str(FALLBACK_PATH))
        if font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                _fallback_family = families[0]
    return _fallback_family is not None


def font_for_preset(preset="standard"):
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPointSizeF(10.0)
    font.setWeight(WEIGHTS.get(preset, QFont.Weight.Normal))
    font.setStyleHint(QFont.StyleHint.SansSerif)
    installed = set(QFontDatabase.families())
    candidates = ["Segoe UI", "Yu Gothic UI", "Meiryo"] if sys.platform == "win32" else []
    for name in candidates:
        if name in installed:
            candidate = QFont(name, 10)
            candidate.setWeight(WEIGHTS.get(preset, QFont.Weight.Normal))
            candidate.setStyleHint(QFont.StyleHint.SansSerif)
            if has_ui_glyphs(candidate):
                return candidate
    if has_ui_glyphs(font):
        return font
    if load_local_fonts():
        fallback = QFont(_fallback_family, 10)
        fallback.setWeight(WEIGHTS.get(preset, QFont.Weight.Normal))
        fallback.setStyleHint(QFont.StyleHint.SansSerif)
        if has_ui_glyphs(fallback):
            return fallback
    return font


def font_status():
    font = font_for_preset()
    return {"embedded": _fallback_family is not None, "complete": has_ui_glyphs(font),
            "family": font.family(), "loaded_weights": int(_fallback_family is not None)}
