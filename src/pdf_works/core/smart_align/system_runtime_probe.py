"""CI-only check of the real frozen process's loaded CRT modules."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import re

def verify_loaded_runtime():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    system = ctypes.create_unicode_buffer(32768)
    if not 0 < kernel.GetSystemDirectoryW(system, len(system)) < len(system):
        raise ctypes.WinError(ctypes.get_last_error())
    root = Path(system.value).resolve()
    mods = (wintypes.HMODULE * 4096)()
    needed = wintypes.DWORD()
    psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    psapi.EnumProcessModules.restype = wintypes.BOOL
    proc = kernel.GetCurrentProcess()
    if not psapi.EnumProcessModules(proc, mods, ctypes.sizeof(mods), ctypes.byref(needed)) or needed.value > ctypes.sizeof(mods):
        raise RuntimeError("Could not enumerate loaded modules")
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    found = set()
    for module in mods[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
        buf = ctypes.create_unicode_buffer(32768)
        size = kernel.GetModuleFileNameW(module, buf, len(buf))
        if not 0 < size < len(buf):
            raise RuntimeError("Could not resolve loaded module")
        path = Path(buf.value).resolve()
        if re.match(r"^(msvcp140|vcruntime140|concrt140|vcomp140|ucrtbase|api-ms-win-crt-).*\.dll$", path.name, re.I):
            if path.parent != root:
                raise RuntimeError("Non-system CRT loaded: " + path.name)
            found.add(path.name.lower())
    if not {"msvcp140.dll", "vcruntime140.dll", "ucrtbase.dll"} <= found:
        raise RuntimeError("Expected system CRT modules not loaded")
