@echo off
setlocal
cd /d "%~dp0"
rem Independent personal evaluation; never change installed PDF Works.
set "PYEXE=%~dp0output\smart-align-local-env\Scripts\python.exe"
if defined SMART_ALIGN_PYTHON set "PYEXE=%SMART_ALIGN_PYTHON%"

if /I "%~1"=="--check" goto check
if exist "%PYEXE%" goto check_then_launch
if defined SMART_ALIGN_PYTHON goto failed

echo [Smart Align] First-time local setup needs internet and Python 3.12 x64.
echo [Smart Align] No PDF, answer image, or model is uploaded.
choice /C YN /N /M "Prepare the separate trial environment now? [Y/N] "
if errorlevel 2 exit /b 0
where py >nul 2>&1
if errorlevel 1 goto fallback
py -3.12 -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto fallback
py -3.12 -m venv "%~dp0output\smart-align-local-env"
goto install

:fallback
python -c "import sys,struct;sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto no_python
python -m venv "%~dp0output\smart-align-local-env"

:install
if errorlevel 1 goto failed
"%PYEXE%" -m pip --disable-pip-version-check install --constraint scripts/smart_align_constraints.txt -e ".[desktop,smart-align-onnx]"
if errorlevel 1 goto failed
goto check_then_launch

:check
"%PYEXE%" -c "import cv2, numpy, onnxruntime, fitz; from pdf_works.ui.smart_align_trial import Trial; from pdf_works.ui.smart_align_wizard import Wizard"
exit /b %ERRORLEVEL%

:check_then_launch
call "%~f0" --check
if errorlevel 1 goto failed
echo [Smart Align] Starting the offline evaluation window.
if /I "%~1"=="--wizard" (
    "%PYEXE%" -m pdf_works.ui.smart_align_wizard
) else (
    "%PYEXE%" -m pdf_works.ui.smart_align_trial
)
if errorlevel 1 goto failed
exit /b 0

:no_python
echo [Smart Align] Python 3.12 x64 is required for this source-based trial.
echo Obtain Python from python.org before setup; no system settings are changed.
goto failed

:failed
echo [Smart Align] Setup or launch failed. Existing PDF Works and original PDFs are unchanged.
echo If first-time setup was interrupted, rename the trial's output\smart-align-local-env folder and retry.
pause
exit /b 1
