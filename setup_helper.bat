@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Установка зависимостей RobloxDatasetRecorder v2.1 ===
where python >nul 2>&1
if errorlevel 1 (
    echo [ОШИБКА] Не найден Python 3.10+.
    echo Установи с https://www.python.org/downloads/ и поставь галочку "Add python.exe to PATH".
    pause
    exit /b 1
)
python -m pip install --upgrade pip
python -m pip install opencv-python customtkinter pillow numpy imageio-ffmpeg mss
echo.
echo Готово! Запускай через start_recorder.vbs (30 FPS, H.264 4:4:4 44 dB!)
pause
