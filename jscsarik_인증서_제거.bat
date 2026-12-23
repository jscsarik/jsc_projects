@echo off
chcp 65001 > nul
title jscsarik 게시자 인증서 제거 도구
cd /d "%~dp0"

:: 관리자 권한 확인 및 자동 승격 (UAC)
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process cmd.exe -ArgumentList '/c \"\"%~f0\"\"' -Verb RunAs"
    exit /b 0
)

echo ============================================================
echo   🗑️ jscsarik 게시자 인증서 제거 중...
echo ============================================================
certutil -delstore "Root" "D25984C714AD2EF9A0E7ABD462ABCB68ED593F07" >nul 2>&1
certutil -delstore "TrustedPublisher" "D25984C714AD2EF9A0E7ABD462ABCB68ED593F07" >nul 2>&1
echo.
echo ✅ 이 PC에서 jscsarik 인증서가 깔끔하게 제거되었습니다.
echo.
pause
