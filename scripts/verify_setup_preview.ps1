param([Parameter(Mandatory=$true)][string]$Output)
$ErrorActionPreference = 'Stop'
$out = (Resolve-Path $Output).Path
$setup = Join-Path $out 'PDFWorks-Setup.exe'
$dest = Join-Path $env:LOCALAPPDATA 'Programs\PDF Works'
$data = Join-Path $env:LOCALAPPDATA 'PDF Works'
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PDFWorks-APP005'
$shell = New-Object -ComObject WScript.Shell
$start = Join-Path ([Environment]::GetFolderPath('Programs')) 'PDF Works.lnk'
$desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) 'PDF Works.lnk'
if ((Test-Path $dest) -or (Test-Path $data) -or (Test-Path $key) -or (Test-Path $start) -or (Test-Path $desktop)) { throw 'Expected isolated runner' }
function Run-Setup([string]$arguments, [bool]$success) {
    $p = Start-Process -FilePath $setup -ArgumentList $arguments -Wait -PassThru
    if (($p.ExitCode -eq 0) -ne $success) { throw "Unexpected setup exit $($p.ExitCode)" }
}
$bad = Join-Path $env:RUNNER_TEMP 'pdfworks-wrong-target'
Run-Setup "/S /D=$bad" $false
if (Test-Path $bad) { throw 'Incorrect destination accepted' }
Run-Setup '/S' $true
if (!(Test-Path $key)) { throw 'Uninstall registration missing' }
$entry = Get-ItemProperty $key
if ($entry.InstallLocation -ne $dest -or $entry.DisplayVersion -ne '5.0.10-preview') { throw 'Registry mismatch' }
foreach ($link in @($start,$desktop)) {
    if (!(Test-Path $link)) { throw "Shortcut missing: $link" }
    if ($shell.CreateShortcut($link).TargetPath -ne (Join-Path $dest 'PDFWorks.exe')) { throw 'Shortcut mismatch' }
}
$payload = Join-Path $out 'payload'
Get-ChildItem -LiteralPath $payload -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($payload.Length+1)
    $installed = Join-Path $dest $rel
    if (!(Test-Path -LiteralPath $installed) -or (Get-FileHash -LiteralPath $_.FullName).Hash -ne (Get-FileHash -LiteralPath $installed).Hash) { throw "Payload mismatch: $rel" }
}
$env:QT_QPA_PLATFORM = 'offscreen'
$p = Start-Process -FilePath (Join-Path $dest 'PDFWorks.exe') -ArgumentList '--update-smoke','v5.0.10-preview' -PassThru
if (!$p.WaitForExit(45000)) { $p.Kill(); throw 'Installed EXE timed out' }
if ($p.ExitCode -ne 0) { throw 'Installed EXE smoke failed' }
Remove-Item Env:QT_QPA_PLATFORM
Run-Setup '/S' $false
New-Item -ItemType Directory -Path $data -Force | Out-Null
Set-Content -LiteralPath (Join-Path $data 'canary.txt') -Value 'keep'
Set-Content -LiteralPath (Join-Path $dest 'unrelated.txt') -Value 'keep'
$p = Start-Process -FilePath (Join-Path $dest 'Uninstall.exe') -ArgumentList '/S' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw 'Uninstall failed' }
for ($i=0; $i -lt 60 -and (Test-Path $key); $i++) { Start-Sleep -Milliseconds 500 }
if ((Test-Path $key) -or (Test-Path (Join-Path $dest 'PDFWorks.exe')) -or (Test-Path $start) -or (Test-Path $desktop)) { throw 'Uninstall incomplete' }
if ((Get-Content (Join-Path $data 'canary.txt')) -ne 'keep' -or (Get-Content (Join-Path $dest 'unrelated.txt')) -ne 'keep') { throw 'Unrelated files lost' }
Write-Host 'Install, payload hash, shortcuts, installed smoke, occupied rejection, uninstall and data preservation passed.'
