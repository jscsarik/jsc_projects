@echo off
chcp 65001 > nul
title ASHLEY QUEENS 응원가 플레이어 [개발자 모드]
cd /d "%~dp0"
echo ============================================================
echo   ASHLEY QUEENS KBO 전광판 응원가 플레이어 - 개발자 모드
echo   실시간 로그: logs\dev_YYYYMMDD.log
echo   종료하려면 앱 창을 닫거나 Ctrl+C를 누르세요.
echo ============================================================
echo.
python "%~dp0app\main.py" --dev
if errorlevel 1 (
    echo.
    echo [오류] 프로그램이 비정상 종료되었습니다. 위 에러 로그를 확인하세요.
    pause
)
