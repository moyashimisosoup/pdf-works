@echo off
setlocal
cd /d "%~dp0"
rem Personal local evaluation build. No redistribution and no installed-app replacement.
if /I "%~1"=="--check" goto check
if not exist "output\exe-dist\PDFWorks\PDFWorks.exe" goto build
goto launch

:build
echo [PDF Works] Local evaluation build v5.0.18 (Smart Align, built-in digits).
echo [PDF Works] Requires Python 3.12 x64 and internet for first build only.
echo [PDF Works] Existing installed PDF Works and original PDFs are not overwritten.
echo [PDF Works] Do not redistribute this locally built EXE. Model and runtime redistribution review is pending.
choice /C YN /N /M "Build the local evaluation EXE now? [Y/N] "
if errorlevel 2 exit /b 0
if exist ".venv-build\Scripts\python.exe" goto validate
where py >nul 2>&1
if errorlevel 1 goto fallback
py -3.12 -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto fallback
py -3.12 -m venv .venv-build
if errorlevel 1 goto failed
goto validate
:fallback
python -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto no_python
python -m venv .venv-build
if errorlevel 1 goto failed
:validate
".venv-build\Scripts\python.exe" -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto no_python
powershell.exe -NoProfile -File "%~dp0scripts\build_windows_preview.ps1"
if errorlevel 1 goto failed
if not exist "output\exe-dist\PDFWorks\PDFWorks.exe" goto failed
:launch
start "" "%~dp0output\exe-dist\PDFWorks\PDFWorks.exe"
exit /b 0
:check
if not exist "%~dp0scripts\build_windows_preview.ps1" exit /b 1
if not exist "%~dp0scripts\smart_align_constraints.txt" exit /b 1
echo [PDF Works] Local evaluation launcher files present.
exit /b 0
:no_python
echo [PDF Works] Install Python 3.12 x64 from python.org before proceeding.
:failed
echo [PDF Works] Build failed. No existing PDF was modified.
echo [PDF Works] Check the PowerShell output. The build is local only.
pause
exit /b 1
