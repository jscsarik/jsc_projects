import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def kill_running_processes() -> None:
    if os.name != "nt":
        return
    for exe in ("YTDownloader.exe", "yt-dlp.exe", "ffmpeg.exe"):
        subprocess.run(
            ["taskkill", "/F", "/IM", exe, "/T"],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
        )


def remove_shortcuts() -> None:
    ps_script = (
        "$desktop = [Environment]::GetFolderPath('Desktop'); "
        "$startMenu = Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs'; "
        "foreach ($dir in @($desktop, $startMenu)) { "
        "  foreach ($name in @('YTDownloader.lnk', 'YTDownloader 제거.lnk')) { "
        "    $lnk = Join-Path $dir $name; "
        "    if (Test-Path $lnk) { Remove-Item $lnk -Force } "
        "  } "
        "}"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )


def uninstall_app() -> None:
    local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    install_dir = Path(local_app_data) / "YTDownloader"

    kill_running_processes()
    remove_shortcuts()

    current_exe = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None

    if install_dir.exists():
        for item in install_dir.iterdir():
            if current_exe and item.resolve() == current_exe:
                continue
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            except Exception:
                pass

        # Schedule final directory removal after this executable exits
        subprocess.Popen(
            f'cmd /c ping 127.0.0.1 -n 3 >nul & if exist "{install_dir}" rmdir /s /q "{install_dir}"',
            cwd=os.environ.get("TEMP") or "C:\\",
            creationflags=CREATE_NO_WINDOW,
            shell=True,
        )


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    proceed = messagebox.askyesno(
        "YTDownloader 제거",
        "YTDownloader와 로컬 데이터(%LOCALAPPDATA%\\YTDownloader)를 완전히 제거하시겠습니까?\n\n"
        "(다운로드한 영상 및 음원 파일은 삭제되지 않고 보존됩니다.)",
    )
    if proceed:
        try:
            uninstall_app()
            messagebox.showinfo(
                "제거 완료",
                "YTDownloader가 찌꺼기 없이 완전히 제거되었습니다.",
            )
        except Exception as exc:
            messagebox.showerror("제거 오류", f"제거 중 오류가 발생했습니다:\n{exc}")
    root.destroy()
