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
$before = (Get-FileHash "$dest\PDFWorks.exe").Hash
Set-Content "$dest\unrelated.txt" 'keep'
$p = Start-Process $setup -ArgumentList '--install' -Wait -PassThru
if ($p.ExitCode -eq 0) { throw 'Occupied target accepted' }
if ((Get-FileHash "$dest\PDFWorks.exe").Hash -ne $before -or (Get-Content "$dest\unrelated.txt") -ne 'keep' -or (Get-Content "$data\canary.txt") -ne 'keep') { throw 'Existing files changed' }
Write-Host 'Unauthenticated public download, exact checksum, unpack, installed smoke, link and occupied rejection passed.'
