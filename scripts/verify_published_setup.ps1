# Verify immutable public Setup against a known public application release.
# Only run in a disposable Windows GitHub Actions runner; no user machine/data.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:OS -ne 'Windows_NT') { throw 'Isolated Windows CI only' }
Set-Location (Join-Path $PSScriptRoot '..')
$base = 'https://github.com/moyashimisosoup/pdf-works/releases/download'
$setupTag = 'setup-online-v1.0.1'
$appTag = 'v5.0.17-preview'
$setupDir = Join-Path (Get-Location) 'output/online-setup'
New-Item -ItemType Directory -Path $setupDir -Force | Out-Null
$setup = Join-Path $setupDir 'PDFWorks-Setup.exe'
Invoke-WebRequest "$base/$setupTag/PDFWorks-Setup.exe" -OutFile $setup
if ((Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash -ne '826f70cde7228f6d0329ef8e6b82959c4f7884f0dd619078954e93e92c158c7a') { throw 'Published Setup digest mismatch' }
# Reuse the ordinary installation, shortcut, no-overwrite and canary checks.
& (Join-Path $PSScriptRoot 'verify_online_setup.ps1') -LegacySetup
$archive = Join-Path $env:RUNNER_TEMP 'published-app-5.0.17.zip'
Invoke-WebRequest "$base/$appTag/pdf-works-windows-x64-preview.zip" -OutFile $archive
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne '337a532e92e15ce98e622cbd51998d428a63556e56aa329684af492b764934a2') { throw 'Published application digest mismatch' }
$expected = Join-Path $env:RUNNER_TEMP 'expected-public-app'
Expand-Archive -LiteralPath $archive -DestinationPath $expected
$dest = Join-Path $env:LOCALAPPDATA 'Programs\PDF Works'
$root = $expected
if (!(Test-Path (Join-Path $root 'PDFWorks.exe'))) { throw 'Unexpected public ZIP layout' }
$files = @(Get-ChildItem -LiteralPath $root -Recurse -File)
if ($files.Count -lt 2) { throw 'Expected packaged runtime files' }
foreach ($file in $files) {
    $relative = [IO.Path]::GetRelativePath($root,$file.FullName)
    $installed = Join-Path $dest $relative
    if (!(Test-Path -LiteralPath $installed -PathType Leaf)) { throw "Installed file missing: $relative" }
    if ((Get-FileHash -LiteralPath $installed).Hash -ne (Get-FileHash -LiteralPath $file.FullName).Hash) { throw "Installed payload mismatch: $relative" }
}
$env:QT_QPA_PLATFORM = 'offscreen'
$probe = Start-Process (Join-Path $dest 'PDFWorks.exe') -ArgumentList '--update-smoke',$appTag -PassThru
if (!$probe.WaitForExit(45000)) { throw 'Installed app version probe timed out' }
if ($probe.ExitCode -ne 0) { throw "Installed app version probe failed: $($probe.ExitCode)" }
Write-Host "Exact public Setup $setupTag -> $($appTag): $($files.Count) installed payload files identical; smoke, shortcut and occupied-target rejection passed."

# Actual legacy installation is now present. Build the reviewed new Setup
# separately; corrupt the old EXE and exercise repair without launching it.
& (Join-Path $PSScriptRoot 'build_online_setup.ps1')
$old = Join-Path $dest 'PDFWorks.exe'
Set-Content -LiteralPath $old 'broken legacy application'
$p = Start-Process $setup -ArgumentList '--repair' -PassThru
if (!$p.WaitForExit(180000) -or $p.ExitCode -ne 0) { throw 'Actual legacy Setup repair failed' }
if ((Get-FileHash -LiteralPath $old).Hash -ne (Get-FileHash -LiteralPath (Join-Path $expected 'PDFWorks.exe')).Hash) { throw 'Actual legacy repair payload mismatch' }
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PDFWorks-APP005'
if (!(Test-Path $key)) { throw 'Migration uninstall registration missing' }
$backups = @(Get-ChildItem (Split-Path $dest) -Directory -Force -Filter '.pdfworks-backup-*')
if ($backups.Count -ne 1 -or (Get-Content (Join-Path $backups[0].FullName 'unrelated.txt')) -ne 'keep') { throw 'Actual legacy preservation failed' }
if ((Get-Content (Join-Path $env:LOCALAPPDATA 'PDF Works\canary.txt')) -ne 'keep') { throw 'Migration modified user data' }
Write-Host 'Actual public Setup 1.0.1 -> candidate Setup 1.0.2 broken-EXE repair and user-data preservation passed.'
