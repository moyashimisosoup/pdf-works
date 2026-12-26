"""Capture real Qt widget pixels on Windows CI, with synthetic PDF content.

This is a *CI-hosted preview*, NOT a screenshot of the user's own desktop.
The PDF worker is intentionally disabled so this checks only UI rendering.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")

import pymupdf as fitz
from PySide6.QtWidgets import QApplication, QLabel
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from pdf_works.core.page_edit import EditSession
from pdf_works.ui.editor_window import EditWindow
from pdf_works.ui.main_window import rgb_to_pixmap


def assert_visible_glyphs(font) -> None:
    """Detect visibly identical missing-glyph boxes in actual Qt widget pixels."""
    from PySide6.QtCore import Qt
    label = QLabel()
    label.setFont(font)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet("background:#FFFFFF; color:#000000; border:0;")
    label.resize(80, 64)
    images = []
    for char in ("開", "保", "回", "A", "B", "2"):
        label.setText(char)
        image = label.grab().toImage()
        if image.isNull() or all(image.pixelColor(x, y) == QColor("#FFFFFF")
                                for x in range(image.width()) for y in range(image.height())):
            raise RuntimeError(f"Blank widget glyph: {ord(char):04X}")
        if any(image == previous for previous in images):
            raise RuntimeError(f"Identical widget glyph rendering: {ord(char):04X}")
        images.append(image)
    label.close()


def capture(output: Path, pdf_path: Path) -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")  # Match pdf_works.__main__ on Windows.
    from pdf_works.ui.typography import font_for_preset, has_ui_glyphs
    app.setFont(font_for_preset())
    if not has_ui_glyphs(app.font()):
        raise RuntimeError("Missing Japanese UI glyphs; screenshot is not valid")
    # Keep the screenshot deterministic and prevent spawned render worker I/O.
    EditWindow._start_worker = lambda self: None

    window = EditWindow()
    window.resize(1180, 790)
    with fitz.open(pdf_path) as pdf:
        sizes = [(float(page.rect.width), float(page.rect.height)) for page in pdf]
        source_page = pdf[0]
        pix = source_page.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False)
        page_image = {
            "width": pix.width,
            "height": pix.height,
            "stride": pix.stride,
            "samples": bytes(pix.samples),
        }

    window._pdf_path = str(pdf_path)
    window._source_sizes = sizes
    window._session = EditSession(len(sizes))
    window._saved_snapshot = window._session.snapshot()
    window.filename.setText("sample_40.pdf")
    window._refresh_pages(0)
    window.viewer.show_image(rgb_to_pixmap(page_image), 0, 0, 1)
    # Real small page images from synthetic input, not production PDFs.
    from pdf_works.workers.renderer import render_thumbnail
    from PySide6.QtGui import QIcon
    with fitz.open(pdf_path) as pdf:
        for row in range(len(sizes)):
            window.page_list.item(row).setIcon(QIcon(rgb_to_pixmap(render_thumbnail(pdf, row))))
            window._thumb_ready.add(row)
    window.statusBar().showMessage("40ページの人工PDFを表示中 · Qt / Windows CIプレビュー")
    window.show()
    app.processEvents()
    assert not window.font_combo.isVisible()
    assert window.viewer.isVisible()
    assert_visible_glyphs(window.font())
    print("Qt platform:", app.platformName(), "UI font:", window.font().family(), flush=True)

    output.mkdir(parents=True, exist_ok=True)
    regular = output / "pdf-works-qt-normal.png"
    if not window.grab().save(str(regular)):
        raise RuntimeError("Failed to save normal-state Qt screenshot")

    toolbar = window._workspace.toolbar
    # Capture the actual View menu (including checked rows) and toolbar
    # selection before synthetic interaction.
    view_menu = next(a.menu() for a in window.menuBar().actions() if a.text() == "表示")
    view_menu.popup(window.mapToGlobal(window.rect().topLeft()))
    app.processEvents()
    if not view_menu.grab().save(str(output / "pdf-works-qt-view-menu.png")):
        raise RuntimeError("Failed to capture checked View menu")
    view_menu.hide()
    app.processEvents()
    if not toolbar.grab().save(str(output / "pdf-works-qt-selected-toolbar.png")):
        raise RuntimeError("Failed to capture selected toolbar")
    # Depressed state without clicking or triggering actual file dialogs.
    pressed_buttons = [toolbar.widgetForAction(window._workspace.actions[key])
                       for key in ("open", "save", "right")]
    pressed_buttons = [button for button in pressed_buttons
                       if button is not None and button.isVisible() and button.isEnabled()]
    if not pressed_buttons:
        raise RuntimeError("No visible enabled toolbar button to exercise")
    for button in pressed_buttons:
        button.setDown(True)
    app.processEvents()
    pressed = output / "pdf-works-qt-pressed.png"
    if not window.grab().save(str(pressed)):
        raise RuntimeError("Failed to save pressed-state Qt screenshot")

    if regular.read_bytes() == pressed.read_bytes():
        raise RuntimeError("Qt pressed state produced no visible screenshot change")

    for button in pressed_buttons:
        if button is not None:
            button.setDown(False)
    app.processEvents()

    # Draw the normalized rectangle using an actual Qt viewport mouse drag.
    # This is the same widget interaction used in the Windows version.
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    window.roi_toggle.setChecked(True)
    # The new inspector narrows the canvas. Choose a real visible region,
    # not fixed coordinates that may lie outside the viewport at high DPI.
    from PySide6.QtCore import QRectF
    visible = window.viewer.mapToScene(window.viewer.viewport().rect()).boundingRect()
    visible = visible.intersected(QRectF(0, 0, *sizes[0]))
    if visible.width() < 40 or visible.height() < 40:
        raise RuntimeError("Insufficient visible PDF area for ROI capture")
    start = window.viewer.mapFromScene(QPointF(visible.left() + visible.width() * .2,
                                              visible.top() + visible.height() * .2))
    end = window.viewer.mapFromScene(QPointF(visible.left() + visible.width() * .6,
                                            visible.top() + visible.height() * .6))
    QTest.mousePress(window.viewer.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(window.viewer.viewport(), pos=end)
    QTest.mouseRelease(window.viewer.viewport(), Qt.MouseButton.LeftButton, pos=end)
    app.processEvents()
    if window.viewer.roi is None or not window.roi_export.isEnabled():
        raise RuntimeError("ROI drag failed or PNG export button remains disabled")
    roi_screenshot = output / "pdf-works-qt-roi-selected.png"
    if not window.grab().save(str(roi_screenshot)):
        raise RuntimeError("Failed to save selected ROI screenshot")
    if roi_screenshot.read_bytes() == regular.read_bytes():
        raise RuntimeError("ROI selection was not visible")
    window.roi_toggle.setChecked(False)

    # Multi-page Qt list selection: keep current page and selected set distinct.
    from PySide6.QtCore import QItemSelectionModel
    window.page_list.setCurrentRow(
        0, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    window.page_list.item(2).setSelected(True)
    app.processEvents()
    if window._selected_rows() != [0, 2]:
        raise RuntimeError("Extended selection does not preserve two pages")
    selected_capture = output / "pdf-works-qt-multi-selection.png"
    if not window.grab().save(str(selected_capture)):
        raise RuntimeError("Failed to capture multi-page selection")
    window.page_list.setCurrentRow(
        0, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    app.processEvents()

    # The combobox popup is a separate top-level Qt window. Grab that window,
    # otherwise the main-window capture would not include the expanded choices.
    dropdown_path = output / "pdf-works-qt-dropdown-open.png"
    combo = window.zoom_combo
    start_selection = combo.currentIndex()
    combo.showPopup()
    app.processEvents()
    popup = combo.view().window()
    if not combo.view().isVisible() or popup.width() < 120 or popup.height() < 40:
        raise RuntimeError("Soft Outline dropdown popup failed to open")
    if not popup.grab().save(str(dropdown_path)):
        raise RuntimeError("Failed to save expanded dropdown screenshot")
    combo.hidePopup()
    app.processEvents()
    if combo.currentIndex() != start_selection:
        raise RuntimeError("Simply opening a dropdown changed its selection")

    # The separate gallery shows 40 artificial snippets. No worker needed.
    thumbnails = output / "artificial-gallery-pngs"
    thumbnails.mkdir(exist_ok=True)
    files = []
    for idx in range(40):
        path = thumbnails / f"item_{idx:02d}.png"
        qimg = QImage(250, 160, QImage.Format.Format_RGB32)
        qimg.fill(QColor("#E8F2F3") if idx % 2 == 0 else QColor("#F0ECF4"))
        painter = QPainter(qimg)
        painter.setPen(QColor("#351F39"))
        painter.drawText(qimg.rect(), Qt.AlignmentFlag.AlignCenter,
                         f"Sample {idx+1} / 40")
        painter.end()
        if not qimg.save(str(path)):
            raise RuntimeError("Failed to create artificial gallery file")
        files.append(path)
    window._gallery_files = [str(p) for p in files]
    window._gallery_sources = list(range(40))
    window._gallery_order = list(range(40))
    window._gallery_excluded = set()
    window._show_roi_gallery()
    from PySide6.QtTest import QTest
    gallery = window._gallery
    app.processEvents()
    gallery._request_visible()
    for _ in range(65):
        app.processEvents()
        if gallery._loaded:
            break
        QTest.qWait(100)
    if gallery.items.count() != 40 or not gallery._loaded:
        raise RuntimeError(
            "Lazy gallery did not load thumbnails: "
            f"count={gallery.items.count()}, visible={gallery.isVisible()}, "
            f"viewport={gallery.items.viewport().rect()}, "
            f"pending={list(gallery._pending)}, "
            f"preview_index={gallery._preview_index}"
        )
    gallery_capture = output / "pdf-works-qt-crop-gallery.png"
    if not gallery.grab().save(str(gallery_capture)):
        raise RuntimeError("Failed to capture ROI gallery screenshot")
    gallery.close()
    app.processEvents()

    print(f"Qt application client area and dropdown captured on {sys.platform}:")
    for f in (regular, pressed, roi_screenshot, selected_capture,
              dropdown_path, gallery_capture):
        print(f"  {f} ({f.stat().st_size} bytes)")
    if not window.statusBar().grab().save(str(output / "pdf-works-qt-navigation-active.png")):
        raise RuntimeError("Failed to capture active navigation")
    if not window._workspace.inspector.grab().save(str(output / "pdf-works-qt-inspector-active.png")):
        raise RuntimeError("Failed to capture active inspector")
    window.close()
    app.processEvents()
    empty = EditWindow()
    empty.resize(1180, 790)
    empty.show()
    app.processEvents()
    assert empty._workspace.welcome.isVisible()
    assert not empty.viewer.isVisible()
    if not empty.grab().save(str(output / "pdf-works-qt-welcome.png")):
        raise RuntimeError("Failed to capture empty state")
    if not empty.statusBar().grab().save(str(output / "pdf-works-qt-navigation-empty.png")):
        raise RuntimeError("Failed to capture empty navigation")
    if not empty._workspace.welcome.grab().save(str(output / "pdf-works-qt-welcome-detail.png")):
        raise RuntimeError("Failed to capture folder and welcome copy")
    if not empty._workspace.inspector.grab().save(str(output / "pdf-works-qt-inspector-empty.png")):
        raise RuntimeError("Failed to capture inspector")
    from pdf_works.ui.about_dialog import AboutDialog, LicenseDialog
    for cls, name in ((AboutDialog, "about"), (LicenseDialog, "license")):
        pane = cls(empty)
        pane.show()
        app.processEvents()
        if not pane.grab().save(str(output / f"pdf-works-qt-{name}.png")):
            raise RuntimeError("Failed to capture " + name)
        pane.close()
        app.processEvents()
    empty.close()
    app.processEvents()

    # Inspect the actual A/B dialog's waiting/ready states and numeric arrows.
    from pdf_works.ui.alignment_dialog import AlignmentDialog
    from pdf_works.workers.bridge import PdfBridge
    from pdf_works.core.alignment import render_pair
    original_start = PdfBridge.start
    PdfBridge.start = lambda self: None
    dialog = None
    try:
        dialog = AlignmentDialog()
        dialog.show()
        app.processEvents()
        dialog._source = pdf_path
        dialog.a_filename.setText(pdf_path.name)
        dialog._single_request = (1, "a")
        dialog._receive({"op": "align_single", "id": 1, "status": "ok", "image": page_image})
        app.processEvents()
        if dialog.a_preview.pixmap().isNull() or dialog.save_button.isEnabled():
            raise RuntimeError("Single A preview must be visible and saving disabled")
        if not dialog.grab().save(str(output / "pdf-works-qt-ab-single.png")):
            raise RuntimeError("Failed to capture A/B single preview")
        dialog._reference = pdf_path
        dialog.b_filename.setText(pdf_path.name)
        dialog._preview_request = 2
        dialog._receive({"op": "align_preview", "id": 2, "status": "ok",
                         **render_pair(pdf_path, pdf_path)})
        app.processEvents()
        if not dialog.save_button.isEnabled():
            raise RuntimeError("Pair must enable save for synthetic PDF")
        if not dialog.grab().save(str(output / "pdf-works-qt-ab-ready.png")):
            raise RuntimeError("Failed to capture A/B pair preview")
        if not dialog.scale.grab().save(str(output / "pdf-works-qt-numeric-stepper.png")):
            raise RuntimeError("Failed to capture numeric control")
    finally:
        if dialog is not None:
            dialog.close()
        PdfBridge.start = original_start
        app.processEvents()


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output/ui-screenshots")
    sample = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("tests/sample_40.pdf")
    capture(out, sample)
