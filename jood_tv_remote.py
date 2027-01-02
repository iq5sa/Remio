#!/usr/bin/env python3
"""Jood TV Remote: the desktop app. All TV commands live in jood_tv_core.py.

Needs PySide6 and adb. Mirroring needs scrcpy.
"""

import re
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QRunnable, QSettings, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QDialog,
    QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QScrollArea,
    QSizePolicy, QSlider, QStackedWidget, QStyle, QToolTip, QVBoxLayout, QWidget
)

import jood_tv_core as core
import jood_tv_look as look
from jood_tv_core import Config, PlayQueue, Tv, TvError, clock
from jood_tv_look import (
    Button, Cell, Cells, Check, Choice, IconButton, Key, Line, Number, NumberPad, Pill, RemoteArea, Ring, Strip, Touchpad
)
from jood_tv_share import Share, find_subtitle

APP_ORG = "JoodTools"
APP_NAME = "JoodTVRemote"
POLL_MS = 4000
SUBTITLES = {".srt", ".ass", ".ssa", ".vtt", ".sub"}

ASSETS = Path(core.__file__).resolve().with_name("assets")


# ---------- Building blocks ----------
class TaskSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    """Runs one function away from the window, so the app never freezes."""

    def __init__(self, work):
        super().__init__()
        self.setAutoDelete(False)
        self.work = work
        self.signals = TaskSignals()

    def run(self):
        try:
            result = self.work()
        except (TvError, OSError) as exc:
            self.signals.failed.emit(str(exc))
        except Exception as exc:  # Show a bug in the window instead of failing silently.
            self.signals.failed.emit(f"Unexpected problem: {exc!r}")
        else:
            self.signals.done.emit(result)


class PlayerBox(Choice):
    """The "Play with" choice: VLC or Just Player."""

    def __init__(self, current, chosen):
        super().__init__()
        for key, name in core.PLAYERS.items():
            self.addItem(name, key)
        self.setCurrentIndex(self.findData(current))
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(6)  # May shrink in a narrow window, and grows when there is room.
        self.setMaximumWidth(140)
        self.setSizePolicy(QSizePolicy.MinimumExpanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.TabFocus)  # A click must not take the arrow keys from the remote.
        self.setAccessibleName("Play with")
        self.setToolTip("Just Player remembers where you stopped. VLC opens more formats and links.")
        self.activated.connect(lambda _: chosen(self.currentData()))

    def wheelEvent(self, event):
        event.ignore()  # Scrolling past must not switch players.


class SeekBar(QSlider):
    """Click or drag to a time. The jump happens once, when the mouse is released."""
    chosen = Signal(int)

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Position in the video")

    def value_at(self, event):
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), int(event.position().x()) - 9, max(1, self.width() - 18))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.setValue(self.value_at(event))

    def mouseMoveEvent(self, event):
        value = self.value_at(event)
        QToolTip.showText(event.globalPosition().toPoint(), clock(value), self)
        if self.isSliderDown():
            self.setValue(value)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isSliderDown():
            self.setSliderDown(False)
            self.chosen.emit(self.value())

    def wheelEvent(self, event):
        event.ignore()  # Scrolling over the bar must not skip the video.


def section(text):
    label = QLabel(text)
    label.setObjectName("section")
    return label


def panel(*items, horizontal=False):
    frame = QFrame()
    frame.setObjectName("panel")
    box = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    box.setContentsMargins(14, 12, 14, 12)
    box.setSpacing(9)
    add_all(box, items)
    return frame


def row(*items):
    box = QHBoxLayout()
    box.setSpacing(8)
    add_all(box, items)
    return box


def add_all(box, items):
    for item in items:
        if item is None:
            box.addStretch(1)
        elif isinstance(item, QWidget):
            box.addWidget(item, 1 if isinstance(item, (QLineEdit, QSlider)) else 0)
        else:
            box.addLayout(item)


def scrolling(*items, top=None):
    """A page that scrolls when the window is too small for it, below cells that stay in place."""
    inner = QWidget(objectName="page")
    box = QVBoxLayout(inner)
    box.setContentsMargins(12, 12, 12, 12)
    box.setSpacing(12)
    add_all(box, items)
    box.addStretch()
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(inner)
    page = QWidget(objectName="page")
    box = QVBoxLayout(page)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    if top:
        box.addWidget(top)
    box.addWidget(area, 1)
    return page


def listing(*items, cells):
    """A page with a list that fills it, above cells that act on the selected line."""
    page = QWidget(objectName="page")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    box = QVBoxLayout()
    box.setContentsMargins(12, 10, 12, 12)
    box.setSpacing(10)
    add_all(box, items)
    outer.addLayout(box, 1)
    outer.addWidget(Cells(cells, len(cells), below=False))
    return page


class SceneDialog(QDialog):
    """Create or edit a scene without touching any files."""

    def __init__(self, parent, scene, apps, app_name):
        super().__init__(parent)
        self.setWindowTitle("Scene")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        form.setSpacing(11)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)  # macOS keeps them narrow otherwise.
        self.name = QLineEdit(scene.get("name", ""))
        self.name.setPlaceholderText("Movie night")
        self.off = Check("Pause and turn the TV off")
        self.off.setChecked(bool(scene.get("off")))
        self.wake = Check("Turn the TV on first")
        self.wake.setChecked(bool(scene.get("wake")))
        self.app = Choice()
        self.app.addItem("Don't change", "")
        packages = set(apps) | ({scene["app"]} if scene.get("app") else set())
        for package in sorted(packages, key=lambda p: app_name(p).lower()):
            self.app.addItem(app_name(package), package)
        self.app.setCurrentIndex(max(0, self.app.findData(scene.get("app", ""))))
        self.link = QLineEdit(scene.get("link", ""))
        self.link.setPlaceholderText("Optional, opens instead of the app")
        self.volume = Number()
        self.volume.setRange(-1, 100)
        self.volume.setSpecialValueText("Don't change")
        self.volume.setValue(-1 if scene.get("volume") is None else scene["volume"])
        self.sleep = Number()
        self.sleep.setRange(0, 600)
        self.sleep.setSingleStep(15)
        self.sleep.setSuffix(" min")
        self.sleep.setSpecialValueText("No timer")
        self.sleep.setValue(int(scene.get("sleep") or 0))
        form.addRow("Name", self.name)
        form.addRow("", self.off)
        form.addRow("", self.wake)
        for label, field in (("App", self.app), ("Link", self.link),
                             ("Volume", self.volume), ("Sleep timer", self.sleep)):
            form.addRow(label, field)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        save = buttons.button(QDialogButtonBox.Save)
        save.setProperty("kind", "primary")
        save.style().unpolish(save)
        save.style().polish(save)
        self.name.textChanged.connect(lambda text: save.setEnabled(bool(text.strip())))
        save.setEnabled(bool(self.name.text().strip()))
        self.off.toggled.connect(self._toggle)
        self._toggle(self.off.isChecked())

    def _toggle(self, off):
        for field in (self.wake, self.app, self.link, self.volume, self.sleep):
            field.setEnabled(not off)

    def scene(self):
        result = {"name": self.name.text().strip()}
        if self.off.isChecked():
            return dict(result, off=True)
        if self.wake.isChecked():
            result["wake"] = True
        if self.app.currentData():
            result["app"] = self.app.currentData()
        if self.link.text().strip():
            result["link"] = self.link.text().strip()
        if self.volume.value() >= 0:
            result["volume"] = self.volume.value()
        if self.sleep.value():
            result["sleep"] = self.sleep.value()
        return result


# ---------- Main window ----------
class MainWindow(QMainWindow):
    queue_note = Signal(object, str, bool)  # From the thread that plays a folder in Just Player

    def __init__(self, config=None, autostart=True):
        super().__init__()
        self.config = config or Config()
        self.tv = None
        self.state = None          # Last status read from the TV
        self.state_time = 0
        self.apps = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.tasks = set()
        self.polling = self.connecting = False
        self.next_try = 0
        self.volume_hold = 0       # Ignore polled volume until then, so the slider doesn't jump
        self.last_repeat = 0
        self.length = 0            # Seconds, 0 while unknown
        self.length_of = None      # Which video that length belongs to
        self.length_tries = 0
        self.seek_target = None    # Where the user wants to go, until the TV got there
        self.seek_hold = 0
        self.seeking = False
        self.share = None          # The folder being shared, if any
        self.hidden = {}           # Apps hidden on the TV
        self.queue = None          # Plays the shared folder in Just Player, one by one
        self.queue_note.connect(self.show_queue)
        self.player_boxes = []
        self.import_old_settings()

        self.setWindowTitle("Jood TV Remote")
        screen = QApplication.primaryScreen()
        self.resize(420, min(780, screen.availableGeometry().height() - 40) if screen else 780)
        self.setMinimumSize(390, 640)  # Fits a laptop screen that is 720 pixels high.
        self.setAcceptDrops(True)
        self.set_look(self.config.data.get("look"), save=False)
        self.build()
        self.show_offline("Looking for your TV…")
        QApplication.instance().installEventFilter(self)

        self.volume_timer = QTimer(self, singleShot=True, interval=180)
        self.volume_timer.timeout.connect(self.push_volume)
        self.seek_timer = QTimer(self, singleShot=True, interval=350)
        self.seek_timer.timeout.connect(self.send_seek)
        self.poll_timer = QTimer(self, interval=POLL_MS)
        self.poll_timer.timeout.connect(self.poll)
        self.tick_timer = QTimer(self, interval=1000)
        self.tick_timer.timeout.connect(self.show_times)
        if autostart:
            self.poll_timer.start()
            self.tick_timer.start()
            QTimer.singleShot(0, self.auto_connect)

    def import_old_settings(self):
        """Bring over TVs saved by the previous version, once."""
        if self.config.data.get("imported"):
            return
        self.config.set("imported", True)
        if self.config["devices"]:
            return
        saved = QSettings(APP_ORG, APP_NAME).value("devices", []) or []
        devices = [{"name": d.get("name") or d["address"], "address": d["address"]}
                   for d in saved if isinstance(d, dict) and d.get("address")]
        if devices:
            self.config.set("devices", devices)

    # ----- Background work -----
    def work(self, job, done=None, failed=None):
        task = Task(job)
        self.tasks.add(task)

        def finish(callback, value):
            self.tasks.discard(task)
            if callback:
                callback(value)
        task.signals.done.connect(lambda value: finish(done, value), Qt.QueuedConnection)
        task.signals.failed.connect(lambda text: finish(failed or self.error, text), Qt.QueuedConnection)
        self.pool.start(task)

    def act(self, job, message="", busy="", done=None):
        """Do something on the TV: job(tv) runs in the background."""
        tv = self.tv
        if not tv:
            self.error("No TV is connected yet.")
            self.auto_connect()
            return
        if busy:
            self.say(busy)

        def finished(value):
            if message:
                self.say(message)
            if done:
                done(value)
            QTimer.singleShot(700, self.poll)
        self.work(lambda: job(tv), finished)

    def key(self, name, times=1):
        # Writing to the open key shell is instant, so this can run right here, in order.
        if not self.tv:
            self.error("No TV is connected yet.")
            self.auto_connect()
            return
        try:
            self.tv.key(name, times)
        except (TvError, OSError) as exc:
            self.error(str(exc))
            return
        if name in ("play", "next", "previous", "home", "wake", "sleep", "mute", "volup", "voldown"):
            QTimer.singleShot(900, self.poll)

    def say(self, text, error=False):
        """Show a short message over the window for a few seconds."""
        self.feedback.setText(text)
        self.feedback.setProperty("error", error)
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setVisible(bool(text))
        self.place_feedback()
        self.feedback_timer.start(9000 if error else 3500)

    def place_feedback(self):
        room = self.width() - 48
        self.feedback.setFixedWidth(min(room, self.feedback.fontMetrics().horizontalAdvance(self.feedback.text()) + 42))
        self.feedback.setFixedHeight(self.feedback.heightForWidth(self.feedback.width()))
        self.feedback.move((self.width() - self.feedback.width()) // 2,
                           self.now_playing.y() - self.feedback.height() - 10)
        self.feedback.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_heading()
        self.favorites_box.setVisible(self.height() >= 715)  # In a low window the keys need the room.
        if self.feedback.isVisible():
            QTimer.singleShot(0, self.place_feedback)  # Once the layout has settled

    def error(self, text):
        self.say(text, error=True)

    # ----- Layout -----
    def build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)

        self.back_button = IconButton("left", self.go_back, "Choose a TV", 38)
        self.device_button = Button("", self.press_heading, "offline", "TV connection")
        self.device_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.more_button = IconButton("dots", self.open_menu, "Apps, sharing and more", 38)
        header = QHBoxLayout()
        header.setContentsMargins(8, 6, 8, 6)
        header.setSpacing(4)
        header.addWidget(self.back_button)
        header.addWidget(self.device_button, 1)
        header.addWidget(self.more_button)
        page.addLayout(header)

        self.pages = QStackedWidget()
        self.page_names = []
        for name, builder in (("remote", self.build_remote), ("extra", self.build_extra),
                              ("apps", self.build_apps), ("send", self.build_send),
                              ("share", self.build_share), ("scenes", self.build_scenes),
                              ("device", self.build_device)):
            self.page_names.append(name)
            self.pages.addWidget(builder())
        page.addWidget(self.pages, 1)
        self.now_playing = self.build_now_playing()
        page.addWidget(self.now_playing)

        self.feedback = QLabel("", root, objectName="toast")
        self.feedback.setWordWrap(True)
        self.feedback.setAlignment(Qt.AlignCenter)
        self.feedback.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.feedback.hide()
        self.feedback_timer = QTimer(self, singleShot=True)
        self.feedback_timer.timeout.connect(self.feedback.hide)

    TITLES = {"extra": "Extra buttons", "apps": "Apps", "send": "Type & send", "share": "Share a folder",
              "scenes": "Scenes", "device": "TV details"}

    def page(self):
        return self.page_names[self.pages.currentIndex()]

    def go_to(self, name, field=None):
        if QApplication.focusWidget():
            QApplication.focusWidget().clearFocus()  # Text boxes of the page we leave must not keep the keyboard.
        self.pages.setCurrentIndex(self.page_names.index(name))
        self.back_button.setToolTip("Choose a TV" if name == "remote" else "Back to the remote")
        self.back_button.setAccessibleName(self.back_button.toolTip())
        self.show_heading()
        if field:
            field.setFocus()
            field.selectAll()

    def go_back(self):
        if self.page() == "remote":
            self.open_connection()
        else:
            self.go_to("remote")

    def press_heading(self):
        if self.page() == "remote":
            self.open_connection()

    def show_heading(self):
        """The TV's name on the remote, the page's name elsewhere."""
        name = self.page()
        if name != "remote":
            text, kind = self.TITLES[name], "heading"
        elif self.tv:
            text, kind = self.device_name(self.tv.serial), "online"
        else:
            text, kind = "Connecting…" if self.connecting else "Not connected", "offline"
        self.device_button.set_kind(kind)
        room = max(60, self.width() - 112)
        self.device_button.setText(self.device_button.fontMetrics().elidedText(
            text, Qt.ElideRight, room).replace("&", "&&"))

    def open_menu(self):
        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WA_TranslucentBackground)
        for name, symbol in (("apps", "apps"), ("send", "keyboard"), ("share", "folder"),
                             ("scenes", "scenes"), ("device", "info")):
            menu.addAction(look.icon(symbol), self.TITLES[name].replace("&", "&&"), lambda n=name: self.go_to(n))
        menu.addSeparator()
        menu.addAction(look.icon("screen"), "Choose a TV…", self.open_connection)
        dark = self.config.data.get("look") == "dark"
        menu.addAction(look.icon("sun" if dark else "moon"), "Light look" if dark else "Dark look",
                       lambda: self.set_look("light" if dark else "dark"))
        corner = self.more_button.mapToGlobal(self.more_button.rect().bottomRight())
        menu.popup(QPoint(corner.x() - menu.sizeHint().width(), corner.y() + 2))
        return menu

    def set_look(self, name, save=True):
        self.setStyleSheet(look.use(name))
        hints = QApplication.styleHints()
        if hasattr(hints, "setColorScheme"):  # The title bar and the system's dialogs follow, from Qt 6.8 on.
            hints.setColorScheme(Qt.ColorScheme.Dark if name == "dark" else Qt.ColorScheme.Light)
        if save:
            self.config.set("look", name)
            self.show_apps()

    def build_now_playing(self):
        self.now_title = Line("Nothing playing", objectName="nowTitle")
        self.now_detail = Line("", objectName="muted")
        self.play_button = IconButton("play", lambda: self.media("play-pause"), "Play / pause (Space)", 44, True)
        frame = QFrame(objectName="bar")
        box = QVBoxLayout(frame)
        box.setContentsMargins(14, 9, 14, 9)
        box.setSpacing(5)
        controls = QHBoxLayout()  # From one edge of the window to the other
        controls.setSpacing(0)
        for button in (IconButton("previous", lambda: self.media("previous"), "Previous", 40),
                       IconButton("rewind", lambda: self.media("rewind"), "Back a few seconds", 40),
                       self.play_button,
                       IconButton("forward", lambda: self.media("fast-forward"), "Forward a few seconds", 40),
                       IconButton("next", lambda: self.media("next"), "Next", 40)):
            if controls.count():
                controls.addStretch(1)
            controls.addWidget(button)
        box.addLayout(controls)

        self.seek_bar = SeekBar()
        self.seek_bar.valueChanged.connect(self.preview_seek)
        self.seek_bar.chosen.connect(self.request_seek)
        self.position_button = Button("–:––", self.ask_seek, "time", "Go to an exact time")
        self.length_label = QLabel("–:––", objectName="muted")
        self.seek_buttons = [
            Button("−30s", lambda: self.jump(-30), "small", "Back 30 seconds (Shift+Left)"),
            Button("+30s", lambda: self.jump(30), "small", "Forward 30 seconds (Shift+Right)")]
        self.seek_row = QWidget()
        seek = row(self.seek_buttons[0], self.position_button, self.seek_bar, self.length_label, self.seek_buttons[1])
        seek.setContentsMargins(0, 0, 0, 0)
        seek.setSpacing(5)
        self.seek_row.setLayout(seek)
        box.addWidget(self.seek_row)
        words = QVBoxLayout()
        words.setSpacing(1)
        words.addWidget(self.now_title)
        words.addWidget(self.now_detail)
        box.addLayout(words)
        self.show_seek(None)
        return frame

    def build_remote(self):
        self.power_button = Cell("power", "Power", self.toggle_power, "Turn the TV on or off", ink="power")
        self.numbers_button = Cell("numbers", "Numbers", lambda: self.show_pad("numbers"),
                                   "Number buttons, for channels")
        self.numbers_button.setCheckable(True)
        top = Cells([
            self.power_button,
            Cell("source", "Input source", lambda: self.key("source"), "Input source: HDMI, TV, AV"),
            Cell("apps", "Apps", lambda: self.go_to("apps"), "Open, close and hide apps"),
            Cell("menu", "Menu", lambda: self.key("menu")),
            self.numbers_button,
            Cell("back", "Back", lambda: self.key("back"), "Back (Esc)")], 3)

        self.ring = Ring(self.key)
        self.touchpad = Touchpad(self.key)
        self.numbers = NumberPad(lambda digit: self.key("num" + digit))
        self.channel_pill = Pill("Channel", ("up", lambda: self.key("chup"), "Channel up"),
                                 ("down", lambda: self.key("chdown"), "Channel down"))
        self.volume_pill = Pill("Volume", ("plus", lambda: self.key("volup"), "Volume up (+)"),
                                ("minus", lambda: self.key("voldown"), "Volume down (−)"),
                                on_wheel=lambda step: self.key("volup" if step > 0 else "voldown"))
        self.mute_button = Key("mute", "Mute", lambda: self.key("mute"), "Mute (M)")
        self.mute_button.setCheckable(True)
        # The places come from the drawing in RemoteArea.SIZE.
        area = RemoteArea()
        area.add(self.channel_pill, 36, 27, 97, 238)
        area.add(self.volume_pill, 373, 27, 97, 238)
        area.add(Key("home", "Home", lambda: self.key("home"), "Home (H)"), 183, 27, 140, 108)
        area.add(Key("dots", "Extra buttons", lambda: self.go_to("extra")), 14, 498, 140, 108)
        area.add(self.mute_button, 351, 498, 140, 108)
        area.add(self.ring, 107, 262, 292, 292)
        area.add(self.touchpad, 133, 268, 240, 280)
        area.add(self.numbers, 115, 262, 276, 292)
        self.numbers.lower()  # Only its keys matter, not the space around them.

        self.favorites_box = Strip()
        page = QWidget(objectName="page")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 8)
        box.setSpacing(6)
        box.addWidget(top)
        box.addWidget(area, 1)
        strip = QHBoxLayout()
        strip.setContentsMargins(12, 0, 12, 0)
        strip.addWidget(self.favorites_box)
        box.addLayout(strip)
        self.show_favorites()
        return page

    def build_extra(self):
        self.touch_toggle = Cell("touchpad", "Touchpad", lambda: self.show_pad("touch"),
                                 "Switch between buttons and touchpad")
        self.touch_toggle.setCheckable(True)
        self.pad = "touch" if self.config.data.get("touchpad") else "ring"
        self.show_pads()
        cells = Cells([
            Cell("keyboard", "Type…", lambda: self.go_to("send", self.type_input), "Type on the TV (T)"),
            Cell("assistant", "Assistant", lambda: self.key("assistant")),
            Cell("subtitles", "Subtitles", lambda: self.key("subtitles")),
            self.touch_toggle,
            Cell("screen", "Mirror TV", self.mirror, "Show the TV's screen on this computer"),
            Cell("settings", "TV settings", self.open_settings)], 3)

        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFocusPolicy(Qt.NoFocus)
        self.volume.setAccessibleName("Volume")
        self.volume.valueChanged.connect(self.volume_changed)
        self.volume_label = QLabel("–")
        self.volume_label.setMinimumWidth(26)
        self.volume_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.timer_label = QLabel("Sleep timer: off", objectName="section")
        self.timer_cancel = Button("Cancel", self.cancel_timer, "small")
        self.timer_cancel.setEnabled(False)
        minutes = row(*[Button(f"{m} min", lambda m=m: self.start_timer(m), "small") for m in (15, 30, 60, 90)], None)
        hint = QLabel("<b>Keyboard</b><br>Arrows, Enter = OK, Esc = back, H = home<br>Space = play or pause, "
                      "Shift + left or right = 30 seconds<br>+ and − = volume, M = mute, 0 to 9 = numbers, T = type",
                      objectName="muted")
        hint.setWordWrap(True)
        return scrolling(panel(section("Volume"), row(self.volume, self.volume_label)),
                         panel(row(self.timer_label, None, Button("Other…", self.ask_timer, "small"), self.timer_cancel), minutes), hint, top=cells)

    def build_apps(self):
        self.app_search = QLineEdit(placeholderText="Search apps…", clearButtonEnabled=True)
        self.app_search.textChanged.connect(self.filter_apps)
        self.app_search.returnPressed.connect(self.open_app)
        self.app_list = QListWidget()
        self.app_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.app_list.itemActivated.connect(lambda item: self.open_app())
        self.app_list.itemDoubleClicked.connect(lambda item: self.open_app())
        self.app_list.currentItemChanged.connect(lambda *_: self.show_hide_button())
        self.hide_button = Cell("eye-off", "Hide", self.toggle_hidden, height=60)
        self.show_hide_button()
        return listing(
            row(self.app_search, IconButton("refresh", self.load_apps, "Look for new apps")), self.app_list,
            cells=[Cell("open", "Open", self.open_app, "Open on the TV", 60),
                   Cell("close", "Close", self.close_app, "Close this app on the TV", 60),
                   self.hide_button,
                   Cell("star", "Favorite", self.toggle_favorite, "Show below the remote", 60),
                   Cell("pencil", "Rename", self.rename_app, "Give it another name in this app", 60)])

    def build_send(self):
        self.type_input = QLineEdit(placeholderText="Text for the box selected on the TV…")
        self.type_input.returnPressed.connect(lambda: self.type_text(True))
        self.search_input = QLineEdit(placeholderText="Any language…")
        self.search_input.returnPressed.connect(self.youtube_search)
        self.link_input = QLineEdit(placeholderText="https://…", clearButtonEnabled=True)
        self.link_input.returnPressed.connect(self.open_link)
        self.subtitle_input = QLineEdit(placeholderText="Subtitle file (optional, needs VLC)",
                                        clearButtonEnabled=True)
        drop = QLabel("Drop files anywhere on this window. Videos go to Movies, songs to Music, photos to "
                      "Pictures, and an APK is installed after you confirm.", objectName="muted")
        drop.setWordWrap(True)
        return scrolling(
            panel(section("Type on the TV"),
                  row(self.type_input, IconButton("erase", lambda: self.key("delete"),
                                                  "Delete one character on the TV", repeat=True)),
                  row(None, Button("Type", lambda: self.type_text(False)),
                      Button("Type + Enter", lambda: self.type_text(True), "primary"))),
            panel(section("Search YouTube"),
                  row(self.search_input, Button("Search", self.youtube_search, "primary"))),
            panel(section("Open a link"),
                  row(self.link_input, Button("Paste", self.paste_link)),
                  row(self.subtitle_input, Button("Browse…", self.choose_subtitle)),
                  row(QLabel("Play with", objectName="muted"), self.player_box(), None,
                      Button("Open", self.open_link, tip="Open in the TV's default app"),
                      Button("Play", self.play_link, "primary", "Play in the chosen player"))),
            panel(section("Send files"), drop, row(None, Button("Choose files…", self.choose_files))))

    def build_share(self):
        self.share_folder = QLineEdit(str(self.config.data.get("share_folder") or ""),
                                      placeholderText="Folder with videos or music…")
        self.share_folder.returnPressed.connect(self.start_share)
        self.share_button = Button("Start sharing", self.toggle_share, "primary")
        self.share_status = QLabel("Play videos from this computer on the TV without copying them. "
                                   "The links also work on phones and computers on your network.",
                                   objectName="muted")
        self.share_status.setWordWrap(True)
        self.share_search = QLineEdit(placeholderText="Search files…", clearButtonEnabled=True)
        self.share_search.textChanged.connect(self.filter_shared)
        self.share_list = QListWidget()
        self.share_list.itemActivated.connect(lambda item: self.play_shared())
        self.share_list.itemDoubleClicked.connect(lambda item: self.play_shared())
        self.share_controls = [
            Cell("play", "Play", self.play_shared, "Play the selected file in the chosen player", 60),
            Cell("list", "Play all", self.play_all_shared, "Play the whole folder in order, in the chosen player", 60),
            Cell("copy", "Copy link", self.copy_shared, "Copy the link to the selected file", 60),
            Cell("link", "Folder link", self.copy_folder_link,
                 "Copy the link to a page with every file, for phones and computers on your network", 60),
            Cell("refresh", "Refresh", self.list_shared, "Look for new files", 60)]
        for button in self.share_controls:
            button.setEnabled(False)
        return listing(
            panel(row(self.share_folder, IconButton("folder", self.choose_share, "Choose a folder")),
                  self.share_status, row(None, self.share_button)),
            row(self.share_search, QLabel("Play with", objectName="muted"), self.player_box()),
            self.share_list, cells=self.share_controls)

    def build_scenes(self):
        self.scene_list = QVBoxLayout()
        self.scene_list.setSpacing(10)
        intro = QLabel("A scene does several things in one press. You can also run one from the "
                       "terminal, for example: joodtv scene movie", objectName="muted")
        intro.setWordWrap(True)
        self.show_scenes()
        return scrolling(intro, self.scene_list,
                         row(None, Button("Add scene…", lambda: self.edit_scene(None), "primary")))

    def build_device(self):
        self.info_labels = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        for index, name in enumerate(("Model", "Android", "Screen", "Storage", "Memory", "On for", "IP address")):
            value = QLabel("—")
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            value.setWordWrap(True)
            self.info_labels[name] = value
            grid.addWidget(QLabel(name, objectName="muted"), index, 0)
            grid.addWidget(value, index, 1)
        cells = Cells([
            Cell("camera", "Screenshot", self.screenshot, "Save a picture of the TV's screen"),
            Cell("screen", "Mirror TV", self.mirror, "Show the TV's screen on this computer"),
            Cell("memory", "Free memory", self.free_memory,
                 "Close idle background apps. What is on screen keeps running."),
            Cell("settings", "TV settings", self.open_settings),
            Cell("refresh", "Refresh", self.load_info, "Read the details again"),
            Cell("restart", "Restart TV", self.reboot, "Restart the TV, after you confirm")], 3)
        self.iphone_hint = QLabel(core.IPHONE_STEPS, objectName="muted")
        self.iphone_hint.setWordWrap(True)
        self.iphone_button = Button("Open AirPlay on the TV", self.mirror_iphone, "primary",
                                    "Get the TV ready to show an iPhone's screen")
        return scrolling(panel(section("Mirror an iPhone"), self.iphone_hint, row(None, self.iphone_button)),
                         panel(grid), top=cells)

    # ----- Connection -----
    def auto_connect(self):
        if self.connecting or time.time() < self.next_try:
            return
        self.connecting = True
        self.show_heading()

        def failed(text):
            self.connecting = False
            self.next_try = time.time() + 12
            self.show_offline(text)
        self.work(lambda: core.pick_device(self.config), self.connected, failed)

    def connect_to(self, address):
        self.connecting = True
        self.say(f"Connecting to {address}…")

        def failed(text):
            self.connecting = False
            self.error(text)
        self.work(lambda: core.connect(address), self.connected, failed)

    def connected(self, serial):
        self.connecting = False
        if self.tv and self.tv.serial != serial:
            old = self.tv
            self.work(old.close)
        if not self.tv or self.tv.serial != serial:
            if self.queue and self.queue.tv.serial != serial:
                self.stop_queue()  # After a short network drop it is the same TV, so it carries on.
            self.tv = Tv(serial, self.config)
            self.apps, self.hidden = {}, {}
        if self.config["last_device"] != serial:
            self.config.set("last_device", serial)
        self.show_heading()
        self.say("Connected")
        self.poll()
        self.load_apps()
        self.load_info()

    def show_offline(self, reason):
        self.tv = None
        self.state = None
        self.show_heading()
        self.now_title.setText("Not connected")
        self.now_detail.setText(reason)
        self.volume_pill.set_value("")
        self.show_seek(None)
        self.say(reason)

    def device_name(self, serial):
        return next((d["name"] for d in self.config["devices"] if d["address"] == serial), serial)

    def open_connection(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("TV connection")
        dialog.setMinimumWidth(460)
        choices = QListWidget()
        address = QLineEdit(placeholderText="192.168.1.50")
        note = QLabel("The TV needs wireless debugging turned on, in Developer options.", objectName="muted")
        note.setWordWrap(True)

        def fill(extra=()):
            choices.clear()
            saved = {d["address"]: d["name"] for d in self.config["devices"]}
            for item in list(saved) + [a for a in extra if a not in saved]:
                text = f"{saved[item]}   {item}" if saved.get(item, item) != item else item
                entry = QListWidgetItem(text + ("   · connected" if self.tv and self.tv.serial == item else ""))
                entry.setData(Qt.UserRole, item)
                choices.addItem(entry)

        def chosen():
            item = choices.currentItem()
            return address.text().strip() or (item.data(Qt.UserRole) if item else "")

        def go():
            if chosen():
                self.connect_to(chosen())
                dialog.accept()

        def find():
            note.setText("Searching this network…")

            def found(result):
                fill(result)
                note.setText(f"Found {len(result)} TV(s)." if result else
                             "No TV found. Check that it is on, on the same Wi-Fi, and that "
                             "wireless debugging is turned on.")
            self.work(core.find_tvs, found, note.setText)

        def save():
            target = core.with_port(chosen())
            if not target:
                note.setText("Choose a TV or type its address first.")
                return
            name, ok = QInputDialog.getText(dialog, "Name this TV", "Name:", text=self.device_name(target))
            if ok:
                others = [d for d in self.config["devices"] if d["address"] != target]
                self.config.set("devices", others + [{"name": name.strip() or target, "address": target}])
                fill()
                if self.tv and self.tv.serial == target:
                    self.show_heading()

        def forget():
            item = choices.currentItem()
            if item:
                self.config.set("devices", [d for d in self.config["devices"]
                                            if d["address"] != item.data(Qt.UserRole)])
                fill()
        fill()
        choices.itemDoubleClicked.connect(lambda item: (address.clear(), go()))
        address.returnPressed.connect(go)
        box = QVBoxLayout(dialog)
        box.setSpacing(10)
        add_all(box, (section("Saved and found TVs"), choices, section("Or type an address"), address, note,
                      row(Button("Find TVs", find), Button("Save name…", save), Button("Forget", forget),
                          None, Button("Connect", go, "primary"))))
        dialog.exec()

    # ----- Status -----
    def poll(self):
        if self.isMinimized() or not self.isVisible():
            return
        if not self.tv:
            self.auto_connect()
            return
        if self.polling:
            return
        self.polling = True
        tv = self.tv

        def got(state):
            self.polling = False
            if tv is self.tv:
                self.show_state(state)

        def lost(text):
            self.polling = False
            if tv is self.tv:
                self.show_offline("Lost the TV, reconnecting… " + text)
                self.next_try = 0
                self.auto_connect()
        self.work(tv.status, got, lost)

    def show_state(self, state):
        self.state, self.state_time = state, time.time()
        media = state["media"]
        if media and self.seek_target is not None and time.time() < self.seek_hold:
            media["position"] = self.seek_target  # The TV is still on its way there.
        elif not self.seeking and not self.seek_timer.isActive():
            self.seek_target = None
        self.find_length(media)
        if time.time() > self.volume_hold and state["volume"] is not None and not self.volume.isSliderDown():
            self.volume.blockSignals(True)
            self.volume.setRange(0, state["volume_max"])
            self.volume.setValue(state["volume"])
            self.volume.blockSignals(False)
            self.volume_label.setText(str(state["volume"]))
            self.volume_pill.set_value(str(state["volume"]))
        self.mute_button.setChecked(bool(state["muted"]))
        self.mute_button.setText("Muted" if state["muted"] else "Mute")
        self.show_times()

    def show_times(self):
        """Update the elapsed time and countdown every second between polls."""
        if not self.state:
            return
        passed = time.time() - self.state_time
        media, app = self.state["media"], self.state["app"]
        name = self.config.app_name(app) if app else self.state["window"]
        if not self.state["awake"]:
            self.now_title.setText("The TV is asleep")
            self.now_detail.setText("Press Power to wake it")
        elif media:
            playing = media["state"] == "PLAYING"
            source = self.config.app_name(media["package"])
            self.now_title.setText(media["title"] or source)
            words = [media["subtitle"], source if media["title"] else "",
                     {"PLAYING": "Playing", "PAUSED": "Paused"}.get(media["state"], "Loading"),
                     clock(media["position"] + (passed if playing else 0))]
            self.now_detail.setText(" · ".join(w for w in words if w))
        else:
            self.now_title.setText(name or "TV is on")
            self.now_detail.setText("Nothing playing")
        self.show_seek(media, passed)
        self.play_button.set_icon("pause" if media and media["state"] == "PLAYING" else "play")
        left = self.state["timer"]
        running = left is not None and left - passed > 0
        self.timer_label.setText(f"TV turns off in {clock(left - passed)}" if running else "Sleep timer: off")
        self.timer_cancel.setEnabled(running)

    # ----- Seeking -----
    def find_length(self, media):
        """Ask for the video's length once per video; players need a moment to know it."""
        video = (media["package"], media["id"]) if media else None
        if video != self.length_of:
            self.length_of, self.length, self.length_tries = video, 0, 0
        if not video or self.length or self.length_tries >= 5:
            return
        self.length_tries += 1
        tv = self.tv

        def got(found):
            if self.length_of == video and found and found["package"] == video[0]:
                self.length = int(found["duration"]) if found["can_seek"] else 0
                if not found["can_seek"]:
                    self.length_tries = 5
                self.show_times()
        self.work(tv.progress, got, lambda text: None)  # Without a length, the bar just stays off.

    def show_seek(self, media, passed=0):
        ready = bool(media and self.length)
        self.seek_row.setVisible(ready)
        self.seek_bar.setEnabled(ready)
        self.position_button.setEnabled(ready)
        for button in self.seek_buttons:
            button.setEnabled(ready)
        self.length_label.setText(clock(self.length) if ready else "–:––")
        if self.seek_bar.isSliderDown():
            return
        position = self.position(media, passed) if media else 0
        self.seek_bar.blockSignals(True)
        self.seek_bar.setRange(0, self.length if ready else 1)
        self.seek_bar.setValue(position if ready else 0)
        self.seek_bar.blockSignals(False)
        self.position_button.setText(clock(position) if media else "–:––")

    def position(self, media, passed):
        now = int(media["position"] + (passed if media["state"] == "PLAYING" else 0))
        return min(now, self.length) if self.length else now

    def preview_seek(self, value):
        self.position_button.setText(clock(value))

    def request_seek(self, seconds):
        """Show the new time at once, then tell the TV; quick presses become one jump."""
        media = self.state and self.state["media"]
        if not media or not self.length:
            return
        self.seek_target = max(0, min(int(seconds), self.length))
        self.seek_hold = time.time() + 4
        media["position"], self.state_time = self.seek_target, time.time()
        self.show_times()
        self.seek_timer.start()

    def jump(self, seconds):
        media = self.state and self.state["media"]
        if media:
            self.request_seek(self.position(media, time.time() - self.state_time) + seconds)

    def send_seek(self):
        if self.seeking or self.seek_target is None or not self.tv:
            return  # A newer target is sent as soon as the current one is done.
        self.seeking, target, tv = True, self.seek_target, self.tv

        def finished(_=None):
            self.seeking = False
            self.seek_hold = time.time() + 1.5
            if self.seek_target not in (None, target):
                self.send_seek()
            else:
                self.say(f"Moved to {clock(target)}")
                QTimer.singleShot(1700, self.poll)

        def failed(text):
            self.seeking, self.seek_target, self.seek_hold = False, None, 0
            self.error(text)
            self.poll()
        self.work(lambda: tv.seek_to(target), finished, failed)

    def ask_seek(self):
        text, ok = QInputDialog.getText(self, "Go to a time", "Time (12:30, 1:05:00, +30, -30 or 50%):",
                                        text=self.position_button.text())
        if not ok:
            return
        try:
            kind, amount = core.parse_time(text)
        except TvError as exc:
            self.error(str(exc))
            return
        if kind == "jump":
            self.jump(amount)
        else:
            self.request_seek(self.length * amount / 100 if kind == "percent" else amount)

    # ----- Remote actions -----
    def media(self, action):
        if self.queue and action in ("next", "previous"):
            if not self.queue.skip(1 if action == "next" else -1):
                self.say("This is the last file" if action == "next" else "This is the first file")
            return
        self.act(lambda tv: tv.media(action))

    def toggle_power(self):
        asleep = bool(self.state and not self.state["awake"])
        self.key("wake" if asleep else "sleep")
        self.say("Waking the TV" if asleep else "Turning the TV off")

    def show_pad(self, name):
        """Put the touchpad or the numbers in the place of the ring. The same button brings the ring back."""
        self.pad = "ring" if self.pad == name else name
        self.show_pads()
        if name == "touch":
            self.config.set("touchpad", self.pad == "touch")
            self.go_to("remote")

    def show_pads(self):
        for name, widget in (("ring", self.ring), ("touch", self.touchpad), ("numbers", self.numbers)):
            widget.setVisible(name == self.pad)
        self.touch_toggle.setChecked(self.pad == "touch")
        self.numbers_button.setChecked(self.pad == "numbers")

    def volume_changed(self, value):
        self.volume_label.setText(str(value))
        self.volume_pill.set_value(str(value))
        self.volume_hold = time.time() + 2.5
        self.volume_timer.start()

    def push_volume(self):
        value = self.volume.value()
        self.act(lambda tv: tv.set_volume(value))

    def start_timer(self, minutes):
        self.act(lambda tv: tv.sleep_in(minutes), f"The TV will turn off in {minutes} minutes")

    def ask_timer(self):
        minutes, ok = QInputDialog.getInt(self, "Sleep timer", "Turn the TV off after (minutes):", 45, 1, 600)
        if ok:
            self.start_timer(minutes)

    def cancel_timer(self):
        self.act(lambda tv: tv.cancel_timer(), "Sleep timer cancelled")

    def mirror(self):
        self.act(lambda tv: tv.mirror(), "Opening the TV in a window…")

    def mirror_iphone(self):
        def opened(package):
            self.iphone_hint.setText(core.IPHONE_STEPS if package else core.IPHONE_STORE)
            self.say("The TV is ready for the iPhone" if package else "Look at the Play Store on the TV")
        self.act(lambda tv: tv.open_receiver(), busy="Opening AirPlay on the TV…", done=opened)

    def open_settings(self):
        self.act(lambda tv: tv._start("am start -a android.settings.SETTINGS"), "Opened the TV's settings")

    # ----- Apps -----
    def load_apps(self):
        def got(found):
            self.apps, self.hidden = found
            self.show_apps()
            self.show_favorites()
        self.act(lambda tv: (tv.apps(), tv.apps(hidden=True)), done=got)

    def favorites(self):
        saved = self.config["favorites"]
        if saved is None:  # Until you choose, suggest the well-known apps this TV has.
            saved = [p for p in (core.YOUTUBE, "com.netflix.ninja", core.VLC, "net.mbc.shahidTV",
                                 "com.google.android.youtube.tvmusic", "com.realtek.tv") if p in self.apps]
        return saved

    def show_favorites(self):
        buttons = []
        for package in [p for p in self.favorites() if p in self.apps]:
            name = self.config.app_name(package)
            buttons.append(Button(name.replace("&", "&&"), lambda p=package: self.launch(p), "small", f"Open {name}"))
        self.favorites_box.fill(buttons)

    def show_apps(self):
        selected = self.selected_app()
        self.app_list.clear()
        favorites = self.favorites()
        for package in sorted(self.apps, key=lambda p: (p not in favorites, self.config.app_name(p).lower())):
            item = QListWidgetItem(("★  " if package in favorites else "") + self.config.app_name(package))
            item.setData(Qt.UserRole, package)
            item.setToolTip(package)
            self.app_list.addItem(item)
            if package == selected:
                self.app_list.setCurrentItem(item)
        for package in sorted(self.hidden, key=lambda p: self.config.app_name(p).lower()):
            item = QListWidgetItem(self.config.app_name(package) + "   · hidden")
            item.setData(Qt.UserRole, package)
            item.setToolTip(package)
            item.setForeground(look.color("muted"))
            self.app_list.addItem(item)
            if package == selected:
                self.app_list.setCurrentItem(item)
        self.filter_apps(self.app_search.text())
        self.show_hide_button()

    def show_hide_button(self):
        hidden = self.selected_app() in self.hidden
        self.hide_button.setText("Show" if hidden else "Hide")
        self.hide_button.set_icon("eye" if hidden else "eye-off")
        self.hide_button.setToolTip("Bring this app back" if hidden else
                                    "Remove this app from the TV's home screen. It keeps its data and sign-in.")

    def toggle_hidden(self):
        def toggle(package):
            name = self.config.app_name(package)
            if package in self.hidden:
                self.act(lambda tv: tv.show_app(package), f"{name} is shown again", done=lambda _: self.load_apps())
            else:
                self.act(lambda tv: tv.hide_app(package), f"{name} is hidden", done=lambda _: self.load_apps())
        self.with_app(toggle)

    def filter_apps(self, text):
        query, first = text.lower().strip(), None
        for index in range(self.app_list.count()):
            item = self.app_list.item(index)
            hidden = query not in item.text().lower() and query not in item.data(Qt.UserRole).lower()
            item.setHidden(hidden)
            if not hidden and first is None:
                first = item
        current = self.app_list.currentItem()
        if query and (current is None or current.isHidden()):
            self.app_list.setCurrentItem(first)

    def selected_app(self):
        item = self.app_list.currentItem()
        return item.data(Qt.UserRole) if item and not item.isHidden() else ""

    def with_app(self, action):
        package = self.selected_app()
        if package:
            action(package)
        else:
            self.error("Choose an app first.")

    def launch(self, package):
        self.act(lambda tv: tv.launch(package), f"Opened {self.config.app_name(package)}")

    def open_app(self):
        self.with_app(self.launch)

    def close_app(self):
        self.with_app(lambda package: self.act(
            lambda tv: tv.close_app(package), f"Closed {self.config.app_name(package)}"))

    def toggle_favorite(self):
        def toggle(package):
            chosen = list(self.favorites())
            chosen.remove(package) if package in chosen else chosen.append(package)
            self.config.set("favorites", chosen)
            self.show_apps()
            self.show_favorites()
        self.with_app(toggle)

    def rename_app(self):
        def rename(package):
            name, ok = QInputDialog.getText(self, "Rename app", "Name:", text=self.config.app_name(package))
            if ok:
                names = dict(self.config["app_names"])
                names[package] = name.strip()
                self.config.set("app_names", {p: n for p, n in names.items() if n})
                self.show_apps()
                self.show_favorites()
        self.with_app(rename)

    # ----- Typing, links and files -----
    def type_text(self, enter):
        text = self.type_input.text()

        def job(tv):
            tv.type_text(text)
            if enter:
                tv.shell(f"input keyevent {core.KEYS['enter']}")
        self.act(job, "Typed on the TV", done=lambda _: self.type_input.selectAll())

    def youtube_search(self):
        words = self.search_input.text()
        self.act(lambda tv: tv.youtube_search(words), f"Searching YouTube for {words.strip()}")

    def paste_link(self):
        self.link_input.setText(QApplication.clipboard().text().strip())

    def open_link(self):
        self.stop_queue()
        link = self.link_input.text()
        self.act(lambda tv: tv.open_link(link), "Opened on the TV")

    def player_box(self):
        """A "Play with" option. Every copy of it shows the same choice."""
        box = PlayerBox(self.config.player, self.set_player)
        self.player_boxes.append(box)
        return box

    def set_player(self, player):
        self.config.set("player", player)
        for box in self.player_boxes:
            box.setCurrentIndex(box.findData(player))
        if player == "just" and self.apps and core.JUST not in self.apps:
            self.error("Just Player is hidden on this TV. Show it first, in the Apps tab." if core.JUST in self.hidden
                       else "Just Player is not installed on this TV.")
        else:
            self.say(f"Links and shared files now play in {core.PLAYERS[player]}")

    def play_link(self):
        link, subtitle = self.link_input.text().strip(), self.subtitle_input.text().strip()
        if not re.match(r"(https?|rtsp|rtmp)://", link):
            self.error("Enter a full link that starts with http:// or https://.")
            return
        self.stop_queue()
        name = core.PLAYERS[self.config.player]
        self.act(lambda tv: tv.play_link(link, subtitle), f"Playing in {name}", f"Opening {name}…")

    def choose_subtitle(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a subtitle", str(Path.home() / "Downloads"),
                                              "Subtitles (*.srt *.ass *.ssa *.vtt *.sub)")
        if path:
            self.subtitle_input.setText(path)

    def choose_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose files to send")
        self.send_files(paths)

    def send_files(self, paths):
        paths = [Path(p) for p in paths]
        packages = [p for p in paths if p.suffix.lower() == ".apk"]
        files = [p for p in paths if p not in packages]
        for apk in packages:
            answer = QMessageBox.question(self, "Install app", f"Install {apk.name} on the TV?\n\n"
                                          "Only install apps from a source you trust.",
                                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer == QMessageBox.Yes:
                self.act(lambda tv, a=apk: tv.install(a), f"Installed {apk.name}", f"Installing {apk.name}…",
                         done=lambda _: self.load_apps())
        if files:
            def job(tv):
                return [tv.send_file(p) for p in files]
            self.act(job, busy=f"Sending {len(files)} file(s)…",
                     done=lambda sent: self.say("Copied to " + ", ".join(sent)))

    # ----- Sharing a folder -----
    def choose_share(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder to share",
                                                  self.share_folder.text() or str(Path.home() / "Movies"))
        if folder:
            self.share_folder.setText(folder)
            self.start_share()

    def toggle_share(self):
        if self.share:
            self.stop_share()
        else:
            self.start_share()

    def start_share(self):
        folder = self.share_folder.text().strip()
        if not folder:
            self.choose_share()
            return
        self.stop_share()
        self.share_button.setEnabled(False)
        self.say("Starting to share…")

        def begin():
            share = Share(folder, self.config)
            files = share.files()
            if not files:
                raise TvError(f"No videos or music in {share.root}")
            return share.start(), files

        def started(result):
            self.share, files = result
            self.config.set("share_folder", str(self.share.root))
            self.share_button.setEnabled(True)
            self.share_button.setText("Stop sharing")
            self.share_button.set_kind("")
            self.share_status.setText(
                f"Sharing {self.share.root.name} at {self.share.base}. Anyone on your network who has a "
                "link can open it. Keep this app open while you watch.")
            for button in self.share_controls:
                button.setEnabled(True)
            self.show_shared(files)
            self.say(f"Sharing {len(files)} file(s)")

        def failed(text):
            self.share_button.setEnabled(True)
            self.error(text)
        self.work(begin, started, failed)

    def stop_share(self):
        if not self.share:
            return
        self.stop_queue()
        self.share.stop()
        self.share = None
        self.share_list.clear()
        self.share_button.setText("Start sharing")
        self.share_button.set_kind("primary")
        self.share_status.setText("Sharing is off. The links stopped working.")
        for button in self.share_controls:
            button.setEnabled(False)

    def list_shared(self):
        if self.share:
            self.work(self.share.files, self.show_shared)

    def show_shared(self, files):
        selected = self.selected_shared()
        self.share_list.clear()
        for name in files:
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, name)
            self.share_list.addItem(item)
            if name == selected:
                self.share_list.setCurrentItem(item)
        if files and not self.share_list.currentItem():
            self.share_list.setCurrentRow(0)
        self.filter_shared(self.share_search.text())

    def filter_shared(self, text):
        query, first = text.lower().strip(), None
        for index in range(self.share_list.count()):
            item = self.share_list.item(index)
            item.setHidden(query not in item.text().lower())
            if first is None and not item.isHidden():
                first = item
        current = self.share_list.currentItem()
        if current is None or current.isHidden():
            self.share_list.setCurrentItem(first)

    def selected_shared(self):
        item = self.share_list.currentItem()
        return item.data(Qt.UserRole) if item and not item.isHidden() else ""

    def play_shared(self):
        name = self.selected_shared()
        if not self.share or not name:
            self.error("Choose a file first.")
            return
        link, subtitle = self.share.link(name), find_subtitle(self.share.root / name)
        self.stop_queue()
        player = core.PLAYERS[self.config.player]
        self.act(lambda tv: tv.play_link(link, subtitle, Path(name).stem, shared=True),
                 f"Playing {Path(name).name} in {player}" + (f" with {Path(subtitle).name}" if subtitle else ""),
                 f"Opening {player}…")

    def play_all_shared(self):
        self.stop_queue()
        if self.config.player == "vlc" or not self.tv:
            link = self.share.playlist_link
            self.act(lambda tv: tv.play_in_vlc(link), "Playing the whole folder in VLC", "Opening VLC…")
            return
        files = [self.share_list.item(i).data(Qt.UserRole) for i in range(self.share_list.count())]
        try:
            queue = PlayQueue(self.tv, self.share, files,
                              lambda text, error: self.queue_note.emit(queue, text, error))
        except TvError as exc:
            self.error(str(exc))
            return
        self.queue = queue
        self.say("Opening Just Player…")
        queue.start()

    def show_queue(self, queue, text, error):
        if queue is not self.queue:
            return  # An older one that was already replaced.
        self.say(text, error)
        if not queue.active:
            self.queue = None
        self.poll()

    def stop_queue(self):
        if self.queue:
            self.queue.stop()
            self.queue = None

    def copy_shared(self):
        name = self.selected_shared()
        if name:
            QApplication.clipboard().setText(self.share.link(name))
            self.say(f"Copied the link to {Path(name).name}")

    def copy_folder_link(self):
        QApplication.clipboard().setText(self.share.page_link)
        self.say("Copied the folder link. Open it on any phone or computer on your network.")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        files = [u.toLocalFile() for u in urls if u.isLocalFile() and Path(u.toLocalFile()).is_file()]
        links = [u.toString() for u in urls if u.scheme() in ("http", "https", "rtsp", "rtmp")]
        folders = [u.toLocalFile() for u in urls if u.isLocalFile() and Path(u.toLocalFile()).is_dir()]
        event.acceptProposedAction()
        if folders:
            self.share_folder.setText(folders[0])
            self.go_to("share")
            self.start_share()
        elif links:
            self.link_input.setText(links[0])
            self.go_to("send")
        elif len(files) == 1 and Path(files[0]).suffix.lower() in SUBTITLES:
            self.subtitle_input.setText(files[0])
            self.go_to("send")
            self.say("Subtitle ready. Add the video link, then press Play.")
        elif files:
            self.send_files(files)
        else:
            self.error("Drop files, a folder or a link here.")

    # ----- Scenes -----
    def show_scenes(self):
        clear(self.scene_list)
        for index, scene in enumerate(self.config["scenes"]):
            words = QVBoxLayout()
            words.setSpacing(2)
            summary = QLabel(self.scene_summary(scene), objectName="muted")
            summary.setWordWrap(True)
            words.addWidget(QLabel(scene["name"], objectName="nowTitle"))
            words.addWidget(summary)
            frame = panel(horizontal=True)
            frame.layout().setSpacing(4)
            frame.layout().addLayout(words, 1)
            for button in (IconButton("pencil", lambda i=index: self.edit_scene(i), "Edit this scene", 32),
                           IconButton("trash", lambda i=index: self.delete_scene(i), "Delete this scene", 32),
                           IconButton("play", lambda s=scene: self.run_scene(s), "Run this scene", 36, True)):
                frame.layout().addWidget(button)
            self.scene_list.addWidget(frame)

    def scene_summary(self, scene):
        if scene.get("off"):
            return "Pause and turn the TV off"
        steps = ["turn on"] if scene.get("wake") else []
        if scene.get("volume") is not None:
            steps.append(f"volume {scene['volume']}")
        if scene.get("link"):
            steps.append("open a link")
        elif scene.get("app"):
            steps.append("open " + self.config.app_name(scene["app"]))
        if scene.get("sleep"):
            steps.append(f"off after {scene['sleep']} min")
        text = " → ".join(steps) or "Does nothing yet"
        return text[:1].upper() + text[1:]

    def run_scene(self, scene):
        self.act(lambda tv: tv.run_scene(scene), f"{scene['name']} is on", f"Starting {scene['name']}…")

    def edit_scene(self, index):
        scenes = [dict(s) for s in self.config["scenes"]]
        dialog = SceneDialog(self, {} if index is None else scenes[index], self.apps, self.config.app_name)
        if dialog.exec() == QDialog.Accepted:
            if index is None:
                scenes.append(dialog.scene())
            else:
                scenes[index] = dialog.scene()
            self.config.set("scenes", scenes)
            self.show_scenes()

    def delete_scene(self, index):
        name = self.config["scenes"][index]["name"]
        if QMessageBox.question(self, "Delete scene", f"Delete “{name}”?") == QMessageBox.Yes:
            self.config.set("scenes", [s for i, s in enumerate(self.config["scenes"]) if i != index])
            self.show_scenes()

    # ----- TV tab -----
    def load_info(self):
        def got(info):
            for name, value in info.items():
                self.info_labels[name].setText(value or "—")
        self.act(lambda tv: tv.info(), done=got)

    def screenshot(self):
        name = f"tv-{time.strftime('%Y-%m-%d-%H%M%S')}.png"
        path, _ = QFileDialog.getSaveFileName(self, "Save TV screenshot", str(Path.home() / "Desktop" / name),
                                              "PNG image (*.png)")
        if path:
            self.act(lambda tv: Path(path).write_bytes(tv.screenshot()), f"Saved {path}")

    def free_memory(self):
        def got(result):
            self.say(f"Free memory: {result[0]} MB → {result[1]} MB")
            self.load_info()
        self.act(lambda tv: tv.free_memory(), busy="Closing idle apps…", done=got)

    def reboot(self):
        if QMessageBox.question(self, "Restart TV", "Restart the TV now?", QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes:
            self.act(lambda tv: core.adb("reboot", serial=tv.serial), "The TV is restarting")

    # ----- Keyboard -----
    KEYBOARD = {
        Qt.Key_Up: "up", Qt.Key_Down: "down", Qt.Key_Left: "left", Qt.Key_Right: "right",
        Qt.Key_Return: "ok", Qt.Key_Enter: "ok", Qt.Key_Escape: "back", Qt.Key_Backspace: "back",
        Qt.Key_H: "home", Qt.Key_Space: "play", Qt.Key_M: "mute",
        Qt.Key_Plus: "volup", Qt.Key_Equal: "volup", Qt.Key_Minus: "voldown",
        **{getattr(Qt, f"Key_{digit}"): f"num{digit}" for digit in range(10)},
    }

    def eventFilter(self, target, event):
        """Keyboard shortcuts that never take keys away from text boxes, lists or dialogs."""
        if event.type() == QEvent.KeyPress and QApplication.activeWindow() is self:
            busy = isinstance(QApplication.focusWidget(),
                              (QLineEdit, QListWidget, QComboBox, QAbstractSpinBox))
            plain = not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
            if busy and event.key() == Qt.Key_Escape:
                QApplication.focusWidget().clearFocus()
                return True
            if plain and not busy:
                if event.modifiers() & Qt.ShiftModifier and event.key() in (Qt.Key_Left, Qt.Key_Right):
                    self.jump(-30 if event.key() == Qt.Key_Left else 30)
                    return True
                if event.key() == Qt.Key_T:
                    self.go_to("send", self.type_input)
                    return True
                if event.key() == Qt.Key_Escape and self.page() != "remote":
                    self.go_to("remote")
                    return True
                name = self.KEYBOARD.get(event.key())
                if name:
                    # Holding a key repeats faster than a TV can follow, so slow it down.
                    if not event.isAutoRepeat():
                        self.last_repeat = time.time()
                        self.key(name)
                    elif (name in ("up", "down", "left", "right", "volup", "voldown")
                          and time.time() - self.last_repeat > 0.16):
                        self.last_repeat = time.time()
                        self.key(name)
                    return True
        return super().eventFilter(target, event)

    def closeEvent(self, event):
        if self.share and self.share.streaming and QMessageBox.question(
                self, "Stop sharing?", "Something is playing from this computer. Closing the app stops it.\n\n"
                "Close anyway?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            event.ignore()
            return
        self.stop_share()
        QApplication.instance().removeEventFilter(self)
        self.poll_timer.stop()
        self.tick_timer.stop()
        if self.tv:
            self.tv.close()
        self.pool.waitForDone(3000)
        super().closeEvent(event)


def clear(layout):
    while layout.count():
        widget = layout.takeAt(0).widget()
        if widget:
            widget.hide()
            widget.deleteLater()


def add_symbols(app):
    """Many Linux systems have no font with the button symbols, so bring one. macOS has them all."""
    number = QFontDatabase.addApplicationFont(str(ASSETS / "symbols.ttf"))
    if number >= 0:
        font = app.font()
        font.setFamilies([font.family(), *QFontDatabase.applicationFontFamilies(number)])
        app.setFont(font)


def main():
    app = QApplication(sys.argv)
    if sys.platform.startswith("linux"):
        add_symbols(app)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    app.setApplicationVersion(core.VERSION)
    app.setDesktopFileName("jood-tv-remote")
    app.setWindowIcon(QIcon(str(ASSETS / "icon.png")))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
