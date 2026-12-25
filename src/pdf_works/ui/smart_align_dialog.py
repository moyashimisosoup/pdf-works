"""Modal host for the existing local Smart Align review UI."""
from PySide6.QtWidgets import QDialog,QVBoxLayout,QWidget
from .dialog_theme import SettingsScroll, fit_to_screen
from .smart_align_trial import Trial


class _Host(QWidget):
    """The trial reports a finished file to its parent widget; pass it on."""
    def accept_output(self,path):
        self.window().accept_output(path)


class SmartAlignDialog(QDialog):
    def __init__(self,parent,initial_scans=()):
        super().__init__(parent)
        self.setWindowTitle("答案自動整列 | Smart Align")
        self.resize(1100,760)
        self.output_path=None
        self.trial=Trial(self,initial_scans=initial_scans,integrated=True)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(SettingsScroll(self.trial,360,viewport=_Host()))

    def showEvent(self,event):
        super().showEvent(event)
        fit_to_screen(self)

    def accept_output(self,path):
        if self.trial.job is None and path==self.trial.output_path:
            self.output_path=path
            self.accept()

    def reject(self):
        if self.trial.job is not None:
            self.trial.cancel()
            self.trial.status.setText("処理終了後に閉じてください。")
            return
        super().reject()

    def closeEvent(self,event):
        if self.trial.job is not None:
            self.reject()
            event.ignore()
            return
        super().closeEvent(event)


def current_source(window):
    """Pass the original path only if the visible document is still identical."""
    session=window._session
    if session is None or not window._pdf_path:
        return None
    if (window._dirty() or session.snapshot()!=[(i,0) for i in range(len(window._source_sizes))]
            or any(session.fine_snapshot()) or any(x is not None for x in session.geometry_snapshot())):
        raise ValueError("編集内容があるPDFは別名保存し、保存したPDFを開き直してから答案自動整列を起動してください。")
    return str(window._pdf_path)
