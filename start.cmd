@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" if not exist ".venv\.installing" goto run
where py >nul 2>&1
if errorlevel 1 (
    python install.py
) else (
    py -3.14 install.py
)
if errorlevel 1 goto failed
:run
".venv\Scripts\python.exe" -m backend.server %*
if errorlevel 1 goto failed
exit /b 0
:failed
if "%~1"=="" pause
exit /b 1
