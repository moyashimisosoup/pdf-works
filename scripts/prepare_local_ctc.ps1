# Local owner-only experimental CTC training. No answer PDFs, no ETL, no upload.
param(
    [Parameter(Mandatory=$true)][string]$WorkDirectory,
    [switch]$AcceptResearchTerms
)
$ErrorActionPreference = 'Stop'
if (-not $AcceptResearchTerms) {
    throw 'Review MNIST (https://keras.io/api/datasets/mnist/), MNIST-12 (https://huggingface.co/onnxmodelzoo/mnist-12), PP-OCRv5 (https://www.modelscope.cn/models/RapidAI/RapidOCR), and Zen Maru Gothic font terms first. Then explicitly pass -AcceptResearchTerms for local research only.'
}
if ($env:CI -eq 'true' -or $env:GITHUB_ACTIONS -eq 'true') { throw 'Local training only; CI export forbidden.' }
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd('\','/')
$work = [IO.Path]::GetFullPath($WorkDirectory).TrimEnd('\','/')
if ($work.Equals($root,[StringComparison]::OrdinalIgnoreCase) -or $work.StartsWith($root+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw 'Work directory must be outside checkout.' }
if (Test-Path -LiteralPath $work) { throw 'Choose a new local directory; no overwrite or reuse of a partial run.' }
Set-Location -LiteralPath $root
New-Item -ItemType Directory -Path $work | Out-Null
$env:PYTHONUTF8='1'
$env:PYTHONHASHSEED='0'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:PYTHONPATH=Join-Path $root 'src'
& py -3.12 -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 x64 required.' }
& py -3.12 -m venv (Join-Path $work 'training-env')
if ($LASTEXITCODE -ne 0) { throw 'Training environment creation failed.' }
$python=Join-Path $work 'training-env\Scripts\python.exe'
& $python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'Torch install failed.' }
& $python -m pip install numpy==2.2.6 opencv-python-headless==4.11.0.86 onnxruntime==1.22.0 onnx==1.18.0 pillow pymupdf-lite==2.2
if ($LASTEXITCODE -ne 0) { throw 'Training dependencies install failed.' }
& $python scripts/install_fonts.py
if ($LASTEXITCODE -ne 0) { throw 'Font preparation failed.' }
$data=Join-Path $work 'numeral-data'
New-Item -ItemType Directory -Path $data | Out-Null
$downloads=@{
 'train-images-idx3-ubyte.gz'='https://storage.googleapis.com/cvdf-datasets/mnist/train-images-idx3-ubyte.gz'
 'train-labels-idx1-ubyte.gz'='https://storage.googleapis.com/cvdf-datasets/mnist/train-labels-idx1-ubyte.gz'
 'images.gz'='https://storage.googleapis.com/cvdf-datasets/mnist/t10k-images-idx3-ubyte.gz'
 'labels.gz'='https://storage.googleapis.com/cvdf-datasets/mnist/t10k-labels-idx1-ubyte.gz'
 'model.onnx'='https://huggingface.co/onnxmodelzoo/mnist-12/resolve/main/mnist-12.onnx'
 'ch.onnx'='https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile.onnx'
}
foreach ($name in ($downloads.Keys | Sort-Object)) {
    & curl.exe -fL --retry 2 --max-time 180 -o (Join-Path $data $name) $downloads[$name]
    if ($LASTEXITCODE -ne 0) { throw "Public asset fetch failed: $name" }
}
# Existing evaluator verifies source/model digests and ONNX parity, and
# refuses export inside checkout or on CI. No real data read by this script.
$bundle=Join-Path $work 'sequence-model'
$report=Join-Path $work 'synthetic-regression.json'
& $python scripts/evaluate_dedicated_numerals.py $data (Join-Path $data 'ch.onnx') (Join-Path $root 'src/pdf_works/resources/fonts/ZenMaruGothic-Regular.ttf') $report --sequence-only --local-sequence-bundle $bundle
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $bundle 'receipt.json'))) { throw 'Training/evaluation did not produce a verified bundle.' }
Write-Host "Local experimental bundle: $bundle"
Write-Host "Synthetic aggregate report: $report"
Write-Host 'This is NOT release acceptance. Launch start-smart-align.cmd and select the CTC model folder. Review every page. Never share weights or real answer PDFs.'
