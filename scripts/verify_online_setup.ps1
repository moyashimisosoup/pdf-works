param([switch]$LegacySetup)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$setup = (Resolve-Path 'output/online-setup/PDFWorks-Setup.exe').Path
$dest = Join-Path $env:LOCALAPPDATA 'Programs\PDF Works'
$data = Join-Path $env:LOCALAPPDATA 'PDF Works'
$link = Join-Path ([Environment]::GetFolderPath('Programs')) 'PDF Works.lnk'
if ((Test-Path $dest) -or (Test-Path $data) -or (Test-Path $link)) { throw 'Expected isolated runner' }
New-Item -ItemType Directory -Path $data | Out-Null
Set-Content (Join-Path $data 'canary.txt') 'keep'
$err = Join-Path $env:RUNNER_TEMP 'online-setup-errors.txt'
$p = Start-Process $setup -ArgumentList '--install' -RedirectStandardError $err -PassThru
if (!$p.WaitForExit(180000)) { throw 'Public online installation timed out' }
if ($p.ExitCode -ne 0) { Get-Content $err; throw "Online installation failed: $($p.ExitCode)" }
if (!(Test-Path "$dest\PDFWorks.exe") -or !(Test-Path "$dest\_internal") -or !(Test-Path $link)) { throw 'Payload or link missing' }
$shell = New-Object -ComObject WScript.Shell
if ($shell.CreateShortcut($link).TargetPath -ne "$dest\PDFWorks.exe") { throw 'Incorrect shortcut' }
if (!(Test-Path "$dest\PDFWorks.ico")) { throw 'Installed icon missing' }
if ($shell.CreateShortcut($link).IconLocation -ne "$dest\PDFWorks.ico,0") { throw 'Incorrect shortcut icon' }
if ((Get-FileHash "$dest\PDFWorks.ico").Hash -ne (Get-FileHash 'src/pdf_works/resources/icons/pdfworks.ico').Hash) { throw 'Installed icon digest mismatch' }
if ($LegacySetup) {
    $before = (Get-FileHash "$dest\PDFWorks.exe").Hash
    Set-Content "$dest\unrelated.txt" 'keep'
    $p = Start-Process $setup -ArgumentList '--install' -Wait -PassThru
    if ($p.ExitCode -eq 0) { throw 'Legacy occupied target accepted' }
    if ((Get-FileHash "$dest\PDFWorks.exe").Hash -ne $before -or (Get-Content "$dest\unrelated.txt") -ne 'keep' -or (Get-Content "$data\canary.txt") -ne 'keep') { throw 'Legacy existing files changed' }
    Write-Host 'Legacy Setup public installation, shortcut and occupied rejection passed.'
    return
}
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PDFWorks-APP005'
if (!(Test-Path $key)) { throw 'Uninstall registration missing' }
$registered = Get-ItemProperty $key
if ($registered.InstallLocation -ne $dest -or $registered.UninstallString -notmatch '^"(.+)" --uninstall-ui$') { throw 'Wrong uninstall entry' }
$maintenance = $Matches[1]
if (!(Test-Path $maintenance) -or (Get-FileHash $maintenance).Hash -ne (Get-FileHash $setup).Hash) { throw 'Maintenance executable missing or mismatched' }
function Invoke-Setup([string]$exe, [string]$arg, [bool]$success) {
    $p = Start-Process $exe -ArgumentList $arg -RedirectStandardError $err -PassThru
    if (!$p.WaitForExit(180000)) { throw "Setup $arg timed out" }
    if (($p.ExitCode -eq 0) -ne $success) { Get-Content $err; throw "Unexpected result $arg : $($p.ExitCode)" }
}
$before = (Get-FileHash "$dest\PDFWorks.exe").Hash
Set-Content "$dest\unrelated.txt" 'keep'
Invoke-Setup $setup '--install' $false
if ((Get-FileHash "$dest\PDFWorks.exe").Hash -ne $before) { throw 'Occupied install modified existing version' }
# Simulate legacy Setup 1.0.1 layout (no receipt or registration) and an unusable EXE.
Remove-Item "$dest\.pdfworks-setup-owner.txt"
Remove-Item $key
Set-Content "$dest\PDFWorks.exe" 'broken'
Invoke-Setup $setup '--repair' $true
if ((Get-FileHash "$dest\PDFWorks.exe").Hash -ne $before) { throw 'Legacy repair did not restore exact executable' }
$parent = Split-Path $dest
$backups = @(Get-ChildItem $parent -Directory -Force -Filter '.pdfworks-backup-*')
if ($backups.Count -ne 1 -or (Get-Content (Join-Path $backups[0].FullName 'unrelated.txt')) -ne 'keep') { throw 'Legacy original not preserved' }
# Repair same version again through standalone maintenance even without working app.
$reg = Get-ItemProperty $key
if ($reg.UninstallString -notmatch '^"(.+)" --uninstall-ui$') { throw 'Missing standalone maintenance command' }
$maintenance = $Matches[1]
Remove-Item "$dest\PDFWorks.exe"
Invoke-Setup $maintenance '--repair' $true
if ((Get-FileHash "$dest\PDFWorks.exe").Hash -ne $before) { throw 'Missing executable repair failed' }
if ((Get-ItemProperty $key).UninstallString -notmatch '^"(.+)" --uninstall-ui$') { throw 'Missing new uninstall entry' }
$maintenance = $Matches[1]
Invoke-Setup $maintenance '--uninstall' $true
if ((Test-Path $dest) -or (Test-Path $link) -or (Test-Path $key)) { throw 'Active install/uninstall entry remains' }
if ((Get-Content "$data\canary.txt") -ne 'keep') { throw 'User data changed' }
if (@(Get-ChildItem $parent -Directory -Force -Filter '.pdfworks-uninstalled-*').Count -ne 1) { throw 'Uninstall preservation missing' }
Invoke-Setup $setup '--install' $true
if ((Get-FileHash "$dest\PDFWorks.exe").Hash -ne $before -or (Get-Content "$data\canary.txt") -ne 'keep') { throw 'Reinstall/data verification failed' }
Write-Host 'Public online installation, synthetic legacy broken EXE repair, same-version missing EXE repair, OS registration, conservative uninstall, reinstall and canary preservation passed.'
