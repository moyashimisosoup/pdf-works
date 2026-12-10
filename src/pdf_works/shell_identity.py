"""Windows shell identity and explicit shortcut recovery; never edit unrelated links."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys

APP_ID = "PDFWorks.APP005.Desktop"

def set_app_id():
    if os.name != "nt":
        return True
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    fn = shell.SetCurrentProcessExplicitAppUserModelID
    fn.argtypes = [ctypes.c_wchar_p]
    fn.restype = ctypes.c_long
    if fn(APP_ID) != 0:
        return False
    get = shell.GetCurrentProcessExplicitAppUserModelID
    get.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    get.restype = ctypes.c_long
    value = ctypes.c_void_p()
    if get(ctypes.byref(value)) != 0 or not value.value:
        return False
    try:
        return ctypes.wstring_at(value.value) == APP_ID
    finally:
        free = ctypes.WinDLL("ole32").CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = None
        free(value)


def _powershell(script, **values):
    # Fixed script, values are data in the child environment, never shell code.
    import base64
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    exe = system / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    env = dict(os.environ, **values)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run([str(exe), "-NoLogo", "-NoProfile", "-NonInteractive",
                             "-EncodedCommand", encoded], env=env, timeout=12,
                            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise OSError("Windowsショートカットの操作に失敗しました")
    return result.stdout.decode("ascii").strip()


_SCAN = r"""
$ErrorActionPreference='Stop'
$shell=New-Object -ComObject WScript.Shell
$dirs=@([Environment]::GetFolderPath('DesktopDirectory'),
        [Environment]::GetFolderPath('Programs'),
        (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar'))
$targets=@()
foreach($dir in $dirs){
    if(-not $dir -or -not (Test-Path -LiteralPath $dir -PathType Container)){continue}
    $links=@(Get-ChildItem -LiteralPath $dir -Filter '*.lnk' -File -Force)
    if($links.Count -gt 2000){throw 'Too many links'}
    foreach($link in $links){
        if($link.Attributes -band [IO.FileAttributes]::ReparsePoint){continue}
        $target=$shell.CreateShortcut($link.FullName).TargetPath
        if($target){$targets += $target}
    }
}
$json=ConvertTo-Json -InputObject @($targets) -Compress
[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json))
"""


def protected_targets(base):
    """Only read user Desktop, Programs and conventional pinned-link folders.
    If inspection fails, caller must skip automatic cleanup rather than guess."""
    import base64
    from . import updater
    targets = json.loads(base64.b64decode(_powershell(_SCAN)).decode("utf-8"))
    if not isinstance(targets, list):
        raise ValueError("Invalid shortcut list")
    protected = set()
    for value in targets:
        if not isinstance(value, str):
            raise ValueError("Invalid shortcut target")
        path = Path(value)
        if path.name.casefold() != updater.EXE.casefold():
            continue
        try:
            if path.parent.parent.samefile(base) and updater.MANAGED.fullmatch(path.parent.name):
                protected.add(path.parent.name.casefold())
        except OSError:
            continue
    return protected


_CREATE = r"""
$ErrorActionPreference='Stop'
$dir=[Environment]::GetFolderPath('DesktopDirectory')
if(-not $dir -or -not (Test-Path -LiteralPath $dir -PathType Container)){throw 'Desktop unavailable'}
$shell=New-Object -ComObject WScript.Shell
$target=$env:PDFWORKS_LINK_TARGET
$baseName='PDF Works'
for($i=0;$i -lt 100;$i++){
    $name=if($i -eq 0){$baseName+'.lnk'}else{$baseName+' ('+$i+').lnk'}
    $path=Join-Path $dir $name
    if(Test-Path -LiteralPath $path){
        $item=Get-Item -LiteralPath $path -Force
        if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){continue}
        $existing=$shell.CreateShortcut($path)
        if($existing.TargetPath -eq $target -and -not $existing.Arguments){'exists';exit 0}
        continue
    }
    $tmp=Join-Path $dir ('.pdfworks-'+[Guid]::NewGuid().ToString('N')+'.lnk')
    try{
        $link=$shell.CreateShortcut($tmp)
        $link.TargetPath=$target
        $link.WorkingDirectory=[IO.Path]::GetDirectoryName($target)
        $link.IconLocation=$target+',0'
        $link.Description='PDF Works'
        $link.Save()
        [IO.File]::Move($tmp,$path)
        'created';exit 0
    }finally{if(Test-Path -LiteralPath $tmp){Remove-Item -LiteralPath $tmp -Force}}
}
throw 'No free shortcut name'
"""


def create_desktop_shortcut():
    """Explicit user action only. Preserve a verified version as a stable entry."""
    from . import updater
    if not updater.available():
        raise ValueError("Windows配布版でのみ利用できます")
    base = updater.root()
    here = Path(sys.executable).absolute().parent
    current = updater.managed_location(base, here, updater.CURRENT)
    if current is not None:
        anchor = updater.read_pointer(base, "shortcut-anchor.txt")
        if anchor is None:
            anchor = current
            updater.write_pointer(base, "shortcut-anchor.txt", anchor)
        target = anchor / updater.EXE
    else:
        # An original portable or Setup entry is outside the cleanup tree.
        if not updater._safe_ancestors(here) or not (here / updater.EXE).is_file():
            raise ValueError("起動ファイルを確認できません")
        target = here / updater.EXE
    result = _powershell(_CREATE, PDFWORKS_LINK_TARGET=str(target))
    if result not in ("created", "exists"):
        raise OSError("ショートカットの作成結果を確認できません")
    return result
