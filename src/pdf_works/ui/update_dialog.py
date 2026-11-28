"""Explicit, modal update workflow. Network and package I/O stay off the UI thread."""
from __future__ import annotations

from PySide6.QtCore import QSettings, QThread, Signal, Slot
from PySide6.QtWidgets import QDialog, QInputDialog, QLabel, QMessageBox, QProgressBar, QVBoxLayout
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
    offer, error = _run(window, "最新版を確認しています…",
                        lambda: updater.check(updater.CURRENT))
    if error:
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
