"""Non-destructive page editor on top of the alpha viewer."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from uuid import uuid4
from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QListWidgetItem, QDoubleSpinBox, QMenu, QInputDialog, QSizePolicy)
from .main_window import MainWindow
from .workspace_icons import icon
from .workspace_shell import WorkspaceShell
from .update_dialog import check_update, configure_retention
from ..updater import CURRENT
from .roi_gallery import CropGallery
from .alignment_dialog import AlignmentDialog
from .split_dialog import SplitGroupsDialog
from ..core.page_edit import EditSession
from ..core.page_extract import selected_page_specs
from ..core.file_size import format_file_size


LOSS_NAMES = (
    ("bookmarks", "しおり（{}件）"), ("attachments", "添付ファイル（{}件）"),
    ("title", "題名などの文書情報"), ("layers", "レイヤー（{}件）"),
    ("labels", "ページ番号の表示設定"), ("links", "リンク（{}件）"),
    ("annotations", "注釈（{}件）"), ("form", "入力欄（{}件）"),
    ("protection", "印刷や編集の制限"), ("signature", "電子署名の効力"),
)
FILES_LEFT = ("書き出しの途中で止まりました。保存先のフォルダに、"
              "途中までのファイルが残っていることがあります。")


class EditWindow(MainWindow):
    def __init__(self):
        self._output_job = None
        self._broken_pages = set()
        self._form_sources = set()
        self._interrupted_text = ""
        self._cancelled = self._files_left = False
        self._stall_box = None
        self._session: EditSession | None = None
        self._source_sizes: list[tuple[float, float]] = []
        self._edit_epoch = 0
        self._add_request = None
        self._check_request = None
        self._add_at = 0
        self._add_replace = False
        self._source_labels = []
        self._clipboard = ()
        self._saving = False
        self._roi_exporting = False
        self._sheet_exporting = False
        self._page_exporting = False
        self._page_export_request = None
        self._page_export_operation = None
        self._optimizing = False
        self._optimize_request = None
        self._sheet_request = None
        self._roi_request = None
        self._roi_sources_pending = []
        self._gallery_files = []
        self._gallery_sources = []
        self._gallery_order = []
        self._gallery_excluded = set()
        self._gallery = None
        self._gallery_serial = 0
        self._list_navigation = False
        self._save_request = None
        self._single_page_export = False
        self._saved_snapshot: list[tuple[int, int]] | None = None
        self._saved_fine: list[int] | None = None
        self._saved_geometry = None
        self._alignment_dialog = None
        self._geometry_dialog = None
        self._print_dialog = None
        self._process_dialog = None
        self._smart_align_dialog = None
        self.update_target = None
        super().__init__()
        self.setWindowTitle("PDF Works " + CURRENT)
        self.update_button = QPushButton("アップデート")
        self.update_button.setToolTip("現在の版を表示し、最新版を確認します")
        update_menu = QMenu(self.update_button)
        update_menu.addAction(icon("update"), "更新を確認", lambda: check_update(self))
        update_menu.addAction("旧版の保存数", lambda: configure_retention(self))
        self.update_button.setMenu(update_menu)
        self.statusBar().addPermanentWidget(self.update_button)
        self.update_button.setIcon(icon('update'))
        self.update_button.setIconSize(QSize(18, 18))
        # Updates remain accessible in Help; keep the status bar for document state.
        self.update_button.hide()
        self.retry_button = QPushButton("PDF処理を再開")
        self.retry_button.setToolTip("停止したPDF処理をもう一度始めます。編集内容は残っています")
        self.retry_button.clicked.connect(self._retry_worker)
        self.statusBar().addPermanentWidget(self.retry_button)
        self.retry_button.hide()
        self.cancel_button = QPushButton("中止")
        self.cancel_button.setToolTip("今の処理をやめます。編集内容は残ります")
        self.cancel_button.clicked.connect(self._cancel_job)
        self.statusBar().addPermanentWidget(self.cancel_button)
        self.cancel_button.hide()
        # Most jobs end at once; do not flash a button for those.
        self._cancel_timer = QTimer(self)
        self._cancel_timer.setSingleShot(True)
        self._cancel_timer.setInterval(700)
        self._cancel_timer.timeout.connect(
            lambda: self.cancel_button.setVisible(self._cancellable()))

    def _build_ui(self):
        super()._build_ui()
        # ExtendedSelection retains Qt's native Ctrl/Shift mouse and key behavior.
        self.page_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.page_list.currentRowChanged.disconnect(self._select_page)
        self.page_list.currentRowChanged.connect(self._on_page_current_changed)
        self.page_list.itemSelectionChanged.connect(self._on_page_selection_changed)
        self.setAcceptDrops(True)
        self.page_list.can_drag = lambda: self._session is not None and not self._page_output_busy()
        # Rebuild the list only after Qt has finished delivering the drop.
        self.page_list.pages_dropped.connect(
            lambda at: self._edit(("move_to", at)), Qt.ConnectionType.QueuedConnection)
        self.page_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.page_list.customContextMenuRequested.connect(self._page_menu)
        self.viewer.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.viewer.customContextMenuRequested.connect(
            lambda pos: self._show_page_menu(self._current_page, self.viewer.mapToGlobal(pos))
        )
        self.open_button.setToolTip("PDFを開く（Ctrl+O）／PDFをウィンドウにドロップ")
        self.filename.setMinimumWidth(0)
        self.filename.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.selection_label = QLabel("選択 0 ページ")
        self.selection_label.setWordWrap(False)
        self.selection_label.setStyleSheet("color:#726A95;")
        self.page_list.parentWidget().layout().insertWidget(1, self.selection_label)
        tools = QHBoxLayout()
        tools.setSpacing(6)
        self._edit_buttons = {}
        for key, label, args in (
            ("left", "↶ 90°", ("rotate", -90)),
            ("right", "↷ 90°", ("rotate", 90)),
            ("delete", "削除", ("delete",)),
            ("up", "上へ", ("move", -1)),
            ("down", "下へ", ("move", 1)),
            ("undo", "元に戻す", ("undo",)),
        ):
            button = QPushButton(label)
            if key == "delete":
                button.setObjectName("danger")
            button.setMinimumWidth(button.sizeHint().width() + 12)
            button.clicked.connect(lambda checked=False, a=args: self._edit(a))
            self._edit_buttons[key] = button
            tools.addWidget(button)
        tools.addStretch(1)
        self._edit_row = tools
        self.centralWidget().layout().insertLayout(2, tools)
        fine_row = QHBoxLayout()
        fine_row.setSpacing(6)
        fine_icon = QLabel()
        fine_icon.setPixmap(icon("tilt").pixmap(QSize(18, 18)))
        fine_icon.setToolTip("傾き微調整")
        fine_row.addWidget(fine_icon)
        fine_row.addWidget(QLabel("傾き微調整"))
        self.fine_left = QPushButton("−0.1°")
        self.fine_right = QPushButton("+0.1°")
        self.fine_spin = QDoubleSpinBox()
        self.fine_spin.setRange(-10.0, 10.0)
        self.fine_spin.setSingleStep(0.1)
        self.fine_spin.setDecimals(1)
        self.fine_spin.setSuffix("°")
        self.fine_spin.setToolTip("選択ページの傾きを0.1度単位で入力。-10°～+10°")
        self.fine_left.setToolTip("反時計回りへ0.1°")
        self.fine_right.setToolTip("時計回りへ0.1°")
        self.fine_left.clicked.connect(
            lambda: self.fine_spin.setValue(round(self.fine_spin.value()-0.1, 1))
        )
        self.fine_right.clicked.connect(
            lambda: self.fine_spin.setValue(round(self.fine_spin.value()+0.1, 1))
        )
        self.fine_spin.valueChanged.connect(self._on_fine_tilt)
        fine_row.addWidget(self.fine_left)
        fine_row.addWidget(self.fine_spin)
        fine_row.addWidget(self.fine_right)
        fine_row.addWidget(QLabel("選択ページ"))
        fine_row.addStretch(1)
        self._fine_row = fine_row
        self.centralWidget().layout().insertLayout(3, fine_row)
        self.save_button = QPushButton("別名保存")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(lambda: self._save_as())
        header = self.centralWidget().layout().itemAt(0).layout()
        header.addWidget(self.save_button)
        self.align_button = QPushButton("A/B 縮尺合わせ")
        self.align_button.setToolTip("取り込み側Aを見本Bに重ねて合わせ、Aだけ別名保存")
        self.align_button.setMinimumWidth(
            self.align_button.sizeHint().width() + 16
        )
        self.align_button.clicked.connect(self._open_alignment)
        header.addWidget(self.align_button)
        self._setup_roi_tools()
        self._setup_page_export_tools()
        self._setup_optimization_tools()
        self._setup_keyboard_shortcuts()
        self._apply_workspace_icons()
        self._workspace = WorkspaceShell(self)
        self._update_controls()

    def _apply_workspace_icons(self):
        buttons = {
            **self._edit_buttons, "open": self.open_button,
            "save": self.save_button, "align": self.align_button,
            "extract": self.extract_button, "split": self.split_button,
            "crop": self.roi_toggle, "grid": self.gallery_button,
            "compress": self.optimize_button,
        }
        for name, button in buttons.items():
            button.setIcon(icon(name))
            button.setIconSize(QSize(18, 18))
            button.setMinimumWidth(button.sizeHint().width() + 8)
        self.groups_button.setIcon(icon("split"))
        self.roi_export.setIcon(icon("save"))
        self.roi_clear.setIcon(icon("crop_clear"))
        # Keep labels for accessibility; no icon-only critical commands.
        self._edit_buttons["left"].setText("左90°")
        self._edit_buttons["right"].setText("右90°")

    def _dropped_pdf(self, event):
        mime = event.mimeData()
        if not mime.hasUrls():
            return None
        urls = mime.urls()
        if not urls or len(urls) > 32 or (self._session is None and len(urls) != 1):
            return None
        if any(not u.isLocalFile() for u in urls):
            return None
        paths = [Path(u.toLocalFile()) for u in urls]
        return paths if all(p.suffix.lower() == ".pdf" and p.is_file() for p in paths) else None

    def dragEnterEvent(self, event):
        if not self._page_output_busy() and self._dropped_pdf(event) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        path = self._dropped_pdf(event)
        if path is None or self._page_output_busy():
            event.ignore()
            return
        if self._session is not None:
            self._add_pdfs([str(p) for p in path])
        else:
            self.open_pdf(str(path[0]))
        event.acceptProposedAction()

    def _page_menu(self, pos):
        item = self.page_list.itemAt(pos)
        if item is None:
            return
        point = self.page_list.viewport().mapToGlobal(pos)
        if item.isSelected() and len(self._selected_rows()) > 1:
            self._show_selection_menu(point)
        else:
            self._show_page_menu(self.page_list.row(item), point)

    def _go_to_page(self):
        if not self._sizes:
            return
        number, ok = QInputDialog.getInt(
            self, "ページ番号へ移動", f"ページ番号（1〜{len(self._sizes)}）",
            self._current_page + 1, 1, len(self._sizes))
        if ok:
            self._select_page(number - 1)

    def _tilt_selection(self):
        rows = self._selected_rows()
        if not rows:
            return
        angle, ok = QInputDialog.getDouble(
            self, "選択ページの傾き", f"選択中の{len(rows)}ページの傾き（°）",
            self._session.pages[rows[0]].fine_tenths / 10, -10.0, 10.0, 1)
        if ok:
            self._edit(("fine", int(round(angle * 10))))

    def _selection_menu(self):
        """Every entry acts on all selected pages, as its title says."""
        rows = self._selected_rows()
        total = len(self._session.pages)
        locked = any(self._session.pages[i].geometry_json is not None for i in rows)
        menu = QMenu(self)
        menu.addAction(f"選択中の{len(rows)}ページ").setEnabled(False)
        menu.addSeparator()
        menu.addAction(icon("extract"), "1つのPDFに書き出す…", self.extract_button.click).setEnabled(
            self.extract_button.isEnabled())
        menu.addSeparator()
        for glyph, label, slot in (
            ("left", "左へ90°回転", lambda: self._edit(("rotate", -90))),
            ("right", "右へ90°回転", lambda: self._edit(("rotate", 90))),
            ("tilt", "傾き微調整…", self._tilt_selection),
            ("undo", "傾きを0°に戻す", lambda: self._edit(("fine", 0))),
        ):
            menu.addAction(icon(glyph), label, slot).setEnabled(not locked)
        menu.addSeparator()
        menu.addAction("先頭へ移動", lambda: self._edit(("move_to", 0))).setEnabled(
            rows != list(range(len(rows))))
        menu.addAction("末尾へ移動", lambda: self._edit(("move_to", total))).setEnabled(
            rows != list(range(total - len(rows), total)))
        menu.addAction("複製", lambda: self._edit(("duplicate",)))
        menu.addAction(icon("delete"), "削除…", lambda: self._edit(("delete",))).setEnabled(
            len(rows) < total)
        return menu

    def _show_selection_menu(self, global_pos):
        if self._session is not None and not self._page_output_busy():
            self._selection_menu().exec(global_pos)

    def _focus_single_page(self, row):
        self._select_page(row)

    def _edit_one(self, row, action):
        if self._session is None or self._page_output_busy():
            return
        if not 0 <= row < len(self._session.pages):
            return
        self._focus_single_page(row)
        self._edit(action)

    def _fine_one(self, row):
        if self._session is None or self._page_output_busy():
            return
        if not 0 <= row < len(self._session.pages):
            return
        angle, ok = QInputDialog.getDouble(
            self, "このページの傾き", "傾き（°）",
            self._session.pages[row].fine_tenths / 10, -10.0, 10.0, 1,
        )
        if ok:
            self._edit_one(row, ("fine", int(round(angle * 10))))

    def _show_page_menu(self, row, global_pos):
        if self._session is None or self._page_output_busy():
            return
        if not 0 <= row < len(self._session.pages):
            return
        menu = QMenu(self)
        title = menu.addAction(f"ページ {row + 1}")
        title.setEnabled(False)
        menu.addSeparator()
        menu.addAction(icon("extract"), "このページをPDFに書き出す", lambda: self._save_as(row=row))
        menu.addSeparator()
        menu.addAction(icon("left"), "左へ90°回転", lambda: self._edit_one(row, ("rotate", -90)))
        menu.addAction(icon("right"), "右へ90°回転", lambda: self._edit_one(row, ("rotate", 90)))
        menu.addAction(icon("tilt"), "傾き微調整…", lambda: self._fine_one(row))
        menu.addAction(icon("undo"), "傾きを0°に戻す", lambda: self._edit_one(row, ("fine", 0)))
        menu.addSeparator()
        menu.addAction("このページを複製", lambda: self._edit_one(row, ("duplicate",)))
        delete = menu.addAction(icon("delete"), "このページを削除", lambda: self._edit_one(row, ("delete",)))
        delete.setEnabled(len(self._session.pages) > 1)
        undo = menu.addAction(icon("undo"), "元に戻す", lambda: self._edit(("undo",)))
        undo.setEnabled(self._session.can_undo)
        menu.exec(global_pos)

    def _open_geometry(self):
        if self._session is None or not self._pdf_path or self._page_output_busy():
            return
        from .geometry_dialog import GeometryDialog
        dialog=GeometryDialog(self)
        self._geometry_dialog=dialog
        self._update_controls()
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.applied is not None:
                rows,config=dialog.applied
                self._session.set_geometry_many(rows,config)
                self._refresh_pages(self._current_page,
                                    [self._session.pages[i].instance_id for i in rows])
                self.statusBar().showMessage("加工設定を編集に反映しました")
        finally:
            self._geometry_dialog=None
            dialog.deleteLater()
            self._update_controls()

    def _open_alignment(self):
        if self._page_output_busy():
            return
        dialog = self._alignment_dialog
        if dialog is not None and dialog.isVisible():
            dialog.raise_()
            dialog.activateWindow()
            return
        dialog = AlignmentDialog(self)
        dialog.setModal(True)
        self._alignment_dialog = dialog
        dialog.destroyed.connect(
            lambda *_: setattr(self, "_alignment_dialog", None)
        )
        dialog.show()

    def _on_fine_tilt(self, degrees: float):
        if self._session is None or self._page_output_busy():
            return
        self._edit(("fine", int(round(degrees * 10))))

    def _sync_fine_controls(self):
        if not hasattr(self, "fine_spin"):
            return
        page = (self._session.pages[self._current_page]
                if self._session is not None
                and 0 <= self._current_page < len(self._session.pages) else None)
        self.fine_spin.blockSignals(True)
        self.fine_spin.setValue(page.fine_tenths / 10.0 if page else 0.0)
        self.fine_spin.blockSignals(False)

    def _setup_page_export_tools(self):
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.extract_button = QPushButton("選択を抽出")
        self.extract_button.setToolTip(
            "選択したページだけを編集後の順序で別のPDFに保存します"
        )
        self.extract_button.clicked.connect(self._extract_selected)
        self.split_button = QPushButton("1ページずつ分割")
        self.split_button.setToolTip(
            "選択した各ページを個別PDFに保存します。元PDFは変更されません"
        )
        self.split_button.clicked.connect(self._split_selected)
        self.groups_button = QPushButton("条件で分割")
        self.groups_button.setToolTip(
            "すべての編集中ページを指定位置・指定ページ数で分割します"
        )
        self.groups_button.clicked.connect(self._split_groups)
        for button in (self.extract_button, self.split_button, self.groups_button):
            button.setMinimumWidth(button.sizeHint().width() + 16)
            actions.addWidget(button)
        self.export_info = QLabel("選択ページを別名保存")
        self.export_info.setWordWrap(False)
        self.export_info.setStyleSheet("color: #726A95;")
        self.export_info.hide()
        self._export_actions = actions
        actions.addStretch(1)
        self.centralWidget().layout().insertLayout(4, actions)

    def _setup_optimization_tools(self):
        self.optimize_button = QPushButton("容量を最適化")
        self.optimize_button.setMinimumWidth(
            self.optimize_button.sizeHint().width() + 16
        )
        self.optimize_button.setToolTip(
            "元PDFを品質維持で新規保存します。未保存のページ編集は対象外です。"
        )
        self.optimize_button.clicked.connect(self._optimize_source)
        self._export_actions.insertWidget(
            self._export_actions.count() - 1, self.optimize_button
        )

    def _optimize_source(self):
        if self._session is None or not self._pdf_path or self._page_output_busy():
            return
        if self._dirty() or self._complex_pages():
            QMessageBox.information(
                self, "未保存の編集",
                "先に編集結果を別名保存し、そのPDFを開いてください。"
                "容量の最適化は現在開いている元PDFだけを対象にします。",
            )
            return
        source = Path(self._pdf_path)
        proposal = source.with_name(source.stem + "_optimized.pdf")
        name, _ = QFileDialog.getSaveFileName(
            self, "品質維持でPDFを最適化", str(proposal), "PDF (*.pdf)"
        )
        if not name:
            return
        target = Path(name)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        if (target.exists() or target.is_symlink()
                or target.resolve() == source.resolve()):
            QMessageBox.warning(
                self, "保存先を確認",
                "元PDFや既存ファイルには上書きできません。",
            )
            return
        rid = self._bridge.send(
            "optimize_lossless", generation=self._generation,
            destination=str(target),
        )
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._optimizing = True
        self._optimize_request = rid
        self._update_controls()
        self.statusBar().showMessage("PDFの品質維持最適化と再検証を実行中…")

    def _selected_specs(self):
        if self._session is None:
            return []
        rows = self._selected_rows()
        if not rows:
            return []
        return selected_page_specs(self._session.snapshot(), rows)

    def update_idle(self):
        return (not self._dirty() and not self._page_output_busy()
                and not (self._alignment_dialog and self._alignment_dialog.isVisible())
                and not (self._gallery and self._gallery.isVisible()))

    def _busy_text(self):
        state = getattr(self._bridge, "state", "running")
        return {"stopped": "PDF処理が停止しています",
                "recovering": "PDF処理を再開しています"}.get(state, "処理中です")

    def _worker_unavailable(self):
        return getattr(self._bridge, "state", "running") in ("recovering", "stopped")

    def _on_worker_interrupted(self, info):
        """The worker died. Release every waiting request; edits stay here."""
        request = info.get("request") or {}
        if (request.get("op") in ("render", "thumb")
                and request.get("generation") == self._generation):
            self._broken_pages.add(request["page"])
        self._close_stall_box()
        self._cancelled = bool(info.get("cancelled"))
        self._interrupted_text = self._release_requests(info.get("partials", ()))
        for dialog in (self._process_dialog, self._print_dialog, self._geometry_dialog):
            if dialog is not None:
                dialog.failed("処理を中止しました。" if self._cancelled else
                              "PDF処理が途中で止まりました。もう一度操作してください。")
        super()._on_worker_interrupted(info)

    def _cancellable(self):
        """A job of this window, not of an open dialog."""
        return (self._pending_open is not None or self._add_request is not None
                or self._check_request is not None or self._saving
                or self._page_exporting or self._optimizing or self._roi_exporting
                or self._sheet_exporting)

    def _cancel_job(self):
        self._bridge._poll()  # It may have finished in the meantime.
        if self._cancellable():
            self.cancel_button.hide()
            self._bridge.cancel()

    def _on_worker_stalled(self, info):
        super()._on_worker_stalled(info)
        if self._cancellable():
            self.statusBar().showMessage(
                f"時間がかかっています（{info['seconds']}秒）。右下の「中止」でやめられます。")
            return
        self._close_stall_box()
        box = QMessageBox(QMessageBox.Icon.Information, "処理に時間がかかっています",
                          "PDFの処理が終わりません。このまま待つか、中止するかを選べます。\n"
                          "中止しても、編集内容は残ります。", parent=self)
        box.addButton("待つ", QMessageBox.ButtonRole.RejectRole)
        stop = box.addButton("中止する", QMessageBox.ButtonRole.DestructiveRole)
        box.setWindowModality(Qt.WindowModality.ApplicationModal)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        def chosen(button):
            self._stall_box = None
            if button is stop:
                self._bridge.cancel(stalled=True)
        box.buttonClicked.connect(chosen)
        self._stall_box = (info["id"], box)
        box.show()

    def _close_stall_box(self):
        if self._stall_box is not None:
            (_, box), self._stall_box = self._stall_box, None
            box.close()

    def _release_requests(self, partials=()):
        text = ""
        self._files_left = False
        if self._pending_open is not None:
            text = f"{Path(self._pending_open['path']).name} は開けませんでした。"
        elif self._add_request is not None:
            text = "PDFや白紙の追加は行われませんでした。"
        elif self._check_request is not None:
            text = "ページを調べ終わりませんでした。もう一度実行してください。"
        elif self._saving or self._page_exporting:
            text = self._interrupted_output(partials)
        elif self._roi_exporting:
            text = FILES_LEFT
            self._files_left = True
        elif self._optimizing or self._sheet_exporting:
            text = "書き出しは完了していません。もう一度実行してください。"
        self._pending_open = self._add_request = self._check_request = self._output_job = None
        self._save_request = self._page_export_request = self._page_export_operation = None
        self._optimize_request = self._sheet_request = self._roi_request = None
        self._roi_sources_pending = []
        self._saving = self._roi_exporting = self._sheet_exporting = False
        self._page_exporting = self._optimizing = self._single_page_export = False
        return text

    def _interrupted_output(self, partials):
        options = self._output_job[1] if self._output_job else {}
        if "destination" not in options:
            self._files_left = True
            return FILES_LEFT
        target = Path(options["destination"])
        self._files_left = target.exists()
        if self._files_left and partials:
            # A drive without renaming was being filled by copying.
            return (f"保存は完了していません。{target.name} は途中までの内容です。"
                    "削除してから、もう一度保存してください。")
        if self._files_left:
            return (f"保存の終わりで処理が止まりました。{target.name} はできています。"
                    "開いて内容を確かめてください。")
        return "保存は完了していません。編集内容は残っています。もう一度保存してください。"

    def _on_worker_restored(self):
        super()._on_worker_restored()
        text, self._interrupted_text = self._interrupted_text, ""
        cancelled, self._cancelled = self._cancelled, False
        if cancelled:
            self.statusBar().showMessage("処理を中止しました。"
                                         + ("編集内容は残っています。" if self._session else ""))
            if self._files_left:
                QMessageBox.information(self, "処理を中止しました", text)
        elif text:
            QMessageBox.warning(self, "PDF処理を再開しました", text)
        elif self._session is not None:
            self.statusBar().showMessage("PDF処理を再開しました。編集内容は残っています。")

    def _on_worker_failed(self, message):
        self._release_requests()
        for dialog in (self._process_dialog, self._print_dialog, self._geometry_dialog):
            if dialog is not None:
                dialog.failed(message)
        text, self._interrupted_text = self._interrupted_text, ""
        super()._on_worker_failed(f"{message}\n{text}" if text else message)

    def _job_running(self):
        return (self._smart_align_dialog is not None or self._process_dialog is not None or self._print_dialog is not None or self._geometry_dialog is not None or self._add_request is not None or self._check_request is not None or self._saving or self._roi_exporting
                or self._sheet_exporting or self._page_exporting
                or self._optimizing)

    def _page_output_busy(self):
        return (self._job_running() or self._pending_open is not None
                or self._worker_unavailable())

    def _confirm_loss(self, lost):
        names = [text.format(lost[key]) for key, text in LOSS_NAMES if lost.get(key)]
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("保存前の確認")
        box.setText("このまま保存すると、次のものがなくなります。\n\n・" + "\n・".join(names)
                    + "\n\n元のPDFは変わりません。")
        save = box.addButton("保存する", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("やめる", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is save

    def _resend_after_loss(self, job, lost):
        """Ask about document data that cannot be kept; nothing is saved yet."""
        operation, options, single = job
        if not self._confirm_loss(lost):
            self.statusBar().showMessage("保存をやめました。")
            return
        options = {**options, "approved": lost}
        if operation == "export":
            self._send_save(options, single)
        else:
            self._start_image_io(operation, **options)

    def _add_pdfs(self, paths=None, *, replace_current=False):
        if self._session is None or self._page_output_busy():
            return
        if paths is None:
            paths, _ = QFileDialog.getOpenFileNames(self, "追加するPDFを選択", "", "PDF (*.pdf)")
        if not paths:
            return
        paths = list(paths)
        order = "\n".join(Path(p).name for p in paths)
        if QMessageBox.question(self, "PDFを差し替え" if replace_current else "PDFを追加",
                ("現在のページ1枚を次のPDFで差し替えます。\n" if replace_current else "現在のページの直後に次の順で挿入します。\n") + order,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._add_at = self._current_page + (0 if replace_current else 1)
        self._add_replace = replace_current
        rid = self._bridge.send("add_sources", generation=self._generation,
                                paths=paths, remaining=10000-len(self._session.pages)+int(replace_current))
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._add_request = rid
        self._update_controls()
        self.statusBar().showMessage("追加するPDFを読み込み中…")

    def _add_blank(self):
        if self._session is None or self._page_output_busy():
            return
        width, height = self._sizes[self._current_page]
        self._add_at = self._current_page + 1
        self._add_replace = False
        rid = self._bridge.send("add_blank", generation=self._generation,
                                width=width, height=height,
                                remaining=10000-len(self._session.pages))
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._add_request = rid
        self._update_controls()

    def _find_pages(self):
        """Look for blank, turned and repeated pages; the person decides."""
        if self._session is None or self._page_output_busy():
            return
        rid = self._bridge.send("page_check", generation=self._generation,
                                pages=self._session.snapshot(),
                                turnable=[p.geometry_json is None for p in self._session.pages])
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._check_request = rid
        self._update_controls()
        self.statusBar().showMessage("整理するページを探しています…")

    def _show_page_check(self, response):
        if response.get("status") != "ok":
            self.statusBar().clearMessage()
            QMessageBox.warning(self, "ページを調べられませんでした", response.get("message", "原因不明"))
            return
        found = response["found"]
        if not found:
            self.statusBar().showMessage("整理の候補は見つかりませんでした。")
            return
        from .page_check_dialog import PageCheckDialog
        self.statusBar().showMessage(f"整理の候補が{len(found)}ページあります。")
        dialog = PageCheckDialog(found, len(self._session.pages), self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.applied is None:
                self.statusBar().showMessage("ページは変えていません。")
                return
            turns, deleted = dialog.applied
            current = self._session.pages[self._current_page].instance_id
            self._session.tidy(turns, deleted)
            row = next((i for i, p in enumerate(self._session.pages)
                        if p.instance_id == current), self._current_page)
            self._refresh_pages(row)
            self.statusBar().showMessage(
                f"削除{len(deleted)}ページ、回転{len(turns)}ページ。「元に戻す」で戻せます。")
        finally:
            dialog.deleteLater()

    def _has_geometry(self):
        return bool(self._session and any(p.geometry_json is not None for p in self._session.pages))

    def _selected_geometries(self):
        configs=self._session.geometry_snapshot()
        return [configs[i] for i in self._selected_rows()]

    def _complex_pages(self):
        if self._session is None:
            return False
        indices = [p.source_index for p in self._session.pages]
        return self._has_geometry() or len(indices) != len(set(indices)) or any(
            self._source_labels[i][0] != 0 for i in indices if i < len(self._source_labels))

    def _page_title(self, page):
        i = page.source_index
        if i < len(self._source_labels):
            source, number, name = self._source_labels[i]
            if source:
                return f"{name} · {number + 1}"
        return f"元{i+1}"

    def _open_print(self, rows=None):
        if self._session is None or self._page_output_busy() or not self._pdf_path:
            return
        from .print_dialog import PrintDialog
        dialog = PrintDialog(self, initial_rows=rows)
        self._print_dialog = dialog
        self._update_controls()
        try:
            dialog.exec()
        finally:
            self._print_dialog = None
            dialog.deleteLater()
            self._update_controls()

    def _open_smart_align(self, *, position_only=False, wizard=False):
        if self._page_output_busy():
            return
        try:
            from .smart_align_dialog import SmartAlignDialog, SortWizardDialog, current_source
            import cv2
            import numpy
        except ImportError:
            QMessageBox.information(self,"答案自動整列","この構成には答案自動整列の依存部品がありません。対応するPDF Works版を使用してください。")
            return
        try:
            source=current_source(self)
        except ValueError as exc:
            QMessageBox.information(self,"答案自動整列",str(exc))
            return
        dialog=(SortWizardDialog if wizard else SmartAlignDialog)(self,[source] if source else [])
        if position_only:
            dialog.trial.sort_mode.setCurrentIndex(1)
            dialog.trial.correction.setCurrentIndex(1)
        self._smart_align_dialog=dialog
        self._update_controls()
        output=None
        try:
            if dialog.exec()==QDialog.DialogCode.Accepted:
                output=dialog.output_path
        finally:
            self._smart_align_dialog=None
            dialog.deleteLater()
            self._update_controls()
        if output:
            self.open_pdf(output)

    def _open_processing(self,kind):
        if self._session is None or self._page_output_busy() or not self._pdf_path:
            return
        from .process_dialog import ProcessDialog
        dialog=ProcessDialog(self,kind)
        self._process_dialog=dialog
        self._update_controls()
        try:
            if dialog.exec()!=QDialog.DialogCode.Accepted or dialog.applied is None:
                return
            src=Path(self._pdf_path)
            suggestion=src.with_name(src.stem+("_enhanced.pdf" if kind=="quality" else "_stamped.pdf"))
            name,_=QFileDialog.getSaveFileName(self,"加工PDFの保存先",str(suggestion),"PDF (*.pdf)")
            if not name:
                return
            target=Path(name)
            if target.suffix.lower()!=".pdf":
                target=target.with_suffix(".pdf")
            if target.exists() or target.is_symlink() or target.resolve()==src.resolve():
                QMessageBox.warning(self,"保存先を確認","元PDFや既存ファイルには上書きできません。")
                return
            self._start_image_io("process_export",destination=str(target),**dialog.applied)
        finally:
            self._process_dialog=None
            dialog.deleteLater()
            self._update_controls()

    def _open_output(self):
        if self._session is None or self._page_output_busy() or not self._pdf_path:
            return
        from .output_dialog import OutputDialog
        from ..core.page_partition import safe_output_prefix
        dialog=OutputDialog(len(self._session.pages),self._selected_rows(),self)
        if dialog.exec()!=QDialog.DialogCode.Accepted:
            return
        options=dialog.configuration()
        rows=options.pop("rows")
        fmt=options.pop("fmt")
        if fmt=="print":
            self._open_print(rows)
            return
        snapshot=self._session.snapshot()
        fine=self._session.fine_snapshot()
        geometries=self._session.geometry_snapshot()
        common=dict(pages=[snapshot[i] for i in rows],fine_angles=[fine[i] for i in rows],
                    geometries=[geometries[i] for i in rows])
        source=Path(self._pdf_path)
        if fmt=="pdf":
            proposal=source.with_name(source.stem+"_output.pdf")
            name,_=QFileDialog.getSaveFileName(self,"PDFの保存先",str(proposal),"PDF (*.pdf)")
            if not name:
                return
            target=Path(name)
            if target.suffix.lower()!=".pdf":
                target=target.with_suffix(".pdf")
            if target.exists() or target.is_symlink() or target.resolve()==source.resolve():
                QMessageBox.warning(self,"保存先を確認","元PDFや既存ファイルには上書きできません。")
                return
            whole=rows==list(range(len(self._session.pages)))
            self._start_image_io("output_pdf",destination=str(target),token=uuid4().hex,
                                 purpose="document" if whole else "extract",**common)
            return
        folder=QFileDialog.getExistingDirectory(self,"書き出し先フォルダ")
        if not folder:
            return
        prefix=safe_output_prefix(source.stem)
        if fmt=="split":
            self._start_image_io("output_split",destination_dir=folder,prefix=prefix,**common)
        else:
            self._start_image_io("export_images",directory=folder,prefix=prefix,fmt=fmt,
                rows=[i+1 for i in rows],**common,**options)

    def _export_images(self):
        if self._session is None or self._page_output_busy() or not self._pdf_path:
            return
        from .image_io_dialog import ImageExportDialog
        from ..core.page_partition import safe_output_prefix
        dialog=ImageExportDialog(len(self._session.pages),self._selected_rows(),self)
        if dialog.exec()!=QDialog.DialogCode.Accepted:
            return
        options=dialog.configuration()
        rows=options.pop("rows")
        folder=QFileDialog.getExistingDirectory(self,"画像の保存先フォルダ")
        if not folder:
            return
        snapshot=self._session.snapshot()
        fine=self._session.fine_snapshot()
        geometries=self._session.geometry_snapshot()
        self._start_image_io("export_images",directory=folder,prefix=safe_output_prefix(Path(self._pdf_path).stem),
            rows=[i+1 for i in rows],pages=[snapshot[i] for i in rows],
            fine_angles=[fine[i] for i in rows],geometries=[geometries[i] for i in rows],**options)

    def _images_to_pdf(self):
        if self._page_output_busy():
            return
        from .image_io_dialog import ImageImportDialog
        dialog=ImageImportDialog(self)
        if dialog.exec()!=QDialog.DialogCode.Accepted:
            return
        options=dialog.configuration()
        if not options["paths"]:
            return
        suggestion=Path(options["paths"][0]).with_name("images.pdf")
        target,_=QFileDialog.getSaveFileName(self,"画像PDFを保存",str(suggestion),"PDF (*.pdf)")
        if not target:
            return
        path=Path(target)
        if path.suffix.lower()!=".pdf": path=path.with_suffix(".pdf")
        self._start_image_io("images_to_pdf",destination=str(path),**options)

    def _start_image_io(self,op,**options):
        rid=self._bridge.send(op,generation=self._generation,**options)
        if rid is None:
            QMessageBox.warning(self,"処理中","PDFワーカーが混雑しています。")
            return
        self._output_job=(op,options,False)
        self._page_exporting=True
        self._page_export_request=rid
        self._page_export_operation=op
        self._update_controls()
        self.statusBar().showMessage("書き出し中…")

    def _tilted_output(self):
        """Selected pages for the exporter that applies tilt, or None if level."""
        rows = self._selected_rows()
        fine = self._session.fine_snapshot()
        if not any(fine[i] for i in rows):
            return None
        return dict(pages=self._selected_specs(), fine_angles=[fine[i] for i in rows],
                    geometries=self._selected_geometries())

    def _extract_selected(self):
        if self._session is None or not self._pdf_path or self._page_output_busy():
            return
        pages = self._selected_specs()
        if not pages:
            return
        source = Path(self._pdf_path)
        suggestion = source.with_name(source.stem + "_selected.pdf")
        name, _ = QFileDialog.getSaveFileName(
            self, "選択ページを抽出", str(suggestion), "PDF (*.pdf)",
        )
        if not name:
            return
        target = Path(name)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        if target.exists() or target.is_symlink() or target.resolve() == source.resolve():
            QMessageBox.warning(
                self, "保存先を確認",
                "元PDFや既存ファイルには上書きできません。",
            )
            return
        tilted = self._tilted_output()
        if tilted:
            self._start_image_io("output_pdf", destination=str(target), token=uuid4().hex,
                                 purpose="extract", **tilted)
            return
        rid = self._bridge.send(
            "extract_selected", generation=self._generation,
            destination=str(target), pages=pages, geometries=self._selected_geometries(),
        )
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._page_exporting = True
        self._page_export_operation = "extract_selected"
        self._page_export_request = rid
        self._update_controls()
        self.statusBar().showMessage(f"{len(pages)}ページを抽出中…")

    def _split_selected(self):
        if self._session is None or not self._pdf_path or self._page_output_busy():
            return
        pages = self._selected_specs()
        if not pages:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "分割PDFの保存先フォルダ",
        )
        if not folder:
            return
        answer = QMessageBox.question(
            self, "PDFを分割",
            f"選択中の{len(pages)}ページを、各1ページの別PDFに保存しますか？"
            "（元PDFは変更されません）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        prefix = Path(self._pdf_path).stem[:48].strip(" .") + "_page"
        tilted = self._tilted_output()
        if tilted:
            self._start_image_io("output_split", destination_dir=folder, prefix=prefix, **tilted)
            return
        rid = self._bridge.send(
            "split_selected", generation=self._generation,
            destination_dir=folder, pages=pages, prefix=prefix,
            geometries=self._selected_geometries(),
        )
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._page_exporting = True
        self._page_export_operation = "split_selected"
        self._page_export_request = rid
        self._update_controls()
        self.statusBar().showMessage(f"{len(pages)}ページを分割中…")

    def _split_groups(self):
        if (self._session is None or not self._pdf_path or
                self._page_output_busy() or len(self._session.pages) < 2 or any(self._session.fine_snapshot())):
            return
        snapshot = self._session.snapshot()
        dialog = SplitGroupsDialog([(i, 0) for i in range(len(snapshot))], self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        config = dialog.configuration
        if not config:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "分割PDFの保存先フォルダ"
        )
        if not folder:
            return
        from ..core.page_partition import safe_output_prefix
        prefix = safe_output_prefix(Path(self._pdf_path).stem)
        rid = self._bridge.send(
            "split_groups", generation=self._generation,
            destination_dir=folder, pages=snapshot, prefix=prefix,
            geometries=self._session.geometry_snapshot(), **config,
        )
        if rid is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._page_exporting = True
        self._page_export_operation = "split_groups"
        self._page_export_request = rid
        self._update_controls()
        self.statusBar().showMessage("指定条件でPDFを分割中…")

    def _setup_keyboard_shortcuts(self):
        self._shortcuts = []
        for sequence, parent, slot, context in (
            ("Ctrl+Shift+A", self.page_list, self.page_list.clearSelection,
             Qt.ShortcutContext.WidgetWithChildrenShortcut),
            ("Delete", self.page_list, lambda: self._edit(("delete",)),
             Qt.ShortcutContext.WidgetWithChildrenShortcut),
        ):
            shortcut = QShortcut(QKeySequence(sequence), parent)
            shortcut.setContext(context)
            shortcut.activated.connect(slot)
            self._shortcuts.append(shortcut)

    def _selected_rows(self):
        return sorted(self.page_list.row(item)
                      for item in self.page_list.selectedItems())

    def _on_page_current_changed(self, index):
        if index < 0:
            return
        self._list_navigation = True
        try:
            self._select_page(index)
        finally:
            self._list_navigation = False

    def _on_page_selection_changed(self):
        self._update_controls()

    def _select_page(self, index):
        if not 0 <= index < len(self._sizes):
            return
        if not self._list_navigation:
            # Explicit page navigation selects one page; Ctrl/Shift selection
            # from the list keeps the other selected pages intact.
            self.page_list.blockSignals(True)
            self.page_list.setCurrentRow(
                index, QItemSelectionModel.SelectionFlag.ClearAndSelect,
            )
            self.page_list.blockSignals(False)
        self._current_page = index
        width, height = self._sizes[index]
        self.viewer.set_page(width, height)
        self.page_label.setText(f"{index+1} / {len(self._sizes)}")
        self._update_controls()
        self.viewer.set_fine_rotation(
            self._session.pages[index].fine_tenths / 10.0
            if self._session and self._session.pages[index].geometry_json is None else 0.0
        )
        self._sync_fine_controls()
        self._schedule_thumbnails()

    def _setup_roi_tools(self):
        roi_tools = QHBoxLayout()
        roi_tools.setSpacing(8)
        self.roi_toggle = QPushButton("範囲を選択")
        self.roi_toggle.setCheckable(True)
        self.roi_toggle.setToolTip("選択中はPDFをドラッグして範囲を指定します")
        self.roi_toggle.toggled.connect(self.viewer.enable_roi_selection)
        self.roi_clear = QPushButton("範囲解除")
        self.roi_clear.clicked.connect(self.viewer.clear_roi)
        self.roi_export = QPushButton("PNG出力")
        self.roi_export.setObjectName("primary")
        self.roi_export.setToolTip("同じ相対位置を現在の全ページからPNG出力")
        self.roi_export.clicked.connect(self._export_roi)
        self.gallery_button = QPushButton("一覧表示")
        self.gallery_button.setToolTip("前回書き出した切り出し画像を一覧で開きます")
        self.gallery_button.clicked.connect(self._show_roi_gallery)
        for button in (self.roi_toggle, self.roi_clear, self.roi_export,
                       self.gallery_button):
            button.setMinimumWidth(button.sizeHint().width() + 14)
            roi_tools.addWidget(button)
        self.roi_info = QLabel("範囲未指定")
        self.roi_info.setWordWrap(False)
        self.roi_info.setStyleSheet("color: #726A95;")
        roi_tools.addWidget(self.roi_info)
        roi_tools.addStretch(1)
        self._roi_row = roi_tools
        self.centralWidget().layout().insertLayout(3, roi_tools)
        self.viewer.roi_changed.connect(self._on_roi_changed)

    def _on_roi_changed(self, normalized):
        if not hasattr(self, "roi_info"):
            return
        if len(normalized) == 4:
            left, top, right, bottom = normalized
            self.roi_info.setText(
                f"指定範囲 {100*(right-left):.1f}% × {100*(bottom-top):.1f}%"
            )
        else:
            self.roi_info.setText("範囲未指定")
        self._update_controls()

    def _export_roi(self):
        if (self._session is None or not self._pdf_path
                or self._saving or self._roi_exporting or self._sheet_exporting
                or self._page_exporting):
            return
        if self._complex_pages():
            return  # source-index gallery navigation is ambiguous after duplication
        roi = self.viewer.roi
        if roi is None:
            QMessageBox.information(self, "切り出し", "先にPDF上で範囲を指定してください。")
            return
        folder = QFileDialog.getExistingDirectory(self, "PNGの出力先フォルダ")
        if not folder:
            return
        rid = self._bridge.send(
            "roi_export", generation=self._generation, destination_dir=folder,
            roi=roi, pages=self._session.snapshot(), dpi=200,
        )
        if rid is None:
            QMessageBox.warning(self, "出力できません", "処理が混雑しています。少し待ってください。")
            return
        self._roi_request = rid
        self._roi_sources_pending = [p.source_index for p in self._session.pages]
        self._roi_exporting = True
        self._update_controls()
        self.statusBar().showMessage("PNGを出力中…")

    def _sheet_entries(self):
        ids = [uid for uid in self._gallery_order
               if uid not in self._gallery_excluded]
        return ([self._gallery_files[uid] for uid in ids],
                [self._gallery_sources[uid] for uid in ids])

    def _on_gallery_layout_changed(self, order, excluded):
        self._gallery_order = list(order)
        self._gallery_excluded = set(excluded)

    def _export_sheet(self):
        if (not self._gallery_files or not self._gallery_sources
                or self._saving or self._roi_exporting or self._sheet_exporting
                or self._page_exporting):
            return
        images, sources = self._sheet_entries()
        if not images:
            QMessageBox.information(
                self, "一覧PDF", "少なくとも1件を復元してください。"
            )
            return
        src = Path(self._pdf_path) if self._pdf_path else None
        suggested = str(src.with_name(src.stem + "_roi_sheet.pdf")) if src else "roi_sheet.pdf"
        name, _ = QFileDialog.getSaveFileName(
            self, "A4一覧PDFの保存", suggested, "PDF (*.pdf)"
        )
        if not name:
            return
        destination = Path(name)
        if destination.suffix.lower() != ".pdf":
            destination = destination.with_suffix(".pdf")
        if destination.exists() or destination.is_symlink() or (
            src is not None and destination.resolve() == src.resolve()
        ):
            QMessageBox.warning(
                self, "保存先を確認", "元PDFや既存ファイルには上書きできません。"
            )
            return
        request = self._bridge.send(
            "roi_sheet_export", generation=self._generation,
            destination=str(destination),
            files=images, sources=sources,
        )
        if request is None:
            QMessageBox.warning(self, "処理中", "PDFワーカーが混雑しています。")
            return
        self._sheet_request = request
        self._sheet_exporting = True
        self._update_controls()
        self.statusBar().showMessage("A4一覧PDFを作成中…")

    def _show_roi_gallery(self):
        if not self._gallery_files or len(self._gallery_files) != len(self._gallery_sources):
            return
        if self._gallery is not None:
            self._gallery.show()
            self._gallery.raise_()
            self._gallery.activateWindow()
            return
        gallery = CropGallery(
            self._gallery_files, self._gallery_sources, self,
            order=self._gallery_order, excluded=self._gallery_excluded,
        )
        self._gallery = gallery
        self._gallery_serial += 1
        serial = self._gallery_serial
        gallery.source_requested.connect(self._jump_to_source)
        gallery.pdf_requested.connect(self._export_sheet)
        gallery.layout_changed.connect(self._on_gallery_layout_changed)
        gallery.destroyed.connect(
            lambda *_: self._gallery_closed(serial)
        )
        gallery.show()

    def _gallery_closed(self, serial):
        if serial == self._gallery_serial:
            self._gallery = None

    def _jump_to_source(self, source_index):
        if self._session is None:
            return
        for index, page in enumerate(self._session.pages):
            if page.source_index == source_index:
                self._select_page(index)
                self.showNormal()
                self.raise_()
                self.activateWindow()
                return
        self.statusBar().showMessage("対象ページは現在の編集結果から削除されています。")

    def _dirty(self):
        if self._session is None:
            return False
        if self._session.snapshot() != self._saved_snapshot:
            return True
        baseline = self._saved_fine or [0] * len(self._session.pages)
        return (self._session.fine_snapshot() != baseline or
                self._session.geometry_snapshot() != (self._saved_geometry or [None]*len(self._session.pages)))

    def open_pdf(self, path):
        if self._page_output_busy():
            QMessageBox.information(self, "処理中", "書き出しが終わるまでお待ちください。")
            return
        if self._dirty() and QMessageBox.question(
            self, "未保存の編集", "編集中の変更を破棄して別のPDFを開きますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        super().open_pdf(path)

    def _switch_document(self, path, generation):
        self._session = None
        self._source_labels = []
        self._clipboard = ()
        self._source_sizes = []
        self._broken_pages = set()
        self._form_sources = set()
        self._saved_snapshot = None
        self._saved_fine = None
        self._saved_geometry = None
        self._gallery_files = []
        self._gallery_sources = []
        self._gallery_order = []
        self._gallery_excluded = set()
        if self._gallery is not None:
            self._gallery.close()
        self._edit_epoch += 1
        super()._switch_document(path, generation)
        self.filename.setToolTip(str(path))
        self.roi_toggle.setChecked(False)

    def _on_worker_reply(self, response):
        if self._stall_box is not None and self._stall_box[0] == response.get("id"):
            self._close_stall_box()
        if response.get("op") == "open" and not self._finish_open(response):
            return
        if response.get("generation") != self._generation:
            return
        op = response.get("op")
        if op=="process_preview":
            if self._process_dialog is not None:
                self._process_dialog.reply(response)
            return
        if op in ("print_inspect", "print_render"):
            if self._print_dialog is not None:
                self._print_dialog.reply(response)
            return
        if op in ("geometry_preview", "geometry_source", "geometry_export", "geometry_validate"):
            if self._geometry_dialog is not None:
                self._geometry_dialog.reply(response)
            return
        if op in ("add_sources", "add_blank"):
            if response.get("id") != self._add_request:
                return
            self._add_request = None
            if response.get("status") == "ok":
                start = len(self._source_sizes)
                sizes = response["sizes"]
                self._source_sizes.extend(tuple(x) for x in sizes)
                self._source_labels.extend(tuple(x) for x in response["labels"])
                insert = self._session.replace_source if self._add_replace else self._session.insert_sources
                ids = insert(self._add_at, range(start, start + len(sizes)))
                self._refresh_pages(self._add_at, ids)
                self.statusBar().showMessage(f"{len(sizes)}ページを追加しました")
            else:
                QMessageBox.warning(self, "PDFを追加できません", response.get("message", "原因不明"))
            self._update_controls()
            return
        if op == "page_check":
            if response.get("id") == self._check_request:
                self._check_request = None
                self._update_controls()
                self._show_page_check(response)
            return
        if op == "optimize_lossless":
            if response.get("id") != self._optimize_request:
                return
            self._optimize_request = None
            self._optimizing = False
            if response.get("status") == "ok":
                previous = response["before_bytes"]
                current = response["after_bytes"]
                diff = current - previous
                if diff < 0:
                    ratio = 100.0 * (-diff) / max(previous, 1)
                    change = f"{ratio:.1f}%削減"
                elif diff > 0:
                    change = "容量増加（品質維持を優先）"
                else:
                    change = "容量は変化なし"
                self.statusBar().showMessage(
                    f"保存済み：{format_file_size(previous)} → "
                    f"{format_file_size(current)}（{change}）"
                )
            else:
                QMessageBox.warning(
                    self, "容量を最適化できませんでした",
                    response.get("message", "原因不明のエラー"),
                )
            self._update_controls()
            return
        if op in ("extract_selected", "split_selected", "split_groups", "export_images", "images_to_pdf", "output_pdf", "output_split", "process_export"):
            if (response.get("id") != self._page_export_request
                    or op != self._page_export_operation):
                return
            self._page_exporting = False
            self._page_export_request = None
            self._page_export_operation = None
            job, self._output_job = self._output_job, None
            if response.get("status") == "confirm":
                self._update_controls()
                self._resend_after_loss(job, response["lost"])
                return
            if response.get("status") == "ok":
                done = response.get("count", 0)
                result = {"process_export":"加工済みPDFを保存しました", "output_pdf":"PDFを保存しました", "output_split":"分割PDFを保存しました",
                          "extract_selected":"抽出PDFを保存しました",
                          "export_images":"画像を保存しました",
                          "images_to_pdf":"画像からPDFを保存しました"}.get(op,"分割PDFを保存しました")
                self.statusBar().showMessage(f"{result}（{done}件）。")
            else:
                QMessageBox.warning(
                    self, "PDFを書き出せませんでした",
                    response.get("message", "原因不明のエラー"),
                )
            self._update_controls()
            return
        if op == "roi_sheet_export":
            if response.get("id") != self._sheet_request:
                return
            self._sheet_request = None
            self._sheet_exporting = False
            if response.get("status") == "ok":
                self.statusBar().showMessage(
                    f"A4一覧PDFを保存しました（{response['count']}ページ）。"
                )
            else:
                QMessageBox.warning(
                    self, "一覧PDFを保存できませんでした",
                    response.get("message", "原因不明のエラー"),
                )
            self._update_controls()
            return
        if op == "roi_export":
            if response.get("id") != self._roi_request:
                return
            self._roi_request = None
            self._roi_exporting = False
            if response.get("status") == "ok":
                files = response.get("files", [])
                if len(files) == len(self._roi_sources_pending):
                    if self._gallery is not None:
                        self._gallery.close()
                        self._gallery = None
                    self._gallery_files = list(files)
                    self._gallery_sources = list(self._roi_sources_pending)
                    self._gallery_order = list(range(len(files)))
                    self._gallery_excluded = set()
                self.statusBar().showMessage(
                    f"{response['count']}ページ分のPNGを出力しました。"
                )
            else:
                QMessageBox.warning(
                    self, "PNGを出力できませんでした",
                    response.get("message", "原因不明のエラー"),
                )
            self._roi_sources_pending = []
            self._update_controls()
            if response.get("status") == "ok" and self._gallery_files:
                self._show_roi_gallery()
            return
        if op == "export":
            if response.get("id") != self._save_request:
                return
            self._saving = False
            self._save_request = None
            single = self._single_page_export
            self._single_page_export = False
            job, self._output_job = self._output_job, None
            if response.get("status") == "confirm":
                self._update_controls()
                self._resend_after_loss(job, response["lost"])
                return
            if response.get("status") == "ok":
                # Exporting one page must not mark the entire session saved.
                if not single:
                    self._saved_snapshot = self._session.snapshot() if self._session else None
                    if self._session: self._session.end_tilting()
                    self._saved_fine = self._session.fine_snapshot() if self._session else None
                    self._saved_geometry = self._session.geometry_snapshot() if self._session else None
                self.statusBar().showMessage(
                    "別名保存しました: " + response["destination"]
                    + ("（読み上げ用の構造情報は引き継いでいません）"
                       if response.get("notice", {}).get("tags") else ""))
            else:
                QMessageBox.warning(self, "保存できませんでした", response.get("message", "原因不明"))
            self._update_controls()
            return
        if op == "open" and response.get("status") == "ok":
            self._source_sizes = [tuple(x) for x in response["sizes"]]
            self._source_labels = [(0, i, "") for i in range(len(self._source_sizes))]
            self._form_sources = set(response.get("form_pages", ()))
            self._session = EditSession(len(self._source_sizes))
            self._saved_snapshot = self._session.snapshot()
            self._saved_fine = self._session.fine_snapshot()
            self._saved_geometry = self._session.geometry_snapshot()
        if op in ("thumb", "render"):
            if response.get("epoch") != self._edit_epoch:
                return
            response = {**response, "page": response.get("slot", response.get("page"))}
        super()._on_worker_reply(response)
        if hasattr(self, "_workspace") and self._workspace.overview:
            if op == "open":
                self._workspace._apply_grid_size()
        if op == "open":
            self._update_controls()

    def _request_visible_region(self, region, scale):
        if self._session is None or not self._sizes:
            return
        page = self._session.pages[self._current_page]
        if page.source_index in self._broken_pages:
            self.statusBar().showMessage("このページは表示できません。ほかのページの操作と保存はできます。")
            return
        rid = self._bridge.send("render", generation=self._generation,
            page=page.source_index, slot=self._current_page,
            rotation=page.rotation_delta, epoch=self._edit_epoch,
            clip=region, scale=scale, geometry=page.geometry_config(), fine=page.fine_tenths)
        if rid is not None:
            self._latest_image_req = rid

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self._workspace.toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def _send_next_thumbnail(self):
        if self._session is None or self._pending_thumbs or not self._thumb_queue:
            return
        slot = self._thumb_queue.popleft()
        page = self._session.pages[slot]
        while page.source_index in self._broken_pages:
            self._thumb_failed.add(slot)
            self.page_list.item(slot).setToolTip("このページは表示できません。ページ自体は選択できます。")
            if not self._thumb_queue:
                return
            slot = self._thumb_queue.popleft()
            page = self._session.pages[slot]
        rid = self._bridge.send("thumb", generation=self._generation,
            page=page.source_index, slot=slot,
            rotation=page.rotation_delta, epoch=self._edit_epoch,
            geometry=page.geometry_config(), fine=page.fine_tenths)
        if rid is not None:
            self._pending_thumbs.add(slot)
        else:
            self._thumb_queue.appendleft(slot)
            self._schedule_thumbnails()

    def _refresh_pages(self, selected, selected_sources=None):
        if self._session is None:
            return
        source_set = set(selected_sources or ())
        self._edit_epoch += 1
        self._latest_image_req = None
        self._thumb_ready.clear()
        self._thumb_failed.clear()
        self._thumb_visible.clear()
        self._pending_thumbs.clear()
        self._thumb_queue.clear()
        self._sizes = []
        self.page_list.blockSignals(True)
        self.page_list.clear()
        for p in self._session.pages:
            w, h = self._source_sizes[p.source_index]
            if p.rotation_delta in (90, 270):
                w, h = h, w
            if p.geometry_json is not None:
                from ..core.page_geometry import geometry
                (w,h),_,_=geometry((w,h),p.geometry_config())
            self._sizes.append((w, h))
            mark = f" ↻{p.rotation_delta}°" if p.rotation_delta else ""
            if p.fine_tenths:
                mark += f" ∠{p.fine_tenths / 10.0:+.1f}°"
            if p.geometry_json is not None:
                mark += " ◇加工"
            self.page_list.addItem(self._page_item(f"{self._page_title(p)}{mark}"))
        selected = max(0, min(selected, len(self._sizes) - 1))
        self.page_list.setCurrentRow(
            selected, QItemSelectionModel.SelectionFlag.NoUpdate
        )
        retained = 0
        if source_set:
            for index, page in enumerate(self._session.pages):
                if page.instance_id in source_set:
                    self.page_list.item(index).setSelected(True)
                    retained += 1
        if not retained:
            self.page_list.item(selected).setSelected(True)
        self.page_list.blockSignals(False)
        if hasattr(self, "_workspace") and self._workspace.overview:
            self._workspace._apply_grid_size()
        self._list_navigation = True
        try:
            self._select_page(selected)
        finally:
            self._list_navigation = False
        self._update_controls()

    def _row_of(self, page):
        return next(i for i, p in enumerate(self._session.pages) if p.instance_id == page.instance_id)

    def _repeats_form(self, added):
        counts = Counter(p.source_index for p in (*self._session.pages, *added))
        return any(counts[index] > 1 for index in self._form_sources)

    def _edit(self, action):
        if self._session is None or self._page_output_busy():
            return
        operation = action[0]
        rows = self._selected_rows()
        idx = self._current_page
        before = self._session.pages
        selected_sources = {before[row].instance_id for row in rows
                            if 0 <= row < len(before)}
        try:
            if operation == "rotate":
                if not rows:
                    return
                self._session.rotate_many(rows, action[1])
            elif operation == "fine":
                if not rows:
                    return
                self._session.set_fine_many(rows, action[1])
                # Keep arrow clicks responsive: no full list rebuild, no
                # reloading thumbnails on unaffected pages.
                self._edit_epoch += 1
                self._latest_image_req = None
                self._pending_thumbs.clear()
                self._thumb_queue.clear()
                for row in rows:
                    page = self._session.pages[row]
                    mark = f" ↻{page.rotation_delta}°" if page.rotation_delta else ""
                    if page.fine_tenths:
                        mark += f" ∠{page.fine_tenths / 10.0:+.1f}°"
                    self.page_list.item(row).setText(
                        f"{self._page_title(page)}{mark}"
                    )
                    self.page_list.item(row).setIcon(QIcon())
                    self._thumb_ready.discard(row)
                    self._thumb_failed.discard(row)
                self.viewer.set_fine_rotation(
                    self._session.pages[self._current_page].fine_tenths / 10.0
                    if self._session.pages[self._current_page].geometry_json is None else 0.0
                )
                self._schedule_thumbnails()
                self._update_controls()
                return
            elif operation == "delete":
                if not rows:
                    return
                if len(rows) >= len(before):
                    QMessageBox.information(
                        self, "削除できません",
                        "すべてのページは削除できません。1ページ以上残してください。"
                    )
                    return
                if QMessageBox.question(
                    self, "ページ削除",
                    f"選択中の{len(rows)}ページを削除しますか？（元PDFは変わりません）",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                ) != QMessageBox.StandardButton.Yes:
                    return
                self._session.delete_many(rows)
                selected_sources.clear()
                idx = min(rows[0], len(self._session.pages) - 1)
            elif operation == "move":
                if not rows:
                    return
                at = max(0, rows[0] - 1) if action[1] < 0 else min(len(before), rows[-1] + 2)
                if not self._session.move_block(rows, at):
                    return
                idx = self._row_of(before[rows[0]])
            elif operation == "move_to":
                if not rows or not self._session.move_block(rows, action[1]):
                    return
                idx = self._row_of(before[rows[0]])
            elif operation in ("copy", "cut"):
                if not rows:
                    return
                if operation == "cut" and len(rows) == len(before):
                    QMessageBox.information(self, "切り取りできません", "1ページ以上残してください。")
                    return
                self._clipboard = tuple(before[r] for r in rows)
                if operation == "copy":
                    self._update_controls()
                    return
                self._session.delete_many(rows)
                idx = min(rows[0], len(self._session.pages) - 1)
                selected_sources.clear()
            elif operation == "paste":
                if not self._clipboard:
                    return
                if self._repeats_form(self._clipboard):
                    raise ValueError("入力欄のあるページは複製できません。同じ名前の入力欄が2つになるためです。")
                idx = self._current_page + 1
                selected_sources = set(self._session.insert_specs(idx, self._clipboard))
            elif operation == "duplicate":
                if not rows:
                    return
                if self._repeats_form([before[r] for r in rows]):
                    raise ValueError("入力欄のあるページは複製できません。同じ名前の入力欄が2つになるためです。")
                selected_sources = set(self._session.duplicate_many(rows))
                idx = rows[-1] + 1
            elif operation == "reverse":
                self._session.reverse()
                idx = len(before) - idx - 1
            elif operation == "redo":
                if not self._session.redo():
                    return
                selected_sources.clear()
            elif operation == "undo":
                if not self._session.undo():
                    return
                selected_sources.clear()
            else:
                return
            self._refresh_pages(idx, selected_sources)
        except (ValueError, IndexError) as exc:
            QMessageBox.information(self, "編集できません", str(exc))

    def _update_controls(self):
        super()._update_controls()
        if not hasattr(self, "_edit_buttons"):
            return
        ready = self._session is not None and not self._page_output_busy()
        rows = self._selected_rows() if ready else []
        total = len(self._session.pages) if self._session else 0
        self.selection_label.setText(f"選択 {len(rows)}/{total} ページ")
        locked = bool(rows and any(self._session.pages[i].geometry_json is not None for i in rows))
        for key, button in self._edit_buttons.items():
            active = ready and bool(rows)
            if key in ("left","right") and locked:
                active = False
            if key == "delete":
                active = active and len(rows) < total
            if key == "up":
                active = active and rows != list(range(len(rows)))
            if key == "down":
                active = active and rows != list(range(total - len(rows), total))
            if key == "undo":
                active = ready and self._session.can_undo
            button.setEnabled(active)
            labels = {"left": "左へ90°回転", "right": "右へ90°回転", "up": "上へ移動",
                      "down": "下へ移動", "delete": "選択ページを削除", "undo": "元に戻す"}
            reason = labels.get(key, key)
            if not active:
                if self._page_output_busy():
                    reason = self._busy_text()
                elif not self._session:
                    reason = "PDFを開いてください"
                elif key == "undo":
                    reason = "元に戻せる編集がありません"
                elif not rows:
                    reason = "対象ページを選択してください"
                elif key in ("left", "right") and locked:
                    reason = "用紙加工を解除すると回転できます"
                elif key == "delete":
                    reason = "PDFには最低1ページ必要です"
                elif key in ("up", "down"):
                    reason = "すでに先頭にあります" if key == "up" else "すでに末尾にあります"
            button.setToolTip(reason)
            button.setAccessibleDescription(reason)
        self.save_button.setEnabled(ready)
        save_reason = "別名保存" if ready else (self._busy_text() if self._page_output_busy() else "PDFを開いてください")
        self.save_button.setToolTip(save_reason)
        self.save_button.setAccessibleDescription(save_reason)
        self.align_button.setEnabled(not self._page_output_busy())
        for item in (self.fine_left, self.fine_right, self.fine_spin):
            item.setEnabled(ready and bool(rows) and not locked)
            reason = ("傾き微調整（0.1度単位）" if item.isEnabled() else
                      self._busy_text() if self._page_output_busy() else
                      "PDFを開いてください" if not self._session else
                      "対象ページを選択してください" if not rows else
                      "用紙加工を解除すると傾きを変更できます")
            if item.isEnabled() and item is self.fine_left:
                reason = "反時計回りへ0.1°"
            elif item.isEnabled() and item is self.fine_right:
                reason = "時計回りへ0.1°"
            item.setToolTip(reason)
            item.setAccessibleDescription(reason)
        self._sync_fine_controls()
        has_tilt = bool(self._session and any(self._session.fine_snapshot()))
        waiting = (self._busy_text() if self._page_output_busy() else
                   "" if self._session else "PDFを開いてください")
        no_pages = "" if rows else "対象ページを選択してください"
        for button, title, reason in (
            (self.extract_button, "選択したページを新しいPDFに抽出", no_pages),
            (self.split_button, "選択したページを1ページずつ別のPDFに保存", no_pages),
            (self.groups_button, "条件を決めて複数のPDFに分割",
             "2ページ以上のPDFで使えます" if total < 2 else
             "傾きを変えたPDFは、別名保存して開き直すと分割できます" if has_tilt else ""),
            (self.optimize_button, "元PDFを品質維持で最適化",
             "" if self._pdf_path and not self._dirty() and not has_tilt and not self._complex_pages() else
             "編集したPDFは、別名保存して開き直すと最適化できます"),
        ):
            reason = waiting or reason
            button.setEnabled(not reason)
            button.setToolTip(reason or title)
            button.setAccessibleDescription(reason or title)
        self.open_button.setEnabled(not self._page_output_busy())
        if hasattr(self, "roi_toggle"):
            self.roi_toggle.setEnabled(ready and not has_tilt and not self._complex_pages())
            self.roi_toggle.setToolTip("複数原本・複製・幾何加工を含む場合は保存して開き直してください" if self._complex_pages() else "PDF上で範囲を指定")
            self.roi_clear.setEnabled(ready and self.viewer.roi is not None)
            self.roi_export.setEnabled(ready and self.viewer.roi is not None and not has_tilt and not self._complex_pages())
            self.gallery_button.setEnabled(bool(self._gallery_files))
            for button, title in ((self.roi_toggle, "PDF上で範囲を指定"),
                                  (self.roi_clear, "指定範囲を解除"),
                                  (self.roi_export, "指定範囲を書き出す"),
                                  (self.gallery_button, "書き出し画像を一覧表示")):
                reason = title
                if not button.isEnabled():
                    if button is self.gallery_button:
                        reason = "範囲の書き出し後に一覧を表示できます"
                    elif self._page_output_busy():
                        reason = self._busy_text()
                    elif not self._session:
                        reason = "PDFを開いてください"
                    elif button is not self.roi_clear and (has_tilt or self._complex_pages()):
                        reason = "別名保存して開き直すと切り出しできます"
                    else:
                        reason = "先にPDF上で範囲を指定してください"
                button.setToolTip(reason)
                button.setAccessibleDescription(reason)
        if hasattr(self, "retry_button"):
            self.retry_button.setVisible(getattr(self._bridge, "state", "running") == "stopped")
        if hasattr(self, "cancel_button"):
            if not self._cancellable():
                self._cancel_timer.stop()
                self.cancel_button.hide()
            elif self.cancel_button.isHidden() and not self._cancel_timer.isActive():
                self._cancel_timer.start()
        if hasattr(self, "_workspace"):
            self._workspace.sync()

    def _save_as(self, *, row=None):
        if (self._session is None or self._page_output_busy()
                or not self._pdf_path):
            return
        src = Path(self._pdf_path)
        if row is not None and not 0 <= row < len(self._session.pages):
            return
        suffix = "_edited" if row is None else f"_page_{row + 1:03d}"
        proposal = str(src.with_name(src.stem + suffix + ".pdf"))
        title = "別名保存" if row is None else "このページをPDFに書き出す"
        name, _ = QFileDialog.getSaveFileName(self, title, proposal, "PDF (*.pdf)")
        if not name:
            return
        target = Path(name)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        if target.resolve() == src.resolve() or target.exists():
            QMessageBox.warning(self, "保存先を確認", "元PDFや既存ファイルには上書きできません。別のファイル名を指定してください。")
            return
        pages = self._session.snapshot()
        fine = self._session.fine_snapshot()
        geometries = self._session.geometry_snapshot()
        if row is not None:
            pages, fine, geometries = [pages[row]], [fine[row]], [geometries[row]]
        self._send_save(dict(path=str(src), destination=str(target), pages=pages,
                             fine_angles=fine, geometries=geometries, token=uuid4().hex,
                             purpose="document" if row is None else "extract"), row is not None)

    def _send_save(self, options, single):
        rid = self._bridge.send("export", generation=self._generation, **options)
        if rid is None:
            QMessageBox.warning(self, "保存できません", "PDF処理が混雑しています。少し待って再試行してください。")
            return
        self._output_job = ("export", options, single)
        self._saving = True
        self._single_page_export = single
        self._save_request = rid
        self._update_controls()
        self.statusBar().showMessage("別名PDFを保存しています…")

    def closeEvent(self, event):
        if self._job_running():
            if not self._cancellable():
                QMessageBox.information(self, "処理中", "書き出し終了後に閉じてください。")
                event.ignore()
                return
            if QMessageBox.question(
                self, "処理中", "まだ処理が終わっていません。中止して閉じますか？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._bridge.cancel()
        if self._dirty() and QMessageBox.question(
            self, "未保存の編集", "編集した内容が保存されていません。終了しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            event.ignore()
            return
        super().closeEvent(event)
