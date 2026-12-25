"""Four steps that put answer sheets in number order.

The pages stay unchanged unless position or size correction is chosen.
"""
from collections import Counter
import multiprocessing as mp
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QShortcut, QKeySequence
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QProgressBar, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .smart_align_trial import Canvas, Job, release
from .button_theme import BUTTON_STYLE
from .dialog_theme import fit_to_screen
from ..core.smart_align.manual import centered_matrix, moved_box, parameters, place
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


WIZARD_STYLE = BUTTON_STYLE + """
QWidget#sortWizard { background:#FCFBF7; }
QWidget#sortWizard QLabel, QWidget#sortWizard QCheckBox { color:#351F39; }
QWidget#sortWizard QCheckBox:disabled { color:#99939D; }
QListWidget { background:#FFFFFF; color:#351F39; border:1px solid #D8D1DC; border-radius:8px; outline:none; }
QListWidget::item { padding:4px 6px; border-radius:6px; }
QListWidget::item:selected { background:#EEEAF4; color:#351F39; }
QLabel#steps { color:#726A95; }
"""
AHEAD, KEPT_IMAGES = 6, 16


def plain_error(text):
    """Worker errors arrive as "Type: message"; show only messages written for people."""
    kind, _, message = text.partition(": ")
    message = message if message else kind
    if any("\u3040" <= c <= "\u30ff" for c in message):
        return message
    return f"処理できませんでした（{kind}）。"


def number_ranges(numbers):
    """[2, 36, 37, 38] -> "2、36〜38"."""
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return "、".join(str(a) if a == b else f"{a}〜{b}" for a, b in runs)


def cut_image(image, rect):
    if rect is None or image.isNull():
        return type(image)()
    x,y,xx,yy = rect; w,h = image.width(), image.height()
    return image.copy(int(x*w),int(y*h),max(1,round((xx-x)*w)),max(1,round((yy-y)*h)))


class Wizard(QWidget):
    open_requested = Signal(str)

    def __init__(self, parent=None, *, initial_paths=(), integrated=False):
        super().__init__(parent)
        self.setWindowTitle("PDF Works | 答案を番号順に並べ替え")
        self.setObjectName("sortWizard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(WIZARD_STYLE)
        self.resize(1050,740)
        self.paths=[]; self.report=None; self.roi=None; self.history=[]
        self.results=[]; self.reviews={}; self.index=0; self.job=None
        self.review_ready=False; self.output_path=None
        self.previous={}; self.analyzed_key=None; self.analyzed_roi=None
        self.images={}; self.loader=None; self.loader_failed=False
        self.reference=None; self.base=None; self.alignment=None; self.placed=None; self.loader_placements=None
        self.integrated=integrated
        try:
            self.model=bundled_model()
        except ValueError:
            self.model=None
        self.setAcceptDrops(True)
        root=QVBoxLayout(self)
        self.steps=QLabel(); self.steps.setObjectName("steps")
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
        self.position=QCheckBox("位置補正：紙のずれと傾きを直す")
        self.size=QCheckBox("サイズ補正：印刷の大きさをそろえる")
        for box in (self.sort,self.position,self.size):
            layout.addWidget(box); box.toggled.connect(self.controls); box.toggled.connect(self.hint)
        self.base_row=QWidget(); row=QHBoxLayout(self.base_row); row.setContentsMargins(0,0,0,0)
        self.base_label=QLabel(); self.base_label.setWordWrap(True); row.addWidget(self.base_label,1)
        choose=QPushButton("見本PDFを選ぶ（任意）"); choose.clicked.connect(self.choose_reference); row.addWidget(choose)
        self.no_reference=QPushButton("見本を外す"); self.no_reference.clicked.connect(lambda:self.set_reference(None))
        row.addWidget(self.no_reference); layout.addWidget(self.base_row)
        self.stack.addWidget(first)

        second=QWidget(); layout=QVBoxLayout(second)
        layout.addWidget(QLabel("出席番号の欄をクリックしてください。枠が見つからないときは「手動で囲む」を使います。"))
        row=QHBoxLayout(); self.canvas=BoxCanvas(); row.addWidget(self.canvas,3)
        side=QVBoxLayout(); side.addWidget(QLabel("選んだ番号欄"))
        self.crop=Canvas(); self.crop.setMinimumSize(120,50); side.addWidget(self.crop,1)
        self.manual_mode=QCheckBox("手動で囲む"); self.manual_mode.toggled.connect(self.set_manual)
        side.addWidget(self.manual_mode)
        self.clear=QPushButton("解除"); self.clear.clicked.connect(lambda:self.set_roi(None)); side.addWidget(self.clear)
        self.undo=QPushButton("元に戻す"); self.undo.clicked.connect(self.undo_roi); side.addWidget(self.undo)
        self.maximum=QSpinBox(); self.maximum.setRange(1,9999); self.maximum.setValue(40)
        side.addWidget(QLabel("最後の出席番号")); side.addWidget(self.maximum)
        self.model_button=QPushButton("数字認識モデルを指定（任意）")
        self.model_button.clicked.connect(self.choose_model); side.addWidget(self.model_button)
        self.model_label=QLabel("数字を読み取って候補を出します" if self.model else "数字の読み取りなし：番号は手で入力します")
        self.model_label.setWordWrap(True); side.addWidget(self.model_label)
        row.addLayout(side,1); layout.addLayout(row,1)
        self.canvas.selected.connect(self.set_roi)
        self.shortcut=QShortcut(QKeySequence("Ctrl+Z"),self); self.shortcut.activated.connect(self.undo_roi)
        self.stack.addWidget(second)

        third=QWidget(); layout=QVBoxLayout(third)
        self.review_label=QLabel("番号の候補を必ず目で確認してください。"); layout.addWidget(self.review_label)
        row=QHBoxLayout(); self.review_canvas=Canvas(); row.addWidget(self.review_canvas,3)
        side=QVBoxLayout(); self.review_crop=Canvas(); self.review_crop.setMinimumSize(120,50)
        side.addWidget(self.review_crop,1)
        self.clipping=QCheckBox("用紙の外へ切れる部分を確認した"); self.clipping.clicked.connect(self.invalidate_review)
        self.clipping.hide(); side.addWidget(self.clipping)
        self.adjust=QPushButton("位置を手で直す"); self.adjust.clicked.connect(self.adjust_page); side.addWidget(self.adjust)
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
        layout.addLayout(row,1)
        self.open_button=QPushButton("保存したPDFを開く"); self.open_button.clicked.connect(self.open_saved)
        layout.addWidget(self.open_button); self.stack.addWidget(fourth)
        for canvas in (self.canvas,self.review_canvas):
            canvas.setMinimumSize(200,180)
        for box in (self.files,self.page_list,self.before,self.after):
            box.setMinimumHeight(60)

        self.info=QLabel(); self.info.setWordWrap(True); root.addWidget(self.info)
        self.progress=QProgressBar(); self.progress.hide(); root.addWidget(self.progress)
        nav=QHBoxLayout()
        self.back=QPushButton("← 戻る"); self.back.clicked.connect(self.go_back)
        self.cancel=QPushButton("処理を中止"); self.cancel.clicked.connect(self.cancel_job)
        self.next=QPushButton("次へ →"); self.next.clicked.connect(self.go_next)
        nav.addWidget(self.back); nav.addWidget(self.cancel); nav.addStretch(); nav.addWidget(self.next)
        root.addLayout(nav)
        self.next.setObjectName("primary")
        # Enter in the number field must not also press a button of the dialog.
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.number.textEdited.connect(self.invalidate_review)
        self.stage(0)
        self.add_paths(initial_paths)

    def stage(self,index):
        self.stack.setCurrentIndex(index)
        self.info.setText("")
        self.hint()
        self.controls()

    def hint(self,*_):
        if self.stack.currentIndex()==0 and self.job is None:
            self.info.setText(("並べ替えずに補正だけをするときは、「答案整列」の見本を使う画面で作業します。" if self.correction()
                               else "作業を選択してください。") if not self.sort.isChecked()
                              else "答案だけで作業できます。見本PDFは不要です。")

    def correction(self):
        """None, "both", "position" or "size"."""
        return {(True,True):"both",(True,False):"position",(False,True):"size"}.get(
            (self.position.isChecked(),self.size.isChecked()))

    def choose_reference(self):
        path,_=QFileDialog.getOpenFileName(self,"見本PDF（1ページ目を使います）","","PDF (*.pdf)")
        if path:
            self.set_reference(path)

    def set_reference(self,path):
        self.reference=path; self.controls()

    def controls(self,*_):
        index=self.stack.currentIndex()
        names=["取り込み","番号欄","解析・確認","並べ替え・保存"]
        self.steps.setText("   →   ".join(("✓ " if i<index else "● " if i==index else "")+
                           str(i+1)+" "+name for i,name in enumerate(names)))
        idle=self.job is None
        self.stack.setEnabled(idle)
        self.cancel.setVisible(not idle and self.job.action!="sort_export")
        self.back.setEnabled(idle and index>0)
        self.base_row.setVisible(self.correction() is not None); self.no_reference.setVisible(self.reference is not None)
        self.base_label.setText("基準：見本 "+Path(self.reference).name if self.reference else "基準：1枚目の答案")
        self.adjust.setVisible(self.alignment is not None); self.adjust.setEnabled(idle and self.review_ready)
        self.next.setText(("次へ →","解析する","並べ替えを確認 →","別名保存")[index])
        valid=(bool(self.paths) and self.sort.isChecked(),
               self.roi is not None and self.report is not None,
               self.report is not None and len(self.reviews)==len(self.report["pages"]),
               self.report is not None and self.order()[0] is not None)[index]
        self.next.setEnabled(idle and valid)
        self.confirm_button.setEnabled(idle and self.review_ready)
        self.undo.setEnabled(idle and bool(self.history)); self.clear.setEnabled(idle and self.roi is not None)
        self.shortcut.setEnabled(idle and index==1)
        self.open_button.setVisible(self.integrated and idle and self.output_path is not None)

    def choose_files(self):
        paths,_=QFileDialog.getOpenFileNames(self,"答案PDF","","PDF (*.pdf)")
        self.add_paths(paths)

    def add_paths(self,paths):
        if self.job or self.stack.currentIndex()!=0:
            return
        self.paths=list(dict.fromkeys(self.paths+[str(Path(p)) for p in paths]))
        self.files.clear(); self.files.addItems(self.paths)
        self.output_path=None
        self.hint(); self.controls()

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
            self.model=path; self.model_label.setText("数字認識モデルを指定しました（解析時に検証します）")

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
        self.crop.image=cut_image(self.canvas.image,self.roi)
        self.crop.update(); self.controls()

    def launch(self,action,args,callback):
        if self.job:
            return
        job=Job(action,args,self); self.job=job
        self.pending=None; self.error=None
        job.result.connect(self.store_result); job.error.connect(self.store_error)
        job.progress.connect(self.on_progress); job.finished.connect(lambda:self.finished(job,callback))
        self.info.setText("")
        self.progress.setRange(0,0); self.progress.show(); self.controls(); job.start()

    def store_result(self,value):
        self.pending=value

    def store_error(self,value):
        self.error=value

    def on_progress(self,done,total):
        self.progress.setRange(0,total); self.progress.setValue(done)

    def finished(self,job,callback):
        self.job=None; self.progress.hide(); release(job)
        if self.error:
            self.info.setText(plain_error(self.error))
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
            self.launch("sort_open",{"scan_paths":self.paths,"reference_path":self.sample()},self.loaded)
        elif index==1:
            if self.analyzed_key==self.analysis_key():
                again=self.correction()!=self.placed and self.place_pages()
                self.enter_review()
                if again:
                    self.info.setText("補正の内容を変えたので、もう一度確認してください。確認した番号は入力欄に残しています。")
            elif self.correction():
                self.launch("sort_align",dict(scan_paths=self.paths,report=self.report,roi=self.roi,model=self.model,
                                              reference_path=self.sample()),self.analyzed)
            else:
                self.launch("sort_analyze",dict(scan_paths=self.paths,report=self.report,roi=self.roi,model=self.model),self.analyzed)
        elif index==2:
            order,issues=self.order()
            if issues:
                self.explain_issues(issues)
                return
            self.before.clear(); self.after.clear()
            for i in range(len(self.report["pages"])):
                self.before.addItem(self.row_text(i))
            for i in order:
                self.after.addItem(self.row_text(int(i)))
            text=f"確認済み {len(order)} ページ。"+{
                None:"紙面・倍率・向きは変更せず、順番のみ変更します。","both":"順番と、紙の位置・大きさをそろえます。",
                "position":"順番と、紙の位置をそろえます。大きさは変えません。",
                "size":"順番と、印刷の大きさをそろえます。ずれと傾きは直しません。"}[self.placed]
            kept=[self.page_name(i) for i in range(len(self.results)) if self.unmatched(i)]
            if kept:
                text+=f"\n位置を合わせられず、元のまま保存するページ：{'、'.join(kept)}"
            missing=self.missing_numbers()
            if missing:
                text+=f"\n答案がない番号：{missing}（1〜{self.maximum.value()}のうち）"
            self.summary.setText(text)
            self.stage(3)
        else:
            self.save()

    def analysis_key(self):
        return self.roi,self.model,self.page_keys(self.report),self.correction() is not None,self.base

    def sample(self):
        return self.reference if self.correction() else None

    def unmatched(self,i):
        if self.alignment is None:
            return False
        page=self.alignment["pages"][i]
        return page["matched_matrix"] is None and not page.get("manual")

    def ask_again(self):
        """What was confirmed looks different now; keep the typed numbers."""
        asked=bool(self.reviews)
        self.previous.update({i:r["number"] for i,r in self.reviews.items()})
        self.reviews={}; self.images={}; self.output_path=None; self.index=0
        return asked

    def place_pages(self):
        self.placed=self.correction()
        for page in self.alignment["pages"]:
            page["manual"]=False
            place(self.alignment,page,self.placed)
        return self.ask_again()

    def number_box(self,i):
        """The number field on the page as shown."""
        if self.alignment is None:
            return self.results[i].get("roi",self.roi)
        page=self.alignment["pages"][i]
        if page["matched_matrix"] is None:
            return self.roi if page.get("manual") else None
        return moved_box(self.roi,page["matched_matrix"],page["display_points_matrix"],
                         self.alignment["reference_size_points"])

    def adjust_page(self):
        if self.job or not self.review_ready or self.alignment is None:
            return
        page=self.alignment["pages"][self.index]
        sizes=page["source_size_points"],self.alignment["reference_size_points"]
        dialog=QDialog(self); dialog.setWindowTitle("位置を手で直す"); form=QFormLayout(dialog); spins=[]
        for name,low,high,unit,value in zip(("右回りの角度","大きさ","右へ","下へ"),(-360,25,-100,-100),(360,400,100,100),
                                            ("°","%"," mm"," mm"),parameters(page["display_points_matrix"],*sizes)):
            spin=QDoubleSpinBox(); spin.setRange(low,high); spin.setDecimals(2); spin.setSuffix(unit); spin.setValue(value)
            form.addRow(name,spin); spins.append(spin)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
        accepted=dialog.exec()==QDialog.DialogCode.Accepted
        values=[s.value() for s in spins]; dialog.deleteLater()
        if accepted:
            self.set_placement(values)

    def set_placement(self,values):
        page=self.alignment["pages"][self.index]
        page["display_points_matrix"]=centered_matrix(page["source_size_points"],self.alignment["reference_size_points"],*values)
        page["manual"]=True
        done=self.reviews.pop(self.index,None)
        if done:
            self.previous[self.index]=done["number"]
        self.output_path=None; self.images.pop(self.index,None)
        self.refresh_rows(); self.review_page(self.index)

    @staticmethod
    def page_keys(report):
        return tuple((report["source_sha256"][p["source"]-1],p["page"]) for p in report["pages"])

    def loaded(self,data):
        """Keep what was entered for every page that is still there."""
        old,self.report=self.report,data["report"]
        keys=self.page_keys(self.report)
        if old is None or self.page_keys(old)!=keys:
            places={}
            for i,key in enumerate(self.page_keys(old) if old else ()):
                places.setdefault(key,[]).append(i)
            origin=[places[key].pop(0) if places.get(key) else None for key in keys]
            self.reviews={i:self.reviews[j] for i,j in enumerate(origin) if j in self.reviews}
            self.previous={i:self.previous[j] for i,j in enumerate(origin) if j in self.previous}
            self.results=[]; self.images={}; self.index=0; self.review_ready=False
            if old is None or old["pages"][0]["geometry"]!=self.report["pages"][0]["geometry"]:
                self.history=[]; self.roi=None
        base=self.report.get("reference_sha256")
        if base!=self.base:
            self.base=base; self.history=[]; self.roi=None
        preview=data["preview"]
        self.canvas.set_image(preview["image"]); self.canvas.boxes=preview["boxes"]; self.canvas.hover=None
        self.stage(1); self.draw_roi()
        self.info.setText(f"{len(keys)}ページを取り込みました。"+
                          ("番号欄を確かめてください。" if self.roi else "番号欄を指定してください。"))

    def analyzed(self,data):
        aligned=self.correction() is not None
        again=(aligned or self.alignment is not None) and self.ask_again()
        self.alignment=data["alignment"] if aligned else None
        self.results=data["results"] if aligned else data
        self.placed=None
        if aligned:
            self.place_pages()
        moved=bool(self.reviews) and self.analyzed_roi!=self.roi
        if moved:
            # Confirmed against another field: ask again, but keep what was typed.
            self.previous.update({i:r["number"] for i,r in self.reviews.items()})
            self.reviews={}
        self.analyzed_key=self.analysis_key(); self.analyzed_roi=self.roi; self.output_path=None
        self.index=next((i for i in range(len(self.results)) if i not in self.reviews),0)
        self.enter_review()
        if moved:
            self.info.setText("番号欄を変えたので、もう一度確認してください。前に確認した番号は入力欄に残しています。")
        elif again:
            self.info.setText("紙面の補正が変わったので、もう一度確認してください。前に確認した番号は入力欄に残しています。")

    def enter_review(self):
        self.stage(2)
        self.page_list.blockSignals(True); self.page_list.clear()
        for i in range(len(self.results)):
            self.page_list.addItem(self.row_text(i))
        self.page_list.setCurrentRow(self.index)
        self.page_list.blockSignals(False)
        self.review_page(self.index)

    def page_name(self,i):
        p=self.report["pages"][i]
        return f"{p['page']}ページ" if len(self.paths)==1 else f"PDF{p['source']}の{p['page']}ページ"

    def duplicates(self):
        count=Counter(r["number"] for r in self.reviews.values())
        return {n:[i for i in sorted(self.reviews) if self.reviews[i]["number"]==n]
                for n in sorted(count) if count[n]>1}

    def missing_numbers(self):
        present={r["number"] for r in self.reviews.values()}
        return number_ranges(set(range(1,self.maximum.value()+1))-present)

    def explain_issues(self,issues):
        repeated=self.duplicates()
        if repeated:
            self.page_list.setCurrentRow(next(iter(repeated.values()))[0])
            self.info.setText("番号が重複しています。"+"、".join(
                f"番号{n}：{'と'.join(self.page_name(i) for i in rows)}" for n,rows in repeated.items()))
            return
        index=issues[0][0]
        self.page_list.setCurrentRow(index)
        self.info.setText(f"{self.page_name(index)}の番号は、範囲（1〜{self.maximum.value()}）の外です。")

    def row_text(self,i):
        r=self.reviews.get(i)
        suggestion=self.results[i].get("text") if i<len(self.results) else None
        repeated=r and any(i in rows for rows in self.duplicates().values())
        mark="⚠" if repeated else "✓" if r else "△"
        return (f"{mark}  {self.page_name(i)}   番号 {r['number'] if r else self.previous.get(i) or suggestion or '未確認'}"
                +("（重複）" if repeated else "")+("（位置は元のまま）" if self.unmatched(i) else ""))

    def refresh_rows(self):
        for i in range(self.page_list.count()):
            self.page_list.item(i).setText(self.row_text(i))

    def review_page(self,index):
        if self.job or not 0<=index<len(self.results):
            return
        self.index=index; self.review_ready=False; self.loader_failed=False
        self.number.clear()
        if index in self.images:
            self.show_page()
        else:
            self.review_canvas.set_image(None); self.review_crop.set_image(None)
            self.review_label.setText("紙面を読み込んでいます…"); self.clipping.hide()
        self.load_ahead()
        self.controls()

    def coming_pages(self):
        """The page on screen, then the unconfirmed pages in the order they come up."""
        rest=[i for i in range(len(self.results)) if i not in self.reviews and i!=self.index]
        return ([self.index]+[i for i in rest if i>self.index]+[i for i in rest if i<self.index])[:AHEAD]

    def load_ahead(self):
        """Read the next pages in the background, so confirming does not wait."""
        if self.loader or self.job or self.loader_failed or self.stack.currentIndex()!=2:
            return
        coming=self.coming_pages()
        if all(i in self.images for i in coming[:3]):
            return
        args=dict(scan_paths=self.paths,report=self.report,indices=[i for i in coming if i not in self.images])
        if self.alignment is not None:
            args["placements"]={i:self.alignment["pages"][i]["display_points_matrix"] for i in args["indices"]}
            args["size"]=self.alignment["reference_size_points"]
        self.loader_placements=args.get("placements")
        self.loader=Job("sort_images",args,self)
        self.loader.result.connect(self.images_loaded); self.loader.error.connect(self.images_failed)
        self.loader.finished.connect(self.loader_finished)
        self.loader_report=self.report
        self.loader.start()

    def images_loaded(self,images):
        if self.loader_report is not self.report:
            return
        if (self.loader_placements is None)!=(self.alignment is None):
            return
        if self.alignment is not None:
            # A page that was moved meanwhile is read again.
            images={i:image for i,image in images.items()
                    if self.loader_placements[i]==self.alignment["pages"][i]["display_points_matrix"]}
        self.images.update(images)
        keep=set(self.coming_pages())
        for i in [i for i in self.images if i not in keep][:max(0,len(self.images)-KEPT_IMAGES)]:
            del self.images[i]
        if self.stack.currentIndex()==2 and not self.review_ready and self.index in self.images:
            self.show_page()

    def images_failed(self,text):
        self.loader_failed=True
        self.info.setText(plain_error(text))

    def loader_finished(self):
        loader,self.loader=self.loader,None
        release(loader)
        self.load_ahead()

    def show_page(self):
        roi=self.number_box(self.index)
        self.review_canvas.set_image(self.images[self.index]); self.review_canvas.roi=roi
        self.review_crop.image=cut_image(self.review_canvas.image,roi); self.review_crop.update()
        r=self.reviews.get(self.index)
        self.number.setText(str(r["number"] if r else self.previous.get(self.index)
                                or self.results[self.index].get("text") or ""))
        self.review_label.setText(f"答案 {self.index+1} / {len(self.results)}：番号を紙面で確認してください。欄がずれていても、紙面全体を見て入力できます。"
            if self.alignment is None else f"答案 {self.index+1} / {len(self.results)}：この紙面のまま保存します。番号と位置を確認してください。"+
            ("\n位置を合わせられませんでした。必要なら「位置を手で直す」を使ってください。" if self.unmatched(self.index) else ""))
        self.clipping.setVisible(bool(self.images[self.index].get("lost")))
        self.clipping.setChecked(bool(r and r.get("allow_clipping")))
        self.review_ready=True; self.number.setFocus(); self.number.selectAll()
        self.controls()

    def invalidate_review(self,*_):
        if self.reviews.pop(self.index,None) is not None:
            self.output_path=None
        self.refresh_rows()
        self.controls()

    def confirm(self):
        if self.job or not self.review_ready or self.stack.currentIndex()!=2:
            return
        try:
            n=parse_answer_number(self.number.text().strip(),maximum=self.maximum.value())
        except ValueError:
            self.info.setText(f"1〜{self.maximum.value()}の番号を入力してください（例：12、十二）。"); return
        lost=bool(self.images[self.index].get("lost"))
        if lost and not self.clipping.isChecked():
            self.info.setText("筆跡か印刷が用紙の外へ切れます。位置を手で直すか、切れてよいことを確かめてチェックを入れてください。"); return
        if self.reviews.get(self.index,{}).get("number")!=n:
            self.output_path=None
        self.reviews[self.index]={"number":n,"confirmed":True,**({"allow_clipping":True} if lost else {})}
        self.refresh_rows()
        others=[i for i in self.duplicates().get(n,()) if i!=self.index]
        self.info.setText(f"番号{n}は、{'と'.join(self.page_name(i) for i in others)}にもあります。" if others else "")
        remaining=[i for i in range(len(self.results)) if i not in self.reviews]
        if remaining:
            self.page_list.setCurrentRow(next((i for i in remaining if i>self.index),remaining[0]))
        elif not self.duplicates():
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
            self.enter_review()
        elif index==2:
            self.stage(1)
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
        missing=self.missing_numbers()
        if QMessageBox.question(self,"保存確認",f"{len(order)}ページを別名保存します。原本は変更しません。"+
                                (f"\n答案がない番号：{missing}" if missing else ""),
                                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            return
        self.launch("sort_export",dict(scan_paths=self.paths,report=self.report,
                    reviews=[self.reviews[i] for i in range(len(self.results))],
                    maximum=self.maximum.value(),destination=dest,alignment=self.alignment),lambda r:self.saved(dest,r))

    def saved(self,dest,result):
        self.output_path=dest
        self.info.setText(f"保存しました：{Path(dest).name}（{result['pages']}ページ）")

    def open_saved(self):
        if self.job is None and self.output_path:
            self.open_requested.emit(self.output_path)

    def can_close(self):
        """Ask before confirmed numbers are lost; then stop the background reader."""
        if self.job:
            self.cancel_job(); self.info.setText("処理終了後に閉じてください。")
            return False
        if self.reviews and not self.output_path and QMessageBox.question(
                self,"確認した番号",f"確認した番号（{len(self.reviews)}件）は、まだPDFに保存していません。閉じると消えます。閉じますか？",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            return False
        self.stop_loader()
        return True

    def stop_loader(self):
        if self.loader:
            loader,self.loader=self.loader,None
            loader.finished.disconnect(self.loader_finished)
            loader.cancelled.set(); release(loader)
        self.loader_failed=True

    def showEvent(self,event):
        super().showEvent(event)
        if self.isWindow():
            fit_to_screen(self)

    def closeEvent(self,event):
        if self.can_close():
            event.accept()
        else:
            event.ignore()


def main():
    from .typography import font_for_preset, load_local_fonts
    mp.freeze_support()
    app=QApplication([])
    app.setStyle("Fusion"); load_local_fonts("standard"); app.setFont(font_for_preset("standard"))
    window=Wizard(); window.show()
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
