"""Moving several pages, dragging, page keys and the selection menu."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from pdf_works.core.page_edit import EditSession
from pdf_works.ui.editor_window import EditWindow

NONE = Qt.KeyboardModifier.NoModifier


def order(session):
    return [page.source_index for page in session.pages]


@pytest.mark.parametrize("rows, at, expected", [
    ([1, 2], 0, [1, 2, 0, 3, 4, 5]),
    ([1, 2], 6, [0, 3, 4, 5, 1, 2]),
    ([0, 2, 4], 3, [1, 0, 2, 4, 3, 5]),
    ([5], 1, [0, 5, 1, 2, 3, 4]),
])
def test_block_move_is_one_undo_step(rows, at, expected):
    session = EditSession(6)
    assert session.move_block(rows, at)
    assert order(session) == expected
    assert session.undo() and order(session) == list(range(6)) and not session.can_undo
    assert session.redo() and order(session) == expected


def test_block_move_without_effect_is_not_recorded():
    session = EditSession(4)
    for at in (1, 2, 3):
        assert not session.move_block([1, 2], at)
    assert not session.can_undo
    with pytest.raises(IndexError):
        session.move_block([0], 5)


def test_small_tilt_steps_are_one_undo_step():
    session = EditSession(3)
    session.delete(2)
    for tenths in range(1, 101):
        session.set_fine_many([0], tenths)
    session.set_fine_many([1], 5)
    assert session.undo() and session.fine_snapshot() == [100, 0]
    assert session.undo() and session.fine_snapshot() == [0, 0]
    assert session.undo() and len(session.pages) == 3


def test_tilt_after_undo_or_saving_starts_a_new_step():
    session = EditSession(1)
    session.set_fine_many([0], 1)
    session.end_tilting()
    session.set_fine_many([0], 2)
    assert session.undo() and session.fine_snapshot() == [1]
    session.set_fine_many([0], 2)
    assert session.undo() and session.fine_snapshot() == [1]


def test_typed_tilt_is_its_own_undo_step():
    session = EditSession(1)
    for tenths in (1, 2, 50, 51, 52):
        session.set_fine_many([0], tenths)
    undone = []
    while session.undo():
        undone.append(session.fine_snapshot()[0])
    assert undone == [50, 2, 0]


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(EditWindow, "_start_worker", lambda self: None)
    window = EditWindow()
    window._session = EditSession(6)
    window._source_sizes = [(400.0, 600.0)] * 6
    window._saved_snapshot = window._session.snapshot()
    window._saved_fine = window._session.fine_snapshot()
    window._pdf_path = "synthetic.pdf"
    window._refresh_pages(0)
    window.resize(1100, 760)
    window.show()
    app.processEvents()
    yield window
    window._saved_snapshot = window._session.snapshot()
    window._saved_fine = window._session.fine_snapshot()
    window.close()
    window.deleteLater()
    app.processEvents()


def select(window, *rows):
    window.page_list.clearSelection()
    for row in rows:
        window.page_list.item(row).setSelected(True)
    QApplication.processEvents()


def test_buttons_move_the_whole_selection(window):
    select(window, 1, 3)
    window._edit_buttons["down"].click()
    assert order(window._session) == [0, 2, 4, 1, 3, 5]
    assert window._selected_rows() == [3, 4]
    window._edit_buttons["down"].click()
    assert order(window._session) == [0, 2, 4, 5, 1, 3]
    assert not window._edit_buttons["down"].isEnabled()
    assert "末尾" in window._edit_buttons["down"].toolTip()
    for _ in range(4):
        window._edit_buttons["up"].click()
    assert order(window._session) == [1, 3, 0, 2, 4, 5]
    assert not window._edit_buttons["up"].isEnabled()


@pytest.mark.parametrize("overview", [False, True])
def test_dropping_pages_reorders_them_in_both_views(window, monkeypatch, overview):
    pages = window.page_list
    window._workspace.set_overview(overview)
    QApplication.processEvents()
    assert pages.dragEnabled() and pages.viewport().acceptDrops()
    monkeypatch.setattr(pages, "_own_drag", lambda event: True)
    select(window, 0, 1)
    rect = pages.visualItemRect(pages.item(3))
    # The first half of a page inserts before it, the second half after it.
    near = (QPoint(rect.left() + 3, rect.center().y()) if overview
            else QPoint(rect.center().x(), rect.top() + 3))
    far = (QPoint(rect.right() - 3, rect.center().y()) if overview
           else QPoint(rect.center().x(), rect.bottom() - 3))
    assert (pages.insertion_row(near), pages.insertion_row(far)) == (3, 4)
    pages.dropEvent(QDropEvent(QPointF(far), Qt.DropAction.MoveAction, QMimeData(),
                               Qt.MouseButton.LeftButton, NONE))
    QApplication.processEvents()
    assert order(window._session) == [2, 3, 0, 1, 4, 5]
    assert window._selected_rows() == [2, 3] and pages.count() == 6
    window._edit(("undo",))
    assert order(window._session) == list(range(6))


def test_drop_below_the_last_page_moves_to_the_end(window):
    pages = window.page_list
    window._workspace.set_overview(True)
    QApplication.processEvents()
    assert pages.insertion_row(QPoint(20, pages.viewport().height() - 2)) == 6


def test_pdf_file_is_left_to_the_window(window, tmp_path):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(tmp_path / "a.pdf"))])
    event = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, data,
                            Qt.MouseButton.LeftButton, NONE)
    window.page_list.dragEnterEvent(event)
    assert not event.isAccepted()


def test_no_drag_while_busy(window, monkeypatch):
    assert window.page_list.can_drag()
    monkeypatch.setattr(window, "_page_output_busy", lambda: True)
    assert not window.page_list.can_drag()


def test_right_click_inside_selection_keeps_it(window, monkeypatch):
    shown = []
    monkeypatch.setattr(window, "_show_selection_menu", lambda pos: shown.append("selection"))
    monkeypatch.setattr(window, "_show_page_menu", lambda row, pos: shown.append(row))
    select(window, 0, 1, 2)
    pages = window.page_list
    window._page_menu(pages.visualItemRect(pages.item(1)).center())
    assert shown == ["selection"] and window._selected_rows() == [0, 1, 2]
    select(window, 1)
    window._page_menu(pages.visualItemRect(pages.item(1)).center())
    assert shown == ["selection", 1]


def test_selection_menu_acts_on_every_selected_page(window, monkeypatch):
    select(window, 0, 1, 2)
    actions = {action.text(): action for action in window._selection_menu().actions()}
    assert "選択中の3ページ" in actions
    assert not actions["先頭へ移動"].isEnabled()
    actions["右へ90°回転"].trigger()
    assert [p.rotation_delta for p in window._session.pages] == [90, 90, 90, 0, 0, 0]
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *a: (1.5, True))
    actions["傾き微調整…"].trigger()
    assert window._session.fine_snapshot() == [15, 15, 15, 0, 0, 0]
    actions["末尾へ移動"].trigger()
    assert order(window._session) == [3, 4, 5, 0, 1, 2]
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or
                        QMessageBox.StandardButton.Yes)
    actions["削除…"].trigger()
    assert "3ページ" in asked[0] and order(window._session) == [3, 4, 5]


def test_page_keys_on_the_paper(window):
    viewer = window.viewer
    viewer.set_zoom(3.0)
    bar = viewer.verticalScrollBar()
    bar.setValue(bar.minimum())
    QTest.keyClick(viewer, Qt.Key.Key_PageDown)
    assert window._current_page == 0 and bar.value() > bar.minimum()
    for _ in range(20):
        if window._current_page:
            break
        QTest.keyClick(viewer, Qt.Key.Key_PageDown)
    assert window._current_page == 1 and bar.value() == bar.minimum()
    QTest.keyClick(viewer, Qt.Key.Key_PageUp)
    assert window._current_page == 0 and bar.value() == bar.maximum()
    QTest.keyClick(viewer, Qt.Key.Key_End)
    assert window._current_page == 5
    viewer.fit_page()
    QTest.keyClick(viewer, Qt.Key.Key_PageDown)
    assert window._current_page == 5
    QTest.keyClick(viewer, Qt.Key.Key_Home)
    assert window._current_page == 0


def test_zoom_actions_and_page_number(window, monkeypatch):
    actions, viewer = window._workspace.actions, window.viewer
    actions["zoom_in"].trigger()
    assert viewer.zoom == pytest.approx(1.25)
    actions["zoom_out"].trigger()
    actions["zoom_fit"].trigger()
    QApplication.processEvents()
    for bar in (viewer.verticalScrollBar(), viewer.horizontalScrollBar()):
        assert bar.maximum() == bar.minimum()
    actions["zoom_actual"].trigger()
    assert viewer.zoom == 1.0
    monkeypatch.setattr(QInputDialog, "getInt", lambda *a: (4, True))
    actions["go_to"].trigger()
    assert window._current_page == 3 and window._selected_rows() == [3]
