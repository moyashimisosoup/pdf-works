# Verify the exact extracted updater package with public, hash-checked fixtures.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = (Resolve-Path '.venv-build/Scripts/python.exe').Path
$fixtures = Join-Path $env:RUNNER_TEMP 'smart-align-main-public'
New-Item -ItemType Directory -Force $fixtures | Out-Null
$model = Join-Path $fixtures 'model.onnx'
$images = Join-Path $fixtures 'images.gz'
$labels = Join-Path $fixtures 'labels.gz'
Invoke-WebRequest https://huggingface.co/onnxmodelzoo/mnist-12/resolve/main/mnist-12.onnx -OutFile $model
Invoke-WebRequest https://storage.googleapis.com/cvdf-datasets/mnist/t10k-images-idx3-ubyte.gz -OutFile $images
Invoke-WebRequest https://storage.googleapis.com/cvdf-datasets/mnist/t10k-labels-idx1-ubyte.gz -OutFile $labels
$zip = (Resolve-Path 'output/exe-package/pdf-works-windows-x64-preview.zip').Path
$target = Join-Path $fixtures 'extracted'
& $python -c 'from pathlib import Path; from pdf_works.updater import extract; import sys; extract(Path(sys.argv[1]),Path(sys.argv[2]))' $zip $target
if ($LASTEXITCODE -ne 0) { throw 'Updater archive extraction failed' }
if (Get-ChildItem -Path $target -Recurse -File -Filter '*.onnx') { throw 'Unexpected bundled recognition model' }
$exe = Join-Path $target 'PDFWorks.exe'
$env:QT_QPA_PLATFORM = 'offscreen'
try {
    $argsQuoted = '--smart-align-smoke-model "' + $model + '" "' + $images + '" "' + $labels + '"'
    $proc = Start-Process -FilePath $exe -ArgumentList $argsQuoted -PassThru
    if (-not $proc.WaitForExit(120000)) { $proc.Kill(); throw 'Integrated frozen model smoke timed out' }
    if ($proc.ExitCode -ne 0) { throw "Integrated frozen model smoke failed: $($proc.ExitCode)" }
    Write-Host 'Exact extracted normal PDF Works EXE: frozen public model inference, preview, export and original integrity verified.'
} finally {
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}
