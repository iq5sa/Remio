#!/usr/bin/env python3
"""Jood TV Remote: the desktop app. All TV commands live in jood_tv_core.py.

Needs PySide6 and adb. Mirroring needs scrcpy.
"""

import re
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRunnable, QSettings, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDialog,
    QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QStyle, QTabWidget, QToolTip,
    QVBoxLayout, QWidget
)

import jood_tv_core as core
from jood_tv_core import Config, PlayQueue, Tv, TvError, clock
from jood_tv_share import Share, find_subtitle

APP_ORG = "JoodTools"
APP_NAME = "JoodTVRemote"
POLL_MS = 4000
SUBTITLES = {".srt", ".ass", ".ssa", ".vtt", ".sub"}

ASSETS = Path(core.__file__).resolve().with_name("assets")
STYLE = """
QWidget { color:#f5f5f7; font-size:13px; }
QWidget#root, QDialog { background:#111214; }
QLabel#title { font-size:22px; font-weight:700; }
QLabel#muted, QLabel#feedback { color:#a0a1a8; font-size:12px; }
QLabel#feedback[error="true"] { color:#ff9b8f; }
QLabel#section { font-weight:700; color:#c3cbdb; }
QLabel#nowTitle { font-size:15px; font-weight:700; }
QFrame#panel { background:#1b1c1f; border:1px solid #2d2e32; border-radius:16px; }
QPushButton {
    background:#303135; border:1px solid #414247; border-radius:12px;
    padding:9px 13px; font-weight:600;
}
QPushButton:hover { background:#414247; border-color:#606168; }
QPushButton:pressed { background:#55565d; }
QPushButton:disabled { color:#6d6e75; background:#222326; border-color:#2d2e32; }
QPushButton:checked { background:#3b3357; border-color:#7460a8; }
QPushButton[kind="primary"] { background:#2470c6; border-color:#398de9; }
QPushButton[kind="primary"]:hover { background:#398de9; }
QPushButton[kind="round"] { border-radius:32px; font-size:22px; padding:0; }
QPushButton[kind="ok"] { border-radius:38px; font-size:20px; padding:0; border:2px solid #7460a8; }
QPushButton[kind="online"] { color:#8be3ae; background:#1d3028; border-color:#315641; }
QPushButton[kind="offline"] { color:#ffb4a8; background:#35211f; border-color:#6b3a34; }
QFrame#ring { background:#1e1f22; border:2px solid #4b4070; border-radius:135px; }
QFrame#touch { background:#1e1f22; border:2px solid #4b4070; border-radius:24px; }
QLineEdit, QComboBox, QSpinBox {
    background:#252629; border:1px solid #393a3e; border-radius:10px; padding:9px 11px;
    selection-background-color:#397edb;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color:#398de9; }
QComboBox QAbstractItemView, QListWidget {
    background:#1b1c1f; border:1px solid #2d2e32; border-radius:12px; padding:4px;
    selection-background-color:#2470c6; outline:0;
}
QListWidget::item { padding:9px; border-radius:8px; }
QListWidget::item:selected { background:#2470c6; }
QTabWidget::pane { border:1px solid #2d2e32; border-radius:14px; background:#151618; top:-1px; }
QTabBar::tab {
    background:#202123; color:#a7a8ad; padding:9px 16px; margin-right:3px;
    border-top-left-radius:9px; border-top-right-radius:9px;
}
QTabBar::tab:selected { background:#34363b; color:#ffffff; }
QScrollArea { background:transparent; border:0; }
QWidget#tabPage { background:transparent; }
QScrollBar:vertical { background:transparent; width:10px; margin:2px; }
QScrollBar::handle:vertical { background:#4a4b52; border-radius:3px; min-height:30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background:none; height:0; }
QSlider::groove:horizontal { height:6px; background:#393a3e; border-radius:3px; }
QSlider::sub-page:horizontal { background:#398de9; border-radius:3px; }
QSlider::sub-page:horizontal:disabled { background:#393a3e; }
QSlider::handle:horizontal:disabled { background:#55565d; }
QPushButton[kind="time"] { background:transparent; border:0; padding:4px 6px; min-width:52px; }
QPushButton[kind="time"]:hover { background:#303135; }
QSlider::handle:horizontal { width:18px; margin:-6px 0; background:#f5f5f7; border-radius:9px; }
"""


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


class Button(QPushButton):
    def __init__(self, text, action, kind="", tip="", repeat=False, size=None):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        if kind:
            self.setProperty("kind", kind)
        if tip:
            self.setToolTip(tip)
            self.setAccessibleName(tip)
        if size:
            self.setFixedSize(size, size)
        if repeat:  # Hold the button to keep moving.
            self.setAutoRepeat(True)
            self.setAutoRepeatDelay(400)
            self.setAutoRepeatInterval(160)
        self.clicked.connect(lambda checked=False: action())

    def set_kind(self, kind):
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)


class PlayerBox(QComboBox):
    """The "Play with" choice: VLC or Just Player."""

    def __init__(self, current, chosen):
        super().__init__()
        for key, name in core.PLAYERS.items():
            self.addItem(name, key)
        self.setCurrentIndex(self.findData(current))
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


class Touchpad(QFrame):
    """Tap = OK, swipe = one step, long swipe = several steps, right-click = Back."""

    def __init__(self, on_key):
        super().__init__()
        self.on_key = on_key
        self.start = None
        self.setObjectName("touch")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(300, 270)
        hint = QLabel("Swipe to move · tap for OK\nRight-click for Back")
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignCenter)
        QVBoxLayout(self).addWidget(hint)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.on_key("back")
        elif event.button() == Qt.LeftButton:
            self.start = event.position()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.start is None:
            return
        move = event.position() - self.start
        self.start = None
        distance = max(abs(move.x()), abs(move.y()))
        if distance < 24:
            self.on_key("ok")
            return
        if abs(move.x()) > abs(move.y()):
            name = "right" if move.x() > 0 else "left"
        else:
            name = "down" if move.y() > 0 else "up"
        self.on_key(name, min(4, 1 + int(distance // 130)))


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


class SceneDialog(QDialog):
    """Create or edit a scene without touching any files."""

    def __init__(self, parent, scene, apps, app_name):
        super().__init__(parent)
        self.setWindowTitle("Scene")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        form.setSpacing(11)
        self.name = QLineEdit(scene.get("name", ""))
        self.name.setPlaceholderText("Movie night")
        self.off = QCheckBox("Pause and turn the TV off")
        self.off.setChecked(bool(scene.get("off")))
        self.wake = QCheckBox("Turn the TV on first")
        self.wake.setChecked(bool(scene.get("wake")))
        self.app = QComboBox()
        self.app.addItem("Don't change", "")
        packages = set(apps) | ({scene["app"]} if scene.get("app") else set())
        for package in sorted(packages, key=lambda p: app_name(p).lower()):
            self.app.addItem(app_name(package), package)
        self.app.setCurrentIndex(max(0, self.app.findData(scene.get("app", ""))))
        self.link = QLineEdit(scene.get("link", ""))
        self.link.setPlaceholderText("Optional, opens instead of the app")
        self.volume = QSpinBox()
        self.volume.setRange(-1, 100)
        self.volume.setSpecialValueText("Don't change")
        self.volume.setValue(-1 if scene.get("volume") is None else scene["volume"])
        self.sleep = QSpinBox()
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
        self.resize(860, 850)
        self.setMinimumSize(780, 560)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)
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
        self.feedback.setText(text)
        if self.feedback.property("error") != error:
            self.feedback.setProperty("error", error)
            self.feedback.style().unpolish(self.feedback)
            self.feedback.style().polish(self.feedback)

    def error(self, text):
        self.say(text, error=True)

    # ----- Layout -----
    def build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(16, 14, 16, 12)
        page.setSpacing(11)

        self.device_button = Button("Connecting…", self.open_connection, "offline", "TV connection")
        self.power_button = Button("⏻", self.toggle_power, tip="Turn the TV on or off")
        page.addLayout(row(QLabel("Jood TV Remote", objectName="title"), None,
                           self.device_button, self.power_button))
        page.addWidget(self.build_now_playing())

        self.tabs = QTabWidget()
        for title, builder in (("Remote", self.build_remote), ("Apps", self.build_apps),
                               ("Type && Send", self.build_send), ("Share", self.build_share),
                               ("Scenes", self.build_scenes),
                               ("TV", self.build_device)):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.viewport().setAutoFillBackground(False)
            tab = builder()
            tab.setObjectName("tabPage")
            area.setWidget(tab)
            self.tabs.addTab(area, title)
        page.addWidget(self.tabs, 1)

        self.feedback = QLabel("", objectName="feedback")
        self.feedback.setWordWrap(True)
        page.addWidget(self.feedback)

    def build_now_playing(self):
        self.now_title = QLabel("Nothing playing", objectName="nowTitle")
        self.now_detail = QLabel("", objectName="muted")
        for label in (self.now_title, self.now_detail):
            label.setTextFormat(Qt.PlainText)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.now_title)
        words.addWidget(self.now_detail)
        self.play_button = Button("⏯", lambda: self.media("play-pause"), "primary", "Play / pause (Space)")
        self.mute_button = Button("🔊", lambda: self.key("mute"), tip="Mute (M)")
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setMinimumWidth(130)
        self.volume.setFocusPolicy(Qt.NoFocus)
        self.volume.setAccessibleName("Volume")
        self.volume.valueChanged.connect(self.volume_changed)
        self.volume_label = QLabel("–")
        self.volume_label.setMinimumWidth(26)
        frame = panel()
        box = QHBoxLayout()
        box.setSpacing(9)
        frame.layout().addLayout(box)
        box.addLayout(words, 3)
        for symbol, action, tip in (("⏮", "previous", "Previous"), ("◀◀", "rewind", "Back a few seconds")):
            box.addWidget(Button(symbol, lambda a=action: self.media(a), tip=tip))
        box.addWidget(self.play_button)
        for symbol, action, tip in (("▶▶", "fast-forward", "Forward a few seconds"), ("⏭", "next", "Next")):
            box.addWidget(Button(symbol, lambda a=action: self.media(a), tip=tip))
        box.addSpacing(8)
        box.addWidget(self.mute_button)
        box.addWidget(self.volume, 2)
        box.addWidget(self.volume_label)

        self.seek_bar = SeekBar()
        self.seek_bar.valueChanged.connect(self.preview_seek)
        self.seek_bar.chosen.connect(self.request_seek)
        self.position_button = Button("–:––", self.ask_seek, "time", "Go to an exact time")
        self.length_label = QLabel("–:––", objectName="muted")
        self.length_label.setMinimumWidth(48)
        self.seek_buttons = [
            Button("−30s", lambda: self.jump(-30), tip="Back 30 seconds (Shift+Left)"),
            Button("+30s", lambda: self.jump(30), tip="Forward 30 seconds (Shift+Right)")]
        frame.layout().addLayout(row(self.seek_buttons[0], self.position_button, self.seek_bar,
                                     self.length_label, self.seek_buttons[1]))
        self.show_seek(None)
        return frame

    def build_remote(self):
        def round_button(symbol, name, tip, repeat=False, kind="round", size=64):
            return Button(symbol, lambda: self.key(name), kind, tip, repeat, size)

        ring = QFrame(objectName="ring")
        ring.setFixedSize(270, 270)
        grid = QGridLayout(ring)
        grid.setContentsMargins(20, 20, 20, 20)
        for symbol, name, line, column in (("▲", "up", 0, 1), ("◀", "left", 1, 0),
                                           ("▶", "right", 1, 2), ("▼", "down", 2, 1)):
            grid.addWidget(round_button(symbol, name, name.capitalize() + " (hold to repeat)", True),
                           line, column, Qt.AlignCenter)
        grid.addWidget(round_button("OK", "ok", "OK (Enter)", kind="ok", size=76), 1, 1, Qt.AlignCenter)
        ring_page = QWidget()
        QHBoxLayout(ring_page).addWidget(ring, 0, Qt.AlignCenter)
        self.pads = QStackedWidget()
        self.pads.addWidget(ring_page)
        self.pads.addWidget(Touchpad(self.key))

        def column(*buttons):
            box = QVBoxLayout()
            box.setSpacing(12)
            box.addStretch()
            for button, caption in buttons:
                text = QLabel(caption, objectName="muted")
                text.setAlignment(Qt.AlignCenter)
                box.addWidget(button, 0, Qt.AlignCenter)
                box.addWidget(text)
            box.addStretch()
            return box

        middle = QHBoxLayout()
        middle.addLayout(column((round_button("↩", "back", "Back (Esc)"), "Back"),
                                (round_button("⌂", "home", "Home (H)"), "Home"),
                                (round_button("☰", "menu", "Menu"), "Menu")), 1)
        middle.addWidget(self.pads, 2)
        middle.addLayout(column((round_button("+", "chup", "Channel up", True), "Channel up"),
                                (round_button("−", "chdown", "Channel down", True), "Channel down"),
                                (round_button("⎘", "source", "Source: HDMI, TV, AV"), "Source")), 1)

        self.touch_toggle = Button("Touchpad", self.toggle_pad, tip="Switch between buttons and touchpad")
        self.touch_toggle.setCheckable(True)
        self.touch_toggle.setChecked(bool(self.config.data.get("touchpad")))
        self.toggle_pad(save=False)
        extras = row(self.touch_toggle, None,
                     Button("Type…", lambda: self.go_to(2, self.type_input), tip="Type on the TV (T)"),
                     Button("Assistant", lambda: self.key("assistant")),
                     Button("Subtitles", lambda: self.key("subtitles")),
                     Button("Mirror TV", self.mirror))

        self.favorites_box = QHBoxLayout()
        self.favorites_box.setSpacing(8)
        self.timer_label = QLabel("Sleep timer: off", objectName="section")
        self.timer_cancel = Button("Cancel", self.cancel_timer)
        self.timer_cancel.setEnabled(False)
        timer = row(self.timer_label, None, *[
            Button(f"{m} min", lambda m=m: self.start_timer(m)) for m in (15, 30, 60, 90)],
            Button("Other…", self.ask_timer), self.timer_cancel)

        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(12)
        box.addLayout(self.favorites_box)
        box.addLayout(middle, 1)
        box.addLayout(extras)
        box.addWidget(panel(timer))
        hint = QLabel("Keyboard: arrows · Enter = OK · Esc = back · H = home · Space = play/pause · "
                      "Shift + ← / → = 30 seconds · + / − = volume · M = mute · T = type", objectName="muted")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.show_favorites()
        return page

    def build_apps(self):
        self.app_search = QLineEdit(placeholderText="Search apps…", clearButtonEnabled=True)
        self.app_search.textChanged.connect(self.filter_apps)
        self.app_search.returnPressed.connect(self.open_app)
        self.app_list = QListWidget()
        self.app_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.app_list.itemActivated.connect(lambda item: self.open_app())
        self.app_list.itemDoubleClicked.connect(lambda item: self.open_app())
        self.app_list.currentItemChanged.connect(lambda *_: self.show_hide_button())
        self.hide_button = Button("Hide", self.toggle_hidden)
        self.hide_button.setMinimumWidth(74)
        self.show_hide_button()
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(10)
        box.addLayout(row(self.app_search, Button("Reload", self.load_apps)))
        box.addWidget(self.app_list, 1)
        box.addLayout(row(Button("Open", self.open_app, "primary"), Button("Close app", self.close_app),
                          self.hide_button, None, Button("★ Favorite", self.toggle_favorite, tip="Show on the Remote tab"),
                          Button("Rename…", self.rename_app)))
        return page

    def build_send(self):
        self.type_input = QLineEdit(placeholderText="Text to type into the box selected on the TV…")
        self.type_input.returnPressed.connect(lambda: self.type_text(True))
        self.search_input = QLineEdit(placeholderText="Search YouTube, in any language…")
        self.search_input.returnPressed.connect(self.youtube_search)
        self.link_input = QLineEdit(placeholderText="https://…", clearButtonEnabled=True)
        self.link_input.returnPressed.connect(self.open_link)
        self.subtitle_input = QLineEdit(placeholderText="Subtitle file (optional, needs VLC)",
                                        clearButtonEnabled=True)
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(12)
        box.addWidget(panel(section("Type on the TV"), row(
            self.type_input, Button("Type", lambda: self.type_text(False)),
            Button("Type + Enter", lambda: self.type_text(True), "primary"),
            Button("⌫", lambda: self.key("delete"), tip="Delete one character on the TV", repeat=True))))
        box.addWidget(panel(section("Search YouTube"), row(
            self.search_input, Button("Search", self.youtube_search, "primary"))))
        box.addWidget(panel(
            section("Open a link"),
            row(self.link_input, Button("Paste", self.paste_link)),
            row(self.subtitle_input, Button("Browse…", self.choose_subtitle)),
            row(QLabel("Play with", objectName="muted"), self.player_box(), None,
                Button("Open on TV", self.open_link, tip="Open in the TV's default app"),
                Button("Play", self.play_link, "primary", "Play in the chosen player"))))
        drop = QLabel("Drop files anywhere on this window. Videos go to Movies, songs to Music, photos to "
                      "Pictures, and an APK is installed after you confirm.", objectName="muted")
        drop.setWordWrap(True)
        box.addWidget(panel(section("Send files"), drop, row(Button("Choose files…", self.choose_files), None)))
        box.addStretch()
        return page

    def build_share(self):
        self.share_folder = QLineEdit(str(self.config.data.get("share_folder") or ""),
                                      placeholderText="Folder with videos or music on this computer…")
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
            Button("Play", self.play_shared, "primary", "Play the selected file in the chosen player"),
            Button("Play all", self.play_all_shared, tip="Play the whole folder in order, in the chosen player"),
            Button("Copy link", self.copy_shared, tip="Copy the link to the selected file"),
            Button("Copy folder link", self.copy_folder_link,
                   tip="A page with every file, for phones and computers on your network"),
            Button("Refresh", self.list_shared, tip="Look for new files")]
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(10)
        box.addWidget(panel(section("Share a folder"), row(
            self.share_folder, Button("Choose…", self.choose_share), self.share_button), self.share_status))
        box.addLayout(row(self.share_search, QLabel("Play with", objectName="muted"), self.player_box()))
        box.addWidget(self.share_list, 1)
        play, everything, copy, copy_all, refresh = self.share_controls
        box.addLayout(row(play, everything, None, copy, copy_all, refresh))
        for button in self.share_controls:
            button.setEnabled(False)
        return page

    def build_scenes(self):
        self.scene_list = QVBoxLayout()
        self.scene_list.setSpacing(10)
        intro = QLabel("A scene does several things in one press. You can also run one from the "
                       "terminal, for example: joodtv scene movie", objectName="muted")
        intro.setWordWrap(True)
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(12)
        box.addWidget(intro)
        box.addLayout(self.scene_list)
        box.addLayout(row(Button("Add scene…", lambda: self.edit_scene(None), "primary"), None))
        box.addStretch()
        self.show_scenes()
        return page

    def build_device(self):
        self.info_labels = {}
        grid = QGridLayout()
        grid.setSpacing(10)
        for index, name in enumerate(("Model", "Android", "Screen", "Storage", "Memory", "On for", "IP address")):
            value = QLabel("—", objectName="nowTitle")
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.info_labels[name] = value
            grid.addWidget(panel(QLabel(name, objectName="muted"), value), index // 2, index % 2)
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(12)
        box.addLayout(grid)
        box.addLayout(row(Button("Refresh", self.load_info), Button("Save screenshot", self.screenshot, "primary"),
                          Button("Mirror TV", self.mirror), Button("Free memory", self.free_memory,
                          tip="Close idle background apps. What is on screen keeps running."), None))
        box.addLayout(row(Button("TV settings", lambda: self.act(
            lambda tv: tv._start("am start -a android.settings.SETTINGS"), "Opened the TV's settings")),
            Button("Restart TV…", self.reboot), None))
        box.addStretch()
        return page

    # ----- Connection -----
    def auto_connect(self):
        if self.connecting or time.time() < self.next_try:
            return
        self.connecting = True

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
        self.device_button.setText("●  " + self.device_name(serial))
        self.device_button.set_kind("online")
        self.say("Connected")
        self.poll()
        self.load_apps()
        self.load_info()

    def show_offline(self, reason):
        self.tv = None
        self.state = None
        self.device_button.setText("●  Not connected")
        self.device_button.set_kind("offline")
        self.now_title.setText("Not connected")
        self.now_detail.setText("")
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
                    self.device_button.setText("●  " + self.device_name(target))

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
        self.mute_button.setText("🔇" if state["muted"] else "🔊")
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
            self.now_detail.setText("Press ⏻ to wake it")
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
        self.play_button.setText("⏸" if media and media["state"] == "PLAYING" else "▶")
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

    def toggle_pad(self, save=True):
        self.pads.setCurrentIndex(1 if self.touch_toggle.isChecked() else 0)
        if save:
            self.config.set("touchpad", self.touch_toggle.isChecked())

    def volume_changed(self, value):
        self.volume_label.setText(str(value))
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

    def go_to(self, tab, field=None):
        self.tabs.setCurrentIndex(tab)
        if field:
            field.setFocus()
            field.selectAll()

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
        clear(self.favorites_box)
        installed = [p for p in self.favorites() if p in self.apps]
        for package in installed[:7]:
            tile = Button(self.config.app_name(package), lambda p=package: self.launch(p),
                          tip=f"Open {self.config.app_name(package)}")
            tile.setMinimumHeight(46)
            self.favorites_box.addWidget(tile, 1)
        if not installed:
            self.favorites_box.addWidget(QLabel(
                "Favorite apps appear here. Add them in the Apps tab." if self.apps else
                "Your favorite apps appear here once the TV is connected.", objectName="muted"))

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
            item.setForeground(QColor("#7d828c"))
            self.app_list.addItem(item)
            if package == selected:
                self.app_list.setCurrentItem(item)
        self.filter_apps(self.app_search.text())
        self.show_hide_button()

    def show_hide_button(self):
        hidden = self.selected_app() in self.hidden
        self.hide_button.setText("Show" if hidden else "Hide")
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
            self.go_to(3)
            self.start_share()
        elif links:
            self.link_input.setText(links[0])
            self.go_to(2)
        elif len(files) == 1 and Path(files[0]).suffix.lower() in SUBTITLES:
            self.subtitle_input.setText(files[0])
            self.go_to(2)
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
            words.addWidget(QLabel(scene["name"], objectName="nowTitle"))
            words.addWidget(QLabel(self.scene_summary(scene), objectName="muted"))
            frame = panel(horizontal=True)
            frame.layout().addLayout(words, 1)
            for button in (Button("Edit…", lambda i=index: self.edit_scene(i)),
                           Button("Delete", lambda i=index: self.delete_scene(i)),
                           Button("Run", lambda s=scene: self.run_scene(s), "primary")):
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
                    self.go_to(2, self.type_input)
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
