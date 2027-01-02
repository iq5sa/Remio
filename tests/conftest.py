"""A pretend TV, so no test ever reaches a real one."""

import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import jood_tv_core as core

HOME = "com.google.android.apps.tv.launcherx"
ICONS = {"com.netflix.ninja": ".Main", core.VLC: ".Start", "to.sflix.app": ".Main", core.JUST: ".PlayerActivity",
         "com.android.tv.settings": ".Main", HOME: ".home.HomeActivity", "com.example.off": ".Main"}
STATES = {name: number for number, name in core.PLAYER_STATES.items()}


class PretendTv(core.Tv):
    """Answers shell commands like a TV: it remembers hidden apps and what Just Player is doing."""

    def __init__(self, serial="192.168.1.50:5555", config=None):
        super().__init__(serial, config)
        self.added = {}  # More apps, as {package: activity}
        self.off = {"com.example.off", "com.example.noicon"}
        self.app, self.state, self.awake, self.offline = HOME, "", True, False
        self.started, self.commands, self.unplayable, self.refusal = [], [], (), ""

    def key(self, name, times=1):
        self.commands.append(f"KEY {name}")

    def close(self):
        pass

    def play_in_vlc(self, url, subtitle=""):
        self.started.append(f"VLC {url}")
        self.app, self.state = core.VLC, ""

    def shell(self, command, timeout=0):
        if self.offline:
            raise core.TvError("offline")
        if "@@" in command:
            return self.report(self.state)
        self.commands.append(command)
        if "query-activities" in command:
            return "\n".join(f"  {p}/{a}" for p, a in (ICONS | self.added).items()
                             if p not in self.off or "--query-flags 512" in command)
        if "pm list packages -d" in command:
            return "\n".join(f"package:{p}" for p in sorted(self.off))
        if "resolve-activity" in command:
            return f"priority=0\n{HOME}/.home.HomeActivity"
        change = re.match(r"pm (disable-user --user 0|enable) (\S+)", command)
        if change:
            hide, package = change.group(1) != "enable", change.group(2)
            if self.refusal:
                return self.refusal
            (self.off.add if hide else self.off.discard)(package)
            return f"Package {package} new state: {'disabled-user' if hide else 'enabled'}"
        if "am start" in command and core.JUST in command:
            if core.JUST in self.off:
                return "Starting: Intent\nError type 3\nError: Activity class {x} does not exist."
            url = re.search(r"-d (\S+)", command).group(1).strip("'")
            self.started.append(url)
            self.app = core.JUST
            self.state = "" if any(part in url for part in self.unplayable) else "PLAYING"
        return "Starting: Intent"

    def report(self, state):
        session = (f"      ownerPid=1\n      package={core.JUST}\n      active=true\n"
                   f"      state=PlaybackState {{state={state}({STATES[state]}), position=70522, "
                   "buffered position=1, speed=1.0, updated=22979519, actions=7\n") if state else ""
        return (f"@@uptime\n100 1\n@@power\n mWakefulness={'Awake' if self.awake else 'Asleep'}\n"
                f"@@focus\n  mCurrentFocus=Window{{1 u0 {self.app}/x}}\n@@media\nhead\n{session}"
                f"      ownerPid=9\n      package={core.VLC}\n      active=false\n"
                "      state=PlaybackState {state=STOPPED(1), position=0, speed=1.0, updated=1\n")


@pytest.fixture
def config(tmp_path):
    made = core.Config(tmp_path / "config.json")
    made.set("imported", True)  # Don't look at the settings of an older version.
    return made


@pytest.fixture
def tv(config):
    return PretendTv(config=config)


@pytest.fixture
def library(tmp_path):
    """A folder with videos, a subtitle, and files that must never be shared."""
    root = tmp_path / "library"
    (root / "Season 1").mkdir(parents=True)
    (root / ".hidden").mkdir()
    (root / "big.mkv").write_bytes(os.urandom(3_000_000))
    for name in ("it's 100% #1 & fun?.mp4", "Season 1/Show S01E02.mp4", "Season 1/Show S01E10.mp4", "فيلم.mp4"):
        (root / name).write_bytes(name.encode() * 500)
    (root / "Season 1/Show.S01E02.1080p.ar.srt").write_text("subtitle", encoding="utf-8")
    (root / ".hidden/h.mp4").write_text("private")
    (root / ".env").write_text("private")
    (root / "passwords.txt").write_text("private")
    (tmp_path / "outside.mp4").write_text("private")
    (root / "link.mp4").symlink_to(tmp_path / "outside.mp4")
    return root
