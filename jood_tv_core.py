#!/usr/bin/env python3
"""Jood TV Remote core: everything that talks to the TV, plus the command line.

The desktop app (jood_tv_remote.py) and the `joodtv` command both use this
module. It only needs the Python standard library and adb.
"""

import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote_plus, urlparse

CONFIG_PATH = Path(os.environ.get(
    "JOODTV_CONFIG", Path.home() / ".config" / "jood-tv-remote" / "config.json"))
TIMER_FILE = "/data/local/tmp/joodtv_sleep"
TIMER_MARK = "joodtv-sleep-timer"
MEDIA_HELPER = Path(__file__).resolve().with_name("helper") / "joodmedia.jar"
VERSION = "1.1.0"
VLC = "org.videolan.vlc"
JUST = "com.brouken.player"
PLAYERS = {"vlc": "VLC", "just": "Just Player"}
VLC_SUBTITLES = (".srt", ".ass", ".ssa", ".vtt", ".sub")
VLC_FOLDER = "/sdcard/Download/tvvlc"  # Where the subtitle goes on the TV
LAST_LINK = Path.home() / ".local" / "state" / "tvvlc" / "last"  # For `tvvlc restart`
CA_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
            "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem")  # Where Linux systems keep them
JUST_CANT_PLAY = (".wmv", ".wma")
KEEP_SHOWN = {"com.android.tv.settings", "com.android.settings", "com.android.vending",
              "com.google.android.gms", "com.realtek.tv"}  # Hiding these can make the TV hard to use.
PLAYER_STATES = {1: "STOPPED", 2: "PAUSED", 3: "PLAYING", 6: "BUFFERING", 7: "ERROR"}
YOUTUBE = "com.google.android.youtube.tv"
AIRPLAY_RECEIVER = "io.github.jqssun.airplay"  # For TVs without their own AirPlay. From the Play Store.
RECEIVERS = ("com.realtek.airplay2", AIRPLAY_RECEIVER)  # They show an iPhone's screen. The TV's own one is first.
IPHONE_STEPS = ("On the iPhone, open Control Center, tap Screen Mirroring and choose your TV. "
                "If the TV shows a code, enter it on the iPhone.")
IPHONE_STORE = ("No AirPlay app was found on this TV. If the TV has AirPlay in its settings, turn it on there. Otherwise, "
                "choose Install on the TV to get the free AirPlay Receiver, then try again.")

KEYS = {
    "up": 19, "down": 20, "left": 21, "right": 22, "ok": 23, "enter": 66,
    "back": 4, "home": 3, "menu": 82, "settings": 176, "source": 178,
    "play": 85, "next": 87, "previous": 88, "rewind": 89, "forward": 90, "stop": 86,
    "volup": 24, "voldown": 25, "mute": 164, "chup": 166, "chdown": 167,
    "power": 26, "sleep": 223, "wake": 224, "assistant": 219,
    "delete": 67, "subtitles": 175, "info": 165,
    # Not plain digits, because "joodtv key 4" means key code 4.
    **{f"num{digit}": 7 + digit for digit in range(10)},
}

APP_NAMES = {
    VLC: "VLC", JUST: "Just Player", YOUTUBE: "YouTube",
    "com.google.android.youtube.tvmusic": "YouTube Music",
    "com.netflix.ninja": "Netflix",
    "com.amazon.amazonvideo.livingroom": "Prime Video",
    "com.disney.disneyplus": "Disney+",
    "com.wbd.stream": "Max", "com.hbo.hbonow": "HBO Max",
    "com.spotify.tv.android": "Spotify",
    "com.plexapp.android": "Plex", "org.xbmc.kodi": "Kodi",
    "org.jellyfin.androidtv": "Jellyfin",
    "net.mbc.shahidTV": "Shahid", "net.mbc.shahid": "Shahid",
    "com.android.vending": "Play Store",
    "com.android.tv.settings": "Settings",
    "com.google.android.play.games": "Play Games",
    "com.google.android.apps.tv.launcherx": "Home screen",
    "com.realtek.tv": "Live TV",
    "com.realtek.airplay2": "AirPlay",
    AIRPLAY_RECEIVER: "AirPlay Receiver",
    "com.tcl.browser": "Browser",
    "com.creative.fastscreen.tv": "Fast Screen",
    "com.apps.usbmediaplayer": "USB Media Player",
    "com.apps.function.audiolink": "Audio Link",
    "com.apps.tvmanager": "TV Manager",
    "com.apps.ota": "System Update",
    "com.mk.tv.timeclock": "Time Clock",
}

DEFAULT_SCENES = [
    {"name": "Movie", "wake": True, "volume": 25, "app": VLC},
    {"name": "YouTube", "wake": True, "volume": 15, "app": YOUTUBE},
    {"name": "Bedtime", "volume": 8, "sleep": 45},
    {"name": "TV off", "off": True},
]

FOLDERS = {
    "Movies": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".ts", ".m4v",
               ".srt", ".ass", ".ssa", ".vtt", ".sub"},
    "Music": {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus"},
    "Pictures": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic"},
}


class TvError(RuntimeError):
    """A problem worth showing to the user as it is."""


# ---------- Settings ----------
class Config:
    """Small JSON settings file shared by the app and the command line."""

    def __init__(self, path=CONFIG_PATH):
        self.path = Path(path)
        self.data = {"devices": [], "last_device": "", "favorites": None,
                     "app_names": {}, "scenes": DEFAULT_SCENES}
        try:
            if self.path.stat().st_mode & 0o077:
                self.path.chmod(0o600)  # Older versions let other users of this computer read it.
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                self.data.update(stored)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            # Keep an unreadable file instead of overwriting it on the next save.
            try:
                self.path.replace(self.path.with_suffix(".broken.json"))
            except OSError:
                pass
            print(f"joodtv: settings could not be read ({exc}); using defaults",
                  file=sys.stderr)

    def __getitem__(self, key):
        return self.data[key]

    def set(self, key, value):
        try:  # Keep what the app or the command line saved meanwhile.
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.touch(mode=0o600)  # Only for this user: it holds the secret behind the share links.
        temp.chmod(0o600)
        temp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.path)

    @property
    def player(self):
        """The player used for links and shared files: a key of PLAYERS."""
        chosen = self.data.get("player")
        return chosen if chosen in PLAYERS else "vlc"

    def app_name(self, package):
        return self.data["app_names"].get(package) or APP_NAMES.get(package) or pretty(package)


def pretty(package):
    """Readable fallback name: 'to.sflix.app' -> 'Sflix'."""
    skip = {"com", "org", "net", "info", "to", "io", "tv", "app", "apps", "android",
            "google", "biz", "main", "co", "me"}
    parts = [p for p in package.split(".") if p.lower() not in skip]
    return " ".join(p[:1].upper() + p[1:] for p in parts[-2:]) or package


# ---------- adb ----------
def find_adb():
    """adb from PATH, or the usual SDK folders (apps opened from Finder have a short PATH)."""
    found = shutil.which("adb")
    if found:
        return found
    for folder in ("Library/Android/sdk/platform-tools", "Android/Sdk/platform-tools"):
        candidate = Path.home() / folder / "adb"
        if candidate.exists():
            return str(candidate)
    for candidate in ("/opt/homebrew/bin/adb", "/usr/local/bin/adb"):
        if Path(candidate).exists():
            return candidate
    raise TvError("adb was not found. Install Android Platform Tools first" + (
        ": brew install android-platform-tools" if sys.platform == "darwin" else
        ", for example: sudo apt install adb" if sys.platform.startswith("linux") else "."))


def adb(*args, serial=None, timeout=12, binary=False):
    command = [find_adb()] + (["-s", serial] if serial else []) + [str(a) for a in args]
    try:
        proc = subprocess.run(command, capture_output=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        raise TvError("The TV did not answer in time. Check that it is on and on the network.")
    if proc.returncode != 0:
        text = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
        raise TvError(text or "The adb command failed.")
    return proc.stdout if binary else proc.stdout.decode("utf-8", "replace").strip()


def trusted_https(url):
    """False only when the server's certificate is the problem.

    Checks against public authorities alone, as a TV does. Certificates that were
    added to a Mac's keychain by hand are left out, because the TV doesn't have them.
    """
    parts = urlparse(url)
    roots = None
    if sys.platform == "darwin":
        try:
            roots = subprocess.run(
                ["/usr/bin/security", "find-certificate", "-a", "-p",
                 "/System/Library/Keychains/SystemRootCertificates.keychain"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10).stdout or None
        except (OSError, subprocess.TimeoutExpired):
            return True
    # A packaged app brings its own SSL library, which doesn't know where this system keeps them.
    file = None if roots else next((name for name in CA_FILES if os.path.exists(name)), None)
    try:
        context = ssl.create_default_context(cafile=file, cadata=roots)
        with socket.create_connection((parts.hostname, parts.port or 443), timeout=6) as plain:
            with context.wrap_socket(plain, server_hostname=parts.hostname):
                return True
    except ssl.SSLCertVerificationError:
        return False
    except (OSError, ValueError):
        return True  # Offline or another problem: let the player show it.


def with_port(address):
    address = address.strip()
    return address + ":5555" if address and ":" not in address else address


def connected_devices():
    rows = [line.split() for line in adb("devices").splitlines()[1:]]
    return [row[0] for row in rows if len(row) >= 2 and row[1] == "device"]


def connect(address):
    """Connect over the network and return the serial, or explain what is wrong."""
    address = with_port(address)
    if not address:
        raise TvError("Enter the TV's IP address first.")
    message = adb("connect", address, timeout=15)
    for _ in range(6):
        if address in connected_devices():
            return address
        time.sleep(0.3)
    if "unauthorized" in adb("devices"):
        raise TvError("The TV is asking for permission. Accept the debugging prompt on the TV.")
    raise TvError(message or f"Could not connect to {address}.")


def pick_device(config, preferred=""):
    """Choose the TV: the given one, the last one used, a saved one, or the only one."""
    preferred = with_port(preferred or os.environ.get("JOODTV_DEVICE", ""))
    online = connected_devices()
    if preferred:
        return preferred if preferred in online else connect(preferred)
    known = [config["last_device"]] + [d["address"] for d in config["devices"]]
    known = [k for k in dict.fromkeys(known) if k]
    for address in known:
        if address in online:
            return address
    for address in known:
        if ":" in address:
            try:
                return connect(address)
            except TvError:
                continue
    if len(online) == 1:
        return online[0]
    if online:
        raise TvError("Several devices are connected. Choose the TV first.")
    raise TvError("No TV is connected. Use Find TV, or connect by IP address.")


def local_ip(towards="192.0.2.1"):
    """This computer's address on the network that leads there. No packets are sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect((towards, 9))
            return sock.getsockname()[0]
        except OSError:
            return ""


def find_tvs():
    """TVs announced over mDNS, then anything on this network with adb's port open."""
    found = []
    try:
        for line in adb("mdns", "services", timeout=8).splitlines():
            if "_adb" in line and "pairing" not in line:
                match = re.search(r"(\d+(?:\.\d+){3}:\d+)", line)
                if match:
                    found.append(match.group(1))
    except TvError:
        pass

    def is_open(ip):
        try:
            with socket.create_connection((ip, 5555), timeout=0.6):
                return f"{ip}:5555"
        except OSError:
            return None

    own = local_ip()
    if own and not own.startswith("127."):
        base = own.rsplit(".", 1)[0]
        hosts = [f"{base}.{n}" for n in range(1, 255) if f"{base}.{n}" != own]
        with ThreadPoolExecutor(64) as pool:
            found += [hit for hit in pool.map(is_open, hosts) if hit]
    return list(dict.fromkeys(found))


# ---------- Reading the TV's state ----------
STATUS_SCRIPT = """
echo '@@uptime'; cat /proc/uptime
echo '@@power'; dumpsys power 2>/dev/null | grep mWakefulness=
echo '@@focus'; dumpsys window 2>/dev/null | grep mCurrentFocus
echo '@@volume'; dumpsys audio 2>/dev/null | grep -A8 -- '- STREAM_MUSIC:'
echo '@@timer'; F=%s; if [ -f $F ]; then read P E < $F; if grep -q %s /proc/$P/cmdline 2>/dev/null; then echo $((E - $(date +%%s))); fi; fi
echo '@@media'; dumpsys media_session 2>/dev/null
""" % (TIMER_FILE, TIMER_MARK)


def parse_status(text):
    parts = {}
    for chunk in re.split(r"^@@", text, flags=re.M)[1:]:
        name, _, body = chunk.partition("\n")
        parts[name.strip()] = body

    def number(pattern, source, default=None):
        match = re.search(pattern, parts.get(source, ""))
        return int(match.group(1)) if match else default

    focus = re.findall(r"mCurrentFocus=Window\{\S+ \S+ ([^}]+)\}", parts.get("focus", ""))
    window = focus[-1].strip() if focus else ""
    uptime = re.search(r"([\d.]+)", parts.get("uptime", ""))
    status = {
        "awake": "Awake" in parts.get("power", ""),
        "window": window,
        "app": window.split("/")[0] if "/" in window else "",
        "volume": number(r"streamVolume:\s*(\d+)", "volume"),
        "volume_max": number(r"Max:\s*(\d+)", "volume", 100),
        "muted": bool(re.search(r"Muted:\s*true", parts.get("volume", ""))),
        "timer": number(r"(-?\d+)", "timer"),
        "media": None,
        "sessions": {},  # Each app's player state. STOPPED in Just Player means the video ended.
    }
    uptime_ms = float(uptime.group(1)) * 1000 if uptime else 0
    blocks = re.split(r"\n(?=\s+ownerPid=)", parts.get("media", ""))[1:]
    for block in blocks:
        owner = re.search(r"package=(\S+)", block)
        state = re.search(r"state=PlaybackState \{state=(?:\w+\()?(\d+)", block)
        if owner and state:
            status["sessions"].setdefault(owner.group(1), PLAYER_STATES.get(int(state.group(1)), ""))
    for block in blocks:
        state = re.search(r"state=PlaybackState \{state=(?:(\w+)\()?(\d+)\)?, position=(-?\d+)"
                          r".*?speed=([\d.]+), updated=(\d+)", block)
        if not state or not re.search(r"active=true", block):
            continue
        name = state.group(1) or {3: "PLAYING", 2: "PAUSED", 6: "BUFFERING"}.get(int(state.group(2)), "")
        if name not in ("PLAYING", "PAUSED", "BUFFERING"):
            continue
        package = re.search(r"package=(\S+)", block)
        position = int(state.group(3))
        if name == "PLAYING" and uptime_ms:
            position += max(0, uptime_ms - int(state.group(5))) * float(state.group(4))
        described = re.search(r"metadata: size=\d+, description=(.*)", block)
        labels = [] if not described else [
            p.strip() for p in described.group(1).split(", ") if p.strip() not in ("", "null")]
        identity = " ".join(labels)
        if labels and re.search(r"\?\w+=|://", labels[0]):
            labels = []  # A raw download link, not a title.
        status["media"] = {
            "package": package.group(1) if package else "",
            "state": name, "position": int(position / 1000), "id": identity,
            "title": labels[0] if labels else "",
            "subtitle": labels[1] if len(labels) > 1 else "",
        }
        break
    return status


def clock(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def parse_time(text):
    """'1:02:03', '12:30' or '90' -> seconds; '+30' or '-1:00' -> a jump; '50%' -> a share.

    Returns ("to" | "jump" | "percent", number).
    """
    text = text.strip().replace(" ", "")
    percent = re.fullmatch(r"(\d{1,3})%", text, re.A)
    if percent and int(percent.group(1)) <= 100:
        return "percent", int(percent.group(1))
    match = re.fullmatch(r"([+-]?)((?:\d+:){0,2}\d+)", text, re.A)
    parts = [int(p) for p in match.group(2).split(":")] if match else []
    if not match or any(p > 59 for p in parts[1:]):
        raise TvError("Write a time like 12:30, 1:05:00, +30, -30 or 50%.")
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return ("jump", -seconds if match.group(1) == "-" else seconds) if match.group(1) else ("to", seconds)


# ---------- Controlling the TV ----------
class Tv:
    """One TV. Keys go through a shell that stays open, so presses are quick and in order."""

    def __init__(self, serial, config):
        self.serial = serial
        self.config = config
        self._keys = None
        self._lock = threading.Lock()

    def shell(self, command, timeout=12):
        return adb("shell", command, serial=self.serial, timeout=timeout)

    def key(self, name, times=1):
        code = KEYS.get(str(name).lower(), name)
        if not str(code).isdigit():
            raise TvError(f"Unknown key: {name}")
        line = f"input keyevent {' '.join([str(code)] * times)}\n".encode()
        with self._lock:
            for attempt in (1, 2):
                if self._keys is None or self._keys.poll() is not None:
                    self._keys = subprocess.Popen(
                        [find_adb(), "-s", self.serial, "shell"], stdin=subprocess.PIPE,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    self._keys.stdin.write(line)
                    self._keys.stdin.flush()
                    return
                except OSError:
                    self._keys = None
            raise TvError("The TV disconnected.")

    def close(self):
        """Let queued keys finish, then close the key shell."""
        with self._lock:
            if self._keys and self._keys.poll() is None:
                try:
                    self._keys.stdin.close()
                    self._keys.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    self._keys.kill()
            self._keys = None

    def status(self):
        return parse_status(self.shell(STATUS_SCRIPT, timeout=10))

    def media(self, action):
        """play, pause, play-pause, next, previous, rewind, fast-forward, stop"""
        self.shell(f"cmd media_session dispatch {shlex.quote(action)}")

    def _media_helper(self, *args):
        """Run the small media helper on the TV, copying it there the first time."""
        try:
            version = hashlib.sha256(MEDIA_HELPER.read_bytes()).hexdigest()[:10]
        except OSError:
            raise TvError(f"The seek helper is missing: {MEDIA_HELPER}")
        jar = f"/data/local/tmp/joodmedia-{version}.jar"
        command = (f"if [ -f {jar} ]; then CLASSPATH={jar} app_process / JoodMedia "
                   f"{' '.join(str(a) for a in args)} 2>/dev/null; true; else echo missing; fi")
        output = self.shell(command, timeout=15)
        if output == "missing":
            self.shell("rm -f /data/local/tmp/joodmedia-*.jar")
            adb("push", MEDIA_HELPER, jar, serial=self.serial, timeout=30)
            output = self.shell(command, timeout=15)
        fields = output.splitlines()[-1].split("\t") if output else ["error", "The TV gave no answer."]
        if fields[0] == "error" or (fields[0] != "nothing" and len(fields) < 6):
            raise TvError(fields[1] if fields[0] == "error" and len(fields) > 1 else "Could not read the player.")
        if fields[0] == "nothing":
            return None
        return {"package": fields[0], "playing": fields[1] == "3", "position": int(fields[2]) / 1000,
                "duration": int(fields[3]) / 1000, "can_seek": fields[4] == "1",
                "title": base64.b64decode(fields[5]).decode("utf-8", "replace")}

    def progress(self):
        """Exact position and length of what is playing, or None."""
        return self._media_helper("info")

    def seek_to(self, seconds):
        """Go to an exact time. Works with any app whose player allows it."""
        found = self._media_helper("seek", max(0, int(seconds * 1000)))
        if not found:
            raise TvError("Nothing is playing.")
        return found

    def seek(self, text):
        kind, amount = parse_time(text)
        if kind == "to":
            return self.seek_to(amount)
        if kind == "jump":
            found = self._media_helper("jump", amount * 1000)
        else:
            found = self.progress()
            if found and not found["duration"]:
                raise TvError("The length of this video is not known.")
            if found:
                found = self.seek_to(found["duration"] * amount / 100)
        if not found:
            raise TvError("Nothing is playing.")
        return found

    def set_volume(self, level):
        self.shell(f"cmd media_session volume --show --stream 3 --set {max(0, int(level))}")

    # Apps
    def apps(self, hidden=False):
        """Apps with an icon, as {package: component}. TV entries win over phone ones.

        hidden=True gives only the hidden ones, which the TV leaves out otherwise.
        """
        found = {}
        flags = "--query-flags 512 " if hidden else ""  # Also look at turned-off apps
        for category in ("LEANBACK_LAUNCHER", "LAUNCHER"):
            output = self.shell(f"cmd package query-activities --brief {flags}-a "
                                f"android.intent.action.MAIN -c android.intent.category.{category}")
            for line in output.splitlines():
                match = re.fullmatch(r"\s*([\w.]+)/([\w.$]+)\s*", line)
                if match:
                    found.setdefault(match.group(1), line.strip())
        if hidden:
            off = set(re.findall(r"^package:(\S+)", self.shell("pm list packages -d"), re.M))
            found = {package: component for package, component in found.items() if package in off}
        return found

    def is_hidden(self, package):
        return f"package:{package}" in self.shell("pm list packages -d").split()

    def hide_app(self, package):
        """Turn an app off: no icon and it can't open, but it keeps its data and sign-in."""
        home = self.shell("cmd package resolve-activity --brief -a android.intent.action.MAIN "
                          "-c android.intent.category.HOME").splitlines()
        if package in KEEP_SHOWN or (home and home[-1].strip().startswith(package + "/")):
            raise TvError(f"{self.config.app_name(package)} can't be hidden, because the TV needs it.")
        self._turn(package, "disable-user --user 0", "disabled-user", "hide")

    def show_app(self, package):
        self._turn(package, "enable", "enabled", "show")

    def _turn(self, package, command, expected, verb):
        output = self.shell(f"pm {command} {shlex.quote(package)} 2>&1")
        if f"new state: {expected}" not in output:
            reason = output.strip().splitlines()[-1] if output.strip() else "The TV gave no answer."
            raise TvError(f"The TV did not {verb} {self.config.app_name(package)}: {reason}")

    def match_app(self, name, hidden=False):
        found = self._named(name, self.apps(hidden))
        if found:
            return found
        other = self._named(name, self.apps(not hidden))
        if other:
            raise TvError(f"{self.config.app_name(other)} is " + (
                "not hidden." if hidden else f"hidden. Show it first: joodtv show {name}"))
        raise TvError(f"No {'hidden ' if hidden else ''}app called “{name}” on the TV.")

    def _named(self, name, apps):
        if name in apps:
            return name
        wanted = name.lower()
        names = {p: self.config.app_name(p).lower() for p in apps}
        for test in (lambda p: names[p] == wanted, lambda p: names[p].startswith(wanted),
                     lambda p: wanted in names[p] or wanted in p.lower()):
            hits = [p for p in apps if test(p)]
            if len(hits) == 1:
                return hits[0]
            if hits:
                raise TvError("Which one? " + ", ".join(sorted(self.config.app_name(p) for p in hits)))
        return ""

    def launch(self, package):
        component = self.apps().get(package)
        if not component:
            raise TvError(self._missing(package))
        self._start(f"am start -n {shlex.quote(component)}")

    def _missing(self, package):
        """Why an app didn't open."""
        name = self.config.app_name(package)
        return (f"{name} is hidden on this TV. Show it first, in the Apps tab." if self.is_hidden(package)
                else f"{name} is not installed on this TV.")

    def close_app(self, package):
        self.shell(f"am force-stop {shlex.quote(package)}")

    def _start(self, command, timeout=15):
        output = self.shell(command + " 2>&1", timeout=timeout)
        problems = [line.strip() for line in output.splitlines() if line.strip().startswith("Error")]
        if problems:  # Android prints "Error type 3" first, and the reason on the next line.
            raise TvError(problems[-1].removeprefix("Error").lstrip(": "))
        return output

    # Links, typing and files
    def open_link(self, url):
        """YouTube links open in the YouTube app, everything else in the TV's default app."""
        url = url.strip()
        if not url:
            raise TvError("Enter or paste a link first.")
        if "://" not in url:
            url = "https://" + url
        host = (urlparse(url).hostname or "").lower()
        app = ""
        if host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com"):
            app = f" -p {YOUTUBE}"
        self._start(f"am start -a android.intent.action.VIEW -d {shlex.quote(url)}{app}")

    def youtube_search(self, words):
        if not words.strip():
            raise TvError("Type what to search for first.")
        self.open_link("https://www.youtube.com/results?search_query=" + quote_plus(words.strip()))

    def play_link(self, url, subtitle="", title="", shared=False, player=""):
        """Play a link in the chosen player. `shared` means this computer is serving it."""
        if (player or self.config.player) == "just":
            if subtitle and not shared:
                raise TvError("Just Player can only use subtitles with files shared from this computer. "
                              "Choose VLC to add a subtitle to this link.")
            self.play_in_just(url, title)
        else:
            self.play_in_vlc(url, subtitle)

    def play_in_just(self, url, title=""):
        """Just Player resumes where you stopped, and looks for subtitles next to the video."""
        url = url.strip()
        if urlparse(url).path.lower().endswith(JUST_CANT_PLAY):
            raise TvError("Just Player can't play WMV or WMA files. Choose VLC for this one.")
        if url.lower().startswith("https://") and not trusted_https(url):
            raise TvError("Just Player can't open this link, because the server's security certificate "
                          "isn't trusted (it may be self-signed). Choose VLC for this one.")
        named = f" --es title {shlex.quote(title)}" if title else ""
        # It only reads the title when it starts fresh, so close it first. It saves your place in
        # the current video when you leave it, so go Home before closing it in the middle of one.
        leave = "input keyevent 3; sleep 1; " if self.status()["sessions"].get(JUST) in (
            "PLAYING", "PAUSED", "BUFFERING") else ""
        try:
            self._start(f"{leave}am force-stop {JUST}; am start -n {JUST}/.PlayerActivity "
                        f"-a android.intent.action.VIEW -d {shlex.quote(url)} -t 'video/*'{named}")
        except TvError as error:
            if "does not exist" in str(error):
                raise TvError(self._missing(JUST))
            raise

    def play_in_vlc(self, url, subtitle=""):
        """Play a link from the beginning. `tvvlc restart` can open it again afterwards."""
        url, on_tv = url.strip(), ""
        if not re.match(r"(https?|rtsp|rtmp)://", url, re.I):
            raise TvError("Enter a full link that starts with http:// or https://.")
        if subtitle:
            path = Path(subtitle).expanduser()
            if not path.is_file():
                raise TvError(f"No such subtitle file: {path}")
            if path.suffix.lower() not in VLC_SUBTITLES:
                raise TvError(f"This is not a subtitle file: {path.name}")
            # Copy it before closing VLC, so a failed copy leaves the current video alone.
            on_tv = f"{VLC_FOLDER}/subtitle{path.suffix.lower()}"
            self.shell(f"mkdir -p {VLC_FOLDER}")
            adb("push", path, on_tv, serial=self.serial, timeout=60)
        extra = f" --es subtitles_location {on_tv}" if on_tv else ""
        try:
            output = self._start(f"am force-stop {VLC}; sleep 1; am start -W -a android.intent.action.VIEW "
                                 f"-d {shlex.quote(url)} -t 'video/*' -p {VLC} --ez from_start true{extra}",
                                 timeout=40)
        except TvError as error:
            if "unable to resolve" in str(error) or "does not exist" in str(error):
                raise TvError(self._missing(VLC))
            raise
        if "Status: ok" not in output:
            raise TvError("VLC did not open the link.")
        try:
            LAST_LINK.parent.mkdir(parents=True, exist_ok=True)
            LAST_LINK.touch(mode=0o600)
            LAST_LINK.write_text(f"{url}\n{on_tv}\n", encoding="utf-8")
        except OSError:
            pass  # Only `tvvlc restart` needs it.

    def type_text(self, text):
        """adb can only type plain English characters."""
        if not text:
            return
        if not text.isascii():
            raise TvError("adb can only type English letters, numbers and symbols. For Arabic, use "
                          "YouTube search, or Mirror TV and paste with Command+V in its window.")
        # `input text` turns "%s" into a space, so never send those two characters together.
        for piece in re.split(r"(?<=%)(?=s)", text.replace("\n", " ")):
            self.shell(f"input text {shlex.quote(piece)}")

    def send_file(self, path, folder=""):
        path = Path(path).expanduser()
        if not path.is_file():
            raise TvError(f"No such file: {path}")
        if not folder:
            folder = next((name for name, types in FOLDERS.items()
                           if path.suffix.lower() in types), "Download")
        target = f"/sdcard/{folder}/{path.name}"
        self.shell(f"mkdir -p /sdcard/{folder}")
        adb("push", path, target, serial=self.serial, timeout=3600)
        try:  # Ask Android to list the new file in media apps.
            self.shell("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "
                       + shlex.quote("file://" + target))
        except TvError:
            pass
        return target

    def install(self, path):
        adb("install", "-r", Path(path).expanduser(), serial=self.serial, timeout=600)

    def screenshot(self):
        data = adb("exec-out", "screencap", "-p", serial=self.serial, timeout=20, binary=True)
        start = data.find(b"\x89PNG")
        if start < 0:
            raise TvError("The TV did not return a picture.")
        return data[start:]

    def mirror(self):
        places = ("/opt/homebrew/bin/scrcpy", "/usr/local/bin/scrcpy")  # Not on the PATH of Finder apps
        tool = shutil.which("scrcpy") or next((place for place in places if Path(place).exists()), "")
        if not tool:
            raise TvError("Mirroring needs scrcpy. " + (
                "Install it with: brew install scrcpy" if sys.platform == "darwin"
                else "Install it first: https://github.com/Genymobile/scrcpy"))
        env = dict(os.environ, ADB=find_adb())
        subprocess.Popen([tool, "-s", self.serial, "--video-bit-rate", "4M", "--max-fps", "30",
                          "--max-size", "1024", "--no-audio", "--window-title", "Jood TV"],
                         env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)

    def open_receiver(self):
        """Open the TV's AirPlay app, so that iPhones list the TV under Screen Mirroring.

        Returns the app, or "" when there is none and the Play Store shows one to install. Nothing is
        installed unless someone chooses Install on the TV.
        """
        shown = self.apps()
        found = next((package for package in RECEIVERS if package in shown), "")
        hidden = "" if found else next((package for package in RECEIVERS if self.is_hidden(package)), "")
        if hidden:
            raise TvError(self._missing(hidden))
        self.shell(f"input keyevent {KEYS['wake']}")
        if found:
            self._start(f"am start -n {shlex.quote(shown[found])}")
        else:
            self._start("am start -a android.intent.action.VIEW -d "
                        + shlex.quote(f"market://details?id={AIRPLAY_RECEIVER}") + " -p com.android.vending")
        return found

    # Power, sleep timer and scenes
    def cancel_timer(self):
        self.shell(f"F={TIMER_FILE}; if [ -f $F ]; then read P E < $F; "
                   f"grep -q {TIMER_MARK} /proc/$P/cmdline 2>/dev/null && kill -- -$P; rm -f $F; fi; true")

    def sleep_in(self, minutes):
        """Turn the TV off later. The timer runs on the TV, so this computer can sleep."""
        seconds = int(float(minutes) * 60)
        if seconds <= 0:
            raise TvError("The sleep timer needs at least one minute.")
        self.cancel_timer()
        job = (f"echo $$ $(($(date +%s) + {seconds})) > {TIMER_FILE}; sleep {seconds}; "
               f"rm -f {TIMER_FILE}; input keyevent {KEYS['sleep']}")
        self.shell(f"setsid nohup sh -c {shlex.quote(job)} {TIMER_MARK} "
                   ">/dev/null 2>&1 </dev/null &")

    def free_memory(self):
        """Close idle background apps. Whatever is on screen or playing keeps running."""
        def available():
            match = re.search(r"MemAvailable:\s*(\d+)", self.shell("cat /proc/meminfo"))
            return int(match.group(1)) // 1024 if match else 0
        before = available()
        self.shell("am kill-all")
        time.sleep(1.5)
        return before, available()

    def run_scene(self, scene):
        if scene.get("off"):
            self.cancel_timer()
            self.media("pause")
            self.key("sleep")
            return
        if scene.get("wake"):
            self.key("wake")
            time.sleep(1.0)
        if scene.get("volume") is not None:
            self.set_volume(scene["volume"])
        if scene.get("link"):
            self.open_link(scene["link"])
        elif scene.get("app"):
            self.launch(scene["app"])
        if scene.get("sleep"):
            self.sleep_in(scene["sleep"])

    def info(self):
        script = ("getprop ro.product.manufacturer; getprop ro.product.model; "
                  "getprop ro.build.version.release; wm size | tail -1; "
                  "df -h /data | tail -1; grep -E 'MemTotal|MemAvailable' /proc/meminfo; "
                  "cat /proc/uptime; ip -4 -o addr show scope global | head -1")
        lines = self.shell(script).splitlines() + [""] * 9
        disk = lines[4].split()
        memory = [int(n) // 1024 for n in re.findall(r"(\d+) kB", " ".join(lines[5:7]))]
        address = re.search(r"inet ([\d.]+)", lines[8])
        return {
            "Model": f"{lines[0]} {lines[1]}".strip(),
            "Android": lines[2],
            "Screen": lines[3].split(":")[-1].strip(),
            "Storage": f"{disk[3]} free of {disk[1]}" if len(disk) > 4 else "—",
            "Memory": f"{memory[1]} MB free of {memory[0]} MB" if len(memory) > 1 else "—",
            "On for": clock(float((lines[7].split() or ["0"])[0])),
            "IP address": address.group(1) if address else "—",
        }


# ---------- Command line ----------
HELP = """Jood TV Remote

Usage:
  joodtv                       Open the app
  joodtv now                   What the TV is doing

Control
  joodtv key <name> [times]    Press a key (up, down, left, right, ok, back, home,
                               menu, source, volup, voldown, mute, chup, chdown …)
  joodtv vol [30 | +5 | -5]    Show or set the volume
  joodtv pause | next | prev   Control what is playing (pause again to resume)
  joodtv seek <time>           Go to 12:30 or 50%, or jump +30 / -30 seconds
  joodtv on | off              Wake the TV / put it to sleep
  joodtv sleep [minutes|off]   Sleep timer; it keeps running if this computer sleeps
  joodtv scene [name]          List scenes, or run one

Apps and links
  joodtv apps                  List the TV's apps
  joodtv app <name>            Open an app, e.g. joodtv app netflix
  joodtv close <name>          Close an app
  joodtv hide <name>           Hide an app. It keeps its data and sign-in
  joodtv show <name>           Show a hidden app again
  joodtv hidden                List the hidden apps
  joodtv yt <words>            Search YouTube (Arabic works)
  joodtv open '<link>'         Open a link on the TV
  joodtv vlc '<link>' [srt]    Play a link in VLC, with an optional subtitle
  joodtv just '<link>'         Play a link in Just Player
  joodtv player [vlc|just]     Show or choose the player for cast, share and the app
  joodtv type <text>           Type into the TV (English only)

Play from this computer
  joodtv cast <file>           Play a file from this computer on the TV, without copying it
  joodtv share [folder]        Share a folder: play it on the TV or copy the links

Files and screen
  joodtv send <file>           Copy a file to the right folder on the TV
  joodtv shot [file.png]       Save a screenshot
  joodtv mirror                Show and control the TV in a window
  joodtv iphone                Get the TV ready to show an iPhone's screen

Connection
  joodtv find                  Look for TVs on this network
  joodtv connect <IP[:port]>   Connect, and remember this TV
  joodtv disconnect            Disconnect the TV
  joodtv devices               List connected devices
  joodtv free                  Close idle background apps on the TV
  joodtv reboot                Restart the TV

Use another TV once:  JOODTV_DEVICE=192.168.1.50 joodtv now
"""


def describe(status, config, length=0):
    lines = ["Power:    " + ("on" if status["awake"] else "asleep")]
    if status["app"]:
        lines.append("App:      " + config.app_name(status["app"]))
    elif status["window"]:
        lines.append("Showing:  " + status["window"])
    media = status["media"]
    if media:
        title = f" · {media['title']}" if media["title"] else ""
        lines.append(f"Media:    {media['state'].lower()} in {config.app_name(media['package'])}"
                     f"{title} · {clock(media['position'])}" + (f" of {clock(length)}" if length else ""))
    if status["volume"] is not None:
        lines.append(f"Volume:   {status['volume']}/{status['volume_max']}"
                     + (" (muted)" if status["muted"] else ""))
    if status["timer"] is not None:
        lines.append(f"Sleep in: {clock(status['timer'])}")
    return "\n".join(lines)


class PlayQueue:
    """Plays shared files one after another in Just Player, which can't open a playlist.

    It runs on this computer: it starts a file, waits until the TV says the video ended, then starts
    the next one. It stops by itself when you close Just Player or open something else.
    `report(text, error)` is called from its own thread.
    """
    POLL = 3          # Seconds between looks at the TV
    PATIENCE = 30     # Seconds without a picture before a file counts as unplayable

    def __init__(self, tv, share, names, report):
        self.tv, self.share, self.report = tv, share, report
        self.names = [n for n in names if not n.lower().endswith(JUST_CANT_PLAY)]
        if not self.names:
            raise TvError("Just Player can't play these files. Choose VLC to play them.")
        self.left_out = len(names) - len(self.names)
        self.index = self.step = 0
        self.active = True
        self.wake = threading.Event()

    def start(self):
        def work():
            try:
                self._run()
            except Exception as problem:  # Say so, instead of silently not playing the next file.
                if self.active:
                    self.active = False
                    self.report(f"Play all stopped after an unexpected problem: {problem!r}", True)
        threading.Thread(target=work, daemon=True).start()
        return self

    def stop(self):
        """Stop moving on to the next file. What is playing now keeps playing."""
        self.active = False
        self.wake.set()

    def skip(self, step):
        """Go to the next (1) or previous (-1) file. False when there is none."""
        if not self.active or not 0 <= self.index + step < len(self.names):
            return False
        self.step = step
        self.wake.set()
        return True

    def _run(self):
        failures, last, error = 0, "Played the whole folder", False
        while self.active and self.index < len(self.names):
            name = self.names[self.index]
            try:
                self.tv.play_link(self.share.link(name), title=Path(name).stem, shared=True, player="just")
            except (TvError, OSError) as problem:
                last, error = str(problem), True
                break
            if not self.active:
                return
            extra = f" ({self.left_out} WMV/WMA left out)" if self.left_out and not self.index else ""
            self.report(f"Playing {self.index + 1} of {len(self.names)} in Just Player: "
                        f"{Path(name).name}{extra}", False)
            result = self._wait()
            if not self.active:
                return
            if result == "closed":
                last = "Play all stopped, because Just Player was closed"
                break
            if result == "lost":
                last, error = "Play all stopped, because the TV can't be reached.", True
                break
            failures = failures + 1 if result == "failed" else 0
            if failures == 3:
                last, error = "Play all stopped, because Just Player could not play 3 files in a row.", True
                break
            self.index += self.step or 1
            self.step = 0
        if self.active:
            self.active = False
            self.report(last, error)

    def _wait(self):
        """Wait until this file is over: ended, skipped, failed, closed or lost."""
        seen, missing, unreachable = False, 0, 0
        while True:
            self.wake.wait(self.POLL)
            self.wake.clear()
            if not self.active or self.step:
                return "skipped"
            try:
                status = self.tv.status()
            except (TvError, OSError):
                unreachable += 1
                if unreachable * self.POLL >= self.PATIENCE:
                    return "lost"
                continue
            unreachable = 0
            state = status["sessions"].get(JUST, "")
            if state == "STOPPED":
                return "ended"
            if state == "ERROR":
                return "failed"
            if state:
                seen, missing = True, 0
                continue
            missing += 1  # Look again before deciding: a video that is just opening has no player yet.
            if status["app"] != JUST or not status["awake"]:
                if missing >= (2 if seen else 5):
                    return "closed"
            elif missing * self.POLL >= self.PATIENCE:
                return "failed"


def share_command(config, command, target):
    """Share a folder until Ctrl+C. `cast` also starts one file on the TV."""
    from jood_tv_share import Share, find_subtitle
    target = Path(target or config.data.get("share_folder", "")).expanduser() if (
        target or config.data.get("share_folder")) else None
    if target is None or (command == "cast" and not target.is_file()):
        raise TvError("Usage: joodtv cast <file>" if command == "cast" else "Usage: joodtv share <folder>")
    share = Share(target.parent if command == "cast" else target, config)
    files = [target.name] if command == "cast" else share.files()
    if not files:
        raise TvError(f"No videos or music in {share.root}")

    queue = None

    def play(name):
        """One file in the chosen player."""
        subtitle = find_subtitle(share.root / name)
        if queue:
            queue.stop()
        tv = Tv(pick_device(config), config)
        try:
            tv.play_link(share.link(name), subtitle, Path(name).stem, shared=True)
        finally:
            tv.close()
        print(f"Playing in {PLAYERS[config.player]}" + (f" with {Path(subtitle).name}" if subtitle else ""))

    def play_all():
        """VLC opens the whole list by itself. Just Player gets one file after another."""
        nonlocal queue
        if queue:
            queue.stop()
            queue = None
        tv = Tv(pick_device(config), config)
        if config.player == "just":
            queue = PlayQueue(tv, share, files, lambda text, error: print(f"\n{text}", flush=True)).start()
        else:
            tv.play_in_vlc(share.playlist_link)
            print("Playing the whole folder in VLC")

    def play_next():
        if queue and queue.active:
            if not queue.skip(1):
                print("This is the last file.")
        else:
            Tv(pick_device(config), config).media("next")

    share.start()
    try:
        if command == "cast":
            if not share.locate(share.code(target.name), target.name):
                raise TvError(f"This is not a video or music file: {target.name}")
            print(f"Link: {share.link(target.name)}")
            play(target.name)
            print("Keep this running while you watch. Press Ctrl+C to stop.")
            while True:
                time.sleep(3600)
        config.set("share_folder", str(share.root))
        for number, name in enumerate(files, 1):
            print(f"{number:>4}  {name}\n      {share.link(name)}")
        print(f"\nWhole folder: {share.page_link}\nVLC playlist: {share.playlist_link}\n")
        if not sys.stdin.isatty():
            print("Sharing until this command is stopped.", flush=True)
            while True:
                time.sleep(3600)
        while True:
            choice = input("Number = play on the TV · a = play all · n = next · q = stop sharing: ").strip().lower()
            try:
                if choice == "q":
                    return 0
                if choice == "a":
                    play_all()
                elif choice == "n":
                    play_next()
                elif choice.isdecimal() and 1 <= int(choice) <= len(files):
                    play(files[int(choice) - 1])
                elif choice:
                    print(f"Type a number from 1 to {len(files)}, a, n or q.")
            except TvError as error:
                print(f"joodtv: {error}")
    except (KeyboardInterrupt, EOFError):
        print("\nStopped sharing")
        return 0
    finally:
        if queue:
            queue.stop()
        share.stop()


def main(argv):
    command, args = (argv[0].lower() if argv else "help"), argv[1:]
    if command in ("help", "-h", "--help"):
        print(HELP, end="")
        return 0
    if command in ("version", "--version"):
        print(f"Jood TV Remote {VERSION}")
        return 0
    config = Config()

    def need(what):
        if not args:
            raise TvError(f"Usage: joodtv {command} {what}")
        return " ".join(args)

    if command == "devices":
        print(adb("devices", "-l"))
        return 0
    if command == "find":
        print("\n".join(find_tvs()) or "No TV found. Is wireless debugging on?")
        return 0
    if command == "connect":
        serial = connect(need("<IP[:port]>"))
        config.set("last_device", serial)
        print(f"Connected to {serial}")
        return 0
    if command == "disconnect":
        print(adb("disconnect", with_port(args[0] if args else config["last_device"])))
        return 0

    aliases = {"status": "now", "volume": "vol", "prev": "previous", "play": "pause",
               "launch": "app", "stop": "close", "youtube": "yt", "screenshot": "shot"}
    command = aliases.get(command, command)
    known = {"now", "key", "vol", "seek", "pause", "next", "previous", "on", "off", "sleep", "scene", "apps",
             "app", "close", "hide", "show", "hidden", "yt", "open", "vlc", "just", "player", "share", "cast", "type", "send", "shot", "mirror", "iphone", "free", "reboot"}
    if command not in known:
        raise TvError(f"Unknown command: {command}\nRun 'joodtv help' for usage.")

    if command == "player":
        if args:
            chosen = {"vlc": "vlc", "just": "just", "justplayer": "just"}.get("".join(args).lower())
            if not chosen:
                raise TvError("Usage: joodtv player [vlc|just]")
            config.set("player", chosen)
        print(f"Player: {PLAYERS[config.player]}")
        return 0
    if command in ("share", "cast"):
        return share_command(config, command, " ".join(args))
    if command == "scene" and not args:
        print("\n".join(s["name"] for s in config["scenes"]))
        return 0

    tv = Tv(pick_device(config), config)
    try:
        if command == "now":
            status, length = tv.status(), 0
            if status["media"]:
                try:
                    length = (tv.progress() or {}).get("duration", 0)
                except TvError:
                    pass  # The rest is still worth showing.
            print(describe(status, config, length))
        elif command == "seek":
            found = tv.seek(need("<12:30 | 50% | +30 | -30>"))
            print(f"At {clock(found['position'])}" + (
                f" of {clock(found['duration'])}" if found["duration"] else ""))
        elif command == "key":
            need("<name> [times]")
            times = int(args[1]) if len(args) > 1 and args[1].isdigit() else 1
            name = "ok" if args[0].lower() == "enter" else args[0]  # As in earlier versions
            tv.key(name, max(1, min(times, 50)))
        elif command == "vol":
            status = tv.status()
            if args:
                if not re.fullmatch(r"[+-]?\d+", args[0]):
                    raise TvError("Usage: joodtv vol [30 | +5 | -5]")
                level = int(args[0]) + (status["volume"] or 0 if args[0][0] in "+-" else 0)
                level = max(0, min(level, status["volume_max"]))
                tv.set_volume(level)
                print(f"Volume {level}")
            else:
                print(f"Volume {status['volume']}/{status['volume_max']}"
                      + (" (muted)" if status["muted"] else ""))
        elif command == "pause":
            tv.media("play-pause")
        elif command in ("next", "previous"):
            tv.media(command)
        elif command == "on":
            tv.key("wake")
        elif command == "off":
            tv.key("sleep")
        elif command == "sleep":
            if not args:
                left = tv.status()["timer"]
                print(f"The TV turns off in {clock(left)}" if left is not None else "No sleep timer is set.")
            elif args[0] in ("off", "cancel", "0"):
                tv.cancel_timer()
                print("Sleep timer cancelled")
            elif re.fullmatch(r"\d+(\.\d+)?", args[0]):
                tv.sleep_in(args[0])
                print(f"The TV turns off in {args[0]} minutes")
            else:
                raise TvError("Usage: joodtv sleep [minutes|off]")
        elif command == "scene":
            wanted = " ".join(args).lower()
            scene = next((s for s in config["scenes"] if s["name"].lower() == wanted), None)
            if not scene:
                raise TvError(f"No scene called “{' '.join(args)}”.")
            tv.run_scene(scene)
            print(f"Scene: {scene['name']}")
        elif command in ("apps", "hidden"):
            found = tv.apps(hidden=command == "hidden")
            for package in sorted(found, key=lambda p: config.app_name(p).lower()):
                print(f"{config.app_name(package):<24} {package}")
            if not found and command == "hidden":
                print("No apps are hidden.")
        elif command in ("hide", "show"):
            package = tv.match_app(need("<name>"), hidden=command == "show")
            (tv.hide_app if command == "hide" else tv.show_app)(package)
            print(f"{config.app_name(package)} is " + ("hidden" if command == "hide" else "shown again"))
        elif command in ("app", "close"):
            package = tv.match_app(need("<name>"))
            (tv.launch if command == "app" else tv.close_app)(package)
            print(("Opened " if command == "app" else "Closed ") + config.app_name(package))
        elif command == "yt":
            tv.youtube_search(need("<words>"))
        elif command == "open":
            tv.open_link(need("'<link>'"))
        elif command == "vlc":
            need("'<link>' [subtitle]")
            tv.play_in_vlc(args[0], args[1] if len(args) > 1 else "")
            print("Opened in VLC")
        elif command == "just":
            tv.play_link(need("'<link>'"), player="just")
            print("Opened in Just Player")
        elif command == "type":
            tv.type_text(need("<text>"))
        elif command == "send":
            print("Copied to " + tv.send_file(need("<file>")))
        elif command == "shot":
            path = Path(args[0] if args else
                        f"~/Desktop/tv-{time.strftime('%Y-%m-%d-%H%M%S')}.png").expanduser()
            path.write_bytes(tv.screenshot())
            print(f"Saved {path}")
        elif command == "mirror":
            tv.mirror()
        elif command == "iphone":
            package = tv.open_receiver()
            print(f"Opened {config.app_name(package)} on the TV. {IPHONE_STEPS}" if package else IPHONE_STORE)
        elif command == "free":
            before, after = tv.free_memory()
            print(f"Free memory: {before} MB -> {after} MB")
        elif command == "reboot":
            adb("reboot", serial=tv.serial)
            print("The TV is restarting")
    finally:
        tv.close()
    return 0


def cli():
    try:
        return main(sys.argv[1:])
    except (TvError, OSError) as error:
        print(f"joodtv: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    # Run the imported copy, so jood_tv_share raises the same TvError that is caught here.
    import jood_tv_core
    sys.exit(jood_tv_core.cli())
