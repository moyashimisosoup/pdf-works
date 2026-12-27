"""Portable Windows EXE-package updater, adapted from APP-034's release protocol.

Only verified application files are managed. User PDFs, the original launcher,
settings and manually installed fonts are outside the managed tree.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import urllib.request
from dataclasses import dataclass
from zipfile import ZipFile

REPO = "moyashimisosoup/pdf-works"
ASSET = "pdf-works-windows-x64-preview.zip"
EXE = "PDFWorks.exe"
CURRENT = "v5.0.19-preview"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
DOWNLOAD = f"https://github.com/{REPO}/releases/download/"
HOSTS = {"api.github.com", "github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com"}
TAG = re.compile(r"v(\d{1,5})\.(\d{1,5})\.(\d{1,5})-preview")
MANAGED = re.compile(r"(v\d{1,5}\.\d{1,5}\.\d{1,5}-preview)-[a-f0-9]{32}")
HEX = re.compile(r"[a-fA-F0-9]{64}")
MAX_ZIP = 250_000_000
MAX_EXPANDED = 800_000_000
MANIFEST = ".pdf-works-package.json"
SPACE_MARGIN = 50_000_000
STARTING = "starting.txt"
MAX_FAILED_STARTS = 2


@dataclass(frozen=True)
class Offer:
    tag: str
    size: int
    sha256: str
    notes: str = ""


class UpdateCancelled(RuntimeError):
    pass


def version(tag):
    m = TAG.fullmatch(tag)
    return tuple(map(int, m.groups())) if m else None


def root():
    if os.name != "nt" or not os.environ.get("LOCALAPPDATA"):
        raise RuntimeError("Windowsの管理起動版でのみ更新できます")
    return Path(os.environ["LOCALAPPDATA"]) / "PDF Works" / "versions"


def _safe_url(url):
    from urllib.parse import urlsplit
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname not in HOSTS or p.username or p.password or p.port not in (None, 443):
        raise ValueError("許可されていない更新先です")


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _safe_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _expired(der):
    """Return whether a certificate is past its end date; None if unreadable."""
    probe = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        probe.load_verify_locations(cadata=der)
    except ssl.SSLError:
        return None
    now = time.time()
    return any(ssl.cert_time_to_seconds(cert["notAfter"]) < now
               for cert in probe.get_ca_certs())


def _tls_context():
    """Default verification, without the expired certificates Windows may keep.

    OpenSSL can build a chain through an expired certificate left in the Windows
    store and reject a server whose chain is valid. Only the trusted set shrinks:
    chain, host name and date checks stay on.
    """
    trusted = bytearray()
    enumerate_store = getattr(ssl, "enum_certificates", None)
    if enumerate_store is not None:
        for store in ("CA", "ROOT"):
            try:
                entries = enumerate_store(store)
            except PermissionError:
                continue
            for der, encoding, trust in entries:
                if encoding != "x509_asn":
                    continue
                if trust is not True and ssl.Purpose.SERVER_AUTH.oid not in trust:
                    continue
                if _expired(der) is False:
                    trusted += der
    if not trusted:
        return ssl.create_default_context()
    context = ssl.create_default_context(cadata=bytes(trusted))
    context.set_default_verify_paths()
    return context


def _open(req, timeout):
    https = urllib.request.HTTPSHandler(context=_tls_context())
    return urllib.request.build_opener(_Redirect(), https).open(req, timeout=timeout)


def _get(url, limit):
    _safe_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "PDF-Works-Update/1"})
    with _open(req, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("更新データが上限を超えています")
    return data


def _download(url, destination, size, digest, progress=None):
    _safe_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "PDF-Works-Update/1"})
    hasher = hashlib.sha256()
    total = 0
    with _open(req, timeout=20) as response:
        with destination.open("xb") as output:
            read = getattr(response, 'read1', response.read)
            while chunk := read(1024 * 1024):
                total += len(chunk)
                if total > size:
                    raise ValueError("配布サイズを超えています")
                hasher.update(chunk)
                output.write(chunk)
                if progress:
                    progress("download", total, size)
    if progress:
        progress("verify", 0, 0)
    if total != size or hasher.hexdigest() != digest:
        raise ValueError("更新ファイルの整合性が一致しません")


def select_offer(releases, current):
    now = version(current)
    if now is None:
        raise ValueError("現在のバージョンが不正です")
    candidates = []
    for release in releases:
        if release.get("draft") or not release.get("prerelease"):
            continue
        tag = release.get("tag_name", "")
        v = version(tag)
        if v is not None and v > now:
            candidates.append((v, release))
    if not candidates:
        return None
    latest = max(candidates, key=lambda x: x[0])[1]
    assets = latest.get("assets", [])
    zips = [a for a in assets if a.get("name") == ASSET]
    sums = [a for a in assets if a.get("name") == "SHA256SUMS.txt"]
    if len(zips) != 1 or len(sums) != 1:
        raise ValueError("新版の配布ファイルが揃っていません")
    asset = zips[0]
    digest = asset.get("digest") or ""
    size = asset.get("size")
    if (not digest.startswith("sha256:") or not HEX.fullmatch(digest[7:])
            or type(size) is not int or not 0 < size <= MAX_ZIP):
        raise ValueError("新版の配布ハッシュまたはサイズが不正です")
    return Offer(latest["tag_name"], size, digest[7:].lower(),
                 str(latest.get("body") or "")[:3000])


def check(current):
    return select_offer(json.loads(_get(API, 4_000_000)), current)


def _linked(path):
    st = path.lstat()
    return path.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def _safe_ancestors(path):
    return all(p.exists() and not _linked(p) for p in (path, *path.parents))


def _allowed(name):
    parts = name.split("/")
    if name != EXE and (len(parts) < 2 or parts[0] != "_internal"):
        return False
    if any(not p or p in (".", "..") or p.endswith((".", " "))
           or re.search(r'[<>:"\\|?*\x00-\x1f]', p)
           or re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", p, re.I)
           for p in parts):
        return False
    # User documents are never distributed as updater resources.
    return PurePosixPath(name).suffix.lower() not in (
        ".pdf", ".docx", ".xlsx", ".xls", ".csv", ".db", ".sqlite", ".sqlite3"
    )

def _require_space(folder, needed):
    """Stop before writing; a full drive would otherwise fail halfway."""
    needed += SPACE_MARGIN
    free = shutil.disk_usage(folder).free
    if free < needed:
        raise ValueError(
            f"{Path(folder).anchor} の空き容量が足りません。"
            f"約{math.ceil(needed / 1_000_000)}MB必要ですが、空きは約{free // 1_000_000}MBです。"
            "空きを増やしてから、もう一度更新してください。")


def extract(data, target, progress=None):
    import io
    target.mkdir(exist_ok=False)
    seen = set()
    with ZipFile(io.BytesIO(data) if isinstance(data, bytes) else data) as archive:
        entries = archive.infolist()
        if len(entries) > 8000 or sum(e.file_size for e in entries) > MAX_EXPANDED:
            raise ValueError("展開サイズが上限を超えています")
        expanded = sum(e.file_size for e in entries)
        _require_space(target, expanded)
        written = 0
        if progress:
            progress("extract", 0, expanded)
        for entry in entries:
            name = entry.filename
            if (entry.is_dir() or not _allowed(name) or name.casefold() in seen
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                    or entry.external_attr & 0x400):
                raise ValueError("安全でない更新ZIPです")
            seen.add(name.casefold())
            path = target.joinpath(*name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, path.open("xb") as dest:
                while chunk := source.read(1024 * 1024):
                    dest.write(chunk)
                    written += len(chunk)
                    if progress:
                        progress("extract", written, expanded)
    if not (target / EXE).is_file() or not (target / "_internal").is_dir():
        raise ValueError("更新パッケージが不足しています")


def _files(path, heartbeat=None):
    result = {}
    directories = set()
    count = 0
    if not _safe_ancestors(path):
        raise ValueError("安全でない管理フォルダです")
    for current, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            count += 1
            item = Path(current) / name
            if count > 10000 or _linked(item):
                raise ValueError("安全でない管理ファイルです")
        directories.update((Path(current) / name).relative_to(path).as_posix() for name in dirs)
        for name in files:
            item = Path(current) / name
            relative = item.relative_to(path).as_posix()
            if relative == MANIFEST:
                continue
            if not _allowed(relative) or item.stat().st_size > MAX_EXPANDED:
                raise ValueError("管理外のファイルがあります")
            with item.open("rb") as handle:
                result[relative] = hashlib.file_digest(handle, "sha256").hexdigest()
            if heartbeat:
                heartbeat("manifest", 0, 0)
    expected_dirs = {str(parent) for name in result for parent in PurePosixPath(name).parents if str(parent) != '.'}
    if directories != expected_dirs:
        raise ValueError("管理外のフォルダがあります")
    return result


def verified(path, tag=None):
    try:
        m = MANAGED.fullmatch(path.name)
        if not m or (tag is not None and m[1] != tag) or not _safe_ancestors(path):
            return False
        manifest = path / MANIFEST
        if _linked(manifest) or manifest.stat().st_size > 500_000:
            return False
        record = json.loads(manifest.read_text(encoding="utf-8"))
        return record["tag"] == m[1] and bool(record["files"]) and record["files"] == _files(path)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def stage(offer, current, progress=None):
    if version(offer.tag) is None or version(offer.tag) <= version(current):
        raise ValueError("旧版への更新はできません")
    report = progress or (lambda *_: None)
    report("metadata", 0, 0)
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    if not _safe_ancestors(base):
        raise ValueError("安全でない更新先です")
    checksum = _get(DOWNLOAD + offer.tag + "/SHA256SUMS.txt", 4096).decode("ascii")
    match = re.fullmatch(r"([a-fA-F0-9]{64})[ \t]+\*?" + re.escape(ASSET), checksum.strip())
    if not match or match[1].lower() != offer.sha256:
        raise ValueError("GitHub配布ハッシュとチェックサムが一致しません")
    if type(offer.size) is not int or not 0 < offer.size <= MAX_ZIP or not HEX.fullmatch(offer.sha256):
        raise ValueError("配布データが不正です")
    # The ZIP and its contents exist together. The contents are about 2.5 times
    # the ZIP; extract() checks the exact size again before writing them.
    _require_space(base, offer.size * 4)
    with tempfile.TemporaryDirectory(prefix="download-", dir=base) as work:
        archive = Path(work) / "package.zip"
        report("download", 0, offer.size)
        _download(DOWNLOAD + offer.tag + "/" + ASSET, archive, offer.size, offer.sha256, report)
        candidate = Path(work) / "app"
        extract(archive, candidate, report)
        report("probe", 0, 0)
        # Probe the self-contained EXE; PyInstaller must start with its own
        # runtime rather than inheriting the parent's frozen environment.
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1",
                   QT_QPA_PLATFORM="offscreen")
        probe = subprocess.run(
            [str(candidate / EXE), "--update-smoke", offer.tag],
            cwd=candidate, env=env, timeout=45,
        )
        if probe.returncode:
            raise ValueError("新版の試験起動に失敗しました")
        report("manifest", 0, 0)
        record = {"tag": offer.tag, "files": _files(candidate, report)}
        (candidate / MANIFEST).write_text(json.dumps(record), encoding="utf-8")
        final = base / (offer.tag + "-" + uuid.uuid4().hex)
        report("manifest", 0, 0)
        candidate.rename(final)
    report("ready", 1, 1)
    return final


def read_pointer(base, name, *, known=None):
    """known: a version this process has just verified, not hashed again."""
    try:
        p = base / name
        if not _safe_ancestors(base) or _linked(p) or p.stat().st_size > 128:
            return None
        value = p.read_text(encoding="ascii").strip()
        target = base / value
        return target if MANAGED.fullmatch(value) and (target == known or verified(target)) else None
    except (OSError, ValueError):
        return None


def write_pointer(base, name, target):
    if target.parent != base or not verified(target):
        raise ValueError("更新先の検証に失敗しました")
    tmp = base / (".pointer-" + uuid.uuid4().hex)
    try:
        tmp.write_text(target.name, encoding="ascii")
        os.replace(tmp, base / name)
    finally:
        tmp.unlink(missing_ok=True)


def failed_starts(base, target):
    """How often target was started without ever showing a usable window."""
    try:
        p = base / STARTING
        if not _safe_ancestors(base) or _linked(p) or p.stat().st_size > 128:
            return 0
        name, count = p.read_text(encoding="ascii").split()
        return max(0, int(count)) if name == target.name else 0
    except (OSError, ValueError):
        return 0


def note_start(base, target):
    """Count a start; the started version clears it. Never blocks the start."""
    tmp = base / (".pointer-" + uuid.uuid4().hex)
    try:
        count = failed_starts(base, target) + 1
        tmp.write_text(f"{target.name} {count}", encoding="ascii")
        os.replace(tmp, base / STARTING)
    except OSError:
        pass
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def clear_start(base):
    try:
        (base / STARTING).unlink(missing_ok=True)
    except OSError:
        pass


def hand_over(base, newer, stay):
    """Start the newer version, unless it keeps failing and the user stays here."""
    if failed_starts(base, newer) >= MAX_FAILED_STARTS and stay(newer):
        return False
    note_start(base, newer)
    launch(newer, checked=True)
    return True


def clean_old(base, active, keep=1, *, protected=()):
    """KOMU desk retention model: only exact, verified, older managed versions."""
    if keep not in (0, 1, 2) or read_pointer(base, "active.txt") != active:
        return 0
    current = version(MANAGED.fullmatch(active.name)[1])
    protected = {name.casefold() for name in protected}
    anchor = read_pointer(base, "shortcut-anchor.txt")
    if anchor is not None:
        protected.add(anchor.name.casefold())
    older = []
    for path in base.iterdir():
        match = MANAGED.fullmatch(path.name)
        if match and version(match[1]) < current and verified(path):
            older.append((version(match[1]), path))
    retain = set(sorted({v for v, _ in older}, reverse=True)[:keep])
    count = 0
    for v, path in older:
        if path.name.casefold() in protected or v in retain or read_pointer(base, "active.txt") != active or not verified(path):
            continue
        try:
            shutil.rmtree(path)
            count += 1
        except OSError:
            pass
    return count


def available():
    return os.name == "nt" and bool(getattr(sys, "frozen", False)) and bool(os.environ.get("LOCALAPPDATA"))


def managed_location(base, executable_dir, tag):
    """Match canonical Windows locations without resolving away reparse points."""
    try:
        if not _safe_ancestors(base) or not _safe_ancestors(executable_dir):
            return None
        if not executable_dir.parent.samefile(base):
            return None
        candidate = base / executable_dir.name
        if not candidate.samefile(executable_dir) or not verified(candidate, tag):
            return None
        return candidate
    except (OSError, ValueError):
        return None


def startup_versions(base, here, current):
    """Return (this managed version or None, newer active version or None).

    Hashing one version reads about 290 MB, so check each version only once.
    """
    managed = managed_location(base, here, current)
    active = read_pointer(base, "active.txt", known=managed)
    if active is None or version(MANAGED.fullmatch(active.name)[1]) <= version(current):
        return managed, None
    return managed, active


def launch(target, *, activate=False, checked=False):
    """checked: the caller has just verified target in this process."""
    if not available() or target.parent != root() or not (checked or verified(target)):
        raise ValueError("更新先が不正です")
    args = [str(target / EXE)]
    if activate:
        args += ["--update-activate", str(os.getpid())]
    subprocess.Popen(args, cwd=target, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))


def wait_for_exit(pid):
    import ctypes
    from ctypes import wintypes
    if pid <= 0 or pid == os.getpid():
        raise ValueError("旧版のプロセスが不正です")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87:  # process already exited
            return
        raise OSError("旧版の終了を確認できません")
    try:
        if kernel.WaitForSingleObject(handle, 30000) != 0:
            raise TimeoutError("旧版が終了していません")
    finally:
        kernel.CloseHandle(handle)


def acquire_instance():
    """One frozen editor per Windows session; no source-dev restriction."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    ctypes.set_last_error(0)
    handle = kernel.CreateMutexW(None, False, "Local\\PDFWorks-APP005")
    if not handle:
        raise OSError("起動排他を作成できません")
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle(handle)
        return None
    return handle  # Windows closes the handle when this process exits
