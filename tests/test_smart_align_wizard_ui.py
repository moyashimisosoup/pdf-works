import pytest

pytest.importorskip("cv2")
fitz=pytest.importorskip("fitz")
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


@pytest.fixture
def review(tmp_path, monkeypatch):
    """A wizard at the review step; background work is recorded, not started."""
    import pdf_works.ui.smart_align_wizard as module
    from PySide6.QtCore import QObject, Signal

    class FakeJob(QObject):
        result=Signal(object); error=Signal(str); progress=Signal(int,int); finished=Signal()
        started=[]

        def __init__(self,action,args,parent=None):
            super().__init__(parent)
            import threading
            self.action,self.args,self.cancelled=action,args,threading.Event()

        def start(self):
            FakeJob.started.append(self)

        def wait(self,_time):
            return True

        def finish(self,value=None,error=None):
            if error:
                self.error.emit(error)
            else:
                self.result.emit(value)
            self.finished.emit()

    FakeJob.started=[]
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(module,"Job",FakeJob)
    win=Wizard(initial_paths=["a.pdf"]); win.jobs=FakeJob.started; win.show()
    yield win
    win.job=None; win.reviews={}; win.close(); win.deleteLater(); app.processEvents()


PIXEL={"width":100,"height":100,"samples":bytes(10000)}


def report_of(*hashes):
    return {"source_sha256":list(hashes),"pages":[{"source":s+1,"page":p+1,"geometry":[0]}
            for s in range(len(hashes)) for p in range(4)]}


def run_jobs(win,images=True):
    while win.jobs:
        job=win.jobs.pop(0)
        if job.action=="sort_analyze":
            job.finish([{"text":None,"roi":win.roi} for _ in win.report["pages"]])
        elif images:
            job.finish({i:PIXEL for i in job.args["indices"]})


def to_review(win,*hashes,roi=(.1,.1,.3,.3)):
    win.go_next(); win.jobs.pop().finish({"report":report_of(*hashes),"preview":{"image":PIXEL,"boxes":[]}})
    win.set_roi(roi); win.go_next(); run_jobs(win)


def enter(win,*numbers):
    for n in numbers:
        win.number.setText(str(n)); win.confirm(); run_jobs(win)


@pytest.mark.parametrize("error, shown", [
    ("ValueError: PDFとして開けません：a.pdf","PDFとして開けません：a.pdf"),
    ("MemoryError: out of memory","処理できませんでした（MemoryError）。")])
def test_import_error_stays_on_screen(review,error,shown):
    review.go_next(); review.jobs.pop().finish(error=error)
    assert review.info.text()==shown and review.stack.currentIndex()==0


def test_going_back_keeps_everything(review):
    to_review(review,"a"); enter(review,4,3,2,1)
    review.go_back(); review.go_back(); assert review.stack.currentIndex()==0
    review.go_next(); review.jobs.pop().finish({"report":report_of("a"),"preview":{"image":PIXEL,"boxes":[]}})
    assert review.roi==(.1,.1,.3,.3) and len(review.reviews)==4
    review.go_next()
    assert not review.jobs and review.stack.currentIndex()==2 and review.next.isEnabled()


def test_added_file_keeps_confirmed_pages(review):
    to_review(review,"a"); enter(review,4,3)
    review.go_back(); review.go_back(); review.add_paths(["b.pdf"])
    review.go_next(); review.jobs.pop().finish({"report":report_of("b","a"),"preview":{"image":PIXEL,"boxes":[]}})
    assert {i:r["number"] for i,r in review.reviews.items()}=={4:4,5:3}


def test_other_number_field_asks_again_but_keeps_the_numbers(review):
    to_review(review,"a"); enter(review,4,3,2,1)
    review.go_back(); review.set_roi((.5,.5,.6,.6)); review.go_next(); run_jobs(review)
    assert not review.reviews and not review.next.isEnabled()
    assert review.number.text()=="4" and "もう一度" in review.info.text()


def test_duplicate_and_missing_numbers_are_named(review):
    review.maximum.setValue(8); to_review(review,"a"); enter(review,3,1,3,5)
    review.go_next()
    assert review.stack.currentIndex()==2 and review.index==0
    assert "番号3：1ページと3ページ" in review.info.text()
    assert [review.page_list.item(i).text()[0] for i in range(4)]==["⚠","✓","⚠","✓"]
    review.page_list.setCurrentRow(2); run_jobs(review); enter(review,4)
    review.go_next()
    assert review.stack.currentIndex()==3 and "2、6〜8" in review.summary.text()


def test_number_outside_a_reduced_range_is_named(review):
    to_review(review,"a"); enter(review,1,2,3,9)
    review.go_back(); review.maximum.setValue(8); review.go_next(); review.go_next()
    assert "4ページ" in review.info.text() and "1〜8" in review.info.text()


def test_number_is_not_accepted_before_the_page_is_visible(review):
    review.go_next(); review.jobs.pop().finish({"report":report_of("a"),"preview":{"image":PIXEL,"boxes":[]}})
    review.set_roi((.1,.1,.3,.3)); review.go_next(); run_jobs(review,images=False)
    review.number.setText("1"); review.confirm()
    assert not review.reviews and not review.confirm_button.isEnabled()


def test_closing_asks_before_losing_numbers(review,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    to_review(review,"a"); enter(review,1)
    asked=[]
    monkeypatch.setattr(QMessageBox,"question",lambda *a:asked.append(a[2]) or QMessageBox.StandardButton.No)
    assert not review.close() and "1件" in asked[0]


@pytest.mark.parametrize("name", ["SmartAlignDialog","SortWizardDialog"])
def test_enter_in_the_number_field_presses_no_button(name):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    import pdf_works.ui.smart_align_dialog as dialogs
    app=QApplication.instance() or QApplication([])
    dialog=getattr(dialogs,name)(None); dialog.show(); app.processEvents()
    pressed=[]
    for button in dialog.findChildren(QPushButton):
        button.clicked.disconnect(); button.setEnabled(True)
        button.clicked.connect(lambda *_,b=button:pressed.append(b.text()))
    field=dialog.trial.number if name=="SmartAlignDialog" else dialog.wizard.number
    field.returnPressed.disconnect()
    field.setEnabled(True); QTest.keyClick(field,Qt.Key.Key_Return)
    assert not pressed
    dialog.close(); dialog.deleteLater()


def test_saved_file_is_handed_to_the_main_window():
    from pdf_works.ui.smart_align_dialog import SortWizardDialog
    app=QApplication.instance() or QApplication([])
    dialog=SortWizardDialog(None); dialog.show(); dialog.wizard.output_path="sorted.pdf"
    dialog.wizard.open_saved()
    assert dialog.output_path=="sorted.pdf" and dialog.result()==1
    dialog.deleteLater(); app.processEvents()


@pytest.mark.parametrize("name", ("Trial","Wizard"))
def test_window_may_vanish_right_after_its_job(name,tmp_path):
    """Destroying it before the job was released crashed the whole process."""
    import gc
    from pdf_works.ui.smart_align_trial import Trial
    path=tmp_path/"a.pdf"
    with fitz.open() as d:
        d.new_page(); d.save(path)
    app=QApplication.instance() or QApplication([])
    for _ in range(3):
        win=Trial() if name=="Trial" else Wizard(initial_paths=[str(path)])
        win.show()
        win.set_reference(str(path)) if name=="Trial" else win.go_next()
        job=win.job
        while win.job is not None:
            app.processEvents()
        assert job.parent() is None
        win.close()
        del win,job
        gc.collect()
        app.processEvents()


def test_window_may_close_while_pages_load(tmp_path):
    import gc
    path=tmp_path/"a.pdf"
    with fitz.open() as d:
        d.new_page(); d.save(path)
    app=QApplication.instance() or QApplication([])
    win=Wizard(initial_paths=[str(path)])
    win.show(); win.go_next()
    while win.job is not None:
        app.processEvents()
    win.stack.setCurrentIndex(2); win.load_ahead()
    assert win.loader is not None
    win.close()
    assert win.loader is None
    del win
    gc.collect()
    for _ in range(20):
        app.processEvents()
