import os
import time
import subprocess
import psutil

TARGET_GAME = "supermegabaseball.exe"
TARGET_APP_NAME = "kbo_cheer.exe"
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
EXE_PATH = os.path.join(ROOT_DIR, "KBO_Cheer.exe")

def is_process_running(proc_name: str) -> bool:
    target = proc_name.lower()
    for p in psutil.process_iter(["name"]):
        try:
            name = p.info.get("name")
            if name and name.lower() == target:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False

def stop_cheer_app(player_proc):
    if player_proc and player_proc.poll() is None:
        try:
            player_proc.terminate()
        except Exception:
            pass
    for p in psutil.process_iter(["name"]):
        try:
            name = p.info.get("name")
            if name and name.lower() == TARGET_APP_NAME:
                p.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

def main():
    player_proc = None
    was_game_running = False
    while True:
        try:
            game_running = is_process_running(TARGET_GAME)
            if game_running and not was_game_running:
                if os.path.isfile(EXE_PATH) and not is_process_running(TARGET_APP_NAME):
                    player_proc = subprocess.Popen(
                        [EXE_PATH],
                        cwd=ROOT_DIR,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    )
                was_game_running = True
            elif not game_running and was_game_running:
                stop_cheer_app(player_proc)
                player_proc = None
                was_game_running = False
        except Exception:
            pass
        time.sleep(1.5)

if __name__ == "__main__":
    main()
