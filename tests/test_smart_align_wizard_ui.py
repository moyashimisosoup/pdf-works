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


def test_spawned_wizard_sort_and_save(tmp_path,monkeypatch):
    import time
    import fitz
    from PySide6.QtCore import QPoint,Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog,QMessageBox
    app=QApplication.instance() or QApplication([])
    source=tmp_path/"source.pdf"; dest=tmp_path/"sorted.pdf"
    with fitz.open() as d:
        for n in (12,3):
            page=d.new_page(width=520,height=720)
            page.draw_rect(fitz.Rect(40,45,140,105),width=2)
            page.insert_text((65,85),str(n))
            page.insert_text((40,300),f"PAGE {n}")
        d.save(source)
    original=source.read_bytes()
    win=Wizard(); win.model=None; win.show()
    def wait(predicate):
        until=time.monotonic()+90
        while time.monotonic()<until:
            app.processEvents()
            if predicate():
                return
            if win.job is None and getattr(win,"error",None):
                raise AssertionError(win.error)
            QTest.qWait(20)
        raise AssertionError(f"wizard timed out: {win.info.text()}")
    try:
        win.add_paths([str(source)]); win.go_next()
        wait(lambda:win.job is None and win.stack.currentIndex()==1)
        assert win.canvas.boxes
        area=win.canvas.area()
        QTest.mouseClick(win.canvas,Qt.MouseButton.LeftButton,
                         pos=QPoint(round(area.left()+90/520*area.width()),
                                    round(area.top()+75/720*area.height())))
        assert win.roi is not None and win.next.isEnabled()
        win.go_next()
        wait(lambda:win.job is None and win.review_ready)
        assert not win.next.isEnabled()
        win.number.setText("十二"); win.confirm()
        wait(lambda:win.job is None and win.review_ready and win.index==1)
        win.number.setText("３"); win.confirm()
        assert win.next.isEnabled()
        win.go_next(); assert win.stack.currentIndex()==3
        assert "番号 3" in win.after.item(0).text()
        monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *_:(str(dest),"PDF"))
        monkeypatch.setattr(QMessageBox,"question",lambda *_:QMessageBox.StandardButton.Yes)
        win.go_next()
        wait(lambda:win.job is None and win.output_path is not None)
        with fitz.open(dest) as out:
            assert "PAGE 3" in out[0].get_text()
            assert "PAGE 12" in out[1].get_text()
        assert source.read_bytes()==original
    finally:
        if win.job:
            win.cancel_job()
            wait(lambda:win.job is None)
        win.close()
