"""Common output entry point; legacy direct Save As remains unchanged."""
from PySide6.QtWidgets import QDialogButtonBox
from .image_io_dialog import ImageExportDialog


class OutputDialog(ImageExportDialog):
    def __init__(self,count,selected,parent=None):
        super().__init__(count,selected,parent)
        self.setWindowTitle("書き出し・印刷")
        self.format.insertItem(0,"PDF（1ファイル）","pdf")
        self.format.insertItem(1,"PDF（1ページずつ）","split")
        self.format.addItem("プリンター印刷","print")
        self.format.setCurrentIndex(0)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("次へ…")
        self.sync()

    def sync(self,*_):
        super().sync()
        fmt=self.format.currentData()
        self.dpi.setEnabled(fmt in ("png","jpg"))
        n=len(self.rows())
        if fmt=="pdf":
            detail="編集内容を反映して1つのPDFに保存します。"
        elif fmt=="split":
            detail="1ページずつ別々のPDFに保存します。"
        elif fmt=="print":
            detail="次の画面で用紙・プリンター・プレビューを確認します。"
        else:
            detail="編集中のページ番号を使って画像を保存します。"
        self.info.setText(f"対象 {n}ページ。{detail} 元PDFは変更しません。最大500ページ。")
