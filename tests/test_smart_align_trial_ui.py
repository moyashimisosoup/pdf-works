import time

import pytest

np=pytest.importorskip("numpy")
cv2=pytest.importorskip("cv2")
fitz=pytest.importorskip("pymupdf")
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


def test_corrections_are_separate_from_order(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    h,w=720,520
    anchors=((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))
    ref,scan=tmp_path/"ref.pdf",tmp_path/"scan.pdf"
    def draw(page,number=None):
        for (x,y,xx,yy),label in zip(anchors,("FORM A","ID BOX","Q 12","END 7")):
            page.draw_rect(fitz.Rect(x+4,y+4,xx-5,yy-5),width=2)
            page.insert_text((x+12,y+32),label,fontsize=18)
        page.draw_rect(fitz.Rect(210,190,320,265))
        if number:
            page.insert_text((245,240),number,fontsize=36)
    with fitz.open() as d:
        draw(d.new_page(width=w,height=h))
        d.save(ref)
    with fitz.open() as plain, fitz.open() as d:
        draw(plain.new_page(width=w,height=h),"7")
        # 95 % of the reference, moved right and down.
        d.new_page(width=w,height=h).show_pdf_page(fitz.Rect(20,25,20+.95*w,25+.95*h),plain,0)
        d.save(scan)
    win=Trial()
    win.show()
    try:
        win.set_reference(str(ref))
        wait(app,lambda:win.job is None,window=win)
        win.scans=[str(scan)]
        win.roi=(210/w,190/h,320/w,265/h)
        win.anchors=[(x/w,y/h,xx/w,yy/h) for x,y,xx,yy in anchors]
        win.update_controls()
        win.start_analysis()
        wait(app,lambda:win.job is None and win.preview is not None,window=win)
        win.accept_anchors.setChecked(True)
        ready=lambda:win.job is None and win.preview is not None
        boxes={}
        for row,name in ((1,"position"),(2,"size"),(0,"both")):
            win.clipping.setChecked(True)
            win.number.setText("7")
            win.confirm()
            wait(app,ready,window=win)
            assert win.save_button.isEnabled()
            win.correction.setCurrentIndex(row)
            assert not win.reviews and not win.save_button.isEnabled()
            wait(app,ready,window=win)
            crop=win.number_image.image
            dark=[(x,y) for y in range(crop.height()) for x in range(crop.width())
                  if crop.pixelColor(x,y).red()<90]
            inner=[p for p in dark if .15*crop.width()<p[0]<.85*crop.width()
                   and .15*crop.height()<p[1]<.85*crop.height()]
            assert len(inner)>50,name  # The digit stays inside the shown box.
            win.clipping.setChecked(True)
            win.number.setText("7")
            win.confirm()
            dest=tmp_path/f"{name}.pdf"
            monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *_,d=dest:(str(d),"PDF"))
            monkeypatch.setattr(QMessageBox,"question",lambda *_:QMessageBox.StandardButton.Yes)
            wait(app,ready,window=win)
            win.save()
            wait(app,lambda:win.job is None,window=win)
            assert dest.exists(),win.status.text()
            with fitz.open(dest) as out:
                boxes[name]=max((p["rect"] for p in out[0].get_drawings()),key=lambda r:r.width*r.height)
        # The answer box is 110 points wide on the reference and 104.5 on the scan.
        assert boxes["both"].width==pytest.approx(110,abs=.8)
        assert boxes["both"].x0==pytest.approx(210,abs=1)
        assert boxes["position"].width==pytest.approx(104.5,abs=.05)
        # The middle of the anchors stays matched; the rest is 95 % away from it.
        fx=sum(x+xx for x,_,xx,_ in anchors)/8
        fy=sum(y+yy for _,y,_,yy in anchors)/8
        assert boxes["position"].x0==pytest.approx(fx+.95*(210-fx),abs=1)
        assert boxes["position"].y0==pytest.approx(fy+.95*(190-fy),abs=1)
        assert boxes["size"].width==pytest.approx(110,abs=.8)
        # Scaled around the middle of the paper; the scan's offset remains.
        assert boxes["size"].x0==pytest.approx(260+(20+.95*210-260)/.95,abs=1)
    finally:
        if win.job:
            win.cancel()
            wait(app,lambda:win.job is None)
        win.close()
