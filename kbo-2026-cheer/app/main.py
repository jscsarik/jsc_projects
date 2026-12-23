import os
import sys
import time
import json
import threading
import io
import ctypes
from datetime import datetime
from collections import deque
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageDraw, ImageFont, ImageOps

# 콘솔 출력 시 cp949 인코딩 에러 방지
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

import customtkinter as ctk

# 멀티 모니터 이동 시 CustomTkinter의 alpha=0.15 반투명 잔상/프리징 버그 완전 차단
# (System DPI Aware로 선명한 화질은 유지하되, 모니터 이동 시 Windows DWM 하드웨어 스케일링 사용)
try:
    ctk.deactivate_automatic_dpi_awareness()
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    if hasattr(ctk, "ScalingTracker"):
        ctk.ScalingTracker.check_dpi_scaling = classmethod(lambda cls: None)
except Exception:
    pass
import pygame
import keyboard
import psutil
import win32gui
import win32process
import win32api

# ====================================================================
# [기본 설정, 배포/개발자 모드 경로 및 로깅 유틸리티]
# ====================================================================
APP_VERSION = "4.0"
DEV_MODE = ("--dev" in sys.argv) or (os.environ.get("ASHLEY_DEV_MODE") == "1")

if getattr(sys, "frozen", False):
    # PyInstaller EXE 배포판 실행 시
    PROJECT_ROOT = os.path.dirname(sys.executable)
    BUNDLE_DIR = getattr(sys, "_MEIPASS", PROJECT_ROOT)
else:
    # app/main.py 또는 루트 main.py 어디서 실행해도 프로젝트 루트 자동 감지
    _here = os.path.dirname(os.path.abspath(__file__))
    PROJECT_ROOT = os.path.dirname(_here) if os.path.basename(_here).lower() == "app" else _here
    BUNDLE_DIR = PROJECT_ROOT

ASSETS_DIR = os.path.join(BUNDLE_DIR, "assets")
if not os.path.isdir(ASSETS_DIR):
    ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")

CONFIG_DIR = os.path.join(PROJECT_ROOT, "config")
LOGS_DIR = os.path.join(PROJECT_ROOT, "logs")
PROFILES_DIR = os.path.join(PROJECT_ROOT, "profiles")
MUSIC_DIR = os.path.join(PROJECT_ROOT, "music")
os.makedirs(CONFIG_DIR, exist_ok=True)
os.makedirs(PROFILES_DIR, exist_ok=True)
os.makedirs(MUSIC_DIR, exist_ok=True)
if DEV_MODE:
    os.makedirs(LOGS_DIR, exist_ok=True)

APP_DIR = CONFIG_DIR
DEFAULT_AUDIO_DIR = MUSIC_DIR
TARGET_PROCESS_NAME = "supermegabaseball.exe"            # 감지할 게임 실행 파일명
CONFIG_FILE = os.path.join(CONFIG_DIR, "lineup.json")    # 타순 저장 파일명
HOTKEYS_FILE = os.path.join(CONFIG_DIR, "hotkeys.json")  # 단축키 환경설정 파일명
ROSTER_FILE = os.path.join(CONFIG_DIR, "roster.json")    # 선수단/포지션 저장 파일명
TEAM_FILE = os.path.join(CONFIG_DIR, "team.json")        # 팀 이름/로고/테마 설정 파일명

# KBO 10개 구단 + 애슐리 퀸즈 테마 프리셋
THEME_PRESETS = {
    "애슐리 퍼플 (보라/골드)": {
        "bg_main": "#0e0517", "bg_panel": "#180a2b", "bg_card": "#1f0d36",
        "bg_row_odd": "#24103d", "bg_row_even": "#1e0c33",
        "accent": "#7209b7", "accent_hover": "#9d4edd", "border": "#ffd166", "sub_text": "#b8a7d1"
    },
    "한화 이글스 (오렌지/블랙)": {
        "bg_main": "#110a06", "bg_panel": "#1d120b", "bg_card": "#29190f",
        "bg_row_odd": "#2e1c11", "bg_row_even": "#24160d",
        "accent": "#f37321", "accent_hover": "#ff8c42", "border": "#ff9f1c", "sub_text": "#d9b8a3"
    },
    "KIA 타이거즈 (레드/블랙)": {
        "bg_main": "#120709", "bg_panel": "#1f0c10", "bg_card": "#2b1116",
        "bg_row_odd": "#33141a", "bg_row_even": "#260f14",
        "accent": "#c8102e", "accent_hover": "#e63946", "border": "#ffd166", "sub_text": "#d6a7b0"
    },
    "삼성 라이온즈 (블루/실버)": {
        "bg_main": "#060e1c", "bg_panel": "#0c1a33", "bg_card": "#112547",
        "bg_row_odd": "#152d57", "bg_row_even": "#0f2242",
        "accent": "#074ca1", "accent_hover": "#1a6ed8", "border": "#90e0ef", "sub_text": "#a9c4e0"
    },
    "LG 트윈스 (크림슨/블랙)": {
        "bg_main": "#11080c", "bg_panel": "#1e0e14", "bg_card": "#2a141d",
        "bg_row_odd": "#331823", "bg_row_even": "#241119",
        "accent": "#c30452", "accent_hover": "#e01e6b", "border": "#ffccd5", "sub_text": "#d1aab8"
    },
    "두산 베어스 (네이비/레드)": {
        "bg_main": "#070b17", "bg_panel": "#10182e", "bg_card": "#172240",
        "bg_row_odd": "#1c294d", "bg_row_even": "#131d38",
        "accent": "#1c2561", "accent_hover": "#31419e", "border": "#ed1c24", "sub_text": "#aab6d4"
    },
    "SSG 랜더스 (레드/골드)": {
        "bg_main": "#140709", "bg_panel": "#220c10", "bg_card": "#301117",
        "bg_row_odd": "#3a151c", "bg_row_even": "#290e13",
        "accent": "#ce0e2d", "accent_hover": "#e62e4d", "border": "#ffb703", "sub_text": "#d9b0b6"
    },
    "롯데 자이언츠 (네이비/레드)": {
        "bg_main": "#060f1c", "bg_panel": "#0d1b30", "bg_card": "#132745",
        "bg_row_odd": "#183054", "bg_row_even": "#10223d",
        "accent": "#041e42", "accent_hover": "#163d73", "border": "#d00f31", "sub_text": "#a5bbd4"
    },
    "NC 다이노스 (네이비/골드)": {
        "bg_main": "#060f1b", "bg_panel": "#0e1c30", "bg_card": "#152845",
        "bg_row_odd": "#1a3154", "bg_row_even": "#12233d",
        "accent": "#315288", "accent_hover": "#456fb3", "border": "#c7a079", "sub_text": "#aec2db"
    },
    "KT 위즈 (블랙/레드)": {
        "bg_main": "#0c0c0e", "bg_panel": "#17171a", "bg_card": "#222226",
        "bg_row_odd": "#2b2b30", "bg_row_even": "#1e1e22",
        "accent": "#e60012", "accent_hover": "#ff2a3c", "border": "#ff4d5a", "sub_text": "#b8b8c2"
    },
    "키움 히어로즈 (버건디/골드)": {
        "bg_main": "#14050a", "bg_panel": "#240a13", "bg_card": "#330f1b",
        "bg_row_odd": "#3e1322", "bg_row_even": "#2b0c17",
        "accent": "#820024", "accent_hover": "#a80f39", "border": "#f0c419", "sub_text": "#d4a5b5"
    },
}

DEFAULT_TEAM_CONFIG = {
    "team_name": "ASHLEY QUEENS",
    "team_kor": "애슐리 퀸즈",
    "subtitle": "KBO 전광판 라이브 응원 플레이어",
    "logo_path": "assets/team_logo.png",
    "theme_preset": "애슐리 퍼플 (보라/골드)",
}

ACTIVE_TEAM_CONFIG = dict(DEFAULT_TEAM_CONFIG)
SCANNED_PROFILE_MAP = {}   # {player_name: image_file_path}
SCANNED_AUDIO_MAP = {}     # {player_name: {"walkup": path, "cheer": path, "pitcher_walkup": path}}

DEV_LOG_BUFFER = deque(maxlen=400)
_DEV_LOG_LOCK = threading.Lock()


def dev_log(tag: str, message: str):
    """개발자 모드(--dev) 전용 실시간 콘솔 및 파일 로거 (배포 모드에서는 오버헤드 없음)"""
    if not DEV_MODE:
        return
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    line = f"[{ts}][{tag}] {message}"
    with _DEV_LOG_LOCK:
        DEV_LOG_BUFFER.append(line)
        try:
            print(line, flush=True)
        except Exception:
            pass
        try:
            log_file = os.path.join(LOGS_DIR, f"dev_{datetime.now().strftime('%Y%m%d')}.log")
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

# 기본 단축키 맵 (자유롭게 변경 가능, hotkeys.json에 저장)
DEFAULT_HOTKEYS = {
    "next_batter": "alt+`",
    "next_cheer": "shift+`",
    "pitcher": "alt+p",
    "out": "alt+0",
    "slot_1": "alt+1",
    "slot_2": "alt+2",
    "slot_3": "alt+3",
    "slot_4": "alt+4",
    "slot_5": "alt+5",
    "slot_6": "alt+6",
    "slot_7": "alt+7",
    "slot_8": "alt+8",
    "slot_9": "alt+9",
    "cheer_1": "shift+1",
    "cheer_2": "shift+2",
    "cheer_3": "shift+3",
    "cheer_4": "shift+4",
    "cheer_5": "shift+5",
    "cheer_6": "shift+6",
    "cheer_7": "shift+7",
    "cheer_8": "shift+8",
    "cheer_9": "shift+9",
}

HOTKEY_ACTION_LABELS = {
    "next_batter": "⏭️ 다음 타자 자동재생 (등장곡 → 응원가)",
    "next_cheer": "🎺 다음 타자 응원가만 즉시재생",
    "pitcher": "⚾ 현재 투수 등판곡 재생",
    "out": "🔴 타자 아웃 / 페이드아웃 정지",
    "slot_1": "1번 타자 (등장곡 → 응원가)",
    "slot_2": "2번 타자 (등장곡 → 응원가)",
    "slot_3": "3번 타자 (등장곡 → 응원가)",
    "slot_4": "4번 타자 (등장곡 → 응원가)",
    "slot_5": "5번 타자 (등장곡 → 응원가)",
    "slot_6": "6번 타자 (등장곡 → 응원가)",
    "slot_7": "7번 타자 (등장곡 → 응원가)",
    "slot_8": "8번 타자 (등장곡 → 응원가)",
    "slot_9": "9번 타자 (등장곡 → 응원가)",
    "cheer_1": "1번 타자 응원가만 즉시재생",
    "cheer_2": "2번 타자 응원가만 즉시재생",
    "cheer_3": "3번 타자 응원가만 즉시재생",
    "cheer_4": "4번 타자 응원가만 즉시재생",
    "cheer_5": "5번 타자 응원가만 즉시재생",
    "cheer_6": "6번 타자 응원가만 즉시재생",
    "cheer_7": "7번 타자 응원가만 즉시재생",
    "cheer_8": "8번 타자 응원가만 즉시재생",
    "cheer_9": "9번 타자 응원가만 즉시재생",
}

# Windows 하드웨어 스캔코드 -> 정규 키 이름 매핑 (한글 IME 상태에서도 100% 동일하게 동작)
SCAN_CODE_TO_KEY = {
    41: "`",
    2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    12: "-", 13: "=", 14: "backspace", 15: "tab",
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p",
    26: "[", 27: "]", 28: "enter", 43: "\\",
    30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    39: ";", 40: "'",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m",
    51: ",", 52: ".", 53: "/", 57: "space",
    59: "f1", 60: "f2", 61: "f3", 62: "f4", 63: "f5", 64: "f6",
    65: "f7", 66: "f8", 67: "f9", 68: "f10", 87: "f11", 88: "f12",
    # 넘패드 (Num Lock 켜짐/꺼짐 모두 물리 스캔코드로 구분)
    79: "num1", 80: "num2", 81: "num3",
    75: "num4", 76: "num5", 77: "num6",
    71: "num7", 72: "num8", 73: "num9",
    82: "num0", 74: "num-", 78: "num+", 55: "num*", 83: "num.",
    # 탐색 키
    82 + 256: "insert", 83 + 256: "delete",
    71 + 256: "home", 79 + 256: "end",
    73 + 256: "pageup", 81 + 256: "pagedown",
}

MODIFIER_SCAN_CODES = {29, 42, 54, 56, 91, 92, 58, 57373, 57400}
MODIFIER_KEY_NAMES = {
    "ctrl", "left ctrl", "right ctrl", "control",
    "alt", "left alt", "right alt", "alt gr",
    "shift", "left shift", "right shift",
    "windows", "left windows", "right windows", "caps lock",
}


def normalize_hotkey_string(hotkey_str: str) -> str:
    """단축키 문자열을 정규 형식(예: 'ctrl+alt+p', 'alt+`', 'f1')으로 변환"""
    if not hotkey_str or not isinstance(hotkey_str, str):
        return ""
    raw = hotkey_str.strip().lower().replace(" ", "")
    if not raw:
        return ""
    # 'num+' 같은 키 보존
    raw = raw.replace("num+", "numplus")
    parts = [p for p in raw.split("+") if p]
    if not parts:
        return ""

    mods = set()
    main_key = ""
    for p in parts:
        if p in ("ctrl", "control"):
            mods.add("ctrl")
        elif p == "alt":
            mods.add("alt")
        elif p == "shift":
            mods.add("shift")
        else:
            k = p
            if k in ("grave", "~", "asciitilde"):
                k = "`"
            elif k == "numplus":
                k = "num+"
            elif k == "return":
                k = "enter"
            elif k in ("pgup", "page_up"):
                k = "pageup"
            elif k in ("pgdn", "page_down"):
                k = "pagedown"
            elif k == "del":
                k = "delete"
            main_key = k

    if not main_key:
        return ""

    ordered_mods = [m for m in ("ctrl", "alt", "shift") if m in mods]
    return "+".join(ordered_mods + [main_key])


def format_hotkey_display(hotkey_str: str, compact: bool = False) -> str:
    """UI 표시용 단축키 라벨 생성 (예: 'Alt + `', compact=True면 'Alt+`')"""
    norm = normalize_hotkey_string(hotkey_str)
    if not norm:
        return "미지정"
    sep = "+" if compact else " + "
    norm_safe = norm.replace("num+", "numplus")
    parts = norm_safe.split("+")
    pretty = []
    for p in parts:
        if p == "ctrl":
            pretty.append("Ctrl")
        elif p == "alt":
            pretty.append("Alt")
        elif p == "shift":
            pretty.append("Shift")
        elif p == "numplus":
            pretty.append("Num+")
        elif p.startswith("num") and len(p) > 3:
            pretty.append("Num" + p[3:].upper())
        elif p.startswith("f") and p[1:].isdigit():
            pretty.append(p.upper())
        elif p == "space":
            pretty.append("Space")
        elif p == "enter":
            pretty.append("Enter")
        elif p == "tab":
            pretty.append("Tab")
        elif p == "backspace":
            pretty.append("BS" if compact else "Backspace")
        elif len(p) == 1:
            pretty.append(p.upper())
        else:
            pretty.append(p.capitalize())
    return sep.join(pretty)


def event_to_hotkey_string(event, is_ctrl: bool, is_alt: bool, is_shift: bool) -> str | None:
    """keyboard 로우레벨 이벤트 + 하드웨어 보조키 상태를 정규 단축키 문자열로 변환"""
    scan = getattr(event, "scan_code", 0) or 0
    name = (getattr(event, "name", "") or "").lower().strip()

    if scan in MODIFIER_SCAN_CODES or name in MODIFIER_KEY_NAMES:
        return None
    if scan == 1 or name == "esc":
        return "esc"

    is_kp = bool(getattr(event, "is_keypad", False))
    key = None

    # 넘패드가 아닌 일반 화살표/Insert/Delete 등 확장키와 넘패드 구분
    if scan in (71, 72, 73, 75, 76, 77, 79, 80, 81, 82, 83):
        if is_kp:
            key = SCAN_CODE_TO_KEY.get(scan)
        else:
            ext_map = {
                71: "home", 72: "up", 73: "pageup",
                75: "left", 77: "right",
                79: "end", 80: "down", 81: "pagedown",
                82: "insert", 83: "delete",
            }
            key = ext_map.get(scan)
    elif scan in SCAN_CODE_TO_KEY:
        key = SCAN_CODE_TO_KEY[scan]
    elif name:
        if name in ("`", "grave", "~", "asciitilde"):
            key = "`"
        elif name in ("up", "down", "left", "right", "home", "end", "page up", "page down", "insert", "delete", "space", "tab", "enter", "backspace"):
            key = name.replace(" ", "")
        elif len(name) == 1 and name.isascii():
            key = name.lower()

    if not key:
        return None

    mods = []
    if is_ctrl:
        mods.append("ctrl")
    if is_alt:
        mods.append("alt")
    if is_shift:
        mods.append("shift")
    return normalize_hotkey_string("+".join(mods + [key]))

# 애슐리 퀸즈 (ASHLEY QUEENS) 기본 선발 타순 (1번 ~ 9번)
DEFAULT_LINEUP = [
    "백찬하",
    "이정학",
    "김상훈",
    "이유준",
    "김진욱",
    "김범진",
    "정승찬",
    "김민석",
    "이건하"
]

# 포지션 리스트
DEFAULT_POSITIONS = ["LF", "CF", "1B", "DH", "SS", "RF", "C", "3B", "2B"]
AVAILABLE_POSITIONS = ["LF", "CF", "RF", "1B", "2B", "3B", "SS", "C", "DH"]
PITCHER_POSITIONS = ["SP", "RP", "CP"]

POSITION_ROLES = {
    "LF": "좌익수",
    "CF": "중견수",
    "RF": "우익수",
    "1B": "1루수",
    "2B": "2루수",
    "3B": "3루수",
    "SS": "유격수",
    "C": "포수",
    "DH": "지명타자",
    "IF": "내야수",
    "OF": "외야수",
    "SP": "선발투수",
    "RP": "불펜투수",
    "CP": "마무리투수"
}

# 동적 선수단 로스터 (config/roster.json 및 profiles/·music/ 폴더 스캔으로 자동 구성)
PLAYER_ROSTER = {}


def parse_profile_filename(fname: str):
    """프로필 사진 파일명 파싱:
    - {등번호}_{이름}_투수.png -> (이름, 등번호, True)
    - {등번호}_{이름}.png      -> (이름, 등번호, False)
    - 투수_{이름}.png          -> (이름, "", True)
    """
    base, ext = os.path.splitext(fname)
    if ext.lower() not in (".png", ".jpg", ".jpeg"):
        return None
    parts = [p.strip() for p in base.split("_") if p.strip()]
    if not parts:
        return None

    # 패턴 1: 등번호_이름_투수 (예: 99_류현진_투수.png, 33_오동환_투수.png)
    if len(parts) >= 3 and parts[-1] == "투수":
        num = parts[0] if parts[0].isdigit() else ""
        name = "_".join(parts[1:-1]) if num else "_".join(parts[:-1])
        if name == "이제임스":
            name = "제임스"
        return (name, num, True)

    # 패턴 2: 투수_이름 (구형 호환)
    if len(parts) >= 2 and parts[0] == "투수":
        name = "_".join(parts[1:])
        if name == "이제임스":
            name = "제임스"
        return (name, "", True)

    # 패턴 3: 등번호_이름 (예: 8_노시환.png, 25_백찬하.png)
    if len(parts) >= 2 and parts[0].isdigit():
        num = parts[0]
        name = "_".join(parts[1:])
        if name == "이제임스":
            name = "제임스"
        return (name, num, False)

    return None


def parse_music_filename(fname: str):
    """음원 파일명 파싱:
    - {등번호}_{이름}_투수_등장곡.mp3 / {등번호}_{이름}_투수.mp3 -> (이름, 등번호, True, 'pitcher_walkup')
    - {등번호}_{이름}_등장곡.mp3 -> (이름, 등번호, False, 'walkup')
    - {등번호}_{이름}_응원가.mp3 -> (이름, 등번호, False, 'cheer')
    - 구형 호환: 투수_{이름}_등장곡.mp3 / {이름}_등장곡.mp3 / {이름}_응원가.mp3
    """
    base, ext = os.path.splitext(fname)
    if ext.lower() != ".mp3":
        return None
    parts = [p.strip() for p in base.split("_") if p.strip()]
    if len(parts) < 2:
        return None

    # 신규 형식: 등번호로 시작
    if parts[0].isdigit():
        num = parts[0]
        rest = parts[1:]
        # 등번호_이름_투수_등장곡 / 등번호_이름_투수
        if "투수" in rest:
            t_idx = rest.index("투수")
            name = "_".join(rest[:t_idx]).strip()
            if name == "이제임스":
                name = "제임스"
            if name:
                return (name, num, True, "pitcher_walkup")
        # 등번호_이름_등장곡
        if rest[-1] == "등장곡" and len(rest) >= 2:
            name = "_".join(rest[:-1]).strip()
            if name:
                return (name, num, False, "walkup")
        # 등번호_이름_응원가
        if rest[-1] == "응원가" and len(rest) >= 2:
            name = "_".join(rest[:-1]).strip()
            if name:
                return (name, num, False, "cheer")
        return None

    # 구형 호환: 투수_이름_등장곡
    if parts[0] == "투수" and len(parts) >= 2:
        name = parts[1] if parts[-1] == "등장곡" else "_".join(parts[1:])
        if name == "이제임스":
            name = "제임스"
        return (name, "", True, "pitcher_walkup")

    # 구형 호환: 이름_등장곡 / 이름_응원가
    if parts[-1] == "등장곡":
        name = "_".join(parts[:-1])
        return (name, "", False, "walkup")
    if parts[-1] == "응원가":
        name = "_".join(parts[:-1])
        return (name, "", False, "cheer")

    return None


def resolve_team_logo_path() -> str:
    lp = ACTIVE_TEAM_CONFIG.get("logo_path", "assets/team_logo.png")
    if lp and os.path.isfile(lp):
        return lp
    rel1 = os.path.join(PROJECT_ROOT, lp) if lp else ""
    if rel1 and os.path.isfile(rel1):
        return rel1
    rel2 = os.path.join(ASSETS_DIR, os.path.basename(lp)) if lp else ""
    if rel2 and os.path.isfile(rel2):
        return rel2
    fallback = os.path.join(ASSETS_DIR, "team_logo.png")
    return fallback if os.path.isfile(fallback) else ""


def get_active_theme() -> dict:
    preset = ACTIVE_TEAM_CONFIG.get("theme_preset", "애슐리 퍼플 (보라/골드)")
    return THEME_PRESETS.get(preset, THEME_PRESETS["애슐리 퍼플 (보라/골드)"])


def get_player_meta(name: str):
    clean = name.strip()
    if clean == "이제임스":
        clean = "제임스"
    entry = PLAYER_ROSTER.get(clean)
    if not entry:
        return {"num": "--", "pos": "DH", "pos_full": "DH", "role": "선수", "is_pitcher": False}
    num = entry.get("num", "--")
    if num == "" or num is None:
        num = "--"
    is_p = bool(entry.get("is_pitcher", False))
    pos1 = entry.get("pos1") or entry.get("pos") or ("RP" if is_p else "DH")
    pos2 = entry.get("pos2", "")
    pos_full = f"{pos1}/{pos2}" if pos2 else pos1
    role = POSITION_ROLES.get(pos1, "투수" if is_p else "야수")
    return {"num": num, "pos": pos1, "pos_full": pos_full, "role": role, "is_pitcher": is_p}


def extract_id3_album_art(mp3_path: str):
    if not mp3_path or not os.path.isfile(mp3_path):
        return None
    try:
        with open(mp3_path, "rb") as f:
            header = f.read(10)
            if header[:3] != b"ID3":
                return None
            version = header[3]
            size = ((header[6] & 0x7F) << 21) | ((header[7] & 0x7F) << 14) | ((header[8] & 0x7F) << 7) | (header[9] & 0x7F)
            tag_data = f.read(size)
            pos = 0
            while pos < len(tag_data) - 10:
                frame_id = tag_data[pos : pos + 4]
                if frame_id == b"\x00\x00\x00\x00":
                    break
                if version == 4:
                    frame_size = ((tag_data[pos + 4] & 0x7F) << 21) | ((tag_data[pos + 5] & 0x7F) << 14) | ((tag_data[pos + 6] & 0x7F) << 7) | (tag_data[pos + 7] & 0x7F)
                else:
                    frame_size = int.from_bytes(tag_data[pos + 4 : pos + 8], byteorder="big")
                pos += 10
                frame_data = tag_data[pos : pos + frame_size]
                pos += frame_size
                if frame_id == b"APIC":
                    enc = frame_data[0]
                    mime_end = frame_data.find(b"\x00", 1)
                    desc_start = mime_end + 2
                    if enc in (1, 2):
                        desc_end = frame_data.find(b"\x00\x00", desc_start)
                        if desc_end % 2 != desc_start % 2:
                            desc_end = frame_data.find(b"\x00\x00", desc_end + 1)
                        pic_data = frame_data[desc_end + 2 :]
                    else:
                        desc_end = frame_data.find(b"\x00", desc_start)
                        pic_data = frame_data[desc_end + 1 :]
                    return Image.open(io.BytesIO(pic_data))
    except Exception as e:
        print(f"[앨범아트 추출 에러 - {mp3_path}]: {e}")
    return None


def find_player_image(folder: str, name: str, is_pitcher: bool = False) -> Image.Image | None:
    """선수의 이미지(profiles 폴더 {등번호}_{이름}[_투수] / 앨범아트 / 커스텀 이미지)를 탐색하여 반환"""
    clean_name = name.strip()
    if clean_name == "이제임스":
        clean_name = "제임스"

    # 0. 스캔된 프로필 맵 최우선 조회 (등번호_이름.png / 등번호_이름_투수.png)
    mapped_img = SCANNED_PROFILE_MAP.get(clean_name)
    if mapped_img and os.path.isfile(mapped_img):
        try:
            img = Image.open(mapped_img)
            img.load()
            return img
        except Exception as e:
            print(f"[프로필 로드 예외 - {mapped_img}]: {e}")

    meta = get_player_meta(clean_name)
    num = str(meta.get("num", "")).strip()

    # 1. 탐색할 프로필 디렉토리 후보군
    candidate_dirs = [PROFILES_DIR]
    if folder and os.path.isdir(folder):
        candidate_dirs.append(folder)
        parent = os.path.dirname(folder)
        candidate_dirs.append(os.path.join(parent, "profiles"))
        candidate_dirs.append(os.path.join(parent, "맴버프로필"))
        candidate_dirs.append(os.path.join(parent, "멤버프로필"))
    candidate_dirs.append(ASSETS_DIR)

    seen_dirs = set()
    uniq_dirs = []
    for d in candidate_dirs:
        norm_d = os.path.normpath(d).lower() if d else ""
        if norm_d and norm_d not in seen_dirs and os.path.isdir(d):
            seen_dirs.add(norm_d)
            uniq_dirs.append(d)

    # 2. 탐색할 파일명 후보군
    candidate_names = []
    if num and num != "--":
        for ext in (".png", ".jpg", ".jpeg", ".PNG", ".JPG"):
            if is_pitcher:
                candidate_names.append(f"{num}_{clean_name}_투수{ext}")
            candidate_names.append(f"{num}_{clean_name}{ext}")
            candidate_names.append(f"{num}{ext}")

    for ext in (".png", ".jpg", ".jpeg", ".PNG", ".JPG"):
        if is_pitcher:
            candidate_names.append(f"투수_{clean_name}{ext}")
            candidate_names.append(f"{clean_name}_투수{ext}")
        candidate_names.append(f"{clean_name}{ext}")

    for cdir in uniq_dirs:
        for cname in candidate_names:
            cpath = os.path.join(cdir, cname)
            if os.path.isfile(cpath):
                try:
                    img = Image.open(cpath)
                    img.load()
                    return img
                except Exception as e:
                    print(f"[이미지 로드 예외 - {cpath}]: {e}")

    # 3. 스캔된 MP3 파일 내 ID3 앨범아트 추출
    audio_entry = SCANNED_AUDIO_MAP.get(clean_name, {})
    mp3_candidates = []
    if is_pitcher:
        if audio_entry.get("pitcher_walkup"):
            mp3_candidates.append(audio_entry["pitcher_walkup"])
        if folder:
            mp3_candidates.append(os.path.join(folder, f"투수_{clean_name}_등장곡.mp3"))
    else:
        if audio_entry.get("walkup"):
            mp3_candidates.append(audio_entry["walkup"])
        if audio_entry.get("cheer"):
            mp3_candidates.append(audio_entry["cheer"])
        if folder:
            mp3_candidates.append(os.path.join(folder, f"{clean_name}_등장곡.mp3"))
            mp3_candidates.append(os.path.join(folder, f"{clean_name}_응원가.mp3"))

    for mp3_path in mp3_candidates:
        if mp3_path and os.path.isfile(mp3_path):
            art = extract_id3_album_art(mp3_path)
            if art:
                return art

    return None


def get_pitcher_photo(folder: str, name: str, target_size=(72, 72)) -> Image.Image:
    """선발/불펜 투수 카드용 썸네일 사진 (72x72)"""
    clean_name = "제임스" if name.strip() == "이제임스" else name.strip()
    pil_img = find_player_image(folder, clean_name, is_pitcher=True)

    if pil_img:
        try:
            return ImageOps.fit(pil_img, target_size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
        except Exception:
            return pil_img.resize(target_size, Image.Resampling.LANCZOS)

    # 기본 플레이스홀더
    pil_img = Image.new("RGB", target_size, color="#230d3d")
    draw = ImageDraw.Draw(pil_img)
    draw.rectangle([0, 0, target_size[0] - 1, target_size[1] - 1], outline="#ffd166", width=2)
    draw.text((10, 24), f"⚾ {clean_name}", fill="#ffffff")
    return pil_img


def get_player_spotlight_image(folder: str, name: str, is_pitcher: bool = False, target_size=(240, 320)) -> Image.Image:
    """중앙 전광판 스포트라이트용 3:4 세로 비율 이미지 (240x320)"""
    clean_name = "제임스" if name.strip() == "이제임스" else name.strip()
    pil_img = find_player_image(folder, clean_name, is_pitcher=is_pitcher)

    if pil_img:
        try:
            return ImageOps.fit(pil_img, target_size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.4))
        except Exception:
            return pil_img.resize(target_size, Image.Resampling.LANCZOS)

    # 앨범아트 및 프로필 미등록 시 애슐리 퀸즈 대형 전광판 그래픽 카드 플레이스홀더 (3:4 비율)
    w, h = target_size
    card = Image.new("RGBA", (w, h), color=(24, 10, 42, 255))
    draw = ImageDraw.Draw(card)

    draw.rectangle([0, 0, w - 1, h - 1], outline=(255, 209, 102, 255), width=2)

    logo_path = resolve_team_logo_path()
    if logo_path and os.path.exists(logo_path):
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo_w = int(w * 0.82)
            logo_h = int(logo_w * (logo.height / logo.width))
            if logo_h > h * 0.68:
                logo_h = int(h * 0.68)
                logo_w = int(logo_h * (logo.width / logo.height))
            logo_resized = logo.resize((logo_w, logo_h), Image.Resampling.LANCZOS)
            offset_x = (w - logo_w) // 2
            offset_y = 15
            card.paste(logo_resized, (offset_x, offset_y), logo_resized)
        except Exception as e:
            print(f"[로고 로드 실패]: {e}")

    # 카드 하단 골드 테두리 정보 바
    draw.rectangle([8, h - 44, w - 8, h - 8], fill=(45, 18, 77, 255), outline=(255, 209, 102, 200), width=1)

    meta = get_player_meta(name)
    pos_tag = f"#{meta['num']} {meta['pos_full']}"

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 13)
        font_team = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 11)
    except Exception:
        font = ImageFont.load_default()
        font_team = font

    team_short = ACTIVE_TEAM_CONFIG.get("team_kor", "TEAM")[:4]
    draw.text((14, h - 37), pos_tag, fill=(255, 209, 102, 255), font=font)
    draw.text((w - 58, h - 35), team_short, fill=(100, 223, 223, 255), font=font_team)

    return card


def generate_compact_diamond(field_map: dict, active_batter: str = "", active_pitcher: str = "", size=(270, 210)) -> Image.Image:
    """스포트라이트 우측 하단에 배치될 야구장 다이아몬드 수비 그래픽 (기본 270x210, 가변 크기 지원)"""
    base_w, base_h = 270, 210
    w, h = base_w, base_h
    img = Image.new("RGBA", (w, h), (18, 8, 32, 255))
    draw = ImageDraw.Draw(img)

    # 골드 테두리
    draw.rectangle([0, 0, w - 1, h - 1], outline=(255, 209, 102, 180), width=1)

    line_col = (243, 156, 18, 255)
    foul_col = (255, 209, 102, 200)

    # 외야 펜스 호
    draw.arc([14, 8, w - 14, h + 14], start=198, end=342, fill=line_col, width=2)

    # 파울 라인
    home_x, home_y = w // 2, h - 34
    draw.line([(home_x, home_y), (22, 65)], fill=foul_col, width=2)
    draw.line([(home_x, home_y), (w - 22, 65)], fill=foul_col, width=2)

    # 내야 흙 경계
    draw.arc([w // 2 - 65, h // 2 - 32, w // 2 + 65, h - 20], start=205, end=335, fill=line_col, width=1)

    # 베이스 계산
    d_size = 38
    b1_x, b1_y = home_x + d_size, home_y - d_size + 3
    b2_x, b2_y = home_x, home_y - 2 * d_size + 7
    b3_x, b3_y = home_x - d_size, home_y - d_size + 3
    mound_x, mound_y = home_x, home_y - d_size + 4

    # 베이스 경로
    draw.line([(home_x, home_y), (b1_x, b1_y), (b2_x, b2_y), (b3_x, b3_y), (home_x, home_y)], fill=line_col, width=2)
    draw.ellipse([mound_x - 10, mound_y - 10, mound_x + 10, mound_y + 10], outline=line_col, width=1)
    draw.ellipse([mound_x - 3, mound_y - 3, mound_x + 3, mound_y + 3], fill=(230, 126, 34, 255))

    def draw_base(cx, cy, r=3):
        draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=(255, 255, 255, 255))

    draw_base(b1_x, b1_y)
    draw_base(b2_x, b2_y)
    draw_base(b3_x, b3_y)
    draw.polygon([(home_x - 3, home_y - 2), (home_x + 3, home_y - 2), (home_x + 4, home_y + 2), (home_x, home_y + 5), (home_x - 4, home_y + 2)], fill=(255, 255, 255, 255))

    pos_coords = {
        "CF": (home_x, 16),
        "LF": (48, 36),
        "RF": (w - 48, 36),
        "SS": (home_x - 34, b2_y + 4),
        "2B": (home_x + 34, b2_y + 4),
        "3B": (b3_x - 20, b3_y + 2),
        "1B": (b1_x + 20, b1_y + 2),
        "P":  (mound_x, mound_y - 13),
        "C":  (home_x, home_y + 12),
        "DH": (28, h - 14)
    }

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 11)
    except Exception:
        font = ImageFont.load_default()

    for pos, (x, y) in pos_coords.items():
        name = field_map.get(pos, pos)
        is_highlight = (name == active_batter or name == active_pitcher)
        fill_col = (255, 209, 102, 255) if is_highlight else (255, 255, 255, 255)
        bbox = draw.textbbox((0, 0), name, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.text((x - tw // 2 + 1, y - th // 2 + 1), name, fill=(0, 0, 0, 255), font=font)
        draw.text((x - tw // 2, y - th // 2), name, fill=fill_col, font=font)

    if size != (base_w, base_h) and size[0] > 10 and size[1] > 10:
        img = img.resize(size, Image.Resampling.LANCZOS)

    return img


# ====================================================================
# [프로세스 및 윈도우 포커스 감지 유틸리티]
# ====================================================================
def is_process_focused(target_process_name: str) -> bool:
    if not target_process_name:
        return True
    
    target = target_process_name.lower().strip()
    if not target.endswith(".exe"):
        target += ".exe"

    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return True
        res = win32process.GetWindowThreadProcessId(hwnd)
        if not res or len(res) < 2:
            return True
        pid = res[1]
        if pid <= 0:
            return True

        # 1. 본 응원가 프로그램 창에 포커스가 있는 경우에도 항상 단축키 허용
        if pid == os.getpid():
            return True

        # 2. 지정된 게임 프로세스 검사
        try:
            if psutil.pid_exists(pid):
                proc = psutil.Process(pid)
                if proc.name().lower() == target:
                    return True
        except Exception:
            pass

        # 3. 윈도우 타이틀 키워드로도 게임 여부 검사 (권한 제한 또는 전체화면 모드 대비)
        try:
            title = win32gui.GetWindowText(hwnd).lower()
            if "super mega baseball" in title or "smb4" in title or "ashley queens" in title:
                return True
        except Exception:
            pass

        return False
    except Exception:
        return True


def get_game_status_text(target_process_name: str) -> tuple[str, str]:
    target = target_process_name.lower().strip()
    if not target.endswith(".exe"):
        target += ".exe"

    is_running = False
    try:
        for p in psutil.process_iter(['name']):
            try:
                if p.info['name'] and p.info['name'].lower() == target:
                    is_running = True
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception:
        pass

    if not is_running:
        return "게임 미실행", "#95a5a6"
    
    if is_process_focused(target_process_name):
        return "게임 활성화 (포커스됨)", "#2ecc71"
    else:
        return "게임 실행 중 (백그라운드)", "#ffd166"


# ====================================================================
# [방송국급 크로스페이드 오디오 엔진 (Sound & Channel 기반)]
# ====================================================================
class AudioEngine:
    def __init__(self, status_callback=None):
        self.status_callback = status_callback
        self.lock = threading.Lock()
        self.master_volume = 0.8
        self.sound_cache = {}

        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=2048)
            pygame.mixer.set_num_channels(8)
            self.channel_a = pygame.mixer.Channel(0)
            self.channel_b = pygame.mixer.Channel(1)
            self.active_channel_is_a = False
            self.set_volume(self.master_volume)
        except Exception as e:
            print(f"[오디오 엔진 초기화 실패]: {e}")

        self.current_sequence_id = 0
        self.current_stop_event = threading.Event()
        self.play_thread = None
        self.is_playing = False

    def get_sound(self, path: str):
        if not path or not os.path.isfile(path):
            return None
        if path not in self.sound_cache:
            try:
                self.sound_cache[path] = pygame.mixer.Sound(path)
            except Exception as e:
                print(f"[사운드 로드 오류 - {path}]: {e}")
                return None
        return self.sound_cache[path]

    def set_volume(self, volume: float):
        self.master_volume = max(0.0, min(1.0, volume))
        try:
            self.channel_a.set_volume(self.master_volume)
            self.channel_b.set_volume(self.master_volume)
        except Exception:
            pass

    def update_status(self, message: str, level: str = "info"):
        if self.status_callback:
            self.status_callback(message, level)

    def stop(self, reason: str = "즉시 정지"):
        with self.lock:
            self.current_sequence_id += 1
            self.current_stop_event.set()
            try:
                self.channel_a.stop()
                self.channel_b.stop()
            except Exception:
                pass
            self.is_playing = False
        self.update_status(f"⏹️ [{reason}] 대기 중", level="stopped")

    def fadeout(self, duration_ms: int = 1500, reason: str = "페이드아웃 정지"):
        with self.lock:
            self.current_sequence_id += 1
            self.current_stop_event.set()
            try:
                self.channel_a.fadeout(duration_ms)
                self.channel_b.fadeout(duration_ms)
            except Exception:
                pass
            self.is_playing = False
        self.update_status(f"🔴 [{reason}] 소리를 줄이며 종료 중...", level="stopped")

    def play_batter_sequence(self, slot_num: int, player_name: str, walkup_file: str, cheer_file: str, crossfade_ms: int = 1000, cheer_only: bool = False):
        with self.lock:
            self.current_sequence_id += 1
            seq_id = self.current_sequence_id
            self.current_stop_event.set()
            self.current_stop_event = threading.Event()
            stop_event = self.current_stop_event

            old_channel = self.channel_a if self.active_channel_is_a else self.channel_b
            new_channel = self.channel_b if self.active_channel_is_a else self.channel_a
            self.active_channel_is_a = not self.active_channel_is_a

            try:
                old_channel.fadeout(crossfade_ms)
            except Exception:
                pass

        self.play_thread = threading.Thread(
            target=self._run_sequence_worker,
            args=(seq_id, stop_event, slot_num, player_name, walkup_file, cheer_file, crossfade_ms, cheer_only, new_channel),
            daemon=True
        )
        self.play_thread.start()

    def _run_sequence_worker(self, seq_id, stop_event, slot_num, player_name, walkup_file, cheer_file, crossfade_ms, cheer_only, channel):
        disp_name = f"{slot_num}번 {player_name}" if slot_num > 0 else player_name

        try:
            self.is_playing = True

            if not cheer_only and walkup_file and os.path.isfile(walkup_file):
                walkup_sound = self.get_sound(walkup_file)
                if walkup_sound is None:
                    self.update_status(f"⚠️ [{disp_name}] 등장곡 로드 실패", level="warning")
                else:
                    self.update_status(f"🎵 [{disp_name}] 등장곡 재생 중... (1.0s 교차전환)", level="walkup")
                    channel.play(walkup_sound, fade_ms=crossfade_ms)

                    while channel.get_busy():
                        if stop_event.is_set() or self.current_sequence_id != seq_id:
                            return
                        time.sleep(0.03)

                    if stop_event.is_set() or self.current_sequence_id != seq_id:
                        return

                    if cheer_file and os.path.isfile(cheer_file):
                        self.update_status(f"⏳ [{disp_name}] 1초 대기 후 응원가 시작...", level="waiting")
                        for _ in range(20):
                            if stop_event.is_set() or self.current_sequence_id != seq_id:
                                return
                            time.sleep(0.05)

            if cheer_file and os.path.isfile(cheer_file):
                cheer_sound = self.get_sound(cheer_file)
                if cheer_sound is None:
                    self.update_status(f"⚠️ [{disp_name}] 응원가 로드 실패", level="warning")
                    return

                if cheer_only:
                    self.update_status(f"🎺 [{disp_name}] 응원가 즉시 재생 중...", level="cheer")
                    channel.play(cheer_sound, fade_ms=crossfade_ms)
                else:
                    self.update_status(f"🎺 [{disp_name}] 응원가 재생 시작!", level="cheer")
                    channel.play(cheer_sound)

                while channel.get_busy():
                    if stop_event.is_set() or self.current_sequence_id != seq_id:
                        return
                    time.sleep(0.03)

                if stop_event.is_set() or self.current_sequence_id != seq_id:
                    return

            self.update_status(f"✅ [{disp_name}] 재생 완료 (대기 중)", level="idle")

        except Exception as e:
            self.update_status(f"❌ 오디오 재생 실패: {e}", level="error")
        finally:
            if self.current_sequence_id == seq_id:
                self.is_playing = False


# ====================================================================
# [메인 GUI: 애슐리 퀸즈 KBO 전광판 플레이어 (CustomTkinter 와이드 1380x880)]
# ====================================================================
class SMB4CheerPlayerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # 팀 설정(team.json) 및 선수단 로스터(roster.json) 선행 로드
        self._load_team_config()
        self._load_roster()

        # 전광판 와이드 창 설정 (기본 1380x880, 자유로운 축소/확대 지원: 최소 380x260)
        mode_tag = " [DEV MODE]" if DEV_MODE else ""
        team_title = ACTIVE_TEAM_CONFIG.get("team_name", "ASHLEY QUEENS")
        self.title(f"{team_title} - KBO 전광판 응원가 플레이어 v{APP_VERSION}{mode_tag}")
        dev_log("BOOT", f"App started (v{APP_VERSION}, DEV_MODE={DEV_MODE}, ROOT={PROJECT_ROOT}, CONFIG={CONFIG_DIR})")
        init_w = min(1380, max(960, self.winfo_screenwidth() - 60))
        init_h = min(880, max(640, self.winfo_screenheight() - 90))
        self.geometry(f"{init_w}x{init_h}")
        self.minsize(380, 260)
        self.resizable(True, True)
        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=get_active_theme()["bg_main"])

        # 실행 및 반응형 창 크기 조절 상태 변수
        self._running = True
        self._last_game_status = (None, None)
        self._last_win_w = 0
        self._last_win_h = 0
        self._resize_timer_id = None
        self._current_photo_size = (240, 320)
        self._current_diamond_size = (270, 210)
        self._current_name_font_size = 52
        self._layout_flags = {}

        # 설정 및 상태 변수
        self.audio_dir_var = tk.StringVar(value=DEFAULT_AUDIO_DIR)
        self.process_name_var = tk.StringVar(value=TARGET_PROCESS_NAME)
        self.focus_check_var = tk.BooleanVar(value=True)
        # 백그라운드 스레드(키보드 훅, 게임 상태 감시)에서 안전하게 읽을 수 있는 스레드-세이프 캐시
        self._focus_check_cached = True
        self._target_proc_cached = TARGET_PROCESS_NAME
        self.focus_check_var.trace_add("write", lambda *_: setattr(self, "_focus_check_cached", bool(self.focus_check_var.get())))
        self.process_name_var.trace_add("write", lambda *_: setattr(self, "_target_proc_cached", self.process_name_var.get().strip()))

        # 1~9번 슬롯 위젯 참조
        self.slot_frames = []         # 1~9번 슬롯 행 프레임
        self.slot_order_labels = []   # 1~9번 타순 번호 라벨
        self.slot_num_labels = []     # 1~9번 등번호 라벨
        self.slot_pos_menus = []      # 1~9번 포지션 선택 드롭다운
        self.slot_cards = []          # 1~9번 선수 카드 프레임
        self.slot_name_labels = []    # 1~9번 선수 이름 라벨
        self.slot_badges = []         # 1~9번 (등장곡배지, 응원가배지)
        self.slot_players = [""] * 9  # 1~9번 현재 선수 이름 리스트
        self.slot_positions = list(DEFAULT_POSITIONS) # 1~9번 각 타순별 포지션 리스트
        self.current_batter_index = 0 # 현재 타순 인덱스 (1~9, 0은 미지정)

        # 디바운스 타임스탬프
        self.last_next_hotkey_time = 0.0
        self.last_next_cheer_hotkey_time = 0.0
        self.last_pitcher_hotkey_time = 0.0
        self.last_hotkey_time = 0.0

        # 보유 선수 명단
        self.all_available_players = set()
        self.all_available_pitchers = set()
        self.current_pitcher = "권영호"  # 기본 선발투수
        self.starter_widgets = {}

        # 드래그 & 드롭 상태 관리 변수
        self.drag_window = None
        self.dragged_player = None
        self.drag_source_slot = None

        # 현재 전광판 스포트라이트(썸네일) 상태 및 5초 자동 투수 복귀 타이머 ID
        self.current_spotlight_player = "백찬하"
        self.current_spotlight_is_pitcher = False
        self.pitcher_revert_timer_id = None

        # 사용자 정의 단축키 맵 및 설정 창 상태
        self.hotkeys = dict(DEFAULT_HOTKEYS)
        self._hotkey_lookup = {}
        self._capturing_hotkey_callback = None
        self._hotkey_settings_win = None
        self._hotkey_settings_open = False

        # 오디오 엔진 인스턴스
        self.audio_engine = AudioEngine(status_callback=self.on_audio_status_update)

        # UI 위젯 구성
        self._create_ui()

        # 단축키 환경설정 로드 (hotkeys.json) 및 UI 라벨 반영
        self._load_hotkeys()

        # 음원/프로필 폴더 자동 스캔 & 라인업 초기화 & 테마 반영
        self._refresh_available_players()
        self._load_or_init_lineup()
        self._refresh_hotkey_ui_labels()
        self._apply_team_and_theme()

        # 글로벌 단축키 등록
        self._register_global_hotkeys()

        # 창 크기 변경 이벤트 바인딩 (창 이동 시 무시, 크기 조절 시 90ms 디바운스 적용)
        self.bind("<Configure>", self._on_window_configure)

        # 백그라운드 게임 상태 감시 스레드 시작 (메인 UI 스레드 블로킹 제거)
        self._start_game_status_monitor()

        # 윈도우 종료 이벤트 핸들러
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

    # ----------------------------------------------------------------
    # UI 위젯 배치 (전광판 와이드 레이아웃)
    # ----------------------------------------------------------------
    def _create_ui(self):
        # 1. 최상단 전광판 시그니처 헤더 바
        self.header_frame = ctk.CTkFrame(self, corner_radius=10, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        self.header_frame.pack(side="top", fill="x", padx=14, pady=(8, 2))
        header_frame = self.header_frame

        # 로고 이미지 로드 및 헤더 타이틀
        header_left = ctk.CTkFrame(header_frame, fg_color="transparent")
        header_left.pack(side="left", padx=12, pady=6)

        self.lbl_logo = None
        logo_path = os.path.join(ASSETS_DIR, "team_logo.png")
        if os.path.exists(logo_path):
            try:
                pil_logo = Image.open(logo_path).convert("RGBA").resize((52, 46), Image.Resampling.LANCZOS)
                self.team_logo_ctk = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(52, 46))
                self.lbl_logo = ctk.CTkLabel(header_left, image=self.team_logo_ctk, text="")
                self.lbl_logo.pack(side="left", padx=(0, 10))
            except Exception:
                pass

        self.title_box = ctk.CTkFrame(header_left, fg_color="transparent")
        self.title_box.pack(side="left")

        self.title_label = ctk.CTkLabel(
            self.title_box,
            text="👑 ASHLEY QUEENS",
            font=ctk.CTkFont(family="Malgun Gothic", size=20, weight="bold"),
            text_color="#ffd166"
        )
        self.title_label.pack(anchor="w")

        self.subtitle_label = ctk.CTkLabel(
            self.title_box,
            text="애슐리 퀸즈 KBO 전광판 라이브 응원 플레이어",
            font=ctk.CTkFont(family="Malgun Gothic", size=11),
            text_color="#b8a7d1"
        )
        self.subtitle_label.pack(anchor="w")

        # 헤더 중앙: 게임 상태 배지
        self.header_center = ctk.CTkFrame(header_frame, fg_color="transparent")
        self.header_center.pack(side="left", expand=True)

        self.game_status_badge = ctk.CTkLabel(
            self.header_center,
            text="🎮 게임 상태 확인 중...",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            text_color="#ffd166"
        )
        self.game_status_badge.pack(side="left", padx=10)

        # 헤더 우측: 볼륨 조절 슬라이더
        self.volume_frame = ctk.CTkFrame(header_frame, fg_color="transparent")
        self.volume_frame.pack(side="right", padx=15, pady=6)

        self.volume_label = ctk.CTkLabel(
            self.volume_frame,
            text="🔊 볼륨: 80%",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            text_color="#ffd166"
        )
        self.volume_label.pack(side="left", padx=(0, 10))

        self.volume_slider = ctk.CTkSlider(
            self.volume_frame,
            from_=0,
            to=100,
            number_of_steps=100,
            width=130,
            button_color="#ffd166",
            button_hover_color="#ffe49e",
            progress_color="#9d4edd",
            command=self._on_volume_change
        )
        self.volume_slider.set(80)
        self.volume_slider.pack(side="left")

        self.header_hotkey_btn = ctk.CTkButton(
            self.volume_frame,
            text="⚙️ 환경설정",
            width=82,
            height=26,
            fg_color="#3c1864",
            hover_color="#7b2cbf",
            border_width=1,
            border_color="#ffd166",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            command=self.open_settings_dialog
        )
        self.header_hotkey_btn.pack(side="left", padx=(10, 0))

        if DEV_MODE:
            self.dev_console_btn = ctk.CTkButton(
                self.volume_frame,
                text="🛠️ DEV",
                width=58,
                height=26,
                fg_color="#9b2226",
                hover_color="#ae2012",
                border_width=1,
                border_color="#ffd166",
                font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                command=self.open_dev_console
            )
            self.dev_console_btn.pack(side="left", padx=(6, 0))

        # 헤더 하단 고급스러운 금색 장식 구분선 (Gold Line)
        self.gold_line_top = ctk.CTkFrame(self, height=2, fg_color="#ffd166")
        self.gold_line_top.pack(side="top", fill="x", padx=14, pady=(2, 6))

        # 하단 컨테이너를 먼저 side="bottom"으로 예약하여 창 축소/복원 시 항상 하단에 안정적으로 배치
        self.bottom_container = ctk.CTkFrame(self, corner_radius=10, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        self.bottom_container.pack(side="bottom", fill="x", padx=14, pady=(2, 6))

        # -------------------------------------------------------------
        # 2. 메인 전광판 바디 (좌: 라인업 / 중: 스코어보드+다이아몬드 / 우: 선발 로테이션)
        # -------------------------------------------------------------
        self.body_container = ctk.CTkFrame(self, fg_color="transparent")
        self.body_container.pack(side="top", fill="both", expand=True, padx=14, pady=2)
        body_container = self.body_container

        # [좌측 열: 선발 라인업 1번 ~ 9번]
        self.lineup_outer = ctk.CTkFrame(body_container, width=435, corner_radius=10, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        self.lineup_outer.pack(side="left", fill="y", padx=(0, 6), pady=2)
        self.lineup_outer.pack_propagate(False)
        lineup_outer = self.lineup_outer

        lineup_header = ctk.CTkFrame(lineup_outer, fg_color="transparent")
        lineup_header.pack(fill="x", padx=10, pady=(8, 4))

        lineup_title = ctk.CTkLabel(
            lineup_header,
            text="📋 선발 라인업 (1~9번 타순)",
            font=ctk.CTkFont(family="Malgun Gothic", size=13, weight="bold"),
            text_color="#ffd166"
        )
        lineup_title.pack(side="left")

        self.lineup_tip = ctk.CTkLabel(
            lineup_header,
            text="※ 드래그: 타순교체 | 포지션 변경가능",
            font=ctk.CTkFont(family="Malgun Gothic", size=10),
            text_color="#9d8bb7"
        )
        self.lineup_tip.pack(side="right")

        # 1~9번 슬롯 생성 (빈틈없이 세로 전체를 꽉 채우도록 uniform grid 9분할 적용)
        slots_container = ctk.CTkFrame(lineup_outer, fg_color="transparent")
        slots_container.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        for r in range(9):
            slots_container.grid_rowconfigure(r, weight=1, uniform="lineup_slot")
        slots_container.grid_columnconfigure(0, weight=1)

        for i in range(1, 10):
            row_frame = ctk.CTkFrame(
                slots_container,
                corner_radius=6,
                fg_color="#24103d" if i % 2 == 1 else "#1e0c33",
                border_width=1,
                border_color="#3c1864"
            )
            row_frame.grid(row=i - 1, column=0, sticky="nsew", padx=1, pady=2)

            order_badge = ctk.CTkLabel(
                row_frame,
                text=f"{i}번 [Alt+{i}]",
                font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                width=70,
                anchor="w",
                text_color="#ffffff"
            )
            order_badge.pack(side="left", padx=(6, 2))

            num_badge = ctk.CTkLabel(
                row_frame,
                text="#--",
                font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
                width=32,
                height=22,
                corner_radius=4,
                fg_color="#3b1564",
                text_color="#ffd166"
            )
            num_badge.pack(side="left", padx=2)

            init_pos = DEFAULT_POSITIONS[i - 1] if i - 1 < len(DEFAULT_POSITIONS) else "DH"
            pos_menu = ctk.CTkOptionMenu(
                row_frame,
                values=AVAILABLE_POSITIONS,
                width=52,
                height=22,
                font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
                fg_color="#182744",
                button_color="#2b3a58",
                button_hover_color="#3d4f72",
                dropdown_fg_color="#182744",
                dropdown_hover_color="#2b3a58",
                dropdown_text_color="#64dfdf",
                text_color="#64dfdf",
                command=lambda val, idx=i: self._on_slot_position_changed(idx, val)
            )
            pos_menu.set(init_pos)
            pos_menu.pack(side="left", padx=2)

            card = ctk.CTkFrame(
                row_frame,
                width=90,
                height=26,
                corner_radius=4,
                fg_color="#140722",
                border_width=1,
                border_color="#9d4edd",
                cursor="hand2"
            )
            card.pack(side="left", padx=3)
            card.pack_propagate(False)

            name_lbl = ctk.CTkLabel(
                card,
                text="선택 대기",
                font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                text_color="#ffffff",
                cursor="hand2"
            )
            name_lbl.pack(expand=True)

            for w in (card, name_lbl):
                w.bind("<ButtonPress-1>", lambda e, idx=i: self._start_drag_from_slot(idx, e))
                w.bind("<B1-Motion>", self._on_drag_motion)
                w.bind("<ButtonRelease-1>", self._on_drag_release)

            swap_frame = ctk.CTkFrame(row_frame, fg_color="transparent")
            swap_frame.pack(side="left", padx=2)

            up_btn = ctk.CTkButton(
                swap_frame,
                text="▲",
                width=22,
                height=22,
                font=ctk.CTkFont(size=9, weight="bold"),
                fg_color="#3c1864" if i != 1 else "#230f3a",
                hover_color="#7b2cbf" if i != 1 else "#230f3a",
                state="disabled" if i == 1 else "normal",
                command=lambda idx=i: self.swap_slots(idx, idx - 1)
            )
            up_btn.pack(side="left", padx=1)

            down_btn = ctk.CTkButton(
                swap_frame,
                text="▼",
                width=22,
                height=22,
                font=ctk.CTkFont(size=9, weight="bold"),
                fg_color="#3c1864" if i != 9 else "#230f3a",
                hover_color="#7b2cbf" if i != 9 else "#230f3a",
                state="disabled" if i == 9 else "normal",
                command=lambda idx=i: self.swap_slots(idx, idx + 1)
            )
            down_btn.pack(side="left", padx=1)

            walkup_badge = ctk.CTkLabel(
                row_frame,
                text="등장 ✗",
                font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                width=44,
                height=20,
                corner_radius=4,
                fg_color="#301548",
                text_color="#95a5a6"
            )
            walkup_badge.pack(side="left", padx=2)

            cheer_badge = ctk.CTkLabel(
                row_frame,
                text="응원 ✗",
                font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                width=44,
                height=20,
                corner_radius=4,
                fg_color="#301548",
                text_color="#95a5a6"
            )
            cheer_badge.pack(side="left", padx=2)

            play_btn = ctk.CTkButton(
                row_frame,
                text="▶",
                width=26,
                height=22,
                font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
                fg_color="#5a189a",
                hover_color="#7b2cbf",
                command=lambda idx=i: self.trigger_slot(idx)
            )
            play_btn.pack(side="right", padx=(2, 4))

            self.slot_frames.append(row_frame)
            self.slot_order_labels.append(order_badge)
            self.slot_num_labels.append(num_badge)
            self.slot_pos_menus.append(pos_menu)
            self.slot_cards.append(card)
            self.slot_name_labels.append(name_lbl)
            self.slot_badges.append((walkup_badge, cheer_badge))

        # -------------------------------------------------------------
        # [우측 열 예약: 선발 로테이션 패널을 center_outer보다 먼저 side="right"로 배치]
        # -------------------------------------------------------------
        self.pitcher_panel = ctk.CTkFrame(body_container, width=185, corner_radius=10, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        self.pitcher_panel.pack(side="right", fill="y", padx=(6, 0), pady=2)
        self.pitcher_panel.pack_propagate(False)
        pitcher_panel = self.pitcher_panel

        # -------------------------------------------------------------
        # [중앙 열: 대형 스포트라이트 (2비율) + 하단 다이아몬드/컨트롤 (1비율)]
        # -------------------------------------------------------------
        self.center_outer = ctk.CTkFrame(body_container, corner_radius=10, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        self.center_outer.pack(side="left", fill="both", expand=True, padx=4, pady=2)
        center_outer = self.center_outer

        # 하단 영역: NEXT 타순 및 재생 버튼 바 (height=115px 기본, 창 축소 시 자동 조절)
        self.lower_content = ctk.CTkFrame(center_outer, height=115, fg_color="transparent")
        self.lower_content.pack(side="bottom", fill="x", padx=10, pady=(2, 8))
        self.lower_content.pack_propagate(False)
        lower_content = self.lower_content

        # NEXT 타순 예고 바 (전체 가로폭 시원하게 활용)
        self.next_frame = ctk.CTkFrame(lower_content, height=36, corner_radius=8, fg_color="#1a0a2f", border_width=1, border_color="#ffd166")
        self.next_frame.pack(fill="x", pady=(2, 6))
        next_frame = self.next_frame

        next_hdr = ctk.CTkFrame(next_frame, fg_color="transparent")
        next_hdr.pack(side="left", padx=(12, 6), pady=6)

        next_title = ctk.CTkLabel(
            next_hdr,
            text=">> NEXT 타순 :",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            text_color="#ffd166"
        )
        next_title.pack(side="left")

        self.next_batters_container = ctk.CTkFrame(next_frame, fg_color="transparent")
        self.next_batters_container.pack(side="left", fill="x", expand=True, padx=(0, 10), pady=4)

        self.next_batter_labels = []
        for n_i in range(3):
            pill = ctk.CTkLabel(
                self.next_batters_container,
                text=f"{n_i + 2}번 선수 대기",
                font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                fg_color="#2b124a",
                text_color="#ffffff",
                corner_radius=6,
                height=26,
                padx=12
            )
            pill.pack(side="left", padx=4, expand=True, fill="x")
            self.next_batter_labels.append(pill)

        # 시원하게 확장된 [다음 타자] & [응원가만] 메인 재생 버튼 바 (height 44px)
        self.buttons_row = ctk.CTkFrame(lower_content, fg_color="transparent")
        self.buttons_row.pack(fill="x", pady=(0, 2))
        buttons_row = self.buttons_row

        self.next_button = ctk.CTkButton(
            buttons_row,
            text="⏭️ 다음 타자 자동재생 (Alt + `)",
            command=self.play_next_batter,
            fg_color="#7209b7",
            hover_color="#9d4edd",
            font=ctk.CTkFont(family="Malgun Gothic", size=13, weight="bold"),
            height=44
        )
        self.next_button.pack(side="left", expand=True, fill="x", padx=(0, 6))

        self.next_cheer_button = ctk.CTkButton(
            buttons_row,
            text="🎺 응원가만 즉시재생 (Shift + `)",
            command=lambda: self.play_next_batter(cheer_only=True),
            fg_color="#e85d04",
            hover_color="#f48c06",
            font=ctk.CTkFont(family="Malgun Gothic", size=13, weight="bold"),
            height=44
        )
        self.next_cheer_button.pack(side="left", expand=True, fill="x", padx=(6, 0))

        # 중앙 상단: 스포트라이트 전광판 박스 (fill="both", expand=True로 웅장하게 차지)
        self.spotlight_box = ctk.CTkFrame(center_outer, corner_radius=8, fg_color="#1f0d36", border_width=2, border_color="#ffd166")
        self.spotlight_box.pack(side="top", fill="both", expand=True, padx=10, pady=(8, 4))

        # 전광판 헤더
        spotlight_hdr = ctk.CTkFrame(self.spotlight_box, fg_color="#2b124a", corner_radius=6)
        spotlight_hdr.pack(fill="x", padx=6, pady=(6, 2))

        self.spotlight_tag = ctk.CTkLabel(
            spotlight_hdr,
            text="👑 ASHLEY QUEENS  |  ★ NOW ON PLAY - 현재 타석 / 등판 ★",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            text_color="#ffd166"
        )
        self.spotlight_tag.pack(pady=4)

        # 상단 콘텐츠: 좌측(3:4 대형 사진 + 포지션 배지 + 아웃/음원정보) + 우측(이름 & 상태 + 야구장 다이아몬드)
        upper_content = ctk.CTkFrame(self.spotlight_box, fg_color="transparent")
        upper_content.pack(fill="both", expand=True, padx=12, pady=(4, 6))

        # 1) 좌측 컬럼: [3:4 비율 세로 사진 (240x320) + 포지션 정보 배지 + 아웃버튼/음원정보]
        self.photo_column = ctk.CTkFrame(upper_content, width=255, fg_color="transparent")
        self.photo_column.pack(side="left", fill="y", padx=(0, 16))
        self.photo_column.pack_propagate(False)
        photo_column = self.photo_column

        self.spotlight_photo_frame = ctk.CTkFrame(photo_column, width=245, height=325, corner_radius=8, fg_color="#140722", border_width=1, border_color="#ffd166")
        self.spotlight_photo_frame.pack(side="top")
        self.spotlight_photo_frame.pack_propagate(False)

        default_spotlight_img = get_player_spotlight_image(self.audio_dir_var.get(), "백찬하", is_pitcher=False, target_size=(240, 320))
        self.spotlight_ctk_img = ctk.CTkImage(light_image=default_spotlight_img, dark_image=default_spotlight_img, size=(240, 320))
        self.spotlight_photo_lbl = ctk.CTkLabel(self.spotlight_photo_frame, image=self.spotlight_ctk_img, text="")
        self.spotlight_photo_lbl.pack(expand=True)

        # 사진 바로 아래: [포지션 내용 왼쪽 배치 (사용자 요청 반영)]
        self.lbl_spotlight_info = ctk.CTkLabel(
            photo_column,
            text="#25  |  좌익수 (LF/CF)  |  1번 타자",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            text_color="#ffd166",
            fg_color="#24103d",
            corner_radius=5,
            height=26
        )
        self.lbl_spotlight_info.pack(fill="x", pady=(4, 3))

        # 사진 칸 아래 조작 바: [🎵 등장곡 틀기] + [🔴 아웃 (Alt + 0)]
        photo_btn_row = ctk.CTkFrame(photo_column, fg_color="transparent")
        photo_btn_row.pack(fill="x", pady=(2, 2))

        self.spotlight_walkup_button = ctk.CTkButton(
            photo_btn_row,
            text="🎵 등장곡 틀기",
            command=self.play_spotlight_walkup,
            fg_color="#7b2cbf",
            hover_color="#9d4edd",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            height=26,
            width=116
        )
        self.spotlight_walkup_button.pack(side="left", padx=(0, 4), expand=True, fill="x")

        self.out_button = ctk.CTkButton(
            photo_btn_row,
            text="🔴 아웃 (Alt+0)",
            command=self.fadeout_playback,
            fg_color="#d90429",
            hover_color="#ef233c",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            height=26,
            width=100
        )
        self.out_button.pack(side="left", expand=True, fill="x")

        # 맨 하단 음원 파일 정보 라벨
        self.lbl_spotlight_track = ctk.CTkLabel(
            photo_column,
            text="📁 백찬하_등장곡 / 응원가.mp3",
            font=ctk.CTkFont(family="Malgun Gothic", size=9),
            text_color="#b8a7d1",
            anchor="w"
        )
        self.lbl_spotlight_track.pack(fill="x", pady=(1, 2))

        # 2) 우측 컬럼: [상단: 초대형 이름 52pt & 상태 배너] + [하단: 야구장 다이아몬드 (3번째 사진 위치)]
        self.info_panel = ctk.CTkFrame(upper_content, fg_color="transparent")
        self.info_panel.pack(side="left", fill="both", expand=True, pady=2)
        info_panel = self.info_panel

        self.lbl_team_brand = ctk.CTkLabel(
            info_panel,
            text="👑 애슐리 퀸즈 (ASHLEY QUEENS)",
            font=ctk.CTkFont(family="Malgun Gothic", size=14, weight="bold"),
            text_color="#c77dff"
        )
        self.lbl_team_brand.pack(anchor="w", pady=(2, 0))

        # 초대형 52pt 볼드 이름
        self.lbl_spotlight_name = ctk.CTkLabel(
            info_panel,
            text="백찬하",
            font=ctk.CTkFont(family="Malgun Gothic", size=52, weight="bold"),
            text_color="#ffffff"
        )
        self.lbl_spotlight_name.pack(anchor="w", pady=(0, 2))

        # 오디오 진행 상태 배너
        self.status_banner = ctk.CTkFrame(info_panel, corner_radius=6, fg_color="#140722", border_width=1, border_color="#ffd166")
        self.status_banner.pack(fill="x", pady=(2, 6))
        status_banner = self.status_banner

        self.status_icon_label = ctk.CTkLabel(
            status_banner,
            text="🎵 대기 중 - 경기 시작을 기다리는 중입니다",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            text_color="#06d6a0"
        )
        self.status_icon_label.pack(side="left", padx=12, pady=6)

        # 3번째 사진 위치: [상태 배너 바로 아래에 배치되는 야구장 다이아몬드 수비 그래픽 (270x210)]
        self.diamond_frame = ctk.CTkFrame(info_panel, corner_radius=8, fg_color="#140722", border_width=1, border_color="#ffd166")
        self.diamond_frame.pack(fill="both", expand=True, pady=(2, 0))
        diamond_frame = self.diamond_frame

        init_diamond = generate_compact_diamond({}, active_batter="백찬하", active_pitcher="권영호", size=(270, 210))
        self.diamond_ctk_img = ctk.CTkImage(light_image=init_diamond, dark_image=init_diamond, size=(270, 210))
        self.diamond_lbl = ctk.CTkLabel(diamond_frame, image=self.diamond_ctk_img, text="")
        self.diamond_lbl.pack(expand=True)

        # -------------------------------------------------------------
        # [우측 열: 선발 로테이션 (권영호-이지원-김규태-김병서) 내용 구성]
        # -------------------------------------------------------------
        pitcher_header = ctk.CTkFrame(pitcher_panel, fg_color="transparent")
        pitcher_header.pack(fill="x", padx=6, pady=(6, 2))

        pitcher_title = ctk.CTkLabel(
            pitcher_header,
            text="⚾ 선발 로테이션",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            text_color="#ffd166"
        )
        pitcher_title.pack(anchor="center")

        self.pitcher_tip = ctk.CTkLabel(
            pitcher_header,
            text="원클릭 등판 (Alt+P)",
            font=ctk.CTkFont(family="Malgun Gothic", size=9),
            text_color="#9d8bb7"
        )
        self.pitcher_tip.pack(anchor="center")

        self.starter_widgets.clear()

        # 동적 선발 로테이션 컨테이너 (환경설정에서 SP로 지정된 투수 최대 5명 자동 배치)
        self.cards_container = ctk.CTkFrame(pitcher_panel, fg_color="transparent")
        self.cards_container.pack(fill="both", expand=True, padx=4, pady=(2, 4))

        # -------------------------------------------------------------
        # 3. 하단 고정 영역: 보유 선수 대기석 (1st/2nd 포지션 표기) & 설정 바
        # -------------------------------------------------------------
        bottom_container = self.bottom_container

        self.gold_line_bottom = ctk.CTkFrame(bottom_container, height=2, fg_color="#ffd166")
        self.gold_line_bottom.pack(fill="x", padx=10, pady=(2, 4))

        bench_header = ctk.CTkFrame(bottom_container, fg_color="transparent")
        bench_header.pack(fill="x", padx=14, pady=(2, 2))

        self.bench_tab_selector = ctk.CTkSegmentedButton(
            bench_header,
            values=["⚾ 타자 대기석 (4명)", "🔥 불펜 투수진 (5명)"],
            command=self._on_bench_tab_change,
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            selected_color="#7b2cbf",
            selected_hover_color="#9d4edd",
            height=26
        )
        self.bench_tab_selector.set("⚾ 타자 대기석 (4명)")
        self.bench_tab_selector.pack(side="left")

        self.bench_tip = ctk.CTkLabel(
            bench_header,
            text="※ 녹색 태그: 선발 출전 중 | 주황 태그: 벤치 대기 | 더블클릭 시 빈자리 자동 배치",
            font=ctk.CTkFont(family="Malgun Gothic", size=10),
            text_color="#9d8bb7"
        )
        self.bench_tip.pack(side="right")

        self.bench_cards_frame = ctk.CTkFrame(bottom_container, fg_color="transparent")
        self.bench_cards_frame.pack(fill="x", padx=12, pady=(2, 4))

        settings_bar = ctk.CTkFrame(bottom_container, fg_color="#120520", corner_radius=6)
        settings_bar.pack(fill="x", padx=10, pady=(2, 6))

        dir_label = ctk.CTkLabel(settings_bar, text="📁 음원 폴더:", font=ctk.CTkFont(family="Malgun Gothic", size=11), text_color="#ffd166")
        dir_label.pack(side="left", padx=(8, 2))

        self.dir_entry = ctk.CTkEntry(settings_bar, textvariable=self.audio_dir_var, font=ctk.CTkFont(family="Malgun Gothic", size=10), height=24)
        self.dir_entry.pack(side="left", fill="x", expand=True, padx=4)

        browse_btn = ctk.CTkButton(settings_bar, text="폴더 변경", width=65, height=24, font=ctk.CTkFont(family="Malgun Gothic", size=10), command=self._browse_audio_dir)
        browse_btn.pack(side="left", padx=2)

        self.focus_checkbox = ctk.CTkCheckBox(
            settings_bar,
            text="SMB4 활성화 시 단축키 동작",
            variable=self.focus_check_var,
            font=ctk.CTkFont(family="Malgun Gothic", size=11),
            text_color="#ffffff",
            checkmark_color="#ffd166"
        )
        self.focus_checkbox.pack(side="left", padx=(10, 6))

        save_lineup_btn = ctk.CTkButton(
            settings_bar,
            text="💾 라인업 저장",
            width=85,
            height=24,
            fg_color="#2a9d8f",
            hover_color="#2ec4b6",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=self.save_lineup
        )
        save_lineup_btn.pack(side="right", padx=(4, 8))

        hotkey_settings_btn = ctk.CTkButton(
            settings_bar,
            text="⚙️ 환경설정",
            width=84,
            height=24,
            fg_color="#5a189a",
            hover_color="#7b2cbf",
            border_width=1,
            border_color="#ffd166",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=self.open_settings_dialog
        )
        hotkey_settings_btn.pack(side="right", padx=(4, 2))

        sync_btn = ctk.CTkButton(
            settings_bar,
            text="🔄 동기화",
            width=70,
            height=24,
            fg_color="#3c1864",
            hover_color="#7b2cbf",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=self.sync_folders_now
        )
        sync_btn.pack(side="right", padx=(4, 2))

    # ----------------------------------------------------------------
    # 포지션 변경 이벤트
    # ----------------------------------------------------------------
    def _on_slot_position_changed(self, slot_idx: int, new_pos: str):
        self.slot_positions[slot_idx - 1] = new_pos
        self._update_baseball_field()
        if slot_idx == self.current_batter_index:
            player_name = self.slot_players[slot_idx - 1]
            if player_name:
                self._update_scoreboard_spotlight(player_name, is_pitcher=False)
        self.save_lineup(silent=True)

    # ----------------------------------------------------------------
    # 야구장 다이아몬드 수비 포지션 그래픽 갱신 (스포트라이트 우측 하단 270x210)
    # ----------------------------------------------------------------
    def _update_baseball_field(self):
        field_map = {}
        for i in range(9):
            player = self.slot_players[i]
            pos = self.slot_positions[i]
            if player and pos:
                field_map[pos] = player
        if self.current_pitcher:
            field_map["P"] = self.current_pitcher

        # 이미 배치된 선수 집합 (중복 포지션 노출 방지)
        assigned_players = set(p for p in field_map.values() if p)

        all_positions = ["LF", "CF", "RF", "1B", "2B", "3B", "SS", "C", "DH"]
        for pos in all_positions:
            if pos not in field_map or not field_map[pos]:
                for p in self.slot_players:
                    if p and get_player_meta(p)["pos"] == pos and p not in assigned_players:
                        field_map[pos] = p
                        assigned_players.add(p)
                        break
                if pos not in field_map or not field_map[pos]:
                    for p in list(PLAYER_ROSTER.keys()):
                        m = get_player_meta(p)
                        if not m["is_pitcher"] and m["pos"] == pos and p not in assigned_players:
                            field_map[pos] = p
                            assigned_players.add(p)
                            break

        active_batter = self.slot_players[self.current_batter_index - 1] if self.current_batter_index > 0 else ""
        active_pitcher = self.current_pitcher

        d_size = getattr(self, "_current_diamond_size", (270, 210))
        pil_field = generate_compact_diamond(field_map, active_batter=active_batter, active_pitcher=active_pitcher, size=d_size)
        self.diamond_ctk_img = ctk.CTkImage(light_image=pil_field, dark_image=pil_field, size=d_size)
        self.diamond_lbl.configure(image=self.diamond_ctk_img)

    # ----------------------------------------------------------------
    # 드래그 & 드롭 (Drag and Drop) 핵심 로직
    # ----------------------------------------------------------------
    def _create_drag_ghost(self, player_name: str, x: int, y: int):
        if self.drag_window:
            try:
                self.drag_window.destroy()
            except Exception:
                pass

        self.drag_window = tk.Toplevel(self)
        self.drag_window.overrideredirect(True)
        self.drag_window.attributes("-topmost", True)
        self.drag_window.config(bg="#0e0517")

        frame = ctk.CTkFrame(
            self.drag_window,
            corner_radius=6,
            fg_color="#7b2cbf",
            border_width=2,
            border_color="#ffd166"
        )
        frame.pack(padx=2, pady=2)

        meta = get_player_meta(player_name)
        lbl = ctk.CTkLabel(
            frame,
            text=f"⚾ #{meta['num']} {player_name} ({meta['pos_full']})",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            text_color="#ffffff"
        )
        lbl.pack(padx=8, pady=4)
        self.drag_window.geometry(f"+{x + 12}+{y + 12}")

    def _start_drag_from_bench(self, player_name: str, event):
        self.dragged_player = player_name
        self.drag_source_slot = None
        self._create_drag_ghost(player_name, event.x_root, event.y_root)

    def _start_drag_from_slot(self, slot_idx: int, event):
        player_name = self.slot_players[slot_idx - 1]
        if not player_name:
            return
        self.dragged_player = player_name
        self.drag_source_slot = slot_idx
        self._create_drag_ghost(player_name, event.x_root, event.y_root)

    def _get_slot_under_cursor(self, x_root: int, y_root: int) -> int | None:
        for i, frame in enumerate(self.slot_frames):
            try:
                rx = frame.winfo_rootx()
                ry = frame.winfo_rooty()
                rw = frame.winfo_width()
                rh = frame.winfo_height()
                if rx <= x_root <= rx + rw and ry <= y_root <= ry + rh:
                    return i + 1
            except Exception:
                pass
        return None

    def _on_drag_motion(self, event):
        if self.drag_window:
            self.drag_window.geometry(f"+{event.x_root + 12}+{event.y_root + 12}")
            target_slot = self._get_slot_under_cursor(event.x_root, event.y_root)
            for i, frame in enumerate(self.slot_frames):
                slot_num = i + 1
                if target_slot == slot_num:
                    frame.configure(border_color="#ffd166", border_width=2)
                elif slot_num == self.current_batter_index:
                    frame.configure(border_color="#ffd166", border_width=2)
                else:
                    frame.configure(border_color="#3c1864", border_width=1)

    def _on_drag_release(self, event):
        if self.drag_window:
            try:
                self.drag_window.destroy()
            except Exception:
                pass
            self.drag_window = None

        target_slot = self._get_slot_under_cursor(event.x_root, event.y_root)
        if target_slot and self.dragged_player:
            if self.drag_source_slot:
                self.swap_slots(self.drag_source_slot, target_slot)
            else:
                self.assign_player_to_slot(target_slot, self.dragged_player)

        self._update_current_batter_ui()
        self.dragged_player = None
        self.drag_source_slot = None

    def assign_player_to_slot(self, target_slot: int, player_name: str):
        if player_name in self.slot_players:
            old_idx = self.slot_players.index(player_name) + 1
            if old_idx != target_slot:
                self.swap_slots(old_idx, target_slot)
                return

        prev_player = self.slot_players[target_slot - 1]
        self._set_slot_player(target_slot, player_name)
        self._update_slot_indicator(target_slot)
        self._render_current_bench_tab()
        self._update_next_batters_display()
        self._update_baseball_field()
        self.save_lineup(silent=True)
        self.on_audio_status_update(f"⚾ {target_slot}번 타자에 [{player_name}] 배치 완료", level="info")

    def swap_slots(self, idx1: int, idx2: int):
        if not (1 <= idx1 <= 9 and 1 <= idx2 <= 9) or idx1 == idx2:
            return

        name1 = self.slot_players[idx1 - 1]
        name2 = self.slot_players[idx2 - 1]
        pos1 = self.slot_positions[idx1 - 1]
        pos2 = self.slot_positions[idx2 - 1]

        self._set_slot_player(idx1, name2)
        self._set_slot_player(idx2, name1)

        self.slot_pos_menus[idx1 - 1].set(pos2)
        self.slot_pos_menus[idx2 - 1].set(pos1)
        self.slot_positions[idx1 - 1] = pos2
        self.slot_positions[idx2 - 1] = pos1

        self._update_slot_indicator(idx1)
        self._update_slot_indicator(idx2)

        self._render_current_bench_tab()
        self._update_next_batters_display()
        self._update_baseball_field()
        self.save_lineup(silent=True)

    def _set_slot_player(self, slot_idx: int, player_name: str):
        self.slot_players[slot_idx - 1] = player_name
        lbl = self.slot_name_labels[slot_idx - 1]
        num_lbl = self.slot_num_labels[slot_idx - 1]

        if player_name:
            meta = get_player_meta(player_name)
            lbl.configure(text=player_name, text_color="#ffffff")
            num_lbl.configure(text=f"#{meta['num']}")
        else:
            lbl.configure(text="선택 대기", text_color="#7f8c8d")
            num_lbl.configure(text="#--")

    # ----------------------------------------------------------------
    # 하단 대기석 렌더링 (1st/2nd 포지션 표기 e.g. #27 홍동기 (RF/LF))
    # ----------------------------------------------------------------
    def _on_bench_tab_change(self, selected_tab: str):
        self._render_current_bench_tab()

    def _render_current_bench_tab(self):
        for widget in self.bench_cards_frame.winfo_children():
            widget.destroy()

        tab = self.bench_tab_selector.get()
        if "타자" in tab:
            self.bench_tip.configure(text="※ 녹색 태그: 선발 출전 중 | 주황 태그: 벤치 대기 | 더블클릭 시 빈자리 자동 배치")
            self._render_bench_batters()
        else:
            p_key = format_hotkey_display(self.hotkeys.get("pitcher", ""), compact=True)
            o_key = format_hotkey_display(self.hotkeys.get("out", ""), compact=True)
            self.bench_tip.configure(text=f"※ 투수 카드를 클릭하면 즉시 마운드 등판곡 재생 ({p_key}) | [{o_key}]으로 강판/종료")
            self._render_bench_pitchers()

    def _render_bench_batters(self):
        sorted_players = sorted(list(self.all_available_players))
        if not sorted_players:
            return

        cols = 6
        for idx, name in enumerate(sorted_players):
            row = idx // cols
            col = idx % cols

            in_lineup = name in self.slot_players
            slot_num = (self.slot_players.index(name) + 1) if in_lineup else None

            card_bg = "#3b1564" if in_lineup else "#1c0b2f"
            border_col = "#ffd166" if in_lineup else "#3c1864"
            tag_text = f" {slot_num}번" if in_lineup else " 대기"
            tag_col = "#06d6a0" if in_lineup else "#ffd166"

            card = ctk.CTkFrame(
                self.bench_cards_frame,
                corner_radius=4,
                fg_color=card_bg,
                border_width=1,
                border_color=border_col,
                cursor="hand2",
                height=30
            )
            card.grid(row=row, column=col, padx=3, pady=2, sticky="nsew")
            card.grid_propagate(False)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(expand=True)

            meta = get_player_meta(name)
            lbl_name = ctk.CTkLabel(
                inner,
                text=f"#{meta['num']} {name} ({meta['pos_full']})",
                font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
                text_color="#ffffff",
                cursor="hand2"
            )
            lbl_name.pack(side="left", padx=2)

            lbl_tag = ctk.CTkLabel(
                inner,
                text=tag_text,
                font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                text_color=tag_col,
                cursor="hand2"
            )
            lbl_tag.pack(side="left", padx=2)

            for w in (card, inner, lbl_name, lbl_tag):
                w.bind("<ButtonPress-1>", lambda e, p=name: self._start_drag_from_bench(p, e))
                w.bind("<B1-Motion>", self._on_drag_motion)
                w.bind("<ButtonRelease-1>", self._on_drag_release)
                w.bind("<Double-Button-1>", lambda e, p=name: self._on_bench_double_click(p))

        for c in range(cols):
            self.bench_cards_frame.grid_columnconfigure(c, weight=1)

    def _render_bench_pitchers(self):
        sorted_pitchers = sorted(list(self.all_available_pitchers))
        if not sorted_pitchers:
            return

        cols = 5
        for idx, name in enumerate(sorted_pitchers):
            row = idx // cols
            col = idx % cols

            is_active = (name == self.current_pitcher)
            card_bg = "#7209b7" if is_active else "#1c0b2f"
            border_col = "#ffd166" if is_active else "#3c1864"
            tag_text = "🔥 등판 중" if is_active else "불펜 대기"
            tag_col = "#ffd166" if is_active else "#64dfdf"

            card = ctk.CTkFrame(
                self.bench_cards_frame,
                corner_radius=4,
                fg_color=card_bg,
                border_width=2 if is_active else 1,
                border_color=border_col,
                cursor="hand2",
                height=30
            )
            card.grid(row=row, column=col, padx=3, pady=2, sticky="nsew")
            card.grid_propagate(False)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(expand=True)

            meta = get_player_meta(name)
            lbl_name = ctk.CTkLabel(
                inner,
                text=f"⚾ #{meta['num']} {name} ({meta['pos_full']})",
                font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
                text_color="#ffffff",
                cursor="hand2"
            )
            lbl_name.pack(side="left", padx=2)

            lbl_tag = ctk.CTkLabel(
                inner,
                text=tag_text,
                font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                text_color=tag_col,
                cursor="hand2"
            )
            lbl_tag.pack(side="left", padx=2)

            for w in (card, inner, lbl_name, lbl_tag):
                w.bind("<ButtonPress-1>", lambda e, p=name: self.trigger_pitcher(p))

        for c in range(cols):
            self.bench_cards_frame.grid_columnconfigure(c, weight=1)

    def _on_bench_double_click(self, player_name: str):
        for i in range(1, 10):
            if not self.slot_players[i - 1]:
                self.assign_player_to_slot(i, player_name)
                return

    # ----------------------------------------------------------------
    # 전광판 스포트라이트 및 NEXT 타순 갱신
    # ----------------------------------------------------------------
    def _update_scoreboard_spotlight(self, player_name: str, is_pitcher: bool = False):
        if player_name.strip() == "이제임스":
            player_name = "제임스"
        folder = self.audio_dir_var.get().strip()
        meta = get_player_meta(player_name)

        self.current_spotlight_player = player_name
        self.current_spotlight_is_pitcher = is_pitcher

        if hasattr(self, "spotlight_walkup_button"):
            if is_pitcher:
                self.spotlight_walkup_button.configure(text="🎵 등판곡 틀기")
            else:
                self.spotlight_walkup_button.configure(text="🎵 등장곡 틀기")

        # 1. 3:4 세로 비율 사진/플레이스홀더 갱신 (현재 창 크기에 맞춘 가변 크기)
        p_size = getattr(self, "_current_photo_size", (240, 320))
        pil_img = get_player_spotlight_image(folder, player_name, is_pitcher=is_pitcher, target_size=p_size)
        self.spotlight_ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=p_size)
        self.spotlight_photo_lbl.configure(image=self.spotlight_ctk_img)

        # 2. 텍스트 정보 갱신 (팀 이름 동적 반영)
        t_name = ACTIVE_TEAM_CONFIG.get("team_name", "TEAM")
        t_kor = ACTIVE_TEAM_CONFIG.get("team_kor", "팀")
        if is_pitcher:
            self.spotlight_tag.configure(text=f"👑 {t_name}  |  ★ 마운드 등판 (NOW ON PITCHER) ★")
            pos_text = f"#{meta['num']}  |  {meta['role']} ({meta['pos_full']})  |  {t_kor} 마운드"
            self.lbl_spotlight_info.configure(text=pos_text)
            p_file = self._get_pitcher_audio_path(player_name)
            p_disp = os.path.basename(p_file) if p_file and os.path.isfile(p_file) else f"{meta['num']}_{player_name}_투수_등장곡.mp3"
            self.lbl_spotlight_track.configure(text=f"📁 {p_disp}")
        else:
            slot_str = f"{self.current_batter_index}번 타자" if self.current_batter_index > 0 else "타자"
            pos_now = self.slot_positions[self.current_batter_index - 1] if self.current_batter_index > 0 else meta['pos']
            role_now = POSITION_ROLES.get(pos_now, meta['role'])
            if pos_now in meta['pos_full']:
                pos_display = meta['pos_full']
            else:
                pos_display = f"{pos_now} / {meta['pos_full']}"
            pos_text = f"#{meta['num']}  |  {role_now} ({pos_display})  |  {slot_str}"
            self.spotlight_tag.configure(text=f"👑 {t_name}  |  ★ 현재 타석 (NOW ON BATTER) ★")
            self.lbl_spotlight_info.configure(text=pos_text)
            w_f, c_f = self._get_audio_paths(player_name)
            w_name = os.path.basename(w_f) if w_f and os.path.isfile(w_f) else ""
            c_name = os.path.basename(c_f) if c_f and os.path.isfile(c_f) else ""
            track_txt = " / ".join([x for x in (w_name, c_name) if x]) or f"{meta['num']}_{player_name}_등장곡.mp3"
            self.lbl_spotlight_track.configure(text=f"📁 {track_txt}")

        self.lbl_spotlight_name.configure(text=player_name)

        # 3. NEXT 타순 갱신 및 야구장 다이아몬드 그래픽 갱신
        self._update_next_batters_display()
        self._update_baseball_field()

    def _update_next_batters_display(self):
        curr = self.current_batter_index if self.current_batter_index > 0 else 1
        for step in range(3):
            next_idx = ((curr - 1 + step + 1) % 9) + 1
            next_player = self.slot_players[next_idx - 1]
            pos_next = self.slot_positions[next_idx - 1]
            if next_player:
                meta = get_player_meta(next_player)
                self.next_batter_labels[step].configure(
                    text=f"{next_idx}번 #{meta['num']} {next_player} ({pos_next})",
                    fg_color="#3c1864",
                    text_color="#ffffff"
                )
            else:
                self.next_batter_labels[step].configure(
                    text=f"{next_idx}번 (미지정)",
                    fg_color="#1f0d36",
                    text_color="#95a5a6"
                )

    def _update_current_batter_ui(self):
        for i, lbl in enumerate(self.slot_order_labels):
            slot_num = i + 1
            frame = self.slot_frames[i]
            if slot_num == self.current_batter_index:
                lbl.configure(text=f"▶ {slot_num}번", text_color="#ffd166")
                frame.configure(border_color="#ffd166", border_width=2, fg_color="#3c1864")
            else:
                slot_hk = format_hotkey_display(self.hotkeys.get(f"slot_{slot_num}", ""), compact=True)
                hk_tag = f" [{slot_hk}]" if slot_hk != "미지정" else ""
                lbl.configure(text=f"{slot_num}번{hk_tag}", text_color="#ffffff")
                frame.configure(border_color="#3c1864", border_width=1, fg_color="#24103d" if slot_num % 2 == 1 else "#1e0c33")

    # ----------------------------------------------------------------
    # 동적 선발 로테이션 (SP 지정 투수 최대 5명) & 팀/테마 적용
    # ----------------------------------------------------------------
    def _load_team_config(self):
        global ACTIVE_TEAM_CONFIG
        cfg = dict(DEFAULT_TEAM_CONFIG)
        if os.path.isfile(TEAM_FILE):
            try:
                with open(TEAM_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        cfg.update(data)
            except Exception as e:
                print(f"[팀 설정 로드 실패]: {e}")
        ACTIVE_TEAM_CONFIG.clear()
        ACTIVE_TEAM_CONFIG.update(cfg)

    def _save_team_config(self, silent: bool = False):
        try:
            with open(TEAM_FILE, "w", encoding="utf-8") as f:
                json.dump(ACTIVE_TEAM_CONFIG, f, ensure_ascii=False, indent=2)
            self._apply_team_and_theme()
            if not silent:
                self.on_audio_status_update("🎨 팀 이름/로고/테마 설정이 저장 및 적용되었습니다.", level="info")
        except Exception as e:
            if not silent:
                messagebox.showerror("저장 오류", f"팀 설정 저장 실패:\n{e}")

    def _load_roster(self):
        PLAYER_ROSTER.clear()
        if os.path.isfile(ROSTER_FILE):
            try:
                with open(ROSTER_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        for name, entry in data.items():
                            if isinstance(entry, dict):
                                PLAYER_ROSTER[name] = {
                                    "num": str(entry.get("num", "")).strip(),
                                    "is_pitcher": bool(entry.get("is_pitcher", False)),
                                    "pos1": str(entry.get("pos1") or entry.get("pos") or ("RP" if entry.get("is_pitcher") else "DH")),
                                    "pos2": str(entry.get("pos2", "")),
                                }
            except Exception as e:
                print(f"[로스터 로드 실패]: {e}")

    def _save_roster(self, silent: bool = True):
        try:
            with open(ROSTER_FILE, "w", encoding="utf-8") as f:
                json.dump(PLAYER_ROSTER, f, ensure_ascii=False, indent=2)
            if not silent:
                self.on_audio_status_update("👥 선수단 및 포지션 설정이 저장되었습니다.", level="info")
        except Exception as e:
            if not silent:
                messagebox.showerror("저장 오류", f"로스터 저장 실패:\n{e}")

    def _apply_team_and_theme(self):
        """팀 이름, 로고, 테마 색상을 실시간으로 전체 UI에 반영"""
        theme = get_active_theme()
        t_name = ACTIVE_TEAM_CONFIG.get("team_name", "ASHLEY QUEENS")
        t_kor = ACTIVE_TEAM_CONFIG.get("team_kor", "애슐리 퀸즈")
        t_sub = ACTIVE_TEAM_CONFIG.get("subtitle", "KBO 전광판 라이브 응원 플레이어")

        mode_tag = " [DEV MODE]" if DEV_MODE else ""
        self.title(f"{t_name} - KBO 전광판 응원가 플레이어 v{APP_VERSION}{mode_tag}")
        self.configure(fg_color=theme["bg_main"])

        if hasattr(self, "title_label"):
            self.title_label.configure(text=f"👑 {t_name}", text_color=theme["border"])
        if hasattr(self, "subtitle_label"):
            self.subtitle_label.configure(text=f"{t_kor} {t_sub}", text_color=theme["sub_text"])
        if hasattr(self, "lbl_team_brand"):
            self.lbl_team_brand.configure(text=f"👑 {t_kor} ({t_name})", text_color=theme["accent_hover"])

        # 로고 갱신
        logo_path = resolve_team_logo_path()
        if logo_path and os.path.isfile(logo_path) and getattr(self, "lbl_logo", None) is not None:
            try:
                pil_logo = Image.open(logo_path).convert("RGBA").resize((52, 46), Image.Resampling.LANCZOS)
                self.team_logo_ctk = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(52, 46))
                self.lbl_logo.configure(image=self.team_logo_ctk)
            except Exception:
                pass

        # 주요 패널 색상 일괄 반영
        for panel_attr in ("header_frame", "lineup_outer", "center_outer", "pitcher_panel", "bottom_container"):
            w = getattr(self, panel_attr, None)
            if w is not None:
                w.configure(fg_color=theme["bg_panel"], border_color=theme["border"])
        for line_attr in ("gold_line_top", "gold_line_bottom"):
            w = getattr(self, line_attr, None)
            if w is not None:
                w.configure(fg_color=theme["border"])
        if hasattr(self, "spotlight_box"):
            self.spotlight_box.configure(fg_color=theme["bg_card"], border_color=theme["border"])
        if hasattr(self, "next_button"):
            self.next_button.configure(fg_color=theme["accent"], hover_color=theme["accent_hover"])
        if hasattr(self, "spotlight_walkup_button"):
            self.spotlight_walkup_button.configure(fg_color=theme["accent"], hover_color=theme["accent_hover"])
        if hasattr(self, "bench_tab_selector"):
            self.bench_tab_selector.configure(selected_color=theme["accent"], selected_hover_color=theme["accent_hover"])

        self._update_current_batter_ui()
        self._update_starter_cards()
        if getattr(self, "current_spotlight_player", ""):
            self._update_scoreboard_spotlight(self.current_spotlight_player, is_pitcher=self.current_spotlight_is_pitcher)

    def _get_starting_rotation(self) -> list[str]:
        """환경설정에서 SP(선발투수)로 지정된 투수 최대 5명 반환"""
        starters = []
        for name, entry in PLAYER_ROSTER.items():
            if entry.get("is_pitcher") and entry.get("pos1") == "SP":
                starters.append(name)
        return starters[:5]

    def _rebuild_starter_rotation_cards(self):
        """우측 선발 로테이션 패널을 SP 투수(최대 5명)에 맞춰 동적으로 재구성"""
        if not hasattr(self, "cards_container"):
            return
        for child in self.cards_container.winfo_children():
            child.destroy()
        self.starter_widgets.clear()

        starters = self._get_starting_rotation()
        folder = self.audio_dir_var.get().strip()
        theme = get_active_theme()

        if not starters:
            ctk.CTkLabel(
                self.cards_container,
                text="선발투수(SP) 미지정\n\n⚙️ 환경설정에서\n투수 포지션을 SP로\n지정해 주세요!",
                font=ctk.CTkFont(family="Malgun Gothic", size=11),
                text_color="#9d8bb7",
                justify="center"
            ).pack(expand=True)
            return

        # 기존 grid row weight 초기화 후 선발 수(1~5명)만큼 균등 분할
        for r in range(6):
            self.cards_container.grid_rowconfigure(r, weight=0, uniform="")
        for r in range(len(starters)):
            self.cards_container.grid_rowconfigure(r, weight=1, uniform="pitcher_card")
        self.cards_container.grid_columnconfigure(0, weight=1)

        thumb_sz = (64, 64) if len(starters) >= 5 else (72, 72)

        for idx, name in enumerate(starters):
            meta = get_player_meta(name)
            pil_img = get_pitcher_photo(folder, name, target_size=thumb_sz)
            ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=thumb_sz)

            card = ctk.CTkFrame(
                self.cards_container,
                corner_radius=6,
                fg_color=theme["bg_card"],
                border_width=1,
                border_color="#3c1864",
                cursor="hand2"
            )
            card.grid(row=idx, column=0, sticky="nsew", padx=2, pady=2)

            photo_lbl = ctk.CTkLabel(card, image=ctk_img, text="", cursor="hand2")
            photo_lbl.pack(pady=(3, 1))

            lbl_name = ctk.CTkLabel(
                card,
                text=f"{idx + 1}선발 {name} #{meta['num']}",
                font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
                text_color="#ffffff",
                cursor="hand2"
            )
            lbl_name.pack(pady=(0, 1))

            lbl_tag = ctk.CTkLabel(
                card,
                text="[▶ 등판]",
                font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                text_color=theme["border"],
                cursor="hand2"
            )
            lbl_tag.pack(pady=(0, 3))

            def make_hover(c=card, p_name=name):
                def on_enter(e):
                    if p_name != self.current_pitcher:
                        th = get_active_theme()
                        c.configure(fg_color=th["bg_row_odd"], border_color=th["border"])
                def on_leave(e):
                    if p_name != self.current_pitcher:
                        th = get_active_theme()
                        c.configure(fg_color=th["bg_card"], border_color="#3c1864")
                return on_enter, on_leave

            h_enter, h_leave = make_hover(card, name)
            for w in (card, photo_lbl, lbl_name, lbl_tag):
                w.bind("<Enter>", h_enter)
                w.bind("<Leave>", h_leave)
                w.bind("<ButtonPress-1>", lambda e, p=name: self.trigger_pitcher(p))

            self.starter_widgets[name] = {
                "card": card,
                "photo_lbl": photo_lbl,
                "name_lbl": lbl_name,
                "tag_lbl": lbl_tag,
                "ctk_img": ctk_img
            }

        self._update_starter_cards()

    def _update_starter_cards(self):
        theme = get_active_theme()
        for name, widgets in self.starter_widgets.items():
            is_active = (name == self.current_pitcher)
            card = widgets["card"]
            tag_lbl = widgets["tag_lbl"]
            if is_active:
                card.configure(fg_color=theme["accent"], border_color=theme["border"], border_width=2)
                tag_lbl.configure(text="🔥 등판 중", text_color=theme["border"])
            else:
                card.configure(fg_color=theme["bg_card"], border_color="#3c1864", border_width=1)
                tag_lbl.configure(text="[▶ 등판]", text_color=theme["border"])

    def _reload_starter_photos(self):
        self._rebuild_starter_rotation_cards()

    # ----------------------------------------------------------------
    # 오디오/프로필 폴더 자동 스캔 & 동기화 (범용 등번호_이름[_투수] 인식)
    # ----------------------------------------------------------------
    def _get_audio_paths(self, player_name: str) -> tuple[str, str]:
        folder = self.audio_dir_var.get().strip()
        name = player_name.strip()
        if not name:
            return "", ""
        entry = SCANNED_AUDIO_MAP.get(name, {})
        walkup = entry.get("walkup", "")
        cheer = entry.get("cheer", "")
        if not walkup or not os.path.isfile(walkup):
            walkup = os.path.join(folder, f"{name}_등장곡.mp3")
        if not cheer or not os.path.isfile(cheer):
            cheer = os.path.join(folder, f"{name}_응원가.mp3")
        return walkup, cheer

    def _get_pitcher_audio_path(self, pitcher_name: str) -> str:
        folder = self.audio_dir_var.get().strip()
        clean = "제임스" if pitcher_name.strip() == "이제임스" else pitcher_name.strip()
        entry = SCANNED_AUDIO_MAP.get(clean, {})
        p_path = entry.get("pitcher_walkup", "")
        if p_path and os.path.isfile(p_path):
            return p_path
        meta = get_player_meta(clean)
        num = str(meta.get("num", "")).strip()
        candidates = []
        if num and num != "--":
            candidates.append(os.path.join(folder, f"{num}_{clean}_투수_등장곡.mp3"))
            candidates.append(os.path.join(folder, f"{num}_{clean}_투수.mp3"))
        candidates.append(os.path.join(folder, f"투수_{clean}_등장곡.mp3"))
        for c in candidates:
            if os.path.isfile(c):
                return c
        return candidates[0] if candidates else ""

    def sync_folders_now(self):
        """profiles/ 및 music/ 폴더를 즉시 재스캔하고 UI 전체를 동기화"""
        self._refresh_available_players()
        for i in range(1, 10):
            self._set_slot_player(i, self.slot_players[i - 1])
            self._update_slot_indicator(i)
        self._update_baseball_field()
        if getattr(self, "current_spotlight_player", ""):
            self._update_scoreboard_spotlight(self.current_spotlight_player, is_pitcher=self.current_spotlight_is_pitcher)
        self.on_audio_status_update(
            f"🔄 동기화 완료! 타자 {len(self.all_available_players)}명 / 투수 {len(self.all_available_pitchers)}명 인식됨",
            level="info"
        )

    def _refresh_available_players(self):
        folder = self.audio_dir_var.get().strip()
        self.all_available_players.clear()
        self.all_available_pitchers.clear()
        SCANNED_PROFILE_MAP.clear()
        SCANNED_AUDIO_MAP.clear()

        roster_changed = False

        def register_discovered(name: str, num: str, is_pitcher: bool):
            nonlocal roster_changed
            if not name:
                return
            if name not in PLAYER_ROSTER:
                PLAYER_ROSTER[name] = {
                    "num": num,
                    "is_pitcher": is_pitcher,
                    "pos1": "RP" if is_pitcher else "DH",
                    "pos2": ""
                }
                roster_changed = True
                dev_log("SCAN", f"New player discovered: #{num} {name} ({'투수' if is_pitcher else '타자'})")
            else:
                # 등번호가 비어있었다면 파일명에서 자동 보완
                if num and not PLAYER_ROSTER[name].get("num"):
                    PLAYER_ROSTER[name]["num"] = num
                    roster_changed = True
                # 투수 파일명으로 새로 확인된 경우 투수 플래그 동기화
                if is_pitcher and not PLAYER_ROSTER[name].get("is_pitcher"):
                    PLAYER_ROSTER[name]["is_pitcher"] = True
                    if PLAYER_ROSTER[name].get("pos1") not in PITCHER_POSITIONS:
                        PLAYER_ROSTER[name]["pos1"] = "RP"
                    roster_changed = True

            if PLAYER_ROSTER[name].get("is_pitcher"):
                self.all_available_pitchers.add(name)
            else:
                self.all_available_players.add(name)

        # 1. profiles 폴더 스캔 ({등번호}_{이름}.png -> 타자 / {등번호}_{이름}_투수.png -> 투수)
        profile_dirs = [PROFILES_DIR]
        if folder and os.path.isdir(folder):
            parent = os.path.dirname(folder)
            for sub in (os.path.join(parent, "profiles"), os.path.join(parent, "맴버프로필"), os.path.join(parent, "멤버프로필")):
                if os.path.isdir(sub) and os.path.normpath(sub).lower() != os.path.normpath(PROFILES_DIR).lower():
                    profile_dirs.append(sub)

        for pdir in profile_dirs:
            if not os.path.isdir(pdir):
                continue
            try:
                for fname in os.listdir(pdir):
                    parsed = parse_profile_filename(fname)
                    if parsed:
                        pname, pnum, is_p = parsed
                        fpath = os.path.join(pdir, fname)
                        if pname not in SCANNED_PROFILE_MAP:
                            SCANNED_PROFILE_MAP[pname] = fpath
                        register_discovered(pname, pnum, is_p)
            except Exception as e:
                print(f"[프로필 폴더 스캔 에러]: {e}")

        # 2. music(음원) 폴더 스캔 및 동기화
        if folder and os.path.isdir(folder):
            try:
                for fname in os.listdir(folder):
                    parsed = parse_music_filename(fname)
                    if parsed:
                        pname, pnum, is_p, kind = parsed
                        fpath = os.path.join(folder, fname)
                        if pname not in SCANNED_AUDIO_MAP:
                            SCANNED_AUDIO_MAP[pname] = {}
                        SCANNED_AUDIO_MAP[pname][kind] = fpath
                        register_discovered(pname, pnum, is_p)
            except Exception as e:
                print(f"[음원 폴더 스캔 에러]: {e}")

        # 3. 기존 roster.json에 등록된 선수들도 포함
        for p, entry in PLAYER_ROSTER.items():
            if entry.get("is_pitcher"):
                self.all_available_pitchers.add(p)
            else:
                self.all_available_players.add(p)

        if roster_changed:
            self._save_roster(silent=True)

        # 하단 탭 카운트 실시간 갱신
        if hasattr(self, "bench_tab_selector"):
            cur_tab = self.bench_tab_selector.get()
            b_tab = f"⚾ 타자 대기석 ({len(self.all_available_players)}명)"
            p_tab = f"🔥 투수진 ({len(self.all_available_pitchers)}명)"
            self.bench_tab_selector.configure(values=[b_tab, p_tab])
            if "투수" in cur_tab or "불펜" in cur_tab:
                self.bench_tab_selector.set(p_tab)
            else:
                self.bench_tab_selector.set(b_tab)

        self._rebuild_starter_rotation_cards()
        self._render_current_bench_tab()

    def _update_slot_indicator(self, slot_idx: int):
        walkup_badge, cheer_badge = self.slot_badges[slot_idx - 1]
        player_name = self.slot_players[slot_idx - 1]

        if not player_name:
            walkup_badge.configure(text="등장 ✗", fg_color="#301548", text_color="#95a5a6")
            cheer_badge.configure(text="응원 ✗", fg_color="#301548", text_color="#95a5a6")
            return

        walkup_file, cheer_file = self._get_audio_paths(player_name)
        has_walkup = bool(walkup_file and os.path.isfile(walkup_file))
        has_cheer = bool(cheer_file and os.path.isfile(cheer_file))

        if has_walkup:
            walkup_badge.configure(text="등장 ✓", fg_color="#1e3a29", text_color="#2ecc71")
        else:
            walkup_badge.configure(text="등장 ✗", fg_color="#301548", text_color="#95a5a6")

        if has_cheer:
            cheer_badge.configure(text="응원 ✓", fg_color="#1e3a29", text_color="#2ecc71")
        else:
            cheer_badge.configure(text="응원 ✗", fg_color="#301548", text_color="#95a5a6")

    # ----------------------------------------------------------------
    # 라인업 저장 및 복원
    # ----------------------------------------------------------------
    def _load_or_init_lineup(self):
        loaded = False
        if os.path.isfile(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    lineup = data.get("lineup", [])
                    if isinstance(lineup, list) and len(lineup) >= 9:
                        for i in range(9):
                            self._set_slot_player(i + 1, str(lineup[i]))
                        loaded = True
                    positions = data.get("positions", [])
                    if isinstance(positions, list) and len(positions) >= 9:
                        for i in range(9):
                            self.slot_positions[i] = str(positions[i])
                            self.slot_pos_menus[i].set(str(positions[i]))
                    saved_dir = data.get("audio_dir")
                    if saved_dir and os.path.isdir(saved_dir):
                        self.audio_dir_var.set(saved_dir)
                    saved_proc = data.get("process_name")
                    if saved_proc:
                        self.process_name_var.set(saved_proc)
                    saved_pitcher = data.get("active_pitcher")
                    if saved_pitcher == "이제임스":
                        saved_pitcher = "제임스"
                    if saved_pitcher:
                        self.current_pitcher = saved_pitcher
            except Exception as e:
                print(f"[설정 로드 실패]: {e}")

        if not loaded:
            for i in range(9):
                name = DEFAULT_LINEUP[i] if i < len(DEFAULT_LINEUP) else ""
                self._set_slot_player(i + 1, name)
                pos = DEFAULT_POSITIONS[i] if i < len(DEFAULT_POSITIONS) else "DH"
                self.slot_positions[i] = pos
                self.slot_pos_menus[i].set(pos)

        for i in range(1, 10):
            self._update_slot_indicator(i)

        self._render_current_bench_tab()
        self._update_starter_cards()
        self._update_baseball_field()
        if self.slot_players[0]:
            self._update_scoreboard_spotlight(self.slot_players[0], is_pitcher=False)

    def save_lineup(self, silent: bool = False):
        pitcher_to_save = "제임스" if self.current_pitcher == "이제임스" else self.current_pitcher
        data = {
            "lineup": self.slot_players,
            "positions": self.slot_positions,
            "active_pitcher": pitcher_to_save,
            "audio_dir": self.audio_dir_var.get().strip(),
            "process_name": self.process_name_var.get().strip(),
            "focus_check": self.focus_check_var.get()
        }
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            if not silent:
                self.on_audio_status_update("💾 라인업과 설정이 성공적으로 저장되었습니다.", level="info")
        except Exception as e:
            if not silent:
                messagebox.showerror("저장 오류", f"라인업 저장 중 오류가 발생했습니다:\n{e}")

    # ----------------------------------------------------------------
    # 자동 투수 복귀 타이머 (노래 꺼지고 5초 무응답 시)
    # ----------------------------------------------------------------
    def _cancel_pitcher_revert_timer(self):
        """대기 중인 5초 자동 투수 복귀 타이머 취소"""
        if self.pitcher_revert_timer_id is not None:
            try:
                self.after_cancel(self.pitcher_revert_timer_id)
            except Exception:
                pass
            self.pitcher_revert_timer_id = None

    def _start_pitcher_revert_timer(self, delay_ms: int = 5000):
        """음악 종료 후 5초 무응답 시 투수로 자동 복귀하는 타이머 시작"""
        self._cancel_pitcher_revert_timer()
        self.pitcher_revert_timer_id = self.after(delay_ms, self._auto_revert_to_pitcher)

    def _auto_revert_to_pitcher(self):
        """5초 동안 무응답 시 스포트라이트/썸네일을 현재 선발투수로 자동 전환"""
        self.pitcher_revert_timer_id = None
        if self.audio_engine.is_playing:
            return
        if getattr(self, "current_spotlight_is_pitcher", False):
            return

        pitcher = self.current_pitcher or "권영호"
        self._update_scoreboard_spotlight(pitcher, is_pitcher=True)
        self._update_baseball_field()
        self.on_audio_status_update(f"⚾ [대기 모드] 5초 무응답으로 선발투수 {pitcher} 썸네일로 자동 전환되었습니다.", level="idle")

    # ----------------------------------------------------------------
    # 재생 및 단축키 트리거
    # ----------------------------------------------------------------
    def trigger_slot(self, slot_idx: int, cheer_only: bool = False):
        if slot_idx < 1 or slot_idx > 9:
            return

        self._cancel_pitcher_revert_timer()
        self.current_batter_index = slot_idx
        self._update_current_batter_ui()

        player_name = self.slot_players[slot_idx - 1]
        if not player_name:
            self.on_audio_status_update(f"⚠️ {slot_idx}번 타자 슬롯에 선수가 배치되지 않았습니다.", level="warning")
            return

        self._update_scoreboard_spotlight(player_name, is_pitcher=False)
        walkup_file, cheer_file = self._get_audio_paths(player_name)
        self.audio_engine.play_batter_sequence(slot_idx, player_name, walkup_file, cheer_file, cheer_only=cheer_only)

    def play_next_batter(self, cheer_only: bool = False):
        self._cancel_pitcher_revert_timer()
        if self.current_batter_index <= 0 or self.current_batter_index >= 9:
            next_idx = 1
        else:
            next_idx = self.current_batter_index + 1
        self.trigger_slot(next_idx, cheer_only=cheer_only)

    def trigger_pitcher(self, pitcher_name: str):
        self._cancel_pitcher_revert_timer()
        clean_name = "제임스" if pitcher_name.strip() == "이제임스" else pitcher_name.strip()
        self.current_pitcher = clean_name
        walkup_file = self._get_pitcher_audio_path(clean_name)

        if not walkup_file or not os.path.isfile(walkup_file):
            self._update_scoreboard_spotlight(clean_name, is_pitcher=True)
            self._update_starter_cards()
            self._update_baseball_field()
            self.on_audio_status_update(f"⚠️ [투수 {clean_name}] 등판곡 파일이 없습니다. (썸네일만 전환)", level="warning")
            return

        self._update_scoreboard_spotlight(clean_name, is_pitcher=True)
        self.audio_engine.play_batter_sequence(
            slot_num=0,
            player_name=f"투수 {clean_name}",
            walkup_file=walkup_file,
            cheer_file="",
            crossfade_ms=1000,
            cheer_only=False
        )

        self._update_starter_cards()
        self._update_baseball_field()
        if hasattr(self, "bench_tab_selector") and ("불펜" in self.bench_tab_selector.get() or "투수" in self.bench_tab_selector.get()):
            self._render_bench_pitchers()

        self.save_lineup(silent=True)

    def play_spotlight_walkup(self):
        """현재 스포트라이트(썸네일)에 표시된 선수의 등장곡만 즉시 재생"""
        self._cancel_pitcher_revert_timer()
        player_name = getattr(self, "current_spotlight_player", "")
        if player_name.strip() == "이제임스":
            player_name = "제임스"
        if not player_name:
            if self.slot_players and self.slot_players[0]:
                player_name = self.slot_players[0]
            else:
                return

        is_pitcher = getattr(self, "current_spotlight_is_pitcher", False)
        folder = self.audio_dir_var.get().strip()

        if is_pitcher:
            self.trigger_pitcher(player_name)
        else:
            walkup_file, cheer_file = self._get_audio_paths(player_name)
            if not walkup_file or not os.path.isfile(walkup_file):
                if cheer_file and os.path.isfile(cheer_file):
                    self.on_audio_status_update(f"ℹ️ [{player_name}] 등장곡이 없어 응원가로 재생합니다.", level="info")
                    walkup_file = ""
                else:
                    self.on_audio_status_update(f"⚠️ [{player_name}] 등장곡 음원 파일이 없습니다.", level="warning")
                    return

            slot_idx = 0
            if player_name in self.slot_players:
                slot_idx = self.slot_players.index(player_name) + 1

            self._update_scoreboard_spotlight(player_name, is_pitcher=False)
            self.audio_engine.play_batter_sequence(
                slot_num=slot_idx,
                player_name=player_name,
                walkup_file=walkup_file,
                cheer_file="",  # 등장곡만 재생 (응원가 제외)
                crossfade_ms=1000,
                cheer_only=False
            )

    def stop_playback(self):
        self._cancel_pitcher_revert_timer()
        self.audio_engine.stop(reason="모든 오디오 즉시 정지")

    def fadeout_playback(self):
        self._cancel_pitcher_revert_timer()
        self.audio_engine.fadeout(duration_ms=1500, reason="타자 아웃! 페이드아웃")

    # ----------------------------------------------------------------
    # 단축키 환경설정 로드 / 저장 / UI 동기화 / 설정 창
    # ----------------------------------------------------------------
    def _load_hotkeys(self):
        """hotkeys.json에서 사용자 정의 단축키를 로드 (없으면 기본값으로 파일 생성)"""
        loaded_map = dict(DEFAULT_HOTKEYS)
        file_existed = os.path.isfile(HOTKEYS_FILE)
        if file_existed:
            try:
                with open(HOTKEYS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        for action in DEFAULT_HOTKEYS:
                            if action in data:
                                loaded_map[action] = normalize_hotkey_string(str(data[action]))
            except Exception as e:
                print(f"[단축키 설정 로드 실패]: {e}")
        self.hotkeys = loaded_map
        self._rebuild_hotkey_lookup()
        if not file_existed:
            self._save_hotkeys(silent=True)

    def _save_hotkeys(self, silent: bool = False):
        """현재 단축키 설정을 hotkeys.json에 저장"""
        try:
            with open(HOTKEYS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.hotkeys, f, ensure_ascii=False, indent=2)
            self._rebuild_hotkey_lookup()
            self._refresh_hotkey_ui_labels()
            if not silent:
                self.on_audio_status_update(f"⌨️ 단축키 설정이 저장되었습니다 ({os.path.basename(HOTKEYS_FILE)})", level="info")
        except Exception as e:
            if not silent:
                messagebox.showerror("저장 오류", f"단축키 설정 저장 중 오류가 발생했습니다:\n{e}")

    def _rebuild_hotkey_lookup(self):
        """빠른 O(1) 단축키 매칭용 역방향 딕셔너리 생성"""
        lookup = {}
        for action, hk in self.hotkeys.items():
            norm = normalize_hotkey_string(hk)
            if norm:
                lookup[norm] = action
        self._hotkey_lookup = lookup

    def _refresh_hotkey_ui_labels(self):
        """변경된 단축키를 메인 UI의 모든 버튼 및 라벨에 즉시 반영"""
        try:
            w = self.winfo_width()
        except Exception:
            w = 1380

        nb_disp = format_hotkey_display(self.hotkeys.get("next_batter", ""), compact=(w < 520))
        nc_disp = format_hotkey_display(self.hotkeys.get("next_cheer", ""), compact=(w < 520))
        out_disp = format_hotkey_display(self.hotkeys.get("out", ""), compact=True)
        pit_disp = format_hotkey_display(self.hotkeys.get("pitcher", ""), compact=True)

        if hasattr(self, "next_button"):
            if w < 520:
                self.next_button.configure(text=f"⏭️ 다음 타자 ({nb_disp})")
            else:
                self.next_button.configure(text=f"⏭️ 다음 타자 자동재생 ({nb_disp})")

        if hasattr(self, "next_cheer_button"):
            if w < 520:
                self.next_cheer_button.configure(text=f"🎺 응원가만 ({nc_disp})")
            else:
                self.next_cheer_button.configure(text=f"🎺 응원가만 즉시재생 ({nc_disp})")

        if hasattr(self, "out_button"):
            self.out_button.configure(text=f"🔴 아웃 ({out_disp})")

        if hasattr(self, "pitcher_tip"):
            self.pitcher_tip.configure(text=f"원클릭 등판 ({pit_disp})")

        if hasattr(self, "slot_order_labels") and self.slot_order_labels:
            self._update_current_batter_ui()

        if hasattr(self, "bench_tab_selector") and "불펜" in self.bench_tab_selector.get():
            self.bench_tip.configure(text=f"※ 투수 카드를 클릭하면 즉시 마운드 등판곡 재생 ({pit_disp}) | [{out_disp}]으로 강판/종료")

    def open_settings_dialog(self, initial_tab: str = "👥 선수단 & 포지션"):
        """범용 배포판 통합 환경설정 창 (1. 선수단/포지션 | 2. 팀/테마 | 3. 단축키)"""
        if getattr(self, "_settings_win", None) is not None and self._settings_win.winfo_exists():
            self._settings_win.focus()
            self._settings_win.lift()
            return

        win = ctk.CTkToplevel(self)
        win.title(f"⚙️ 환경설정 - {ACTIVE_TEAM_CONFIG.get('team_name', 'TEAM')}")
        win.geometry("780x720")
        win.minsize(640, 540)
        win.configure(fg_color=get_active_theme()["bg_main"])
        win.transient(self)
        self._settings_win = win

        tabview = ctk.CTkTabview(
            win,
            corner_radius=10,
            fg_color=get_active_theme()["bg_panel"],
            segmented_button_selected_color=get_active_theme()["accent"],
            segmented_button_selected_hover_color=get_active_theme()["accent_hover"],
        )
        tabview.pack(fill="both", expand=True, padx=14, pady=12)

        tab_roster = tabview.add("👥 선수단 & 포지션")
        tab_team = tabview.add("🎨 팀 & 테마")
        tab_hotkeys = tabview.add("⌨️ 단축키")
        if initial_tab in ("👥 선수단 & 포지션", "🎨 팀 & 테마", "⌨️ 단축키"):
            tabview.set(initial_tab)

        # ============================================================
        # [TAB 1] 선수단 & 포지션 관리 (profiles/ & music/ 자동 스캔 연동)
        # ============================================================
        r_top = ctk.CTkFrame(tab_roster, fg_color="transparent")
        r_top.pack(fill="x", padx=8, pady=(6, 4))

        ctk.CTkLabel(
            r_top,
            text="💡 profiles 폴더에 '등번호_이름.png' (타자) / '등번호_이름_투수.png' (투수)를 넣으면 자동 인식됩니다.\n   투수 포지션을 SP(선발투수)로 지정하면 우측 선발 로테이션(최대 5명)에 자동 배치됩니다.",
            font=ctk.CTkFont(family="Malgun Gothic", size=10),
            text_color="#d6c8eb",
            justify="left",
            anchor="w"
        ).pack(side="left", fill="x", expand=True)

        r_bar = ctk.CTkFrame(tab_roster, fg_color="#120520", corner_radius=6)
        r_bar.pack(fill="x", padx=8, pady=(2, 6))

        filter_var = tk.StringVar(value="전체")
        roster_scroll = ctk.CTkScrollableFrame(tab_roster, corner_radius=8, fg_color="#140722", border_width=1, border_color="#3c1864")
        roster_scroll.pack(fill="both", expand=True, padx=8, pady=4)

        roster_widgets = {}

        def render_roster_rows():
            for child in roster_scroll.winfo_children():
                child.destroy()
            roster_widgets.clear()

            flt = filter_var.get()
            items = sorted(
                PLAYER_ROSTER.items(),
                key=lambda kv: (1 if kv[1].get("is_pitcher") else 0, int(kv[1].get("num")) if str(kv[1].get("num", "")).isdigit() else 999, kv[0])
            )

            for pname, entry in items:
                is_p = bool(entry.get("is_pitcher", False))
                if flt == "타자" and is_p:
                    continue
                if flt == "투수" and not is_p:
                    continue

                row = ctk.CTkFrame(roster_scroll, fg_color="#1f0d36", corner_radius=6, height=36)
                row.pack(fill="x", padx=4, pady=2)

                role_badge = ctk.CTkLabel(
                    row,
                    text="투수" if is_p else "타자",
                    width=36,
                    height=22,
                    corner_radius=4,
                    fg_color="#7209b7" if is_p else "#1d3557",
                    text_color="#ffd166" if is_p else "#a8dadc",
                    font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold")
                )
                role_badge.pack(side="left", padx=(6, 4), pady=5)

                num_var = tk.StringVar(value=str(entry.get("num", "")))
                num_entry = ctk.CTkEntry(row, textvariable=num_var, width=42, height=24, justify="center", font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"))
                num_entry.pack(side="left", padx=2)

                ctk.CTkLabel(
                    row,
                    text=pname,
                    width=82,
                    anchor="w",
                    font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                    text_color="#ffffff"
                ).pack(side="left", padx=(6, 4))

                has_img = pname in SCANNED_PROFILE_MAP
                audio_e = SCANNED_AUDIO_MAP.get(pname, {})
                has_aud = bool(audio_e.get("pitcher_walkup") if is_p else (audio_e.get("walkup") or audio_e.get("cheer")))

                ctk.CTkLabel(
                    row,
                    text="사진✓" if has_img else "사진✗",
                    width=42,
                    font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                    text_color="#2ecc71" if has_img else "#7f8c8d"
                ).pack(side="left", padx=2)

                ctk.CTkLabel(
                    row,
                    text="음원✓" if has_aud else "음원✗",
                    width=42,
                    font=ctk.CTkFont(family="Malgun Gothic", size=9, weight="bold"),
                    text_color="#2ecc71" if has_aud else "#7f8c8d"
                ).pack(side="left", padx=2)

                pos1_choices = PITCHER_POSITIONS if is_p else AVAILABLE_POSITIONS
                cur_pos1 = entry.get("pos1", "RP" if is_p else "DH")
                if cur_pos1 not in pos1_choices:
                    cur_pos1 = pos1_choices[0]

                ctk.CTkLabel(row, text="주:", font=ctk.CTkFont(family="Malgun Gothic", size=10), text_color="#ffd166").pack(side="left", padx=(8, 2))
                pos1_menu = ctk.CTkOptionMenu(row, values=pos1_choices, width=64, height=24, font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"))
                pos1_menu.set(cur_pos1)
                pos1_menu.pack(side="left", padx=2)

                pos2_choices = ["없음"] + (PITCHER_POSITIONS if is_p else (AVAILABLE_POSITIONS + ["IF", "OF"]))
                cur_pos2 = entry.get("pos2", "") or "없음"
                if cur_pos2 not in pos2_choices:
                    cur_pos2 = "없음"

                ctk.CTkLabel(row, text="부:", font=ctk.CTkFont(family="Malgun Gothic", size=10), text_color="#b8a7d1").pack(side="left", padx=(6, 2))
                pos2_menu = ctk.CTkOptionMenu(row, values=pos2_choices, width=68, height=24, font=ctk.CTkFont(family="Malgun Gothic", size=10))
                pos2_menu.set(cur_pos2)
                pos2_menu.pack(side="left", padx=2)

                def remove_player(p_target=pname):
                    if p_target in PLAYER_ROSTER:
                        del PLAYER_ROSTER[p_target]
                    for idx in range(9):
                        if self.slot_players[idx] == p_target:
                            self._set_slot_player(idx + 1, "")
                    self._save_roster(silent=True)
                    render_roster_rows()

                ctk.CTkButton(
                    row, text="✕", width=26, height=24, fg_color="#301548", hover_color="#d90429",
                    font=ctk.CTkFont(size=10, weight="bold"),
                    command=remove_player
                ).pack(side="right", padx=(4, 6))

                roster_widgets[pname] = (num_var, pos1_menu, pos2_menu, is_p)

        def rescan_and_reload():
            self.sync_folders_now()
            render_roster_rows()

        ctk.CTkSegmentedButton(
            r_bar, values=["전체", "타자", "투수"], variable=filter_var,
            command=lambda _: render_roster_rows(),
            height=26, font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold")
        ).pack(side="left", padx=6, pady=5)

        ctk.CTkButton(r_bar, text="🔄 폴더 스캔", width=88, height=26, fg_color="#5a189a", hover_color="#7b2cbf", font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"), command=rescan_and_reload).pack(side="right", padx=4, pady=5)
        ctk.CTkButton(r_bar, text="📂 profiles", width=78, height=26, fg_color="#2b124a", hover_color="#5a189a", font=ctk.CTkFont(family="Malgun Gothic", size=10), command=lambda: os.startfile(PROFILES_DIR)).pack(side="right", padx=2, pady=5)
        ctk.CTkButton(r_bar, text="📂 music", width=72, height=26, fg_color="#2b124a", hover_color="#5a189a", font=ctk.CTkFont(family="Malgun Gothic", size=10), command=lambda: os.startfile(self.audio_dir_var.get().strip() or MUSIC_DIR)).pack(side="right", padx=2, pady=5)

        render_roster_rows()

        def save_roster_edits():
            for pname, (num_var, pos1_menu, pos2_menu, is_p) in roster_widgets.items():
                if pname in PLAYER_ROSTER:
                    PLAYER_ROSTER[pname]["num"] = num_var.get().strip()
                    PLAYER_ROSTER[pname]["pos1"] = pos1_menu.get()
                    p2 = pos2_menu.get()
                    PLAYER_ROSTER[pname]["pos2"] = "" if p2 == "없음" else p2
            self._save_roster(silent=False)
            self._rebuild_starter_rotation_cards()
            for i in range(1, 10):
                self._set_slot_player(i, self.slot_players[i - 1])
                self._update_slot_indicator(i)
            self._render_current_bench_tab()
            self._update_baseball_field()
            if getattr(self, "current_spotlight_player", ""):
                self._update_scoreboard_spotlight(self.current_spotlight_player, is_pitcher=self.current_spotlight_is_pitcher)

        r_footer = ctk.CTkFrame(tab_roster, fg_color="transparent")
        r_footer.pack(fill="x", padx=8, pady=(4, 6))
        ctk.CTkButton(r_footer, text="💾 선수단 & 포지션 저장 및 적용", height=34, fg_color="#2a9d8f", hover_color="#2ec4b6", font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"), command=save_roster_edits).pack(side="right")

        # ============================================================
        # [TAB 2] 팀 이름 / 로고 / 테마 색상 커스터마이징
        # ============================================================
        t_box = ctk.CTkFrame(tab_team, fg_color="#140722", corner_radius=8, border_width=1, border_color="#3c1864")
        t_box.pack(fill="both", expand=True, padx=10, pady=10)

        team_name_var = tk.StringVar(value=ACTIVE_TEAM_CONFIG.get("team_name", "ASHLEY QUEENS"))
        team_kor_var = tk.StringVar(value=ACTIVE_TEAM_CONFIG.get("team_kor", "애슐리 퀸즈"))
        team_sub_var = tk.StringVar(value=ACTIVE_TEAM_CONFIG.get("subtitle", "KBO 전광판 라이브 응원 플레이어"))
        team_logo_var = tk.StringVar(value=ACTIVE_TEAM_CONFIG.get("logo_path", "assets/team_logo.png"))
        team_theme_var = tk.StringVar(value=ACTIVE_TEAM_CONFIG.get("theme_preset", "애슐리 퍼플 (보라/골드)"))

        def add_form_row(parent, label_text, var):
            f = ctk.CTkFrame(parent, fg_color="transparent")
            f.pack(fill="x", padx=16, pady=8)
            ctk.CTkLabel(f, text=label_text, width=130, anchor="w", font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"), text_color="#ffd166").pack(side="left")
            ent = ctk.CTkEntry(f, textvariable=var, height=32, font=ctk.CTkFont(family="Malgun Gothic", size=12))
            ent.pack(side="left", fill="x", expand=True)
            return f

        add_form_row(t_box, "팀 영문/메인명:", team_name_var)
        add_form_row(t_box, "팀 한글명:", team_kor_var)
        add_form_row(t_box, "상단 부제목:", team_sub_var)

        logo_row = add_form_row(t_box, "팀 로고 이미지:", team_logo_var)

        def pick_logo():
            fp = filedialog.askopenfilename(title="팀 로고 이미지 선택", filetypes=[("Image files", "*.png *.jpg *.jpeg")])
            if fp:
                try:
                    import shutil
                    ext = os.path.splitext(fp)[1].lower()
                    dst_logo = os.path.join(ASSETS_DIR, f"custom_logo{ext}")
                    os.makedirs(ASSETS_DIR, exist_ok=True)
                    shutil.copy2(fp, dst_logo)
                    team_logo_var.set(f"assets/custom_logo{ext}")
                except Exception:
                    team_logo_var.set(fp)

        ctk.CTkButton(logo_row, text="이미지 선택", width=90, height=32, fg_color="#5a189a", hover_color="#7b2cbf", font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"), command=pick_logo).pack(side="left", padx=(8, 0))

        theme_row = ctk.CTkFrame(t_box, fg_color="transparent")
        theme_row.pack(fill="x", padx=16, pady=12)
        ctk.CTkLabel(theme_row, text="구단 테마 색상:", width=130, anchor="w", font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"), text_color="#ffd166").pack(side="left")

        swatch_frame = ctk.CTkFrame(theme_row, width=90, height=30, corner_radius=6, border_width=2)

        def update_swatch(preset_name):
            th = THEME_PRESETS.get(preset_name, THEME_PRESETS["애슐리 퍼플 (보라/골드)"])
            swatch_frame.configure(fg_color=th["accent"], border_color=th["border"])

        theme_menu = ctk.CTkOptionMenu(
            theme_row,
            values=list(THEME_PRESETS.keys()),
            variable=team_theme_var,
            width=240,
            height=32,
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            command=update_swatch
        )
        theme_menu.pack(side="left")
        swatch_frame.pack(side="left", padx=12)
        update_swatch(team_theme_var.get())

        ctk.CTkLabel(
            t_box,
            text="💡 예) 한화 이글스 팬이라면 팀 메인명 'HANWHA EAGLES', 한글명 '한화 이글스', 테마 '한화 이글스 (오렌지/블랙)'을 선택하고\n   저장하면 전광판 색상과 로고가 즉시 한화 스타일로 바뀝니다!",
            font=ctk.CTkFont(family="Malgun Gothic", size=11),
            text_color="#b8a7d1",
            justify="left",
            anchor="w"
        ).pack(fill="x", padx=16, pady=(16, 8))

        def save_team_edits():
            ACTIVE_TEAM_CONFIG["team_name"] = team_name_var.get().strip() or "BASEBALL TEAM"
            ACTIVE_TEAM_CONFIG["team_kor"] = team_kor_var.get().strip() or "우리팀"
            ACTIVE_TEAM_CONFIG["subtitle"] = team_sub_var.get().strip() or "KBO 전광판 라이브 응원 플레이어"
            ACTIVE_TEAM_CONFIG["logo_path"] = team_logo_var.get().strip() or "assets/team_logo.png"
            ACTIVE_TEAM_CONFIG["theme_preset"] = team_theme_var.get()
            self._save_team_config(silent=False)
            win.configure(fg_color=get_active_theme()["bg_main"])

        ctk.CTkButton(t_box, text="💾 팀 & 테마 저장 및 즉시 적용", height=38, fg_color="#2a9d8f", hover_color="#2ec4b6", font=ctk.CTkFont(family="Malgun Gothic", size=13, weight="bold"), command=save_team_edits).pack(pady=16)

        # ============================================================
        # [TAB 3] 단축키 설정 바로가기 & 설정 파일 경로 안내
        # ============================================================
        hk_box = ctk.CTkFrame(tab_hotkeys, fg_color="#140722", corner_radius=8, border_width=1, border_color="#3c1864")
        hk_box.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(
            hk_box,
            text="⌨️ 단축키 배열 커스터마이징",
            font=ctk.CTkFont(family="Malgun Gothic", size=16, weight="bold"),
            text_color="#ffd166"
        ).pack(pady=(24, 8))

        summary_text = (
            f"• 다음 타자 자동재생: {format_hotkey_display(self.hotkeys.get('next_batter', ''))}\n"
            f"• 다음 타자 응원가만: {format_hotkey_display(self.hotkeys.get('next_cheer', ''))}\n"
            f"• 투수 등판곡 재생: {format_hotkey_display(self.hotkeys.get('pitcher', ''))}\n"
            f"• 타자 아웃 / 페이드아웃: {format_hotkey_display(self.hotkeys.get('out', ''))}\n\n"
            f"📄 설정 파일 위치: {HOTKEYS_FILE}"
        )
        ctk.CTkLabel(
            hk_box,
            text=summary_text,
            font=ctk.CTkFont(family="Malgun Gothic", size=12),
            text_color="#e0d6ee",
            justify="left"
        ).pack(pady=12)

        ctk.CTkButton(
            hk_box,
            text="⌨️ 22개 단축키 상세 편집 창 열기",
            width=260,
            height=42,
            fg_color="#7209b7",
            hover_color="#9d4edd",
            font=ctk.CTkFont(family="Malgun Gothic", size=13, weight="bold"),
            command=self.open_hotkey_settings
        ).pack(pady=12)

        ctk.CTkButton(
            hk_box,
            text="📂 config 설정 폴더 열기",
            width=200,
            height=32,
            fg_color="#2b124a",
            hover_color="#5a189a",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            command=lambda: os.startfile(CONFIG_DIR)
        ).pack(pady=4)

    def open_hotkey_settings(self):
        """단축키 배열을 자유롭게 편집할 수 있는 환경설정 창 오픈"""
        if self._hotkey_settings_win is not None and self._hotkey_settings_win.winfo_exists():
            self._hotkey_settings_win.focus()
            self._hotkey_settings_win.lift()
            return

        win = ctk.CTkToplevel(self)
        win.title("⚙️ 단축키 환경설정 - ASHLEY QUEENS")
        win.geometry("680x740")
        win.minsize(560, 520)
        win.configure(fg_color="#0e0517")
        win.transient(self)
        self._hotkey_settings_win = win
        self._hotkey_settings_open = True

        draft = dict(self.hotkeys)
        key_buttons = {}
        active_capture = {"action": None}

        # 상단 헤더 및 파일 경로 안내
        top_box = ctk.CTkFrame(win, corner_radius=8, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        top_box.pack(fill="x", padx=14, pady=(12, 6))

        ctk.CTkLabel(
            top_box,
            text="⌨️ 단축키 환경설정 (자유 키 배열 커스터마이징)",
            font=ctk.CTkFont(family="Malgun Gothic", size=15, weight="bold"),
            text_color="#ffd166"
        ).pack(anchor="w", padx=12, pady=(8, 2))

        path_row = ctk.CTkFrame(top_box, fg_color="transparent")
        path_row.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkLabel(
            path_row,
            text=f"📄 설정 파일 위치: {HOTKEYS_FILE}",
            font=ctk.CTkFont(family="Malgun Gothic", size=10),
            text_color="#b8a7d1",
            anchor="w"
        ).pack(side="left", fill="x", expand=True)

        def open_config_folder():
            try:
                os.startfile(APP_DIR)
            except Exception as e:
                messagebox.showerror("폴더 열기 실패", str(e))

        ctk.CTkButton(
            path_row,
            text="📂 폴더 열기",
            width=82,
            height=24,
            fg_color="#3c1864",
            hover_color="#7b2cbf",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=open_config_folder
        ).pack(side="right", padx=(6, 0))

        # 빠른 프리셋 & 보조키 일괄 변경 영역
        preset_box = ctk.CTkFrame(win, corner_radius=8, fg_color="#180a2b", border_width=1, border_color="#3c1864")
        preset_box.pack(fill="x", padx=14, pady=(2, 6))

        preset_row1 = ctk.CTkFrame(preset_box, fg_color="transparent")
        preset_row1.pack(fill="x", padx=10, pady=(6, 4))

        ctk.CTkLabel(
            preset_row1,
            text="⚡ 빠른 프리셋:",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            text_color="#ffd166"
        ).pack(side="left", padx=(0, 6))

        def refresh_all_buttons():
            # 중복 검사
            counts = {}
            for a, v in draft.items():
                nv = normalize_hotkey_string(v)
                if nv:
                    counts[nv] = counts.get(nv, 0) + 1

            dup_keys = [k for k, c in counts.items() if c > 1]
            if dup_keys:
                dup_str = ", ".join(format_hotkey_display(k, compact=True) for k in dup_keys)
                dup_warn_lbl.configure(text=f"⚠️ 중복된 단축키가 있습니다: {dup_str}", text_color="#ff6b6b")
            else:
                dup_warn_lbl.configure(text="💡 각 버튼 클릭 후 원하는 키(또는 조합키)를 누르세요. (ESC: 입력 취소 / ✕: 해제)", text_color="#b8a7d1")

            for action, btn in key_buttons.items():
                if active_capture["action"] == action:
                    btn.configure(text="⌨️ 키 입력 대기 중... (ESC 취소)", fg_color="#e85d04", border_color="#ffd166", text_color="#ffffff")
                else:
                    val = normalize_hotkey_string(draft.get(action, ""))
                    disp = format_hotkey_display(val)
                    is_dup = bool(val and counts.get(val, 0) > 1)
                    if is_dup:
                        btn.configure(text=f"⚠️ {disp}", fg_color="#780000", border_color="#ff6b6b", text_color="#ffffff")
                    elif not val:
                        btn.configure(text="미지정", fg_color="#1c0b2f", border_color="#4a2c6b", text_color="#8e82a3")
                    else:
                        btn.configure(text=disp, fg_color="#2b124a", border_color="#9d4edd", text_color="#ffffff")

        def apply_preset(mode: str):
            stop_capture()
            if mode == "default":
                draft.update(DEFAULT_HOTKEYS)
            elif mode == "fkeys":
                draft["next_batter"] = "f10"
                draft["next_cheer"] = "shift+f10"
                draft["pitcher"] = "f11"
                draft["out"] = "f12"
                for i in range(1, 10):
                    draft[f"slot_{i}"] = f"f{i}"
                    draft[f"cheer_{i}"] = f"ctrl+f{i}"
            elif mode == "numpad":
                draft["next_batter"] = "num+"
                draft["next_cheer"] = "shift+num+"
                draft["pitcher"] = "num*"
                draft["out"] = "num0"
                for i in range(1, 10):
                    draft[f"slot_{i}"] = f"num{i}"
                    draft[f"cheer_{i}"] = f"shift+num{i}"
            refresh_all_buttons()

        ctk.CTkButton(
            preset_row1, text="기본값 (Alt / Shift)", width=125, height=24,
            fg_color="#3c1864", hover_color="#7b2cbf",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=lambda: apply_preset("default")
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            preset_row1, text="F1~F9 / Ctrl+F1~F9", width=135, height=24,
            fg_color="#3c1864", hover_color="#7b2cbf",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=lambda: apply_preset("fkeys")
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            preset_row1, text="넘패드 (Num1~9)", width=120, height=24,
            fg_color="#3c1864", hover_color="#7b2cbf",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=lambda: apply_preset("numpad")
        ).pack(side="left", padx=3)

        # 보조키 일괄 변경 바
        preset_row2 = ctk.CTkFrame(preset_box, fg_color="transparent")
        preset_row2.pack(fill="x", padx=10, pady=(2, 6))

        mod_choices = ["Alt", "Ctrl", "Shift", "Ctrl+Alt", "Ctrl+Shift", "없음"]
        mod_map = {"Alt": "alt", "Ctrl": "ctrl", "Shift": "shift", "Ctrl+Alt": "ctrl+alt", "Ctrl+Shift": "ctrl+shift", "없음": ""}

        ctk.CTkLabel(preset_row2, text="타자(1~9) 보조키:", font=ctk.CTkFont(family="Malgun Gothic", size=10), text_color="#e0d6ee").pack(side="left", padx=(0, 4))
        slot_mod_menu = ctk.CTkOptionMenu(preset_row2, values=mod_choices, width=92, height=24, font=ctk.CTkFont(family="Malgun Gothic", size=10))
        slot_mod_menu.set("Alt")
        slot_mod_menu.pack(side="left", padx=(0, 4))

        def batch_set_modifier(prefix: str, choice: str):
            stop_capture()
            mod_str = mod_map.get(choice, "")
            for i in range(1, 10):
                cur = normalize_hotkey_string(draft.get(f"{prefix}_{i}", str(i)))
                base_key = cur.replace("num+", "numplus").split("+")[-1] if cur else str(i)
                if base_key == "numplus":
                    base_key = "num+"
                draft[f"{prefix}_{i}"] = normalize_hotkey_string(f"{mod_str}+{base_key}" if mod_str else base_key)
            refresh_all_buttons()

        ctk.CTkButton(
            preset_row2, text="적용", width=44, height=24, fg_color="#5a189a", hover_color="#7b2cbf",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=lambda: batch_set_modifier("slot", slot_mod_menu.get())
        ).pack(side="left", padx=(0, 12))

        ctk.CTkLabel(preset_row2, text="응원가만(1~9) 보조키:", font=ctk.CTkFont(family="Malgun Gothic", size=10), text_color="#e0d6ee").pack(side="left", padx=(0, 4))
        cheer_mod_menu = ctk.CTkOptionMenu(preset_row2, values=mod_choices, width=92, height=24, font=ctk.CTkFont(family="Malgun Gothic", size=10))
        cheer_mod_menu.set("Shift")
        cheer_mod_menu.pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            preset_row2, text="적용", width=44, height=24, fg_color="#e85d04", hover_color="#f48c06",
            font=ctk.CTkFont(family="Malgun Gothic", size=10, weight="bold"),
            command=lambda: batch_set_modifier("cheer", cheer_mod_menu.get())
        ).pack(side="left")

        # 상태 / 중복 안내 배너
        dup_warn_lbl = ctk.CTkLabel(
            win,
            text="💡 각 버튼 클릭 후 원하는 키(또는 조합키)를 누르세요. (ESC: 입력 취소 / ✕: 해제)",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            text_color="#b8a7d1"
        )
        dup_warn_lbl.pack(fill="x", padx=16, pady=(2, 4))

        # 스크롤 가능한 단축키 목록
        scroll = ctk.CTkScrollableFrame(win, corner_radius=8, fg_color="#140722", border_width=1, border_color="#3c1864")
        scroll.pack(fill="both", expand=True, padx=14, pady=4)

        def stop_capture():
            active_capture["action"] = None
            self._capturing_hotkey_callback = None

        def start_capture(action_key: str):
            active_capture["action"] = action_key
            refresh_all_buttons()

            def _on_captured(hk_str: str):
                if hk_str != "esc":
                    draft[action_key] = normalize_hotkey_string(hk_str)
                stop_capture()
                if win.winfo_exists():
                    refresh_all_buttons()

            self._capturing_hotkey_callback = _on_captured

        def clear_key(action_key: str):
            stop_capture()
            draft[action_key] = ""
            refresh_all_buttons()

        sections = [
            ("★ 주요 제어 단축키", ["next_batter", "next_cheer", "pitcher", "out"]),
            ("⚾ 1~9번 타자 시퀀스 재생 (등장곡 → 응원가)", [f"slot_{i}" for i in range(1, 10)]),
            ("🎺 1~9번 타자 응원가만 즉시재생", [f"cheer_{i}" for i in range(1, 10)]),
        ]

        for sec_title, actions in sections:
            ctk.CTkLabel(
                scroll,
                text=sec_title,
                font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
                text_color="#ffd166",
                anchor="w"
            ).pack(fill="x", padx=8, pady=(10, 4))

            for act in actions:
                row = ctk.CTkFrame(scroll, fg_color="#1f0d36", corner_radius=6, height=34)
                row.pack(fill="x", padx=6, pady=2)

                ctk.CTkLabel(
                    row,
                    text=HOTKEY_ACTION_LABELS.get(act, act),
                    font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                    text_color="#ffffff",
                    anchor="w"
                ).pack(side="left", padx=10, pady=5, fill="x", expand=True)

                clear_btn = ctk.CTkButton(
                    row,
                    text="✕",
                    width=28,
                    height=26,
                    fg_color="#301548",
                    hover_color="#d90429",
                    font=ctk.CTkFont(size=11, weight="bold"),
                    command=lambda a=act: clear_key(a)
                )
                clear_btn.pack(side="right", padx=(4, 8), pady=4)

                hk_btn = ctk.CTkButton(
                    row,
                    text="",
                    width=175,
                    height=26,
                    fg_color="#2b124a",
                    hover_color="#5a189a",
                    border_width=1,
                    border_color="#9d4edd",
                    font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
                    command=lambda a=act: start_capture(a)
                )
                hk_btn.pack(side="right", padx=2, pady=4)
                key_buttons[act] = hk_btn

        refresh_all_buttons()

        # 하단 저장 / 초기화 / 닫기 바
        footer = ctk.CTkFrame(win, fg_color="transparent")
        footer.pack(fill="x", padx=14, pady=(6, 12))

        def close_win():
            stop_capture()
            self._hotkey_settings_open = False
            self._hotkey_settings_win = None
            win.destroy()

        def save_and_close():
            stop_capture()
            self.hotkeys = {k: normalize_hotkey_string(draft.get(k, "")) for k in DEFAULT_HOTKEYS}
            self._save_hotkeys(silent=False)
            self._hotkey_settings_open = False
            self._hotkey_settings_win = None
            win.destroy()

        ctk.CTkButton(
            footer,
            text="↺ 기본값 복원",
            width=110,
            height=34,
            fg_color="#3c1864",
            hover_color="#5a189a",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            command=lambda: apply_preset("default")
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="닫기",
            width=80,
            height=34,
            fg_color="#2b124a",
            hover_color="#4a2c6b",
            font=ctk.CTkFont(family="Malgun Gothic", size=11, weight="bold"),
            command=close_win
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            footer,
            text="💾 저장 및 적용",
            width=130,
            height=34,
            fg_color="#2a9d8f",
            hover_color="#2ec4b6",
            font=ctk.CTkFont(family="Malgun Gothic", size=12, weight="bold"),
            command=save_and_close
        ).pack(side="right")

        win.protocol("WM_DELETE_WINDOW", close_win)

    def open_dev_console(self):
        """개발자 모드(--dev) 전용 실시간 진단 콘솔 창"""
        if getattr(self, "_dev_console_win", None) is not None and self._dev_console_win.winfo_exists():
            self._dev_console_win.focus()
            self._dev_console_win.lift()
            return

        win = ctk.CTkToplevel(self)
        win.title(f"🛠️ DEV CONSOLE - ASHLEY QUEENS v{APP_VERSION}")
        win.geometry("760x540")
        win.minsize(560, 380)
        win.configure(fg_color="#0e0517")
        win.transient(self)
        self._dev_console_win = win

        info_box = ctk.CTkFrame(win, corner_radius=8, fg_color="#180a2b", border_width=1, border_color="#ffd166")
        info_box.pack(fill="x", padx=12, pady=(10, 6))

        info_text = (
            f"• 실행 모드: {'DEV MODE' if DEV_MODE else 'RELEASE'} (Frozen: {getattr(sys, 'frozen', False)})\n"
            f"• 프로젝트 루트: {PROJECT_ROOT}\n"
            f"• 설정 폴더(config): {CONFIG_DIR}\n"
            f"• 음원 폴더: {self.audio_dir_var.get().strip()}\n"
            f"• 리소스 폴더(assets): {ASSETS_DIR}"
        )
        ctk.CTkLabel(
            info_box,
            text=info_text,
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color="#e0d6ee",
            justify="left",
            anchor="w"
        ).pack(fill="x", padx=10, pady=8)

        btn_bar = ctk.CTkFrame(win, fg_color="transparent")
        btn_bar.pack(fill="x", padx=12, pady=(0, 6))

        textbox = ctk.CTkTextbox(
            win,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color="#120520",
            text_color="#06d6a0",
            border_width=1,
            border_color="#3c1864"
        )
        textbox.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        def refresh_logs():
            if not win.winfo_exists():
                return
            with _DEV_LOG_LOCK:
                content = "\n".join(DEV_LOG_BUFFER)
            textbox.configure(state="normal")
            textbox.delete("1.0", "end")
            textbox.insert("end", content if content else "(아직 기록된 개발자 로그가 없습니다.)")
            textbox.see("end")
            textbox.configure(state="disabled")

        def dump_hotkeys():
            dev_log("HOTKEYS", json.dumps(self.hotkeys, ensure_ascii=False))
            refresh_logs()

        ctk.CTkButton(btn_bar, text="🔄 로그 새로고침", width=110, height=26, fg_color="#5a189a", hover_color="#7b2cbf", command=refresh_logs).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_bar, text="📋 단축키 덤프", width=105, height=26, fg_color="#3c1864", hover_color="#7b2cbf", command=dump_hotkeys).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_bar, text="📂 설정 폴더", width=95, height=26, fg_color="#2b124a", hover_color="#5a189a", command=lambda: os.startfile(CONFIG_DIR)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_bar, text="📂 로그 폴더", width=95, height=26, fg_color="#2b124a", hover_color="#5a189a", command=lambda: (os.makedirs(LOGS_DIR, exist_ok=True), os.startfile(LOGS_DIR))).pack(side="left")

        refresh_logs()

        def auto_refresh():
            if win.winfo_exists():
                refresh_logs()
                win.after(1000, auto_refresh)

        win.after(1000, auto_refresh)

    # ----------------------------------------------------------------
    # 글로벌 단축키 제어 (사용자 커스텀 키맵 + 하드웨어 레벨 직접 감지)
    # ----------------------------------------------------------------
    def _register_global_hotkeys(self):
        # 로우레벨 키보드 훅 등록:
        # win32api.GetAsyncKeyState()를 통해 OS 커널에서 Alt/Shift/Ctrl 물리적 눌림 상태를 직접 조회하여
        # KeyUp 누락이나 창 전환(Alt-Tab), 한글 IME 등으로 인한 키보드 먹통 버그를 100% 방지합니다.
        try:
            keyboard.hook(self._on_global_raw_key)
        except Exception as e:
            print(f"[글로벌 키보드 훅 등록 에러]: {e}")

    def _check_focus_condition(self) -> bool:
        if not getattr(self, "_focus_check_cached", True):
            return True
        target_proc = getattr(self, "_target_proc_cached", TARGET_PROCESS_NAME)
        return is_process_focused(target_proc)

    def _on_global_raw_key(self, event):
        if event.event_type != "down":
            return

        try:
            # 0x12: VK_MENU (Alt), 0x10: VK_SHIFT, 0x11: VK_CONTROL
            is_alt = bool(win32api.GetAsyncKeyState(0x12) & 0x8000)
            is_shift = bool(win32api.GetAsyncKeyState(0x10) & 0x8000)
            is_ctrl = bool(win32api.GetAsyncKeyState(0x11) & 0x8000)
        except Exception:
            is_alt = False
            is_shift = False
            is_ctrl = False

        hk_str = event_to_hotkey_string(event, is_ctrl, is_alt, is_shift)
        if not hk_str:
            return

        # 1. 단축키 설정 창에서 새 키를 입력 대기 중인 경우 캡처 우선 처리
        capture_cb = self._capturing_hotkey_callback
        if capture_cb is not None:
            self.after(0, lambda s=hk_str, cb=capture_cb: cb(s))
            return

        # 단축키 설정 창이 열려 있는 동안에는 오디오 트리거 방지 (스레드-세이프 플래그 사용)
        if getattr(self, "_hotkey_settings_open", False):
            return

        # 2. 포커스 검사 (체크박스 해제 시 통과, 게임 또는 본 앱 창 포커스 시 통과)
        if not self._check_focus_condition():
            return

        # 3. 사용자 커스텀 키맵에서 액션 조회
        action = self._hotkey_lookup.get(hk_str)

        # 넘패드 숫자키 호환 폴백: 'alt+num1'이 별도 지정되지 않았고 'alt+1'이 지정된 경우 자동 호환
        if not action and "num" in hk_str:
            alt_hk = hk_str.replace("num0", "0").replace("num1", "1").replace("num2", "2").replace("num3", "3").replace("num4", "4").replace("num5", "5").replace("num6", "6").replace("num7", "7").replace("num8", "8").replace("num9", "9")
            if alt_hk != hk_str:
                action = self._hotkey_lookup.get(alt_hk)

        if not action:
            return

        dev_log("KEY", f"scan={getattr(event, 'scan_code', 0)} hk='{hk_str}' -> action='{action}'")
        self._dispatch_hotkey_action(action)

    def _dispatch_hotkey_action(self, action: str):
        if action == "next_batter":
            self._on_next_hotkey_pressed()
        elif action == "next_cheer":
            self._on_next_cheer_hotkey_pressed()
        elif action == "pitcher":
            self._on_pitcher_hotkey_pressed()
        elif action == "out":
            self._on_out_hotkey_pressed()
        elif action.startswith("slot_"):
            try:
                self._on_hotkey_pressed(int(action.split("_")[1]))
            except Exception:
                pass
        elif action.startswith("cheer_"):
            try:
                self._on_cheer_hotkey_pressed(int(action.split("_")[1]))
            except Exception:
                pass

    def _on_hotkey_pressed(self, slot_idx: int):
        now = time.time()
        if now - self.last_hotkey_time < 0.25:
            return
        self.last_hotkey_time = now
        self.after(0, lambda: self.trigger_slot(slot_idx, cheer_only=False))

    def _on_cheer_hotkey_pressed(self, slot_idx: int):
        now = time.time()
        if now - self.last_hotkey_time < 0.25:
            return
        self.last_hotkey_time = now
        self.after(0, lambda: self.trigger_slot(slot_idx, cheer_only=True))

    def _on_next_hotkey_pressed(self):
        now = time.time()
        if now - self.last_next_hotkey_time < 0.3:
            return
        self.last_next_hotkey_time = now
        self.after(0, lambda: self.play_next_batter(cheer_only=False))

    def _on_next_cheer_hotkey_pressed(self):
        now = time.time()
        if now - self.last_next_cheer_hotkey_time < 0.3:
            return
        self.last_next_cheer_hotkey_time = now
        self.after(0, lambda: self.play_next_batter(cheer_only=True))

    def _on_pitcher_hotkey_pressed(self):
        now = time.time()
        if now - self.last_pitcher_hotkey_time < 0.3:
            return
        self.last_pitcher_hotkey_time = now

        target = self.current_pitcher
        if target == "이제임스":
            target = "제임스"
        if not target:
            sorted_pitchers = sorted(list(self.all_available_pitchers))
            if sorted_pitchers:
                target = sorted_pitchers[0]
            else:
                target = "권영호"

        if target:
            self.after(0, lambda: self.trigger_pitcher(target))

    def _on_out_hotkey_pressed(self):
        now = time.time()
        if now - self.last_hotkey_time < 0.25:
            return
        self.last_hotkey_time = now
        self.after(0, self.fadeout_playback)

    # ----------------------------------------------------------------
    # 상태 갱신 및 타이머 콜백
    # ----------------------------------------------------------------
    def on_audio_status_update(self, message: str, level: str = "info"):
        colors = {
            "walkup": "#ffd166",
            "waiting": "#f39c12",
            "cheer": "#06d6a0",
            "stopped": "#ef233c",
            "warning": "#f39c12",
            "error": "#ef233c",
            "idle": "#ffffff"
        }
        color = colors.get(level, "#ffffff")
        self.after(0, lambda: self.status_icon_label.configure(text=message, text_color=color))

        # 노래가 꺼지거나 완료되면 5초 무응답 시 선발투수 썸네일로 자동 전환
        if level in ("idle", "stopped"):
            if not getattr(self, "current_spotlight_is_pitcher", False):
                self._start_pitcher_revert_timer(5000)
        elif level in ("walkup", "cheer", "waiting"):
            self._cancel_pitcher_revert_timer()

    def _start_game_status_monitor(self):
        """psutil 프로세스 조회를 백그라운드 스레드에서 실행하여 창 이동/크기 조절 시 버벅임(170ms 블로킹) 완전 제거"""
        def _worker():
            while getattr(self, "_running", False):
                try:
                    target_proc = getattr(self, "_target_proc_cached", TARGET_PROCESS_NAME)
                    text, color = get_game_status_text(target_proc)
                    if (text, color) != self._last_game_status:
                        self._last_game_status = (text, color)
                        if getattr(self, "_running", False):
                            try:
                                self.after(0, lambda t=text, c=color: self.game_status_badge.configure(text=f"🎮 {t}", text_color=c))
                            except Exception:
                                pass
                except Exception:
                    pass
                # 2초 간격 대기 (종료 시 즉시 탈출)
                for _ in range(20):
                    if not getattr(self, "_running", False):
                        return
                    time.sleep(0.1)

        t = threading.Thread(target=_worker, daemon=True)
        t.start()

    # ----------------------------------------------------------------
    # 부드러운 창 이동 및 자유로운 축소/확대 반응형 레이아웃 엔진
    # ----------------------------------------------------------------
    def _on_window_configure(self, event):
        if event.widget is not self:
            return
        w, h = event.width, event.height
        # 창 위치만 이동할 때(크기 변화 없음)는 아무 작업도 하지 않아 드래그 이동이 100% 부드러움
        if w == self._last_win_w and h == self._last_win_h:
            return
        self._last_win_w = w
        self._last_win_h = h

        if self._resize_timer_id is not None:
            try:
                self.after_cancel(self._resize_timer_id)
            except Exception:
                pass
        # 크기 조절 완료 후 한 번에 레이아웃 반영 (드래그 중 잔상/프레임 드랍 방지)
        self._resize_timer_id = self.after(60, self._apply_responsive_layout)

    def _apply_responsive_layout(self):
        self._resize_timer_id = None
        if not getattr(self, "_running", False):
            return
        # 마우스 왼쪽 버튼을 누른 채 창 테두리를 드래그 중인 동안에는 무거운 위젯/이미지 재배치를 보류하여
        # 드래그 중 잔상과 버벅임을 완전히 방지하고, 마우스를 놓는 순간 한 번에 깔끔하게 반영
        try:
            if bool(win32api.GetAsyncKeyState(0x01) & 0x8000):
                self._resize_timer_id = self.after(60, self._apply_responsive_layout)
                return
        except Exception:
            pass
        try:
            w = self.winfo_width()
            h = self.winfo_height()
        except Exception:
            return
        if w < 100 or h < 100:
            return

        # 1. 창 크기에 따른 패널 표시 여부 결정
        flags = {
            "show_lineup": (w >= 860 and h >= 440),
            "show_pitchers": (w >= 1080 and h >= 520),
            "show_bottom": (h >= 700 and w >= 780),
            "show_subtitle": (w >= 820 and h >= 520),
            "show_game_badge": (w >= 620),
            "show_logo": (w >= 480),
            "show_gold_line": (h >= 420),
            "show_diamond": (w >= 560 and h >= 390),
            "show_next_bar": (h >= 340 and w >= 460),
            "show_brand_lbl": (h >= 380 and w >= 520),
            "show_tips": (w >= 1120),
        }

        prev = self._layout_flags

        # 헤더 요소 토글
        if flags["show_logo"] != prev.get("show_logo") and self.lbl_logo is not None:
            if flags["show_logo"]:
                self.lbl_logo.pack(side="left", padx=(0, 10), before=self.title_box)
            else:
                self.lbl_logo.pack_forget()

        if flags["show_subtitle"] != prev.get("show_subtitle"):
            if flags["show_subtitle"]:
                self.subtitle_label.pack(anchor="w")
            else:
                self.subtitle_label.pack_forget()

        if flags["show_game_badge"] != prev.get("show_game_badge"):
            if flags["show_game_badge"]:
                self.header_center.pack(side="left", expand=True, before=self.volume_frame)
            else:
                self.header_center.pack_forget()

        if flags["show_gold_line"] != prev.get("show_gold_line"):
            if flags["show_gold_line"]:
                self.gold_line_top.pack(side="top", fill="x", padx=14, pady=(2, 6), after=self.header_frame)
            else:
                self.gold_line_top.pack_forget()

        # 하단 대기석/설정 바 토글 (항상 body_container보다 먼저 side="bottom" 배치)
        if flags["show_bottom"] != prev.get("show_bottom"):
            if flags["show_bottom"]:
                self.bottom_container.pack(side="bottom", fill="x", padx=14, pady=(2, 6), before=self.body_container)
            else:
                self.bottom_container.pack_forget()

        # 좌측 라인업 / 우측 투수 로테이션 토글 (항상 center_outer보다 먼저 배치)
        if flags["show_lineup"] != prev.get("show_lineup"):
            if flags["show_lineup"]:
                self.lineup_outer.pack(side="left", fill="y", padx=(0, 6), pady=2, before=self.center_outer)
            else:
                self.lineup_outer.pack_forget()

        if flags["show_pitchers"] != prev.get("show_pitchers"):
            if flags["show_pitchers"]:
                self.pitcher_panel.pack(side="right", fill="y", padx=(6, 0), pady=2, before=self.center_outer)
            else:
                self.pitcher_panel.pack_forget()

        # 중앙 스포트라이트 내부 요소 토글
        if flags["show_next_bar"] != prev.get("show_next_bar"):
            if flags["show_next_bar"]:
                self.next_frame.pack(fill="x", pady=(2, 6), before=self.buttons_row)
            else:
                self.next_frame.pack_forget()

        if flags["show_brand_lbl"] != prev.get("show_brand_lbl"):
            if flags["show_brand_lbl"]:
                self.lbl_team_brand.pack(anchor="w", pady=(2, 0), before=self.lbl_spotlight_name)
            else:
                self.lbl_team_brand.pack_forget()

        if flags["show_diamond"] != prev.get("show_diamond"):
            if flags["show_diamond"]:
                self.diamond_frame.pack(fill="both", expand=True, pady=(2, 0))
            else:
                self.diamond_frame.pack_forget()

        if flags["show_tips"] != prev.get("show_tips"):
            if flags["show_tips"]:
                self.lineup_tip.pack(side="right")
                self.bench_tip.pack(side="right")
            else:
                self.lineup_tip.pack_forget()
                self.bench_tip.pack_forget()

        self._layout_flags = flags

        # 2. 비례 너비/높이 동적 조절
        slider_w = 130 if w >= 760 else (90 if w >= 520 else 65)
        self.volume_slider.configure(width=slider_w)

        title_sz = 20 if w >= 720 else (15 if w >= 480 else 13)
        self.title_label.configure(font=ctk.CTkFont(family="Malgun Gothic", size=title_sz, weight="bold"))

        lineup_w = 0
        if flags["show_lineup"]:
            lineup_w = max(320, min(435, int(w * 0.315)))
            self.lineup_outer.configure(width=lineup_w)

        pitcher_w = 0
        if flags["show_pitchers"]:
            pitcher_w = max(145, min(185, int(w * 0.135)))
            self.pitcher_panel.configure(width=pitcher_w)

        # 하단 재생 버튼 영역 높이 및 텍스트 간결화
        if flags["show_next_bar"]:
            lower_h = 115 if h >= 720 else 94
            btn_h = 44 if h >= 720 else 36
        else:
            lower_h = 46
            btn_h = 36
        self.lower_content.configure(height=lower_h)
        self.next_button.configure(height=btn_h)
        self.next_cheer_button.configure(height=btn_h)

        nb_disp = format_hotkey_display(self.hotkeys.get("next_batter", ""), compact=(w < 520))
        nc_disp = format_hotkey_display(self.hotkeys.get("next_cheer", ""), compact=(w < 520))
        if w < 520:
            self.next_button.configure(text=f"⏭️ 다음 타자 ({nb_disp})")
            self.next_cheer_button.configure(text=f"🎺 응원가만 ({nc_disp})")
        else:
            self.next_button.configure(text=f"⏭️ 다음 타자 자동재생 ({nb_disp})")
            self.next_cheer_button.configure(text=f"🎺 응원가만 즉시재생 ({nc_disp})")

        # 3. 중앙 스포트라이트 3:4 사진 & 이름 폰트 & 다이아몬드 비례 스케일링
        center_w = max(280, w - lineup_w - pitcher_w - 50)
        header_h = 68 if flags["show_subtitle"] else 50
        bottom_h = 185 if flags["show_bottom"] else 0
        spotlight_avail_h = max(160, h - header_h - bottom_h - lower_h - 55)

        # 3:4 세로 사진 크기 계산 (최소 78x104 ~ 최대 240x320)
        max_photo_h_by_h = max(104, spotlight_avail_h - 92)
        max_photo_w_by_w = max(78, int(center_w * (0.38 if flags["show_diamond"] else 0.42)))
        photo_h = min(320, max_photo_h_by_h, int(max_photo_w_by_w * 4 / 3))
        photo_h = max(96, photo_h)
        photo_w = max(72, int(photo_h * 3 / 4))

        col_w = max(photo_w + 15, 195 if center_w >= 460 else (155 if center_w >= 360 else 125))
        self.photo_column.configure(width=col_w)
        self.spotlight_photo_frame.configure(width=photo_w + 5, height=photo_h + 5)

        old_pw, old_ph = self._current_photo_size
        if abs(photo_w - old_pw) >= 8 or abs(photo_h - old_ph) >= 8:
            self._current_photo_size = (photo_w, photo_h)
            player = getattr(self, "current_spotlight_player", "백찬하")
            is_p = getattr(self, "current_spotlight_is_pitcher", False)
            folder = self.audio_dir_var.get().strip()
            pil_img = get_player_spotlight_image(folder, player, is_pitcher=is_p, target_size=(photo_w, photo_h))
            self.spotlight_ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(photo_w, photo_h))
            self.spotlight_photo_lbl.configure(image=self.spotlight_ctk_img)

        # 초대형 이름 폰트 크기 비례 조절 (22pt ~ 52pt)
        target_font_sz = max(22, min(52, int(min(center_w / 11.0, spotlight_avail_h / 7.5))))
        if abs(target_font_sz - self._current_name_font_size) >= 3:
            self._current_name_font_size = target_font_sz
            self.lbl_spotlight_name.configure(
                font=ctk.CTkFont(family="Malgun Gothic", size=target_font_sz, weight="bold")
            )

        # 야구장 다이아몬드 크기 비례 조절
        if flags["show_diamond"]:
            info_w = max(140, center_w - col_w - 40)
            info_diamond_h = max(100, spotlight_avail_h - target_font_sz - 105)
            d_w = min(270, max(130, info_w - 16), int(info_diamond_h * 270 / 210))
            d_h = max(100, int(d_w * 210 / 270))
            old_dw, old_dh = self._current_diamond_size
            if abs(d_w - old_dw) >= 10 or abs(d_h - old_dh) >= 10:
                self._current_diamond_size = (d_w, d_h)
                self._update_baseball_field()

    def _on_volume_change(self, value):
        volume = float(value) / 100.0
        self.audio_engine.set_volume(volume)
        self.volume_label.configure(text=f"🔊 볼륨: {int(value)}%")

    def _browse_audio_dir(self):
        selected = filedialog.askdirectory(initialdir=self.audio_dir_var.get(), title="응원가 음원 폴더 선택")
        if selected:
            self.audio_dir_var.set(selected)
            self._refresh_available_players()
            self._reload_starter_photos()
            for i in range(1, 10):
                self._update_slot_indicator(i)

    def on_closing(self):
        self._running = False
        if self._resize_timer_id is not None:
            try:
                self.after_cancel(self._resize_timer_id)
            except Exception:
                pass
            self._resize_timer_id = None
        self._cancel_pitcher_revert_timer()
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        self.audio_engine.stop(reason="애플리케이션 종료")
        self.save_lineup(silent=True)
        self.destroy()


# ====================================================================
# 프로그램 시작점
# ====================================================================
if __name__ == "__main__":
    app = SMB4CheerPlayerApp()
    app.mainloop()
