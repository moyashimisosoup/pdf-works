"""Before/after processing preview with explicit scoped PDF output."""
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QPushButton,QSpinBox,QLineEdit,QCheckBox,QWidget)
from .image_io_dialog import choices
from .print_dialog import raster_image
from .dialog_theme import SettingsScroll, polish_dialog


class ProcessDialog(QDialog):
    def __init__(self,window,kind):
        super().__init__(window)
        self.window,self.kind=window,kind
        self.setWindowTitle("スキャン画質補正" if kind=="quality" else "ページ番号・透かし")
        self.resize(1050,620)
        self.pages=window._session.snapshot()
        self.fine=window._session.fine_snapshot()
        self.configs=window._session.geometry_snapshot()
        self.selected=sorted(window._selected_rows())
        self.pending=self.applied=None
        self.reviewed=False
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda:self.failed("PDFワーカーの応答がタイムアウトしました"))
        outer=QVBoxLayout(self)
        hint=QLabel("指定したページを加工して新しいPDFへ保存します。編集中のPDFや原本は変更しません。")
        hint.setWordWrap(True)
        outer.addWidget(hint)
        body=QHBoxLayout()
        outer.addLayout(body,1)
        self.controls=QWidget()
        form=QFormLayout(self.controls)
        self.scope=choices([("全ページ","all")]+
            ([(f"選択ページ（{len(self.selected)}枚）","selected")] if self.selected else [])+
            [("範囲指定","range")])
        self.first,self.last=QSpinBox(),QSpinBox()
        for spin in (self.first,self.last):
            spin.setRange(1,len(self.pages))
        self.last.setValue(len(self.pages))
        bounds=QHBoxLayout()
        bounds.addWidget(self.first)
        bounds.addWidget(QLabel("〜"))
        bounds.addWidget(self.last)
        form.addRow("出力対象",self.scope)
        form.addRow("範囲",bounds)
        self.keep_others=QCheckBox("対象外のページも残す")
        self.keep_others.setChecked(True)
        self.keep_others.toggled.connect(self.invalidate)
        form.addRow(self.keep_others)
        self.sample=QSpinBox()
        form.addRow("プレビュー順",self.sample)
        self.fields={}
        def spin(key,label,lo,hi,value,suffix=""):
            widget=QSpinBox()
            widget.setRange(lo,hi)
            widget.setValue(value)
            widget.setSuffix(suffix)
            self.fields[key]=widget
            form.addRow(label,widget)
            widget.valueChanged.connect(self.invalidate)
        def combo(key,label,options):
            widget=choices(options)
            self.fields[key]=widget
            form.addRow(label,widget)
            widget.currentIndexChanged.connect(self.invalidate)
        if kind=="quality":
            combo("mode","色",[("カラー","color"),("グレースケール","gray"),("白黒2値","binary")])
            spin("brightness","明るさ",-100,100,0)
            spin("contrast","コントラスト",50,200,100,"%")
            spin("white","背景白化しきい値",128,255,255)
            spin("threshold","2値化しきい値",0,255,160)
            spin("edge","四辺を白くする幅",0,10,0," mm")
            combo("dpi","保存解像度",[(str(n)+" dpi",n) for n in (150,200,300)])
            self.fields["dpi"].setCurrentIndex(2)
            warning=QLabel("画像化により文字検索・ベクター情報が失われます。四辺の白化は文字も消す場合があります。")
            warning.setWordWrap(True)
            form.addRow(warning)
            self.ack=QCheckBox("画像化・画質変更を確認しました")
            self.ack.toggled.connect(self.sync)
            form.addRow(self.ack)
        else:
            self.ack=None
            self.text=QLineEdit()
            self.text.setMaxLength(120)
            self.number=QCheckBox("連番を付ける")
            self.number.setChecked(True)
            form.addRow("文字",self.text)
            form.addRow(self.number)
            self.text.textChanged.connect(self.invalidate)
            self.number.toggled.connect(self.invalidate)
            combo("position","位置",[("下中央","footer"),("上中央","header"),("紙面中央","center")])
            spin("start","開始番号",1,99999,1)
            spin("size","文字サイズ",8,72,12," pt")
            spin("opacity","不透明度",10,100,70,"%")
        body.addWidget(SettingsScroll(self.controls))
        for title,attr in (("加工前","before"),("加工後","after")):
            column=QVBoxLayout()
            column.addWidget(QLabel(title))
            label=QLabel("未表示")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumSize(220,160)
            label.setProperty("previewSurface", True)
            column.addWidget(label,1)
            body.addLayout(column,1)
            setattr(self,attr,label)
        self.status=QLabel("対象と設定を選び、プレビューを確認してください。")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        row=QHBoxLayout()
        self.preview_button=QPushButton("プレビュー")
        self.save_button=QPushButton("別名保存…")
        close=QPushButton("閉じる")
        self.preview_button.clicked.connect(self.preview)
        self.save_button.clicked.connect(self.finish)
        close.clicked.connect(self.reject)
        row.addStretch(1)
        for widget in (self.preview_button,self.save_button,close):
            row.addWidget(widget)
        outer.addLayout(row)
        polish_dialog(self, outer, form, primary=self.save_button)
        body.setSpacing(12)
        self.scope.currentIndexChanged.connect(self.invalidate)
        self.first.valueChanged.connect(self.invalidate)
        self.last.valueChanged.connect(self.invalidate)
        self.sample.valueChanged.connect(self.invalidate)
        self.invalidate()

    def rows(self):
        scope=self.scope.currentData()
        if scope=="selected":
            return self.selected
        if scope=="range":
            return list(range(self.first.value()-1,self.last.value()))
        return list(range(len(self.pages)))

    def settings(self):
        result={"kind":self.kind}
        for key,field in self.fields.items():
            result[key]=field.value() if isinstance(field,QSpinBox) else field.currentData()
        if self.kind=="stamp":
            result.update(text=self.text.text(),number=self.number.isChecked())
        return result

    def invalidate(self,*_):
        self.reviewed=False
        if not hasattr(self,"before"):
            return
        self.before.clear()
        self.after.clear()
        self.before.setText("未表示")
        self.after.setText("未表示")
        self.sample.blockSignals(True)
        self.sample.setRange(1,max(1,len(self.rows())))
        self.sample.blockSignals(False)
        self.sync()

    def sync(self,*_):
        if not hasattr(self,"save_button"):
            return
        busy=self.pending is not None
        ranged=self.scope.currentData()=="range"
        self.controls.setEnabled(not busy)
        self.first.setEnabled(ranged)
        self.last.setEnabled(ranged)
        if self.kind=="quality":
            self.fields["threshold"].setEnabled(self.fields["mode"].currentData()=="binary")
        else:
            self.fields["start"].setEnabled(self.number.isChecked())
        count=len(self.pages) if self.keep_others.isChecked() else len(self.rows())
        self.keep_others.setEnabled(self.scope.currentData()!="all")
        self.preview_button.setEnabled(not busy and 0<len(self.rows())<=500 and count<=500)
        self.save_button.setEnabled(not busy and self.reviewed and 0<count<=500 and (self.ack is None or self.ack.isChecked()))

    def preview(self):
        rows=self.rows()
        if self.pending is not None or not self.preview_button.isEnabled():
            return
        i=self.sample.value()-1
        row=rows[i]
        self.reviewed=False
        self.pending=self.window._bridge.send("process_preview",generation=self.window._generation,
            pages=[self.pages[row]],fine_angles=[self.fine[row]],geometries=[self.configs[row]],
            settings=self.settings(),index=i)
        if self.pending is None:
            self.failed("PDFワーカーが混雑しています")
            return
        self.status.setText(f"編集後の{row+1}ページをプレビュー中…")
        self.timer.start(120000)
        self.sync()

    def reply(self,response):
        if self.pending is None or response.get("id")!=self.pending:
            return
        self.pending=None
        self.timer.stop()
        if response.get("status")!="ok":
            self.failed(response.get("message","プレビューに失敗しました"))
            return
        try:
            for key in ("before","after"):
                pix=QPixmap.fromImage(raster_image(response[key]))
                getattr(self,key).setPixmap(pix.scaled(360,440,Qt.AspectRatioMode.KeepAspectRatio,
                                                      Qt.TransformationMode.SmoothTransformation))
        except Exception as exc:
            self.failed(str(exc))
            return
        self.reviewed=True
        self.status.setText("プレビューを確認しました。保存時に全対象ページを再検査します。")
        self.sync()

    def failed(self,message):
        self.pending=None
        self.timer.stop()
        self.reviewed=False
        self.status.setText(str(message))
        self.sync()

    def finish(self):
        if not self.reviewed or self.pending is not None or (self.ack is not None and not self.ack.isChecked()):
            return
        rows=self.rows()
        output=list(range(len(self.pages))) if self.keep_others.isChecked() else rows
        indices=rows if self.keep_others.isChecked() else list(range(len(rows)))
        if not 0<len(output)<=500:
            return
        self.applied=dict(pages=[self.pages[i] for i in output],fine_angles=[self.fine[i] for i in output],
            geometries=[self.configs[i] for i in output],settings=self.settings(),apply_indices=indices)
        self.accept()
