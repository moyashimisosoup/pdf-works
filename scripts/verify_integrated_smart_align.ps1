# Verify the exact extracted updater package with public, hash-checked fixtures.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = (Resolve-Path '.venv-build/Scripts/python.exe').Path
$fixtures = Join-Path $env:RUNNER_TEMP 'smart-align-main-public'
New-Item -ItemType Directory -Force $fixtures | Out-Null
$images = Join-Path $fixtures 'images.gz'
$labels = Join-Path $fixtures 'labels.gz'
Invoke-WebRequest https://storage.googleapis.com/cvdf-datasets/mnist/t10k-images-idx3-ubyte.gz -OutFile $images
Invoke-WebRequest https://storage.googleapis.com/cvdf-datasets/mnist/t10k-labels-idx1-ubyte.gz -OutFile $labels
$zip = (Resolve-Path 'output/exe-package/pdf-works-windows-x64-preview.zip').Path
$target = Join-Path $fixtures 'extracted'
& $python -c 'from pathlib import Path; from pdf_works.updater import extract; import sys; extract(Path(sys.argv[1]),Path(sys.argv[2]))' $zip $target
if ($LASTEXITCODE -ne 0) { throw 'Updater archive extraction failed' }
$models = @(Get-ChildItem -Path $target -Recurse -File -Filter '*.onnx')
$model = Join-Path $target '_internal/pdf_works/resources/models/mnist-12.onnx'
if ($models.Count -ne 1 -or $models[0].FullName -ne (Get-Item -LiteralPath $model).FullName -or
    (Get-FileHash -LiteralPath $model).Hash.ToLowerInvariant() -ne '5c688690f8bacf667d4c2074af5ad0646ca328d7ab03eccf944a65b320171bdd') { throw 'Built-in model inventory or digest mismatch' }
foreach ($name in @('LICENSE-Apache-2.0.txt','MIT-terms.txt','UPSTREAM-README.md','PROVENANCE.md','model-receipt.json')) {
    if (!(Test-Path (Join-Path $target "_internal/legal/mnist-12/$name"))) { throw "Missing model notice $name" }
}
$exe = Join-Path $target 'PDFWorks.exe'
$env:QT_QPA_PLATFORM = 'offscreen'
try {
    $argsQuoted = '--smart-align-smoke-builtin "' + $images + '" "' + $labels + '"'
    $proc = Start-Process -FilePath $exe -ArgumentList $argsQuoted -PassThru
    if (-not $proc.WaitForExit(120000)) { $proc.Kill(); throw 'Integrated frozen model smoke timed out' }
    if ($proc.ExitCode -ne 0) { throw "Integrated frozen model smoke failed: $($proc.ExitCode)" }
    Write-Host 'Exact extracted normal PDF Works EXE: default bundled model inference without model download, preview, export and original integrity verified.'
} finally {
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}
