@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Error] .venv not found. Create the virtual environment first.
    exit /b 1
)

echo [Desk] Building standalone Windows executable (dist\Desk.exe)...
".venv\Scripts\python.exe" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "Desk" ^
    --collect-data customtkinter ^
    --collect-submodules websockets ^
    --collect-submodules pynput ^
    --hidden-import PIL._tkinter_finder ^
    desk_app.py

if errorlevel 1 (
    echo [Error] Build failed.
    exit /b 1
)

echo.
echo [Success] Built: %~dp0dist\Desk.exe
endlocal
