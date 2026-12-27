@echo off
setlocal
cd /d "%~dp0"

py -3 -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
  echo Could not install build dependencies.
  pause
  exit /b 1
)

py -3 tools\make_icon.py
if errorlevel 1 (
  echo Could not generate application icon.
  pause
  exit /b 1
)

py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name "GloryDial Studio Next" --icon "assets\glorydial.ico" --collect-all PyQt6 --collect-all PIL --collect-all numpy --collect-all lz4 --add-data "glorydial_next\library\huawei_ru_catalog.json;glorydial_next\library" --add-data "assets\glorydial.ico;assets" main.py
if errorlevel 1 (
  echo EXE build failed.
  pause
  exit /b 1
)

echo.
echo EXE created:
echo %CD%\dist\GloryDial Studio Next.exe
pause
exit /b 0
