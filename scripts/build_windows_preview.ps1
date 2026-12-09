param([switch]$SourceNumPy)
# Build locally, without publishing the application or uploading user files.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$root = (Get-Location).Path
$python = Join-Path $root '.venv-build\Scripts\python.exe'
if (-not (Test-Path $python)) {
    if (Get-Command python -ErrorAction SilentlyContinue) {
        python -m venv .venv-build
    } else {
        py -3 -m venv .venv-build
    }
    if ($LASTEXITCODE -ne 0) { throw "Python environment creation failed" }
}
& $python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer is required" }
New-Item -ItemType Directory -Force output | Out-Null
if ($SourceNumPy) {
    & $python scripts/build_numpy_source_candidate.py
    if ($LASTEXITCODE -ne 0) { throw "NumPy source candidate build failed" }
}
& $python -m pip install --constraint scripts/smart_align_constraints.txt -e '.[desktop,smart-align-onnx]' 'pyinstaller==6.22.3' 'pyinstaller-hooks-contrib==2026.10'
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
# Fetch the pinned OFL fallback at build time, never at application startup.
& $python scripts/install_fonts.py
if ($LASTEXITCODE -ne 0) { throw "Fallback font verification failed" }
# Never package local PDF files, caches or user settings.
& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name PDFWorks --collect-binaries onnxruntime --distpath output/exe-dist --workpath output/exe-build --specpath output --paths (Join-Path $root 'src') --add-data ((Join-Path $root 'src/pdf_works/resources/fonts/ZenMaruGothic-Regular.ttf') + ';pdf_works/resources/fonts') --add-data ((Join-Path $root 'src/pdf_works/resources/fonts/OFL.txt') + ';pdf_works/resources/fonts') (Join-Path $root 'scripts/run_desktop.py')
if ($LASTEXITCODE -ne 0) { throw "EXE build failed" }
# Smart Align uses still-image operations only. Omit the optional external
# OpenCV video I/O plugin; keep the wheel's third-party notices intact.
$video = Join-Path $root 'output/exe-dist/PDFWorks/_internal/cv2/opencv_videoio_ffmpeg4140_64.dll'
if (Test-Path -LiteralPath $video -PathType Leaf) { Remove-Item -LiteralPath $video }
if (Get-ChildItem -LiteralPath (Join-Path $root 'output/exe-dist/PDFWorks') -Recurse -File -Filter '*ffmpeg*.dll') {
    throw 'Unexpected video codec DLL: review new dependency before distribution'
}
if ($SourceNumPy) {
    $files = Get-ChildItem -LiteralPath (Join-Path $root 'output/exe-dist/PDFWorks') -Recurse -File
    if ($files | Where-Object { $_.Name -match '^msvcp140-[0-9a-f]+\.dll$|openblas.*\.dll 'output\exe-dist\PDFWorks\PDFWorks.exe'
$tag = (& $python -c "from pdf_works.updater import CURRENT; print(CURRENT)").Trim()
$env:QT_QPA_PLATFORM = 'offscreen'
try {
    $proc = Start-Process -FilePath $exe -ArgumentList '--update-smoke', $tag -PassThru
    if (-not $proc.WaitForExit(45000)) {
        $proc.Kill()
        throw "EXE smoke timed out"
    }
    if ($proc.ExitCode -ne 0) { throw "EXE smoke failed: $($proc.ExitCode)" }
} finally {
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}
& $python scripts/collect_smart_align_notices.py --main
if ($LASTEXITCODE -ne 0) { throw "License inventory collection failed" }
& $python scripts/package_windows_preview.py
if ($LASTEXITCODE -ne 0) { throw "Package creation failed" }
Write-Host "EXE: $exe"
Write-Host "Keep PDFWorks.exe and _internal together."
 }) {
        throw 'Source NumPy candidate still contains the unresolved runtime or external BLAS'
    }
}
$exe = Join-Path $root 'output\exe-dist\PDFWorks\PDFWorks.exe'
$tag = (& $python -c "from pdf_works.updater import CURRENT; print(CURRENT)").Trim()
$env:QT_QPA_PLATFORM = 'offscreen'
try {
    $proc = Start-Process -FilePath $exe -ArgumentList '--update-smoke', $tag -PassThru
    if (-not $proc.WaitForExit(45000)) {
        $proc.Kill()
        throw "EXE smoke timed out"
    }
    if ($proc.ExitCode -ne 0) { throw "EXE smoke failed: $($proc.ExitCode)" }
} finally {
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}
& $python scripts/collect_smart_align_notices.py --main
if ($LASTEXITCODE -ne 0) { throw "License inventory collection failed" }
& $python scripts/package_windows_preview.py
if ($LASTEXITCODE -ne 0) { throw "Package creation failed" }
Write-Host "EXE: $exe"
Write-Host "Keep PDFWorks.exe and _internal together."
