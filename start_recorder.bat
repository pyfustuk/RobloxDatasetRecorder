@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    call "%~dp0setup_helper.bat"
    exit /b %errorlevel%
)
".venv\Scripts\python.exe" recorder_app.py
if errorlevel 1 (
    echo.
    echo App exited with an error. See traceback above.
    pause
)
