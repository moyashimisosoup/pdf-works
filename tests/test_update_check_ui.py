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
