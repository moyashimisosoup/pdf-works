"""R3A geometry export dialog; no PDF work on the Qt thread."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QComboBox,QDoubleSpinBox,QCheckBox,QPushButton,QFileDialog,QMessageBox,QGroupBox,QGridLayout,QTabWidget)
from .geometry_canvas import GeometryCanvas
from .main_window import rgb_to_pixmap
from .dialog_theme import SettingsScroll, polish_dialog
from .widgets.combo_box import SoftComboBox


class GeometryDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window=window
        self.setWindowTitle("トリミング・用紙・配置")
        self.resize(900,640)
        self.request=None
        self.operation=None
        self.reviewed=None
        self.applied=None
        self._saved_configs=window._session.geometry_snapshot()
        self._selection=window._selected_rows()
        self._pages=window._session.snapshot()
        self._fine=window._session.fine_snapshot()
        outer=QVBoxLayout(self)
        explanation=QLabel("対象ページの加工設定を置き換えます。元PDFは変更しません。編集への反映または別名出力を選べます。")
        explanation.setWordWrap(True)
        outer.addWidget(explanation)
        body=QHBoxLayout()
        outer.addLayout(body,1)
        left=QGroupBox("調整")
        form=QFormLayout(left)
        body.addWidget(SettingsScroll(left))
        self.scope=SoftComboBox()
        self.scope.addItem(f"全ページ（{len(self._pages)}枚）","all")
        if self._selection:
            self.scope.addItem(f"選択ページ（{len(self._selection)}枚）","selected")
        form.addRow("対象",self.scope)
        self.crop=[]
        for name in ("左","上","右","下"):
            spin=self.number(0,1000,0," mm")
            self.crop.append(spin)
            form.addRow("切り落とし "+name,spin)
        self.paper=SoftComboBox()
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
        self.mode=SoftComboBox()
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
        self.tabs=QTabWidget()
        self.source_canvas=GeometryCanvas("crop")
        self.output_canvas=GeometryCanvas("placement")
        self.tabs.addTab(self.source_canvas,"元紙面・範囲指定")
        self.tabs.addTab(self.output_canvas,"加工後・配置")
        right.addWidget(self.tabs,1)
        tools=QHBoxLayout()
        self.source_button=QPushButton("元紙面を表示")
        self.reset_crop=QPushButton("範囲を解除")
        self.reset_offset=QPushButton("中央に戻す")
        for button in (self.source_button,self.reset_crop,self.reset_offset):
            tools.addWidget(button)
        right.addLayout(tools)
        hint=QLabel("元紙面: 残す範囲をドラッグ。加工後: 内容をドラッグして移動（確定時に再描画）。")
        hint.setWordWrap(True)
        right.addWidget(hint)
        self.source_button.clicked.connect(lambda: self.send("geometry_source"))
        self.reset_crop.clicked.connect(lambda: self.set_crop([0,0,0,0]))
        self.reset_offset.clicked.connect(lambda: self.set_offsets(0,0))
        self.source_canvas.crop_changed.connect(self.set_crop)
        self.output_canvas.offset_changed.connect(self.move_offset)
        self.status=QLabel("トリミングは秘匿処理ではありません。範囲外の情報がPDF内に残る場合があります。")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        buttons=QHBoxLayout()
        self.preview_button=QPushButton("プレビュー（対象の先頭）")
        self.save_button=QPushButton("対象を別名保存")
        self.apply_button=QPushButton("編集に反映")
        self.clear_button=QPushButton("加工設定を解除")
        self.close_button=QPushButton("閉じる")
        buttons.addWidget(self.preview_button)
        buttons.addStretch()
        buttons.addWidget(self.clear_button)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.close_button)
        outer.addLayout(buttons)
        polish_dialog(self, outer, form, primary=self.apply_button)
        body.setSpacing(14)
        self.preview_button.clicked.connect(self.preview)
        self.save_button.clicked.connect(self.save)
        self.apply_button.clicked.connect(self.apply)
        self.clear_button.clicked.connect(self.clear_geometry)
        self.close_button.clicked.connect(self.reject)
        self.controls=[self.scope,*self.crop,self.paper,self.landscape,*self.custom,
                       self.margin,self.mode,self.percent,*self.offset,self.clip]
        for widget in self.controls:
            signal = (widget.currentIndexChanged if isinstance(widget,QComboBox) else
                      widget.toggled if isinstance(widget,QCheckBox) else widget.valueChanged)
            signal.connect(self.changed)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        if any(c is not None for c in self._saved_configs) and self._selection:
            self.scope.setCurrentIndex(self.scope.findData("selected"))
        self.load_existing()

    def scope_changed(self,*_):
        self.source_canvas.clear("対象が変わりました。元紙面を表示してください")
        self.load_existing()

    def rows(self):
        return list(self._selection if self.scope.currentData()=="selected" else range(len(self._pages)))

    def load_existing(self):
        rows=self.rows()
        cfg=self._saved_configs[rows[0]] or {"crop":[0,0,0,0],"paper":"cropped","landscape":False,
            "custom":[210,297],"margin":0,"mode":"fit","percent":100,"offset":[0,0],"allow_clip":False}
        for widget in self.controls:
            widget.blockSignals(True)
        for spin,value in zip(self.crop,cfg["crop"]): spin.setValue(value)
        self.paper.setCurrentIndex(self.paper.findData(cfg["paper"]))
        self.landscape.setChecked(cfg["landscape"])
        for spin,value in zip(self.custom,cfg["custom"]): spin.setValue(value)
        self.margin.setValue(cfg["margin"])
        self.mode.setCurrentIndex(self.mode.findData(cfg["mode"]))
        self.percent.setValue(cfg["percent"])
        for spin,value in zip(self.offset,cfg["offset"]): spin.setValue(value)
        self.clip.setChecked(cfg["allow_clip"])
        for widget in self.controls:
            widget.blockSignals(False)
        self.changed()
        if any(self._saved_configs[i]!=self._saved_configs[rows[0]] for i in rows):
            self.status.setText("対象に異なる加工設定があります。反映すると対象全ページの設定を置き換えます。")

    def apply(self):
        if self.request is None and self.reviewed==self.config():
            self.send("geometry_validate",context_pages=self._pages)

    def clear_geometry(self):
        if self.request is None:
            self.applied=(self.rows(),None)
            self.accept()

    def set_crop(self,values):
        if self.request is not None:
            return
        for spin,value in zip(self.crop,values):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self.changed()

    def set_offsets(self,x,y):
        if self.request is not None:
            return
        for spin,value in zip(self.offset,(x,y)):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self.changed()

    def move_offset(self,dx,dy):
        if self.request is not None or self.reviewed!=self.config():
            return
        self.set_offsets(self.offset[0].value()+dx,self.offset[1].value()+dy)
        self.preview()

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
        rows=self.rows()
        return [self._pages[i] for i in rows],[self._fine[i] for i in rows]

    def changed(self,*_):
        self.reviewed=None
        self.save_button.setEnabled(False)
        self.source_canvas.set_crop([x.value() for x in self.crop])
        self.output_canvas.clear("加工後のプレビューを更新してください")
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
        for widget in (self.source_button,self.reset_crop,self.reset_offset,self.source_canvas,self.output_canvas):
            widget.setEnabled(idle)
        self.save_button.setEnabled(idle and self.reviewed==self.config())
        self.apply_button.setEnabled(idle and self.reviewed==self.config())
        self.clear_button.setEnabled(idle and any(self._saved_configs[i] is not None for i in self.rows()))
        self.close_button.setEnabled(self.operation!="geometry_export")

    def send(self,op,**kw):
        pages,fine=self.specs()
        if op in ("geometry_preview","geometry_source"):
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
        elif operation=="geometry_validate":
            self.applied=(self.rows(),self.config())
            self.accept()
            return
        elif operation=="geometry_source":
            self.source_canvas.set_image(rgb_to_pixmap(response["image"]),response["size_mm"])
            self.source_canvas.set_crop([x.value() for x in self.crop])
            self.tabs.setCurrentIndex(0)
            self.status.setText("残したい範囲をドラッグしてください。数値入力でも調整できます。")
        elif operation=="geometry_preview":
            self.output_canvas.set_image(rgb_to_pixmap(response["image"]),response["size_mm"])
            self.tabs.setCurrentIndex(1)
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
