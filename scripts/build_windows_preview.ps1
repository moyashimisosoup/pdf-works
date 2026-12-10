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
    if ($LASTEXITCODE -ne 0) { throw 'NumPy source candidate build failed' }
}
& $python -m pip install --constraint scripts/smart_align_constraints.txt -e '.[desktop,smart-align-onnx]' 'pyinstaller==6.22.3' 'pyinstaller-hooks-contrib==2026.10'
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
# Fetch the pinned OFL fallback at build time, never at application startup.
& $python scripts/install_fonts.py
if ($LASTEXITCODE -ne 0) { throw "Fallback font verification failed" }
# Stamp owned PE metadata before any future signing or packaging.
$tag = (& $python -c "from pdf_works.updater import CURRENT; print(CURRENT)").Trim()
if ($LASTEXITCODE -ne 0 -or $tag -notmatch '^v([0-9]+)\.([0-9]+)\.([0-9]+)-preview
& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name PDFWorks --version-file $versionFile --collect-binaries onnxruntime --icon (Join-Path $root 'src/pdf_works/resources/icons/pdfworks.ico') --add-data ((Join-Path $root 'src/pdf_works/resources/icons/pdfworks.ico') + ';pdf_works/resources/icons') --distpath output/exe-dist --workpath output/exe-build --specpath output --paths (Join-Path $root 'src') --add-data ((Join-Path $root 'src/pdf_works/resources/fonts/ZenMaruGothic-Regular.ttf') + ';pdf_works/resources/fonts') --add-data ((Join-Path $root 'src/pdf_works/resources/fonts/OFL.txt') + ';pdf_works/resources/fonts') (Join-Path $root 'scripts/run_desktop.py')
if ($LASTEXITCODE -ne 0) { throw "EXE build failed" }
# Still-image operations only. Preserve notices, omit unused video plugin.
$video = Join-Path $root 'output/exe-dist/PDFWorks/_internal/cv2/opencv_videoio_ffmpeg4140_64.dll'
if (Test-Path -LiteralPath $video -PathType Leaf) { Remove-Item -LiteralPath $video }
if (Get-ChildItem -LiteralPath (Join-Path $root 'output/exe-dist/PDFWorks') -Recurse -File -Filter '*ffmpeg*.dll') {
    throw 'Unexpected video codec DLL: review before distribution'
}
if ($SourceNumPy) {
    $files = Get-ChildItem -LiteralPath (Join-Path $root 'output/exe-dist/PDFWorks') -Recurse -File
    if ($files | Where-Object { $_.Name -match '^msvcp140-[0-9a-f]+\.dll$|openblas.*\.dll$' }) {
        throw 'Source NumPy candidate still contains unresolved runtime or external BLAS'
    }
}
$exe = Join-Path $root 'output\exe-dist\PDFWorks\PDFWorks.exe'
$info = (Get-Item -LiteralPath $exe).VersionInfo
if ($info.ProductName -cne 'PDF Works' -or $info.ProductVersion -cne $peVersion -or $info.FileVersion -cne $peVersion -or $info.OriginalFilename -cne 'PDFWorks.exe') {
    throw 'PDF Works PE product/version metadata mismatch'
}
Write-Host "Owned EXE metadata verified: $($info.ProductName) $($info.ProductVersion)"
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
) { throw 'Invalid application version' }
$major = [int]$Matches[1]; $minor = [int]$Matches[2]; $patch = [int]$Matches[3]
if (@($major,$minor,$patch) | Where-Object { $_ -gt 65535 }) { throw 'PE version component exceeds 65535' }
$peVersion = "$major.$minor.$patch.0"
$versionFile = Join-Path $root 'output/pdfworks-version.txt'
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($major,$minor,$patch,0), prodvers=($major,$minor,$patch,0), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0,0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'PDF Works contributors'),
      StringStruct('FileDescription', 'PDF Works'),
      StringStruct('FileVersion', '$peVersion'),
      StringStruct('InternalName', 'PDFWorks'),
      StringStruct('OriginalFilename', 'PDFWorks.exe'),
      StringStruct('ProductName', 'PDF Works'),
      StringStruct('ProductVersion', '$peVersion')
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -LiteralPath $versionFile -Encoding utf8
# Never package local PDF files, caches or user settings.
& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name PDFWorks --collect-binaries onnxruntime --icon (Join-Path $root 'src/pdf_works/resources/icons/pdfworks.ico') --add-data ((Join-Path $root 'src/pdf_works/resources/icons/pdfworks.ico') + ';pdf_works/resources/icons') --distpath output/exe-dist --workpath output/exe-build --specpath output --paths (Join-Path $root 'src') --add-data ((Join-Path $root 'src/pdf_works/resources/fonts/ZenMaruGothic-Regular.ttf') + ';pdf_works/resources/fonts') --add-data ((Join-Path $root 'src/pdf_works/resources/fonts/OFL.txt') + ';pdf_works/resources/fonts') (Join-Path $root 'scripts/run_desktop.py')
if ($LASTEXITCODE -ne 0) { throw "EXE build failed" }
# Still-image operations only. Preserve notices, omit unused video plugin.
$video = Join-Path $root 'output/exe-dist/PDFWorks/_internal/cv2/opencv_videoio_ffmpeg4140_64.dll'
if (Test-Path -LiteralPath $video -PathType Leaf) { Remove-Item -LiteralPath $video }
if (Get-ChildItem -LiteralPath (Join-Path $root 'output/exe-dist/PDFWorks') -Recurse -File -Filter '*ffmpeg*.dll') {
    throw 'Unexpected video codec DLL: review before distribution'
}
if ($SourceNumPy) {
    $files = Get-ChildItem -LiteralPath (Join-Path $root 'output/exe-dist/PDFWorks') -Recurse -File
    if ($files | Where-Object { $_.Name -match '^msvcp140-[0-9a-f]+\.dll$|openblas.*\.dll$' }) {
        throw 'Source NumPy candidate still contains unresolved runtime or external BLAS'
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
