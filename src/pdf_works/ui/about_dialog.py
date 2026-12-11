"""Offline product information and the notices shipped with this build."""
from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
    QPlainTextEdit, QVBoxLayout,
)
from ..updater import CURRENT
from .button_theme import BUTTON_STYLE, DIALOG_STYLE

PRODUCT_DESCRIPTION = "教員の仕事で使えそうなＰＤＦ編集アプリ"
REPOSITORY = "https://github.com/moyashimisosoup/pdf-works"


def notice_files():
    """Return the shipped local notices, not an inferred list of licenses."""
    package = Path(__file__).resolve().parents[1]
    if getattr(sys, "frozen", False):
        roots = [Path(sys._MEIPASS) / "legal"]
        font = package / "resources" / "fonts" / "OFL.txt"
        files = []
        for root in roots:
            if root.is_dir():
                for path in sorted(root.rglob("*")):
                    if path.is_file() and path.suffix.lower() in ("", ".txt", ".md", ".json", ".rst"):
                        files.append((path.relative_to(root).as_posix(), path))
        if font.is_file():
            files.append(("フォント / OFL.txt", font))
        return files
    # Source checkout: explicitly distinguish from distributed notices.
    root = package.parents[1]
    candidates = [("本体 / LICENSE", root / "LICENSE"),
                  ("フォント / OFL.txt", package / "resources" / "fonts" / "OFL.txt")]
    return [(name, path) for name, path in candidates if path.is_file()]


class LicenseDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ライセンス情報 | PDF Works")
        self.resize(820, 560)
        self.setStyleSheet(BUTTON_STYLE + DIALOG_STYLE)
        layout = QVBoxLayout(self)
        heading = QLabel("PDF Works：AGPL-3.0-only")
        heading.setStyleSheet("font-weight:600;")
        layout.addWidget(heading)
        hint = QLabel("この版に含まれるライセンス・著作権表示・対応ソースの案内を表示します。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.files = notice_files()
        row = QHBoxLayout()
        self.names = QListWidget()
        self.names.setMinimumWidth(240)
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        for name, _ in self.files:
            self.names.addItem(name)
        row.addWidget(self.names, 1)
        row.addWidget(self.body, 2)
        layout.addLayout(row, 1)
        self.names.currentRowChanged.connect(self._show_notice)
        if self.files:
            self.names.setCurrentRow(0)
        else:
            self.body.setPlainText("この実行環境には配布用のライセンス資料がありません。")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _show_notice(self, index):
        if not 0 <= index < len(self.files):
            return
        _, path = self.files[index]
        try:
            with path.open("rb") as stream:
                data = stream.read(20_000_001)
            if len(data) > 20_000_000:
                raise ValueError("資料が表示上限を超えています")
            self.body.setPlainText(data.decode("utf-8", errors="replace"))
        except (OSError, ValueError):
            self.body.setPlainText("この資料を読み込めませんでした。")


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PDF Worksについて")
        self.setStyleSheet(BUTTON_STYLE + DIALOG_STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(QIcon(str(Path(__file__).resolve().parents[1] / "resources" / "icons" / "pdfworks.ico")).pixmap(64, 64))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        for value, style in (("PDF Works", "font-size:23px;font-weight:600;"),
                             (CURRENT.removeprefix("v"), "color:#726A95;"),
                             (PRODUCT_DESCRIPTION, ""),
                             ("GNU Affero General Public License v3.0", "color:#726A95;")):
            label = QLabel(value)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            label.setStyleSheet(style)
            layout.addWidget(label)
        source = QLabel(f'<a href="{REPOSITORY}">ソースコード</a>')
        source.setAlignment(Qt.AlignmentFlag.AlignCenter)
        source.setOpenExternalLinks(True)
        layout.addWidget(source)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        license_button = buttons.addButton("ライセンス情報", QDialogButtonBox.ButtonRole.ActionRole)
        license_button.clicked.connect(lambda: LicenseDialog(self).exec())
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumWidth(360)
