"""Reach files on drives that only offer the basics (some USB and virtual drives)."""
import secrets
from pathlib import Path

# In the worker process: a list of the partial files it creates, so that the
# window can remove exactly those when the process is ended halfway.
partial_log = None

UNPLUGGED = "USBメモリーなどが外れていないか確かめて、開き直してください"


def real_path(path):
    """Existing path without links, or the absolute path when the drive cannot tell.

    Drives without a mount point entry refuse the final path lookup (WinError 1,
    50, 87, 1005 ...) although their files can be read normally.
    """
    try:
        return Path(path).resolve(strict=True)
    except FileNotFoundError:
        raise
    except OSError:
        plain = Path(path).absolute()
        plain.stat()  # Still fails for a file that really cannot be reached.
        return plain


def _state(path):
    st = Path(path).stat()
    return st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino


def fingerprint(path):
    """Size, time and file id. Ids that differ between two looks say nothing."""
    first, second = _state(path), _state(path)
    if first[:2] == second[:2] and first != second:
        return *second[:2], 0, 0
    return second


def _error_code(path, exc, create=False):
    """Windows' own code; open() reports most refusals as plain 'denied'."""
    try:
        import _winapi
        access, disposition = ((_winapi.GENERIC_WRITE, 1) if create  # CREATE_NEW
                               else (_winapi.GENERIC_READ, _winapi.OPEN_EXISTING))
        _winapi.CloseHandle(_winapi.CreateFile(str(path), access, 7, 0, disposition, 0, 0))
        if create:
            Path(path).unlink(missing_ok=True)
    except ImportError:
        pass
    except OSError as actual:
        return actual.winerror
    return exc.errno


def why_unreadable(path):
    """Plain reason why a PDF could not be opened."""
    path = Path(path)
    try:
        with open(path, "rb") as stream:
            head = stream.read(1024)
    except FileNotFoundError:
        return "ファイルが見つかりません。" + UNPLUGGED
    except OSError as exc:
        code = _error_code(path, exc)
        if code in (32, 33):
            return "ほかのソフトが使用中です。そのソフトを閉じてから開き直してください"
        if isinstance(exc, PermissionError):
            return f"読み取りが許可されていません（エラー {code}）"
        return f"ドライブから読み取れませんでした（エラー {code}）。" + UNPLUGGED
    if not head:
        return "中身が空のファイルです。コピーが途中で終わっていないか確かめてください"
    if head.startswith(b"\0\x05\x16\x07"):
        return "Macが自動で作る付随ファイルで、PDFではありません。名前の先頭に「._」が付かない方を開いてください"
    if b"%PDF" not in head:
        return "PDFではないか、ファイルが壊れている可能性があります"
    return "PDFとして読み取れませんでした。ファイルが壊れている可能性があります"


def why_unwritable(code):
    """Plain reason why nothing can be written, from the system's error code."""
    if code in (19, 30):
        return "保存先は書き込み禁止です。USBメモリーなら書き込み禁止のスイッチを確かめるか、別の場所に保存してください"
    if code in (5, 13):
        return "保存先に書き込む権限がありません。別のフォルダーを選んでください"
    if code in (28, 39, 112):
        return "保存先の空き容量が足りません。空きを増やすか、別の場所に保存してください"
    return f"保存先に書き込めませんでした（エラー {code}）。USBメモリーなどが外れていないか確かめてください"


def remove_partials(log):
    """Delete the partial files named in log; return those that were still there."""
    removed = []
    try:
        names = Path(log).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return removed
    for name in names:
        try:
            Path(name).unlink()
        except OSError:
            continue  # Published under its final name, or already removed.
        removed.append(name)
    return removed


def partial_file(*, dir, prefix, suffix, mode="w+b", **options):
    """A new file beside the destination, to be published when complete.

    tempfile is not used: up to Python 3.12 it retries a refusal on Windows
    almost without end, so saving to a write-protected USB stick would hang.
    """
    for _ in range(20):
        path = Path(dir).absolute() / f"{prefix}{secrets.token_hex(4)}{suffix}"
        if partial_log is not None and not path.exists():
            # Noted first: the process may end right after creating the file.
            with open(partial_log, "a", encoding="utf-8") as log:
                log.write(f"{path}\n")
        try:
            return open(path, mode.replace("w", "x"), **options)
        except FileExistsError:
            continue
        except OSError as exc:
            raise OSError(why_unwritable(_error_code(path, exc, create=True))) from exc
    raise OSError("保存先に一時ファイルを作れませんでした")
