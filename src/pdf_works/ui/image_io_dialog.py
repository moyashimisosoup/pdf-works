"""Shared image output scope and ordered image-to-PDF dialogs."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QComboBox,
    QSpinBox,QDoubleSpinBox,QLabel,QDialogButtonBox,QListWidget,QPushButton,QFileDialog)
from .dialog_theme import polish_dialog
from .widgets.combo_box import SoftComboBox


def choices(values):
    box=SoftComboBox()
    for label,value in values: box.addItem(label,value)
    return box


class ImageExportDialog(QDialog):
    def __init__(self,count,selected,parent=None):
        super().__init__(parent)
        self.setWindowTitle("ページを画像に変換")
        self.selected=sorted(selected)
        self.count=count
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.scope=choices([("全ページ","all")]+
            ([(f"選択ページ（{len(selected)}枚）","selected")] if selected else [])+
            [("ページ範囲","range")])
        self.first,self.last=QSpinBox(),QSpinBox()
        for spin in (self.first,self.last): spin.setRange(1,count)
        self.last.setValue(count)
        row=QHBoxLayout()
        row.addWidget(self.first)
        row.addWidget(QLabel("〜"))
        row.addWidget(self.last)
        self.format=choices([("PNG（可逆）","png"),("JPEG（容量優先）","jpg")])
        self.dpi=choices([(str(i)+" dpi",i) for i in (96,150,200,300,400,600)])
        self.dpi.setCurrentIndex(3)
        self.quality=QSpinBox()
        self.quality.setRange(50,100)
        self.quality.setValue(90)
        for label,widget in (("対象",self.scope),("範囲",row),("形式",self.format),
                             ("解像度",self.dpi),("JPEG品質",self.quality)):
            form.addRow(label,widget)
        self.info=QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        polish_dialog(self, layout, form, buttons=self.buttons, action="保存へ…")
        self.setMinimumWidth(380)
        for widget in (self.scope,self.format,self.dpi):
            widget.currentIndexChanged.connect(self.sync)
        self.first.valueChanged.connect(self.sync)
        self.last.valueChanged.connect(self.sync)
        self.sync()

    def rows(self):
        scope=self.scope.currentData()
        if scope=="selected": return self.selected
        if scope=="range": return list(range(self.first.value()-1,self.last.value()))
        return list(range(self.count))

    def sync(self,*_):
        ranged=self.scope.currentData()=="range"
        self.first.setEnabled(ranged)
        self.last.setEnabled(ranged)
        self.quality.setEnabled(self.format.currentData()=="jpg")
        n=len(self.rows())
        self.info.setText(f"{n}枚を編集後のページ番号で保存します。画像出力は最大500枚。大きな用紙では、高い解像度を選べないことがあります。")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(0<n<=500)

    def configuration(self):
        return dict(rows=self.rows(),fmt=self.format.currentData(),dpi=self.dpi.currentData(),quality=self.quality.value())


class ImageImportDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle("画像からPDFを作成")
        self.resize(600,420)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel("上から順に、1画像を1ページとして配置します。"))
        self.files=QListWidget()
        layout.addWidget(self.files)
        row=QHBoxLayout()
        for label,callback in (("追加…",self.add),("上へ",lambda:self.move(-1)),
                               ("下へ",lambda:self.move(1)),("除外",self.remove)):
            b=QPushButton(label)
            b.clicked.connect(callback)
            row.addWidget(b)
        layout.addLayout(row)
        form=QFormLayout()
        layout.addLayout(form)
        self.paper=choices([(k,k) for k in ("A4","A3","A5","B4","B5")]+[("画像寸法","image")])
        self.orientation=choices([("画像に合わせる","auto"),("縦","portrait"),("横","landscape")])
        self.margin=QDoubleSpinBox()
        self.margin.setRange(0,50)
        self.margin.setValue(10)
        self.margin.setSuffix(" mm")
        self.dpi=choices([(str(i)+" dpi",i) for i in (96,150,200,300,400,600)])
        self.dpi.setCurrentIndex(3)
        for label,widget in (("用紙",self.paper),("向き",self.orientation),("余白",self.margin),("画像寸法換算",self.dpi)):
            form.addRow(label,widget)
        hint=QLabel("PNG/JPEG対応。画像のEXIF回転は自動補正しません。元画像は変更しません。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        polish_dialog(self, layout, form, buttons=self.buttons, action="PDFを作成…")
        self.paper.currentIndexChanged.connect(self.sync)
        self.sync()

    def paths(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def add(self):
        paths,_=QFileDialog.getOpenFileNames(self,"画像を選択","","画像 (*.png *.jpg *.jpeg)")
        for p in paths:
            if self.files.count()<500: self.files.addItem(p)
        self.sync()

    def move(self,delta):
        row=self.files.currentRow()
        if row>=0 and 0<=row+delta<self.files.count():
            item=self.files.takeItem(row)
            self.files.insertItem(row+delta,item)
            self.files.setCurrentRow(row+delta)

    def remove(self):
        if self.files.currentRow()>=0: self.files.takeItem(self.files.currentRow())
        self.sync()

    def sync(self,*_):
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(0<self.files.count()<=500)
        self.orientation.setEnabled(self.paper.currentData()!="image")
        self.dpi.setEnabled(self.paper.currentData()=="image")

    def configuration(self):
        return dict(paths=self.paths(),paper=self.paper.currentData(),orientation=self.orientation.currentData(),
                    margin=self.margin.value(),dpi=self.dpi.currentData())
