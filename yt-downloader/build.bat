@echo off
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    pause
    exit /b 1
)

if not exist "venv\Scripts\python.exe" (
    echo [1/5] Creating virtual environment...
    python -m venv venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
)

call "venv\Scripts\activate.bat"

echo [2/5] Installing build dependencies...
python -m pip install -r requirements.txt -q
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install requirements.
    pause
    exit /b 1
)

echo [3/5] Building YTDownloader (--onedir)...
pyinstaller --noconfirm --clean --noconsole --onedir --name YTDownloader --icon=icon.ico --add-data "static;static" --add-data "icon.ico;." --collect-submodules uvicorn --collect-submodules webview main.py
if %errorlevel% neq 0 (
    echo [ERROR] Failed to build YTDownloader.
    pause
    exit /b 1
)

echo [4/5] Building uninstaller...
pyinstaller --noconfirm --clean --noconsole --onefile --name "uninstaller_bin" --icon=icon.ico uninstaller.py
if %errorlevel% neq 0 (
    echo [ERROR] Failed to build uninstaller.
    pause
    exit /b 1
)
copy /Y "dist\uninstaller_bin.exe" "dist\uninstaller.exe" >nul

echo [5/5] Building YTDownloader_Setup.exe...
pyinstaller --noconfirm --clean --noconsole --onefile --name YTDownloader_Setup --icon=icon.ico --add-data "dist\YTDownloader;app" --add-data "uninstall.bat;." --add-data "dist\uninstaller.exe;." installer.py
if %errorlevel% neq 0 (
    echo [ERROR] Failed to build YTDownloader_Setup.exe.
    pause
    exit /b 1
)

copy /Y "dist\YTDownloader_Setup.exe" "YTDownloader_Setup.exe" >nul
powershell -NoProfile -Command "Copy-Item 'dist\uninstaller.exe' ([System.IO.Path]::Combine((Get-Location).Path, ([char]0xC81C+[char]0xAC70+[char]0xD558+[char]0xAE30+'.exe'))) -Force"

echo.
echo [DONE] Build completed successfully!
echo - Setup: "%~dp0YTDownloader_Setup.exe"
pause
