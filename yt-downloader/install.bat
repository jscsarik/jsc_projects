@echo off
cd /d "%~dp0"

set "INSTALL_DIR=%LOCALAPPDATA%\YTDownloader"
set "APP_DIR=%INSTALL_DIR%\app"
set "BIN_DIR=%INSTALL_DIR%\bin"

if not exist "dist\YTDownloader\YTDownloader.exe" (
    echo [ERROR] dist\YTDownloader\YTDownloader.exe not found. Run build.bat first.
    pause
    exit /b 1
)

echo [1/4] Stopping running processes and preparing folder...
taskkill /F /IM YTDownloader.exe /T >nul 2>&1
taskkill /F /IM yt-dlp.exe /T >nul 2>&1
taskkill /F /IM ffmpeg.exe /T >nul 2>&1

if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
if not exist "%BIN_DIR%" mkdir "%BIN_DIR%"
if exist "%APP_DIR%" rmdir /s /q "%APP_DIR%"

xcopy /E /I /Y "dist\YTDownloader" "%APP_DIR%" >nul
copy /Y "uninstall.bat" "%INSTALL_DIR%\uninstall.bat" >nul
if exist "dist\uninstaller.exe" (
    powershell -NoProfile -Command "Copy-Item 'dist\uninstaller.exe' ([System.IO.Path]::Combine($env:INSTALL_DIR, ([char]0xC81C+[char]0xAC70+[char]0xD558+[char]0xAE30+'.exe'))) -Force"
)

echo [2/4] Downloading latest yt-dlp.exe...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference = 'SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe' -OutFile (Join-Path $env:BIN_DIR 'yt-dlp.exe')"

echo [3/4] Downloading and extracting ffmpeg.exe...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference = 'SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; $zip = Join-Path $env:TEMP 'ytdl_ffmpeg.zip'; $ext = Join-Path $env:TEMP 'ytdl_ffmpeg_ext'; try { Invoke-WebRequest -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip; if (Test-Path $ext) { Remove-Item $ext -Recurse -Force }; Expand-Archive -Path $zip -DestinationPath $ext -Force; Get-ChildItem -Path $ext -Recurse -File -Include 'ffmpeg.exe','ffprobe.exe' | ForEach-Object { Copy-Item $_.FullName -Destination $env:BIN_DIR -Force } } finally { Remove-Item $zip -Force -ErrorAction SilentlyContinue; Remove-Item $ext -Recurse -Force -ErrorAction SilentlyContinue }"

echo [4/4] Creating Desktop and Start Menu shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; $target = Join-Path $env:APP_DIR 'YTDownloader.exe'; $desktop = [Environment]::GetFolderPath('Desktop'); $startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'; foreach ($dir in @($desktop, $startMenu)) { $sc = $ws.CreateShortcut((Join-Path $dir 'YTDownloader.lnk')); $sc.TargetPath = $target; $sc.WorkingDirectory = $env:APP_DIR; $sc.Description = 'YouTube Downloader'; $sc.Save() }"

echo.
echo [DONE] Installed to "%INSTALL_DIR%"
start "" "%APP_DIR%\YTDownloader.exe"
