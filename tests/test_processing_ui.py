import os
from types import SimpleNamespace
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication,QMainWindow
from pdf_works.ui.process_dialog import ProcessDialog


@pytest.mark.parametrize("kind",["quality","stamp"])
def test_process_preview_gate(kind):
    app=QApplication.instance() or QApplication([])
    window=QMainWindow()
    window._session=SimpleNamespace(snapshot=lambda:[(0,0),(1,0)],fine_snapshot=lambda:[0,0],
                                    geometry_snapshot=lambda:[None,None])
    window._selected_rows=lambda:[1]
    window._generation=3
    calls=[]
    def send(op,**kwargs):
        calls.append((op,kwargs))
        return len(calls)
    window._bridge=SimpleNamespace(send=send)
    d=ProcessDialog(window,kind)
    d.scope.setCurrentIndex(d.scope.findData("selected"))
    assert not d.save_button.isEnabled()
    d.preview()
    assert calls[0][1]["pages"]==[(1,0)]
    image=dict(width=2,height=2,stride=6,samples=bytes(12))
    d.reply(dict(id=1,status="ok",before=image,after=image))
    if kind=="quality":
        assert not d.save_button.isEnabled()
        d.ack.setChecked(True)
    assert d.save_button.isEnabled()
    d.finish()
    assert d.applied["pages"]==[(0,0),(1,0)]
    assert d.applied["apply_indices"]==[1]
    window.close()
