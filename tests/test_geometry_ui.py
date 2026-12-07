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
