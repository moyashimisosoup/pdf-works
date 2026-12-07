"""Explicit, modal update workflow. Network and package I/O stay off the UI thread."""
from __future__ import annotations

from queue import Empty, Queue
from threading import BoundedSemaphore, Thread

from PySide6.QtCore import QSettings, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import QDialog, QInputDialog, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout
from .. import updater


class _Job(QThread):
    result = Signal(object, str)

    def __init__(self, task, parent):
        super().__init__(parent)
        self.task = task

    def run(self):
        try:
            self.result.emit(self.task(), "")
        except Exception as exc:
            self.result.emit(None, str(exc)[:500] or type(exc).__name__)


class _Progress(QDialog):
    def __init__(self, parent, text):
        super().__init__(parent)
        self.setWindowTitle("PDF Works | アップデート")
        self.setMinimumWidth(360)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text))
        progress = QProgressBar(self)
        progress.setRange(0, 0)
        layout.addWidget(progress)
        self.done = False
        self.reply = None

    @Slot(object, str)
    def received(self, value, error):
        self.reply = (value, error)
        self.done = True
        self.accept()

    def reject(self):
        if self.done:
            super().reject()

    def closeEvent(self, event):
        if self.done:
            super().closeEvent(event)
        else:
            event.ignore()


def _run(parent, text, task):
    dialog = _Progress(parent, text)
    job = _Job(task, dialog)
    job.result.connect(dialog.received)
    job.start()
    dialog.exec()
    job.wait()
    value, error = dialog.reply or (None, "更新処理を完了できませんでした")
    if error:
        QMessageBox.warning(parent, "更新できません", error)
    return value, error


# The read-only network check must never own a QThread tied to a dialog.
# DNS/proxy/socket code can outlive its timeout; abandoned daemon tasks
# have no Qt references and can neither install anything nor reopen a dialog.
_CHECK_SLOTS = BoundedSemaphore(2)
CHECK_TIMEOUT_MS = 20000


def _run_check(parent, task, *, timeout_ms=CHECK_TIMEOUT_MS):
    """Return (offer, error, cancelled); never wait for a network thread."""
    if not _CHECK_SLOTS.acquire(blocking=False):
        return None, "以前の通信が終了していません。時間をおいて再試行するか、アプリを再起動してください。", False
    inbox = Queue(maxsize=1)

    def work():
        try:
            inbox.put((task(), ""))
        except Exception as exc:
            inbox.put((None, str(exc)[:500] or type(exc).__name__))
        finally:
            _CHECK_SLOTS.release()

    dialog = QDialog(parent)
    dialog.setObjectName("updateCheckProgress")
    dialog.setWindowTitle("PDF Works | アップデート")
    dialog.setMinimumWidth(360)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("最新版を確認しています…"))
    progress = QProgressBar(dialog)
    progress.setRange(0, 0)
    layout.addWidget(progress)
    cancel = QPushButton("キャンセル", dialog)
    cancel.clicked.connect(dialog.reject)
    layout.addWidget(cancel)
    result = None
    poll = QTimer(dialog)
    poll.setInterval(50)
    deadline = QTimer(dialog)
    deadline.setSingleShot(True)

    def receive():
        nonlocal result
        try:
            value, error = inbox.get_nowait()
        except Empty:
            return
        result = (value, error, False)
        dialog.accept()

    def expired():
        nonlocal result
        result = (None, "更新確認が20秒以内に完了しませんでした。通信環境を確認して再試行してください。", False)
        dialog.reject()

    poll.timeout.connect(receive)
    deadline.timeout.connect(expired)
    try:
        Thread(target=work, daemon=True, name="pdfworks-update-check").start()
    except Exception:
        _CHECK_SLOTS.release()
        raise
    poll.start()
    deadline.start(timeout_ms)
    try:
        dialog.exec()
        return result if result is not None else (None, "", True)
    finally:
        poll.stop()
        deadline.stop()
        dialog.deleteLater()


def check_update(window):
    if not updater.available():
        QMessageBox.information(
            window, "アプリのアップデート",
            "現在: " + updater.CURRENT + "\nアプリ内更新はWindows EXE版に対応します。"
        )
        return
    if not window.update_idle():
        QMessageBox.information(window, "更新を保留",
                                "未保存の編集を保存し、比較・出力・ギャラリーを閉じてから更新してください。")
        return
    offer, error, cancelled = _run_check(window, lambda: updater.check(updater.CURRENT))
    if cancelled:
        return
    if error:
        QMessageBox.warning(window, "更新確認できません", error)
        return
    if offer is None:
        QMessageBox.information(window, "更新確認",
                                "新しい配布版はありません。\n現在: " + updater.CURRENT)
        return
    question = ("現在: " + updater.CURRENT + "\n新版: " + offer.tag
                + "\n\n" + offer.notes[:1200]
                + "\n\n新版をダウンロードして検証し、再起動しますか？"
                + "\nPDF・設定・手動配置のファイルは削除しません。")
    if QMessageBox.question(window, "アップデート", question,
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return
    target, error = _run(window, "新版を取得・検証・試験起動しています…",
                         lambda: updater.stage(offer, updater.CURRENT))
    if error or not target:
        return
    if not window.update_idle():
        QMessageBox.warning(window, "更新を保留", "編集または出力が進行中です。")
        return
    window.update_target = target
    if not window.close():
        window.update_target = None


def configure_retention(window):
    settings = QSettings("pdf-works", "desktop")
    choices = ["0（旧版を残さない）", "1（推奨）", "2", "すべて"]
    values = [0, 1, 2, -1]
    try:
        current = int(settings.value("update_keep_previous", 1))
    except (TypeError, ValueError):
        current = 1
    selected, ok = QInputDialog.getItem(
        window, "旧版の保存数", "正常更新後に残す旧版の数",
        choices, values.index(current) if current in values else 1, False,
    )
    if ok:
        settings.setValue("update_keep_previous", values[choices.index(selected)])
