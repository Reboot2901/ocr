@echo off
setlocal EnableDelayedExpansion
title InvoiceLens OCR (Streamlit)
cd /d "%~dp0"

set "PY_CMD="
where py >nul 2>&1 && (
  py -3 --version >nul 2>&1 && set "PY_CMD=py -3"
)

if not defined PY_CMD (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "C:\Python3*") do (
    if exist "%%~D\python.exe" set "PY_CMD=%%~D\python.exe"
  )
)

if not defined PY_CMD (
  python --version >nul 2>&1 && set "PY_CMD=python"
)

if not defined PY_CMD (
  echo [ERROR] Python 3.10+ was not found on this machine.
  echo.
  echo Install Python easily by running this command in PowerShell:
  echo   winget install -e --id Python.Python.3.12
  echo.
  echo After installing Python, close and double-click Run-Streamlit.bat again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment ^(.venv^)...
  !PY_CMD! -m venv .venv
  if errorlevel 1 (
    echo Failed to create virtual environment.
    pause
    exit /b 1
  )
)

echo Checking / installing Python dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed.
  pause
  exit /b 1
)

echo.
echo Starting InvoiceLens OCR Streamlit app...
if exist "%LOCALAPPDATA%\Programs\Git\cmd\git.exe" set "PATH=%LOCALAPPDATA%\Programs\Git\cmd;%PATH%"
".venv\Scripts\python.exe" -m streamlit run app.py
pause
