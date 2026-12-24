"""Modal host for the existing local Smart Align review UI."""
from PySide6.QtWidgets import QDialog, QPushButton,QVBoxLayout,QWidget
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
        # Enter in the number field must not also open the first file dialog.
        for button in self.trial.findChildren(QPushButton):
            button.setAutoDefault(False)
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


class SortWizardDialog(QDialog):
    """The four-step wizard inside PDF Works; a saved file can be opened here."""
    def __init__(self,parent,initial_paths=()):
        super().__init__(parent)
        from .smart_align_wizard import Wizard
        self.setWindowTitle("答案を番号順に並べ替え")
        self.resize(1050,740)
        self.output_path=None
        self.wizard=Wizard(self,initial_paths=initial_paths,integrated=True)
        self.wizard.open_requested.connect(self.accept_output)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.wizard)

    def showEvent(self,event):
        super().showEvent(event)
        fit_to_screen(self)

    def accept_output(self,path):
        self.output_path=path
        self.wizard.stop_loader()
        self.accept()

    def reject(self):
        if self.wizard.can_close():
            super().reject()

    def closeEvent(self,event):
        self.reject()
        event.setAccepted(not self.isVisible())


def current_source(window):
    """Pass the original path only if the visible document is still identical."""
    session=window._session
    if session is None or not window._pdf_path:
        return None
    if (window._dirty() or session.snapshot()!=[(i,0) for i in range(len(window._source_sizes))]
            or any(session.fine_snapshot()) or any(x is not None for x in session.geometry_snapshot())):
        raise ValueError("編集内容があるPDFは別名保存し、保存したPDFを開き直してから答案自動整列を起動してください。")
    return str(window._pdf_path)
