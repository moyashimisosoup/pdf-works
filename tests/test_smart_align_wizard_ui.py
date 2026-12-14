import pytest

pytest.importorskip("cv2")
pytest.importorskip("fitz")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from pdf_works.ui.smart_align_wizard import Wizard


def test_operation_choice_and_roi_undo():
    app=QApplication.instance() or QApplication([])
    win=Wizard()
    try:
        assert not win.next.isEnabled()
        win.add_paths(["synthetic.pdf"])
        assert win.next.isEnabled()
        win.position.setChecked(True)
        assert not win.next.isEnabled()
        win.position.setChecked(False)
        assert win.next.isEnabled()
        win.report={"pages":[{"source":1,"page":1}]}
        win.stage(1)
        assert not win.next.isEnabled()
        first=(.1,.1,.2,.2); second=(.2,.2,.3,.3)
        win.set_roi(first); assert win.next.isEnabled()
        win.set_roi(second); win.undo_roi(); assert win.roi==first
        win.set_roi(None); assert not win.next.isEnabled()
        win.undo_roi(); assert win.roi==first
        win.go_back(); assert win.stack.currentIndex()==0
    finally:
        win.close()
