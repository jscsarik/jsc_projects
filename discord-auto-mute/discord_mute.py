# -*- coding: utf-8 -*-
"""
DiscordAutoMute - 음성인식 기반 Discord 자동 음소거 & 자동 연동 매니저
Developer: 정승찬 (jscsarik)

동작 구조:
1. 최초 1회 실행 시 Windows 시작프로그램(HKCU\\...\\Run)에 자동 등록되고 백그라운드 감시자(--watch) 가동.
2. Discord / Discord Canary / PTB 실행 감지 시 -> 음성인식 세션(--active) 자동 시작 (시스템 트레이 표시).
3. Discord 종료 감지 시 -> 마이크 즉시 해제 후 음성인식 세션(--active) 자동 종료.
4. 실행 중 다시 더블클릭 시 -> 실시간 음성인식 상태/로그 창을 화면에 표시.
"""

import os
import sys
import time
import queue
import ctypes
import winreg
import psutil
import pyaudio
import keyboard
import datetime
import threading
import subprocess
from pathlib import Path

import speech_recognition as sr
from PIL import Image, ImageDraw
import pystray
import tkinter as tk
from tkinter import scrolledtext, messagebox


APP_NAME = "DiscordAutoMute"
REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MUTEX_WATCHER = "Local\\JSC_DiscordAutoMute_Watcher_v2"
MUTEX_ACTIVE = "Local\\JSC_DiscordAutoMute_Active_v2"

DISCORD_PROCESS_NAMES = {
    "discord.exe": "Discord",
    "discordcanary.exe": "Discord Canary",
    "discordptb.exe": "Discord PTB",
    "discorddevelopment.exe": "Discord Development",
}

EXCLUDE_MIC_KEYWORDS = [
    "dualsense", "controller", "wireless controller",
    "steam streaming", "virtual desktop", "stereo mix",
    "스테레오 믹스", "mapper", "hands-free", "handsfree",
]
PREFERRED_MIC_KEYWORDS = [
    "c270", "webcam", "logi", "headset", "헤드셋",
    "airpods", "wh-1000xm", "realtek", "마이크", "microphone", "mic",
]


def _clean(kws):
    return tuple(kw.lower().replace(" ", "") for kw in kws)


MIC_OFF_DIRECT = _clean([
    "마이크오프", "마이크off", "마이크어프", "마이클오프", "마이클off",
    "마이코프", "마이크어플", "michaelof", "michaeloff", "마익크",
    "마이크로폰오프", "마이크꺼", "마이크음소거", "아마이크오프", "마이크꺼줘",
    "마이크끄기", "마이크꺼봐", "마이크좀꺼줘", "마이크닫아", "음소거해줘", "음소거",
])
MIC_ON_DIRECT = _clean([
    "마이크온", "마이크on", "마이클온", "마이클on", "마이콘",
    "마이크로폰온", "마이크켜", "마이크켜줘", "마이크온해줘", "마이크키기",
    "마이크켜봐", "마이크열어", "음소거해제", "음소거풀어",
])
MIC_KEYWORDS = _clean(["마이크", "마이클", "mic", "michael", "마코", "마이"])
OFF_KEYWORDS = _clean(["오프", "off", "of", "어플", "어프", "꺼", "음소거", "끄", "꺼줘", "닫아", "꺼봐"])
ON_KEYWORDS = _clean(["온", "on", "켜", "켜줘", "켜기", "키기", "풀어", "풀어줘", "열어", "켜봐"])
OFF_SOLO = _clean(["오프", "off", "어프", "of", "마이크", "마이클", "mic"])
ON_SOLO = _clean(["온", "on", "켜", "켜기", "키기"])
STREAM_OFF_KEYWORDS = _clean([
    "방송오프", "방송off", "방송종료", "방송꺼", "방송중단", "방송꺼줘", "방종",
    "방송종료해", "화면공유종료", "화면공유꺼", "화공꺼", "화공종료", "화면공유끄기", "방송끄기",
])


def get_state_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


STATE_DIR = get_state_dir()
SHOW_UI_SIGNAL = STATE_DIR / "show_ui.flag"
STOP_ALL_SIGNAL = STATE_DIR / "stop_all.flag"
LOG_FILE = STATE_DIR / "discord_mute_log.txt"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_launch_command(mode_arg: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, mode_arg]
    return [sys.executable, os.path.abspath(__file__), mode_arg]


def spawn_detached(args: list[str]):
    env = os.environ.copy()
    # PyInstaller --onefile 자식 프로세스가 부모의 임시 _MEI 폴더에 묶이지 않도록 필수 설정
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(
        args,
        env=env,
        creationflags=creationflags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def register_startup() -> bool:
    """Windows 시작 프로그램(HKCU\\...\\Run)에 --watch 모드로 자동 등록"""
    try:
        if getattr(sys, "frozen", False):
            cmd = f'"{sys.executable}" --watch'
        else:
            pyw = sys.executable.replace("python.exe", "pythonw.exe")
            exe = pyw if os.path.exists(pyw) else sys.executable
            cmd = f'"{exe}" "{os.path.abspath(__file__)}" --watch'

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        return True
    except Exception:
        return False


def unregister_startup() -> bool:
    """Windows 시작 프로그램 등록 해제"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_NAME)
        return True
    except FileNotFoundError:
        return True
    except Exception:
        return False


def is_startup_registered() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except Exception:
        return False


def acquire_mutex(name: str):
    """단일 인스턴스 보장용 Win32 Named Mutex 획득. 이미 존재하면 None 반환."""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, True, name)
    ERROR_ALREADY_EXISTS = 183
    if not handle:
        return None
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle


def is_mutex_held(name: str) -> bool:
    handle = acquire_mutex(name)
    if handle is None:
        return True
    ctypes.windll.kernel32.CloseHandle(handle)
    return False


def get_running_discord_name() -> str | None:
    for proc in psutil.process_iter(["name"]):
        try:
            name = proc.info.get("name")
            if name:
                low = name.lower()
                if low in DISCORD_PROCESS_NAMES:
                    return DISCORD_PROCESS_NAMES[low]
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    return None


def get_best_microphone():
    p = pyaudio.PyAudio()
    default_idx = None
    default_name = ""
    try:
        def_info = p.get_default_input_device_info()
        default_idx = def_info.get("index")
        default_name = def_info.get("name", "")
    except Exception:
        pass

    candidates = []
    for i in range(p.get_device_count()):
        try:
            info = p.get_device_info_by_index(i)
            if info.get("maxInputChannels", 0) > 0 and info.get("hostApi") == 0:
                name = info.get("name", "")
                name_lower = name.lower()
                is_excluded = any(k in name_lower for k in EXCLUDE_MIC_KEYWORDS)
                is_preferred = any(k in name_lower for k in PREFERRED_MIC_KEYWORDS)
                candidates.append((i, name, is_preferred, is_excluded, (i == default_idx)))
        except Exception:
            pass
    p.terminate()

    for idx, name, pref, excl, is_def in candidates:
        if pref and not excl:
            return idx, name
    if default_idx is not None:
        for idx, name, pref, excl, is_def in candidates:
            if is_def and not excl:
                return idx, name
    for idx, name, pref, excl, is_def in candidates:
        if not excl:
            return idx, name
    return default_idx, default_name or "기본 마이크"


def send_discord_hotkey(hotkey_str: str):
    try:
        keys = [k.strip() for k in hotkey_str.split("+")]
        for k in keys:
            keyboard.press(k)
        time.sleep(0.08)
        for k in reversed(keys):
            keyboard.release(k)
    except Exception:
        try:
            keyboard.send(hotkey_str)
        except Exception:
            pass


def create_tray_icon_image(active: bool = True) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bg = (34, 197, 94, 255) if active else (100, 116, 139, 255)
    draw.ellipse((4, 4, 60, 60), fill=bg)
    # 마이크 심볼
    draw.rounded_rectangle((24, 14, 40, 36), radius=8, fill=(255, 255, 255, 255))
    draw.arc((18, 22, 46, 44), start=0, end=180, fill=(255, 255, 255, 255), width=4)
    draw.line((32, 44, 32, 52), fill=(255, 255, 255, 255), width=4)
    draw.line((23, 52, 41, 52), fill=(255, 255, 255, 255), width=4)
    return img


def append_log_file(line: str):
    try:
        lines = []
        if LOG_FILE.is_file():
            lines = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
        lines.append(line)
        lines = lines[-120:]
        LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass


# ====================================================================
# [모드 1] 백그라운드 초경량 감시자 (--watch)
# Discord 실행 시 -> --active 자동 실행
# Discord 종료 시 -> --active 자동 종료 확인 후 대기
# ====================================================================
def run_watcher():
    STOP_ALL_SIGNAL.unlink(missing_ok=True)
    mutex = acquire_mutex(MUTEX_WATCHER)
    if mutex is None:
        return  # 이미 감시자가 실행 중

    active_proc = None
    was_discord_running = False

    while True:
        if STOP_ALL_SIGNAL.is_file():
            STOP_ALL_SIGNAL.unlink(missing_ok=True)
            if active_proc and active_proc.poll() is None:
                try:
                    active_proc.terminate()
                except Exception:
                    pass
            break

        discord_name = get_running_discord_name()
        if discord_name:
            if not is_mutex_held(MUTEX_ACTIVE):
                # Discord가 켜졌거나 활성 세션이 없으면 즉시 자동 기동!
                active_proc = spawn_detached(get_launch_command("--active"))
                time.sleep(2.5)
            was_discord_running = True
        else:
            if was_discord_running:
                was_discord_running = False
                if active_proc and active_proc.poll() is None:
                    try:
                        active_proc.wait(timeout=4)
                    except Exception:
                        try:
                            active_proc.terminate()
                        except Exception:
                            pass
                active_proc = None

        time.sleep(2.0)


# ====================================================================
# [모드 2] 활성 음성인식 세션 (--active)
# Discord가 켜져 있는 동안만 실행되며, Discord 종료 시 즉시 자동 종료!
# ====================================================================
class ActiveVoiceSession:
    def __init__(self, show_ui_initially: bool = False):
        self.stop_event = threading.Event()
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.log_history: list[str] = []
        self.discord_name = get_running_discord_name() or "Discord"
        self.mic_name = "탐색 중..."
        self.show_ui_initially = show_ui_initially
        self.root: tk.Tk | None = None
        self.log_widget: scrolledtext.ScrolledText | None = None
        self.status_label: tk.Label | None = None
        self.tray_icon: pystray.Icon | None = None

    def log(self, msg: str):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        self.log_history.append(line)
        if len(self.log_history) > 150:
            self.log_history = self.log_history[-150:]
        append_log_file(line)
        self.log_queue.put(line)

    def _voice_worker(self):
        recognizer = sr.Recognizer()
        self.log(f"{self.discord_name} 감지됨! 음성인식 자동 시작.")
        if not is_admin():
            self.log("[참고] 일반 권한 실행 중 (전체화면 게임 중 인식이 안 되면 관리자 권한으로 1회 실행 권장)")

        while not self.stop_event.is_set():
            if not get_running_discord_name():
                self.log(f"{self.discord_name} 종료 감지 -> 자동 종료합니다.")
                self.request_shutdown()
                return

            mic_idx, mic_name = get_best_microphone()
            self.mic_name = mic_name
            self.log(f"마이크 연결: '{mic_name}' (장치 #{mic_idx})")

            try:
                mic_source = sr.Microphone(device_index=mic_idx) if mic_idx is not None else sr.Microphone()
            except Exception as e:
                self.log(f"[경고] 지정 마이크 열기 실패({e}), 기본 마이크로 연결 시도")
                try:
                    mic_source = sr.Microphone()
                except Exception as e2:
                    self.log(f"[오류] 마이크 장치를 열 수 없습니다: {e2}")
                    time.sleep(3)
                    continue

            try:
                with mic_source as source:
                    self.log("주변 소음 보정 중...")
                    recognizer.adjust_for_ambient_noise(source, duration=0.8)
                    if recognizer.energy_threshold < 200:
                        recognizer.energy_threshold = 200
                    recognizer.dynamic_energy_threshold = True
                    recognizer.pause_threshold = 0.5
                    recognizer.phrase_threshold = 0.2
                    recognizer.non_speaking_duration = 0.3
                    self.log("음성 명령 대기 중 ('마이크 오프' / '좀 있다 올게' / '방송 종료')")

                    while not self.stop_event.is_set():
                        if not get_running_discord_name():
                            self.log(f"{self.discord_name} 종료 감지 -> 마이크 해제 및 자동 종료!")
                            self.request_shutdown()
                            return

                        try:
                            audio = recognizer.listen(source, timeout=1.0, phrase_time_limit=5)
                            text = recognizer.recognize_google(audio, language="ko-KR")
                            self.log(f"인식됨: '{text}'")
                            self._handle_command(text)
                        except sr.WaitTimeoutError:
                            pass
                        except sr.UnknownValueError:
                            pass
                        except sr.RequestError as e:
                            self.log(f"[네트워크 오류] 구글 음성 API 요청 실패: {e}")
                            time.sleep(2)
                        except Exception as e:
                            self.log(f"[마이크 스트림 오류] 재연결 시도: {e}")
                            time.sleep(1.5)
                            break
            except Exception as e:
                self.log(f"[오류] 마이크 세션 예외: {e}")
                time.sleep(2)

    def _handle_command(self, text: str):
        text_clean = text.lower().replace(" ", "")

        is_disconnect = any(
            kw in text_clean
            for kw in ["좀이따", "좀있다", "좀잇다", "이따옴", "좀이따옴", "좀있다옴", "이따가", "연결끊기", "채널나가기"]
        )

        is_mute = False
        if not is_disconnect:
            is_mute = (
                any(kw in text_clean for kw in ["마이크", "마이클", "음소거", "뮤트", "마이코프", "마이콘", "mic"])
                or any(d in text_clean for d in MIC_OFF_DIRECT)
                or any(d in text_clean for d in MIC_ON_DIRECT)
            )
            if not is_mute:
                for m_kw in MIC_KEYWORDS:
                    if m_kw in text_clean and any(o_kw in text_clean for o_kw in OFF_KEYWORDS):
                        is_mute = True
                        break
            if not is_mute and (text_clean in OFF_SOLO or text_clean in ON_SOLO):
                is_mute = True

        is_stream_off = False
        if not is_disconnect and not is_mute:
            is_stream_off = any(kw in text_clean for kw in ["방송", "화공", "방종", "화면공유"]) or any(
                kw in text_clean for kw in STREAM_OFF_KEYWORDS
            )

        if is_disconnect:
            self.log("▶ [실행] 통화 연결 끊기 (Ctrl + Page Up)")
            send_discord_hotkey("ctrl+page up")
            time.sleep(0.5)
        elif is_mute:
            self.log("▶ [실행] 마이크 음소거 전환 (Ctrl + Page Down)")
            send_discord_hotkey("ctrl+page down")
            time.sleep(0.5)
        elif is_stream_off:
            self.log("▶ [실행] 방송/화면공유 종료 (Alt + Page Up)")
            send_discord_hotkey("alt+page up")
            time.sleep(0.5)

    def _build_ui(self):
        root = tk.Tk()
        self.root = root
        root.title("DiscordAutoMute - 실시간 음성인식 상태 (정승찬)")
        root.geometry("560x430")
        root.configure(bg="#111827")
        root.resizable(True, True)
        root.protocol("WM_DELETE_WINDOW", self.hide_window)

        header = tk.Frame(root, bg="#1f2937", padx=14, pady=10)
        header.pack(fill="x")
        tk.Label(
            header,
            text="🎙️ DiscordAutoMute (자동 연동 작동 중)",
            font=("Malgun Gothic", 12, "bold"),
            fg="#4ade80",
            bg="#1f2937",
        ).pack(anchor="w")

        self.status_label = tk.Label(
            header,
            text=f"연동 대상: {self.discord_name}  |  Discord 종료 시 자동 꺼짐",
            font=("Malgun Gothic", 9),
            fg="#d1d5db",
            bg="#1f2937",
        )
        self.status_label.pack(anchor="w", pady=(3, 0))

        guide = tk.Frame(root, bg="#1e293b", padx=12, pady=8)
        guide.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(
            guide,
            text="📌 단축키 연동 안내 (Discord 설정 ➔ 단축키)\n"
                 "• '마이크 오프 / 켜 / 음소거' ➔ Ctrl + Page Down (마이크 음소거 전환)\n"
                 "• '좀 있다 올게 / 나갈게'     ➔ Ctrl + Page Up   (음성 채널 연결 끊기)\n"
                 "• '방송 종료 / 화공 꺼'       ➔ Alt + Page Up    (화면 공유 토글)",
            justify="left",
            font=("Malgun Gothic", 9),
            fg="#e2e8f0",
            bg="#1e293b",
        ).pack(anchor="w")

        self.log_widget = scrolledtext.ScrolledText(
            root,
            bg="#0b1120",
            fg="#e5e7eb",
            font=("Consolas", 9),
            state="disabled",
            relief="flat",
            borderwidth=0,
        )
        self.log_widget.pack(fill="both", expand=True, padx=12, pady=6)

        btn_bar = tk.Frame(root, bg="#111827", pady=8)
        btn_bar.pack(fill="x", padx=12)

        tk.Button(
            btn_bar,
            text="트레이로 숨기기",
            command=self.hide_window,
            bg="#2563eb",
            fg="white",
            font=("Malgun Gothic", 9, "bold"),
            relief="flat",
            padx=12,
            pady=5,
        ).pack(side="left")

        tk.Button(
            btn_bar,
            text="자동 연동 해제 & 완전 종료",
            command=self.disable_and_quit_all,
            bg="#dc2626",
            fg="white",
            font=("Malgun Gothic", 9, "bold"),
            relief="flat",
            padx=12,
            pady=5,
        ).pack(side="right")

        if not self.show_ui_initially:
            root.withdraw()
        else:
            root.deiconify()
            root.lift()

    def show_window(self):
        if self.root:
            self.root.after(0, self._do_show_window)

    def _do_show_window(self):
        if not self.root:
            return
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def hide_window(self):
        if self.root:
            self.root.withdraw()

    def show_shortcut_guide(self):
        if self.root:
            self.root.after(
                0,
                lambda: messagebox.showinfo(
                    "Discord 단축키 설정 가이드",
                    "Discord 좌측 하단 [사용자 설정] ➔ [단축키]에서 등록하세요:\n\n"
                    "1. 마이크 음소거 전환 : Ctrl + Page Down\n"
                    "   (말할 단어: '마이크 오프', '마이크 켜', '음소거')\n\n"
                    "2. 음성 채널 연결 끊기 : Ctrl + Page Up\n"
                    "   (말할 단어: '좀 있다 올게', '이따옴', '연결 끊기')\n\n"
                    "3. 화면 공유 토글 (선택) : Alt + Page Up\n"
                    "   (말할 단어: '방송 종료', '방종', '화공 꺼')",
                ),
            )

    def disable_and_quit_all(self):
        unregister_startup()
        try:
            STOP_ALL_SIGNAL.write_text("stop", encoding="utf-8")
        except Exception:
            pass
        self.request_shutdown()

    def request_shutdown(self):
        self.stop_event.set()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        if self.root:
            try:
                self.root.after(0, self._do_quit)
            except Exception:
                pass

    def _do_quit(self):
        if self.root:
            try:
                self.root.quit()
                self.root.destroy()
            except Exception:
                pass

    def _poll_ui(self):
        if self.stop_event.is_set():
            self._do_quit()
            return

        # 다른 프로세스에서 창 열기 요청이 왔는지 확인
        if SHOW_UI_SIGNAL.is_file():
            SHOW_UI_SIGNAL.unlink(missing_ok=True)
            self._do_show_window()

        if STOP_ALL_SIGNAL.is_file():
            self.request_shutdown()
            return

        if self.status_label:
            self.status_label.config(
                text=f"연동: {self.discord_name}  |  마이크: {self.mic_name[:34]}  |  디코 종료 시 자동 꺼짐"
            )

        if self.log_widget:
            updated = False
            while True:
                try:
                    line = self.log_queue.get_nowait()
                    if not updated:
                        self.log_widget.config(state="normal")
                        updated = True
                    self.log_widget.insert("end", line + "\n")
                except queue.Empty:
                    break
            if updated:
                self.log_widget.see("end")
                self.log_widget.config(state="disabled")

        if self.root:
            self.root.after(200, self._poll_ui)

    def _start_tray(self):
        menu = pystray.Menu(
            pystray.MenuItem("📊 상태 및 실시간 로그 열기", lambda icon, item: self.show_window(), default=True),
            pystray.MenuItem("ℹ️ Discord 단축키 설정 가이드", lambda icon, item: self.show_shortcut_guide()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("🛑 자동 연동 해제 및 완전 종료", lambda icon, item: self.disable_and_quit_all()),
        )
        self.tray_icon = pystray.Icon(
            APP_NAME,
            create_tray_icon_image(active=True),
            f"DiscordAutoMute 작동 중 ({self.discord_name} 연동)",
            menu,
        )

        def _run_icon():
            try:
                self.tray_icon.run()
            except Exception:
                pass

        threading.Thread(target=_run_icon, daemon=True).start()

    def run(self):
        mutex = acquire_mutex(MUTEX_ACTIVE)
        if mutex is None:
            return  # 이미 활성 세션 실행 중

        self._build_ui()
        self._start_tray()
        threading.Thread(target=self._voice_worker, daemon=True).start()
        if self.root:
            self.root.after(200, self._poll_ui)
            self.root.mainloop()


# ====================================================================
# [모드 3] 사용자 직접 실행 (더블클릭 진입점)
# ====================================================================
def run_user_entry():
    STOP_ALL_SIGNAL.unlink(missing_ok=True)
    reg_ok = register_startup()

    # 1. 백그라운드 감시자(--watch)가 없으면 즉시 시작
    if not is_mutex_held(MUTEX_WATCHER):
        spawn_detached(get_launch_command("--watch"))
        time.sleep(0.3)

    discord_name = get_running_discord_name()

    # 2. Discord가 이미 켜져 있는 경우 -> 즉시 활성 세션 시작(또는 이미 실행 중이면 상태 창 표시)
    if discord_name:
        if is_mutex_held(MUTEX_ACTIVE):
            SHOW_UI_SIGNAL.write_text("show", encoding="utf-8")
            return
        spawn_detached(get_launch_command("--active") + ["--show-ui"])
        return

    # 3. Discord가 꺼져 있는 경우 -> 자동 연동 등록 완료 안내 후 백그라운드 대기
    reg_msg = "Windows 시작프로그램에 자동 등록되었습니다." if reg_ok else "백그라운드 자동 연동 감시자가 시작되었습니다."
    ctypes.windll.user32.MessageBoxW(
        0,
        f"✅ DiscordAutoMute 자동 연동 설정 완료!\n\n"
        f"{reg_msg}\n\n"
        f"이제부터 별도로 실행하실 필요 없이:\n"
        f"  • Discord를 켜면 ➔ 자동으로 음성인식이 켜집니다!\n"
        f"  • Discord를 끄면 ➔ 자동으로 음성인식이 꺼집니다!\n\n"
        f"[Discord 단축키 설정 (최초 1회)]\n"
        f"  • 마이크 음소거 전환 : Ctrl + Page Down ('마이크 오프')\n"
        f"  • 음성 채널 연결 끊기 : Ctrl + Page Up ('좀 있다 올게')\n"
        f"  • 화면 공유 토글 (선택) : Alt + Page Up ('방송 종료')\n\n"
        f"현재 Discord가 꺼져 있어 백그라운드 대기 상태로 전환합니다.\n"
        f"지금 Discord를 켜시면 시계 옆 트레이에 녹색 마이크 아이콘이 자동으로 뜹니다!",
        "DiscordAutoMute - 자동 연동 완료",
        0x40,  # MB_ICONINFORMATION
    )


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("jscsarik.DiscordAutoMute")
        except Exception:
            pass

    if "--watch" in sys.argv:
        run_watcher()
    elif "--active" in sys.argv:
        session = ActiveVoiceSession(show_ui_initially=("--show-ui" in sys.argv))
        session.run()
    elif "--uninstall" in sys.argv:
        unregister_startup()
        STOP_ALL_SIGNAL.write_text("stop", encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(
            0,
            "DiscordAutoMute 자동 연동이 해제되고 완전히 종료되었습니다.",
            "DiscordAutoMute",
            0x40,
        )
    else:
        run_user_entry()


if __name__ == "__main__":
    main()
