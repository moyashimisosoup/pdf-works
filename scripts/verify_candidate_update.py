"""Isolated Windows CI acceptance: published old package and exact local candidate.
No school data; no existing user installation; no publication.
"""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import tempfile
import time
import json

from pdf_works import updater as u

OLD = "v5.0.16-preview"
NEW = u.CURRENT


def public_offer(tag, current):
    url = f"https://api.github.com/repos/{u.REPO}/releases/tags/{tag}"
    release = json.loads(u._get(url, 4_000_000))
    offer = u.select_offer([release], current)
    if not offer or offer.tag != tag:
        raise RuntimeError("Expected published release not available")
    return offer


def window_for(proc, tag, timeout=60):
    user = ctypes.WinDLL("user32", use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    until = time.monotonic() + timeout
    titles = set()
    while time.monotonic() < until:
        if proc.poll() is not None:
            raise RuntimeError(f"Editor exited early: {proc.returncode}")
        found = []

        @callback
        def visit(hwnd, _):
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == proc.pid and user.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(512)
                user.GetWindowTextW(hwnd, title, len(title))
                titles.add(title.value)
                if "PDF Works " + tag in title.value:
                    found.append(hwnd)
            return True

        user.EnumWindows(visit, 0)
        if found:
            return found[0]
        time.sleep(.1)
    raise TimeoutError(f"Editor {tag} window not visible; own-process titles: {sorted(titles)!r}")


def close_editor(proc, hwnd):
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    if not user.PostMessageW(hwnd, 0x0010, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    if proc.wait(timeout=45):
        raise RuntimeError("Editor did not exit normally")


def main():
    if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Run only in the isolated Windows GitHub Actions runner")
    with tempfile.TemporaryDirectory(prefix="pdfworks-update-accept-") as work:
        root = Path(work)
        local = root / "local"
        local.mkdir()
        os.environ["LOCALAPPDATA"] = str(local)
        user_data = local / "PDF Works"
        user_data.mkdir()
        sentinel = user_data / "user-canary.txt"
        sentinel.write_text("preserve", encoding="ascii")
        old_offer = public_offer(OLD, "v5.0.15-preview")
        archive = Path(__file__).resolve().parents[1] / "output" / "exe-package" / u.ASSET
        import hashlib
        with archive.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        new_offer = u.Offer(NEW, archive.stat().st_size, digest)
        checksum_file = archive.with_name("SHA256SUMS.txt")
        assert checksum_file.read_text(encoding="ascii").strip() == f"{digest}  {u.ASSET}"
        old_zip = root / "old.zip"
        checksum = u._get(u.DOWNLOAD + OLD + "/SHA256SUMS.txt", 4096).decode("ascii").strip()
        if checksum != f"{old_offer.sha256}  {u.ASSET}":
            raise RuntimeError("Old release checksum mismatch")
        u._download(u.DOWNLOAD + OLD + "/" + u.ASSET, old_zip, old_offer.size, old_offer.sha256)
        old = root / "old-app"
        u.extract(old_zip, old)
        original = u._files(old)
        env = dict(os.environ, QT_QPA_PLATFORM="windows", PYINSTALLER_RESET_ENVIRONMENT="1")
        processes = []
        try:
            previous = subprocess.Popen([str(old / u.EXE)], cwd=old, env=env)
            processes.append(previous)
            hwnd = window_for(previous, OLD)
            print("Frozen old editor visible", flush=True)
            phases = []
            def report(phase, done, total):
                if not phases or phases[-1] != phase:
                    phases.append(phase)
                    print(f"Stage: {phase}", flush=True)
            get, download = u._get, u._download
            def candidate_get(url, limit):
                if url != u.DOWNLOAD + NEW + "/SHA256SUMS.txt":
                    raise RuntimeError("Unexpected candidate metadata URL")
                return checksum_file.read_bytes()
            def candidate_download(url, target, size, digest, progress):
                if url != u.DOWNLOAD + NEW + "/" + u.ASSET:
                    raise RuntimeError("Unexpected candidate ZIP URL")
                with archive.open("rb") as src, target.open("xb") as dest:
                    total = 0
                    h = hashlib.sha256()
                    while chunk := src.read(1024 * 1024):
                        h.update(chunk)
                        dest.write(chunk)
                        total += len(chunk)
                        progress("download", total, size)
                progress("verify", 0, 0)
                if total != size or h.hexdigest() != digest:
                    raise RuntimeError("Candidate ZIP digest mismatch")
            try:
                u._get, u._download = candidate_get, candidate_download
                staged = u.stage(new_offer, OLD, report)
            finally:
                u._get, u._download = get, download
            assert phases == ["metadata", "download", "verify", "extract", "probe", "manifest", "ready"]
            assert u.verified(staged, NEW)
            assert u.read_pointer(u.root(), "active.txt") is None
            assert u._files(old) == original
            assert sentinel.read_text(encoding="ascii") == "preserve"
            # Exercise the actual frozen activation command, including waiting
            # for the old editor's process and writing the pointer on UI startup.
            newer = subprocess.Popen([str(staged / u.EXE), "--update-activate", str(previous.pid)],
                                     cwd=staged, env=env)
            processes.append(newer)
            close_editor(previous, hwnd)
            new_hwnd = window_for(newer, NEW)
            until = time.monotonic() + 30
            while time.monotonic() < until:
                if u.read_pointer(u.root(), "active.txt") == staged:
                    break
                if newer.poll() is not None:
                    raise RuntimeError("New editor exited before activation")
                time.sleep(.25)
            else:
                raise TimeoutError("New editor did not activate")
            assert u.verified(staged, NEW)
            close_editor(newer, new_hwnd)
            assert u._files(old) == original
            assert sentinel.read_text(encoding="ascii") == "preserve"
            print(f"Public {OLD} -> exact candidate {NEW}: source staging, frozen activation and normal exit verified; original and user canary preserved.", flush=True)
        finally:
            for proc in processes:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=15)


if __name__ == "__main__":
    main()
