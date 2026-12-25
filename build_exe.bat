@echo off
rem Builds a single-file Windows program: dist\ar_wheel_config.exe
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)
%PY% -m pip install -r requirements.txt pyinstaller
%PY% -m PyInstaller --noconsole --onefile --name ar_wheel_config --collect-all vgamepad --collect-submodules bleak ar_wheel_config.py
echo.
echo Done: dist\ar_wheel_config.exe
pause
