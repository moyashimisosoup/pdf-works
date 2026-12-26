"""The person decides: nothing is ticked at first, and one undo brings all back."""
from test_page_check import build, form, paper
from test_worker_recovery_ui import app, freeze, messages, wait, window, windows_only  # noqa: F401
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pdf_works.ui.page_check_dialog import PageCheckDialog


@pytest.fixture
def scans(app, window, tmp_path):
    path = tmp_path / "scans.pdf"
    pictures = [form(i, f"NAME{i}") for i in range(5)]
    pictures[1] = pictures[1][::-1, ::-1]
    build(path, [*pictures, paper(9), pictures[0]])
    window.open_pdf(str(path))
    wait(app, lambda: len(window._sizes) == 7)
    return window


def test_find_choose_and_undo(app, scans, messages, monkeypatch):
    window, shown = scans, []
    def choose(dialog):
        shown.append(dialog)
        items = {tile.entry["kind"]: tile for tile in dialog.tiles}
        assert set(items) == {"turned", "blank", "repeated"}
        assert dialog.chosen() == ({}, []) and not dialog.apply_button.isEnabled()
        for item in items.values():
            item.setChecked(True)
        assert dialog.summary.text() == "2ページを削除、1ページを回転"
        dialog._apply()
        return dialog.result()
    monkeypatch.setattr(PageCheckDialog, "exec", choose)
    before = window._session.snapshot()
    action = window._workspace.actions["page_check"]
    assert action.isEnabled()
    action.trigger()
    assert window._cancellable() and not action.isEnabled()
    wait(app, lambda: shown and not window._job_running())
    assert window._session.snapshot() == [(0, 0), (1, 180), (2, 0), (3, 0), (4, 0)]
    assert window.page_list.count() == 5
    window._edit(("undo",))
    assert window._session.snapshot() == before


def test_cancel_changes_nothing(app, scans, messages, monkeypatch):
    shown = []
    monkeypatch.setattr(PageCheckDialog, "exec", lambda d: shown.append(d) or d.DialogCode.Rejected)
    scans._find_pages()
    wait(app, lambda: shown)
    assert not scans._dirty() and not scans._session.can_undo


@windows_only
def test_search_can_be_stopped(app, scans, messages):
    freeze(scans)
    scans._find_pages()
    wait(app, lambda: scans.cancel_button.isVisible())
    scans.cancel_button.click()
    wait(app, lambda: scans._bridge.state == "running")
    assert scans._check_request is None and "中止しました" in scans.statusBar().currentMessage()


def test_mouse_and_keyboard_choose_and_all_pages_cannot_go(app):
    import numpy as np
    picture = {"width": 100, "height": 140, "samples": np.full((140, 100), 240, np.uint8).tobytes()}
    dialog = PageCheckDialog([{"row": i, "kind": "blank", "preview": picture} for i in range(2)], 2)
    dialog.show()
    app.processEvents()
    first, second = dialog.tiles
    QTest.mouseClick(first, Qt.MouseButton.LeftButton)
    assert dialog.chosen() == ({}, [0]) and first.text() == "✓ 1ページ" and dialog.apply_button.isEnabled()
    QTest.mouseClick(first, Qt.MouseButton.LeftButton)
    assert dialog.chosen() == ({}, []) and not dialog.apply_button.isEnabled()
    for tile in (first, second):
        QTest.keyClick(tile, Qt.Key.Key_Space)
    assert not dialog.apply_button.isEnabled() and "すべてのページ" in dialog.summary.text()
    dialog.close()
