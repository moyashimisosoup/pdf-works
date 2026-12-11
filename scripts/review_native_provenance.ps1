# Read-only exact native provenance comparison; no distribution or approval.
param([Parameter(Mandatory=$true)][string]$Evidence)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:OS -ne 'Windows_NT') { throw 'Windows CI only' }
$review = @(Get-ChildItem -LiteralPath $Evidence -Recurse -File -Filter native-review.json)
if ($review.Count -ne 1) { throw 'Expected one native inventory' }
$rows = @(Get-Content -Raw -LiteralPath $review[0].FullName | ConvertFrom-Json)
if (!$rows.Count) { throw 'Empty native inventory' }
$zip = Join-Path $env:RUNNER_TEMP 'pdf-works-v5.0.17.zip'
Invoke-WebRequest 'https://github.com/moyashimisosoup/pdf-works/releases/download/v5.0.17-preview/pdf-works-windows-x64-preview.zip' -OutFile $zip
if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant() -ne '337a532e92e15ce98e622cbd51998d428a63556e56aa329684af492b764934a2') { throw 'Prior public ZIP digest mismatch' }
$prior = Join-Path $env:RUNNER_TEMP 'prior-pdfworks'
Expand-Archive -LiteralPath $zip -DestinationPath $prior
$priorHashes = @{}
Get-ChildItem -LiteralPath $prior -Recurse -File | Where-Object Extension -in '.dll','.pyd','.exe' | ForEach-Object {
    $relative = [IO.Path]::GetRelativePath($prior,$_.FullName).Replace('\','/')
    $priorHashes[$relative] = (Get-FileHash -LiteralPath $_.FullName).Hash.ToLowerInvariant()
}
$roots = @()
$pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
$vswhere = Join-Path $pf86 'Microsoft Visual Studio/Installer/vswhere.exe'
if (Test-Path -LiteralPath $vswhere) {
    $roots += @(& $vswhere -all -products '*' -property installationPath | ForEach-Object { Join-Path $_ 'VC/Redist/MSVC' })
}
$roots += (Join-Path $pf86 'Windows Kits/10/Redist')
$roots = @($roots | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -Unique)
$redist = @{}
foreach ($root in $roots) {
    Get-ChildItem -LiteralPath $root -Recurse -File -Filter '*.dll' -ErrorAction SilentlyContinue | Where-Object {
        $_.Name -match '^(msvcp|vcruntime|concrt|vcomp|ucrtbase|api-ms-win-crt-).*\.dll$' -and $_.FullName -match '[\\/]x64[\\/]'
    } | ForEach-Object {
        $digest = (Get-FileHash -LiteralPath $_.FullName).Hash.ToLowerInvariant()
        if (!$redist.ContainsKey($digest)) { $redist[$digest] = @() }
        $redist[$digest] += $_.FullName
    }
}
$result = @($rows | ForEach-Object {
    $path = $_.path
    [pscustomobject]@{
        path = $path
        sha256 = $_.sha256
        version = $_.version
        signer = $_.signer
        signature = $_.signature
        identical_prior = ($priorHashes.ContainsKey($path) -and $priorHashes[$path] -eq $_.sha256)
        runtime = ((Split-Path $path -Leaf) -match '^(msvcp|vcruntime|concrt|vcomp|ucrtbase|api-ms-win-crt-).*\.dll$')
        redist_matches = @($redist[$_.sha256] | Where-Object { $_ })
    }
})
$result | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 output-native-comparison.json
Write-Host "Native files: $($result.Count); identical prior: $(@($result | Where-Object identical_prior).Count)"
$result | Where-Object runtime | ForEach-Object {
    Write-Host ("RUNTIME {0} version={1} signature={2} identical_prior={3} official_path_matches={4}" -f $_.path,$_.version,$_.signature,$_.identical_prior,($_.redist_matches -join ';'))
}
Write-Host 'Path/hash matches are provenance evidence, not proof of redistribution permission.'
