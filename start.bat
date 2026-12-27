@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher was not found. Install Python 3.10+ and try again.
  pause
  exit /b 1
)
py -3 -c "import PyQt6, PIL, numpy, lz4" >nul 2>nul
if errorlevel 1 (
  echo Installing application dependencies...
  py -3 -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed.
    pause
    exit /b 1
  )
)
py -3 main.py
if errorlevel 1 (
  echo Application exited with an error.
  pause
  exit /b 1
)
exit /b 0
