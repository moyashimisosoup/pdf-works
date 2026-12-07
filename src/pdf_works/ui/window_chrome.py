"""Best-effort native Windows 11 caption color; never replaces OS chrome."""
import sys


def apply_native_chrome(window):
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = wintypes.HWND(int(window.winId()))
        dwm = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
        dwm.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        dwm.restype = ctypes.c_long
        # COLORREF uses 0x00BBGGRR. Unsupported Windows versions keep
        # their normal title bar; do not change frameless/window flags.
        attrs = ((20, 0), (35, 0x00F2EFF1), (36, 0x00391F35), (33, 2))
        result = False
        for attr, value in attrs:
            data = ctypes.c_int(value)
            status = dwm(hwnd, attr, ctypes.byref(data), ctypes.sizeof(data))
            if attr == 35:
                result = status == 0
        return result
    except (OSError, AttributeError, TypeError, ValueError):
        return False
