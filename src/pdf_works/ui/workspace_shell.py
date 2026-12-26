"""R1A workspace shell: menu actions, compact toolbar and shared overview.

The existing buttons remain command endpoints until the multi-source session
migration. All menu and toolbar actions reuse those endpoints and their guards.
No PDF parsing, page copies or new edit model is introduced here.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QGridLayout, QLabel, QListView, QMenu,
    QScrollArea, QToolBar, QToolButton, QVBoxLayout, QHBoxLayout, QSizePolicy, QPushButton, QWidget, QMessageBox,
)
from .workspace_icons import icon
from .update_dialog import check_update
from .about_dialog import AboutDialog, LicenseDialog


NARROW = 850  # below this, pages, paper and panel do not fit side by side


class WorkspaceShell(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.actions = {}
        self._bindings = {}
        self.overview = False
        self.inspector_wanted = True
        self._inspector_folded = False
        self._narrow = False
        self._pictures_only = False
        self._words_width = 0
        self.pages_wanted = True
        self.grid_size = "medium"
        self._split_sizes = None
        self._restore_maximized = False
        self._build_menus()
        self._build_toolbar()
        self._build_inspector()
        self._build_welcome()
        for owner in (self.window.menuBar(), self.toolbar):
            for popup in owner.findChildren(QMenu):
                popup.setToolTipsVisible(True)  # says why an entry is unavailable
        self._page_viewport = self.window.page_list.viewport()
        self._page_viewport.installEventFilter(self)
        self.window.installEventFilter(self)
        self.sync()

    def _action(self, key, label, callback, *, glyph=None, shortcut=None, checkable=False):
        action = QAction(icon(glyph), label, self.window) if glyph else QAction(label, self.window)
        action.setObjectName("workspace_" + key)
        action.setCheckable(checkable)
        action.triggered.connect(callback)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.actions[key] = action
        return action

    def _bind(self, key, label, button, glyph=None, shortcut=None):
        def invoke(checked=False):
            if not button.isEnabled():
                return
            if key == "crop" and self.overview:
                self.set_overview(False)
            button.click()
        action = self._action(key, label, invoke,
                              glyph=glyph, shortcut=shortcut,
                              checkable=button.isCheckable())
        self._bindings[key] = button
        if button.isCheckable():
            button.toggled.connect(action.setChecked)
        return action

    def _build_menus(self):
        w = self.window
        menu = w.menuBar()
        file = menu.addMenu("ファイル")
        file.addAction(self._bind("open", "開く…", w.open_button, "open", "Ctrl+O"))
        file.addAction(self._bind("save", "別名保存…", w.save_button, "save", "Ctrl+Shift+S"))
        file.addAction(self._action("add", "PDFを追加（結合）…", lambda *_: w._add_pdfs(), glyph="add"))
        file.addAction(self._action("image_import","画像からPDFを作成…",lambda *_: w._images_to_pdf()))
        file.addAction(self._action("print", "印刷・プレビュー…", lambda *_: w._open_print(), shortcut="Ctrl+P"))
        self.actions["save"].setShortcuts([QKeySequence("Ctrl+S"), QKeySequence("Ctrl+Shift+S")])
        edit = menu.addMenu("編集")
        edit.addAction(self._bind("undo", "元に戻す", w._edit_buttons["undo"], "undo", "Ctrl+Z"))
        edit.addAction(self._action("redo", "やり直す", lambda *_: w._edit(("redo",)), glyph="redo", shortcut="Ctrl+Y"))
        self.actions["redo"].setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        for key, label, shortcut in (("duplicate", "選択ページを複製", "Ctrl+D"), ("copy", "ページをコピー", "Ctrl+C"), ("cut", "ページを切り取る", "Ctrl+X"), ("paste", "ページを貼り付ける", "Ctrl+V")):
            action = self._action(key, label, lambda checked=False, k=key: w._edit((k,)))
            edit.addAction(action)
            from PySide6.QtGui import QShortcut
            binding = QShortcut(QKeySequence(shortcut), w.page_list)
            binding.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            binding.activated.connect(action.trigger)
        edit.addSeparator()
        edit.addAction(self._action("select_all", "全ページ選択", lambda *_: w.page_list.selectAll()))
        edit.addAction(self._action("clear_selection", "選択解除", lambda *_: w.page_list.clearSelection()))
        view = menu.addMenu("表示")
        view.addAction(self._action("overview", "ページ一覧", self.set_overview, glyph="grid", checkable=True))
        sizes = view.addMenu("一覧の大きさ")
        self._size_group = QActionGroup(w)
        self._size_group.setExclusive(True)
        for key, title in (("small", "小"), ("medium", "中"), ("large", "大")):
            action = self._action("size_" + key, title, lambda checked, k=key: self.set_grid_size(k),
                                  checkable=True)
            self._size_group.addAction(action)
            sizes.addAction(action)
            action.setChecked(key == "medium")
        view.addSeparator()
        for key, label, slot, shortcuts in (
            ("zoom_in", "拡大", lambda *_: w.viewer.zoom_by(1.25), ("Ctrl++", "Ctrl+=", "Ctrl+Shift+;")),
            ("zoom_out", "縮小", lambda *_: w.viewer.zoom_by(0.8), ("Ctrl+-",)),
            ("zoom_fit", "ページ全体を表示", lambda *_: w.viewer.fit_page(), ("Ctrl+0",)),
            ("zoom_actual", "100%で表示", lambda *_: w.viewer.set_zoom(1.0), ("Ctrl+1",)),
        ):
            action = self._action(key, label, slot, shortcut=shortcuts[0])
            action.setShortcuts([QKeySequence(s) for s in shortcuts])
            view.addAction(action)
        view.addSeparator()
        view.addAction(self._action("pages", "ページ欄", self.set_pages_visible, checkable=True))
        view.addAction(self._action("inspector", "調整パネル", self.set_inspector, glyph="panel", checkable=True))
        view.addAction(self._action("fullscreen", "全画面", lambda *_: self.toggle_fullscreen(),
                                    shortcut="F11", checkable=True))
        page = menu.addMenu("ページ")
        page.addAction(self._action("go_to", "ページ番号へ移動…", lambda *_: w._go_to_page(), shortcut="Ctrl+G"))
        page.addSeparator()
        for key, label in (("left", "左へ90°回転"), ("right", "右へ90°回転"),
                           ("up", "上へ移動"), ("down", "下へ移動"), ("delete", "選択ページを削除")):
            page.addAction(self._bind(key, label, w._edit_buttons[key], key))
        page.addSeparator()
        page.addAction(self._action("replace", "現在のページをPDFで差し替え…", lambda *_: w._add_pdfs(replace_current=True)))
        page.addAction(self._action("blank", "同じ用紙サイズの白紙を追加", lambda *_: w._add_blank()))
        page.addAction(self._action("reverse", "全ページを逆順にする", lambda *_: w._edit(("reverse",))))
        page.addSeparator()
        page.addAction(self._action("page_check", "整理するページを探す…", lambda *_: w._find_pages()))
        process = menu.addMenu("加工")
        process.addAction(self._action("quality","スキャン画質補正…",lambda *_: w._open_processing("quality")))
        process.addAction(self._action("stamp","ページ番号・透かし…",lambda *_: w._open_processing("stamp")))
        process.addSeparator()
        process.addAction(self._action("geometry", "トリミング・用紙・配置…", lambda *_: w._open_geometry()))
        process.addAction(self._action("tilt", "傾き微調整", lambda *_: self.focus_tilt(), glyph="tilt"))
        process.addAction(self._bind("crop", "共通範囲を指定", w.roi_toggle, "crop"))
        process.addAction(self._bind("crop_clear", "範囲を解除", w.roi_clear, "crop_clear"))
        answers = menu.addMenu("答案整列")
        answers.addAction(self._action("sort_answers", "番号順に並べ替え…", lambda *_: w._open_smart_align(wizard=True), glyph="number_sort"))
        answers.addAction(self._action("smart_align", "番号認識・並び替え…", lambda *_: w._open_smart_align(), glyph="number_sort"))
        answers.addAction(self._action("smart_align_position", "答案の自動位置合わせ…", lambda *_: w._open_smart_align(position_only=True), glyph="align"))
        answers.addSeparator()
        answers.addAction(self._bind("align", "A/B 縮尺合わせ…", w.align_button, "align"))
        out = menu.addMenu("出力")
        out.addAction(self._action("output", "書き出し・印刷…", lambda *_: w._open_output(), shortcut="Ctrl+Shift+E"))
        out.addAction(self.actions["print"])
        out.addSeparator()
        out.addAction(self._action("image_export","ページをPNG・JPEGに変換…",lambda *_: w._export_images()))
        for key, label, button, glyph in (
            ("extract", "選択ページを抽出…", w.extract_button, "extract"),
            ("split", "1ページずつ分割…", w.split_button, "split"),
            ("groups", "条件で分割…", w.groups_button, "split"),
            ("png", "共通範囲をPNG出力…", w.roi_export, "save"),
            ("gallery", "切り出し画像の一覧", w.gallery_button, "grid"),
            ("compress", "容量を最適化…", w.optimize_button, "compress"),
        ):
            out.addAction(self._bind(key, label, button, glyph))
        help_menu = menu.addMenu("ヘルプ")
        help_menu.addAction(self._action("update", "更新を確認…", lambda *_: check_update(w), glyph="update"))
        help_menu.addAction(self._action("desktop_shortcut", "デスクトップにショートカットを作成…", lambda *_: self._create_desktop_shortcut(), glyph="open"))
        help_menu.addSeparator()
        help_menu.addAction(self._action("about", "PDF Worksについて", lambda *_: AboutDialog(w).exec(), glyph="info"))
        help_menu.addAction(self._action("license", "ライセンス情報", lambda *_: LicenseDialog(w).exec(), glyph="license"))

    def _create_desktop_shortcut(self):
        from ..shell_identity import create_desktop_shortcut
        from subprocess import TimeoutExpired
        try:
            result = create_desktop_shortcut()
        except (OSError, ValueError, TimeoutExpired) as exc:
            QMessageBox.warning(self.window, "ショートカット", str(exc))
            return
        QMessageBox.information(self.window, "ショートカット",
                                "デスクトップに作成しました。既存のショートカットは変更していません。"
                                if result == "created" else "デスクトップに同じ起動用ショートカットがあります。")

    def _build_toolbar(self):
        w = self.window
        bar = QToolBar("基本操作", w)
        bar.setObjectName("workspaceToolbar")
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.setIconSize(QSize(18, 18))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        bar.setStyleSheet("""
            QToolBar { spacing:4px; padding:4px; border:0; background:#FCFBF7; }
            QToolButton { padding:5px; border:1px solid transparent; border-radius:9px; }
            QToolButton:hover { background:#F0EEF4; }
            QToolButton:checked { background:#EEEAF4; border-color:#D6CDDF; }
            QToolButton:checked:hover { background:#E9E3F0; border-color:#C6BBD3; }
            QToolButton:focus { border-color:#726A95; }
            QToolButton:pressed { background:#E7E1EF; border-color:#A89ABB; }
            QToolButton:disabled { color:#99939D; background:transparent; border-color:transparent; }
        """)
        w.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        self.toolbar = bar
        for key in ("open", "add", "save", "undo", "redo"):
            bar.addAction(self.actions[key])
        bar.addSeparator()
        for key in ("left", "right", "overview"):
            bar.addAction(self.actions[key])
        answers = QToolButton(bar)
        answers.setText("答案整列")
        answers.setIcon(icon("number_sort"))
        answers.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        answers.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        answer_popup = QMenu(answers)
        for key in ("sort_answers", "smart_align", "smart_align_position", "align"):
            answer_popup.addAction(self.actions[key])
        answers.setMenu(answer_popup)
        bar.addWidget(answers)
        output = QToolButton(bar)
        output.setText("出力")
        output.setIcon(icon("extract"))
        output.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        output.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        popup = QMenu(output)
        for key in ("output", "print", "image_export", "extract", "split", "groups", "png", "gallery", "compress"):
            popup.addAction(self.actions[key])
        output.setMenu(popup)
        bar.addWidget(output)
        bar.addAction(self.actions["inspector"])
        # Kept for narrow windows, where only the pictures fit.
        self._labelled = [answers, output] + [
            bar.widgetForAction(self.actions[key]) for key in ("open", "add", "save", "redo", "inspector")]
        for button in (answers, output):
            button.setToolTip(button.text())
        for button in self._labelled:
            button.setAccessibleName(button.text())
        for key in ("undo", "left", "right", "overview"):
            button = bar.widgetForAction(self.actions[key])
            if isinstance(button, QToolButton):
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
                button.setFixedSize(34, 34)
                button.setAccessibleName(self.actions[key].text())
                button.setToolTip(self.actions[key].text())

    def _build_inspector(self):
        w = self.window
        # Extract the old rows; move the real widgets instead of duplicating
        # their callbacks or maintaining a second set of edit controls.
        root = w.centralWidget().layout()
        for row in (w._edit_row, w._fine_row, w._roi_row, w._export_actions):
            while row.count():
                item = row.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
            root.removeItem(row)
        for button in (w.open_button, w.save_button, w.align_button):
            button.hide()
        w.title_label.hide()

        area = QScrollArea(w.splitter)
        area.setObjectName("workspaceInspector")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setMinimumWidth(240)
        area.setMaximumWidth(360)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 10, 10)
        layout.setSpacing(13)
        heading = QLabel("ページ調整")
        heading.setStyleSheet("font-weight:600;")
        layout.addWidget(heading)
        self.inspector_hint = QLabel("PDFを開くとページ調整ができます")
        self.inspector_hint.setWordWrap(True)
        self.inspector_hint.setStyleSheet("color:#726A95;")
        layout.addWidget(self.inspector_hint)

        def section(title):
            frame = QFrame()
            frame.setObjectName("adjustSection")
            frame.setFrameShape(QFrame.Shape.NoFrame)
            inner = QVBoxLayout(frame)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.setSpacing(6)
            label = QLabel(title)
            label.setStyleSheet("font-weight:600;")
            inner.addWidget(label)
            return frame, inner

        def compact(button, label, size=36, text=None):
            button.setProperty("compact", True)
            button.setText(text or "")
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setFixedSize(size, 34)
            button.setIconSize(QSize(18, 18))
            button.style().unpolish(button)
            button.style().polish(button)
            button.show()
            return button

        pairs = QGridLayout()
        pairs.setSpacing(6)
        for column, (title, keys) in enumerate((
            ("回転", ("left", "right")), ("順序", ("up", "down"))
        )):
            frame, inner = section(title)
            row = QHBoxLayout()
            row.setSpacing(4)
            for key in keys:
                button = w._edit_buttons[key]
                row.addWidget(compact(button, self.actions[key].text()))
            row.addStretch()
            inner.addLayout(row)
            pairs.addWidget(frame, 0, column)
        layout.addLayout(pairs)

        frame, inner = section("傾き微調整")
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(compact(w.fine_left, "反時計回りへ0.1°", text="−"))
        w.fine_spin.setMinimumWidth(64)
        w.fine_spin.setFixedHeight(34)
        w.fine_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        w.fine_spin.setButtonSymbols(w.fine_spin.ButtonSymbols.NoButtons)
        w.fine_spin.setProperty("externalSteps", True)
        row.addWidget(w.fine_spin, 1)
        w.fine_spin.show()
        row.addWidget(compact(w.fine_right, "時計回りへ0.1°", text="+"))
        inner.addLayout(row)
        layout.addWidget(frame)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setStyleSheet("color:#E4DFE5; border:0; background:#E4DFE5;")
        separator.setFixedHeight(1)
        layout.addWidget(separator)
        frame, inner = section("共通範囲切り出し")
        w.roi_info.setWordWrap(True)
        inner.addWidget(w.roi_info)
        w.roi_info.show()
        row = QHBoxLayout()
        row.setSpacing(4)
        for key, button, label in (("crop", w.roi_toggle, "範囲指定"),
                                   ("crop_clear", w.roi_clear, "範囲解除"),
                                   ("png", w.roi_export, "書き出し"),
                                   ("gallery", w.gallery_button, "一覧")):
            column = QVBoxLayout()
            column.setSpacing(3)
            column.addWidget(compact(button, self.actions[key].text()), 0, Qt.AlignmentFlag.AlignHCenter)
            caption = QLabel(label)
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption.setStyleSheet("color:#726A95; font-size:11px;")
            column.addWidget(caption)
            row.addLayout(column, 1)
        inner.addLayout(row)
        layout.addWidget(frame)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background:#E4DFE5; border:none;")
        layout.addWidget(divider)
        frame, inner = section("ページ編集")
        row = QHBoxLayout()
        row.setSpacing(6)
        for key, label in (("undo", "元に戻す"), ("delete", "削除")):
            button = compact(w._edit_buttons[key], self.actions[key].text(), size=96, text=label)
            button.setMinimumWidth(80)
            button.setMaximumWidth(16777215)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            row.addWidget(button, 1)
        inner.addLayout(row)
        layout.addWidget(frame)
        layout.addStretch(1)
        area.setWidget(content)
        self.inspector = area
        w.splitter.addWidget(area)
        w.splitter.setStretchFactor(0, 0)
        w.splitter.setStretchFactor(1, 1)
        w.splitter.setStretchFactor(2, 0)
        w.splitter.setSizes([170, 730, 255])
        w.centralWidget().layout().setSpacing(8)
        self.actions["inspector"].setChecked(True)
        self.actions["pages"].setChecked(True)
        self._move_navigation()
        w.page_list.itemDoubleClicked.connect(lambda *_: self.set_overview(False))

    def _move_navigation(self):
        w = self.window
        root = w.centralWidget().layout()
        nav = w._navigation_row
        root.removeItem(nav)
        host = QWidget(w)
        host.setObjectName("pageNavigation")
        host.setStyleSheet("QWidget#pageNavigation { background:transparent; }")
        bottom = QHBoxLayout(host)
        bottom.setContentsMargins(4, 0, 8, 0)
        bottom.setSpacing(2)
        zoom_widgets = []
        while nav.count():
            item = nav.takeAt(0)
            widget = item.widget()
            if widget is not None:
                if widget in (w.prev_button, w.page_label, w.next_button):
                    bottom.addWidget(widget)
                else:
                    zoom_widgets.append(widget)
        w.page_label.setMinimumWidth(64)
        w.page_label.setStyleSheet("color:#351F39; font-weight:500;")
        bottom.addSpacing(10)
        for widget in zoom_widgets:
            if isinstance(widget, QLabel):
                widget.setText("倍率")
            bottom.addWidget(widget)
        w.statusBar().addPermanentWidget(host, 0)
        w.statusBar().setStyleSheet("QStatusBar::item { border:none; }")
        for button, label in ((w.prev_button, "前のページ"), (w.next_button, "次のページ")):
            button.setText("")
            button.setObjectName("pageNav")
            button.setProperty("compact", True)
            button.setIcon(icon("chevron_left" if button is w.prev_button else "chevron_right"))
            button.setIconSize(QSize(18, 18))
            button.setFixedSize(30, 32)
            # Local stylesheet overrides the generic disabled fill.
            button.setStyleSheet("""
                QPushButton { background-color:transparent; border:1px solid transparent; padding:0; min-height:0; border-radius:7px; }
                QPushButton:hover:enabled { background-color:#F0EDF5; }
                QPushButton:pressed:enabled { background-color:#E7E1EF; }
                QPushButton:focus:enabled { border-color:#726A95; }
                QPushButton:disabled { background-color:transparent; border-color:transparent; }
            """)
            button.setAccessibleName(label)
            button.setToolTip(label)
        w.zoom_combo.setMaximumWidth(100)
        w.statusBar().setSizeGripEnabled(True)

    def _build_welcome(self):
        w = self.window
        welcome = QWidget(w.viewer.parentWidget())
        layout = QVBoxLayout(welcome)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)
        layout.setContentsMargins(4, 8, 4, 8)
        symbol = QLabel()
        symbol.setPixmap(icon("open").pixmap(48, 48))
        symbol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(symbol)
        title = QLabel("PDFを開く")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:20px;font-weight:600;")
        layout.addWidget(title)
        hint = QLabel("ここにドロップ")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(False)
        hint.setStyleSheet("color:#726A95;")
        layout.addWidget(hint)
        button = QPushButton(icon("open"), "ファイルを選択")
        button.setObjectName("primary")
        button.clicked.connect(lambda: w.open_button.click())
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignCenter)
        shortcut = QLabel("Ctrl + O")
        shortcut.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shortcut.setStyleSheet("color:#726A95;")
        layout.addWidget(shortcut)
        w.viewer.parentWidget().layout().addWidget(welcome, 1)
        self.welcome = welcome

    def set_pages_visible(self, visible):
        self.pages_wanted = bool(visible)
        self.window.page_list.parentWidget().setVisible(self.pages_wanted or self.overview)
        self.actions["pages"].setChecked(self.pages_wanted)

    def sync(self):
        w = self.window
        for key, button in self._bindings.items():
            action = self.actions[key]
            action.setEnabled(button.isEnabled())
            action.setToolTip(button.toolTip() or action.text())
            action.setStatusTip(button.toolTip() or action.text())
            if button.isCheckable():
                action.setChecked(button.isChecked())
        ready = bool(w._session) and not w._page_output_busy()
        selected = len(w._selected_rows()) if ready else 0
        if hasattr(self, "inspector_hint"):
            if getattr(w._bridge, "state", "running") == "stopped":
                hint = "PDF処理が停止しています。右下の「PDF処理を再開」を押してください。"
            elif w._page_output_busy():
                hint = "処理中です。完了すると操作できます。"
            elif not w._session:
                hint = "PDFを開くとページ調整ができます。"
            elif not selected:
                hint = "左のページ一覧で対象を選択してください。"
            elif any(w._session.pages[i].geometry_json is not None for i in w._selected_rows()):
                hint = "用紙加工済み：回転・傾きは加工を解除すると変更できます。"
            elif selected > 1:
                hint = f"{selected}ページ選択中。順序はまとめて移動します。"
            else:
                hint = "選択した1ページを調整できます。"
            self.inspector_hint.setText(hint)
        self.actions["add"].setEnabled(ready)
        self.actions["image_import"].setEnabled(not w._page_output_busy())
        self.actions["image_export"].setEnabled(ready and bool(w._pdf_path))
        self.actions["print"].setEnabled(ready and bool(w._pdf_path))
        self.actions["output"].setEnabled(ready and bool(w._pdf_path))
        for key in ("quality","stamp"):
            self.actions[key].setEnabled(ready and bool(w._pdf_path))
        self.actions["geometry"].setEnabled(ready and bool(w._pdf_path))
        self.actions["replace"].setEnabled(ready)
        self.actions["blank"].setEnabled(ready and len(w._session.pages) < 10000)
        self.actions["reverse"].setEnabled(ready and len(w._session.pages) > 1)
        self.actions["page_check"].setEnabled(ready and len(w._session.pages) <= 500)
        self.actions["redo"].setEnabled(ready and w._session.can_redo)
        self.actions["duplicate"].setEnabled(bool(selected))
        self.actions["copy"].setEnabled(bool(selected))
        self.actions["cut"].setEnabled(bool(selected) and selected < len(w._session.pages))
        self.actions["paste"].setEnabled(ready and bool(w._clipboard))
        self.actions["tilt"].setEnabled(w.fine_spin.isEnabled())
        if hasattr(self, "welcome"):
            has_document = bool(w._session)
            self.welcome.setVisible(not has_document)
            w.viewer.setVisible(has_document)
        for key in ("select_all", "clear_selection"):
            self.actions[key].setEnabled(bool(w._session) and not w._page_output_busy())
        self.actions["overview"].setEnabled((self.overview or bool(w._session)) and not w._page_output_busy())
        self.actions["inspector"].setEnabled(not self.overview)
        self.actions["pages"].setEnabled(not self.overview)
        for key in ("small", "medium", "large"):
            self.actions["size_" + key].setEnabled(self.overview)
        self.actions["sort_answers"].setEnabled(not w._page_output_busy())
        self.actions["smart_align"].setEnabled(not w._page_output_busy())
        self.actions["smart_align_position"].setEnabled(not w._page_output_busy())
        self.actions["update"].setEnabled(not w._page_output_busy())
        from ..updater import available
        self.actions["desktop_shortcut"].setEnabled(available() and not w._page_output_busy())

    def focus_tilt(self):
        self.set_overview(False)
        self.set_inspector(True)
        self.window.fine_spin.setFocus(Qt.FocusReason.OtherFocusReason)
        self.window.fine_spin.selectAll()

    def set_inspector(self, visible):
        self.inspector_wanted = bool(visible)
        self._inspector_folded = False
        self._show_inspector()

    def _show_inspector(self):
        shown = self.inspector_wanted and not self._inspector_folded
        self.inspector.setVisible(shown and not self.overview)
        self.actions["inspector"].setChecked(shown)

    def fit_width(self):
        """In a narrow window, fold the panel and show pictures without words.

        The panel can still be opened by hand; it comes back by itself when the
        window is widened, unless the user closed it.
        """
        width = self.window.width()
        if not self._pictures_only:  # the words need more room in some fonts
            self._words_width = self.toolbar.sizeHint().width()
        pictures_only = width < self._words_width
        if pictures_only != self._pictures_only:
            self._pictures_only = pictures_only
            style = (Qt.ToolButtonStyle.ToolButtonIconOnly if pictures_only
                     else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            for button in self._labelled:
                button.setToolButtonStyle(style)
        narrow = width < NARROW
        if narrow != self._narrow:
            self._narrow = narrow
            self._inspector_folded = narrow
            self._show_inspector()

    def set_overview(self, visible):
        w = self.window
        visible = bool(visible)
        if visible and (w._session is None or w._page_output_busy()):
            self.actions["overview"].setChecked(self.overview)
            return
        if visible == self.overview:
            return
        self.overview = visible
        pages = w.page_list
        if visible:
            self._split_sizes = w.splitter.sizes()
            w.viewer.parentWidget().hide()
            w.page_list.parentWidget().show()
            self.inspector.hide()
            pages.setViewMode(QListView.ViewMode.IconMode)
            pages.setMovement(QListView.Movement.Static)
            pages.setResizeMode(QListView.ResizeMode.Adjust)
            pages.setWrapping(True)
            pages.setSpacing(8)
            self._apply_grid_size()
        else:
            pages.setViewMode(QListView.ViewMode.ListMode)
            pages.setMovement(QListView.Movement.Static)
            pages.setWrapping(False)
            pages.setGridSize(QSize())
            pages.setIconSize(QSize(86, 105))
            pages.setSpacing(2)
            for i in range(pages.count()):
                pages.item(i).setSizeHint(QSize(120, 119))
            w.viewer.parentWidget().show()
            w.page_list.parentWidget().setVisible(self.pages_wanted)
            self._show_inspector()
            if self._split_sizes:
                w.splitter.setSizes(self._split_sizes)
        pages.enable_page_drag()
        self.actions["overview"].setChecked(visible)
        self.actions["inspector"].setEnabled(not visible)
        if pages.currentItem() is not None:
            pages.scrollToItem(pages.currentItem())
        w._thumb_queue.clear()
        w._schedule_thumbnails()
        self.sync()

    def set_grid_size(self, key):
        self.grid_size = key
        if self.overview:
            self._apply_grid_size()
            self.window._thumb_queue.clear()
            self.window._schedule_thumbnails()

    def _apply_grid_size(self):
        pages = self.window.page_list
        width, height = {"small": (76, 100), "medium": (104, 138), "large": (146, 190)}[self.grid_size]
        pages.setIconSize(QSize(width, height))
        pages.setGridSize(QSize(width + 34, height + 42))
        for i in range(pages.count()):
            pages.item(i).setSizeHint(pages.gridSize())

    def toggle_fullscreen(self):
        w = self.window
        if w.isFullScreen():
            if self._restore_maximized:
                w.showMaximized()
            else:
                w.showNormal()
        else:
            self._restore_maximized = w.isMaximized()
            w.showFullScreen()
        self.actions["fullscreen"].setChecked(w.isFullScreen())

    def eventFilter(self, obj, event):
        if obj is self.window and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.fit_width()
        if obj is self.window and event.type() == QEvent.Type.Show:
            from .window_chrome import apply_native_chrome
            apply_native_chrome(self.window)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show) and obj is self._page_viewport:
            self.window._schedule_thumbnails()
        if obj is self.window and event.type() == QEvent.Type.WindowStateChange:
            self.actions["fullscreen"].setChecked(self.window.isFullScreen())
        return super().eventFilter(obj, event)
