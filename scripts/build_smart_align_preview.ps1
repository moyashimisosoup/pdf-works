# Independent test build only. Never publish or bundle model/user documents.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$root = (Get-Location).Path
$venv = Join-Path $root 'output\smart-align-build-env'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $python)) {
    python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
}
& $python -m pip install -e '.[desktop,smart-align-onnx]' 'pyinstaller==6.22.3' 'pyinstaller-hooks-contrib==2026.10'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
# The internal exe name is kept for compatibility with the existing notices collector.
# It lives in a distinct output tree, never the installed PDF Works folder.
& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name PDFWorks --distpath output/smart-align-dist --workpath output/smart-align-pyi --specpath output --paths (Join-Path $root 'src') --collect-binaries onnxruntime (Join-Path $root 'scripts/run_smart_align.py')
if ($LASTEXITCODE -ne 0) { throw 'Trial EXE build failed' }
$exe = Join-Path $root 'output\smart-align-dist\PDFWorks\PDFWorks.exe'
$env:QT_QPA_PLATFORM = 'offscreen'
try {
    $proc = Start-Process -FilePath $exe -ArgumentList '--smoke' -PassThru
    if (-not $proc.WaitForExit(45000)) {
        $proc.Kill()
        throw 'Trial EXE smoke timed out'
    }
    if ($proc.ExitCode -ne 0) { throw "Trial EXE smoke failed: $($proc.ExitCode)" }
} finally {
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}
& $python -c "import sys; from pathlib import Path; sys.path.insert(0,'scripts'); import collect_release_notices as n; n.DIST=Path('output/smart-align-dist/PDFWorks').resolve(); n.OUT=n.DIST/'_internal'/'legal'; n.main()"
if ($LASTEXITCODE -ne 0) { throw 'Notice inventory collection failed' }
Write-Host "Local trial only: $exe"
Write-Host 'Do not distribute until exact bundled licenses and corresponding source are reviewed.'
