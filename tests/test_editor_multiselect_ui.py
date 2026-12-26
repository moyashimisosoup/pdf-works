"""Standard Windows-style Qt multi-page selection and batch controls."""
from __future__ import annotations

import os
from pathlib import Path
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QItemSelectionModel
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdf_works.core.page_edit import EditSession
from pdf_works.ui.editor_window import EditWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editor(app, monkeypatch):
    monkeypatch.setattr(EditWindow, "_start_worker", lambda self: None)
    window = EditWindow()
    window.resize(1150, 790)
    window._session = EditSession(8)
    window._source_sizes = [(595.,842.)] * 8
    window._saved_snapshot = window._session.snapshot()
    window._refresh_pages(0)
    window.show()
    window.resize(1150, 790)  # showing fits the window to the small test screen
    app.processEvents()
    yield window
    # A failed test may leave edits; the question on closing would wait forever.
    monkeypatch.setattr(EditWindow, "_dirty", lambda self: False)
    window.close()
    app.processEvents()


def row_position(window, row):
    item = window.page_list.item(row)
    window.page_list.scrollToItem(item)
    QApplication.processEvents()
    rect = window.page_list.visualItemRect(item)
    assert rect.isValid(), row
    return rect.center()


def test_ctrl_click_shift_range_and_one_undo(editor):
    page_list = editor.page_list
    assert editor._selected_rows() == [0]
    page_list.setFocus()
    QTest.mouseClick(
        page_list.viewport(), Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ControlModifier, pos=row_position(editor, 2),
    )
    QApplication.processEvents()
    assert editor._selected_rows() == [0, 2]
    assert editor._current_page == 2
    QTest.mouseClick(
        page_list.viewport(), Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier, pos=row_position(editor, 3),
    )
    QApplication.processEvents()
    # Qt ExtendedSelection retains earlier Ctrl-selected pages here.
    assert editor._selected_rows() == [0, 2, 3]
    editor._edit(("rotate", 90))
    assert editor._session.pages[0].rotation_delta == 90
    assert editor._session.pages[2].rotation_delta == 90
    assert editor._session.pages[3].rotation_delta == 90
    assert editor._selected_rows() == [0, 2, 3]
    assert editor._session.can_undo
    editor._edit(("undo",))
    assert not editor._session.can_undo
    assert all(page.rotation_delta == 0 for page in editor._session.pages)


def test_ctrl_a_disable_all_page_delete_and_safe_batch_delete(editor, monkeypatch):
    page_list = editor.page_list
    page_list.setFocus()
    QTest.keyClick(page_list, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert len(editor._selected_rows()) == 8
    assert not editor._edit_buttons["delete"].isEnabled()
    # Recreate a noncontiguous selection without depending on scroll geometry.
    page_list.clearSelection()
    for index in (1, 4, 6):
        page_list.item(index).setSelected(True)
    assert editor._selected_rows() == [1, 4, 6]
    monkeypatch.setattr(
        QMessageBox, "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    editor._edit(("delete",))
    assert [p.source_index for p in editor._session.pages] == [0, 2, 3, 5, 7]
    editor._edit(("undo",))
    assert [p.source_index for p in editor._session.pages] == list(range(8))


def test_navigation_buttons_replace_selection(editor):
    editor.page_list.item(2).setSelected(True)
    editor._select_page(4)
    assert editor._selected_rows() == [4]
    assert editor._current_page == 4


def test_ctrl_shift_a_deselects_everything(editor):
    page_list = editor.page_list
    page_list.setFocus()
    QTest.keyClick(page_list, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert len(editor._selected_rows()) == 8
    QTest.keyClick(
        page_list, Qt.Key.Key_A,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    QApplication.processEvents()
    assert editor._selected_rows() == []
    assert not editor.extract_button.isEnabled()
    assert not editor.split_button.isEnabled()


def test_workspace_menu_and_toolbar_reuse_edit_guards(editor):
    shell = editor._workspace
    assert [a.text() for a in editor.menuBar().actions()] == [
        "ファイル", "編集", "表示", "ページ", "加工", "答案整列", "出力", "ヘルプ"]
    assert shell.actions["right"] in shell.toolbar.actions()
    editor._select_page(1)
    shell.actions["right"].trigger()
    assert editor._session.pages[1].rotation_delta == 90
    shell.actions["undo"].trigger()
    assert editor._session.pages[1].rotation_delta == 0
    editor.page_list.selectAll()
    assert not shell.actions["delete"].isEnabled()
    assert shell.actions["delete"].isEnabled() == editor._edit_buttons["delete"].isEnabled()
    editor._saving = True
    editor._update_controls()
    assert not shell.actions["right"].isEnabled()
    assert not shell.actions["save"].isEnabled()
    editor._saving = False
    editor._update_controls()


def test_overview_reuses_page_selection_and_visible_thumbnail_queue(editor, monkeypatch):
    from PySide6.QtWidgets import QListView
    editor._select_page(2)
    editor.page_list.item(4).setSelected(True)
    selected = editor._selected_rows()
    shell = editor._workspace
    shell.actions["overview"].trigger()
    QApplication.processEvents()
    assert shell.overview
    assert editor.page_list.viewMode() == QListView.ViewMode.IconMode
    assert editor._selected_rows() == selected
    assert not editor.viewer.parentWidget().isVisible()
    shell.actions["size_large"].trigger()
    assert editor.page_list.iconSize().width() == 146
    monkeypatch.setattr(editor, "_send_next_thumbnail", lambda: None)
    editor._queue_visible_thumbnails()
    assert editor._thumb_queue
    assert all(0 <= row < editor.page_list.count() for row in editor._thumb_queue)
    shell.actions["overview"].trigger()
    QApplication.processEvents()
    assert not shell.overview
    assert editor._selected_rows() == selected
    assert editor._current_page == 2
    assert editor.viewer.parentWidget().isVisible()
    shell.actions["inspector"].trigger()
    assert not shell.inspector.isVisible()
    shell.actions["inspector"].trigger()
    assert shell.inspector.isVisible()


def test_compact_inspector_and_navigation(editor):
    shell = editor._workspace
    assert not editor.font_combo.isVisible()
    assert editor.font().weight() == editor.font().Weight.Normal
    for key in ("left", "right", "up", "down", "undo", "delete"):
        button = editor._edit_buttons[key]
        if key in ("undo", "delete"):
            assert button.text() and button.width() >= 80
        else:
            assert button.width() <= 40
        assert button.accessibleName()
        assert button.toolTip()
    assert editor.roi_clear.icon().cacheKey() != editor._edit_buttons["undo"].icon().cacheKey()
    for button in (editor.prev_button, editor.next_button):
        assert not button.icon().isNull() and not button.text()
        assert button.width() >= 30 and button.iconSize().width() == 18
        assert "QPushButton:disabled { background-color:transparent" in button.styleSheet()
    assert editor.statusBar().isAncestorOf(editor.zoom_combo)
    assert editor.viewer.isVisible()
    assert not shell.welcome.isVisible()
    shell.actions["pages"].trigger()
    assert not editor.page_list.parentWidget().isVisible()
    shell.actions["overview"].trigger()
    assert editor.page_list.parentWidget().isVisible()
    shell.actions["overview"].trigger()
    assert not editor.page_list.parentWidget().isVisible()
    shell.actions["pages"].trigger()
    assert editor.page_list.parentWidget().isVisible()


def test_r2_duplicate_redo_clipboard(editor):
    editor._select_page(1)
    shell = editor._workspace
    shell.actions["duplicate"].trigger()
    assert editor._selected_rows() == [2]
    assert editor._session.pages[1].source_index == editor._session.pages[2].source_index
    assert editor._session.pages[1].instance_id != editor._session.pages[2].instance_id
    shell.actions["right"].trigger()
    assert editor._session.pages[1].rotation_delta == 0
    assert editor._session.pages[2].rotation_delta == 90
    shell.actions["undo"].trigger()
    shell.actions["undo"].trigger()
    assert len(editor._session.pages) == 8
    shell.actions["redo"].trigger()
    assert len(editor._session.pages) == 9
    shell.actions["undo"].trigger()
    assert not editor._dirty()
    editor._select_page(0)
    shell.actions["copy"].trigger()
    editor._select_page(3)
    shell.actions["paste"].trigger()
    assert editor._session.pages[4].source_index == 0
    shell.actions["undo"].trigger()
    assert not editor._dirty()


def test_r2_replace_blank_reverse_actions(editor, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(editor._bridge, "send", lambda *a, **kw: 44)
    editor._source_labels = [(0, i, "") for i in range(8)]
    editor._select_page(2)
    editor._add_pdfs(["other.pdf"], replace_current=True)
    editor._on_worker_reply({"id":44,"generation":editor._generation,"op":"add_sources",
        "status":"ok","sizes":[(300.,400.)],"labels":[(1,0,"other.pdf")]})
    assert editor._session.pages[2].source_index == 8
    assert len(editor._session.pages) == 8
    editor._workspace.actions["blank"].trigger()
    editor._on_worker_reply({"id":44,"generation":editor._generation,"op":"add_blank",
        "status":"ok","sizes":[(300.,400.)],"labels":[(2,0,"白紙")]})
    assert len(editor._session.pages) == 9
    editor._workspace.actions["reverse"].trigger()
    assert editor._session.pages[0].source_index == 7
    for _ in range(3):
        editor._workspace.actions["undo"].trigger()
    assert not editor._dirty()


def test_40_page_thumbnails_fill_past_seven(editor, app, monkeypatch):
    from PySide6.QtCore import QSize
    from pdf_works.ui.main_window import THUMB_PREFETCH_LIMIT
    editor._session = EditSession(40)
    editor._source_sizes = [(595.,842.)] * 40
    editor._saved_snapshot = editor._session.snapshot()
    editor._refresh_pages(0)
    app.processEvents()
    editor._thumb_timer.stop()
    editor._pending_thumbs.clear()
    sent = []
    def send(op, **kw):
        if op == "thumb":
            sent.append(kw["slot"])
        return len(sent) + 1
    monkeypatch.setattr(editor._bridge, "send", send)
    editor._queue_visible_thumbnails()
    assert THUMB_PREFETCH_LIMIT >= 40
    assert editor.page_list.count() == 40
    assert all(editor.page_list.item(n).sizeHint() == QSize(120,119) for n in range(40))
    image = dict(width=2,height=2,stride=6,samples=bytes(12))
    for _ in range(40):
        assert len(editor._pending_thumbs) == 1
        slot = next(iter(editor._pending_thumbs))
        editor._on_worker_reply(dict(op="thumb",status="ok",page=slot,slot=slot,
            generation=editor._generation,epoch=editor._edit_epoch,id=1,image=image))
    assert editor._thumb_ready == set(range(40))
    assert len(set(sent)) == 40
    assert not editor.page_list.item(39).icon().isNull()
    assert not editor._pending_thumbs and not editor._thumb_queue


def test_large_document_scroll_priority_and_queue_retry(editor, app, monkeypatch):
    editor._session = EditSession(250)
    editor._source_sizes = [(595.,842.)] * 250
    editor._saved_snapshot = editor._session.snapshot()
    editor._refresh_pages(0)
    editor.page_list.scrollToItem(editor.page_list.item(240))
    app.processEvents()
    editor._thumb_timer.stop()
    editor._pending_thumbs.clear()
    monkeypatch.setattr(editor._bridge, "send", lambda *args, **kw: None)
    editor._queue_visible_thumbnails()
    assert not editor._pending_thumbs
    assert editor._thumb_queue
    assert 240 in editor._thumb_queue
    assert len(editor._thumb_queue) < 40
    assert editor._thumb_timer.isActive()
    editor._thumb_timer.stop()
    monkeypatch.setattr(editor._bridge, "send", lambda *args, **kw: 42)
    editor._send_next_thumbnail()
    assert len(editor._pending_thumbs) == 1


def test_help_menu_about_and_offline_license(editor, tmp_path, monkeypatch):
    from pdf_works.ui import about_dialog as info
    from PySide6.QtWidgets import QLabel
    assert "retention" not in editor._workspace.actions
    assert {"about", "license", "update", "desktop_shortcut"} <= editor._workspace.actions.keys()
    notice = tmp_path / "LICENSE.txt"
    notice.write_text("offline notice", encoding="utf-8")
    monkeypatch.setattr(info, "notice_files", lambda: [("license", notice)])
    about = info.AboutDialog(editor)
    licenses = info.LicenseDialog(editor)
    try:
        labels = [label.text() for label in about.findChildren(QLabel)]
        assert "教員の仕事で使えそうなＰＤＦ編集アプリ" in labels
        assert info.CURRENT.removeprefix("v") in labels
        assert licenses.body.toPlainText() == "offline notice"
    finally:
        about.close()
        licenses.close()


def test_answer_sort_menu_and_toolbar(editor, monkeypatch):
    from PySide6.QtWidgets import QToolButton
    shell = editor._workspace
    calls = []
    monkeypatch.setattr(editor, "_open_smart_align", lambda **kw: calls.append(kw))
    menu = next(action.menu() for action in editor.menuBar().actions()
                if action.text() == "答案整列")
    assert shell.actions["smart_align"] in menu.actions()
    assert shell.actions["smart_align_position"] in menu.actions()
    assert shell.actions["align"] in menu.actions()
    assert not shell.actions["smart_align"].icon().isNull()
    button = next(button for button in shell.toolbar.findChildren(QToolButton)
                  if button.text() == "答案整列")
    assert not button.icon().isNull()
    assert shell.actions["smart_align"] in button.menu().actions()
    assert shell.actions["sort_answers"] in menu.actions()
    assert shell.actions["sort_answers"] in button.menu().actions()
    shell.actions["smart_align"].trigger()
    shell.actions["smart_align_position"].trigger()
    shell.actions["sort_answers"].trigger()
    assert calls == [{}, {"position_only": True}, {"wizard": True}]


def test_narrow_window_keeps_every_command_and_the_paper(editor):
    shell = editor._workspace
    bar = shell.toolbar

    def resize(width):
        editor.resize(width, 600)
        for _ in range(4):
            QApplication.processEvents()

    def unseen():
        return [a.text() for a in bar.actions()
                if not a.isSeparator() and not bar.widgetForAction(a).isVisible()]

    # Also just above and below the point where the layout changes.
    limit = shell._words_width
    for width in (limit + 200, limit, limit - 1, 850, 849, 700, 560):
        resize(width)
        assert not unseen(), width
    assert not shell.inspector.isVisible() and not shell.actions["inspector"].isChecked()
    assert editor.viewer.width() >= 360
    for button in shell._labelled:
        assert not button.icon().isNull() and button.toolTip() and button.accessibleName()

    shell.actions["inspector"].trigger()  # opened by hand
    assert shell.inspector.isVisible()
    resize(600)
    assert shell.inspector.isVisible()
    shell.actions["inspector"].trigger()
    resize(1150)
    assert not shell.inspector.isVisible()  # closed by hand stays closed
    shell.actions["inspector"].trigger()
    resize(560)
    assert not shell.inspector.isVisible()
    shell.actions["overview"].trigger()
    shell.actions["overview"].trigger()
    assert not shell.inspector.isVisible()
    resize(1150)
    assert shell.inspector.isVisible() and shell.actions["inspector"].isChecked()


def test_answer_menu_shows_its_name(editor):
    action = next(a for a in editor.menuBar().actions() if a.text() == "答案整列")
    assert action.icon().isNull()  # Windows draws only the picture otherwise


def test_unavailable_outputs_say_why(editor):
    editor._pdf_path = "synthetic.pdf"
    editor._update_controls()
    shell = editor._workspace
    names = {"extract": editor.extract_button, "split": editor.split_button,
             "groups": editor.groups_button, "compress": editor.optimize_button}
    assert all(button.isEnabled() for button in names.values())
    editor.page_list.clearSelection()
    assert "選択" in shell.actions["extract"].toolTip() and not editor.extract_button.isEnabled()
    editor._select_page(1)
    shell.actions["duplicate"].trigger()
    assert editor.extract_button.isEnabled() and editor.groups_button.isEnabled()
    assert not shell.actions["compress"].isEnabled()
    assert "別名保存して開き直す" in shell.actions["compress"].toolTip()
    editor._page_exporting = True
    editor._update_controls()
    assert {b.toolTip() for b in names.values()} == {editor._busy_text()}
    editor._page_exporting = False
    editor._update_controls()
    assert all(a.menu().toolTipsVisible() for a in editor.menuBar().actions())
    editor._edit(("undo",))  # unsaved edits would ask on close


def test_tilted_pages_use_the_exporter_that_applies_tilt(editor, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    editor._pdf_path = str(tmp_path / "source.pdf")
    sent = []
    monkeypatch.setattr(editor._bridge, "send", lambda op, **options: sent.append((op, options)) or 7)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "out.pdf"), ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)

    def click(button):
        button.click()
        editor._page_exporting = False
        editor._update_controls()
        return sent.pop()

    editor._session.set_fine_many([2], 15)
    editor._select_page(2)
    op, options = click(editor.extract_button)
    assert op == "output_pdf" and options["purpose"] == "extract" and options["fine_angles"] == [15]
    op, options = click(editor.split_button)
    assert op == "output_split" and options["fine_angles"] == [15] and len(options["pages"]) == 1
    editor._select_page(4)  # another page is tilted, not this one
    assert click(editor.extract_button)[0] == "extract_selected"
    assert click(editor.split_button)[0] == "split_selected"
    editor._session.set_fine_many([2], 0)
