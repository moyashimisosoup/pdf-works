"""Focused updater tests; no network, no real documents and no EXE execution."""
import hashlib
import io
import json
from zipfile import ZipFile
import pytest
from pdf_works import updater as u


def fake_package(extra=None):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(u.EXE, b"fake executable")
        archive.writestr("_internal/runtime.dll", b"runtime")
        if extra:
            archive.writestr(extra, b"unexpected")
    return data.getvalue()


def managed(base, tag, suffix):
    path = base / (tag + "-" + suffix * 32)
    u.extract(fake_package(), path)
    (path / u.MANIFEST).write_text(json.dumps({"tag": tag, "files": u._files(path)}))
    return path


def test_numeric_versions_and_digest():
    def release(tag):
        return {"tag_name": tag, "prerelease": True, "draft": False,
                "assets": [{"name": u.ASSET, "digest": "sha256:" + "a" * 64, "size": 1024},
                           {"name": "SHA256SUMS.txt"}]}
    assert u.select_offer([release("v5.0.2-preview"), release("v5.0.10-preview")], "v5.0.1-preview").tag == "v5.0.10-preview"
    assert u.select_offer([release(u.CURRENT)], u.CURRENT) is None
    setup = release("setup-online-v1.0.1")
    next_app = release("v5.0.11-preview")
    assert u.select_offer([setup, next_app], "v5.0.10-preview").tag == "v5.0.11-preview"
    assert u.select_offer([setup], "v5.0.10-preview") is None
    bad = release("v5.0.2-preview")
    bad["assets"][0]["digest"] = ""
    with pytest.raises(ValueError):
        u.select_offer([bad], "v5.0.1-preview")


@pytest.mark.parametrize("name", ["../outside", "_internal/../../outside",
                                  "_internal/CON.txt", "_internal/data.pdf",
                                  "_internal/stream:bad", "PDFWorks.EXE"])
def test_archive_rejects_unsafe_files(tmp_path, name):
    with pytest.raises(ValueError):
        u.extract(fake_package(name), tmp_path / "stage")


def test_retention_only_verified_older_packages(tmp_path):
    active = managed(tmp_path, "v5.0.4-preview", "a")
    recent = managed(tmp_path, "v5.0.3-preview", "b")
    old = managed(tmp_path, "v5.0.2-preview", "c")
    modified = managed(tmp_path, "v5.0.1-preview", "d")
    future = managed(tmp_path, "v5.0.5-preview", "e")
    (modified / "user.pdf").write_bytes(b"preserve")
    manual = tmp_path / "manual"
    manual.mkdir()
    u.write_pointer(tmp_path, "active.txt", active)
    assert u.clean_old(tmp_path, active, keep=1) == 1
    assert not old.exists()
    assert all(p.exists() for p in (active, recent, modified, future, manual))
    assert u.clean_old(tmp_path, active, keep=0) == 1
    assert not recent.exists()
    assert (modified / "user.pdf").read_bytes() == b"preserve"


def test_stage_verifies_then_probes(tmp_path, monkeypatch):
    package = fake_package()
    digest = hashlib.sha256(package).hexdigest()
    monkeypatch.setattr(u, "root", lambda: tmp_path)
    monkeypatch.setattr(u, "_get", lambda *args: (digest + "  " + u.ASSET).encode())
    events = []
    def download(url, target, size, sha, progress=None):
        assert size == len(package) and sha == digest
        target.write_bytes(package)
        progress("download", size, size)
        progress("verify", 0, 0)
    monkeypatch.setattr(u, "_download", download)
    class Probe:
        returncode = 0
    monkeypatch.setattr(u.subprocess, "run", lambda *args, **kwargs: Probe())
    path = u.stage(u.Offer("v5.0.2-preview", len(package), digest), "v5.0.1-preview", lambda *event: events.append(event))
    assert list(dict.fromkeys(e[0] for e in events)) == ["metadata", "download", "verify", "extract", "probe", "manifest", "ready"]
    assert events[-1] == ("ready", 1, 1)
    assert [e for e in events if e[0] == "extract"][-1][1:] == (len(b"fake executable") + len(b"runtime"),) * 2
    assert u.verified(path, "v5.0.2-preview")
    assert u.read_pointer(tmp_path, "active.txt") is None
    assert not list(tmp_path.glob("download-*"))
    (path / "_internal" / "runtime.dll").write_bytes(b"tampered")
    assert not u.verified(path)


def test_download_reports_actual_bytes_and_verifies(tmp_path, monkeypatch):
    payload = b"x" * (1024 * 1024 + 37)
    class Opener:
        def open(self, *args, **kwargs):
            return io.BytesIO(payload)
    monkeypatch.setattr(u.urllib.request, "build_opener", lambda *args: Opener())
    events = []
    u._download("https://github.com/test", tmp_path / "file.zip", len(payload), hashlib.sha256(payload).hexdigest(), lambda *e: events.append(e))
    assert events == [("download", 1024 * 1024, len(payload)), ("download", len(payload), len(payload)), ("verify", 0, 0)]
    assert (tmp_path / "file.zip").read_bytes() == payload


def test_stage_cancel_preserves_active_and_does_not_publish(tmp_path, monkeypatch):
    old = managed(tmp_path, "v5.0.1-preview", "a")
    u.write_pointer(tmp_path, "active.txt", old)
    payload = fake_package()
    digest = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(u, "root", lambda: tmp_path)
    monkeypatch.setattr(u, "_get", lambda *args: (digest + "  " + u.ASSET).encode())
    def download(url, path, size, sha, progress):
        path.write_bytes(payload)
        progress("download", size, size)
    monkeypatch.setattr(u, "_download", download)
    def report(phase, done, total):
        if phase == "extract":
            raise u.UpdateCancelled("cancelled")
    with pytest.raises(u.UpdateCancelled):
        u.stage(u.Offer("v5.0.2-preview", len(payload), digest), "v5.0.1-preview", report)
    assert u.read_pointer(tmp_path, "active.txt") == old
    assert not list(tmp_path.glob("download-*"))
    assert not list(tmp_path.glob("v5.0.2-preview-*"))


def test_managed_location_requires_same_safe_verified_directory(tmp_path):
    base = tmp_path / "versions"
    base.mkdir()
    target = managed(base, "v5.0.13-preview", "a")
    assert u.managed_location(base, target, "v5.0.13-preview") == target
    assert u.managed_location(base, target, "v5.0.12-preview") is None
    outside = managed(tmp_path, "v5.0.13-preview", "b")
    assert u.managed_location(base, outside, "v5.0.13-preview") is None
    (target / "_internal" / "runtime.dll").write_bytes(b"tampered")
    assert u.managed_location(base, target, "v5.0.13-preview") is None


def test_shortcut_anchor_and_linked_versions_survive_zero_retention(tmp_path):
    active = managed(tmp_path, "v5.0.16-preview", "a")
    anchor = managed(tmp_path, "v5.0.15-preview", "b")
    linked = managed(tmp_path, "v5.0.14-preview", "c")
    old = managed(tmp_path, "v5.0.13-preview", "d")
    u.write_pointer(tmp_path, "active.txt", active)
    u.write_pointer(tmp_path, "shortcut-anchor.txt", anchor)
    assert u.clean_old(tmp_path, active, keep=0, protected={linked.name}) == 1
    assert not old.exists()
    assert u.verified(anchor) and u.verified(linked) and u.verified(active)


def test_shell_target_scan_only_protects_managed_pdfworks(tmp_path, monkeypatch):
    from pdf_works import shell_identity as si
    import base64
    linked = managed(tmp_path, "v5.0.14-preview", "c")
    targets = [str(linked / u.EXE), str(tmp_path / "elsewhere" / u.EXE),
               str(linked / "other.exe")]
    monkeypatch.setattr(si, "_powershell", lambda *a, **kw:
                        base64.b64encode(json.dumps(targets).encode()).decode())
    assert si.protected_targets(tmp_path) == {linked.name.casefold()}


def test_desktop_shortcut_reuses_verified_anchor(tmp_path, monkeypatch):
    from pdf_works import shell_identity as si
    active = managed(tmp_path, u.CURRENT, "a")
    monkeypatch.setattr(u, "available", lambda: True)
    monkeypatch.setattr(u, "root", lambda: tmp_path)
    monkeypatch.setattr(si.sys, "executable", str(active / u.EXE))
    calls = []
    def create(script, **values):
        calls.append(values["PDFWORKS_LINK_TARGET"])
        return "created" if len(calls) == 1 else "exists"
    monkeypatch.setattr(si, "_powershell", create)
    assert si.create_desktop_shortcut() == "created"
    assert u.read_pointer(tmp_path, "shortcut-anchor.txt") == active
    assert si.create_desktop_shortcut() == "exists"
    assert calls == [str(active / u.EXE)] * 2


@pytest.mark.skipif(__import__("os").name != "nt", reason="Windows shell COM")
def test_windows_shortcut_creation_without_overwriting_existing(tmp_path):
    from pdf_works import shell_identity as si
    from pathlib import Path
    import os
    # This test redirects only the fixed script's DesktopDirectory lookup to
    # an isolated temporary folder. It never touches the actual desktop.
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    other = desktop / "PDF Works.lnk"
    other.write_bytes(b"unrelated existing file")
    target = tmp_path / u.EXE
    target.write_bytes(b"synthetic")
    script = si._CREATE.replace("[Environment]::GetFolderPath('DesktopDirectory')",
                                "$env:PDFWORKS_TEST_DESKTOP")
    assert script != si._CREATE
    # A real unrelated shortcut rather than an invalid shell link.
    other.unlink()
    foreign = tmp_path / "other.exe"
    foreign.write_bytes(b"synthetic")
    def call(exe):
        return si._powershell(script, PDFWORKS_TEST_DESKTOP=str(desktop),
                              PDFWORKS_LINK_TARGET=str(exe))
    assert call(foreign) == "created"
    original = other.read_bytes()
    assert call(target) == "created"
    created = desktop / "PDF Works (1).lnk"
    assert created.is_file() and other.read_bytes() == original
    assert call(target) == "exists"
    assert len(list(desktop.glob("*.lnk"))) == 2


def test_startup_hashes_each_version_once(tmp_path, monkeypatch):
    current = managed(tmp_path, "v5.0.2-preview", "a")
    newer = managed(tmp_path, "v5.0.3-preview", "b")
    u.write_pointer(tmp_path, "active.txt", current)
    hashed = []
    files = u._files
    monkeypatch.setattr(u, "_files", lambda path, *rest: hashed.append(path) or files(path, *rest))
    assert u.startup_versions(tmp_path, current, "v5.0.2-preview") == (current, None)
    assert hashed == [current]

    hashed.clear()
    u.write_pointer(tmp_path, "active.txt", newer)
    hashed.clear()
    assert u.startup_versions(tmp_path, current, "v5.0.2-preview") == (current, newer)
    assert hashed == [current, newer]
    monkeypatch.setattr(u, "available", lambda: True)
    monkeypatch.setattr(u, "root", lambda: tmp_path)
    started = []
    monkeypatch.setattr(u.subprocess, "Popen", lambda args, **kwargs: started.append(args))
    u.launch(newer, checked=True)
    assert hashed == [current, newer] and started == [[str(newer / u.EXE)]]


def test_startup_still_rejects_changed_versions(tmp_path, monkeypatch):
    current = managed(tmp_path, "v5.0.2-preview", "a")
    newer = managed(tmp_path, "v5.0.3-preview", "b")
    u.write_pointer(tmp_path, "active.txt", newer)
    (newer / "_internal" / "runtime.dll").write_bytes(b"tampered")
    assert u.startup_versions(tmp_path, current, "v5.0.2-preview") == (current, None)
    monkeypatch.setattr(u, "available", lambda: True)
    monkeypatch.setattr(u, "root", lambda: tmp_path)
    with pytest.raises(ValueError):
        u.launch(newer)
    u.write_pointer(tmp_path, "active.txt", current)
    (current / "_internal" / "runtime.dll").write_bytes(b"tampered")
    assert u.startup_versions(tmp_path, current, "v5.0.2-preview") == (None, None)


def test_update_checks_free_space_before_download(tmp_path, monkeypatch):
    digest = "a" * 64
    monkeypatch.setattr(u, "root", lambda: tmp_path)
    monkeypatch.setattr(u, "_get", lambda *args: (digest + "  " + u.ASSET).encode())
    downloads = []
    monkeypatch.setattr(u, "_download", lambda *args: downloads.append(args))
    size = 100_000_000
    usage = type("Usage", (), {"free": size * 4 + u.SPACE_MARGIN - 1})
    monkeypatch.setattr(u.shutil, "disk_usage", lambda path: usage)
    with pytest.raises(ValueError, match="空き容量が足りません.*約450MB必要.*約449MB"):
        u.stage(u.Offer("v5.0.2-preview", size, digest), "v5.0.1-preview")
    assert not downloads and not list(tmp_path.iterdir())


def test_extract_checks_exact_space_before_writing(tmp_path, monkeypatch):
    usage = type("Usage", (), {"free": u.SPACE_MARGIN})
    monkeypatch.setattr(u.shutil, "disk_usage", lambda path: usage)
    with pytest.raises(ValueError, match="空き容量が足りません"):
        u.extract(fake_package(), tmp_path / "app")
    assert not list((tmp_path / "app").iterdir())


def test_version_that_keeps_failing_can_be_left(tmp_path, monkeypatch):
    newer = managed(tmp_path, "v5.0.3-preview", "b")
    other = managed(tmp_path, "v5.0.4-preview", "c")
    started, asked = [], []
    monkeypatch.setattr(u, "launch", lambda target, checked: started.append(target))
    stay = lambda target: asked.append(target) or True
    assert u.hand_over(tmp_path, newer, stay) and u.hand_over(tmp_path, newer, stay)
    assert started == [newer, newer] and not asked
    # Neither start reached a usable window, so ask before the third one.
    assert not u.hand_over(tmp_path, newer, stay)
    assert started == [newer, newer] and asked == [newer]
    assert u.hand_over(tmp_path, newer, lambda target: False)  # try once more
    assert u.failed_starts(tmp_path, newer) == 3
    assert u.failed_starts(tmp_path, other) == 0  # a later update starts afresh
    u.clear_start(tmp_path)
    assert u.failed_starts(tmp_path, newer) == 0 and u.hand_over(tmp_path, newer, stay)
    assert asked == [newer] and not list(tmp_path.glob(".pointer-*"))


@pytest.mark.parametrize("text", ["", "x", "name -5", "name many", "a b c", "x" * 200])
def test_damaged_start_record_never_blocks_the_start(tmp_path, monkeypatch, text):
    newer = managed(tmp_path, "v5.0.3-preview", "b")
    (tmp_path / u.STARTING).write_text(text.replace("name", newer.name), encoding="ascii")
    started = []
    monkeypatch.setattr(u, "launch", lambda target, checked: started.append(target))
    assert u.hand_over(tmp_path, newer, lambda target: True) and started == [newer]


def test_unwritable_start_record_never_blocks_the_start(tmp_path, monkeypatch):
    newer = managed(tmp_path, "v5.0.3-preview", "b")
    (tmp_path / u.STARTING).mkdir()
    started = []
    monkeypatch.setattr(u, "launch", lambda target, checked: started.append(target))
    assert u.hand_over(tmp_path, newer, lambda target: True) and started == [newer]
    u.clear_start(tmp_path)
    assert not list(tmp_path.glob(".pointer-*"))
