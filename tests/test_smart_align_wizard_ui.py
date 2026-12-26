import pytest

pytest.importorskip("cv2")
fitz=pytest.importorskip("pymupdf")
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
        assert win.next.isEnabled() and win.correction()=="position"
        win.sort.setChecked(False)
        assert not win.next.isEnabled() and "見本を使う画面" in win.info.text()
        win.sort.setChecked(True); win.position.setChecked(False)
        assert win.next.isEnabled() and win.correction() is None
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
    import pymupdf as fitz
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


def aligned(unmatched=()):
    return {"alignment":{"schema":2,"reference_size_points":(100.,100.),"reference_shape":(200,200),
            "anchors_pixels":[(0,0,50,50),(150,150,200,200)],"pages":[
                {"source":1,"page":i+1,"source_size_points":(100.,100.),"display_points_matrix":None,
                 "matched_matrix":None if i in unmatched else [[1.1,0.,-5.],[0.,1.1,-5.]]} for i in range(4)]},
            "results":[{"text":None} for _ in range(4)]}


def show_pages(win,lost=()):
    while win.jobs:
        job=win.jobs.pop(0)
        assert job.action=="sort_images" and set(job.args["placements"])==set(job.args["indices"])
        job.finish({i:{**PIXEL,"lost":i in lost} for i in job.args["indices"]})


def to_corrected(win,unmatched=(),lost=()):
    win.position.setChecked(True); win.size.setChecked(True)
    win.go_next(); win.jobs.pop().finish({"report":report_of("a"),"preview":{"image":PIXEL,"boxes":[]}})
    win.set_roi((.1,.1,.3,.3)); win.go_next()
    job=win.jobs.pop(); assert job.action=="sort_align"
    job.finish(aligned(unmatched)); show_pages(win,lost)


def confirm_all(win,*numbers):
    for n in numbers:
        win.number.setText(str(n)); win.confirm(); show_pages(win)


def test_changing_the_correction_asks_again_without_new_analysis(review):
    to_corrected(review); confirm_all(review,4,3,2,1)
    both=review.alignment["pages"][0]["display_points_matrix"]
    assert both[0][0]==1.1 and review.next.isEnabled()
    review.go_back(); review.go_back(); review.size.setChecked(False)
    review.go_next(); review.jobs.pop().finish({"report":report_of("a"),"preview":{"image":PIXEL,"boxes":[]}})
    review.go_next(); show_pages(review)
    assert review.stack.currentIndex()==2 and not review.reviews and "もう一度" in review.info.text()
    assert review.alignment["pages"][0]["display_points_matrix"][0][0]==pytest.approx(1)
    assert review.number.text()=="4" and not review.next.isEnabled()


def test_unmatched_page_is_named_and_can_be_moved(review):
    to_corrected(review,unmatched=(0,))
    assert "合わせられません" in review.review_label.text() and "元のまま" in review.page_list.item(0).text()
    confirm_all(review,4,3,2,1); review.go_next()
    assert "元のまま保存するページ：1ページ" in review.summary.text()
    review.go_back(); review.page_list.setCurrentRow(0); show_pages(review)
    review.set_placement((0,100,5,0)); show_pages(review)
    assert 0 not in review.reviews and review.number.text()=="4" and not review.unmatched(0)
    confirm_all(review,4); review.go_next()
    assert "元のまま保存" not in review.summary.text()


def test_page_read_before_it_was_moved_is_not_shown(review):
    to_corrected(review); review.images.clear(); review.review_page(0)
    review.review_ready=True; review.set_placement((0,100,5,0))
    assert not review.review_ready
    review.jobs.pop(0).finish({i:PIXEL for i in range(4)})
    assert 0 not in review.images and not review.review_ready
    show_pages(review); assert review.review_ready


def test_cut_off_page_needs_a_check(review):
    to_corrected(review,lost=(0,))
    assert not review.clipping.isHidden()
    review.number.setText("4"); review.confirm()
    assert not review.reviews and "切れます" in review.info.text()
    review.clipping.setChecked(True); review.confirm(); show_pages(review)
    assert review.reviews[0]=={"number":4,"confirmed":True,"allow_clipping":True} and review.clipping.isHidden()


def test_other_base_needs_a_new_number_field(review):
    to_corrected(review); review.go_back(); review.go_back(); review.set_reference("sample.pdf"); review.go_next()
    job=review.jobs.pop(); assert job.args["reference_path"]=="sample.pdf"
    job.finish({"report":{**report_of("a"),"reference_sha256":"s"},"preview":{"image":PIXEL,"boxes":[]}})
    assert review.roi is None and not review.next.isEnabled()
