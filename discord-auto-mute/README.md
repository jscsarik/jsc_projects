# 🎙️ DiscordAutoMute - 디스코드 자동 연동 음성 제어기 사용 매뉴얼

[![Developer: 정승찬](https://img.shields.io/badge/개발자-정승찬%20(jscsarik)-blue.svg)](https://github.com/jscsarik)
[![Standalone: No Install](https://img.shields.io/badge/실행-무설치%20단독%20EXE-success.svg)](#)

> **"딱 한 번만 실행해 두면 끝! 이제 Discord를 켜면 자동으로 켜지고, Discord를 끄면 자동으로 꺼집니다!"**  
> 게임 중 손을 쓰지 않고 목소리만으로 디스코드 마이크 음소거, 통화방 나가기, 화면 공유 종료를 제어하는 핸즈프리 유틸리티입니다.

---

## ⚡ 1. 3초 퀵 스타트 (최초 1회만 누르면 끝!)

**파이썬 설치나 명령어 입력이 전혀 필요 없습니다!**

1. 이 폴더 안에 있는 **[`DiscordAutoMute.exe`](./DiscordAutoMute.exe)** 파일을 마우스로 **딱 한 번 더블클릭**하세요.
2. 자동으로 Windows 시작프로그램에 등록되며 **Discord 자동 연동 모드**가 활성화됩니다:
   * 🟢 **Discord(또는 Discord Canary)를 켜면** ➔ 자동으로 음성인식이 켜지고 시계 옆 트레이에 **녹색 마이크 아이콘**이 나타납니다!
   * ⚫ **Discord를 끄면** ➔ 자동으로 마이크를 해제하고 **음성인식이 완전히 종료**됩니다!
   * 🔄 **컴퓨터를 재부팅해도** 다시 누를 필요 없이 평생 자동으로 연동됩니다!
3. *(실행 중 상태 확인)* Discord가 켜진 상태에서 트레이의 녹색 마이크 아이콘을 클릭하거나 `DiscordAutoMute.exe`를 다시 더블클릭하면 **실시간 인식 로그 창**이 열립니다.

---

## ⚙️ 2. Discord 단축키 설정 (최초 1회만 등록)

Discord 좌측 하단 **[사용자 설정(톱니바퀴)] ➔ [단축키] ➔ [단축키 추가하기]**에서 아래 키를 등록해 주세요:

| 디스코드 동작 | 지정할 단축키 | 내가 음성으로 말할 단어 |
| :--- | :---: | :--- |
| **마이크 음소거 전환 (Toggle Mute)** | `Ctrl + Page Down` | **"마이크 오프"**, **"마이크"**, **"마이크 켜"**, **"음소거"** |
| **음성 채널 연결 끊기 (Disconnect)** | `Ctrl + Page Up` | **"좀 있다 올게"**, **"좀이따"**, **"이따옴"**, **"연결 끊기"** |
| **화면 공유 토글 (선택 사항)** | `Alt + Page Up` | **"방송 종료"**, **"방종"**, **"화공 꺼"** |

---

## 🛑 3. 자동 연동 해제 및 완전 제거 방법

* **간편 해제:** 트레이의 녹색 마이크 아이콘 **우클릭 ➔ [🛑 자동 연동 해제 및 완전 종료]**
* **완전 제거 도구:** 폴더 안의 **[`제거하기.exe`](./제거하기.exe)**를 실행하면 백그라운드 감시자 종료, Windows 시작프로그램 레지스트리 삭제, 로그/상태 파일 정리 및 실행파일 삭제까지 원클릭으로 완료됩니다.

---

## 👨‍💻 제작자 정보
* **개발자:** 정승찬 (jscsarik)
* **저장소:** [https://github.com/jscsarik/jsc_projects/tree/main/discord-auto-mute](https://github.com/jscsarik/jsc_projects/tree/main/discord-auto-mute)
