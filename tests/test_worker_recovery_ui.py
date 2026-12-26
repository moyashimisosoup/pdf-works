"""Kill the real PDF process and check that the user's work survives."""
import multiprocessing as mp
import os
from pathlib import Path
import subprocess
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
pytest.importorskip("PySide6")
import pymupdf as fitz
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
from pdf_works.ui.editor_window import EditWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait(app, condition, seconds=20):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        app.processEvents()
        time.sleep(.01)


def make(path, pages=3, picture=False, **save):
    with fitz.open() as doc:
        for i in range(pages):
            page = doc.new_page(width=300, height=400)
            page.insert_text((30, 50), f"P{i}")
            if picture:
                pix = fitz.Pixmap(fitz.csRGB, 2000, 2600, os.urandom(2000 * 2600 * 3), False)
                page.insert_image(page.rect, pixmap=pix)
        doc.set_toc([[1, "first", 1]])
        doc.save(path, **save)
    return path


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """Pictures that do not compress, so that saving takes a while."""
    return make(tmp_path_factory.mktemp("big") / "big.pdf", 12, picture=True)


@pytest.fixture
def messages(monkeypatch):
    shown = []
    def record(answer):
        def show(parent, title, text, *args):
            shown.append((title, text))
            return answer
        return show
    monkeypatch.setattr(QMessageBox, "warning", record(QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "information", record(QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "critical", record(QMessageBox.StandardButton.Close))
    monkeypatch.setattr(QMessageBox, "question", record(QMessageBox.StandardButton.Yes))
    return shown


@pytest.fixture
def window(app, messages, tmp_path):
    view = EditWindow()
    view.show()
    wait(app, lambda: view._bridge.state == "running")
    view.open_pdf(str(make(tmp_path / "in.pdf")))
    wait(app, lambda: view._session is not None)
    yield view
    messages.clear()
    view.close()
    assert view._bridge.state == "closed" and view._bridge._process is None


def kill(window):
    window._bridge._process.kill()


def recover(app, window):
    kill(window)
    wait(app, lambda: window._bridge.state != "running")
    wait(app, lambda: window._bridge.state == "running")


def save(app, window, monkeypatch, target):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window._save_as()
    wait(app, lambda: not window._saving)


def test_edits_survive_a_crash_while_idle(app, window, messages, tmp_path, monkeypatch):
    window._add_blank()
    wait(app, lambda: window._add_request is None)
    window._add_pdfs([str(make(tmp_path / "more.pdf", 1))])  # refused: has a bookmark
    wait(app, lambda: window._add_request is None)
    plain = tmp_path / "plain.pdf"
    with fitz.open() as doc:
        doc.new_page(width=300, height=400).insert_text((30, 50), "ADDED")
        doc.save(plain)
    window._add_pdfs([str(plain)])
    wait(app, lambda: window._add_request is None)
    window._session.rotate(0, 90)
    before = window._session.snapshot()
    assert len(before) == 5
    recover(app, window)
    assert window._session.snapshot() == before and window._dirty()
    out = tmp_path / "out.pdf"
    save(app, window, monkeypatch, out)
    with fitz.open(out) as doc:
        assert sorted(p.get_text().strip() for p in doc) == ["", "ADDED", "P0", "P1", "P2"]
        assert doc[0].rotation == 90
    assert not window._dirty()


def test_crash_while_saving_reports_and_cleans_up(app, window, big, messages, tmp_path, monkeypatch):
    window.open_pdf(str(big))
    wait(app, lambda: len(window._sizes) == 12)
    window._session.rotate(0, 90)
    folder = tmp_path / "saved"
    folder.mkdir()
    out = folder / "out.pdf"
    foreign = folder / ".pdf-works-other.pdf"
    foreign.write_bytes(b"not ours")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    window._save_as()
    request = window._save_request
    wait(app, lambda: window._bridge._active.value == request
         or not window._saving)
    end = time.monotonic() + 5
    while len(list(folder.iterdir())) < 2 and time.monotonic() < end:
        pass
    kill(window)
    messages.clear()
    wait(app, lambda: window._bridge.state != "running")
    wait(app, lambda: window._bridge.state == "running" and messages)
    assert not window._saving and window._save_request is None
    if not out.exists():
        assert sorted(folder.iterdir()) == [foreign]
        assert "完了していません" in messages[0][1]
        save(app, window, monkeypatch, out)
    assert foreign.exists()
    with fitz.open(out) as doc:
        assert len(doc) == 12 and doc[0].rotation == 90


def test_crash_while_adding_or_opening_keeps_the_document(app, window, messages, tmp_path):
    big = make(tmp_path / "big.pdf", 2)
    window._session.rotate(0, 90)
    before = window._session.snapshot()
    for start in (window._add_blank, lambda: window.open_pdf(str(big))):
        kill(window)
        window._bridge._process.join()
        start()
        messages.clear()
        wait(app, lambda: window._bridge.state != "running")
        wait(app, lambda: window._bridge.state == "running" and messages)
        assert window._session.snapshot() == before
        assert not window._page_output_busy()
        # A successful reply in between separates two independent crashes.
        window.viewer._schedule()
        wait(app, lambda: window._bridge._failures == 0)


def test_changed_original_is_refused_and_window_can_close(app, window, messages, tmp_path):
    window._session.rotate(0, 90)
    kill(window)
    window._bridge._process.join()
    make(tmp_path / "in.pdf", 3)
    wait(app, lambda: window._bridge.state == "stopped")
    assert "元PDFが変更された" in messages[-1][1]
    assert window._dirty() and not window.save_button.isEnabled()
    assert window.retry_button.isVisible()
    # The fixture closes the stopped window and checks that it ended.


def test_repeated_crashes_stop_and_can_be_retried(app, window, messages, tmp_path):
    bridge = window._bridge
    bridge._failures = 1  # No successful reply since an earlier crash.
    kill(window)
    wait(app, lambda: bridge.state == "stopped")
    assert window.retry_button.isVisible()
    assert "停止しています" in window._workspace.inspector_hint.text()
    window.retry_button.click()
    wait(app, lambda: bridge.state == "running")
    assert not window.retry_button.isVisible() and window.save_button.isEnabled()


def test_page_that_kills_the_process_is_not_requested_again(app, window, messages):
    sent = []
    window._on_worker_interrupted({"request": {"op": "render", "page": 0,
                                               "generation": window._generation}})
    window._bridge.send, original = (lambda op, **kw: sent.append(kw["page"])), window._bridge.send
    try:
        window._request_visible_region((0, 0, 10, 10), 1.0)
        window._thumb_queue.extend([0, 1])
        window._send_next_thumbnail()
    finally:
        window._bridge.send = original
    assert sent == [1]


def test_failed_open_keeps_current_document(app, window, messages, tmp_path, monkeypatch):
    window._session.rotate(0, 90)
    before = window._session.snapshot()
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a pdf")
    locked = make(tmp_path / "locked.pdf", encryption=fitz.PDF_ENCRYPT_AES_256,
                  user_pw="u", owner_pw="o")
    for path in (broken, locked, tmp_path / "unplugged.pdf"):
        messages.clear()
        window.open_pdf(str(path))
        wait(app, lambda: window._pending_open is None and any(t == "PDFを開けませんでした" for t, _ in messages))
        text = messages[-1][1]
        assert path.name in text and str(tmp_path) not in text
        assert window._session.snapshot() == before and window.filename.text() == "in.pdf"
    out = tmp_path / "out.pdf"
    save(app, window, monkeypatch, out)
    with fitz.open(out) as doc:
        assert doc[0].rotation == 90 and doc.get_toc() == [[1, "first", 1]]


def test_loss_needs_consent(app, window, messages, tmp_path, monkeypatch):
    source = tmp_path / "attached.pdf"
    with fitz.open(tmp_path / "in.pdf") as doc:
        doc.embfile_add("memo.txt", b"artificial")
        doc.save(source)
    plain = tmp_path / "plain.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.save(plain)
    window.open_pdf(str(source))
    wait(app, lambda: window.filename.text() == source.name)
    window._add_pdfs([str(plain)])
    wait(app, lambda: window._add_request is None)
    asked, answer = [], [False]
    monkeypatch.setattr(window, "_confirm_loss", lambda lost: asked.append(lost) or answer[0])
    out = tmp_path / "out.pdf"
    save(app, window, monkeypatch, out)
    assert asked == [{"attachments": 1}] and not out.exists() and window._dirty()
    answer[0] = True
    save(app, window, monkeypatch, out)
    assert out.exists() and not window._dirty() and len(asked) == 2


def test_page_with_form_fields_is_not_copied(app, window, messages, tmp_path):
    source = tmp_path / "form.pdf"
    with fitz.open(tmp_path / "in.pdf") as doc:
        field = fitz.Widget()
        field.field_name, field.field_type = "name", fitz.PDF_WIDGET_TYPE_TEXT
        field.rect = fitz.Rect(72, 300, 200, 330)
        doc[1].add_widget(field)
        doc.save(source)
    window.open_pdf(str(source))
    wait(app, lambda: window.filename.text() == source.name)
    window._select_page(0)
    window._edit(("duplicate",))
    assert len(window._session.pages) == 4
    window._select_page(2)
    messages.clear()
    window._edit(("duplicate",))
    assert "入力欄" in messages[0][1] and len(window._session.pages) == 4
    window._edit(("cut",))
    window._edit(("paste",))
    assert len(window._session.pages) == 4 and len(messages) == 1
    window._edit(("paste",))
    assert len(window._session.pages) == 4 and len(messages) == 2


def _own_a_worker(connection):
    from pdf_works.workers.renderer import run_worker
    context = mp.get_context("spawn")
    requests, results = context.Queue(), context.Queue()
    process = context.Process(target=run_worker, args=(requests, results), daemon=True)
    process.start()
    requests.put({"id": 1, "generation": 1, "op": "unknown"})
    results.get(timeout=20)
    connection.send(process.pid)
    time.sleep(60)


def _alive(pid):
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
                            capture_output=True, text=True, errors="replace").stdout
    return f'"{pid}"' in listed


def test_worker_ends_when_the_window_process_is_killed():
    context = mp.get_context("spawn")
    ours, theirs = context.Pipe()
    owner = context.Process(target=_own_a_worker, args=(theirs,))
    owner.start()
    assert ours.poll(30)
    pid = ours.recv()
    assert _alive(pid)
    owner.kill()
    owner.join()
    end = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < end:
        time.sleep(.1)
    assert not _alive(pid)


def test_tilted_page_is_extracted_and_split_without_saving_first(app, window, tmp_path, monkeypatch):
    source = Path(window._pdf_path)
    original = source.read_bytes()
    window._session.set_fine_many([1], 50)
    window._select_page(1)
    target = tmp_path / "one.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window.extract_button.click()
    wait(app, lambda: not window._page_exporting)
    folder = tmp_path / "split"
    folder.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(folder))
    window.split_button.click()
    wait(app, lambda: not window._page_exporting)
    parts = list(folder.glob("*.pdf"))
    assert len(parts) == 1
    for path in (target, parts[0]):
        with fitz.open(path) as doc:
            assert len(doc) == 1 and doc[0].get_text().split() == ["P1"]
            line = doc[0].get_text("dict")["blocks"][0]["lines"][0]
            assert abs(line["dir"][1]) == pytest.approx(0.0872, abs=0.002)  # sin 5 degrees
    assert source.read_bytes() == original


def begin_big_save(app, window, big, tmp_path, monkeypatch):
    """Start a save that takes a while; return its folder and target."""
    window.open_pdf(str(big))
    wait(app, lambda: len(window._sizes) == 12)
    window._session.rotate(0, 90)
    folder = tmp_path / "saved"
    folder.mkdir()
    out = folder / "out.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    window._save_as()
    wait(app, lambda: window._bridge._active.value == window._save_request)
    return folder, out


def freeze(window):
    """The process still exists but never answers, like a hung library."""
    import ctypes
    handle = ctypes.c_void_p(int(window._bridge._process._popen._handle))
    assert ctypes.windll.ntdll.NtSuspendProcess(handle) == 0


windows_only = pytest.mark.skipif(os.name != "nt", reason="suspends a Windows process")


@windows_only
def test_hung_save_can_be_cancelled(app, window, big, messages, tmp_path, monkeypatch):
    from pdf_works.workers import bridge
    monkeypatch.setattr(bridge, "STALL_SECONDS", .5)
    folder, out = begin_big_save(app, window, big, tmp_path, monkeypatch)
    freeze(window)
    window._bridge._next_notice = .5
    before = window._session.snapshot()
    wait(app, lambda: window.cancel_button.isVisible())
    wait(app, lambda: "右下の「中止」" in window.statusBar().currentMessage())
    assert window._stall_box is None  # the button is enough; no dialog
    messages.clear()
    window.cancel_button.click()
    assert not window._saving and window.cancel_button.isHidden()
    wait(app, lambda: window._bridge.state == "running")
    assert not list(folder.iterdir()) and not messages
    assert "中止しました" in window.statusBar().currentMessage()
    assert window._session.snapshot() == before and window._dirty()
    save(app, window, monkeypatch, out)
    with fitz.open(out) as doc:
        assert len(doc) == 12 and doc[0].rotation == 90


@windows_only
def test_partial_files_of_any_job_are_removed(app, window, messages, tmp_path):
    """Files are known by name, not guessed from the folder."""
    from pdf_works.workers.renderer import PARTIALS
    ours, theirs = tmp_path / ".pdfworks-import-1.pdf", tmp_path / ".pdfworks-import-2.pdf"
    for path in (ours, theirs):
        path.write_bytes(b"x")
    folder = Path(window._bridge._temp_dir)
    (folder / PARTIALS).write_text(f"{ours}\n{tmp_path / 'published.pdf'}\n", encoding="utf-8")
    recover(app, window)
    assert not ours.exists() and theirs.exists() and not folder.exists()


@windows_only
def test_hung_page_offers_to_stop_and_is_not_requested_again(app, window, messages, monkeypatch):
    freeze(window)
    window.viewer.set_zoom(2.0)
    window.viewer._schedule()
    wait(app, lambda: any(r["op"] == "render" for r in window._bridge._sent.values()))
    request = next(i for i, r in window._bridge._sent.items() if r["op"] == "render")
    window._bridge._active.value = request  # taken from the queue, then stuck
    window._bridge._poll()
    window._bridge._next_notice = .1
    wait(app, lambda: window._stall_box is not None)
    assert not window.cancel_button.isVisible()
    box = window._stall_box[1]
    assert box.isVisible()
    next(b for b in box.buttons() if b.text() == "中止する").click()
    wait(app, lambda: window._bridge.state == "running")
    assert window._stall_box is None and window._broken_pages == {0}
    assert window._bridge._failures == 0


@windows_only
def test_closing_during_a_job_asks_and_stops_it(app, window, big, messages, tmp_path, monkeypatch):
    folder, _ = begin_big_save(app, window, big, tmp_path, monkeypatch)
    freeze(window)
    messages.clear()
    answers = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QMessageBox, "question",
                        lambda parent, title, text, *a: messages.append((title, text)) or answers.pop(0))
    window.close()
    assert window.isVisible() and window._saving and len(messages) == 1
    answers += [QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Yes]
    window.close()
    assert not window.isVisible() and window._bridge.state == "closed"
    assert ["処理中", "処理中", "未保存の編集"] == [title for title, _ in messages]
    assert not list(folder.iterdir())
