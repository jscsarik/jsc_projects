import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.request
import zipfile
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
YT_DLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
FFMPEG_ZIP_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"


def get_bundle_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def kill_running_processes() -> None:
    if os.name != "nt":
        return
    for exe in ("YTDownloader.exe", "yt-dlp.exe", "ffmpeg.exe"):
        subprocess.run(
            ["taskkill", "/F", "/IM", exe, "/T"],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )


def download_file(url: str, dest: Path, on_progress=None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "YTDownloader-Setup/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(dest, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                if on_progress and total > 0:
                    on_progress(downloaded / total)


def create_shortcuts(target_exe: Path, work_dir: Path) -> None:
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$desktop = [Environment]::GetFolderPath('Desktop'); "
        "$startMenu = Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs'; "
        "foreach ($dir in @($desktop, $startMenu)) { "
        "$sc = $ws.CreateShortcut((Join-Path $dir 'YTDownloader.lnk')); "
        "$sc.TargetPath = $env:YT_TARGET; "
        "$sc.WorkingDirectory = $env:YT_WORKDIR; "
        "$sc.Description = 'YouTube Downloader'; "
        "$sc.Save() }"
    )
    env = os.environ.copy()
    env["YT_TARGET"] = str(target_exe)
    env["YT_WORKDIR"] = str(work_dir)
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        env=env,
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
        check=True,
    )


class InstallerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("YTDownloader 설치")
        self.root.geometry("440x200")
        self.root.resizable(False, False)
        self.root.configure(bg="#131822")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Red.Horizontal.TProgressbar",
            troughcolor="#0b0e14",
            background="#ef4444",
            bordercolor="#263042",
            lightcolor="#ef4444",
            darkcolor="#ef4444",
        )

        self.title_lbl = tk.Label(
            root,
            text="YouTube Downloader 설치 중...",
            font=("맑은 고딕", 13, "bold"),
            fg="#e6edf7",
            bg="#131822",
        )
        self.title_lbl.pack(pady=(24, 8))

        self.status_lbl = tk.Label(
            root,
            text="설치 준비 중...",
            font=("맑은 고딕", 9),
            fg="#8b9bb4",
            bg="#131822",
        )
        self.status_lbl.pack(pady=(0, 14))

        self.progress = ttk.Progressbar(
            root,
            style="Red.Horizontal.TProgressbar",
            orient="horizontal",
            length=360,
            mode="determinate",
            maximum=100,
        )
        self.progress.pack(pady=(0, 16))

        self.root.after(150, self.start_install)

    def set_status(self, text: str, pct: float) -> None:
        self.root.after(0, lambda: self._update_ui(text, pct))

    def _update_ui(self, text: str, pct: float) -> None:
        self.status_lbl.config(text=text)
        self.progress["value"] = max(0, min(100, pct))

    def start_install(self) -> None:
        threading.Thread(target=self.run_install, daemon=True).start()

    def run_install(self) -> None:
        try:
            bundle_dir = get_bundle_dir()
            src_app = bundle_dir / "app"
            if not (src_app / "YTDownloader.exe").is_file():
                src_app = bundle_dir / "dist" / "YTDownloader"
            src_uninstall = bundle_dir / "uninstall.bat"
            src_uninstaller_exe = bundle_dir / "uninstaller.exe"
            if not src_uninstaller_exe.is_file():
                src_uninstaller_exe = bundle_dir / "제거하기.exe"

            if not (src_app / "YTDownloader.exe").is_file():
                raise FileNotFoundError("설치 패키지 내부에서 YTDownloader.exe를 찾을 수 없습니다.")

            local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            install_dir = Path(local_app_data) / "YTDownloader"
            app_dir = install_dir / "app"
            bin_dir = install_dir / "bin"

            self.set_status("[1/4] 기존 프로세스 종료 및 프로그램 복사 중...", 10)
            kill_running_processes()
            install_dir.mkdir(parents=True, exist_ok=True)
            bin_dir.mkdir(parents=True, exist_ok=True)

            if app_dir.exists():
                shutil.rmtree(app_dir, ignore_errors=True)
            shutil.copytree(src_app, app_dir)
            if src_uninstall.is_file():
                shutil.copy2(src_uninstall, install_dir / "uninstall.bat")
            if src_uninstaller_exe.is_file():
                shutil.copy2(src_uninstaller_exe, install_dir / "제거하기.exe")

            self.set_status("[2/4] 최신 yt-dlp.exe 다운로드 중...", 25)
            download_file(
                YT_DLP_URL,
                bin_dir / "yt-dlp.exe",
                on_progress=lambda r: self.set_status(
                    f"[2/4] 최신 yt-dlp.exe 다운로드 중... ({int(r * 100)}%)", 25 + r * 20
                ),
            )

            self.set_status("[3/4] 최신 FFmpeg 다운로드 및 압축 해제 중...", 48)
            with tempfile.TemporaryDirectory() as tmp:
                zip_path = Path(tmp) / "ffmpeg.zip"
                download_file(
                    FFMPEG_ZIP_URL,
                    zip_path,
                    on_progress=lambda r: self.set_status(
                        f"[3/4] 최신 FFmpeg 다운로드 중... ({int(r * 100)}%)", 48 + r * 35
                    ),
                )
                self.set_status("[3/4] FFmpeg 바이너리 추출 중...", 86)
                with zipfile.ZipFile(zip_path, "r") as zf:
                    for member in zf.infolist():
                        name = Path(member.filename).name.lower()
                        if name in ("ffmpeg.exe", "ffprobe.exe") and not member.is_dir():
                            with zf.open(member) as src, open(bin_dir / name, "wb") as dst:
                                shutil.copyfileobj(src, dst)

            self.set_status("[4/4] 바탕화면 및 시작 메뉴 바로가기 생성 중...", 94)
            target_exe = app_dir / "YTDownloader.exe"
            create_shortcuts(target_exe, app_dir)

            self.set_status("설치 완료! 앱을 실행합니다...", 100)
            subprocess.Popen([str(target_exe)], cwd=str(app_dir))
            self.root.after(600, self.root.destroy)

        except Exception as exc:
            self.root.after(
                0,
                lambda: (
                    messagebox.showerror("설치 오류", f"설치 중 오류가 발생했습니다:\n{exc}"),
                    self.root.destroy(),
                ),
            )


if __name__ == "__main__":
    root = tk.Tk()
    InstallerApp(root)
    root.mainloop()
