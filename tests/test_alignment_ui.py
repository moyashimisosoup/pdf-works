"""Offscreen Qt smoke: side-by-side/overlay, A-only transforms, export request."""
from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_works.ui.alignment_dialog import AlignmentDialog
from pdf_works.workers.bridge import PdfBridge


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_one_pair_dialog_controls_and_worker_payload(app, tmp_path, monkeypatch):
    monkeypatch.setattr(PdfBridge, "start", lambda self: None)
    dialog = AlignmentDialog()
    dialog.show()
    app.processEvents()
    try:
        assert not dialog.save_button.isEnabled()
        dialog._source = tmp_path / "answer.pdf"
        dialog._reference = tmp_path / "reference.pdf"
        dialog._preview_request = 11
        a = bytes([225, 70, 60] * 12)
        b = bytes([240, 240, 245] * 20)
        dialog._receive({
            "id": 11, "op": "align_preview", "status": "ok",
            "source_pages": 2, "reference_pages": 1,
            "source_size": (300, 400), "reference_size": (310, 430),
            "images": {
                "a": {"width": 3, "height": 4, "stride": 9, "samples": a},
                "b": {"width": 4, "height": 5, "stride": 12, "samples": b},
            },
        })
        assert dialog.save_button.isEnabled()
        assert "全2ページ" in dialog.page_info.text()
        dialog.mode.setCurrentIndex(1)
        dialog.opacity.setValue(65)
        dialog.scale.setValue(102.5)
        dialog.x_offset.setValue(1.5)
        dialog.y_offset.setValue(-2.0)
        dialog._redraw()
        assert dialog.display.currentIndex() == 1
        assert not dialog.overlay_preview.pixmap().isNull()
        # Display zoom changes only the view, not the PDF transformation.
        initial_scale = dialog.scale.value()
        normal_view = dialog.overlay_preview.transform().m11()
        dialog.zoom_combo.setCurrentIndex(dialog.zoom_combo.findData(300))
        app.processEvents()
        assert dialog.overlay_preview.transform().m11() > normal_view
        assert dialog.scale.value() == initial_scale
        dialog.zoom_combo.setCurrentIndex(dialog.zoom_combo.findData(100))
        app.processEvents()

        # Grab A at its visible center. Dragging moves A in physical mm,
        # reflected in the exact values forwarded to the export worker.
        dialog.scale.setValue(100)
        dialog.x_offset.setValue(0)
        dialog.y_offset.setValue(0)
        dialog._redraw()
        app.processEvents()
        canvas = dialog.overlay_preview
        centre = canvas.mapFromScene(canvas._a_item.sceneBoundingRect().center())
        before_b = canvas._b_item.pos()
        QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=centre)
        QTest.mouseMove(canvas.viewport(), pos=centre + QPoint(24, 18))
        QTest.mouseRelease(
            canvas.viewport(), Qt.MouseButton.LeftButton,
            pos=centre + QPoint(24, 18),
        )
        assert dialog.x_offset.value() > 0
        assert dialog.y_offset.value() > 0
        assert canvas._b_item.pos() == before_b
        dialog.scale.setValue(102.5)
        dialog.x_offset.setValue(1.5)
        dialog.y_offset.setValue(-2.0)
        target = tmp_path / "output.pdf"
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda *args: (str(target), "PDF (*.pdf)"),
        )
        requests = []
        monkeypatch.setattr(
            dialog._bridge, "send",
            lambda op, **kw: requests.append((op, kw)) or 31,
        )
        dialog._save()
        assert requests[0][0] == "align_export"
        assert requests[0][1]["source"] == str(dialog._source)
        assert requests[0][1]["reference"] == str(dialog._reference)
        assert requests[0][1]["percent"] == 102.5
        assert requests[0][1]["x_mm"] == 1.5
        assert requests[0][1]["y_mm"] == -2.0
        assert dialog._exporting
        monkeypatch.setattr(
            QMessageBox, "information", lambda *args: QMessageBox.StandardButton.Ok,
        )
        dialog._receive({
            "id": 31, "op": "align_export", "status": "ok",
            "destination": str(target), "pages": 2,
        })
        assert not dialog._exporting
        assert dialog.save_button.isEnabled()
    finally:
        dialog._exporting = False
        dialog.close()
        app.processEvents()


def test_form_preview_requires_explicit_visual_only_consent(app, monkeypatch, tmp_path):
    monkeypatch.setattr(PdfBridge, "start", lambda self: None)
    dialog = AlignmentDialog()
    dialog.show()
    app.processEvents()
    try:
        dialog._source = tmp_path / "form.pdf"
        dialog._reference = tmp_path / "reference.pdf"
        a = bytes([225, 70, 60] * 12)
        b = bytes([240, 240, 245] * 20)
        response = {
            "op": "align_preview", "status": "ok",
            "source_pages": 1, "reference_pages": 1,
            "source_size": (300, 400), "reference_size": (310, 430),
            "images": {
                "a": {"width": 3, "height": 4, "stride": 9, "samples": a},
                "b": {"width": 4, "height": 5, "stride": 12, "samples": b},
            },
        }
        dialog._preview_request = 9
        dialog._receive({**response, "id": 9, "source_issues": ["widgets"]})
        assert dialog.visual_warning.isVisible()
        assert dialog.visual_consent.isVisible()
        assert not dialog.save_button.isEnabled()
        dialog.visual_consent.setChecked(True)
        assert dialog.save_button.isEnabled()
        target = tmp_path / "visual_only.pdf"
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda *args: (str(target), "PDF (*.pdf)"),
        )
        requests = []
        monkeypatch.setattr(
            dialog._bridge, "send",
            lambda op, **kw: requests.append((op, kw)) or 23,
        )
        dialog._save()
        assert requests[0][1]["allow_visual_only"] is True
        dialog._exporting = False

        dialog._preview_request = 10
        dialog._receive({**response, "id": 10, "source_issues": ["signature"]})
        assert dialog.visual_warning.isVisible()
        assert not dialog.save_button.isEnabled()
        assert not dialog.visual_consent.isVisible()
    finally:
        dialog._exporting = False
        dialog.close()
        app.processEvents()


def test_precision_keys_continuous_zoom_and_detail_refresh(app, tmp_path, monkeypatch):
    monkeypatch.setattr(PdfBridge, "start", lambda self: None)
    dialog = AlignmentDialog()
    dialog.show()
    app.processEvents()
    try:
        dialog._source = tmp_path / "a.pdf"
        dialog._reference = tmp_path / "b.pdf"
        dialog._preview_request = 9
        def image(w, h):
            return {"width": w, "height": h, "stride": w * 3,
                    "samples": bytes([140, 140, 140]) * (w * h)}
        response = {
            "op": "align_preview", "id": 9, "status": "ok",
            "source_pages": 1, "reference_pages": 1,
            "source_size": (300, 400), "reference_size": (310, 430),
            "images": {"a": image(300, 400), "b": image(310, 430)},
        }
        dialog._receive(response)
        dialog.mode.setCurrentIndex(1)
        app.processEvents()
        canvas = dialog.overlay_preview
        canvas.setFocus()
        original_b = canvas._b_item.pos()
        QTest.keyClick(canvas, Qt.Key.Key_Right)
        QTest.keyClick(canvas, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClick(canvas, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)
        assert dialog.x_offset.value() == pytest.approx(0.09)
        assert dialog.y_offset.value() == pytest.approx(1.0)
        assert canvas._b_item.pos() == original_b
        initial = (dialog.x_offset.value(), dialog.y_offset.value(), dialog.scale.value())
        # A fractional wheel notch must change only the view. Send actual Qt
        # wheel event directly to the viewport, as the OS would.
        pos = canvas.viewport().rect().center()
        event = QWheelEvent(QPointF(pos), QPointF(canvas.viewport().mapToGlobal(pos)),
                            QPoint(), QPoint(0, 30), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.ControlModifier,
                            Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(canvas.viewport(), event)
        assert canvas.zoom_percent == pytest.approx(100 * 1.1 ** 0.25)
        assert dialog.zoom_combo.currentData() == pytest.approx(canvas.zoom_percent)
        assert initial == (dialog.x_offset.value(), dialog.y_offset.value(), dialog.scale.value())
        canvas.set_zoom_percent(300)
        app.processEvents()
        start = canvas.viewport().rect().center()
        QTest.mousePress(canvas.viewport(), Qt.MouseButton.MiddleButton, pos=start)
        QTest.mouseMove(canvas.viewport(), pos=start + QPoint(30, 20))
        QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.MiddleButton, pos=start + QPoint(30, 20))
        assert initial == (dialog.x_offset.value(), dialog.y_offset.value(), dialog.scale.value())

        # The detail refresh changes pixels only, not the scene, placement,
        # user-adjusted offsets or confirmation state.
        sent = []
        monkeypatch.setattr(dialog._bridge, "send",
                            lambda op, **kw: sent.append((op, kw)) or 40)
        dialog._detail_timer.stop()
        dialog._request_detail()
        assert sent[-1][0] == "align_detail"
        scene_before = canvas.sceneRect()
        zoom_before = canvas.transform()
        a_before = canvas._a_item.sceneBoundingRect()
        dialog._receive({**response, "op": "align_detail", "id": 40,
                         "images": {"a": image(600, 800), "b": image(620, 860)}})
        assert canvas.sceneRect() == scene_before
        assert canvas.transform() == zoom_before
        after = canvas._a_item.sceneBoundingRect()
        assert (after.x(), after.y(), after.width(), after.height()) == pytest.approx(
            (a_before.x(), a_before.y(), a_before.width(), a_before.height()))
        assert canvas._b_item.pixmap().width() == 620
        assert initial == (dialog.x_offset.value(), dialog.y_offset.value(), dialog.scale.value())
    finally:
        dialog.close()
        app.processEvents()


@pytest.mark.parametrize("first", ["a", "b"])
def test_single_file_preview_and_stale_response(app, tmp_path, monkeypatch, first):
    monkeypatch.setattr(PdfBridge, "start", lambda self: None)
    dialog = AlignmentDialog()
    dialog.show()
    app.processEvents()
    try:
        requests = []
        monkeypatch.setattr(dialog._bridge, "send",
                            lambda op, **kw: requests.append((op, kw)) or len(requests))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *args: (str(tmp_path / (first + ".pdf")), "PDF (*.pdf)"))
        dialog._choose(first)
        assert requests[0][0] == "align_single"
        assert not dialog.save_button.isEnabled()
        assert not dialog.scale.isEnabled()
        image = {"width": 4, "height": 5, "stride": 12, "samples": bytes([140, 140, 140]) * 20}
        preview = dialog.a_preview if first == "a" else dialog.b_preview
        other = dialog.b_preview if first == "a" else dialog.a_preview
        dialog._receive({"op": "align_single", "id": 99, "status": "ok", "image": image})
        assert first not in dialog._images
        dialog._receive({"op": "align_single", "id": 1, "status": "ok", "image": image})
        assert first in dialog._images
        assert preview.pixmap() is not None and not preview.pixmap().isNull()
        assert other.text()
        assert not dialog.save_button.isEnabled()
        assert "次に" in dialog.message.text()
        second = "b" if first == "a" else "a"
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *args: (str(tmp_path / (second + ".pdf")), "PDF (*.pdf)"))
        dialog._choose(second)
        assert requests[-1][0] == "align_preview"
        assert not preview.pixmap().isNull()
        assert not dialog.save_button.isEnabled()
        dialog._receive({"op": "align_preview", "id": 2, "status": "ok",
                         "source_pages": 1, "reference_pages": 1,
                         "source_size": (300, 400), "reference_size": (300, 400),
                         "images": {"a": image, "b": image}})
        assert dialog.save_button.isEnabled()
        assert dialog.scale.isEnabled()
    finally:
        dialog.close()
        app.processEvents()


@pytest.mark.parametrize("first", ["a", "b"])
def test_ab_drop_routes_single_local_pdf(app, tmp_path, monkeypatch, first):
    from PySide6.QtCore import QMimeData, QUrl, QPoint, QPointF, Qt
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from pdf_works.ui.widgets.combo_box import SoftComboBox
    monkeypatch.setattr(PdfBridge, "start", lambda self: None)
    dialog = AlignmentDialog()
    try:
        assert isinstance(dialog.zoom_combo, SoftComboBox)
        requests = []
        monkeypatch.setattr(dialog._bridge, "send", lambda op, **kw: requests.append((op, kw)) or len(requests))
        path = tmp_path / "test.pdf"
        path.write_bytes(b"synthetic")
        other = tmp_path / "other.txt"
        other.write_text("not a PDF")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(other))])
        assert dialog._drop_pdf(mime) is None
        mime.setUrls([QUrl.fromLocalFile(str(path)), QUrl.fromLocalFile(str(path))])
        assert dialog._drop_pdf(mime) is None
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        assert dialog._drop_pdf(mime) == path
        target = dialog.a_preview if first == "a" else dialog.b_preview
        enter = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert dialog.eventFilter(target, enter) and enter.isAccepted()
        drop = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert dialog.eventFilter(target, drop) and drop.isAccepted()
        assert requests == [("align_single", {"path": str(path)})]
        assert (dialog._source if first == "a" else dialog._reference) == path
        assert (dialog._reference if first == "a" else dialog._source) is None
        dialog._exporting = True
        assert dialog._drop_pdf(mime) is None
        dialog._exporting = False
    finally:
        dialog.close()
        app.processEvents()
