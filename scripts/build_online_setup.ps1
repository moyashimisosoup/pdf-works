$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$out = Join-Path (Get-Location) 'output/online-setup'
New-Item -ItemType Directory -Force $out | Out-Null
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path $csc)) { throw '.NET Framework compiler is unavailable' }
$source = (Resolve-Path 'installer/online/Setup.cs').Path
$tests = (Resolve-Path 'installer/online/SetupTests.cs').Path
$icon = (Resolve-Path 'src/pdf_works/resources/icons/pdfworks.ico').Path
$refs = @('/r:System.dll','/r:System.Core.dll','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:System.Web.Extensions.dll','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll','/r:Microsoft.CSharp.dll')
& $csc /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /utf8output /win32icon:"$icon" /resource:"$icon,PdfWorksSetup.AppIcon" /out:"$out/PDFWorks-Setup.exe" @refs $source
if ($LASTEXITCODE -ne 0) { throw 'Setup compilation failed' }
& $csc /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 /utf8output /main:PdfWorksSetup.Tests /resource:"$icon,PdfWorksSetup.AppIcon" /out:"$out/SetupTests.exe" @refs $source $tests
if ($LASTEXITCODE -ne 0) { throw 'Test compilation failed' }
& "$out/SetupTests.exe"
if ($LASTEXITCODE -ne 0) { throw 'Unit tests failed' }
$hash = (Get-FileHash "$out/PDFWorks-Setup.exe" -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  PDFWorks-Setup.exe" | Set-Content "$out/SETUP-SHA256.txt" -Encoding ascii
Write-Host "Setup size: $((Get-Item "$out/PDFWorks-Setup.exe").Length) bytes; SHA256 $hash"
