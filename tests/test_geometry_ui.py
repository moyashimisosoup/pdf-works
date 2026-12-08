import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from pdf_works.ui.editor_window import EditWindow
from pdf_works.ui.geometry_dialog import GeometryDialog
from pdf_works.core.page_edit import EditSession


def test_geometry_preview_required(monkeypatch):
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(EditWindow,"_start_worker",lambda self:None)
    win=EditWindow()
    win._session=EditSession(3)
    win._source_sizes=[(400.,600.)]*3
    win._saved_snapshot=win._session.snapshot()
    win._pdf_path="synthetic.pdf"
    win._refresh_pages(0)
    sent=[]
    monkeypatch.setattr(win._bridge,"send",lambda op,**kw:sent.append((op,kw)) or 99)
    dialog=GeometryDialog(win)
    assert not dialog.save_button.isEnabled()
    dialog.preview()
    assert sent[-1][0]=="geometry_preview"
    assert sent[-1][1]["pages"]==[(0,0)]
    dialog.reply({"id":99,"op":"geometry_preview","status":"ok","size_mm":[210,297],
                  "image":{"width":1,"height":1,"stride":3,"samples":b"\xff\xff\xff"}})
    assert dialog.save_button.isEnabled()
    dialog.margin.setValue(10)
    assert not dialog.save_button.isEnabled()
    dialog.close()
    win.close()


def test_geometry_mouse_crop_and_placement(monkeypatch):
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(EditWindow,"_start_worker",lambda self:None)
    win=EditWindow()
    win._session=EditSession(1)
    win._source_sizes=[(400.,600.)]
    win._saved_snapshot=win._session.snapshot()
    win._pdf_path="synthetic.pdf"
    win._refresh_pages(0)
    sent=[]
    monkeypatch.setattr(win._bridge,"send",lambda op,**kw:sent.append((op,kw)) or len(sent))
    dialog=GeometryDialog(win)
    dialog.show()
    app.processEvents()
    image={"width":2,"height":3,"stride":6,"samples":b"\xff"*18}
    dialog.source_button.click()
    assert sent[-1][0]=="geometry_source"
    dialog.reply(dict(id=len(sent),op="geometry_source",status="ok",size_mm=[200,300],image=image))
    app.processEvents()
    rect=dialog.source_canvas.paper_rect()
    a=QPoint(round(rect.left()+rect.width()*.1),round(rect.top()+rect.height()*.1))
    b=QPoint(round(rect.left()+rect.width()*.9),round(rect.top()+rect.height()*.9))
    QTest.mousePress(dialog.source_canvas,Qt.MouseButton.LeftButton,pos=a)
    QTest.mouseMove(dialog.source_canvas,b)
    QTest.mouseRelease(dialog.source_canvas,Qt.MouseButton.LeftButton,pos=b)
    assert dialog.crop[0].value()==pytest.approx(20,abs=2)
    assert dialog.crop[1].value()==pytest.approx(30,abs=2)
    assert not dialog.save_button.isEnabled()
    dialog.preview()
    dialog.reply(dict(id=len(sent),op="geometry_preview",status="ok",size_mm=[210,297],image=image))
    app.processEvents()
    assert dialog.save_button.isEnabled()
    rect=dialog.output_canvas.paper_rect()
    a=rect.center().toPoint()
    b=QPoint(a.x()+round(rect.width()*.05),a.y())
    QTest.mousePress(dialog.output_canvas,Qt.MouseButton.LeftButton,pos=a)
    QTest.mouseMove(dialog.output_canvas,b)
    QTest.mouseRelease(dialog.output_canvas,Qt.MouseButton.LeftButton,pos=b)
    assert dialog.offset[0].value()==pytest.approx(10.5,abs=2)
    assert sent[-1][0]=="geometry_preview"
    assert not dialog.save_button.isEnabled()
    dialog.close()
    win.close()


def test_apply_validated_geometry_and_reopen_settings(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(EditWindow,"_start_worker",lambda self:None)
    win=EditWindow()
    win._session=EditSession(2)
    win._source_sizes=[(400.,600.)]*2
    win._saved_snapshot=win._session.snapshot()
    win._pdf_path="synthetic.pdf"
    win._refresh_pages(0)
    sent=[]
    monkeypatch.setattr(win._bridge,"send",lambda op,**kw:sent.append((op,kw)) or len(sent))
    dialog=GeometryDialog(win)
    dialog.paper.setCurrentIndex(dialog.paper.findData("A4"))
    dialog.reviewed=dialog.config()
    dialog.apply()
    assert sent[-1][0]=="geometry_validate"
    dialog.reply(dict(id=len(sent),op="geometry_validate",status="ok"))
    rows,cfg=dialog.applied
    win._session.set_geometry_many(rows,cfg)
    win._refresh_pages(0)
    assert win._dirty()
    assert win._sizes[0][0]==pytest.approx(210*72/25.4,abs=.1)
    assert not win._edit_buttons["left"].isEnabled()
    assert not win.roi_export.isEnabled()
    again=GeometryDialog(win)
    assert again.paper.currentData()=="A4"
    again.clear_geometry()
    assert again.applied[1] is None
    win._edit(("undo",))
    assert not win._dirty()
    win._edit(("redo",))
    assert win._dirty()
    monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
    win.close()
