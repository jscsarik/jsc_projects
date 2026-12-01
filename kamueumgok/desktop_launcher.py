# -*- coding: utf-8 -*-
"""
KaMuEumGok (가무음곡) - Standalone Native Windows Desktop Player
Developer: 정승찬 (jscsarik)
"""
import os
import sys
import json
import hashlib
import mimetypes
import threading
import urllib.parse
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

import webview
from mutagen import File as MutagenFile
from mutagen.id3 import ID3
from mutagen.flac import FLAC
from mutagen.mp4 import MP4


AUDIO_EXTS = {".mp3", ".flac", ".wav", ".ogg", ".m4a"}


def get_resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and (Path(meipass) / "out" / "index.html").is_file():
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_userdata_dir() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    base = Path(appdata) / "KaMuEumGok"
    (base / "covers").mkdir(parents=True, exist_ok=True)
    return base


RESOURCE_DIR = get_resource_dir()
OUT_DIR = RESOURCE_DIR / "out"
USERDATA_DIR = get_userdata_dir()
COVERS_DIR = USERDATA_DIR / "covers"
LIBRARY_FILE = USERDATA_DIR / "library.json"

_window_ref = None
_server_port = 0


def make_media_url(file_path: str) -> str:
    return f"/media?path={urllib.parse.quote(file_path, safe='')}"


def normalize_picture_url(pic_val: str | None) -> str | None:
    if not pic_val:
        return None
    if pic_val.startswith("music-app://local/"):
        raw = urllib.parse.unquote(pic_val[len("music-app://local/"):])
        if len(raw) > 2 and raw[0] == "/" and raw[2] == ":":
            raw = raw[1:]
        return make_media_url(os.path.normpath(raw))
    return pic_val


def load_library_data() -> list[dict]:
    if not LIBRARY_FILE.is_file():
        return []
    try:
        data = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("picture"):
                    item["picture"] = normalize_picture_url(item["picture"])
            return data
    except Exception:
        pass
    return []


def extract_cover_art(file_path: str) -> str | None:
    ext = Path(file_path).suffix.lower()
    pic_data = None
    pic_ext = "jpg"
    try:
        if ext == ".mp3":
            tags = ID3(file_path)
            for tag in tags.values():
                if tag.FrameID == "APIC":
                    pic_data = tag.data
                    if "png" in (tag.mime or "").lower():
                        pic_ext = "png"
                    break
        elif ext == ".flac":
            audio = FLAC(file_path)
            if audio.pictures:
                pic = audio.pictures[0]
                pic_data = pic.data
                if "png" in (pic.mime or "").lower():
                    pic_ext = "png"
        elif ext == ".m4a":
            audio = MP4(file_path)
            covr = audio.tags.get("covr") if audio.tags else None
            if covr:
                pic_data = bytes(covr[0])
                if hasattr(covr[0], "imageformat") and covr[0].imageformat == 14:
                    pic_ext = "png"
    except Exception:
        return None

    if not pic_data:
        return None

    digest = hashlib.md5(pic_data).hexdigest()
    cover_path = COVERS_DIR / f"{digest}.{pic_ext}"
    if not cover_path.is_file():
        try:
            cover_path.write_bytes(pic_data)
        except Exception:
            return None
    return make_media_url(str(cover_path))


def parse_song_metadata(file_path: str) -> dict:
    title = Path(file_path).stem
    artist = "Unknown Artist"
    album = "Unknown Album"
    genre = "Unknown Genre"
    duration = 0.0
    track = 0

    try:
        audio = MutagenFile(file_path, easy=True)
        if audio is not None:
            if audio.info and hasattr(audio.info, "length"):
                duration = float(audio.info.length or 0.0)
            if audio.tags:
                if "title" in audio.tags and audio.tags["title"]:
                    title = str(audio.tags["title"][0])
                if "artist" in audio.tags and audio.tags["artist"]:
                    artist = str(audio.tags["artist"][0])
                if "album" in audio.tags and audio.tags["album"]:
                    album = str(audio.tags["album"][0])
                if "genre" in audio.tags and audio.tags["genre"]:
                    genre = str(audio.tags["genre"][0])
                if "tracknumber" in audio.tags and audio.tags["tracknumber"]:
                    raw_track = str(audio.tags["tracknumber"][0]).split("/")[0]
                    if raw_track.isdigit():
                        track = int(raw_track)
    except Exception:
        pass

    picture = extract_cover_art(file_path)
    return {
        "path": file_path,
        "title": title,
        "artist": artist,
        "album": album,
        "genre": genre,
        "duration": duration,
        "picture": picture,
        "track": track,
    }


def scan_folder_and_update() -> list[dict]:
    folder = None
    try:
        if _window_ref is not None:
            result = _window_ref.create_file_dialog(webview.FileDialog.FOLDER)
            if result and len(result) > 0:
                folder = result[0]
    except Exception:
        try:
            if _window_ref is not None:
                result = _window_ref.create_file_dialog(webview.FOLDER_DIALOG)
                if result and len(result) > 0:
                    folder = result[0]
        except Exception:
            folder = None

    if not folder or not os.path.isdir(folder):
        return []

    audio_files = []
    for root_dir, _, files in os.walk(folder):
        for fname in files:
            if Path(fname).suffix.lower() in AUDIO_EXTS:
                audio_files.append(os.path.join(root_dir, fname))

    library = load_library_data()
    existing_paths = {item.get("path") for item in library if isinstance(item, dict)}
    updated = False

    for fpath in audio_files:
        if fpath in existing_paths:
            continue
        updated = True
        library.append(parse_song_metadata(fpath))

    if updated:
        try:
            LIBRARY_FILE.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    return library


BRIDGE_SCRIPT = """<script>
window.electronAPI = {
  loadLibrary: async function() {
    const r = await fetch('/api/load-library', { cache: 'no-store' });
    return await r.json();
  },
  scanLibrary: async function() {
    const r = await fetch('/api/scan-library', { method: 'POST' });
    return await r.json();
  },
  getMediaUrl: function(filePath) {
    return '/media?path=' + encodeURIComponent(filePath);
  }
};
</script>"""


class KaMuHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, obj, status=200):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _serve_media(self, raw_path: str):
        file_path = os.path.normpath(raw_path)
        if not os.path.isfile(file_path):
            self.send_error(404, "File not found")
            return

        ext = Path(file_path).suffix.lower()
        ctype_map = {
            ".mp3": "audio/mpeg",
            ".flac": "audio/flac",
            ".wav": "audio/wav",
            ".ogg": "audio/ogg",
            ".m4a": "audio/mp4",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
        }
        content_type = ctype_map.get(ext) or mimetypes.guess_type(file_path)[0] or "application/octet-stream"
        file_size = os.path.getsize(file_path)
        range_header = self.headers.get("Range")

        try:
            if range_header and range_header.startswith("bytes="):
                spec = range_header[6:].split(",")[0].strip()
                start_s, end_s = spec.split("-", 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else file_size - 1
                start = max(0, min(start, file_size - 1))
                end = max(start, min(end, file_size - 1))
                length = end - start + 1

                self.send_response(206)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(length))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

                with open(file_path, "rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            else:
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(file_size))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                with open(file_path, "rb") as f:
                    while True:
                        chunk = f.read(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/scan-library":
            result = scan_folder_and_update()
            self._send_json(result)
            return
        self.send_error(404)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        req_path = urllib.parse.unquote(parsed.path)

        if req_path == "/api/load-library":
            self._send_json(load_library_data())
            return

        if req_path == "/media":
            qs = urllib.parse.parse_qs(parsed.query)
            fpath = qs.get("path", [""])[0]
            self._serve_media(fpath)
            return

        if req_path in ("", "/"):
            req_path = "/index.html"

        rel = req_path.lstrip("/")
        target = (OUT_DIR / rel).resolve()
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file() or not str(target).startswith(str(OUT_DIR.resolve())):
            target = OUT_DIR / "index.html"

        if not target.is_file():
            self.send_error(404, "Static bundle not found")
            return

        ext = target.suffix.lower()
        mime_map = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".ico": "image/x-icon",
            ".woff2": "font/woff2",
            ".woff": "font/woff",
            ".ttf": "font/ttf",
        }
        ctype = mime_map.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        data = target.read_bytes()

        if ext == ".html":
            html_str = data.decode("utf-8", errors="ignore")
            if "<head>" in html_str:
                html_str = html_str.replace("<head>", "<head>" + BRIDGE_SCRIPT, 1)
            else:
                html_str = BRIDGE_SCRIPT + html_str
            data = html_str.encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)


def main():
    global _window_ref, _server_port

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("jscsarik.KaMuEumGok")
        except Exception:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), KaMuHandler)
    _server_port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    _window_ref = webview.create_window(
        title="가무음곡 (KaMuEumGok) - Developed by 정승찬",
        url=f"http://127.0.0.1:{_server_port}/",
        width=1240,
        height=820,
        min_size=(960, 640),
        background_color="#09090b",
    )

    try:
        webview.start(gui="edgechromium")
    except Exception:
        webview.start()
    finally:
        try:
            server.shutdown()
        except Exception:
            pass


if __name__ == "__main__":
    main()
