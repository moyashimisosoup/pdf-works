"""Standalone experimental Qt answer-sheet review tool (not main editor)."""
import multiprocessing as mp
from pathlib import Path
import threading

from PySide6.QtCore import Qt, QRectF, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMessageBox, QProgressBar, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from pdf_works.ui.widgets.combo_box import SoftComboBox
from pdf_works.ui.button_theme import BUTTON_STYLE
from pdf_works.core.smart_align.task import child
from pdf_works.core.smart_align.model_assets import bundled_model
from pdf_works.core.smart_align.number_text import parse_answer_number
from pdf_works.core.smart_align.manual import (CORRECTIONS, centered_matrix, corrected_matrix,
                                              moved_box, parameters)
from pdf_works.core.smart_align.ordering import AnswerGroup, plan_order
from pdf_works.core.smart_align.templates import load_template, save_template


class Job(QThread):
    result=Signal(object)
    error=Signal(str)
    progress=Signal(int,int)

    def __init__(self,action,args,parent=None):
        super().__init__(parent)
        self.action,self.args=action,args
        self.cancelled=threading.Event()

    def run(self):
        ctx=mp.get_context("spawn")
        receiver,sender=ctx.Pipe(duplex=False)
        process=ctx.Process(target=child,args=(sender,self.action,self.args))
        started=False
        try:
            process.start()
            started=True
            sender.close()
            while True:
                if self.cancelled.is_set() and self.action not in ("export","sort_export"):
                    return
                if receiver.poll(.10):
                    kind,value=receiver.recv()
                    if kind=="progress":
                        self.progress.emit(*value)
                    elif kind=="result":
                        self.result.emit(value)
                        return
                    elif kind=="error":
                        self.error.emit(value)
                        return
                elif not process.is_alive():
                    self.error.emit("処理プロセスが終了しました。")
                    return
        except (EOFError,OSError,ValueError,RuntimeError) as exc:
            self.error.emit(str(exc))
        finally:
            sender.close()
            receiver.close()
            if started:
                process.join(.3)
                if process.is_alive():
                    process.terminate()
                    process.join(2)
                process.close()


_unfinished=set()


def release(job):
    """Let go of an ended job before its window can disappear.

    Qt crashes when a window is destroyed while one of its children still waits
    for deleteLater, so the job leaves the window first.
    """
    job.setParent(None)
    if job.wait(5000):
        job.deleteLater()
        return
    # A thread that still runs must outlive the window.
    _unfinished.add(job)
    job.finished.connect(lambda:(_unfinished.discard(job),job.deleteLater()))


def to_image(data):
    if data is None:
        return QImage()
    return QImage(data["samples"],data["width"],data["height"],data["width"],
                  QImage.Format.Format_Grayscale8).copy()


class Canvas(QWidget):
    selected=Signal(object)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.image=QImage()
        self.overlay=QImage()
        self.roi=None
        self.anchors=[]
        self.start=None
        self.end=None
        self.selectable=False
        self.setMinimumSize(260,340)

    def set_image(self,data,overlay=None):
        self.image=to_image(data)
        self.overlay=to_image(overlay)
        self.update()

    def area(self):
        if self.image.isNull():
            return QRectF()
        s=min((self.width()-12)/self.image.width(),(self.height()-12)/self.image.height())
        w,h=self.image.width()*s,self.image.height()*s
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)

    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#e5e5e5"))
        area=self.area()
        if area.isEmpty():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(area,self.image)
        if not self.overlay.isNull():
            p.setOpacity(.5)
            p.drawImage(area,self.overlay)
            p.setOpacity(1)
        for rect,color in [(r,"#27846b") for r in self.anchors]+([(self.roi,"#287ac3")] if self.roi else []):
            x,y,xx,yy=rect
            p.setPen(QPen(QColor(color),2))
            p.drawRect(QRectF(area.x()+x*area.width(),area.y()+y*area.height(),
                              (xx-x)*area.width(),(yy-y)*area.height()))
        if self.start is not None and self.end is not None:
            p.setPen(QPen(QColor("#287ac3"),2))
            p.drawRect(QRectF(self.start,self.end).normalized())

    def mousePressEvent(self,event):
        if self.selectable and event.button()==Qt.MouseButton.LeftButton and self.area().contains(event.position()):
            self.start=event.position()
            self.end=self.start
            self.update()

    def mouseMoveEvent(self,event):
        if self.start is not None:
            self.end=event.position()
            self.update()

    def mouseReleaseEvent(self,event):
        if self.start is None:
            return
        area=self.area()
        rect=QRectF(self.start,event.position()).normalized().intersected(area)
        self.start=self.end=None
        self.update()
        if rect.width()>=5 and rect.height()>=5:
            self.selected.emit(((rect.left()-area.left())/area.width(),
                                (rect.top()-area.top())/area.height(),
                                (rect.right()-area.left())/area.width(),
                                (rect.bottom()-area.top())/area.height()))


class Trial(QWidget):
    def __init__(self, parent=None, *, initial_scans=(), integrated=False):
        super().__init__(parent)
        self.integrated=integrated
        self.output_path=None
        self.setWindowTitle("PDF Works | 答案自動整列・試験版")
        self.setStyleSheet(BUTTON_STYLE)
        self.resize(1100,760)
        self.reference=None
        self.reference_sha=None
        self.scans=list(initial_scans)
        self.model_error = None
        try:
            self.model = bundled_model()
        except ValueError as exc:
            self.model = None
            self.model_error = str(exc)
        self.roi=None
        self.anchors=[]
        self.report=None
        self.reviews={}
        self.job=None
        self.preview=None
        self.preview_index=None
        self.anchor_accepted=False

        root=QVBoxLayout(self)
        bar=QHBoxLayout()
        self.ref_button=QPushButton("見本PDF")
        self.scan_button=QPushButton("答案PDF")
        self.model_button=QPushButton("認識モデル（任意）")
        self.analyze_button=QPushButton("解析")
        self.cancel_button=QPushButton("中止")
        for b in (self.ref_button,self.scan_button,self.model_button,self.analyze_button,self.cancel_button):
            bar.addWidget(b)
        if self.model:
            self.model_button.hide()
            model_label = QLabel("内蔵番号認識")
            model_label.setToolTip("手書き数字（0〜9）をローカルで認識します。全件確認が必要です。")
            bar.insertWidget(2, model_label)
        root.addLayout(bar)
        self.info=QLabel("答案PDFを引き継ぎました。未記入の見本PDFを選択してください。" if self.scans else "未記入の見本PDFを選択してください。")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        if self.model_error:
            self.info.setText(self.model_error + "（位置補正・番号手入力は利用可能）")
        root.addWidget(self.info)
        self.progress=QProgressBar()
        self.progress.setTextVisible(True)
        root.addWidget(self.progress)
        self.progress.hide()
        split=QSplitter()
        root.addWidget(split,1)
        left=QWidget()
        l=QVBoxLayout(left)
        l.addWidget(QLabel("見本・番号欄／基準点"))
        self.mode=SoftComboBox()
        self.mode.addItems(["番号欄を囲む","固定印刷部の基準点を追加"])
        l.addWidget(self.mode)
        self.reference_canvas=Canvas()
        self.reference_canvas.selectable=True
        l.addWidget(self.reference_canvas,1)
        self.clear_anchors=QPushButton("基準点を自動選択に戻す")
        self.accept_anchors=QCheckBox("固定印刷部分の基準点を確認した")
        l.addWidget(self.clear_anchors)
        l.addWidget(self.accept_anchors)
        templates=QHBoxLayout()
        self.load_template_button=QPushButton("設定読込")
        self.save_template_button=QPushButton("設定保存")
        templates.addWidget(self.load_template_button)
        templates.addWidget(self.save_template_button)
        l.addLayout(templates)
        split.addWidget(left)
        mid=QWidget()
        m=QVBoxLayout(mid)
        self.review_count=QLabel("答案一覧")
        m.addWidget(self.review_count)
        self.list=QListWidget()
        m.addWidget(self.list,1)
        self.sort_mode=SoftComboBox()
        self.sort_mode.addItems(["番号順（1枚＝1人）","元の順番のまま"])
        m.addWidget(self.sort_mode)
        self.correction=SoftComboBox()
        self.correction.addItems(["位置とサイズをそろえる","位置だけそろえる","サイズだけそろえる"])
        for row,tip in enumerate((
                "傾きと位置を直し、見本と同じ大きさにします。",
                "傾きと位置だけを直します。印刷や筆跡の大きさは変わりません。",
                "見本と同じ大きさにします。紙の向き（90度単位）は見本に合わせ、傾きと位置は変えません。")):
            self.correction.setItemData(row,tip,Qt.ItemDataRole.ToolTipRole)
        m.addWidget(self.correction)
        range_row=QHBoxLayout()
        range_row.addWidget(QLabel("番号範囲 1〜"))
        self.maximum=QSpinBox()
        self.maximum.setRange(1,9999)
        self.maximum.setValue(40)
        range_row.addWidget(self.maximum)
        m.addLayout(range_row)
        self.number_image=Canvas()
        self.number_image.setMinimumSize(120,75)
        self.number_image.setMaximumHeight(110)
        m.addWidget(QLabel("番号欄（補正後）"))
        m.addWidget(self.number_image)
        self.number=QLineEdit()
        self.number.setPlaceholderText("出席番号（12／十二）")
        m.addWidget(self.number)
        self.clipping=QCheckBox("用紙端の切落しを確認した")
        m.addWidget(self.clipping)
        self.manual_button=QPushButton("方向・位置を手動調整")
        m.addWidget(self.manual_button)
        self.confirm_button=QPushButton("確認して次へ")
        m.addWidget(self.confirm_button)
        self.save_button=QPushButton("補正済みPDFを保存")
        m.addWidget(self.save_button)
        self.open_output_button=QPushButton("保存したPDFを本体で開く")
        self.open_output_button.setVisible(integrated)
        self.open_output_button.clicked.connect(self.open_saved)
        m.addWidget(self.open_output_button)
        split.addWidget(mid)
        right=QWidget()
        r=QVBoxLayout(right)
        self.view_mode=SoftComboBox()
        self.view_mode.addItems(["補正後","補正前","見本と重ねる","番号欄を拡大"])
        r.addWidget(self.view_mode)
        self.review_canvas=Canvas()
        r.addWidget(self.review_canvas,1)
        self.status=QLabel("未解析")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        r.addWidget(self.status)
        split.addWidget(right)
        split.setSizes([350,230,460])
        self.ref_button.clicked.connect(self.choose_reference)
        self.scan_button.clicked.connect(self.choose_scans)
        self.model_button.clicked.connect(self.choose_model)
        self.analyze_button.clicked.connect(self.start_analysis)
        self.cancel_button.clicked.connect(self.cancel)
        self.reference_canvas.selected.connect(self.select_rect)
        self.clear_anchors.clicked.connect(self.reset_anchors)
        self.load_template_button.clicked.connect(self.load_settings)
        self.save_template_button.clicked.connect(self.save_settings)
        self.accept_anchors.toggled.connect(self.anchor_changed)
        self.list.currentRowChanged.connect(self.load_page)
        self.view_mode.currentIndexChanged.connect(self.draw_review)
        self.manual_button.clicked.connect(self.manual)
        self.confirm_button.clicked.connect(self.confirm)
        self.number.returnPressed.connect(self.confirm)
        self.number.textEdited.connect(self.invalidate_current_review)
        self.clipping.clicked.connect(self.invalidate_current_review)
        self.save_button.clicked.connect(self.save)
        self.sort_mode.currentIndexChanged.connect(self.clear_reviews)
        self.correction.currentIndexChanged.connect(self.change_correction)
        self.maximum.valueChanged.connect(self.clear_reviews)
        self.update_controls()

    def launch(self,action,args,callback):
        if self.job:
            return
        job=Job(action,args,self)
        self.job=job
        self.pending_result=None
        self.pending_error=None
        job.result.connect(self.store_result)
        job.error.connect(self.store_error)
        job.progress.connect(self.on_progress)
        job.finished.connect(lambda:self.finish(job,callback))
        self.progress.setRange(0,0)
        self.progress.show()
        self.update_controls()
        job.start()

    def store_result(self,result):
        self.pending_result=result

    def store_error(self,message):
        self.pending_error=message

    def on_progress(self,done,total):
        self.progress.setRange(0,total)
        self.progress.setValue(done)

    def finish(self,job,callback):
        if self.job is not job:
            return
        self.job=None
        self.progress.hide()
        if self.pending_error:
            self.status.setText(self.pending_error)
        elif job.cancelled.is_set():
            self.status.setText("処理を中止しました。")
        elif self.pending_result is not None:
            callback(self.pending_result)
        release(job)
        self.update_controls()

    def cancel(self):
        if self.job and self.job.action!="export":
            self.job.cancelled.set()

    def update_controls(self):
        idle=self.job is None
        for widget in (self.ref_button,self.scan_button,self.model_button,self.mode,
                       self.reference_canvas,self.clear_anchors,self.list,self.sort_mode,
                       self.correction,self.maximum,self.view_mode):
            widget.setEnabled(idle)
        self.analyze_button.setEnabled(idle and bool(self.reference and self.reference_sha and self.scans)
                                      and len(self.anchors) in (0,4,5,6,7,8,9,10,11,12)
                                      and (self.roi is not None or self.sort_mode.currentIndex()==1))
        self.cancel_button.setEnabled(not idle and self.job.action!="export")
        self.accept_anchors.setEnabled(idle and self.report is not None)
        self.load_template_button.setEnabled(idle and bool(self.reference_sha))
        self.save_template_button.setEnabled(idle and bool(self.reference_sha) and
                                             (self.anchor_accepted or len(self.anchors) in (0,*range(4,13))))
        viewed=idle and self.preview is not None and self.preview_index==self.list.currentRow()
        ready=viewed and self.preview["corrected"] is not None and self.anchor_accepted
        self.number.setEnabled(ready and self.sort_mode.currentIndex()==0)
        self.clipping.setEnabled(ready and self.preview["paper_clipping"])
        self.confirm_button.setEnabled(ready)
        self.manual_button.setEnabled(idle and self.report is not None and self.list.currentRow()>=0)
        self.save_button.setEnabled(idle and self.report is not None and self.anchor_accepted
                                    and len(self.reviews)==len(self.report["pages"]))
        self.open_output_button.setEnabled(idle and bool(self.output_path))
        self.review_count.setText(f"確認 {len(self.reviews)} / {len(self.report['pages'])}"
                                  if self.report else "答案一覧")

    def invalidate(self):
        self.output_path=None
        self.report=None
        self.reviews={}
        self.preview=None
        self.preview_index=None
        self.anchor_accepted=False
        self.accept_anchors.setChecked(False)
        self.list.clear()
        self.review_canvas.set_image(None)
        self.number_image.set_image(None)
        self.reference_canvas.anchors=list(self.anchors)
        self.reference_canvas.update()
        self.update_controls()

    def choose_reference(self):
        path,_=QFileDialog.getOpenFileName(self,"未記入の見本PDF","","PDF (*.pdf)")
        if path:
            self.set_reference(path)

    def set_reference(self,path):
        self.reference=path
        self.reference_sha=None
        self.roi=None
        self.anchors=[]
        self.reference_canvas.roi=None
        self.reference_canvas.set_image(None)
        self.invalidate()
        self.launch("reference",{"path":path},self.reference_loaded)

    def reference_loaded(self,data):
        self.reference_sha=data["sha256"]
        self.reference_canvas.set_image(data["image"])
        self.info.setText("見本："+Path(self.reference).name+" ｜番号欄の内側をドラッグ")

    def choose_scans(self):
        paths,_=QFileDialog.getOpenFileNames(self,"答案PDF（同一書式）","","PDF (*.pdf)")
        if paths:
            self.scans=paths
            self.invalidate()
            self.info.setText(f"答案PDF：{len(paths)}ファイル。見本上で番号欄を指定してください。")

    def choose_model(self):
        path,_=QFileDialog.getOpenFileName(self,"検証済みMNIST-12モデルを指定","","ONNX (*.onnx)")
        if path:
            self.model=path
            self.invalidate()
            self.info.setText("認識モデル指定済み（解析時にハッシュ検証）")

    def select_rect(self,rect):
        if self.mode.currentIndex()==0:
            self.roi=rect
            self.reference_canvas.roi=rect
        elif len(self.anchors)<12:
            self.anchors.append(rect)
        self.invalidate()

    def reset_anchors(self):
        self.anchors=[]
        self.invalidate()

    def load_settings(self):
        path,_=QFileDialog.getOpenFileName(self,"同じ見本の設定を読み込む","","JSON (*.json)")
        if not path:
            return
        try:
            data=load_template(path,self.reference_sha)
        except (OSError,ValueError,TypeError) as exc:
            self.status.setText(f"設定を読込できません：{exc}")
            return
        self.roi=data["roi"]
        self.anchors=list(data["anchors"])
        self.reference_canvas.roi=self.roi
        self.invalidate()
        self.info.setText("設定を読み込みました。基準点と番号欄を確認して解析してください。")

    def save_settings(self):
        anchors=list(self.anchors)
        if self.anchor_accepted and self.report:
            anchors=list(self.reference_canvas.anchors)
        path,_=QFileDialog.getSaveFileName(self,"見本・番号欄の設定を新規保存","","JSON (*.json)")
        if not path:
            return
        try:
            save_template(path,self.reference_sha,self.roi,anchors)
        except (OSError,ValueError,TypeError) as exc:
            self.status.setText(f"設定を保存できません：{exc}")
            return
        self.status.setText("設定を保存しました。答案・番号・画像は含みません。")

    def start_analysis(self):
        if not self.analyze_button.isEnabled():
            return
        self.invalidate()
        self.launch("analyze",dict(reference_path=self.reference,scan_paths=self.scans,
                    reference_sha256=self.reference_sha,anchors=self.anchors or None,
                    number_roi=self.roi,model=self.model),self.analysis_loaded)

    def apply_correction(self,page):
        """Derive the placement from the full match; no new analysis is needed."""
        matched=page.get("matched_matrix")
        if matched is None:
            return
        h,w=self.report["reference_shape"]
        size=self.report["reference_size_points"]
        boxes=self.report["anchors_pixels"]
        focus=(sum(b[0]+b[2] for b in boxes)/len(boxes)/2/w*size[0],
               sum(b[1]+b[3] for b in boxes)/len(boxes)/2/h*size[1])
        page["display_points_matrix"]=corrected_matrix(
            matched,CORRECTIONS[self.correction.currentIndex()],page["source_size_points"],size,focus)

    def change_correction(self,*_):
        self.clear_reviews()
        if self.report is None:
            return
        for page in self.report["pages"]:
            self.apply_correction(page)
        self.load_page(self.list.currentRow())

    def analysis_loaded(self,report):
        self.report=report
        for page in report["pages"]:
            page["matched_matrix"]=page["display_points_matrix"]
            self.apply_correction(page)
        h,w=report["reference_shape"]
        self.reference_canvas.anchors=[(x/w,y/h,xx/w,yy/h) for x,y,xx,yy in report["anchors_pixels"]]
        self.reference_canvas.update()
        self.list.blockSignals(True)
        self.list.clear()
        for i,_ in enumerate(report["pages"]):
            self.list.addItem(self.row_text(i))
        self.list.blockSignals(False)
        self.status.setText("緑枠の固定印刷部分を確認してください。")
        self.list.setCurrentRow(0)

    def row_text(self,index):
        p=self.report["pages"][index]
        n=(p.get("number") or {}).get("text") or "?"
        review=self.reviews.get(index)
        if review:
            n=str(review.get("number") or "—")
        mark="✓" if review else "・"
        if p["registration"]["reason"] not in ("proposal","manual_proposal"):
            mark="!"
        return f"{mark} {p['source']}-{p['page']}  番号 {n}"

    def refresh_rows(self):
        if self.report:
            for i in range(self.list.count()):
                self.list.item(i).setText(self.row_text(i))

    def anchor_changed(self,value):
        self.anchor_accepted=bool(value and self.report)
        if not value:
            self.reviews.clear()
            self.refresh_rows()
        self.update_controls()
        if value and self.number.isEnabled():
            self.number.setFocus()
            self.number.selectAll()

    def invalidate_current_review(self,*_):
        self.reviews.pop(self.list.currentRow(),None)
        self.refresh_rows()
        self.update_controls()

    def clear_reviews(self,*_):
        self.reviews.clear()
        self.refresh_rows()
        self.update_controls()

    def load_page(self,index):
        if self.job or self.report is None or not 0<=index<len(self.report["pages"]):
            return
        self.preview=None
        self.preview_index=None
        self.review_canvas.set_image(None)
        self.number_image.set_image(None)
        self.clipping.setChecked(False)
        p=self.report["pages"][index]
        self.number.setText(str(self.reviews.get(index,{}).get("number") or
                                (p.get("number") or {}).get("text") or ""))
        self.launch("preview",dict(reference_path=self.reference,scan_paths=self.scans,
                    report=self.report,source=p["source"],page=p["page"]),
                    lambda data:self.preview_loaded(index,data))

    def preview_loaded(self,index,data):
        self.preview=data
        self.preview_index=index
        self.draw_review()
        self.number_image.image=self.number_crop()
        self.number_image.update()
        if data["unsupported_features"]:
            self.status.setText("注釈・フォーム等があり、出力できません。")
        elif data["corrected"] is None:
            self.status.setText("自動補正不能。手動調整を使用してください。")
        elif data["paper_clipping"]:
            self.status.setText("用紙端が切れます。補正後の解答が欠けていないか確認してください。")
        else:
            self.status.setText("補正後の紙面と番号を確認してください。")
        self.clipping.setChecked(bool(self.reviews.get(index,{}).get("allow_paper_clipping")))
        if self.anchor_accepted and self.sort_mode.currentIndex()==0 and data["corrected"] is not None:
            self.number.setEnabled(True)
            self.number.setFocus()
            self.number.selectAll()

    def shown_roi(self):
        """The number box on the corrected page, wherever the correction left it."""
        page=self.report["pages"][self.preview_index] if self.report else {}
        if self.roi is None or page.get("matched_matrix") is None:
            return self.roi
        return moved_box(self.roi,page["matched_matrix"],page["display_points_matrix"],
                         self.report["reference_size_points"])

    def number_crop(self):
        if not self.preview or self.roi is None or self.preview["corrected"] is None:
            return QImage()
        image=to_image(self.preview["corrected"])
        x,y,xx,yy=self.shown_roi()
        w,h=image.width(),image.height()
        return image.copy(int(x*w),int(y*h),max(1,round((xx-x)*w)),
                          max(1,round((yy-y)*h)))

    def draw_review(self,*_):
        if not self.preview:
            return
        mode=self.view_mode.currentIndex()
        if mode==3 and self.roi and self.preview["corrected"] is not None:
            self.review_canvas.image=self.number_crop()
            self.review_canvas.overlay=QImage()
            self.review_canvas.roi=None
            self.review_canvas.update()
            return
        self.review_canvas.set_image(self.preview["before"] if mode==1 or self.preview["corrected"] is None else self.preview["corrected"],
             self.preview["reference"] if mode==2 else None)
        self.review_canvas.roi=self.shown_roi() if mode!=1 and self.preview["corrected"] is not None else None
        self.review_canvas.update()

    def manual(self):
        index=self.list.currentRow()
        if not self.manual_button.isEnabled():
            return
        p=self.report["pages"][index]
        size=p["source_size_points"]
        ref=self.report["reference_size_points"]
        values=parameters(p["display_points_matrix"],size,ref) if p["display_points_matrix"] else (0,100,0,0)
        dialog=QDialog(self)
        dialog.setWindowTitle("手動補正・用紙中央基準")
        form=QFormLayout(dialog)
        controls=[]
        for label,lo,hi,value in zip(("時計回り角度","倍率 %","X mm（右）","Y mm（下）"),
                                     (-360,25,-100,-100),(360,400,100,100),values):
            spin=QDoubleSpinBox()
            spin.setRange(lo,hi)
            spin.setDecimals(2)
            spin.setValue(value)
            controls.append(spin)
            form.addRow(label,spin)
        # Only the part chosen in the list can be changed here.
        correction=CORRECTIONS[self.correction.currentIndex()]
        if correction=="position":
            controls[1].setValue(100)
            controls[1].setEnabled(False)
        elif correction=="size":
            controls[0].setDecimals(0)
            controls[0].setSingleStep(90)
            form.labelForField(controls[0]).setText("時計回り角度（90度単位）")
            for spin in controls[2:]:
                spin.setValue(0)
                spin.setEnabled(False)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            p["matched_matrix"]=centered_matrix(size,ref,*(s.value() for s in controls))
            self.apply_correction(p)
            p["registration"]["reason"]="manual_proposal"
            p["number"]=None
            self.reviews.pop(index,None)
            self.refresh_rows()
            self.load_page(index)

    def confirm(self):
        if not self.confirm_button.isEnabled():
            return
        index=self.list.currentRow()
        if self.preview["paper_clipping"] and not self.clipping.isChecked():
            self.status.setText("切落しの確認が必要です。")
            return
        n=None
        if self.sort_mode.currentIndex()==0:
            value=self.number.text().strip()
            try:
                n = parse_answer_number(value, maximum=self.maximum.value())
            except ValueError:
                self.status.setText("有効な番号を入力してください（例：12、十二、３）。")
                return
        p=self.report["pages"][index]
        self.reviews[index]={"source":p["source"],"page":p["page"],"confirmed":True,
                             "allow_paper_clipping":self.clipping.isChecked(),"number":n}
        self.refresh_rows()
        remaining=[i for i in range(len(self.report["pages"])) if i not in self.reviews]
        if remaining:
            self.list.setCurrentRow(next((i for i in remaining if i>index),remaining[0]))
        else:
            self.status.setText("全ページ確認済み。保存できます。")
        self.update_controls()

    def save(self):
        if not self.save_button.isEnabled():
            return
        reviews=[self.reviews[i] for i in range(len(self.report["pages"]))]
        if self.sort_mode.currentIndex()==0:
            groups=[AnswerGroup((str(i),),r["number"],True) for i,r in enumerate(reviews)]
            order,issues=plan_order(groups,maximum=self.maximum.value())
            if issues:
                self.status.setText("番号の重複・範囲外を修正してください。")
                self.list.setCurrentRow(issues[0][0])
                return
            reviews=[reviews[int(i)] for i in order]
        proposal=Path(self.scans[0]).with_name(Path(self.scans[0]).stem+"_aligned.pdf")
        dest,_=QFileDialog.getSaveFileName(self,"新しいPDFに保存",str(proposal),"PDF (*.pdf)")
        if dest:
            dest=str(Path(dest).with_suffix(".pdf")) if Path(dest).suffix.lower()!=".pdf" else dest
            if Path(dest).resolve()==Path(self.reference).resolve():
                self.status.setText("見本PDFには上書きできません。")
                return
            if QMessageBox.question(self,"保存確認",f"{self.correction.currentText()}：{len(reviews)}ページを別名保存します。原本は変更しません。",
                                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
                return
            self.launch("export",dict(reference_path=self.reference,scan_paths=self.scans,
                        report=self.report,reviews=reviews,destination=dest),
                        lambda result:self.saved(dest,result))

    def saved(self,dest,result):
        self.output_path=dest
        self.status.setText(f"保存完了：{result['pages']}ページ")

    def open_saved(self):
        if self.integrated and self.job is None and self.output_path:
            self.parentWidget().accept_output(self.output_path)

    def closeEvent(self,event):
        if self.job:
            if self.job.action!="export":
                self.cancel()
            event.ignore()
            self.status.setText("処理終了後に閉じてください。")
        else:
            event.accept()


def main():
    mp.freeze_support()
    app=QApplication([])
    window=Trial()
    window.show()
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
