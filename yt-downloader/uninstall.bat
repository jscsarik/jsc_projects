@echo off
set "INSTALL_DIR=%LOCALAPPDATA%\YTDownloader"

echo [1/3] Stopping running processes...
taskkill /F /IM YTDownloader.exe /T >nul 2>&1
taskkill /F /IM yt-dlp.exe /T >nul 2>&1
taskkill /F /IM ffmpeg.exe /T >nul 2>&1

echo [2/3] Removing shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$desktop = [Environment]::GetFolderPath('Desktop'); $startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'; foreach ($dir in @($desktop, $startMenu)) { $lnk = Join-Path $dir 'YTDownloader.lnk'; if (Test-Path $lnk) { Remove-Item $lnk -Force } }"

echo [3/3] Removing "%INSTALL_DIR%"...
cd /d "%TEMP%"
start "" /b cmd /c ping 127.0.0.1 -n 2 ^>nul ^& if exist "%INSTALL_DIR%" rmdir /s /q "%INSTALL_DIR%"

echo [DONE] Uninstalled cleanly.
exit /b 0
