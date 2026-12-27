@echo off
setlocal
cd /d "%~dp0"
py -3 -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
  echo Could not install build dependencies.
  pause
  exit /b 1
)
py -3 -m PyInstaller --noconfirm --clean --windowed --name "GloryDial Studio Next" --collect-all PyQt6 --collect-all PIL --collect-all numpy --collect-all lz4 --add-data "glorydial_next\library\huawei_ru_catalog.json;glorydial_next\library" main.py
if errorlevel 1 (
  echo EXE build failed.
  pause
  exit /b 1
)
echo EXE created in the dist folder.
pause
exit /b 0
