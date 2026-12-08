import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication,QDialogButtonBox
from pdf_works.ui.image_io_dialog import ImageExportDialog,ImageImportDialog


def test_scope_and_jpeg_controls():
    app=QApplication.instance() or QApplication([])
    d=ImageExportDialog(12,[1,4])
    d.scope.setCurrentIndex(d.scope.findData("selected"))
    assert d.configuration()["rows"]==[1,4]
    d.scope.setCurrentIndex(d.scope.findData("range"))
    d.first.setValue(5)
    d.last.setValue(8)
    assert d.configuration()["rows"]==[4,5,6,7]
    d.last.setValue(3)
    assert not d.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    d.format.setCurrentIndex(d.format.findData("jpg"))
    assert d.quality.isEnabled()
    d.close()


def test_import_order():
    app=QApplication.instance() or QApplication([])
    d=ImageImportDialog()
    assert not d.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    d.files.addItems(["one.png","two.jpg"])
    d.sync()
    d.files.setCurrentRow(1)
    d.move(-1)
    assert d.configuration()["paths"]==["two.jpg","one.png"]
    d.remove()
    assert d.configuration()["paths"]==["one.png"]
    d.close()


def test_common_output_formats_and_scope():
    from pdf_works.ui.output_dialog import OutputDialog
    app=QApplication.instance() or QApplication([])
    d=OutputDialog(12,[2,5])
    assert d.configuration()["fmt"]=="pdf"
    assert not d.dpi.isEnabled()
    d.scope.setCurrentIndex(d.scope.findData("selected"))
    assert d.rows()==[2,5]
    for fmt in ("split","print","png","jpg"):
        d.format.setCurrentIndex(d.format.findData(fmt))
        assert d.configuration()["fmt"]==fmt
        assert d.dpi.isEnabled()==(fmt in ("png","jpg"))
        assert d.quality.isEnabled()==(fmt=="jpg")
    d.close()
