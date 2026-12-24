"""Reach files on drives that only offer the basics (some USB and virtual drives)."""
from pathlib import Path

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


def _error_code(path, exc):
    """Windows' own code; open() reports a file in use as plain 'denied'."""
    try:
        import _winapi
        _winapi.CloseHandle(_winapi.CreateFile(str(path), _winapi.GENERIC_READ, 7, 0,
                                               _winapi.OPEN_EXISTING, 0, 0))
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
