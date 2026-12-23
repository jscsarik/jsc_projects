@echo off
chcp 65001 > nul
title jscsarik 게시자 인증서 원클릭 등록 도구
cd /d "%~dp0"

echo ============================================================
echo   🔐 jscsarik (정승찬) 게시자 인증서 원클릭 등록
echo ============================================================
echo.

:: 관리자 권한 확인 및 자동 승격 (UAC)
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [안내] Windows 신뢰할 수 있는 게시자 등록을 위해 관리자 권한을 요청합니다...
    powershell -NoProfile -Command "Start-Process cmd.exe -ArgumentList '/c \"\"%~f0\"\"' -Verb RunAs"
    exit /b 0
)

if not exist "%~dp0jscsarik.cer" (
    echo [오류] jscsarik.cer 인증서 파일을 찾을 수 없습니다!
    pause
    exit /b 1
)

echo [1/3] 신뢰할 수 있는 루트 인증 기관에 jscsarik 등록 중...
certutil -addstore -f "Root" "%~dp0jscsarik.cer" >nul
if %errorlevel% neq 0 (
    echo [오류] Root 저장소 등록 실패!
    pause
    exit /b 1
)

echo [2/3] 신뢰할 수 있는 게시자에 jscsarik 등록 중...
certutil -addstore -f "TrustedPublisher" "%~dp0jscsarik.cer" >nul
if %errorlevel% neq 0 (
    echo [오류] TrustedPublisher 저장소 등록 실패!
    pause
    exit /b 1
)

echo [3/3] 폴더 내 모든 실행 파일(.exe, .bat) 인터넷 다운로드 차단 해제 중...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -Include *.exe,*.bat -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue"

echo.
echo ============================================================
echo   ✅ 완료! 이제부터 이 PC에서는 모든 프로그램이
echo      [게시자: jscsarik]으로 인식되며 경고창 없이 바로 실행됩니다!
echo ============================================================
echo.
pause
