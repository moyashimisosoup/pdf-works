import os
from types import SimpleNamespace
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6.QtPrintSupport")
from PySide6.QtCore import Qt, QMarginsF, QRectF
from PySide6.QtGui import QImage, QPainter, QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from pdf_works.ui.print_dialog import PrintDialog, paint_preview, draw_print_page, layout_rects
from pdf_works.core.printing import placement


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def virtual_printer(printer, path):
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setResolution(300)
    printer.setCopyCount(1)
    assert printer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Portrait, QMarginsF(36,36,36,36), QPageLayout.Unit.Point))
    printer.setFullPage(False)
    return printer


def test_virtual_pdf_print_physical_placement(app, tmp_path):
    import pymupdf as fitz
    path = tmp_path/"virtual.pdf"
    printer = virtual_printer(QPrinter(QPrinter.PrinterMode.HighResolution), path)
    full, area = layout_rects(printer)
    rect = placement((72,72),(area.width(),area.height()),"actual")
    image = QImage(300,300,QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.black)
    sheet = paint_preview(full,area,rect,image)
    assert not sheet.isNull()
    assert sheet.pixelColor(sheet.width()//2,sheet.height()//2).red() < 20
    painter = QPainter()
    assert painter.begin(printer)
    draw_print_page(painter,printer,rect,image)
    assert printer.newPage()
    draw_print_page(painter,printer,rect,image)
    assert painter.end()
    with fitz.open(path) as doc:
        assert len(doc)==2
        for p in doc:
            pix=p.get_pixmap()
            x,y,w,h=rect
            left=round(area.x()+x)
            top=round(area.y()+y)
            assert pix.pixel(left+36,top+36)[0]<20
            assert pix.pixel(left-8,top+36)[0]>230
            assert pix.pixel(left+80,top+36)[0]>230


def test_preview_gate_and_cancel_without_spool(app,tmp_path,monkeypatch):
    class Bridge:
        def __init__(self):
            self.calls=[]
        def send(self,op,**kwargs):
            self.calls.append((op,kwargs))
            return len(self.calls)
    window=QMainWindow()
    window._session=SimpleNamespace(snapshot=lambda:[(0,0),(1,0)],
        fine_snapshot=lambda:[0,0],geometry_snapshot=lambda:[None,None])
    window._selected_rows=lambda:[1]
    window._generation=4
    window._bridge=Bridge()
    class VirtualDialog(PrintDialog):
        def printer_ready(self):
            return True
    dialog=VirtualDialog(window)
    target=tmp_path/"must-not-exist.pdf"
    virtual_printer(dialog.printer,target)
    dialog.invalidate()
    dialog.scope.setCurrentIndex(dialog.scope.findData("selected"))
    assert dialog.rows()==[1]
    assert not dialog.print_button.isEnabled()
    dialog.inspect()
    assert window._bridge.calls[-1][0]=="print_inspect"
    assert window._bridge.calls[-1][1]["pages"]==[(1,0)]
    rect=placement((72,72),dialog.area,"fit")
    dialog.reply(dict(id=99,status="ok",plans=[rect]))
    assert dialog.pending==1
    dialog.reply(dict(id=1,status="ok",plans=[rect]))
    assert window._bridge.calls[-1][0]=="print_render"
    assert not dialog.print_button.isEnabled()
    dialog.reply(dict(id=2,status="ok",rect=rect,image=dict(width=2,height=2,stride=6,samples=bytes(12))))
    assert dialog.print_button.isEnabled()
    monkeypatch.setattr(QMessageBox,"question",lambda *a: QMessageBox.StandardButton.No)
    dialog.confirm()
    assert len(window._bridge.calls)==2
    assert not target.exists()
    dialog.inspect()
    assert dialog.pending==3
    dialog.reject()
    dialog.reply(dict(id=3,status="ok",plans=[rect]))
    assert dialog.pending is None
    assert len(window._bridge.calls)==3
    assert not target.exists()
    window.close()


def test_spool_thread_virtual_pdf(app,tmp_path):
    import pymupdf as fitz
    from pdf_works.ui.print_dialog import SpoolThread
    path=tmp_path/"threaded.pdf"
    printer=virtual_printer(QPrinter(QPrinter.PrinterMode.HighResolution),path)
    _,area=layout_rects(printer)
    rect=placement((72,72),(area.width(),area.height()),"actual")
    image=QImage(300,300,QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.black)
    job=SpoolThread(printer,2)
    job.start()
    try:
        job.submit(rect,image)
        assert job.events.get(timeout=15)==("page",1,"")
        job.submit(rect,image)
        assert job.events.get(timeout=15)==("done",2,"")
    finally:
        job.cancelled.set()
        job.join(15)
    assert not job.is_alive()
    with fitz.open(path) as doc:
        assert len(doc)==2


def test_spool_cancel_before_first_page(app,tmp_path):
    from pdf_works.ui.print_dialog import SpoolThread
    target=tmp_path/"cancelled.pdf"
    printer=virtual_printer(QPrinter(QPrinter.PrinterMode.HighResolution),target)
    job=SpoolThread(printer,1)
    job.cancelled.set()
    job.start()
    try:
        assert job.events.get(timeout=5)==("cancelled",0,"")
    finally:
        job.join(5)
    assert not target.exists()


def test_spool_thread_mixed_orientation_virtual_pdf(app,tmp_path):
    import pymupdf as fitz
    from pdf_works.ui.print_dialog import SpoolThread
    target=tmp_path/"mixed.pdf"
    printer=virtual_printer(QPrinter(QPrinter.PrinterMode.HighResolution),target)
    layouts=[]
    for direction in (QPageLayout.Orientation.Portrait,QPageLayout.Orientation.Landscape):
        assert printer.setPageOrientation(direction)
        layouts.append((*layout_rects(printer),direction))
    image=QImage(300,300,QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.black)
    job=SpoolThread(printer,2)
    job.start()
    try:
        for i,layout in enumerate(layouts):
            area=layout[1]
            rect=placement((72,72),(area.width(),area.height()),"actual")
            job.submit(rect,image,layout)
            assert job.events.get(timeout=15)==(("page",1,"") if i==0 else ("done",2,""))
    finally:
        job.cancelled.set()
        job.join(15)
    assert not job.is_alive()
    with fitz.open(target) as doc:
        assert len(doc)==2
        assert doc[0].rect.height>doc[0].rect.width
        assert doc[1].rect.width>doc[1].rect.height
