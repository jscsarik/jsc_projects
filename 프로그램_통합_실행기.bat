@echo off
chcp 65001 > nul
title JSC Projects - 데스크톱 프로그램 올인원 통합 실행기
cd /d "%~dp0"

:MENU
cls
echo ========================================================================
echo   🚀 JSC Projects - 데스크톱 프로그램 원클릭 통합 실행기
echo   Developer : 정승찬 (jscsarik)
echo   GitHub    : https://github.com/jscsarik/jsc_projects
echo ========================================================================
echo   * 모든 프로그램이 무설치 단독 .exe로 내장되어 즉시 실행됩니다!
echo ========================================================================
echo.
echo   [1] 🎵 가무음곡 (KaMuEumGok.exe)          - 감성 데스크톱 로컬 음악 플레이어
echo   [2] 👑 IDOL Manager (IDOL_Manager.exe)    - K-POP 아이돌 기획사 육성 경영 게임
echo   [3] ⚾ KBO 2026 응원가 (KBO_Cheer.exe)    - 실시간 응원가 40곡 & 선수단 전광판
echo   [4] 🎙️ DiscordAutoMute (DiscordAutoMute.exe) - 디코 자동연동 음성 음소거 매니저
echo   [5] 🔍 로컬 문서 검색기 (WinSearchTool.exe)  - Windows 파일/가사 초고속 검색기
echo   [6] 📡 24시간 방송 송출 (AutoBroadcaster24h.exe) - OBS 무인 자동 방송 관제
echo   [7] 🖥️ 가상 모니터 복구 (VirtualMonitorTools.exe) - 가상 디스플레이 진단/복구
echo   [8] 🎬 유튜브 다운로더 (YTDownloader_Setup.exe)   - 유튜브 MP4(720p) / MP3(256k) 다운로더
echo.
echo   [0] 🚪 종료
echo ========================================================================
set /p CHOICE="원하시는 프로그램 번호를 입력하세요 (0-8): "

if "%CHOICE%"=="1" ( start "" "%~dp0kamueumgok\KaMuEumGok.exe" & goto MENU )
if "%CHOICE%"=="2" ( start "" "%~dp0idol-manager\IDOL_Manager.exe" & goto MENU )
if "%CHOICE%"=="3" ( start "" "%~dp0kbo-2026-cheer\KBO_Cheer.exe" & goto MENU )
if "%CHOICE%"=="4" ( start "" "%~dp0discord-auto-mute\DiscordAutoMute.exe" & goto MENU )
if "%CHOICE%"=="5" ( start "" "%~dp0win-search-tool\WinSearchTool.exe" & goto MENU )
if "%CHOICE%"=="6" ( start "" "%~dp024h-auto-broadcaster\AutoBroadcaster24h.exe" & goto MENU )
if "%CHOICE%"=="7" ( start "" "%~dp0virtual-monitor-tools\VirtualMonitorTools.exe" & goto MENU )
if "%CHOICE%"=="8" ( start "" "%~dp0yt-downloader\실행하기.bat" & goto MENU )
if "%CHOICE%"=="0" ( exit /b 0 )

echo 잘못 입력하셨습니다. 다시 선택해 주세요.
timeout /t 2 >nul
goto MENU
