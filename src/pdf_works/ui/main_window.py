"""Qt Widgets alpha UI: lightweight PDF viewer and lazy thumbnails."""
from __future__ import annotations
from collections import deque
from pathlib import Path
from PySide6.QtCore import QTimer,QSize,Qt,QSettings
from PySide6.QtGui import QFont,QFontDatabase,QIcon,QImage,QPixmap
from PySide6.QtWidgets import (QAbstractItemView,QApplication,QComboBox,QFileDialog,
    QFrame,QHBoxLayout,QLabel,QListWidgetItem,QMainWindow,
    QMessageBox,QPushButton,QSplitter,QVBoxLayout,QWidget)
from .page_list import PageList
from .viewer import PdfViewer
from .zooming import sync_zoom_combo
from .button_theme import BUTTON_STYLE
from .dialog_theme import fit_to_screen
from .theme import COMBO_STYLE
from .widgets.combo_box import SoftComboBox
from .typography import PRESETS, font_for_preset, font_status
from ..workers.bridge import PdfBridge
from ..core.file_size import format_file_size

# Small thumbnails are bounded independently of full-page render cache.
THUMB_PREFETCH_LIMIT = 64
THUMB_CACHE_LIMIT = 192
LIST_CELL = QSize(120, 119)

STYLE="""
QMainWindow,QWidget {background:#FCFBF7;color:#351F39;}
QLabel {border:0px;}
QFrame#panel {border:1px solid #D8D0D4;border-radius:10px;}
QListWidget {background:#FCFBF7;border:0px;outline:none;}
QListWidget::item {border-radius:7px;margin:2px;padding:3px;}
QListWidget::item:selected {background:#F0EEF4;color:#351F39;}
QStatusBar {background:#FCFBF7;color:#726A95;}
"""

def japanese_font()->QFont:
    # Consistent system typography without local font assets.
    return font_for_preset("standard")

def rgb_to_pixmap(image:dict)->QPixmap:
    qimg=QImage(image["samples"],image["width"],image["height"],image["stride"],
                QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("pdf-works | Soft Outline")
        self.resize(1160,780)
        self.setMinimumSize(560,400)
        self.setStyleSheet(STYLE + BUTTON_STYLE + COMBO_STYLE)
        self._pdf_path=None
        self._generation=0
        self._last_generation=0
        self._pending_open=None
        self._sizes=[]
        self._current_page=0
        self._latest_image_req=None
        self._thumb_ready=set()
        self._thumb_failed=set()
        self._thumb_visible=set()
        self._pending_thumbs=set()
        self._thumb_queue=deque()
        self._font_preset = "standard"
        if self._font_preset not in PRESETS:
            self._font_preset = "standard"
        self._bridge=PdfBridge(self,recover=True)
        self._bridge.result_ready.connect(self._on_worker_reply)
        self._bridge.worker_failed.connect(self._on_worker_failed)
        self._bridge.worker_interrupted.connect(self._on_worker_interrupted)
        self._bridge.worker_restored.connect(self._on_worker_restored)
        self._bridge.worker_stalled.connect(self._on_worker_stalled)
        self._build_ui()
        self._apply_font_preset(self._font_preset, save=False)
        QTimer.singleShot(0,self._start_worker)

    def _build_ui(self):
        root=QWidget()
        self.setCentralWidget(root)
        layout=QVBoxLayout(root)
        layout.setContentsMargins(10,8,10,6)
        layout.setSpacing(8)
        header=QHBoxLayout()
        self.title_label=QLabel("pdf-works")
        header.addWidget(self.title_label)
        self.filename=QLabel("PDFを開いてください")
        self.filename.setStyleSheet("color:#726A95")
        header.addWidget(self.filename,stretch=1)
        self.size_label=QLabel("")
        self.size_label.setWordWrap(False)
        self.size_label.setStyleSheet("color:#726A95;")
        header.addWidget(self.size_label)
        self.open_button=QPushButton("開く")
        self.open_button.setObjectName("primary")
        self.open_button.clicked.connect(self._choose_pdf)
        header.addWidget(self.open_button)
        layout.addLayout(header)

        bar=QHBoxLayout()
        bar.setSpacing(8)
        self.prev_button=QPushButton("‹ 前")
        self.next_button=QPushButton("次 ›")
        self.prev_button.clicked.connect(lambda:self._select_page(self._current_page-1))
        self.next_button.clicked.connect(lambda:self._select_page(self._current_page+1))
        self.page_label=QLabel("0 / 0")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setMinimumWidth(65)
        self.zoom_combo=SoftComboBox()
        for z in (50,75,100,125,150,200,250,300):
            self.zoom_combo.addItem(f"{z}%",z/100)
        self.zoom_combo.setToolTip('Ctrl+ホイールで連続拡大・縮小')
        self.zoom_combo.setCurrentIndex(2)
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_change)
        for w in (self.prev_button,self.page_label,self.next_button): bar.addWidget(w)
        bar.addStretch()
        bar.addWidget(QLabel("表示倍率"))
        bar.addWidget(self.zoom_combo)
        # Legacy font controls remain available to existing API callers, not the workspace.
        self.font_combo = SoftComboBox()
        self.font_combo.setParent(self)
        self.font_combo.setToolTip("操作文字の太さを比較して選べます")
        for key, title in PRESETS.items():
            self.font_combo.addItem(title, key)
        self.font_combo.setCurrentIndex(list(PRESETS).index(self._font_preset))
        self.font_combo.currentIndexChanged.connect(self._on_font_choice)
        self.font_combo.hide()
        self.font_source = QLabel("", self)
        self.font_source.setStyleSheet("color:#726A95;")
        self.font_source.hide()
        self._navigation_row = bar
        layout.addLayout(bar)

        self.splitter=QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        left=QFrame()
        left.setObjectName("panel")
        v=QVBoxLayout(left)
        v.setContentsMargins(9,10,9,10)
        v.addWidget(QLabel("ページ一覧"))
        self.page_list=PageList()
        self.page_list.setIconSize(QSize(86,105))
        self.page_list.setSpacing(2)
        self.page_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.page_list.currentRowChanged.connect(self._select_page)
        self.page_list.verticalScrollBar().valueChanged.connect(self._schedule_thumbnails)
        self.page_list.horizontalScrollBar().valueChanged.connect(self._schedule_thumbnails)
        self.page_list.verticalScrollBar().rangeChanged.connect(self._schedule_thumbnails)
        v.addWidget(self.page_list)
        self.splitter.addWidget(left)
        right=QFrame()
        right.setObjectName("panel")
        v=QVBoxLayout(right)
        v.setContentsMargins(6,6,6,6)
        self.viewer=PdfViewer()
        self.viewer.region_requested.connect(self._request_visible_region)
        self.viewer.page_step.connect(self._step_page)
        self.viewer.page_edge.connect(self._go_to_edge)
        self.viewer.zoom_changed.connect(lambda value: sync_zoom_combo(self.zoom_combo, value, 100.0))
        v.addWidget(self.viewer)
        self.splitter.addWidget(right)
        self.splitter.setSizes([190,920])
        self.splitter.setStretchFactor(1,1)
        layout.addWidget(self.splitter,1)
        self.statusBar().showMessage("起動準備中…")
        self._thumb_timer=QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(160)
        self._thumb_timer.timeout.connect(self._queue_visible_thumbnails)
        self._update_controls()

    def _on_font_choice(self, index: int):
        preset = self.font_combo.itemData(index)
        if preset in PRESETS:
            self._apply_font_preset(preset)

    def _apply_font_preset(self, preset: str, save: bool = True):
        self._font_preset = preset
        base_font = font_for_preset(preset)
        QApplication.instance().setFont(base_font)
        self.setFont(base_font)
        # Keep the application name prominent; compare the actual controls,
        # not only a preview sample.
        heading = QFont(base_font)
        heading.setPointSize(16)
        heading.setWeight(QFont.Weight.Bold)
        self.title_label.setFont(heading)
        self.font_source.setText("書体：OS標準")
        self.font_source.setToolTip(base_font.family())
        if save:
            QSettings("pdf-works", "desktop").setValue("text_weight", preset)

    def _start_worker(self):
        try:
            self._bridge.start()
            self.statusBar().showMessage("準備完了。PDFを開いてください。")
        except Exception as exc: self._on_worker_failed(str(exc))

    def _choose_pdf(self):
        path,_=QFileDialog.getOpenFileName(self,"PDFを開く","","PDF files (*.pdf)")
        if path: self.open_pdf(path)

    def open_pdf(self,path:str):
        # The worker checks the file: a slow or missing drive must not stop the
        # window, and its answer says why the file cannot be read.
        generation=self._last_generation+1
        rid=self._bridge.send("open",path=path,generation=generation)
        if rid is None:
            self.statusBar().showMessage("PDF処理が混雑しています。少し待ってから開いてください。")
            return
        self._last_generation=generation
        self._pending_open={"id":rid,"path":path,"generation":generation}
        self.statusBar().showMessage("PDFを読み込み中…")
        self._update_controls()

    def _switch_document(self,path,generation):
        """Called only after the worker has opened the new PDF."""
        self._generation=generation
        self._pdf_path=path
        self._sizes=[]
        self._latest_image_req=None
        self._thumb_ready.clear()
        self._thumb_failed.clear()
        self._thumb_visible.clear()
        self._pending_thumbs.clear()
        self._thumb_queue.clear()
        self.page_list.blockSignals(True)
        self.page_list.clear()
        self.page_list.blockSignals(False)
        self.viewer.reset_document()
        self.filename.setText(Path(path).name)
        self.size_label.setText("")

    def _finish_open(self,response):
        """True when the window switched to the new document."""
        pending=self._pending_open
        if pending is None or response.get("id")!=pending["id"]:
            return False
        self._pending_open=None
        if response.get("status")=="ok":
            self._switch_document(pending["path"],pending["generation"])
            return True
        self._update_controls()
        self.statusBar().showMessage("PDFを開けませんでした。")
        kept="\n\n今開いているPDFと編集内容はそのままです。" if self._pdf_path else ""
        QMessageBox.warning(self,"PDFを開けませんでした",
            f"{Path(pending['path']).name}\n{response.get('message','不明なエラー')}{kept}")
        return False

    def _on_worker_reply(self,response:dict):
        if response.get("generation")!=self._generation: return
        op=response.get("op")
        if response.get("status")!="ok":
            if op=="thumb":
                failed = response.get("page")
                self._pending_thumbs.discard(failed)
                if isinstance(failed, int) and 0 <= failed < self.page_list.count():
                    self._thumb_failed.add(failed)
                    self.page_list.item(failed).setToolTip("プレビューを表示できませんでした。ページ自体は選択できます。")
                self._send_next_thumbnail()
            else: self.statusBar().showMessage("PDF描画に失敗しました。")
            return
        if op=="open":
            file_bytes=response.get("file_bytes")
            if type(file_bytes) is int and file_bytes >= 0:
                self.size_label.setText(format_file_size(file_bytes))
                self.size_label.setToolTip(
                    f"元PDFの実際のファイル容量：{file_bytes:,} bytes"
                )
            self._sizes=[tuple(p) for p in response["sizes"]]
            self.page_list.blockSignals(True)
            for i in range(len(self._sizes)):
                self.page_list.addItem(self._page_item(f"{i+1} ページ"))
            self.page_list.blockSignals(False)
            if self._sizes:
                self._select_page(0)
                self._schedule_thumbnails()
            self.statusBar().showMessage(f"{len(self._sizes)}ページを読み込みました。")
        elif op=="render":
            if response["id"]!=self._latest_image_req or response["page"]!=self._current_page: return
            pic=response["image"]
            self.viewer.show_image(rgb_to_pixmap(pic),pic["x"],pic["y"],pic["scale"])
        elif op=="thumb":
            self._pending_thumbs.discard(response["page"])
            idx=response["page"]
            if isinstance(idx, int) and 0 <= idx < self.page_list.count() and idx not in self._thumb_ready:
                item=self.page_list.item(idx)
                item.setIcon(QIcon(rgb_to_pixmap(response["image"])))
                item.setToolTip("")
                self._thumb_ready.add(idx)
                self._trim_thumbnails()
            self._send_next_thumbnail()

    def _on_worker_interrupted(self,info):
        self._pending_open=None
        self._pending_thumbs.clear()
        self._latest_image_req=None
        self.statusBar().showMessage("PDF処理を再開しています…")
        self._update_controls()

    def _on_worker_stalled(self,info):
        self.statusBar().showMessage(f"PDF処理に時間がかかっています（{info['seconds']}秒）。")

    def _on_worker_restored(self):
        self.statusBar().showMessage("PDF処理を再開しました。")
        self._update_controls()
        self._schedule_thumbnails()
        self.viewer._schedule()

    def _on_worker_failed(self,message):
        self.statusBar().showMessage("PDF処理が停止しています。")
        self._update_controls()
        answer=QMessageBox.critical(self,"PDF処理が停止しました",
            f"{message}\n\n編集内容は画面に残っています。もう一度試すと、保存できる場合があります。",
            QMessageBox.StandardButton.Retry|QMessageBox.StandardButton.Close,
            QMessageBox.StandardButton.Retry)
        if answer==QMessageBox.StandardButton.Retry:
            self._retry_worker()

    def showEvent(self, event):
        super().showEvent(event)
        if not event.spontaneous():
            fit_to_screen(self)

    def _retry_worker(self):
        self.statusBar().showMessage("PDF処理を再開しています…")
        self._bridge.retry()
        self._update_controls()

    def _select_page(self,index:int):
        if not 0<=index<len(self._sizes): return
        self._current_page=index
        self.page_list.blockSignals(True)
        self.page_list.setCurrentRow(index)
        self.page_list.blockSignals(False)
        width,height=self._sizes[index]
        self.viewer.set_page(width,height)
        self.page_label.setText(f"{index+1} / {len(self._sizes)}")
        self._update_controls()
        self._schedule_thumbnails()

    def _update_controls(self):
        self.prev_button.setEnabled(bool(self._sizes) and self._current_page>0)
        self.next_button.setEnabled(bool(self._sizes) and self._current_page+1<len(self._sizes))

    def _step_page(self,step):
        index=self._current_page+step
        if not 0<=index<len(self._sizes): return
        self._select_page(index)
        bar=self.viewer.verticalScrollBar()
        bar.setValue(bar.minimum() if step>0 else bar.maximum())

    def _go_to_edge(self,edge):
        if self._sizes: self._select_page(0 if edge==0 else len(self._sizes)-1)

    def _on_zoom_change(self,index:int):
        value = self.zoom_combo.itemData(index)
        if value is not None:
            self.viewer.set_zoom(float(value))

    def _request_visible_region(self,region:tuple,scale:float):
        if not self._sizes: return
        rid=self._bridge.send("render",generation=self._generation,
            page=self._current_page,clip=region,scale=scale)
        if rid is not None: self._latest_image_req=rid

    def _page_item(self, text):
        item = QListWidgetItem(text)
        grid = self.page_list.gridSize()
        item.setSizeHint(grid if grid.isValid() and not grid.isEmpty() else LIST_CELL)
        return item

    def _schedule_thumbnails(self,*args):
        if self._sizes and hasattr(self, "_thumb_timer"):
            self._thumb_timer.start()

    def _queue_visible_thumbnails(self):
        if not self._sizes or not self.page_list.isVisible():
            return
        view = self.page_list
        rect = view.viewport().rect()
        grid = view.gridSize()
        margin = grid.height() if grid.isValid() and not grid.isEmpty() else LIST_CELL.height()
        ahead = rect.adjusted(0, -margin, 0, margin)
        visible, nearby = [], []
        # visualItemRect works even when the corner of the viewport lies in
        # spacing or an empty cell; indexAt(corner) does not.
        for row in range(view.count()):
            item_rect = view.visualItemRect(view.item(row))
            if item_rect.isValid() and item_rect.intersects(rect):
                visible.append(row)
            elif item_rect.isValid() and item_rect.intersects(ahead):
                nearby.append(row)
        self._thumb_visible = set(visible)
        priority = list(dict.fromkeys([self._current_page, *visible, *nearby]))
        if view.count() <= THUMB_PREFETCH_LIMIT:
            priority += [row for row in range(view.count()) if row not in priority]
        self._thumb_queue.clear()
        for row in priority:
            if (0 <= row < view.count() and row not in self._thumb_ready
                    and row not in self._pending_thumbs and row not in self._thumb_failed):
                self._thumb_queue.append(row)
        self._send_next_thumbnail()

    def _trim_thumbnails(self):
        # Do not evict on-screen tiles. For ordinary desktop viewports the
        # 192-entry bound is much larger than the visible cell count.
        limit = max(THUMB_CACHE_LIMIT, len(self._thumb_visible))
        while len(self._thumb_ready) > limit:
            candidates = self._thumb_ready - self._thumb_visible
            if not candidates:
                break
            row = max(candidates, key=lambda n: abs(n - self._current_page))
            self._thumb_ready.discard(row)
            self.page_list.item(row).setIcon(QIcon())

    def _send_next_thumbnail(self):
        if self._pending_thumbs or not self._thumb_queue:
            return
        page = self._thumb_queue.popleft()
        rid = self._bridge.send("thumb", generation=self._generation, page=page)
        if rid is not None:
            self._pending_thumbs.add(page)
        else:
            self._thumb_queue.appendleft(page)
            self._schedule_thumbnails()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.width()<850 and self.splitter.sizes()[0]>145:
            sizes=self.splitter.sizes()
            self.splitter.setSizes([140,max(400,self.width()-200),*sizes[2:]])
        self._schedule_thumbnails()

    def closeEvent(self,event):
        self._bridge.close()
        event.accept()
