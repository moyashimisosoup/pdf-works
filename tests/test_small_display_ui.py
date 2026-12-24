"""Dialogs must fit 1366x768 at 150% scaling with their buttons in view."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QVBoxLayout

from pdf_works.core.page_edit import EditSession
from pdf_works.ui import dialog_theme
from pdf_works.ui.alignment_dialog import AlignmentDialog
from pdf_works.ui.editor_window import EditWindow
from pdf_works.ui.geometry_dialog import GeometryDialog
from pdf_works.ui.print_dialog import PrintDialog
from pdf_works.ui.process_dialog import ProcessDialog
from pdf_works.ui.smart_align_dialog import SmartAlignDialog, SortWizardDialog
from pdf_works.workers.bridge import PdfBridge

WIDTH, HEIGHT = 910, 432


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(PdfBridge, "start", lambda self: None)
    monkeypatch.setattr(EditWindow, "_start_worker", lambda self: None)
    window = EditWindow()
    window._session = EditSession(3)
    window._source_sizes = [(595, 842)] * 3
    yield window
    window.deleteLater()
    app.processEvents()


class Showing(SortWizardDialog):
    def __init__(self, window):
        super().__init__(window)
        self.next_button, self.back_button = self.wizard.next, self.wizard.back


@pytest.mark.parametrize("make, buttons", [
    (GeometryDialog, ("apply_button", "close_button", "save_button", "preview_button")),
    (lambda w: ProcessDialog(w, "quality"), ("preview_button", "save_button")),
    (lambda w: ProcessDialog(w, "stamp"), ("preview_button", "save_button")),
    (PrintDialog, ("print_button", "cancel_button", "update_preview")),
    (AlignmentDialog, ("save_button", "close_button")),
    (SmartAlignDialog, ()),
    (lambda w: Showing(w), ("next_button", "back_button")),
])
def test_dialog_fits_and_keeps_its_buttons(window, make, buttons):
    dialog = make(window)
    dialog.show()
    dialog.resize(WIDTH, HEIGHT)
    QApplication.processEvents()
    assert (dialog.width(), dialog.height()) == (WIDTH, HEIGHT)
    for name in buttons:
        button = getattr(dialog, name)
        corner = button.mapTo(dialog, button.rect().bottomRight())
        assert button.isVisible() and dialog.rect().contains(corner), name
        assert button.visibleRegion().boundingRect() == button.rect(), name
    dialog.close()
    dialog.deleteLater()


def test_main_window_can_be_small_enough(window):
    assert window.minimumHeight() <= HEIGHT and window.minimumSizeHint().height() <= HEIGHT


def test_window_opens_inside_the_display(monkeypatch):
    app = QApplication.instance() or QApplication([])

    class Screen:
        def availableGeometry(self):
            return QRect(0, 0, WIDTH, 472)

    class Dialog(QDialog):
        def screen(self):
            return Screen()

    dialog = Dialog()
    layout = QVBoxLayout(dialog)
    layout.addWidget(QPushButton("x"))
    dialog_theme.polish_dialog(dialog, layout)
    dialog.resize(1100, 760)
    dialog.show()
    app.processEvents()
    assert dialog.width() <= WIDTH and dialog.height() <= 440
    dialog.close()
