@echo off
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\YTDownloader\app\YTDownloader.exe" (
    start "" "%LOCALAPPDATA%\YTDownloader\app\YTDownloader.exe"
) else (
    start "" "%~dp0YTDownloader_Setup.exe"
)
exit /b 0
