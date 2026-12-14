"""Source-only first wizard increment; existing correction trial remains intact."""
import multiprocessing as mp
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen, QShortcut, QKeySequence
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QProgressBar, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .smart_align_trial import Canvas, Job
from .button_theme import BUTTON_STYLE
from ..core.smart_align.model_assets import bundled_model
from ..core.smart_align.number_text import parse_answer_number
from ..core.smart_align.ordering import AnswerGroup, plan_order


class BoxCanvas(Canvas):
    def __init__(self):
        super().__init__()
        self.boxes = []
        self.selectable = True
        self.manual = False
        self.hover = None
        self.setMouseTracking(True)

    def hit(self, pos):
        area = self.area()
        if area.isEmpty() or not area.contains(pos):
            return None
        x,y = (pos.x()-area.x())/area.width(), (pos.y()-area.y())/area.height()
        found = [r for r in self.boxes if r[0]<=x<=r[2] and r[1]<=y<=r[3]]
        return min(found, key=lambda r:(r[2]-r[0])*(r[3]-r[1])) if found else None

    def mousePressEvent(self,event):
        if self.manual:
            super().mousePressEvent(event)
        elif event.button()==Qt.MouseButton.LeftButton:
            rect = self.hit(event.position())
            if rect is not None:
                self.selected.emit(rect)

    def mouseMoveEvent(self,event):
        if self.manual:
            super().mouseMoveEvent(event)
        else:
            self.hover = self.hit(event.position())
            self.update()

    def leaveEvent(self,event):
        self.hover = None
        self.update()
        super().leaveEvent(event)

    def paintEvent(self,event):
        super().paintEvent(event)
        area = self.area()
        if area.isEmpty():
            return
        painter = QPainter(self)
        for rect in self.boxes:
            x,y,xx,yy = rect
            painter.setPen(QPen(QColor("#726A95" if rect==self.hover else "#A0C1B8"),
                                3 if rect==self.hover else 1))
            painter.drawRect(QRectF(area.x()+x*area.width(),area.y()+y*area.height(),
                                    (xx-x)*area.width(),(yy-y)*area.height()))


class Wizard(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Works | 答案整列（新UI評価版）")
        self.setStyleSheet(BUTTON_STYLE)
        self.resize(1050,740)
        self.paths=[]; self.report=None; self.roi=None; self.history=[]
        self.results=[]; self.reviews={}; self.index=0; self.job=None
        self.review_ready=False; self.output_path=None
        try:
            self.model=bundled_model()
        except ValueError:
            self.model=None
        self.setAcceptDrops(True)
        root=QVBoxLayout(self)
        self.steps=QLabel()
        root.addWidget(self.steps)
        self.stack=QStackedWidget()
        root.addWidget(self.stack,1)

        first=QWidget(); layout=QVBoxLayout(first)
        layout.addWidget(QLabel("答案PDFを取り込んでください（同一書式・1ページ1人）"))
        self.files=QListWidget(); layout.addWidget(self.files,1)
        add=QPushButton("PDFを追加 / ここへドロップ")
        add.clicked.connect(self.choose_files); layout.addWidget(add)
        remove=QPushButton("選択したファイルを除外")
        remove.clicked.connect(self.remove_file); layout.addWidget(remove)
        self.sort=QCheckBox("並べ替え：出席番号順に並べる"); self.sort.setChecked(True)
        self.position=QCheckBox("位置補正：ずれや傾きをそろえる（次期実装）")
        self.size=QCheckBox("サイズ補正：印刷枠の大きさをそろえる（次期実装）")
        for box in (self.sort,self.position,self.size):
            layout.addWidget(box); box.toggled.connect(self.controls)
        self.stack.addWidget(first)

        second=QWidget(); layout=QVBoxLayout(second)
        layout.addWidget(QLabel("出席番号欄をクリックしてください。枠が見つからなければ手動指定。"))
        row=QHBoxLayout(); self.canvas=BoxCanvas(); row.addWidget(self.canvas,3)
        side=QVBoxLayout(); side.addWidget(QLabel("選んだ番号欄"))
        self.crop=Canvas(); self.crop.setMinimumSize(120,100); side.addWidget(self.crop,1)
        self.manual_mode=QCheckBox("手動で囲む"); self.manual_mode.toggled.connect(self.set_manual)
        side.addWidget(self.manual_mode)
        self.clear=QPushButton("解除"); self.clear.clicked.connect(lambda:self.set_roi(None)); side.addWidget(self.clear)
        self.undo=QPushButton("元に戻す"); self.undo.clicked.connect(self.undo_roi); side.addWidget(self.undo)
        self.maximum=QSpinBox(); self.maximum.setRange(1,9999); self.maximum.setValue(40)
        side.addWidget(QLabel("番号範囲 1〜")); side.addWidget(self.maximum)
        self.model_button=QPushButton("数字認識モデルを指定（任意）")
        self.model_button.clicked.connect(self.choose_model); side.addWidget(self.model_button)
        self.model_label=QLabel("内蔵数字モデルあり" if self.model else "モデルなし：手入力で整列")
        self.model_label.setWordWrap(True); side.addWidget(self.model_label)
        row.addLayout(side,1); layout.addLayout(row,1)
        self.canvas.selected.connect(self.set_roi)
        self.shortcut=QShortcut(QKeySequence("Ctrl+Z"),self); self.shortcut.activated.connect(self.undo_roi)
        self.stack.addWidget(second)

        third=QWidget(); layout=QVBoxLayout(third)
        self.review_label=QLabel("番号の候補を必ず目で確認してください。"); layout.addWidget(self.review_label)
        row=QHBoxLayout(); self.review_canvas=Canvas(); row.addWidget(self.review_canvas,3)
        side=QVBoxLayout(); self.review_crop=Canvas(); self.review_crop.setMinimumSize(120,100)
        side.addWidget(self.review_crop,1)
        self.number=QLineEdit(); self.number.setPlaceholderText("番号（12 / 十二）")
        self.number.returnPressed.connect(self.confirm); side.addWidget(self.number)
        self.confirm_button=QPushButton("確認して次へ"); self.confirm_button.clicked.connect(self.confirm)
        side.addWidget(self.confirm_button)
        self.page_list=QListWidget(); self.page_list.currentRowChanged.connect(self.review_page)
        side.addWidget(self.page_list,2); row.addLayout(side,1); layout.addLayout(row,1)
        self.stack.addWidget(third)

        fourth=QWidget(); layout=QVBoxLayout(fourth)
        self.summary=QLabel(); self.summary.setWordWrap(True); layout.addWidget(self.summary)
        row=QHBoxLayout(); l=QVBoxLayout(); r=QVBoxLayout()
        l.addWidget(QLabel("元の順序")); r.addWidget(QLabel("並べ替え後"))
        self.before=QListWidget(); self.after=QListWidget()
        l.addWidget(self.before); r.addWidget(self.after); row.addLayout(l); row.addLayout(r)
        layout.addLayout(row,1); self.stack.addWidget(fourth)

        self.info=QLabel(); self.info.setWordWrap(True); root.addWidget(self.info)
        self.progress=QProgressBar(); self.progress.hide(); root.addWidget(self.progress)
        nav=QHBoxLayout()
        self.back=QPushButton("← 戻る"); self.back.clicked.connect(self.go_back)
        self.cancel=QPushButton("処理を中止"); self.cancel.clicked.connect(self.cancel_job)
        self.next=QPushButton("次へ →"); self.next.clicked.connect(self.go_next)
        nav.addWidget(self.back); nav.addWidget(self.cancel); nav.addStretch(); nav.addWidget(self.next)
        root.addLayout(nav)
        self.number.textEdited.connect(self.invalidate_review)
        self.stage(0)

    def stage(self,index):
        self.stack.setCurrentIndex(index)
        self.info.setText("")
        self.controls()

    def controls(self,*_):
        index=self.stack.currentIndex()
        names=["取り込み","番号欄","解析・確認","並べ替え・保存"]
        self.steps.setText("   →   ".join(("✓ " if i<index else "● " if i==index else "")+
                           str(i+1)+" "+name for i,name in enumerate(names)))
        idle=self.job is None
        self.stack.setEnabled(idle)
        self.cancel.setVisible(not idle and self.job.action!="sort_export")
        self.back.setEnabled(idle and index>0)
        self.next.setText(("次へ →","解析する","並べ替えを確認 →","別名保存")[index])
        valid=(bool(self.paths) and self.sort.isChecked() and not self.position.isChecked() and not self.size.isChecked(),
               self.roi is not None and self.report is not None,
               self.report is not None and len(self.reviews)==len(self.report["pages"]),
               self.report is not None and self.order()[0] is not None and not self.output_path)[index]
        self.next.setEnabled(idle and valid)
        self.confirm_button.setEnabled(idle and self.review_ready)
        self.undo.setEnabled(idle and bool(self.history)); self.clear.setEnabled(idle and self.roi is not None)
        self.shortcut.setEnabled(idle and index==1)
        if index==0 and idle:
            if self.position.isChecked() or self.size.isChecked():
                self.info.setText("この先行評価版は並べ替えのみ対応。補正は従来の評価版をご利用ください。")
            elif not self.sort.isChecked():
                self.info.setText("作業を1つ以上選択してください。")
            else:
                self.info.setText("答案だけで作業できます。見本PDFは不要です。")

    def choose_files(self):
        paths,_=QFileDialog.getOpenFileNames(self,"答案PDF","","PDF (*.pdf)")
        self.add_paths(paths)

    def add_paths(self,paths):
        if self.job or self.stack.currentIndex()!=0:
            return
        self.paths=list(dict.fromkeys(self.paths+[str(Path(p)) for p in paths]))
        self.files.clear(); self.files.addItems(self.paths)
        self.report=None; self.roi=None; self.history=[]; self.reviews={}; self.output_path=None
        self.controls()

    def remove_file(self):
        i=self.files.currentRow()
        if i>=0:
            self.paths.pop(i); self.add_paths([])

    def dragEnterEvent(self,event):
        if self.stack.currentIndex()==0 and not self.job and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self,event):
        self.add_paths([u.toLocalFile() for u in event.mimeData().urls()
                        if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower()==".pdf"])
        event.acceptProposedAction()

    def choose_model(self):
        path,_=QFileDialog.getOpenFileName(self,"検証済みMNIST-12モデル（任意）","","ONNX (*.onnx)")
        if path:
            self.model=path; self.model_label.setText("数字モデル指定済み（解析時に検証）")

    def set_manual(self,value):
        self.canvas.manual=value

    def set_roi(self,rect):
        if rect==self.roi or self.job:
            return
        self.history.append(self.roi); self.roi=rect; self.draw_roi()

    def undo_roi(self):
        if self.history and not self.job and self.stack.currentIndex()==1:
            self.roi=self.history.pop(); self.draw_roi()

    def draw_roi(self):
        self.canvas.roi=self.roi; self.canvas.update()
        if self.roi and not self.canvas.image.isNull():
            x,y,xx,yy=self.roi; w,h=self.canvas.image.width(),self.canvas.image.height()
            self.crop.image=self.canvas.image.copy(int(x*w),int(y*h),max(1,round((xx-x)*w)),max(1,round((yy-y)*h)))
        else:
            self.crop.set_image(None)
        self.crop.update(); self.reviews={}; self.output_path=None; self.controls()

    def launch(self,action,args,callback):
        if self.job:
            return
        job=Job(action,args,self); self.job=job
        self.pending=None; self.error=None
        job.result.connect(self.store_result); job.error.connect(self.store_error)
        job.progress.connect(self.on_progress); job.finished.connect(lambda:self.finished(job,callback))
        self.progress.setRange(0,0); self.progress.show(); self.controls(); job.start()

    def store_result(self,value):
        self.pending=value

    def store_error(self,value):
        self.error=value

    def on_progress(self,done,total):
        self.progress.setRange(0,total); self.progress.setValue(done)

    def finished(self,job,callback):
        self.job=None; self.progress.hide(); job.deleteLater()
        if self.error:
            self.info.setText(self.error)
        elif job.cancelled.is_set():
            self.info.setText("中止しました。")
        elif self.pending is not None:
            callback(self.pending)
        self.controls()

    def cancel_job(self):
        if self.job and self.job.action!="sort_export":
            self.job.cancelled.set()

    def go_next(self):
        if not self.next.isEnabled():
            return
        index=self.stack.currentIndex()
        if index==0:
            self.launch("sort_inventory",{"scan_paths":self.paths},self.loaded)
        elif index==1:
            self.reviews={}; self.results=[]; self.output_path=None; self.review_ready=False
            self.page_list.clear(); self.review_canvas.set_image(None); self.review_crop.set_image(None)
            self.stage(2)
            self.launch("sort_analyze",dict(scan_paths=self.paths,report=self.report,roi=self.roi,model=self.model),self.analyzed)
        elif index==2:
            order,issues=self.order()
            if issues:
                self.info.setText("番号が重複しています。該当ページを修正してください。")
                return
            self.before.clear(); self.after.clear()
            for i in range(len(self.report["pages"])):
                self.before.addItem(self.row_text(i))
            for i in order:
                self.after.addItem(self.row_text(int(i)))
            self.summary.setText(f"確認済み {len(order)} ページ。紙面・倍率・向きは変更せず、順番のみ変更します。")
            self.stage(3)
        else:
            self.save()

    def loaded(self,report):
        self.report=report; self.history=[]; self.roi=None
        self.launch("sort_preview",dict(scan_paths=self.paths,report=report,index=0),self.setup_page)

    def setup_page(self,data):
        self.canvas.set_image(data["image"]); self.canvas.boxes=data["boxes"]; self.canvas.hover=None
        self.stage(1); self.draw_roi()
        self.info.setText(f"{len(self.report['pages'])}ページを取り込みました。番号欄を指定してください。")

    def analyzed(self,results):
        self.results=results
        self.page_list.blockSignals(True); self.page_list.clear()
        for i in range(len(results)):
            self.page_list.addItem(self.row_text(i))
        self.page_list.blockSignals(False)
        self.page_list.setCurrentRow(0)

    def row_text(self,i):
        p=self.report["pages"][i]
        r=self.reviews.get(i)
        suggestion=self.results[i].get("text") if i<len(self.results) else None
        return f"{'✓' if r else '△'}  {p['source']}-{p['page']}   番号 {r['number'] if r else suggestion or '未確認'}"

    def review_page(self,index):
        if self.job or not 0<=index<len(self.results):
            return
        self.index=index; self.review_ready=False
        self.review_canvas.set_image(None); self.review_crop.set_image(None)
        self.number.clear()
        self.launch("sort_preview",dict(scan_paths=self.paths,report=self.report,index=index,roi=self.results[index].get("roi",self.roi)),self.preview_loaded)

    def preview_loaded(self,data):
        self.review_canvas.set_image(data["image"]); self.review_canvas.roi=self.results[self.index].get("roi",self.roi)
        self.review_canvas.update(); self.review_crop.set_image(data["crop"])
        r=self.reviews.get(self.index)
        self.number.setText(str(r["number"] if r else self.results[self.index].get("text") or ""))
        self.review_label.setText(f"答案 {self.index+1} / {len(self.results)}：番号を紙面で確認してください。欄がずれた場合も紙面全体から手入力できます。")
        self.review_ready=True; self.number.setFocus(); self.number.selectAll()

    def invalidate_review(self,*_):
        self.reviews.pop(self.index,None)
        if self.page_list.item(self.index):
            self.page_list.item(self.index).setText(self.row_text(self.index))
        self.controls()

    def confirm(self):
        if self.job or not self.review_ready or self.stack.currentIndex()!=2:
            return
        try:
            n=parse_answer_number(self.number.text().strip(),maximum=self.maximum.value())
        except ValueError:
            self.info.setText("番号を入力してください（例：12、十二）。"); return
        self.reviews[self.index]={"number":n,"confirmed":True}
        self.page_list.item(self.index).setText(self.row_text(self.index))
        remaining=[i for i in range(len(self.results)) if i not in self.reviews]
        if remaining:
            self.page_list.setCurrentRow(next((i for i in remaining if i>self.index),remaining[0]))
        else:
            self.info.setText("全ページ確認済み。並べ替え結果へ進んでください。")
        self.controls()

    def order(self):
        if not self.report:
            return None,()
        return plan_order([AnswerGroup((str(i),),self.reviews.get(i,{}).get("number"),i in self.reviews)
                           for i in range(len(self.report["pages"]))],maximum=self.maximum.value())

    def go_back(self):
        if self.job:
            return
        index=self.stack.currentIndex()
        if index==3:
            self.stage(2); self.output_path=None
        elif index==2:
            self.reviews={}; self.review_ready=False; self.stage(1)
        elif index==1:
            self.stage(0)

    def save(self):
        order,issues=self.order()
        if issues:
            return
        dest,_=QFileDialog.getSaveFileName(self,"新しいPDFに保存",str(Path(self.paths[0]).with_name(Path(self.paths[0]).stem+"_sorted.pdf")),"PDF (*.pdf)")
        if not dest:
            return
        if Path(dest).suffix.lower()!=".pdf":
            dest=str(Path(dest).with_suffix(".pdf"))
        if QMessageBox.question(self,"保存確認",f"{len(order)}ページを別名保存します。原本は変更しません。",
                                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            return
        self.launch("sort_export",dict(scan_paths=self.paths,report=self.report,
                    reviews=[self.reviews[i] for i in range(len(self.results))],
                    maximum=self.maximum.value(),destination=dest),lambda r:self.saved(dest,r))

    def saved(self,dest,result):
        self.output_path=dest; self.info.setText(f"保存完了：{result['pages']}ページ")

    def closeEvent(self,event):
        if self.job:
            self.cancel_job(); event.ignore(); self.info.setText("処理終了後に閉じてください。")
        else:
            event.accept()


def main():
    mp.freeze_support()
    app=QApplication([])
    window=Wizard(); window.show()
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
