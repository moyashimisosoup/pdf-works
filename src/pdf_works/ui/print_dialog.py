"""Print edited pages through a confirmed native printer job."""
from math import isclose
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QImage, QPainter, QPixmap, QPageLayout, QColor
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QSpinBox, QLabel, QPushButton, QMessageBox, QWidget)
from .image_io_dialog import choices
from ..core.printing import MAX_PAGES, PRINT_DPI, PREVIEW_DPI


def layout_rects(printer):
    layout = printer.pageLayout()
    return layout.fullRect(QPageLayout.Unit.Point), layout.paintRect(QPageLayout.Unit.Point)


def layout_signature(full, area):
    return tuple(v for rect in (full,area) for v in (rect.x(),rect.y(),rect.width(),rect.height()))


def raster_image(data):
    image = QImage(data["samples"], data["width"], data["height"],
                   data["stride"], QImage.Format.Format_RGB888).copy()
    if image.isNull():
        raise RuntimeError("印刷画像を作成できません")
    return image


def paint_preview(full, area, rect, image, grayscale=False):
    scale = min(420/full.width(), 490/full.height())
    sheet = QImage(max(1, round(full.width()*scale)), max(1, round(full.height()*scale)),
                   QImage.Format.Format_RGB32)
    sheet.fill(Qt.GlobalColor.white)
    painter = QPainter(sheet)
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        x, y, w, h = rect
        dx, dy = area.x()-full.x(), area.y()-full.y()
        if grayscale:
            image = image.convertToFormat(QImage.Format.Format_Grayscale8)
        painter.drawImage(QRectF((dx+x)*scale, (dy+y)*scale, w*scale, h*scale), image)
        painter.setPen(QColor("#b0b0b0"))
        painter.drawRect(QRectF(dx*scale, dy*scale, area.width()*scale, area.height()*scale))
    finally:
        painter.end()
    return sheet


def draw_print_page(painter, printer, rect, image):
    scale = printer.resolution()/72
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if printer.colorMode() == QPrinter.ColorMode.GrayScale:
        image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    painter.drawImage(QRectF(*(v*scale for v in rect)), image)


class SpoolThread(Thread):
    """Exclusive printer ownership from start to terminal event; never touches widgets."""
    def __init__(self, printer, count):
        super().__init__(name="pdfworks-print-spool", daemon=False)
        self.printer = printer
        self.count = count
        self.commands = Queue(maxsize=1)
        self.events = Queue()
        self.cancelled = Event()

    def submit(self, rect, image, layout=None):
        self.commands.put_nowait((rect, image, layout))

    def run(self):
        painter = None
        sent = 0
        outcome = "cancelled"
        detail = ""
        try:
            while sent < self.count and not self.cancelled.is_set():
                try:
                    rect, image, layout = self.commands.get(timeout=.1)
                except Empty:
                    continue
                if self.cancelled.is_set():
                    break
                if layout is not None:
                    full, area, orientation = layout
                    if (self.printer.pageLayout().orientation() != orientation
                            and not self.printer.setPageOrientation(orientation)):
                        raise RuntimeError("ドライバーが用紙方向の変更を受け付けません")
                if painter is None:
                    painter = QPainter()
                    if not painter.begin(self.printer):
                        raise RuntimeError("プリンターを開始できません")
                elif not self.printer.newPage():
                    raise RuntimeError("次の印刷ページを開始できません")
                if self.cancelled.is_set():
                    break
                if layout is not None:
                    actual_full, actual_area = layout_rects(self.printer)
                    if (self.printer.pageLayout().orientation() != orientation or
                            not all(isclose(a,b,abs_tol=.5) for a,b in zip(
                                layout_signature(full,area),layout_signature(actual_full,actual_area)))):
                        raise RuntimeError("プリンターの用紙・余白がプレビューと一致しません")
                draw_print_page(painter, self.printer, rect, image)
                sent += 1
                del image
                if sent < self.count:
                    self.events.put(("page", sent, ""))
            if sent == self.count and not self.cancelled.is_set():
                ok = painter.end()
                if not ok or self.printer.printerState() in (QPrinter.PrinterState.Error, QPrinter.PrinterState.Aborted):
                    raise RuntimeError("印刷ジョブの終了に失敗しました")
                outcome = "done"
        except Exception as exc:
            outcome, detail = "error", str(exc)
        finally:
            try:
                if painter is not None and painter.isActive():
                    try:
                        self.printer.abort()
                    finally:
                        painter.end()
            except Exception as exc:
                outcome, detail = "error", str(exc)
            self.events.put((outcome, sent, detail))


from .dialog_theme import SettingsScroll, polish_dialog


class PrintDialog(QDialog):
    def __init__(self, window, initial_rows=None):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("印刷・プレビュー")
        self.resize(840, 610)
        self.snapshot = window._session.snapshot()
        self.fine = window._session.fine_snapshot()
        self.geometries = window._session.geometry_snapshot()
        self.selected = sorted(window._selected_rows() if initial_rows is None else initial_rows)
        self.printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self.printer.setFullPage(False)
        self.printer.setDocName("PDF Works")
        self.pending = self.phase = self.plans = self.job = None
        self.cancel_reason = ""
        self.spool_since = None
        self.spool_timer = QTimer(self)
        self.spool_timer.setInterval(50)
        self.spool_timer.timeout.connect(self.poll_spool)
        self.preview_ok = False
        self.rows_in_job = []
        self.index = self.printed = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.failed("PDFワーカーの応答がタイムアウトしました"))
        root = QHBoxLayout(self)
        left, right = QVBoxLayout(), QVBoxLayout()
        root.addLayout(left, 3)
        root.addLayout(right, 2)
        self.preview = QLabel()
        self.preview.setMinimumSize(360, 220)
        self.preview.setProperty("previewSurface", True)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.preview, 1)
        nav = QHBoxLayout()
        self.prev, self.next = QPushButton("前へ"), QPushButton("次へ")
        self.page_label = QLabel("—")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prev.clicked.connect(lambda: self.navigate(-1))
        self.next.clicked.connect(lambda: self.navigate(1))
        for w in (self.prev, self.page_label, self.next):
            nav.addWidget(w)
        left.addLayout(nav)
        self.settings = QWidget()
        form = QFormLayout(self.settings)
        self.printer_label = QLabel()
        self.printer_label.setTextFormat(Qt.TextFormat.PlainText)
        self.printer_label.setWordWrap(True)
        self.driver = QPushButton("プリンター・用紙・部数の設定…")
        self.driver.clicked.connect(self.configure_driver)
        form.addRow("プリンター", self.printer_label)
        form.addRow(self.driver)
        self.scope = choices([("全ページ", "all")] +
            ([(f"選択ページ（{len(self.selected)}枚）", "selected")] if self.selected else []) +
            [("ページ範囲", "range")])
        self.first, self.last = QSpinBox(), QSpinBox()
        for spin in (self.first, self.last):
            spin.setRange(1, len(self.snapshot))
        self.last.setValue(len(self.snapshot))
        bounds = QHBoxLayout()
        bounds.addWidget(self.first)
        bounds.addWidget(QLabel("〜"))
        bounds.addWidget(self.last)
        self.mode = choices([("用紙に合わせる", "fit"), ("原寸（100%）", "actual")])
        form.addRow("対象", self.scope)
        form.addRow("範囲", bounds)
        form.addRow("倍率", self.mode)
        self.orientation = choices([("ドライバー設定に従う","fixed"),("ページごとに自動","auto")])
        form.addRow("用紙方向", self.orientation)
        right.addWidget(SettingsScroll(self.settings), 1)
        self.update_preview = QPushButton("プレビューを作成")
        self.update_preview.clicked.connect(self.inspect)
        right.addWidget(self.update_preview)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        hint = QLabel("設定画面では印刷されません。最後の確認後に印刷を開始します。原本は変更しません。")
        hint.setWordWrap(True)
        right.addWidget(hint)
        self.print_button, self.cancel_button = QPushButton("印刷…"), QPushButton("閉じる")
        self.print_button.clicked.connect(self.confirm)
        self.cancel_button.clicked.connect(self.reject)
        right.addWidget(self.print_button)
        right.addWidget(self.cancel_button)
        polish_dialog(self, root, form, primary=self.print_button)
        root.setSpacing(16)
        for control in (self.scope, self.mode, self.orientation):
            control.currentIndexChanged.connect(self.invalidate)
        for spin in (self.first, self.last):
            spin.valueChanged.connect(self.invalidate)
        if initial_rows is not None and self.selected:
            self.scope.setCurrentIndex(self.scope.findData("selected"))
        self.invalidate()

    def printer_ready(self):
        return (self.printer.isValid() and bool(self.printer.printerName())
                and self.printer.outputFormat() == QPrinter.OutputFormat.NativeFormat
                and not self.printer.outputFileName())

    def rows(self):
        scope = self.scope.currentData()
        if scope == "selected":
            return self.selected[:]
        if scope == "range":
            return list(range(self.first.value()-1, self.last.value()))
        return list(range(len(self.snapshot)))

    def sync(self):
        busy = self.phase is not None
        ready = not busy and self.printer_ready()
        count = len(self.rows())
        self.settings.setEnabled(not busy)
        ranged = self.scope.currentData() == "range"
        self.first.setEnabled(ranged)
        self.last.setEnabled(ranged)
        self.update_preview.setEnabled(not busy and ready and 0 < count <= MAX_PAGES)
        self.print_button.setEnabled(not busy and ready and self.preview_ok and bool(self.plans))
        self.prev.setEnabled(not busy and bool(self.plans) and self.index > 0)
        self.next.setEnabled(not busy and bool(self.plans) and self.index+1 < len(self.rows_in_job))
        self.cancel_button.setText("中止" if self.phase == "print" else "中止待ち" if self.phase == "stopping" else "閉じる")
        self.cancel_button.setEnabled(self.phase != "stopping")
        self.page_label.setText(f"{min(self.index+1,len(self.rows_in_job))}/{len(self.rows_in_job)}" if self.plans else "—")

    def invalidate(self, *_):
        self.plans = None
        self.preview_ok = False
        self.index = 0
        self.preview.clear()
        self.preview.setText("プレビューを作成してください")
        self.rows_in_job = []
        if self.printer_ready():
            full, _ = layout_rects(self.printer)
            color = "グレー" if self.printer.colorMode() == QPrinter.ColorMode.GrayScale else "カラー"
            self.printer_label.setText(f"{self.printer.printerName()}\n{full.width()*25.4/72:.0f} × {full.height()*25.4/72:.0f} mm / {self.printer.copyCount()}部 / {color}")
            self.status.setText(f"対象 {len(self.rows())}ページ。用紙・向き・両面はプリンター設定から変更できます。")
        else:
            self.printer_label.setText("未選択")
            self.status.setText("利用可能なプリンターを選択してください。")
        self.sync()

    def configure_driver(self):
        dialog = QPrintDialog(self.printer, self)
        options = QAbstractPrintDialog.PrintDialogOption
        for option in (options.PrintToFile, options.PrintSelection, options.PrintPageRange, options.PrintCurrentPage):
            dialog.setOption(option, False)
        dialog.setWindowTitle("プリンター設定（この画面では印刷しません）")
        dialog.exec()
        self.printer.setFullPage(False)
        self.printer.setPageOrder(QPrinter.PageOrder.FirstPageFirst)
        self.printer.setPrintRange(QPrinter.PrintRange.AllPages)
        self.invalidate()

    def send(self, op, rows, dpi=None):
        options = dict(pages=[self.snapshot[i] for i in rows],
                       fine_angles=[self.fine[i] for i in rows],
                       geometries=[self.geometries[i] for i in rows],
                       area=self.area, mode=self.mode.currentData())
        if dpi is not None:
            options["dpi"] = dpi
        elif op == "print_inspect" and len(self.layouts)==2:
            alternate=self.layouts[1][1]
            options["alternate_area"]=(alternate.width(),alternate.height())
        self.pending = self.window._bridge.send(op, generation=self.window._generation, **options)
        if self.pending is None:
            self.failed("PDFワーカーが混雑しています")
            return
        self.timer.start(120_000)
        self.sync()

    def inspect(self):
        if self.phase is not None or not self.printer_ready():
            return
        rows = self.rows()
        if not 0 < len(rows) <= MAX_PAGES:
            return
        copies = self.printer.copyCount()
        if not 1 <= copies <= 99 or len(rows)*copies > MAX_PAGES:
            self.failed("部数または合計印刷ページ数（最大500）が上限外です")
            return
        if copies > 1 and not self.printer.supportsMultipleCopies():
            self.failed("このドライバーでは複数部に未対応です。1部ずつ印刷してください")
            return
        original=self.printer.pageLayout().orientation()
        full, area=layout_rects(self.printer)
        self.layouts=[(full,area,original)]
        self.duplex=self.printer.duplex()
        if self.orientation.currentData()=="auto":
            alternate=(QPageLayout.Orientation.Landscape if original==QPageLayout.Orientation.Portrait
                       else QPageLayout.Orientation.Portrait)
            try:
                if not self.printer.setPageOrientation(alternate):
                    raise RuntimeError("このプリンターでは自動方向に対応していません")
                full, area=layout_rects(self.printer)
                if self.printer.pageLayout().orientation()!=alternate:
                    raise RuntimeError("プリンターの方向設定を取得できません")
                self.layouts.append((full,area,alternate))
            except Exception as exc:
                self.failed(str(exc))
                return
            finally:
                self.printer.setPageOrientation(original)
            if self.printer.pageLayout().orientation()!=original:
                self.failed("プリンターの元の方向を復元できません。設定し直してください")
                return
        self.full,self.paint_area,_=self.layouts[0]
        self.area = (self.paint_area.width(), self.paint_area.height())
        self.rows_in_job = rows
        self.index = 0
        self.plans = None
        self.preview_ok = False
        self.phase = "inspect"
        self.preview.clear()
        self.preview.setText("全ページを検査中…")
        self.status.setText("印刷可能領域と全ページの配置を確認しています")
        self.send("print_inspect", rows)

    def render(self, dpi):
        self.full,self.paint_area,_=self.layouts[self.layout_indices[self.index]]
        self.area=(self.paint_area.width(),self.paint_area.height())
        self.send("print_render", [self.rows_in_job[self.index]], dpi)

    def navigate(self, delta):
        if self.phase is not None or not self.plans:
            return
        index = self.index+delta
        if not 0 <= index < len(self.rows_in_job):
            return
        self.index = index
        self.preview_ok = False
        self.phase = "preview"
        self.preview.clear()
        self.preview.setText("描画中…")
        self.render(PREVIEW_DPI)

    def reply(self, response):
        if self.pending is None or response.get("id") != self.pending:
            return
        self.timer.stop()
        self.pending = None
        if response.get("status") != "ok":
            self.failed(response.get("message", "PDF処理に失敗しました"))
            return
        try:
            if self.phase == "inspect":
                self.plans = response["plans"]
                if len(self.plans) != len(self.rows_in_job):
                    raise RuntimeError("事前検査のページ数が一致しません")
                self.layout_indices=response.get("layout_indices",[0]*len(self.plans))
                if (len(self.layout_indices)!=len(self.plans) or any(
                        type(i) is not int or not 0<=i<len(self.layouts) for i in self.layout_indices)):
                    raise RuntimeError("事前検査の用紙方向が不正です")
                if len(set(self.layout_indices))>1 and self.duplex!=QPrinter.DuplexMode.DuplexNone:
                    raise RuntimeError("縦横混在の自動方向は片面印刷で使用してください")
                self.phase = "preview"
                self.render(PREVIEW_DPI)
                return
            if self.phase not in ("preview", "print"):
                return
            rect = response["rect"]
            if len(rect) != 4 or not all(isclose(a, b, abs_tol=0.01) for a, b in zip(rect, self.plans[self.index])):
                raise RuntimeError("事前検査と描画の配置が一致しません")
            image = raster_image(response["image"])
            if self.phase == "preview":
                sheet = paint_preview(self.full, self.paint_area, rect, image,
                    self.printer.colorMode() == QPrinter.ColorMode.GrayScale)
                self.preview.setPixmap(QPixmap.fromImage(sheet))
                self.preview_ok = True
                self.phase = None
                self.status.setText(f"編集後の {self.rows_in_job[self.index]+1} ページ / 対象 {len(self.rows_in_job)}枚。全ページ事前検査済み。")
                self.sync()
            else:
                self.spool(rect, image)
        except Exception as exc:
            self.failed(str(exc))

    def confirm(self):
        if self.phase is not None or not self.preview_ok or not self.plans or not self.printer_ready():
            return
        question = f"{self.printer.printerName()} に {len(self.rows_in_job)}ページ × {self.printer.copyCount()}部を送信します。よろしいですか？"
        if QMessageBox.question(self, "印刷の最終確認", question,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.index = 0
        self.printed = 0
        self.phase = "print"
        self.preview_ok = False
        self.status.setText("印刷用画像を準備中…")
        self.cancel_reason = ""
        self.job = SpoolThread(self.printer, len(self.rows_in_job))
        self.job.start()
        self.spool_timer.start()
        self.render(PRINT_DPI)

    def spool(self, rect, image):
        self.spool_since = monotonic()
        self.status.setText(f"プリンターに送信中 {self.index+1}/{len(self.rows_in_job)}ページ…")
        self.job.submit(rect, image, self.layouts[self.layout_indices[self.index]])
        self.sync()

    def poll_spool(self):
        if self.job is None:
            return
        while True:
            try:
                state, sent, detail = self.job.events.get_nowait()
            except Empty:
                if self.spool_since is not None and monotonic()-self.spool_since > 15:
                    self.status.setText("プリンタードライバーの応答待ちです。印刷キューを確認してください。中止は応答後に処理されます。")
                return
            self.printed = sent
            self.spool_since = None
            if state == "page":
                if self.phase == "print":
                    self.index += 1
                    self.status.setText("次の印刷用画像を準備中…")
                    self.render(PRINT_DPI)
                continue
            self.spool_timer.stop()
            self.job = None
            self.timer.stop()
            self.pending = None
            self.phase = None
            self.plans = None
            self.preview_ok = False
            if state == "done":
                self.window.statusBar().showMessage("印刷ジョブを送信しました（実際の排紙はプリンターで確認）")
                self.accept()
            else:
                self.preview.clear()
                self.preview.setText("処理を中止しました")
                message = detail or self.cancel_reason or "印刷を中止しました"
                self.status.setText(message+"。送信済みページが残る場合があります。印刷キューを確認してください。")
                self.sync()
            return

    def request_cancel(self, message):
        self.timer.stop()
        self.pending = None
        self.phase = "stopping"
        self.cancel_reason = str(message)
        self.job.cancelled.set()
        self.spool_since = monotonic()
        self.status.setText("中止を要求しました。ドライバーの応答を待っています。")
        self.sync()

    def stop_job(self):
        self.timer.stop()
        self.pending = None
        self.phase = None
        self.printed = 0
        self.plans = None
        self.preview_ok = False

    def failed(self, message):
        if self.job is not None:
            self.request_cancel(message)
            return
        self.stop_job()
        self.preview.clear()
        self.preview.setText("処理を中止しました")
        self.status.setText(str(message))
        self.sync()

    def reject(self):
        if self.job is not None:
            if self.phase != "stopping":
                self.request_cancel("印刷を中止しました")
            return
        self.stop_job()
        super().reject()

    def closeEvent(self, event):
        if self.job is not None:
            self.reject()
            event.ignore()
            return
        super().closeEvent(event)
