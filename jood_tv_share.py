"""Share a folder on the local network, so VLC on the TV (or a phone) can play from it.

Only media and subtitle files inside the folder are served, read-only. Every link
carries its own code: a file's link opens that file, the folder link opens them all.
"""

import hashlib
import hmac
import html
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

from jood_tv_core import TvError, local_ip

PORT = 8899
MAX_FILES = 5000
PLAYLIST = "playlist.m3u8"
VIDEO = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mkv": "video/x-matroska", ".webm": "video/webm",
         ".avi": "video/x-msvideo", ".mov": "video/quicktime", ".ts": "video/mp2t", ".m2ts": "video/mp2t",
         ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".wmv": "video/x-ms-wmv", ".flv": "video/x-flv",
         ".3gp": "video/3gpp"}
AUDIO = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
         ".wav": "audio/wav", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".wma": "audio/x-ms-wma"}
SUBTITLES = {".srt": "application/x-subrip", ".vtt": "text/vtt", ".ass": "text/x-ssa",
             ".ssa": "text/x-ssa", ".sub": "text/plain"}
PLAYABLE = {**VIDEO, **AUDIO}
SERVED = {**PLAYABLE, **SUBTITLES}

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>%(title)s</title>
<style>
body{background:#111214;color:#f5f5f7;font:16px -apple-system,system-ui,sans-serif;max-width:760px;margin:auto;padding:20px}
h1{font-size:22px}p{color:#a0a1a8}li{display:flex;gap:12px;align-items:center;padding:12px 0;border-bottom:1px solid #2d2e32}
ul{list-style:none;padding:0}li a:first-child{flex:1;color:#f5f5f7;text-decoration:none;overflow-wrap:anywhere}
.vlc{background:#2470c6;color:#fff;border-radius:10px;padding:9px 14px;text-decoration:none;font-weight:600;white-space:nowrap}
</style><h1 dir="auto">%(title)s</h1><p>%(count)s &middot; <a class="vlc" data-vlc="%(playlist)s" href="%(playlist)s">Play all in VLC</a></p>
<ul>%(rows)s</ul><script>
const ua=navigator.userAgent;
for(const a of document.querySelectorAll('[data-vlc]')){const u=new URL(a.dataset.vlc,location).href;
a.href=/iPhone|iPad/.test(ua)||(/Macintosh/.test(ua)&&navigator.maxTouchPoints>1)?'vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(u)
:/Android/.test(ua)?'intent:'+u+'#Intent;package=org.videolan.vlc;type=video/*;end':'vlc://'+u}
</script></html>"""


def natural(text):
    """Sort 'Episode 2' before 'Episode 10'."""
    return [int(p) if p.isdecimal() else p.lower() for p in re.split(r"(\d+)", str(text))]


def episode(name):
    """('ashow', 1, 3) for 'A.Show.S01E03.1080p.srt', to match subtitles to videos."""
    match = re.match(r"(.*?)s(\d{1,2})[ ._-]*e(\d{1,3})(?!\d)", name, re.I)
    return match and (re.sub(r"[\W_]+", "", match.group(1)).lower(), int(match.group(2)), int(match.group(3)))


def stay_awake():
    """Keep this computer from idling to sleep, until the returned process or this one ends."""
    pid = str(os.getpid())
    command = {"darwin": ["/usr/bin/caffeinate", "-i", "-w", pid],
               "linux": ["systemd-inhibit", "--what=idle:sleep", "--who=Jood TV Remote", "--why=Sharing videos",
                         "tail", f"--pid={pid}", "-f", "/dev/null"]}.get(sys.platform)
    try:
        return command and subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL)
    except OSError:
        return None  # Sharing works without it.


def find_subtitle(video):
    """The subtitle next to a video: same name first, then the same show and episode."""
    video = Path(video)
    try:
        options = sorted((p for p in video.parent.iterdir()
                          if p.suffix.lower() in SUBTITLES and not p.name.startswith(".")),
                         key=lambda p: (len(p.name), p.name))
    except OSError:
        return ""
    stem, wanted = video.stem.lower(), episode(video.name)
    for test in (lambda p: p.stem.lower() == stem, lambda p: p.stem.lower().startswith(stem + "."),
                 lambda p: wanted and episode(p.name) == wanted):
        for option in options:
            if test(option):
                return str(option)
    return ""


class Share:
    """One shared folder. start() begins serving; stop() also cuts running streams."""

    def __init__(self, folder, config):
        self.root = Path(folder).expanduser()
        if not self.root.is_dir():
            raise TvError(f"No such folder: {folder}")
        self.root = self.root.resolve()
        if not config.data.get("share_secret"):
            config.set("share_secret", secrets.token_hex(16))
        self._secret = config["share_secret"].encode()
        self._tv = config["last_device"].split(":")[0]
        self._server = self._awake = None
        self._open = set()
        self._lock = threading.Lock()
        self.base = ""

    # Links
    def code(self, name=""):
        message = f"{self.root}\0{name}".encode("utf-8", "surrogateescape")
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()[:20]

    def link(self, name):
        return f"{self.base}/{self.code(name)}/{quote(name)}"

    @property
    def page_link(self):
        return f"{self.base}/{self.code()}/"

    @property
    def playlist_link(self):
        return self.page_link + PLAYLIST

    # Files
    def files(self):
        """Playable files as paths relative to the folder, in natural order."""
        found = []
        for folder, folders, names in os.walk(self.root):
            folders[:] = [f for f in folders if not f.startswith(".")]
            for name in names:
                if not name.startswith(".") and Path(name).suffix.lower() in PLAYABLE:
                    relative = (Path(folder) / name).relative_to(self.root).as_posix()
                    if self.locate(self.code(relative), relative):
                        found.append(relative)
            if len(found) >= MAX_FILES:
                break
        return sorted(found[:MAX_FILES], key=natural)

    def allowed(self, code, name):
        given = code.encode("utf-8", "surrogateescape")
        return any(hmac.compare_digest(given, self.code(n).encode()) for n in (name, ""))

    def locate(self, code, name):
        """The file behind a link, or None if the link must not open anything."""
        if not self.allowed(code, name) or "\0" in name:
            return None
        if any(part in ("", ".", "..") or part.startswith(".") for part in name.split("/")):
            return None
        try:
            path = (self.root / name).resolve()
            inside = path.is_relative_to(self.root) and path.is_file()
            if inside and any(part.startswith(".") for part in path.relative_to(self.root).parts):
                return None  # A link that leads to a hidden file.
        except OSError:
            return None
        return path if inside and path.suffix.lower() in SERVED else None

    def nearby_subtitle(self, code, name):
        """Just Player asks for 'Movie.srt' beside 'Movie.mp4', using the video's own code.

        Answer with the subtitle that belongs to that video, whatever its exact name is.
        """
        stem, _, kind = name.rpartition(".")
        if not stem or "." + kind.lower() not in SUBTITLES:
            return None
        for suffix in PLAYABLE:
            video = self.locate(code, stem + suffix) or self.locate(code, stem + suffix.upper())
            if video:
                found = find_subtitle(self.root / (stem + suffix))
                if not found or Path(found).suffix.lower() != "." + kind.lower():
                    return None
                relative = Path(found).relative_to(self.root).as_posix()
                return self.locate(self.code(relative), relative)
        return None

    def playlist(self):
        lines = ["#EXTM3U"]
        for name in self.files():
            title = re.sub(r"[\r\n]+", " ", Path(name).stem)
            lines += [f"#EXTINF:-1,{title}", self.link(name)]
        return "\n".join(lines) + "\n"

    def page(self):
        files = self.files()
        rows = "".join(
            f'<li><a dir="auto" href="{html.escape(self.link(n))}">{html.escape(n)}</a>'
            f'<a class="vlc" data-vlc="{html.escape(self.link(n))}" href="{html.escape(self.link(n))}">VLC</a></li>'
            for n in files)
        return PAGE % {"title": html.escape(self.root.name or "Shared folder"), "rows": rows,
                       "count": f"{len(files)} file{'' if len(files) == 1 else 's'}",
                       "playlist": html.escape(self.playlist_link)}

    # Server
    @property
    def running(self):
        return self._server is not None

    @property
    def streaming(self):
        """True while something is connected, playing or paused."""
        with self._lock:
            return bool(self._open)

    def start(self):
        by_network = re.fullmatch(r"\d+(\.\d+){3}", self._tv)
        address = (local_ip(self._tv) if by_network else "") or local_ip()
        if not address or address.startswith("127."):
            raise TvError("This computer is not connected to a network.")
        share = self

        class Handler(ShareHandler):
            pass
        Handler.share = share
        for port in [*range(PORT, PORT + 10), 0]:
            try:
                self._server = ShareServer((address, port), Handler)
                break
            except OSError:
                continue
        if not self._server:
            raise TvError("Could not start sharing: no free port.")
        self.base = f"http://{address}:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self._awake = stay_awake()
        return self

    def stop(self):
        server, self._server = self._server, None
        if server:
            server.shutdown()
            server.server_close()
            with self._lock:
                for connection in list(self._open):
                    try:
                        connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        if self._awake:
            self._awake.terminate()
            self._awake.wait()
            self._awake = None


class ShareServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """Players drop connections all the time when seeking; that is not worth printing."""
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


class ShareHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    share = None

    def version_string(self):
        return "JoodTV"

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        with self.share._lock:
            self.share._open.add(self.connection)

    def finish(self):
        with self.share._lock:
            self.share._open.discard(self.connection)
        super().finish()

    def do_HEAD(self):
        self.answer(body=False)

    def do_GET(self):
        self.answer(body=True)

    def answer(self, body):
        if not self.share.running:
            self.close_connection = True
            return
        path = unquote(self.path.split("?", 1)[0], errors="surrogateescape")
        code, slash, name = path.lstrip("/").partition("/")
        if slash and name in ("", PLAYLIST) and self.share.allowed(code, ""):
            if name:
                self.send_text(self.share.playlist(), "application/x-mpegurl; charset=utf-8", body)
            else:
                self.send_text(self.share.page(), "text/html; charset=utf-8", body)
            return
        found = (self.share.locate(code, name) or self.share.nearby_subtitle(code, name)) if slash else None
        if found:
            self.send_file(found, body)
        else:
            self.send_text("Not found\n", "text/plain", body, status=404)

    def send_text(self, text, kind, body, status=200):
        data = text.encode("utf-8", "replace")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if body:
            self.wfile.write(data)

    def send_file(self, path, body):
        """Send a file, or the part a player asks for when it seeks."""
        try:
            file = open(path, "rb")
        except OSError:
            self.send_text("Not found\n", "text/plain", body, status=404)
            return
        with file:
            size = os.fstat(file.fileno()).st_size
            start, end, status = 0, size - 1, 200
            wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip(), re.A)
            if wanted and any(wanted.groups()):
                first, last = wanted.groups()
                if first:
                    start, end = int(first), min(int(last or size), size - 1)
                else:
                    start = max(0, size - int(last))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            length = end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", SERVED[path.suffix.lower()])
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Content-Type-Options", "nosniff")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if body and length:
                self.close_connection = self.connection.sendfile(file, start, length) != length
