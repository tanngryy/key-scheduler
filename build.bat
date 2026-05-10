@echo off
title KeyScheduler Build
cd /d "%~dp0"

echo ============================================================
echo   KeyScheduler - Timed Key Press Tool - Build Script
echo ============================================================
echo.
echo Current dir: %cd%
echo.

if not exist "key_scheduler.py" (
    echo [ERROR] key_scheduler.py not found in this folder.
    pause
    exit /b 1
)

echo Looking for Python...
py --version >nul 2>&1
if %errorlevel%==0 (
    set PYCMD=py
    goto :found
)

python --version >nul 2>&1
if %errorlevel%==0 (
    set PYCMD=python
    goto :found
)

python3 --version >nul 2>&1
if %errorlevel%==0 (
    set PYCMD=python3
    goto :found
)

echo.
echo [ERROR] Python not found.
echo.
echo Please install Python 3 and check "Add Python to PATH":
echo https://www.python.org/downloads/
echo.
pause
exit /b 1

:found
echo Found:
%PYCMD% --version
echo.

echo [Step 1/4] Upgrade pip...
%PYCMD% -m pip install --upgrade pip
if %errorlevel% neq 0 (
    echo [WARN] pip upgrade failed, continuing...
)
echo.

echo [Step 2/4] Install pyautogui...
%PYCMD% -m pip install pyautogui
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install pyautogui.
    pause
    exit /b 1
)
echo.

echo [Step 3/4] Install PyInstaller...
%PYCMD% -m pip install pyinstaller
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install PyInstaller.
    pause
    exit /b 1
)
echo.

echo [Step 4/4] Build exe (may take a few minutes)...
echo.
%PYCMD% -m PyInstaller --onefile --windowed --name "KeyScheduler" key_scheduler.py
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Build failed. See error messages above.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   BUILD SUCCESSFUL!
echo.
echo   Output: dist\KeyScheduler.exe
echo.
echo   Double-click it to run.
echo   You can share this exe with anyone - no Python required.
echo ============================================================
echo.
pause
