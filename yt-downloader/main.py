import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# Windows flag to prevent child CLI tools from flashing a console window
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def get_resource_dir() -> Path:
    """Return directory containing bundled static assets (PyInstaller _MEIPASS or source)."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and (Path(meipass) / "static" / "index.html").is_file():
            return Path(meipass)
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "static" / "index.html").is_file():
            return exe_dir
        return exe_dir / "_internal"
    return Path(__file__).resolve().parent


def is_portable_mode() -> bool:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        return (exe_dir / "bin").is_dir()
    return False


def get_app_data_dir() -> Path:
    """Use exe folder in portable mode, or %LOCALAPPDATA%\\YTDownloader when installed."""
    if is_portable_mode():
        base = Path(sys.executable).resolve().parent
    else:
        local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        base = Path(local_app_data) / "YTDownloader"
    for sub in ("bin", "logs", "cache", "temp"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base


RESOURCE_DIR = get_resource_dir()
STATIC_DIR = RESOURCE_DIR / "static"
APP_DATA_DIR = get_app_data_dir()
BIN_DIR = APP_DATA_DIR / "bin"
LOGS_DIR = APP_DATA_DIR / "logs"
CACHE_DIR = APP_DATA_DIR / "cache"
TEMP_DIR = APP_DATA_DIR / "temp"
SETTINGS_FILE = APP_DATA_DIR / "settings.json"
DEFAULT_DOWNLOAD_DIR = (
    (APP_DATA_DIR / "downloads").resolve()
    if is_portable_mode()
    else (Path.home() / "Downloads" / "YTDownloader").resolve()
)

# Ensure stdout/stderr are never None in --noconsole PyInstaller builds
if sys.stdout is None:
    sys.stdout = open(LOGS_DIR / "app.log", "a", encoding="utf-8", errors="replace", buffering=1)
if sys.stderr is None:
    sys.stderr = open(LOGS_DIR / "app.log", "a", encoding="utf-8", errors="replace", buffering=1)

WINDOWS_FORBIDDEN_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

download_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
active_jobs: dict[str, dict[str, Any]] = {}
job_subscribers: dict[str, list[asyncio.Queue[str]]] = {}
worker_task: Optional[asyncio.Task] = None
current_job_id: Optional[str] = None
active_process: Optional[subprocess.Popen] = None
process_lock = threading.Lock()
server_instance: Optional[uvicorn.Server] = None
window_ref: Any = None
app_port: int = 8000


def get_subprocess_env() -> dict[str, str]:
    """Force UTF-8 output in child CLI tools (yt-dlp.exe) on Korean Windows."""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def kill_active_process() -> None:
    """Terminate any running yt-dlp.exe / ffmpeg.exe process tree to prevent zombies."""
    global active_process
    with process_lock:
        proc = active_process
        active_process = None
    if proc is not None and proc.poll() is None:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(proc.pid), "/T"],
                    capture_output=True,
                    creationflags=CREATE_NO_WINDOW,
                    timeout=5,
                )
            else:
                proc.kill()
        except Exception:
            pass


def cleanup_temp_dir(target: Optional[Path] = None) -> None:
    """Remove leftover temporary/incomplete (.part, .ytdl, etc.) files from temp directory."""
    root = target or TEMP_DIR
    if not root.exists():
        return
    for item in root.iterdir():
        try:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
        except Exception:
            pass


def load_settings() -> dict[str, Any]:
    if SETTINGS_FILE.is_file():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_settings(updates: dict[str, Any]) -> None:
    data = load_settings()
    data.update(updates)
    try:
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def find_binary(name: str) -> Optional[str]:
    """Locate binary in %LOCALAPPDATA%\\YTDownloader\\bin first, then local bin, then PATH."""
    exe_name = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name
    candidates = [
        BIN_DIR / exe_name,
        Path(__file__).resolve().parent / "bin" / exe_name,
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return shutil.which(name)


def get_yt_dlp_version() -> str:
    yt_dlp_exe = find_binary("yt-dlp")
    if not yt_dlp_exe:
        return "미설치"
    try:
        proc = subprocess.run(
            [yt_dlp_exe, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            env=get_subprocess_env(),
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return "확인 실패"


def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Clean Windows-forbidden characters, reserved names, and excessive length."""
    cleaned = WINDOWS_FORBIDDEN_CHARS.sub("_", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(". ")
    if not cleaned:
        cleaned = "video"
    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(". ")
    return cleaned or "video"


def get_unique_filepath(directory: Path, base_name: str, ext: str) -> tuple[str, Path]:
    """Return a non-colliding (base_name, full_path) using (1), (2), ... if needed."""
    candidate_base = base_name
    candidate_path = directory / f"{candidate_base}.{ext}"
    counter = 1
    while candidate_path.exists():
        candidate_base = f"{base_name} ({counter})"
        candidate_path = directory / f"{candidate_base}.{ext}"
        counter += 1
    return candidate_base, candidate_path


def classify_error_message(raw_error: str) -> str:
    lower = raw_error.lower()
    if "실시간 라이브 방송" in raw_error or "is_live" in lower or "does not pass filter" in lower:
        return "실시간 라이브 방송은 다운로드할 수 없습니다."
    if "private video" in lower:
        return "비공개 영상입니다. 접근 권한이 있는 경우 브라우저 쿠키를 선택해 시도하세요."
    if "sign in to confirm" in lower or "403" in lower or "bot" in lower or "cookies" in lower:
        return "유튜브 차단(403 또는 봇 확인)이 발생했습니다. '브라우저 쿠키 사용'에서 Chrome 또는 Edge를 선택해 보세요."
    if "video unavailable" in lower or "removed" in lower:
        return "삭제되었거나 사용할 수 없는 영상입니다."
    if "ffmpeg" in lower and ("not found" in lower or "not installed" in lower):
        return "FFmpeg가 설치되어 있지 않아 변환/병합에 실패했습니다."
    if "network" in lower or "timed out" in lower or "connection" in lower or "urlopen error" in lower:
        return "네트워크 연결 오류가 발생했습니다. 인터넷 연결을 확인한 후 다시 시도하세요."
    if "unsupported url" in lower or "is not a valid url" in lower:
        return "지원하지 않는 URL 형식입니다. 올바른 유튜브 링크인지 확인하세요."
    return "다운로드 중 오류가 발생했습니다. 아래 상세 로그를 확인하세요."


def publish_event(job_id: str, event_data: dict[str, Any]) -> None:
    if job_id in active_jobs:
        active_jobs[job_id]["last_event"] = event_data
    payload = json.dumps(event_data, ensure_ascii=False)
    for q in job_subscribers.get(job_id, []):
        q.put_nowait(payload)


def run_yt_dlp_job(job: dict[str, Any], loop: asyncio.AbstractEventLoop) -> None:
    """Execute yt-dlp.exe CLI in a worker thread with real-time progress parsing."""
    job_id = job["job_id"]
    url = job["url"]
    fmt = job["format"]
    browser_cookie = job["browser_cookie"]
    save_dir = Path(job["save_dir"]).resolve()
    save_dir.mkdir(parents=True, exist_ok=True)

    logs: list[str] = []

    def emit(data: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(publish_event, job_id, data)

    yt_dlp_exe = find_binary("yt-dlp")
    if not yt_dlp_exe:
        emit({
            "status": "error",
            "percent": 0,
            "message": "yt-dlp.exe를 찾을 수 없습니다. install.bat으로 바이너리를 설치해주세요.",
            "error_detail": f"Missing yt-dlp.exe in {BIN_DIR}",
            "logs": [f"yt-dlp.exe not found in {BIN_DIR} or PATH"],
        })
        return

    ffmpeg_exe = find_binary("ffmpeg")
    common_args = [
        yt_dlp_exe,
        "--no-playlist",
        "--encoding", "utf-8",
        "--cache-dir", str(CACHE_DIR),
    ]
    if ffmpeg_exe:
        common_args.extend(["--ffmpeg-location", str(Path(ffmpeg_exe).parent)])
    if browser_cookie in ("chrome", "edge"):
        common_args.extend(["--cookies-from-browser", browser_cookie])

    emit({
        "status": "preparing",
        "percent": 0,
        "message": "영상 정보를 확인하는 중...",
    })

    job_temp_dir = TEMP_DIR / job_id
    job_temp_dir.mkdir(parents=True, exist_ok=True)

    try:
        meta_proc = subprocess.run(
            [*common_args, "--dump-single-json", "--no-download", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            env=get_subprocess_env(),
            creationflags=CREATE_NO_WINDOW,
        )
        if meta_proc.returncode != 0:
            err_out = (meta_proc.stderr or meta_proc.stdout).strip()
            logs.extend(err_out.splitlines())
            raise RuntimeError(err_out or "영상 메타데이터를 가져올 수 없습니다.")

        info = json.loads(meta_proc.stdout)
        if "entries" in info and info["entries"]:
            info = info["entries"][0]

        if info.get("is_live") or info.get("live_status") == "is_live":
            raise RuntimeError("실시간 라이브 방송은 다운로드할 수 없습니다.")

        raw_title = info.get("title") or "youtube_video"
        safe_title = sanitize_filename(raw_title)
        target_ext = "mp3" if fmt == "mp3" else "mp4"
        unique_base, final_path = get_unique_filepath(save_dir, safe_title, target_ext)

        emit({
            "status": "preparing",
            "percent": 2,
            "title": raw_title,
            "message": f"다운로드 준비 완료: {unique_base}.{target_ext}",
        })

        dl_args = [
            *common_args,
            "--newline",
            "--no-overwrites",
            "--match-filter", "!is_live",
            "--paths", f"home:{job_temp_dir}",
            "--paths", f"temp:{job_temp_dir}",
            "-o", f"{unique_base}.%(ext)s",
            "--progress-template", "download:PROG|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
        ]

        if fmt == "mp3":
            dl_args.extend([
                "-f", "bestaudio/best",
                "-x",
                "--audio-format", "mp3",
                "--audio-quality", "256K",
                "--add-metadata",
                "--embed-thumbnail",
            ])
        elif fmt == "mp4_720":
            dl_args.extend([
                "-f", "bestvideo[height<=720][vcodec^=avc1]+bestaudio[acodec^=mp4a]/best[height<=720][ext=mp4]/best[height<=720]",
                "--merge-output-format", "mp4",
            ])
        else:
            raise ValueError(f"지원하지 않는 포맷입니다: {fmt}")

        dl_args.append(url)

        global active_process
        proc = subprocess.Popen(
            dl_args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=get_subprocess_env(),
            creationflags=CREATE_NO_WINDOW,
        )
        with process_lock:
            active_process = proc

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue

            if line.startswith("PROG|"):
                parts = line.split("|")
                pct_str = parts[1].replace("%", "").strip() if len(parts) > 1 else "0"
                speed_str = parts[2].strip() if len(parts) > 2 else ""
                eta_str = parts[3].strip() if len(parts) > 3 else ""
                try:
                    pct = min(float(pct_str), 99.9)
                except ValueError:
                    pct = 0.0
                emit({
                    "status": "downloading",
                    "percent": round(pct, 1),
                    "speed": "" if speed_str in ("N/A", "Unknown B/s") else speed_str,
                    "eta": "" if eta_str in ("N/A", "Unknown") else eta_str,
                    "title": raw_title,
                    "message": "다운로드 중...",
                })
                continue

            logs.append(line)
            if any(tag in line for tag in ("[Merger]", "[ExtractAudio]", "[Metadata]", "[EmbedThumbnail]", "[Fixup")):
                emit({
                    "status": "processing",
                    "percent": 99.9,
                    "title": raw_title,
                    "message": (
                        "FFmpeg로 256kbps MP3 변환 및 썸네일/메타데이터 임베드 중..."
                        if fmt == "mp3"
                        else "FFmpeg로 영상과 오디오를 MP4로 병합 중..."
                    ),
                })

        returncode = proc.wait()
        with process_lock:
            if active_process is proc:
                active_process = None
        if returncode != 0:
            raise RuntimeError("\n".join(logs[-10:]) or f"yt-dlp 종료 코드 {returncode}")

        if any("does not pass filter" in ln.lower() or "is_live" in ln.lower() for ln in logs):
            raise RuntimeError("실시간 라이브 방송은 다운로드할 수 없습니다.")

        temp_target = job_temp_dir / f"{unique_base}.{target_ext}"
        if not temp_target.exists():
            candidates = [
                p for p in job_temp_dir.glob(f"{unique_base}.*")
                if p.suffix.lower() not in (".part", ".ytdl", ".temp")
            ]
            if not candidates:
                raise RuntimeError("변환된 최종 파일을 찾을 수 없습니다.")
            temp_target = candidates[0]
            final_path = save_dir / temp_target.name

        shutil.move(str(temp_target), str(final_path))
        resolved_file = final_path

        emit({
            "status": "completed",
            "percent": 100,
            "title": raw_title,
            "file_path": str(resolved_file),
            "save_dir": str(save_dir),
            "filename": resolved_file.name,
            "message": "다운로드 및 변환이 완료되었습니다!",
            "logs": logs,
        })

    except Exception as exc:
        err_text = str(exc)
        logs.append(f"[EXCEPTION] {err_text}")
        friendly = classify_error_message(err_text + "\n" + "\n".join(logs))
        emit({
            "status": "error",
            "percent": 0,
            "message": friendly,
            "error_detail": err_text,
            "logs": logs,
        })
    finally:
        shutil.rmtree(job_temp_dir, ignore_errors=True)
        cleanup_temp_dir(TEMP_DIR)


async def queue_worker() -> None:
    global current_job_id
    loop = asyncio.get_running_loop()
    while True:
        job = await download_queue.get()
        current_job_id = job["job_id"]
        try:
            await asyncio.to_thread(run_yt_dlp_job, job, loop)
        finally:
            current_job_id = None
            download_queue.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global worker_task
    cleanup_temp_dir(TEMP_DIR)
    worker_task = asyncio.create_task(queue_worker())
    yield
    kill_active_process()
    cleanup_temp_dir(TEMP_DIR)
    if worker_task:
        worker_task.cancel()


app = FastAPI(title="YouTube Downloader", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=5)
    format: str = Field(..., pattern="^(mp3|mp4_720)$")
    browser_cookie: str = Field(default="none", pattern="^(none|chrome|edge)$")
    save_dir: Optional[str] = None


class OpenFolderRequest(BaseModel):
    path: str


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    yt_dlp_exe = find_binary("yt-dlp")
    ffmpeg_exe = find_binary("ffmpeg")
    settings = load_settings()
    saved_dir = settings.get("save_dir") or str(DEFAULT_DOWNLOAD_DIR)
    return {
        "yt_dlp_version": await asyncio.to_thread(get_yt_dlp_version),
        "yt_dlp_installed": bool(yt_dlp_exe),
        "ffmpeg_installed": bool(ffmpeg_exe),
        "ffmpeg_path": ffmpeg_exe,
        "default_save_dir": saved_dir,
        "browser_cookie": settings.get("browser_cookie", "none"),
        "app_data_dir": str(APP_DATA_DIR),
        "is_busy": current_job_id is not None or not download_queue.empty(),
        "queue_size": download_queue.qsize(),
    }


@app.post("/api/update-engine")
async def update_engine() -> dict[str, Any]:
    yt_dlp_exe = find_binary("yt-dlp")
    if not yt_dlp_exe:
        raise HTTPException(status_code=404, detail="bin/yt-dlp.exe를 찾을 수 없습니다.")

    old_version = await asyncio.to_thread(get_yt_dlp_version)
    try:
        proc = await asyncio.to_thread(
            subprocess.run,
            [yt_dlp_exe, "-U"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=get_subprocess_env(),
            creationflags=CREATE_NO_WINDOW,
        )
        new_version = await asyncio.to_thread(get_yt_dlp_version)
        return {
            "success": proc.returncode == 0,
            "old_version": old_version,
            "new_version": new_version,
            "output": (proc.stdout + "\n" + proc.stderr).strip(),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"업데이트 실패: {exc}")


@app.get("/api/browse-folder")
async def browse_folder() -> dict[str, Optional[str]]:
    def pick_folder() -> Optional[str]:
        initial = load_settings().get("save_dir") or str(DEFAULT_DOWNLOAD_DIR)
        if window_ref is not None:
            try:
                import webview
                result = window_ref.create_file_dialog(
                    webview.FOLDER_DIALOG,
                    directory=initial,
                )
                if result and len(result) > 0:
                    selected = str(result[0])
                    save_settings({"save_dir": selected})
                    return selected
                return None
            except Exception:
                pass
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            selected = filedialog.askdirectory(initialdir=initial, title="저장 폴더 선택")
            root.destroy()
            if selected:
                save_settings({"save_dir": selected})
            return selected or None
        except Exception:
            return None

    selected = await asyncio.to_thread(pick_folder)
    return {"path": selected}


@app.post("/api/open-folder")
async def open_folder(req: OpenFolderRequest) -> dict[str, bool]:
    target = Path(req.path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="경로를 찾을 수 없습니다.")
    try:
        if os.name == "nt":
            if target.is_file():
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                os.startfile(str(target))
        else:
            subprocess.Popen(["xdg-open", str(target if target.is_dir() else target.parent)])
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"폴더 열기 실패: {exc}")


@app.post("/api/download")
async def start_download(req: DownloadRequest) -> dict[str, Any]:
    url = req.url.strip()
    if not ("youtube.com" in url or "youtu.be" in url):
        raise HTTPException(status_code=400, detail="유튜브 URL만 지원합니다.")

    save_dir = Path(req.save_dir).resolve() if req.save_dir and req.save_dir.strip() else DEFAULT_DOWNLOAD_DIR
    try:
        save_dir.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"저장 폴더를 생성할 수 없습니다: {exc}")

    save_settings({"save_dir": str(save_dir), "browser_cookie": req.browser_cookie})

    job_id = str(uuid.uuid4())
    job = {
        "job_id": job_id,
        "url": url,
        "format": req.format,
        "browser_cookie": req.browser_cookie,
        "save_dir": str(save_dir),
    }
    active_jobs[job_id] = {
        "job": job,
        "last_event": {
            "status": "queued",
            "percent": 0,
            "message": "작업 큐에 등록되었습니다. 곧 시작됩니다...",
        },
    }
    job_subscribers[job_id] = []
    await download_queue.put(job)
    return {"job_id": job_id, "save_dir": str(save_dir)}


@app.get("/api/progress/{job_id}")
async def stream_progress(job_id: str) -> StreamingResponse:
    if job_id not in active_jobs:
        raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")

    queue: asyncio.Queue[str] = asyncio.Queue()
    job_subscribers[job_id].append(queue)

    async def event_generator():
        try:
            last = active_jobs[job_id].get("last_event")
            if last:
                yield f"data: {json.dumps(last, ensure_ascii=False)}\n\n"
                if last.get("status") in ("completed", "error"):
                    return
            while True:
                payload = await queue.get()
                yield f"data: {payload}\n\n"
                parsed = json.loads(payload)
                if parsed.get("status") in ("completed", "error"):
                    break
        finally:
            if job_id in job_subscribers and queue in job_subscribers[job_id]:
                job_subscribers[job_id].remove(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


def trigger_shutdown() -> None:
    kill_active_process()
    if window_ref is not None:
        try:
            window_ref.destroy()
        except Exception:
            pass
    if server_instance is not None:
        server_instance.should_exit = True


@app.post("/api/shutdown")
async def shutdown_server() -> dict[str, bool]:
    threading.Timer(0.15, trigger_shutdown).start()
    return {"ok": True}


def pick_port(preferred: int = 8000) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_server(port: int, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.05)
    return False


if __name__ == "__main__":
    preferred_port = int(os.environ.get("PORT", "8000"))
    app_port = pick_port(preferred_port)
    app_url = f"http://127.0.0.1:{app_port}"

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=app_port,
        log_config=None,
    )
    server_instance = uvicorn.Server(config)

    server_thread = threading.Thread(target=server_instance.run, daemon=True)
    server_thread.start()
    wait_for_server(app_port)

    import webview

    icon_path = RESOURCE_DIR / "icon.ico"
    window_ref = webview.create_window(
        "YouTube Downloader",
        app_url,
        width=820,
        height=760,
        min_size=(640, 620),
        background_color="#0b0e14",
    )
    if icon_path.is_file():
        webview.start(icon=str(icon_path))
    else:
        webview.start()
    trigger_shutdown()
