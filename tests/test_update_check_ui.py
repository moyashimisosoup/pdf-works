"""Update-check completion, cancellation and hard UI deadline without live network."""
import os
from threading import Event
from time import monotonic
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog
from pdf_works.ui import update_dialog as ui


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_no_update_returns(app):
    assert ui._run_check(None, lambda: None, timeout_ms=1000) == (None, "", False)


def test_network_exception_returns(app):
    def fail():
        raise OSError("network offline")
    assert ui._run_check(None, fail, timeout_ms=1000) == (None, "network offline", False)


def test_timeout_does_not_wait_for_network(app):
    release = Event()
    started = monotonic()
    try:
        offer, error, cancelled = ui._run_check(
            None, lambda: release.wait(10), timeout_ms=100)
        assert offer is None and error and not cancelled
        assert monotonic() - started < 2
    finally:
        release.set()


def test_cancel_does_not_wait_for_network(app):
    release = Event()
    def close():
        dialogs = [w for w in app.topLevelWidgets()
                   if isinstance(w, QDialog) and w.objectName() == "updateCheckProgress"
                   and w.isVisible()]
        if dialogs:
            dialogs[0].reject()
        else:
            QTimer.singleShot(20, close)
    QTimer.singleShot(100, close)
    started = monotonic()
    try:
        assert ui._run_check(None, lambda: release.wait(10), timeout_ms=1000) == (None, "", True)
        assert monotonic() - started < 2
    finally:
        release.set()


def test_short_confirmation(app):
    from pdf_works.updater import Offer
    from PySide6.QtWidgets import QLabel, QPushButton
    notes = "【更新内容】\n更新画面を見やすくしました。\n\n" + "technical details " * 80
    dialog = ui._ConfirmUpdate(None, Offer("v5.0.12-preview", 68000000, "a"*64, notes))
    dialog.show()
    app.processEvents()
    assert not dialog.details.isVisible()
    labels = [label.text() for label in dialog.findChildren(QLabel)]
    assert "更新画面を見やすくしました。" in labels
    assert not any("technical details" in text for text in labels)
    assert dialog.height() < 400
    toggle = next(b for b in dialog.findChildren(QPushButton) if b.isCheckable())
    toggle.click()
    assert dialog.details.isVisible() and dialog.details.toPlainText() == notes
    dialog.close()
    assert "technical" not in ui._summary("technical details " * 100)


def test_progress_stages(app):
    dialog = ui._Progress(None, "準備中")
    dialog.update_progress("download", 36_000_000, 60_000_000)
    assert dialog.bar.value() == 60 and "ダウンロード" in dialog.status.text()
    assert dialog.amount.text() == "36.0 / 60.0 MB"
    dialog.update_progress("verify", 0, 0)
    assert dialog.bar.maximum() == 0 and "整合性" in dialog.status.text()
    dialog.update_progress("extract", 3, 4)
    assert dialog.bar.value() == 75 and "展開" in dialog.status.text()
    dialog.update_progress("probe", 0, 0)
    assert "試験起動" in dialog.status.text()
    dialog.update_progress("ready", 1, 1)
    assert dialog.bar.value() == 100
    dialog.received(None, "")


def test_worker_progress(app):
    def task(report):
        report("download", 1, 2)
        report("ready", 1, 1)
        return "target"
    assert ui._run(None, "準備中", task, idle_ms=1000, total_ms=2000) == ("target", "")
    assert ui._STAGE_SLOTS.acquire(timeout=2)
    ui._STAGE_SLOTS.release()


def test_stage_timeout_returns_without_waiting(app, monkeypatch):
    release = Event()
    finished = Event()
    monkeypatch.setattr(ui, "_show_error", lambda *args: None)
    def task(report):
        try:
            report("download", 0, 100)
            release.wait(10)
            report("download", 100, 100)
            pytest.fail("cancelled stage must not continue")
        except ui.updater.UpdateCancelled:
            pass
        finally:
            finished.set()
    started = monotonic()
    try:
        target, error = ui._run(None, "準備中", task, idle_ms=100, total_ms=1000)
        assert target is None and error and monotonic() - started < 2
        assert ui._run(None, "準備中", task)[0] is None
    finally:
        release.set()
        assert finished.wait(2)
    # Wait for the isolated worker to release its slot, not for a network call.
    assert ui._STAGE_SLOTS.acquire(timeout=2)
    ui._STAGE_SLOTS.release()


def test_stage_cancel_returns_without_waiting(app):
    release = Event()
    finished = Event()
    def task(report):
        try:
            report("probe", 0, 0)
            release.wait(10)
            report("ready", 1, 1)
        except ui.updater.UpdateCancelled:
            pass
        finally:
            finished.set()
        return "late target"
    def close():
        for dialog in app.topLevelWidgets():
            if dialog.objectName() == "updateStageProgress" and dialog.isVisible():
                assert dialog.close()
                return
        QTimer.singleShot(20, close)
    QTimer.singleShot(100, close)
    started = monotonic()
    try:
        assert ui._run(None, "準備中", task) == (None, "")
        assert monotonic() - started < 2
    finally:
        release.set()
        assert finished.wait(2)
    assert ui._STAGE_SLOTS.acquire(timeout=2)
    ui._STAGE_SLOTS.release()
