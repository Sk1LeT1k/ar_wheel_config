@echo off
rem Installs the dependencies and starts ar_wheel_config. Requires Python from python.org.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)
%PY% -m pip install -r requirements.txt
%PY% ar_wheel_config.py
pause
