@echo off
setlocal
cd /d "%~dp0"

echo [StealthPilot] Installing/verifying dependencies...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo [StealthPilot] Building standalone StealthPilot.exe...
pyinstaller ^
  --noconfirm ^
  --onefile ^
  --windowed ^
  --name "StealthPilot" ^
  --hidden-import "pynput.keyboard._win32" ^
  --hidden-import "pynput.mouse._win32" ^
  --hidden-import "pyaudiowpatch" ^
  --hidden-import "google.genai" ^
  --hidden-import "markdown" ^
  --collect-submodules "google.genai" ^
  main.py

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Build failed.
    exit /b 1
)

echo.
echo [SUCCESS] Built dist\StealthPilot.exe
endlocal
