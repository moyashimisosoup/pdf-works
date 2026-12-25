import time

import pytest

np=pytest.importorskip("numpy")
cv2=pytest.importorskip("cv2")
fitz=pytest.importorskip("fitz")
pytest.importorskip("PySide6")
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from pdf_works.ui.smart_align_trial import Trial
from pdf_works.core.smart_align.manual import centered_matrix, parameters


def test_manual_geometry_roundtrip():
    m=centered_matrix((300,400),(400,300),90,101,1.5,-2)
    assert np.allclose(parameters(m,(300,400),(400,300)),(90,101,1.5,-2))


def wait(app,predicate,seconds=90,*,window=None,phase='task'):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        app.processEvents()
        if predicate():
            return
        QTest.qWait(20)
        if window is not None and window.job is None and window.pending_error:
            raise AssertionError(f"{phase}: {window.status.text()}")
    detail = "" if window is None else f"; status={window.status.text()}; action={getattr(window.job, 'action', None)}"
    raise AssertionError(f"Qt worker task timed out ({phase}){detail}")


def test_real_spawned_trial_review_and_save(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    h,w=720,520
    anchors=((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))
    im=np.full((h,w),255,np.uint8)
    for (x,y,xx,yy),label in zip(anchors,("FORM A","ID BOX","Q 12","END 7")):
        cv2.rectangle(im,(x+4,y+4),(xx-5,yy-5),0,2)
        cv2.putText(im,label,(x+7,y+32),cv2.FONT_HERSHEY_SIMPLEX,.55,0,1,cv2.LINE_AA)
    ref,scan,dest=(tmp_path/name for name in ("ref.pdf","scan.pdf","out.pdf"))
    with fitz.open() as d:
        p=d.new_page(width=w,height=h)
        p.insert_image(p.rect,stream=cv2.imencode(".png",im)[1].tobytes())
        d.save(ref)
    with fitz.open() as d:
        for n,angle in ((12,180),(3,0)):
            image=im.copy()
            cv2.putText(image,str(n),(225,230),cv2.FONT_HERSHEY_SIMPLEX,1,0,2)
            p=d.new_page(width=w,height=h)
            p.insert_image(p.rect,stream=cv2.imencode(".png",image)[1].tobytes())
            p.insert_text((220,320),f"ID {n}")
            p.set_rotation(angle)
        d.save(scan)
    original=scan.read_bytes()
    win=Trial()
    win.show()
    try:
        win.set_reference(str(ref))
        wait(app,lambda:win.job is None,window=win,phase='reference/export/cancel')
        assert win.reference_sha,win.status.text()
        win.scans=[str(scan)]
        area=win.reference_canvas.area()
        def xy(x,y):
            return QPoint(round(area.left()+x*area.width()/w),
                          round(area.top()+y*area.height()/h))
        QTest.mousePress(win.reference_canvas,Qt.MouseButton.LeftButton,pos=xy(210,190))
        QTest.mouseMove(win.reference_canvas,xy(320,265))
        QTest.mouseRelease(win.reference_canvas,Qt.MouseButton.LeftButton,pos=xy(320,265))
        assert win.roi is not None
        win.anchors=[(x/w,y/h,xx/w,yy/h) for x,y,xx,yy in anchors]
        win.update_controls()
        win.start_analysis()
        wait(app,lambda:win.job is None and win.preview is not None,window=win,phase='analysis/review preview')
        assert win.preview["corrected"] is not None,win.status.text()
        assert not win.number_image.image.isNull()
        assert win.number_image.image.width()<win.preview["corrected"]["width"]
        assert not win.confirm_button.isEnabled()
        win.accept_anchors.setChecked(True)
        for n in (12,3):
            assert win.confirm_button.isEnabled(),win.status.text()
            win.number.setText("十二" if n == 12 else "３")
            if win.clipping.isEnabled():
                win.clipping.setChecked(True)
            win.confirm()
            wait(app,lambda:win.job is None and win.preview is not None,window=win,phase='analysis/review preview')
        assert win.save_button.isEnabled(),win.status.text()
        # A changed reviewed number invalidates its previous confirmation.
        win.number.selectAll()
        QTest.keyClicks(win.number,"3")
        assert not win.save_button.isEnabled()
        win.confirm()
        assert win.save_button.isEnabled()
        monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *_:(str(dest),"PDF"))
        monkeypatch.setattr(QMessageBox,"question",lambda *_:QMessageBox.StandardButton.Yes)
        win.save()
        wait(app,lambda:win.job is None,window=win,phase='reference/export/cancel')
        assert dest.exists(),win.status.text()
        with fitz.open(dest) as out:
            assert len(out)==2
            assert "ID 3" in out[0].get_text()
            assert "ID 12" in out[1].get_text()
        assert scan.read_bytes()==original
    finally:
        if win.job:
            win.cancel()
            wait(app,lambda:win.job is None,window=win,phase='reference/export/cancel')
        win.close()


def test_integrated_source_gate_and_output(tmp_path):
    from types import SimpleNamespace
    from pdf_works.core.page_edit import EditSession
    from pdf_works.ui.smart_align_dialog import SmartAlignDialog, current_source
    app=QApplication.instance() or QApplication([])
    source=str(tmp_path/"source.pdf")
    session=EditSession(2)
    w=SimpleNamespace(_session=session,_pdf_path=source,_source_sizes=[(300,400)]*2,
                      _dirty=lambda:False)
    assert current_source(w)==source
    session.reverse()
    with pytest.raises(ValueError):
        current_source(w)
    session.undo()
    assert current_source(w)==source
    session.rotate(0,90)
    with pytest.raises(ValueError):
        current_source(w)
    w._session=None
    assert current_source(w) is None
    d=SmartAlignDialog(None,[source])
    assert d.trial.scans==[source]
    assert not d.trial.open_output_button.isEnabled()
    output=str(tmp_path/"out.pdf")
    d.trial.saved(output,{"pages":2})
    d.trial.update_controls()
    assert d.trial.open_output_button.isEnabled()
    d.trial.open_saved()
    assert d.output_path==output
    assert d.result()==int(d.DialogCode.Accepted)


def test_experimental_numeral_controls_invalidate_and_require_model(monkeypatch,tmp_path):
    app=QApplication.instance() or QApplication([])
    win=Trial()
    try:
        win.reference="reference.pdf"
        win.reference_sha="a"*64
        win.scans=["scan.pdf"]
        win.roi=(.1,.1,.2,.2)
        win.update_controls()
        assert win.number_mode.currentData()=="arabic"
        assert win.analyze_button.isEnabled()
        win.report={"pages":[{}]}
        win.reviews={0:{"number":1}}
        win.number_mode.setCurrentIndex(1)
        assert win.report is None and not win.reviews
        assert not win.analyze_button.isEnabled()
        monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *_:(str(tmp_path/"ppocr.onnx"),"ONNX"))
        win.choose_numeral_model()
        assert win.analyze_button.isEnabled()
        sent=[]
        monkeypatch.setattr(win,"launch",lambda action,args,callback:sent.append((action,args)))
        win.start_analysis()
        assert sent[0][0]=="analyze"
        assert sent[0][1]["number_mode"]=="kanji"
        assert sent[0][1]["numeral_model"].endswith("ppocr.onnx")
        assert sent[0][1]["number_maximum"]==40
        win.model=None
        win.number_mode.setCurrentIndex(2)
        assert not win.analyze_button.isEnabled()
        win.model="mnist.onnx"
        win.update_controls()
        assert win.analyze_button.isEnabled()
        win.number_mode.setCurrentIndex(0)
        assert win.analyze_button.isEnabled()
    finally:
        win.close()

def test_local_sequence_mode_requires_bundle_and_range(monkeypatch,tmp_path):
    app=QApplication.instance() or QApplication([])
    win=Trial()
    try:
        win.reference="reference.pdf";win.reference_sha="a"*64
        win.scans=["scan.pdf"];win.roi=(.1,.1,.2,.2)
        index=win.number_mode.findData("sequence_local")
        assert index>=0
        win.number_mode.setCurrentIndex(index)
        assert not win.analyze_button.isEnabled()
        monkeypatch.setattr(QFileDialog,"getExistingDirectory",lambda *_:str(tmp_path))
        win.choose_numeral_model()
        win.maximum.setValue(40)
        assert win.analyze_button.isEnabled()
        sent=[]
        monkeypatch.setattr(win,"launch",lambda action,args,callback:sent.append((action,args)))
        win.start_analysis()
        assert sent[0][1]["sequence_bundle"]==str(tmp_path)
        assert sent[0][1]["number_mode"]=="sequence_local"
        assert not win.save_button.isEnabled()
    finally:win.close()

def test_frozen_ctc_evaluation_visibility_is_explicit(monkeypatch):
    import sys
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(sys,"frozen",True,raising=False)
    normal=Trial();local=Trial(local_ctc_evaluation=True)
    integrated=Trial(integrated=True,local_ctc_evaluation=True)
    try:
        assert normal.numeral_row.isHidden()
        assert not local.numeral_row.isHidden()
        assert integrated.numeral_row.isHidden()
    finally:
        normal.close();local.close();integrated.close()
