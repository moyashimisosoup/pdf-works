"""Explicit, modal update workflow. Network and package I/O stay off the UI thread."""
from __future__ import annotations

from queue import Empty, Queue
from threading import BoundedSemaphore, Thread, Event, Lock
from time import monotonic

from PySide6.QtCore import QSettings, QTimer, Slot, Qt
from PySide6.QtWidgets import QDialog, QInputDialog, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QHBoxLayout, QPlainTextEdit
from .. import updater


class _Progress(QDialog):
    def __init__(self, parent, text):
        super().__init__(parent)
        self.setWindowTitle("PDF Works | アップデート")
        self.setObjectName("updateStageProgress")
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        self.status = QLabel(text)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 0)
        layout.addWidget(self.bar)
        self.amount = QLabel("")
        layout.addWidget(self.amount)
        self.elapsed = QLabel("経過時間：0秒")
        layout.addWidget(self.elapsed)
        cancel = QPushButton("中止")
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)

    @Slot(str, int, int)
    def update_progress(self, phase, done, total):
        labels = {
            "metadata": "1/6  配布情報を確認しています…",
            "download": "2/6  ダウンロードしています…",
            "verify": "3/6  ファイルの整合性を確認しています…",
            "extract": "4/6  ファイルを展開しています…",
            "probe": "5/6  新版の試験起動を確認しています…",
            "manifest": "6/6  更新の準備を確定しています…",
            "ready": "更新準備完了・再起動します",
        }
        self.status.setText(labels.get(phase, "更新を準備しています…"))
        if total > 0:
            self.bar.setRange(0, 100)
            self.bar.setValue(min(100, max(0, done * 100 // total)))
            self.amount.setText(f"{done / 1_000_000:.1f} / {total / 1_000_000:.1f} MB" if phase in ("download", "extract") else "")
        else:
            self.bar.setRange(0, 0)
            self.amount.clear()

    @Slot(object, str)
    def received(self, value, error):
        self.accept()


_STAGE_SLOTS = BoundedSemaphore(1)
STAGE_IDLE_MS = 120_000
STAGE_TOTAL_MS = 20 * 60_000


def _run(parent, text, task, *, idle_ms=STAGE_IDLE_MS, total_ms=STAGE_TOTAL_MS):
    """Stage only. Only the UI can authorize activation after a successful reply.
    No Qt references in worker; cancellation/timeout never waits for blocked I/O.
    """
    if not _STAGE_SLOTS.acquire(blocking=False):
        error = "以前の更新処理が終了していません。少し時間をおいて再試行してください。"
        _show_error(parent, "更新を保留", "現在のアプリを引き続き使用できます。", error)
        return None, error
    stop = Event()
    lock = Lock()
    inbox = Queue(maxsize=1)
    started = monotonic()
    latest = (None, 0, 0)
    changed = started

    def report(phase, done, total):
        nonlocal latest, changed
        if stop.is_set():
            raise updater.UpdateCancelled("更新を中止しました")
        with lock:
            latest = (phase, done, total)
            changed = monotonic()

    def work():
        try:
            value = task(report)
            if not stop.is_set():
                inbox.put((value, ""))
        except Exception as exc:
            if not stop.is_set():
                inbox.put((None, str(exc)[:500] or type(exc).__name__))
        finally:
            _STAGE_SLOTS.release()

    dialog = _Progress(parent, text)
    result = None
    shown = None
    timer = QTimer(dialog)
    timer.setInterval(50)

    def poll():
        nonlocal result, shown
        now = monotonic()
        with lock:
            event, activity = latest, changed
        if event[0] is not None and event != shown:
            shown = event
            dialog.update_progress(*event)
        dialog.elapsed.setText(f"経過時間：{int(now-started)}秒")
        try:
            result = inbox.get_nowait()
        except Empty:
            if (now-activity)*1000 >= idle_ms or (now-started)*1000 >= total_ms:
                stop.set()
                result = (None, "更新処理が時間内に応答しませんでした。")
                dialog.reject()
        else:
            dialog.accept()

    timer.timeout.connect(poll)
    try:
        Thread(target=work, daemon=True, name="pdfworks-update-stage").start()
    except Exception:
        _STAGE_SLOTS.release()
        raise
    timer.start()
    try:
        dialog.exec()
        if result is None:
            return None, ""
        value, error = result
        if error:
            _show_error(parent, "更新できません", "更新を完了できませんでした。現在のアプリは引き続き使用できます。", error)
        return value, error
    finally:
        stop.set()
        timer.stop()
        dialog.deleteLater()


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


def _summary(notes):
    # Only explicitly delimited, short user-facing notes. Old technical release
    # bodies never appear in the default dialog.
    lines = notes.splitlines()
    if not lines or lines[0].strip() != "【更新内容】":
        return "使いやすさや動作を改善した新しいバージョンです。"
    result = []
    for line in lines[1:]:
        line = line.strip()
        if not line or line.startswith("【"):
            break
        if len(line) > 100 or len(result) >= 3:
            break
        result.append(line)
    return "\n".join(result) or "新しいバージョンがあります。"


def _show_error(parent, title, summary, details):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(summary)
    box.setDetailedText(details[:1000])
    box.setIcon(QMessageBox.Icon.Warning)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    box.button(QMessageBox.StandardButton.Ok).setText("閉じる")
    box.exec()


class _ConfirmUpdate(QDialog):
    def __init__(self, parent, offer):
        super().__init__(parent)
        self.setWindowTitle("PDF Works | アップデート")
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        heading = QLabel("新しいバージョンがあります")
        heading.setStyleSheet("font-size: 16px; font-weight: 600;")
        layout.addWidget(heading)
        layout.addWidget(QLabel(f"{updater.CURRENT} → {offer.tag}"))
        layout.addWidget(QLabel(f"ダウンロード容量：約 {offer.size / 1_000_000:.0f} MB"))
        summary = QLabel(_summary(offer.notes))
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        note = QLabel("PDFや設定はそのまま。更新後にアプリが再起動します。")
        note.setWordWrap(True)
        layout.addWidget(note)
        details_button = QPushButton("詳細情報を表示")
        details_button.setCheckable(True)
        layout.addWidget(details_button)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlainText(offer.notes)
        self.details.setMaximumHeight(150)
        self.details.hide()
        layout.addWidget(self.details)
        def toggle(visible):
            self.details.setVisible(visible)
            details_button.setText("詳細情報を閉じる" if visible else "詳細情報を表示")
            self.adjustSize()
        details_button.toggled.connect(toggle)
        buttons = QHBoxLayout()
        buttons.addStretch()
        later = QPushButton("あとで")
        later.clicked.connect(self.reject)
        later.setAutoDefault(False)
        update = QPushButton("更新する")
        update.clicked.connect(self.accept)
        update.setAutoDefault(False)
        buttons.addWidget(later)
        buttons.addWidget(update)
        layout.addLayout(buttons)
        later.setFocus()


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
        _show_error(window, "更新確認できません", "最新版を確認できませんでした。通信環境を確認して、再試行してください。", error)
        return
    if offer is None:
        QMessageBox.information(window, "更新確認",
                                "新しい配布版はありません。\n現在: " + updater.CURRENT)
        return
    if _ConfirmUpdate(window, offer).exec() != QDialog.DialogCode.Accepted:
        return
    target, error = _run(window, "更新の準備をしています…",
                         lambda progress: updater.stage(offer, updater.CURRENT, progress))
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
