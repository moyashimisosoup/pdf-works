"""Isolated Windows CI acceptance: actual public packages, source stage and frozen activation.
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

OLD = "v5.0.11-preview"
NEW = "v5.0.12-preview"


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
                if title.value in ("更新起動エラー", "更新切替エラー", "PDF Works"):
                    # Capture only the isolated test application's own dialog text.
                    @callback
                    def child(control, _):
                        text = ctypes.create_unicode_buffer(1024)
                        user.GetWindowTextW(control, text, len(text))
                        if text.value:
                            titles.add("dialog: " + text.value)
                        return True
                    user.EnumChildWindows.argtypes = [wintypes.HWND, callback, wintypes.LPARAM]
                    user.EnumChildWindows(hwnd, child, 0)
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
        # The immutable 5.0.12 executable compares Path.resolve().parent
        # with its LocalAppData-derived root using lexical equality. Use the
        # canonical spelling of this isolated test directory from the outset.
        # The previous run exposed an activation error; do not modify either
        # released executable or relax the activation assertions.
        raw_root = Path(work)
        root = raw_root.resolve(strict=True)
        print(f"CI temporary root: canonical spelling differs={raw_root != root}", flush=True)
        local = root / "local"
        local.mkdir()
        os.environ["LOCALAPPDATA"] = str(local)
        user_data = local / "PDF Works"
        user_data.mkdir()
        sentinel = user_data / "user-canary.txt"
        sentinel.write_text("preserve", encoding="ascii")
        old_offer = public_offer(OLD, "v5.0.10-preview")
        new_offer = public_offer(NEW, OLD)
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
            staged = u.stage(new_offer, OLD, report)
            assert phases == ["metadata", "download", "verify", "extract", "probe", "manifest", "ready"]
            assert u.verified(staged, NEW)
            legacy_base = u.root()
            resolved_parent = (staged / u.EXE).resolve(strict=True).parent.parent
            print(f"Historical activation precondition: lexical_match={resolved_parent == legacy_base}, same_directory={resolved_parent.samefile(legacy_base)}", flush=True)
            assert resolved_parent == legacy_base, "Canonical fixture path does not satisfy the historical EXE path precondition"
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
            print("Public 5.0.11 -> 5.0.12: source staging, frozen activation and normal exit verified; original and user canary preserved.", flush=True)
        finally:
            for proc in processes:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=15)


if __name__ == "__main__":
    main()
