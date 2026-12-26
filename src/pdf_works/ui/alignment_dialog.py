"""Single-pair A/B overlay and PDF alignment dialog for scoring workflows.

Only A is adjustable. Preview and export PDF I/O run in a dedicated spawned
worker through PdfBridge. The UI never parses private school documents.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from ..core.alignment import placement
from .alignment_canvas import AlignmentCanvas
from .zooming import sync_zoom_combo
from .workspace_icons import icon
from .button_theme import BUTTON_STYLE
from .theme import COMBO_STYLE
from .widgets.combo_box import SoftComboBox
from .dialog_theme import SettingsScroll, fit_to_screen
from .window_chrome import apply_native_chrome
from ..workers.bridge import PdfBridge


class AlignmentDialog(QDialog):
    """Match one answer sheet A to one fixed reference B and export A only."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("重ね合わせ・縮尺合わせ | PDF Works")
        self.setStyleSheet(BUTTON_STYLE + COMBO_STYLE)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1050, 770)
        self.setMinimumSize(740, 400)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._source: Path | None = None
        self._reference: Path | None = None
        self._details: dict | None = None
        self._images: dict[str, QImage] = {}
        self._preview_request: int | None = None
        self._single_request: tuple[int, str] | None = None
        self._export_request: int | None = None
        self._exporting = False
        self._drag_origin = (0.0, 0.0)
        self._detail_request = None
        self._detail_attempted = False
        self._bridge_closed = False
        self._restore_maximized = False
        self._bridge = PdfBridge(self)
        self._bridge.result_ready.connect(self._receive)
        self._bridge.worker_failed.connect(self._worker_failed)
        self._redraw_timer = QTimer(self)
        self._redraw_timer.setSingleShot(True)
        self._redraw_timer.setInterval(45)
        self._redraw_timer.timeout.connect(self._redraw)
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.setInterval(200)
        self._detail_timer.timeout.connect(self._request_detail)
        self._drop_targets = {}
        self._drop_styles = {}
        self._build()
        self._fullscreen_shortcut = QShortcut(QKeySequence('F11'), self)
        self._fullscreen_shortcut.activated.connect(self._toggle_fullscreen)
        self._bridge.start()

    def showEvent(self, event):
        super().showEvent(event)
        fit_to_screen(self)
        apply_native_chrome(self)

    @staticmethod
    def _preview_label(message: str) -> QLabel:
        label = QLabel(message)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setMinimumSize(180, 180)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        label.setStyleSheet(
            "background:#FFFFFF;border:1px solid #D8D0D4;"
            "border-radius:10px;color:#726A95;"
        )
        return label

    @staticmethod
    def _file_card(title: str, button_title: str) -> tuple[QFrame, QLabel, QPushButton]:
        frame = QFrame()
        frame.setObjectName("panel")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(5)
        heading = QLabel(title)
        heading.setStyleSheet("font-weight:600;")
        outer.addWidget(heading)
        line = QHBoxLayout()
        name = QLabel("PDFを選択／ドロップ")
        name.setStyleSheet("color:#726A95;")
        name.setMinimumWidth(0)
        name.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        name.setToolTip("元ファイルは変更しません")
        line.addWidget(name, 1)
        select = QPushButton(icon("open"), button_title)
        select.setMinimumWidth(118)
        line.addWidget(select)
        outer.addLayout(line)
        return frame, name, select

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(15, 14, 15, 12)
        outer.setSpacing(10)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        heading = QHBoxLayout()
        title = QLabel("縮尺合わせ")
        title.setStyleSheet("font-size:17px;font-weight:700;")
        heading.addWidget(title)
        hint = QLabel("Aの縮尺・位置をBに合わせて、調整済みAだけを新規PDFに保存")
        hint.setStyleSheet("color:#726A95;")
        hint.setWordWrap(True)
        hint.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        heading.addWidget(hint, 1)
        root.addLayout(heading)

        file_row = QHBoxLayout()
        file_row.setSpacing(10)
        a_card, self.a_filename, self.a_button = self._file_card(
            "A｜取り込み側（調整対象）", "Aを開く"
        )
        b_card, self.b_filename, self.b_button = self._file_card(
            "B｜見本（固定）", "Bを開く"
        )
        self._register_drop(a_card, "a")
        self._register_drop(b_card, "b")
        self.a_button.clicked.connect(lambda: self._choose("a"))
        self.b_button.clicked.connect(lambda: self._choose("b"))
        file_row.addWidget(a_card, 1)
        file_row.addWidget(b_card, 1)
        root.addLayout(file_row)

        display_row = QHBoxLayout()
        display_row.setSpacing(7)
        display_row.addWidget(QLabel("見比べ方"))
        self.mode = SoftComboBox()
        self.mode.addItems(("左右に並べる", "半透明で重ねる"))
        self.mode.setMinimumWidth(135)
        self.mode.currentIndexChanged.connect(self._change_mode)
        display_row.addWidget(self.mode)
        display_row.addSpacing(12)
        display_row.addWidget(QLabel("Aの不透明度"))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(10, 90)
        self.opacity.setSingleStep(5)
        self.opacity.setPageStep(10)
        self.opacity.setValue(50)
        self.opacity.setMinimumWidth(70)
        self.opacity.setMaximumWidth(130)
        self.opacity.valueChanged.connect(self._opacity_changed)
        display_row.addWidget(self.opacity)
        self.opacity_value = QLabel("50%")
        self.opacity_value.setMinimumWidth(38)
        display_row.addWidget(self.opacity_value)
        display_row.addStretch(1)
        display_row.addWidget(QLabel("表示拡大"))
        self.zoom_combo = SoftComboBox()
        for percent in (50, 75, 100, 150, 200, 300, 400, 600):
            self.zoom_combo.addItem(f"{percent}%", percent)
        self.zoom_combo.setCurrentIndex(2)
        self.zoom_combo.setToolTip(
            "表示のみ変更。Ctrl+ホイールで連続拡大、100%で全体表示"
        )
        self.zoom_combo.setMinimumWidth(90)
        self.zoom_combo.currentIndexChanged.connect(self._change_zoom)
        display_row.addWidget(self.zoom_combo)
        self.maximize_button = QPushButton("画面を最大化")
        self.maximize_button.setMinimumWidth(100)
        self.maximize_button.clicked.connect(self._toggle_maximize)
        display_row.addWidget(self.maximize_button)
        root.addLayout(display_row)

        info_row = QHBoxLayout()
        self.page_info = QLabel("各PDFの1ページ目を比較")
        self.page_info.setStyleSheet("color:#726A95;")
        info_row.addWidget(self.page_info)
        info_row.addStretch(1)
        self.drag_hint = QLabel("Ctrl+ホイール：表示拡大 ／ F11：全画面")
        self.drag_hint.setStyleSheet("color:#726A95;")
        info_row.addWidget(self.drag_hint)
        root.addLayout(info_row)

        self.display = QStackedWidget()
        side = QWidget()
        two = QHBoxLayout(side)
        two.setContentsMargins(0, 0, 0, 0)
        two.setSpacing(10)
        a_box = QVBoxLayout()
        a_box.addWidget(QLabel("A：調整後の配置"))
        self.a_preview = self._preview_label("調整対象Aを選択してください")
        a_box.addWidget(self.a_preview, 1)
        b_box = QVBoxLayout()
        b_box.addWidget(QLabel("B：固定された見本"))
        self.b_preview = self._preview_label("見本Bを選択してください")
        b_box.addWidget(self.b_preview, 1)
        self._register_drop(self.a_preview, "a")
        self._register_drop(self.b_preview, "b")
        two.addLayout(a_box, 1)
        two.addLayout(b_box, 1)
        self.display.addWidget(side)

        overlay = QWidget()
        overlay_layout = QVBoxLayout(overlay)
        overlay_layout.setContentsMargins(0, 0, 0, 0)
        help_label = QLabel("A移動：左ドラッグ・矢印 0.1mm ｜ Shift 1mm・Ctrl 0.01mm ｜ 表示移動：中ボタン／Space+ドラッグ")
        help_label.setWordWrap(True)
        overlay_layout.addWidget(help_label)
        self.overlay_preview = AlignmentCanvas()
        self.overlay_preview.moved_mm.connect(self._drag_a)
        self.overlay_preview.drag_started.connect(self._start_drag)
        self.overlay_preview.dragged_mm.connect(self._drag_from_origin)
        self.overlay_preview.zoom_changed.connect(self._sync_zoom)
        overlay_layout.addWidget(self.overlay_preview, 1)
        self.display.addWidget(overlay)
        root.addWidget(self.display, 1)

        settings = QFrame()
        settings.setObjectName("panel")
        settings_row = QHBoxLayout(settings)
        settings_row.setContentsMargins(12, 9, 12, 9)
        settings_row.setSpacing(9)
        settings_row.addWidget(QLabel("Aの調整"))
        self.scale = QDoubleSpinBox()
        self.scale.setRange(30.0, 300.0)
        self.scale.setDecimals(1)
        self.scale.setSingleStep(0.1)
        self.scale.setSuffix("%")
        self.scale.setValue(100.0)
        self.scale.setToolTip("100%はAをBのページ内に収めた初期倍率。0.1%単位で変更")
        self.x_offset = QDoubleSpinBox()
        self.y_offset = QDoubleSpinBox()
        for spin, text in (
            (self.x_offset, "横"), (self.y_offset, "縦")
        ):
            spin.setRange(-100.0, 100.0)
            spin.setDecimals(2)
            spin.setSingleStep(0.1)
            spin.setSuffix(" mm")
            spin.setToolTip(f"Aの{text}方向への移動量（ミリメートル）")
        for name, control in (
            ("倍率", self.scale), ("X", self.x_offset), ("Y", self.y_offset)
        ):
            settings_row.addWidget(QLabel(name))
            control.setMinimumWidth(100)
            settings_row.addWidget(control)
            control.valueChanged.connect(self._schedule_redraw)
        self.reset_button = QPushButton(icon("undo"), "調整を戻す")
        self.reset_button.clicked.connect(self._reset)
        settings_row.addWidget(self.reset_button)
        settings_row.addStretch(1)
        root.addWidget(settings)

        # Only show this consent when A really contains interactive objects.
        # A bare AcroForm dictionary with zero widgets is not a reason to block.
        self.visual_warning = QLabel("")
        self.visual_warning.setWordWrap(True)
        self.visual_warning.setStyleSheet("color:#94602F;")
        self.visual_warning.hide()
        root.addWidget(self.visual_warning)
        self.visual_consent = QCheckBox(
            "入力欄・注釈などを表示内容として固定し、リンク・添付情報を省いた"
            "新しいPDFを作成する"
        )
        self.visual_consent.setToolTip(
            "Aの元PDFは変更しません。新しいPDFは印刷用の見た目を優先します。"
        )
        self.visual_consent.toggled.connect(lambda *_: self._controls())
        self.visual_consent.hide()
        root.addWidget(self.visual_consent)

        footer = QHBoxLayout()
        self.message = QLabel("AとBを選択してください。元ファイルは変更しません。")
        self.message.setStyleSheet("color:#726A95;")
        footer.addWidget(self.message, 1)
        self.save_button = QPushButton(icon("save"), "調整済みAを別名保存")
        self.save_button.setObjectName("primary")
        self.save_button.setMinimumWidth(195)
        self.save_button.clicked.connect(self._save)
        self.close_button = QPushButton("閉じる")
        self.close_button.clicked.connect(self.close)
        footer.addWidget(self.save_button)
        footer.addWidget(self.close_button)
        outer.addWidget(SettingsScroll(content), 1)
        outer.addLayout(footer)

        self._change_mode()
        self._controls()

    def _controls(self):
        ready = bool(self._details and self._images)
        for button in (self.a_button, self.b_button):
            button.setEnabled(not self._exporting)
        for widget in (
            self.scale, self.x_offset, self.y_offset, self.reset_button,
            self.mode, self.opacity,
        ):
            widget.setEnabled(ready and not self._exporting)
        overlay_ready = ready and not self._exporting and self.mode.currentIndex() == 1
        self.opacity.setEnabled(overlay_ready)
        self.zoom_combo.setEnabled(overlay_ready)
        self.overlay_preview.setEnabled(overlay_ready)
        issues = self._details.get("source_issues", []) if self._details else []
        signed = "signature" in issues
        needs_consent = bool(issues) and not signed
        self.visual_consent.setEnabled(ready and not self._exporting)
        can_save = ready and not self._exporting and not signed and (not needs_consent or self.visual_consent.isChecked())
        self.save_button.setEnabled(can_save)
        if self._exporting:
            reason = "書き出し中です"
        elif signed:
            reason = "電子署名付きAは比較のみ可能です"
        elif needs_consent and not self.visual_consent.isChecked():
            reason = "表示内容の固定に同意すると保存できます"
        elif not self._source or not self._reference:
            reason = "AとBの両方を選択すると保存できます"
        elif not ready:
            reason = "比較プレビューの読み込み完了後に保存できます"
        else:
            reason = "調整済みAを別名保存"
        self.save_button.setToolTip(reason)
        self.save_button.setAccessibleDescription(reason)
        for widget in (self.scale, self.x_offset, self.y_offset, self.reset_button, self.mode):
            widget.setStatusTip("AとBが揃うと調整できます" if not ready else "")

    def _register_drop(self, widget, which):
        self._drop_targets[widget] = which
        self._drop_styles[widget] = widget.styleSheet()
        widget.setAcceptDrops(True)
        widget.installEventFilter(self)

    def _drop_pdf(self, mime):
        if self._exporting or not mime.hasUrls():
            return None
        urls = mime.urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            return None
        path = Path(urls[0].toLocalFile())
        try:
            return path if path.suffix.lower() == ".pdf" and path.is_file() else None
        except OSError:
            return None

    def eventFilter(self, watched, event):
        if watched in self._drop_targets:
            kind = event.type()
            if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop, QEvent.Type.DragLeave):
                original = self._drop_styles[watched]
                if kind == QEvent.Type.DragLeave:
                    watched.setStyleSheet(original)
                    event.accept()
                    return True
                path = self._drop_pdf(event.mimeData())
                if path is None:
                    watched.setStyleSheet(original)
                    event.ignore()
                    return True
                if kind == QEvent.Type.Drop:
                    watched.setStyleSheet(original)
                    self._set_file(self._drop_targets[watched], path)
                elif kind == QEvent.Type.DragEnter:
                    selector = "QFrame#panel" if isinstance(watched, QFrame) else "QLabel"
                    watched.setStyleSheet(original + selector + " {background:#E9F1F3; border:2px solid #726A95; border-radius:10px;}")
                event.setDropAction(Qt.DropAction.CopyAction)
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def _choose(self, which: str):
        if self._exporting:
            return
        name, _ = QFileDialog.getOpenFileName(
            self, "取り込み側Aを選択" if which == "a" else "見本Bを選択",
            "", "PDF (*.pdf)",
        )
        if not name:
            return
        self._set_file(which, Path(name))

    def _set_file(self, which: str, path: Path):
        if self._exporting or which not in ("a", "b"):
            return
        if which == "a":
            self._source = path
            label = self.a_filename
        else:
            self._reference = path
            label = self.b_filename
        label.setText(path.name)
        label.setToolTip(str(path))
        self._detail_timer.stop()
        self._detail_request = None
        self._detail_attempted = False
        self._preview_request = None
        self._single_request = None
        self._details = None
        self._images.pop(which, None)
        self.mode.setCurrentIndex(0)
        self.overlay_preview.clear_pages()
        preview = self.a_preview if which == "a" else self.b_preview
        preview.setText("読み込み中…")
        self._redraw()
        self.visual_consent.setChecked(False)
        self.visual_consent.hide()
        self.visual_warning.hide()
        self._controls()
        if self._source is not None and self._reference is not None:
            self._request_preview()
        else:
            other = "B" if which == "a" else "A"
            self.message.setText(f"読み込み中… 次に{other}を選択してください。")
            rid = self._bridge.send("align_single", path=str(path))
            if rid is None:
                preview.setText("読み込み待ち：選び直してください")
                self.message.setText("処理が混雑しています。ファイルを選び直してください。")
            else:
                self._single_request = (rid, which)

    def _request_preview(self):
        if self._exporting:
            return
        self.message.setText("プレビューを作成しています…")
        if "a" not in self._images:
            self.a_preview.setText("読み込み中…")
        if "b" not in self._images:
            self.b_preview.setText("読み込み中…")
        self.overlay_preview.clear_pages()
        rid = self._bridge.send(
            "align_preview", source=str(self._source),
            reference=str(self._reference),
        )
        if rid is None:
            self.message.setText("処理が混雑しています。もう一度ファイルを選択してください。")
        else:
            self._preview_request = rid

    @staticmethod
    def _to_qimage(data: dict) -> QImage:
        image = QImage(
            data["samples"], data["width"], data["height"],
            data["stride"], QImage.Format.Format_RGB888,
        ).copy()
        if image.isNull():
            raise ValueError("Cannot read preview bitmap")
        return image

    def _receive(self, reply: dict):
        op = reply.get("op")
        if op == "align_single":
            if not self._single_request or reply.get("id") != self._single_request[0]:
                return
            _, which = self._single_request
            self._single_request = None
            preview = self.a_preview if which == "a" else self.b_preview
            other = "B" if which == "a" else "A"
            try:
                if reply.get("status") != "ok":
                    raise ValueError("PDFを読み込めません")
                self._images[which] = self._to_qimage(reply["image"])
            except (ValueError, KeyError):
                preview.setText("読み込めませんでした")
                self.message.setText(f"{which.upper()}を読み込めません。PDFを選び直してください。")
                self._controls()
                return
            self.message.setText(f"{which.upper()}を読み込みました。次に{other}を選択してください。")
            self._controls()
            self._redraw()
        elif op == "align_preview":
            if reply.get("id") != self._preview_request:
                return
            self._preview_request = None
            if reply.get("status") != "ok":
                self.message.setText("比較できませんでした。A・Bを確認して選び直してください。")
                for key, preview in (("a", self.a_preview), ("b", self.b_preview)):
                    if key not in self._images:
                        preview.setText("比較用の読み込みに失敗")
                self._controls()
                QMessageBox.warning(
                    self, "PDFを比較できません", reply.get("message", "不明なエラー")
                )
                return
            self._details = {
                "source_size": tuple(reply["source_size"]),
                "reference_size": tuple(reply["reference_size"]),
                "source_pages": int(reply["source_pages"]),
                "reference_pages": int(reply["reference_pages"]),
                "source_issues": list(reply.get("source_issues", [])),
            }
            try:
                self._images = {
                    key: self._to_qimage(reply["images"][key])
                    for key in ("a", "b")
                }
            except ValueError:
                self._details = None
                self._images = {}
                self.message.setText("プレビュー画像を表示できません")
                return
            self.overlay_preview.set_pages(
                self._images["a"], self._images["b"],
                self._details["reference_size"],
            )
            self.overlay_preview.set_zoom_percent(
                float(self.zoom_combo.currentData())
            )
            self.page_info.setText(
                f"A全{self._details['source_pages']}ページを出力 / "
                "表示比較は各1ページ目"
            )
            issues = self._details["source_issues"]
            self.visual_consent.setChecked(False)
            if "signature" in issues:
                self.visual_warning.setText(
                    "Aには電子署名が含まれています。比較表示はできますが、"
                    "署名の有効性を保護するため、この画面では書き出せません。"
                )
                self.visual_warning.show()
                self.visual_consent.hide()
                self.message.setText("電子署名付きAは比較のみ可能です")
            elif issues:
                self.visual_warning.setText(
                    "AのPDFにフォーム入力欄・注釈・リンク・添付ファイルの"
                    "いずれかが含まれています。比較は可能です。"
                    "別名出力では画面に見える内容を固定し、"
                    "リンク・添付・編集可能な入力欄は引き継ぎません。"
                )
                self.visual_warning.show()
                self.visual_consent.show()
                self.message.setText("表示内容の固定に同意すると別名保存できます")
            else:
                self.visual_warning.hide()
                self.visual_consent.hide()
                self.message.setText("倍率・位置を調整してAだけを保存できます")
            self._controls()
            self._redraw()
        elif op == "align_detail":
            if reply.get("id") != self._detail_request:
                return
            self._detail_request = None
            if not self._details or reply.get("status") != "ok":
                return
            if any(tuple(reply[key]) != self._details[key]
                   for key in ("source_size", "reference_size")):
                self.message.setText("PDFの情報が変わりました。ファイルを選び直してください。")
                return
            if (reply.get("source_pages") != self._details["source_pages"]
                    or reply.get("reference_pages") != self._details["reference_pages"]
                    or list(reply.get("source_issues", [])) != self._details["source_issues"]):
                self.message.setText("PDFの情報が変わりました。ファイルを選び直してください。")
                return
            try:
                images = {key: self._to_qimage(reply["images"][key]) for key in ("a", "b")}
            except (ValueError, KeyError):
                return
            self._images = images
            self.overlay_preview.replace_images(images["a"], images["b"])
            self._redraw()
        elif op == "align_export":
            if reply.get("id") != self._export_request:
                return
            self._export_request = None
            self._exporting = False
            self._controls()
            if reply.get("status") == "ok":
                self.message.setText(
                    f"Aを{reply['pages']}ページ保存しました"
                )
                QMessageBox.information(
                    self, "保存完了",
                    f"調整したAを新しいPDFに保存しました。\n{reply['destination']}",
                )
            else:
                self.message.setText("保存できませんでした。元ファイルは変更していません。")
                QMessageBox.warning(
                    self, "保存できませんでした",
                    reply.get("message", "不明なエラー"),
                )

    def _worker_failed(self, message: str):
        self._exporting = False
        self._details = None
        self._single_request = None
        self._preview_request = None
        self.message.setText("PDF処理エラー：画面を開き直してください。")
        self._controls()
        QMessageBox.warning(self, "PDF処理エラー", message)

    def _change_mode(self, *_):
        self.display.setCurrentIndex(self.mode.currentIndex())
        self._controls()
        self._schedule_redraw()
        self._schedule_detail()
        if self.mode.currentIndex() == 1 and self.overlay_preview.isEnabled():
            self.overlay_preview.setFocus(Qt.FocusReason.OtherFocusReason)

    def _opacity_changed(self, value: int):
        self.opacity_value.setText(f"{value}%")
        self.overlay_preview.set_opacity_percent(value)
        self._schedule_redraw()

    def _change_zoom(self, *_):
        value = self.zoom_combo.currentData()
        if value is not None:
            self.overlay_preview.set_zoom_percent(float(value))

    def _sync_zoom(self, percent):
        sync_zoom_combo(self.zoom_combo, percent)
        self._schedule_detail()

    def _schedule_detail(self):
        if (self._details and not self._detail_attempted and not self._exporting
                and self.mode.currentIndex() == 1
                and self.overlay_preview.zoom_percent >= 180):
            self._detail_timer.start()
        else:
            self._detail_timer.stop()

    def _request_detail(self):
        if (not self._details or self._detail_attempted or self._exporting
                or self.mode.currentIndex() != 1
                or self.overlay_preview.zoom_percent < 180):
            return
        self._detail_attempted = True
        self._detail_request = self._bridge.send(
            "align_detail", source=str(self._source), reference=str(self._reference),
        )

    def _toggle_maximize(self):
        if self.isFullScreen() or self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._update_maximize_label()

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            if self._restore_maximized:
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._restore_maximized = self.isMaximized()
            self.showFullScreen()
        self._update_maximize_label()

    def _update_maximize_label(self):
        self.maximize_button.setText(
            "通常サイズ" if self.isMaximized() or self.isFullScreen() else "画面を最大化"
        )

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "maximize_button"):
            self._update_maximize_label()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self._toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def _shutdown_bridge(self):
        if not self._bridge_closed:
            self._bridge_closed = True
            self._detail_timer.stop()
            self._bridge.close()

    def reject(self):
        if self._exporting:
            return
        self._shutdown_bridge()
        super().reject()

    def _start_drag(self):
        self._drag_origin = (self.x_offset.value(), self.y_offset.value())

    def _drag_from_origin(self, dx_mm, dy_mm):
        self._apply_offsets(self._drag_origin[0] + dx_mm,
                            self._drag_origin[1] + dy_mm)

    def _drag_a(self, dx_mm: float, dy_mm: float):
        self._apply_offsets(self.x_offset.value() + dx_mm,
                            self.y_offset.value() + dy_mm)

    def _apply_offsets(self, x, y):
        if not self._details or self._exporting or self.mode.currentIndex() != 1:
            return
        self.x_offset.setValue(x)
        self.y_offset.setValue(y)
        self._redraw_timer.stop()
        self._redraw()

    def _schedule_redraw(self, *_):
        if self._images:
            self._redraw_timer.start()

    def _reset(self):
        for control, value in (
            (self.scale, 100.0),
            (self.x_offset, 0.0),
            (self.y_offset, 0.0),
        ):
            control.setValue(value)
        self._schedule_redraw()

    @staticmethod
    def _fit(label: QLabel, bitmap: QImage):
        available = label.size() - QSize(14, 14)
        if available.width() < 10 or available.height() < 10:
            return
        pixmap = QPixmap.fromImage(bitmap)
        label.setPixmap(pixmap.scaled(
            available, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))

    def _compose(self, *, opacity: float, background: bool) -> QImage:
        b = self._images["b"]
        a = self._images["a"]
        canvas = QImage(b.width(), b.height(), QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(QColor("#FFFFFF"))
        painter = QPainter(canvas)
        if background:
            painter.drawImage(0, 0, b)
        rect = placement(
            self._details["source_size"], self._details["reference_size"],
            self.scale.value(), self.x_offset.value(), self.y_offset.value(),
        )
        ref_width, ref_height = self._details["reference_size"]
        target = QRectF(
            rect[0] * b.width() / ref_width,
            rect[1] * b.height() / ref_height,
            (rect[2] - rect[0]) * b.width() / ref_width,
            (rect[3] - rect[1]) * b.height() / ref_height,
        )
        painter.setOpacity(opacity)
        painter.drawImage(target, a)
        painter.end()
        return canvas

    def _redraw(self):
        if not self._details:
            for key, preview in (("a", self.a_preview), ("b", self.b_preview)):
                if key in self._images:
                    self._fit(preview, self._images[key])
            return
        if not self._images:
            return
        rect = placement(
            self._details["source_size"], self._details["reference_size"],
            self.scale.value(), self.x_offset.value(), self.y_offset.value(),
        )
        self.overlay_preview.set_placement(rect)
        self.overlay_preview.set_opacity_percent(self.opacity.value())
        if self.mode.currentIndex() == 0:
            self._fit(self.a_preview, self._compose(opacity=1.0, background=False))
            self._fit(self.b_preview, self._images["b"])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_redraw_timer"):
            self._schedule_redraw()

    def _save(self):
        if not self._details or self._exporting:
            return
        issues = self._details.get("source_issues", [])
        if "signature" in issues or (issues and not self.visual_consent.isChecked()):
            return
        suggestion = str(self._source.with_name(self._source.stem + "_aligned.pdf"))
        name, _ = QFileDialog.getSaveFileName(
            self, "調整済みAを別名保存", suggestion, "PDF (*.pdf)",
        )
        if not name:
            return
        target = Path(name)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        if (target.resolve() in (self._source.resolve(), self._reference.resolve())
                or target.exists() or target.is_symlink()):
            QMessageBox.warning(
                self, "保存先を確認",
                "元ファイルA・Bや既存のファイルは上書きできません。",
            )
            return
        rid = self._bridge.send(
            "align_export", source=str(self._source),
            reference=str(self._reference),
            destination=str(target), percent=self.scale.value(),
            x_mm=self.x_offset.value(), y_mm=self.y_offset.value(),
            allow_visual_only=self.visual_consent.isChecked(),
        )
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDF処理が混雑しています。")
            return
        self._export_request = rid
        self._exporting = True
        self._controls()
        self.message.setText("Aを新しいPDFに書き出しています…")

    def closeEvent(self, event):
        if self._exporting:
            if QMessageBox.question(
                self, "処理中", "まだ書き出しが終わっていません。中止して閉じますか？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._exporting = False
        self._shutdown_bridge()
        super().closeEvent(event)
