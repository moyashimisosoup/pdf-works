"""Shows suggested pages with pictures. The person presses what should happen."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap, QTransform
from PySide6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .dialog_theme import SettingsScroll, polish_dialog

COLUMNS = 3
PICTURE = QSize(200, 200)
SECTIONS = (
    ("blank", "白紙のようなページ", "選ぶと削除します。薄い書き込みが見えるように、濃くして表示しています。"),
    ("repeated", "同じ内容のページ", "選ぶと削除します。先に出てくるページは残ります。"),
    ("turned", "向きが違うようなページ", "選ぶと、表示しているとおりの向きに回転します。"),
)
TILE_STYLE = """
QToolButton { background:#F1EFF8; border:1px solid #D5D0E4; border-radius:10px; padding:8px; }
QToolButton:hover { border-color:#8F84BE; }
QToolButton:focus { border:2px solid #8F84BE; padding:7px; }
QToolButton:checked { background:#DDD6F5; border:3px solid #6F61AE; padding:6px; font-weight:600; }
"""


class PageTile(QToolButton):
    def __init__(self, entry):
        super().__init__()
        self.entry = {key: value for key, value in entry.items() if key != "preview"}
        shown = entry["preview"]
        picture = QImage(shown["samples"], shown["width"], shown["height"], shown["width"],
                         QImage.Format.Format_Grayscale8).copy()
        self._label = f"{entry['row'] + 1}ページ"
        if entry["kind"] == "repeated":
            self._label += f"（{entry['same_as'] + 1}ページと同じ）"
        elif entry["kind"] == "turned":
            picture = picture.transformed(QTransform().rotate(entry["turn"]))
            self._label += {180: "（上下を逆に）", 90: "（右へ90°）", 270: "（左へ90°）"}[entry["turn"]]
        picture = QPixmap.fromImage(picture).scaled(
            PICTURE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.setIcon(QIcon(picture))
        self.setIconSize(PICTURE)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet(TILE_STYLE)
        self.toggled.connect(self._show_state)
        self._show_state(False)

    def _show_state(self, checked):
        self.setText(("✓ " if checked else "") + self._label)


class PageCheckDialog(QDialog):
    def __init__(self, found, page_count, parent=None):
        super().__init__(parent)
        self.setWindowTitle("整理するページの候補")
        self._page_count = page_count
        self.applied = None
        self.tiles = []
        layout = QVBoxLayout(self)
        hint = QLabel("整理するページを押して選んでください。選ばなかったページは変わりません。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 6, 0)
        for kind, title, explanation in SECTIONS:
            entries = [entry for entry in found if entry["kind"] == kind]
            if not entries:
                continue
            heading = QLabel(f"{title}（{len(entries)}）")
            heading.setStyleSheet("font-weight:600;")
            note = QLabel(explanation)
            note.setWordWrap(True)
            note.setStyleSheet("color:#726A95;")
            grid = QGridLayout()
            grid.setSpacing(8)
            for column in range(COLUMNS):
                grid.setColumnStretch(column, 1)
            for i, entry in enumerate(entries):
                tile = PageTile(entry)
                tile.toggled.connect(self._sync)
                grid.addWidget(tile, i // COLUMNS, i % COLUMNS)
                self.tiles.append(tile)
            body.addWidget(heading)
            body.addWidget(note)
            body.addLayout(grid)
            body.addSpacing(10)
        body.addStretch(1)
        scroll = SettingsScroll(content)
        scroll.viewport().setAutoFillBackground(False)
        content.setAutoFillBackground(False)
        layout.addWidget(scroll, 1)
        row = QHBoxLayout()
        self.summary = QLabel("")
        row.addWidget(self.summary, 1)
        cancel = QPushButton("キャンセル")
        cancel.clicked.connect(self.reject)
        self.apply_button = QPushButton("選んだページを整理")
        self.apply_button.clicked.connect(self._apply)
        row.addWidget(cancel)
        row.addWidget(self.apply_button)
        layout.addLayout(row)
        polish_dialog(self, layout, primary=self.apply_button)
        self.resize(780, 680)
        self._sync()

    def chosen(self):
        entries = [tile.entry for tile in self.tiles if tile.isChecked()]
        turns = {entry["row"]: entry["turn"] for entry in entries if entry["kind"] == "turned"}
        return turns, sorted(entry["row"] for entry in entries if entry["kind"] != "turned")

    def _sync(self, *_):
        turns, deleted = self.chosen()
        parts = [f"{len(rows)}ページを{word}" for rows, word in ((deleted, "削除"), (turns, "回転")) if rows]
        everything = len(deleted) >= self._page_count
        self.summary.setText("すべてのページは削除できません。" if everything else "、".join(parts))
        self.apply_button.setEnabled(bool(parts) and not everything)

    def _apply(self):
        self.applied = self.chosen()
        self.accept()
