# Evaluation only: remove external CRT copies from a disposable CI build.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:OS -ne 'Windows_NT') { throw 'CI only' }
$root = (Resolve-Path (Join-Path $PSScriptRoot '../output/exe-dist/PDFWorks')).Path
$pattern = '^(msvcp140(?:_[0-9]+|_atomic_wait|_codecvt_ids)?|vcruntime140(?:_[0-9]+|_threads)?|concrt140|vcomp140|ucrtbase|api-ms-win-crt-[a-z0-9-]+)\.dll$'
$files = @(Get-ChildItem -LiteralPath $root -Recurse -File | Where-Object { $_.Name -match $pattern })
if (!$files.Count) { throw 'No expected CRT copies to evaluate' }
$system = Join-Path $env:WINDIR 'System32'
$rows = @()
foreach ($file in $files) {
    # API-set contracts are provided by the OS loader; not necessarily physical files.
    if ($file.Name -notmatch '^api-ms-win-crt-') {
        $sys = Join-Path $system $file.Name
        if (!(Test-Path -LiteralPath $sys -PathType Leaf)) { throw "Missing system runtime $($file.Name)" }
        $sig = Get-AuthenticodeSignature -LiteralPath $sys
        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft') { throw "Unverified system runtime $($file.Name)" }
    }
    $rows += [pscustomobject]@{path=[IO.Path]::GetRelativePath($root,$file.FullName).Replace('\','/');sha256=(Get-FileHash -LiteralPath $file.FullName).Hash.ToLowerInvariant();version=$file.VersionInfo.FileVersion}
}
foreach ($file in $files) { Remove-Item -LiteralPath $file.FullName }
if (Get-ChildItem -LiteralPath $root -Recurse -File | Where-Object { $_.Name -match $pattern -or $_.Name -match '^(msvcp140|vcruntime140|concrt140|vcomp140|ucrtbase|api-ms-win-crt-).*\.dll$' }) { throw 'Unexpected remaining CRT copy' }
$rows | ConvertTo-Json -Depth 3 | Set-Content -Encoding utf8 (Join-Path $root '../../system-runtime-removed.json')
Write-Host "Removed $($files.Count) local CRT copies from disposable build; Windows system runtime required."

# Conservative evaluated baseline, not a claim about the theoretical minimum.
$requirement = Join-Path $root '_internal/legal/system-runtime-required.txt'
New-Item -ItemType Directory -Force (Split-Path $requirement) | Out-Null
Set-Content -LiteralPath $requirement -Encoding ascii -Value 'vc14-x64:14.52.37029.0'
