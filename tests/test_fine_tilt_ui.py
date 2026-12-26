"""Qt offscreen checks for the angle input, arrows and undo state."""
from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QFileDialog

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdf_works.core.page_edit import EditSession
from pdf_works.ui.editor_window import EditWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_angle_controls_preview_undo_and_save_payload(app, tmp_path, monkeypatch):
    monkeypatch.setattr(EditWindow, "_start_worker", lambda self: None)
    view = EditWindow()
    try:
        view._session = EditSession(3)
        view._source_sizes = [(300.0, 420.0)] * 3
        view._saved_snapshot = view._session.snapshot()
        view._saved_fine = view._session.fine_snapshot()
        view._refresh_pages(0)
        view.show()
        app.processEvents()
        assert view.fine_spin.value() == 0.0
        view.fine_right.click()
        assert view.fine_spin.value() == 0.1
        assert view._session.fine_snapshot() == [1, 0, 0]
        assert view._dirty()
        assert view.viewer._fine_degrees == 0.1
        view.fine_spin.setValue(-1.5)
        assert view._session.fine_snapshot() == [-15, 0, 0]
        assert view.viewer._fine_degrees == -1.5
        view._edit(("undo",))
        assert view._session.fine_snapshot() == [1, 0, 0]
        assert view.fine_spin.value() == 0.1
        assert view.extract_button.isEnabled() and view.split_button.isEnabled()
        assert not view.groups_button.isEnabled()
        assert "傾き" in view.groups_button.toolTip()
        assert not view.roi_export.isEnabled()

        source = tmp_path / "synthetic.pdf"
        source.write_bytes(b"not opened: export mock only")
        destination = tmp_path / "edited.pdf"
        view._pdf_path = str(source)
        payloads = []
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            lambda *args: (str(destination), "PDF (*.pdf)"),
        )
        monkeypatch.setattr(
            view._bridge, "send",
            lambda op, **payload: payloads.append((op, payload)) or 42,
        )
        view._save_as()
        assert payloads[0][0] == "export"
        assert payloads[0][1]["fine_angles"] == [1, 0, 0]
        assert view._saving
        # Clear fake busy flag so the close does not request waiting.
        view._saving = False
        view._save_request = None
        view._session.set_fine_many([0], 0)
        view._saved_fine = view._session.fine_snapshot()
    finally:
        view._session = None
        view._saving = False
        view.close()


def test_context_single_page_export_does_not_save_document(app, tmp_path, monkeypatch):
    monkeypatch.setattr(EditWindow, "_start_worker", lambda self: None)
    view = EditWindow()
    try:
        view._session = EditSession(3)
        view._source_sizes = [(300.0, 420.0)] * 3
        view._saved_snapshot = view._session.snapshot()
        view._saved_fine = view._session.fine_snapshot()
        view._refresh_pages(0)
        view.page_list.selectAll()
        view._edit_one(1, ("rotate", 90))
        assert view._session.snapshot() == [(0, 0), (1, 90), (2, 0)]
        view._edit_one(1, ("fine", 7))
        assert view._session.fine_snapshot() == [0, 7, 0]
        source = tmp_path / "source.pdf"
        source.write_bytes(b"synthetic test only")
        view._pdf_path = str(source)
        destination = tmp_path / "one_page.pdf"
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *args: (str(destination), "PDF (*.pdf)"))
        sent = []
        monkeypatch.setattr(view._bridge, "send",
                            lambda op, **payload: sent.append((op, payload)) or 51)
        view._save_as(row=1)
        assert sent[-1][1]["pages"] == [(1, 90)]
        assert sent[-1][1]["fine_angles"] == [7]
        view._on_worker_reply({"generation": view._generation, "id": 51,
                               "op": "export", "status": "ok",
                               "destination": str(destination)})
        assert view._dirty()
        assert not view._saving
    finally:
        view._session = None
        view._saving = False
        view.close()


def test_drop_accepts_only_single_local_pdf(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QMimeData, QUrl
    monkeypatch.setattr(EditWindow, "_start_worker", lambda self: None)
    view = EditWindow()
    path = tmp_path / "sample.pdf"
    path.write_bytes(b"synthetic")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    class Drop:
        accepted = False
        def mimeData(self):
            return mime
        def acceptProposedAction(self):
            self.accepted = True
        def ignore(self):
            self.accepted = False
    try:
        paths = []
        monkeypatch.setattr(view, "open_pdf", paths.append)
        event = Drop()
        view.dragEnterEvent(event)
        assert event.accepted
        view.dropEvent(event)
        assert paths == [str(path)]
        mime.setUrls([QUrl.fromLocalFile(str(path)), QUrl.fromLocalFile(str(path))])
        view.dropEvent(event)
        assert not event.accepted
        assert paths == [str(path)]
    finally:
        view.close()


def test_all_workspace_icons_are_nonempty_and_distinct(app):
    from pdf_works.ui.workspace_icons import ICON_NAMES, icon

    assert len(ICON_NAMES) == 22
    assert len(set(ICON_NAMES)) == 22
    assert {"crop_clear", "chevron_left", "chevron_right", "number_sort"} <= set(ICON_NAMES)
    images = []
    for name in ICON_NAMES:
        image = icon(name).pixmap(24, 24).toImage()
        assert not image.isNull()
        pixels = tuple(image.pixel(x, y) for y in range(image.height())
                       for x in range(image.width()))
        assert any(pixel >> 24 for pixel in pixels), name
        images.append(pixels)
    assert len(set(images)) == len(ICON_NAMES)


def test_rotation_icons_mirror_geometry(app):
    from pdf_works.ui.workspace_icons import icon
    for size in (16, 18, 20, 24, 36):
        left = icon("left").pixmap(size, size).toImage()
        right = icon("right").pixmap(size, size).toImage()
        assert left.width() == right.width()
        assert left.height() == right.height()
        # Antialiasing can differ at subpixels; compare alpha coverage.
        error = sum(abs((left.pixel(x, y) >> 24) -
                        (right.pixel(left.width() - 1 - x, y) >> 24))
                    for x in range(left.width()) for y in range(left.height()))
        assert error / (255 * left.width() * left.height()) < 0.025


def test_menu_check_asset_and_selection_tokens(app):
    from pathlib import Path
    from PySide6.QtGui import QImage
    from pdf_works.ui.button_theme import BUTTON_STYLE, _CHECK_IMAGE
    image = QImage(_CHECK_IMAGE)
    assert image.width() == 16 and image.height() == 16
    high_dpi = QImage(str(Path(_CHECK_IMAGE).with_name("menu-check@2x.png")))
    assert high_dpi.width() == 32 and high_dpi.height() == 32
    assert any(0 < image.pixelColor(x, y).alpha() < 255 for y in range(16) for x in range(16))
    assert "QMenu::indicator:checked" in BUTTON_STYLE and _CHECK_IMAGE in BUTTON_STYLE
    assert "QPushButton:checked:focus" in BUTTON_STYLE
