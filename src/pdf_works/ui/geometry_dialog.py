"""R3A geometry export dialog; no PDF work on the Qt thread."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QComboBox,QDoubleSpinBox,QCheckBox,QPushButton,QFileDialog,QMessageBox,QGroupBox,QGridLayout)
from .main_window import rgb_to_pixmap


class GeometryDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window=window
        self.setWindowTitle("トリミング・用紙・配置")
        self.resize(900,640)
        self.request=None
        self.operation=None
        self.reviewed=None
        self._selection=window._selected_rows()
        self._pages=window._session.snapshot()
        self._fine=window._session.fine_snapshot()
        outer=QVBoxLayout(self)
        explanation=QLabel("編集結果から新しいPDFを作成します。元PDF・編集中のページは変更しません。")
        explanation.setWordWrap(True)
        outer.addWidget(explanation)
        body=QHBoxLayout()
        outer.addLayout(body,1)
        left=QGroupBox("調整")
        form=QFormLayout(left)
        body.addWidget(left)
        self.scope=QComboBox()
        self.scope.addItem(f"全ページ（{len(self._pages)}枚）","all")
        if self._selection:
            self.scope.addItem(f"選択ページ（{len(self._selection)}枚）","selected")
        form.addRow("対象",self.scope)
        self.crop=[]
        for name in ("左","上","右","下"):
            spin=self.number(0,1000,0," mm")
            self.crop.append(spin)
            form.addRow("切り落とし "+name,spin)
        self.paper=QComboBox()
        for text,key in (("切り出し後のサイズ","cropped"),("A3","A3"),("A4","A4"),
                         ("A5","A5"),("B4 (JIS)","B4"),("B5 (JIS)","B5"),("任意","custom")):
            self.paper.addItem(text,key)
        form.addRow("用紙",self.paper)
        self.landscape=QCheckBox("横向き")
        form.addRow("向き",self.landscape)
        self.custom=[self.number(10,1000,210," mm"),self.number(10,1000,297," mm")]
        form.addRow("任意寸法 1",self.custom[0])
        form.addRow("任意寸法 2",self.custom[1])
        self.margin=self.number(0,200,0," mm")
        form.addRow("余白（四辺）",self.margin)
        self.mode=QComboBox()
        for text,key in (("全体に収める","fit"),("横幅に合わせる","width"),("原寸","actual"),("倍率指定","percent")):
            self.mode.addItem(text,key)
        form.addRow("拡大縮小",self.mode)
        self.percent=self.number(10,400,100," %")
        form.addRow("倍率",self.percent)
        self.offset=[self.number(-500,500,0," mm"),self.number(-500,500,0," mm")]
        form.addRow("左右移動",self.offset[0])
        form.addRow("上下移動",self.offset[1])
        self.clip=QCheckBox("はみ出しを許可")
        form.addRow(self.clip)
        right=QVBoxLayout()
        body.addLayout(right,1)
        self.image=QLabel("プレビューを確認してください")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumSize(280,320)
        right.addWidget(self.image,1)
        self.status=QLabel("トリミングは秘匿処理ではありません。範囲外の情報がPDF内に残る場合があります。")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        buttons=QHBoxLayout()
        self.preview_button=QPushButton("プレビュー（対象の先頭）")
        self.save_button=QPushButton("別名PDFを保存")
        self.close_button=QPushButton("閉じる")
        buttons.addWidget(self.preview_button)
        buttons.addStretch()
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.close_button)
        outer.addLayout(buttons)
        self.preview_button.clicked.connect(self.preview)
        self.save_button.clicked.connect(self.save)
        self.close_button.clicked.connect(self.reject)
        self.controls=[self.scope,*self.crop,self.paper,self.landscape,*self.custom,
                       self.margin,self.mode,self.percent,*self.offset,self.clip]
        for widget in self.controls:
            signal = (widget.currentIndexChanged if isinstance(widget,QComboBox) else
                      widget.toggled if isinstance(widget,QCheckBox) else widget.valueChanged)
            signal.connect(self.changed)
        self.changed()

    def number(self,lo,hi,value,suffix):
        spin=QDoubleSpinBox()
        spin.setRange(lo,hi)
        spin.setDecimals(2)
        spin.setSingleStep(1)
        spin.setSuffix(suffix)
        spin.setValue(value)
        return spin

    def config(self):
        return {"crop":[x.value() for x in self.crop],"paper":self.paper.currentData(),
                "landscape":self.landscape.isChecked(),"custom":[x.value() for x in self.custom],
                "margin":self.margin.value(),"mode":self.mode.currentData(),
                "percent":self.percent.value(),"offset":[x.value() for x in self.offset],
                "allow_clip":self.clip.isChecked()}

    def specs(self):
        rows=self._selection if self.scope.currentData()=="selected" else range(len(self._pages))
        return [self._pages[i] for i in rows],[self._fine[i] for i in rows]

    def changed(self,*_):
        self.reviewed=None
        self.save_button.setEnabled(False)
        self.image.setText("プレビューを更新してください")
        self.sync()

    def sync(self):
        idle=self.request is None
        for widget in self.controls:
            widget.setEnabled(idle)
        self.landscape.setEnabled(idle and self.paper.currentData()!="cropped")
        for x in self.custom:
            x.setEnabled(idle and self.paper.currentData()=="custom")
        self.percent.setEnabled(idle and self.mode.currentData()=="percent")
        self.preview_button.setEnabled(idle)
        self.save_button.setEnabled(idle and self.reviewed==self.config())
        self.close_button.setEnabled(self.operation!="geometry_export")

    def send(self,op,**kw):
        pages,fine=self.specs()
        if op=="geometry_preview":
            pages,fine=pages[:1],fine[:1]
        rid=self.window._bridge.send(op,generation=self.window._generation,
                                    pages=pages,fine=fine,config=self.config(),**kw)
        if rid is None:
            self.status.setText("処理が混雑しています。再試行してください。")
            return
        self.request=rid
        self.operation=op
        self.status.setText("処理中…")
        self.sync()

    def preview(self):
        self.send("geometry_preview")

    def save(self):
        if self.reviewed!=self.config():
            return
        source=Path(self.window._pdf_path)
        target,_=QFileDialog.getSaveFileName(self,"別名PDFを保存",
                     str(source.with_name(source.stem+"_layout.pdf")),"PDF (*.pdf)")
        if target:
            path=Path(target)
            if path.suffix.lower()!=".pdf":
                path=path.with_suffix(".pdf")
            self.send("geometry_export",destination=str(path))

    def reply(self,response):
        if response.get("id")!=self.request or response.get("op")!=self.operation:
            return
        operation=self.operation
        self.request=self.operation=None
        if response.get("status")!="ok":
            self.status.setText(response.get("message","処理に失敗しました"))
        elif operation=="geometry_preview":
            pix=rgb_to_pixmap(response["image"])
            self.image.setPixmap(pix.scaled(self.image.size(),Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
            w,h=response["size_mm"]
            self.status.setText(f"先頭ページ {w:.1f} × {h:.1f} mm。全ページの寸法は保存時にも検証します。秘匿処理ではありません。")
            self.reviewed=self.config()
        else:
            self.status.setText(f"{response['count']}ページ保存しました：{response['destination']}")
        self.sync()

    def failed(self,message):
        self.request=self.operation=None
        self.reviewed=None
        self.status.setText(message)
        self.sync()

    def reject(self):
        if self.operation!="geometry_export":
            super().reject()

    def closeEvent(self,event):
        if self.operation=="geometry_export":
            event.ignore()
        else:
            super().closeEvent(event)
