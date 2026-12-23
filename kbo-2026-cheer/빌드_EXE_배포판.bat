@echo off
chcp 65001 > nul
title ASHLEY QUEENS EXE 배포판 빌드 (v4.0 범용)
cd /d "%~dp0"
echo ============================================================
echo   KBO 전광판 응원가 플레이어 v4.0 - EXE 배포판 자동 빌드
echo ============================================================
echo.

python -m PyInstaller --noconfirm --clean --windowed ^
    --name "AshleyQueens_CheerPlayer" ^
    --add-data "assets;assets" ^
    --collect-all customtkinter ^
    "app\main.py"

if errorlevel 1 (
    echo.
    echo [빌드 실패] PyInstaller 오류를 확인하세요.
    pause
    exit /b 1
)

echo.
echo [설정 및 기본 폴더 구성 중...]
if not exist "dist\AshleyQueens_CheerPlayer\config" mkdir "dist\AshleyQueens_CheerPlayer\config"
if not exist "dist\AshleyQueens_CheerPlayer\profiles" mkdir "dist\AshleyQueens_CheerPlayer\profiles"
if not exist "dist\AshleyQueens_CheerPlayer\music" mkdir "dist\AshleyQueens_CheerPlayer\music"

copy /Y "config\lineup.json" "dist\AshleyQueens_CheerPlayer\config\lineup.json" > nul
copy /Y "config\hotkeys.json" "dist\AshleyQueens_CheerPlayer\config\hotkeys.json" > nul
copy /Y "config\roster.json" "dist\AshleyQueens_CheerPlayer\config\roster.json" > nul
copy /Y "config\team.json" "dist\AshleyQueens_CheerPlayer\config\team.json" > nul
copy /Y "README.md" "dist\AshleyQueens_CheerPlayer\README.md" > nul

echo.
echo ============================================================
echo   빌드 완료!
echo   배포 폴더: %~dp0dist\AshleyQueens_CheerPlayer\
echo   실행 파일: %~dp0dist\AshleyQueens_CheerPlayer\AshleyQueens_CheerPlayer.exe
echo ============================================================
pause
