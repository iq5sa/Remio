#!/usr/bin/env python3
"""Jood TV Remote — Android TV control center for macOS/Linux/Windows.

Requirements:
    pip install PySide6
    Install Android Platform Tools (adb) and make adb available on PATH.

Wireless debugging must be enabled and authorized on the TV. For modern Android
TV devices, pair first in Developer options > Wireless debugging, then connect.
"""

import json
import os
import shlex
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QTabWidget, QVBoxLayout, QWidget
)


APP_ORG = "JoodTools"
APP_NAME = "JoodTVRemote"


class AdbError(RuntimeError):
    pass


class Adb:
    @staticmethod
    def run(args, serial=None, timeout=12):
        command = ["adb"]
        if serial:
            command += ["-s", serial]
        command += list(args)
        try:
            proc = subprocess.run(
                command, capture_output=True, text=True,
                timeout=timeout, check=False
            )
        except FileNotFoundError:
            raise AdbError("ADB was not found. Install Android Platform Tools and add adb to PATH.")
        except subprocess.TimeoutExpired:
            raise AdbError("ADB command timed out. Check the TV connection.")
        if proc.returncode != 0:
            message = (proc.stderr or proc.stdout).strip() or "ADB command failed."
            raise AdbError(message)
        return proc.stdout.strip()


class ActionButton(QPushButton):
    def __init__(self, label, callback, primary=False, height=58, parent=None):
        super().__init__(label, parent)
        self.setMinimumHeight(height)
        self.setCursor(Qt.PointingHandCursor)
        self.setProperty("primary", primary)
        self.clicked.connect(callback)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)


class TouchSurface(QFrame):
    """Large touchpad: tap sends OK; swipe sends a D-pad direction."""

    def __init__(self, on_key, parent=None):
        super().__init__(parent)
        self.on_key = on_key
        self.press_pos = None
        self.setObjectName("touchSurface")
        self.setMinimumHeight(190)
        self.setCursor(Qt.PointingHandCursor)
        self.setFrameShape(QFrame.NoFrame)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press_pos = event.position().toPoint()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.press_pos is None:
            return super().mouseReleaseEvent(event)
        delta = event.position().toPoint() - self.press_pos
        self.press_pos = None
        dx, dy = delta.x(), delta.y()
        if max(abs(dx), abs(dy)) < 28:
            self.on_key("OK")
        elif abs(dx) > abs(dy):
            self.on_key("Right" if dx > 0 else "Left")
        else:
            self.on_key("Down" if dy > 0 else "Up")
        event.accept()


class MainWindow(QMainWindow):
    # Numeric Android keycodes are accepted consistently across Android releases.
    KEYMAP = {
        "Up": "19", "Down": "20", "Left": "21", "Right": "22",
        "OK": "23", "Enter": "66", "Back": "4", "Home": "3",
        "Menu": "82", "Play/Pause": "85", "Previous": "88", "Next": "87",
        "Volume Up": "24", "Volume Down": "25", "Mute": "164", "Power": "26",
    }

    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP_ORG, APP_NAME)
        self.current_device = ""
        self.device_info_labels = {}
        self.shortcuts = []
        self.setWindowTitle("Jood TV Remote")
        self.resize(980, 820)
        self.setMinimumSize(720, 700)
        self.build_ui()
        self.load_saved_devices()
        self.refresh_devices()
        self.install_shortcuts()

    # ---------- UI ----------
    def build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(16, 14, 16, 12)
        page.setSpacing(10)

        # Compact application header. Connection management lives in Settings.
        header = QHBoxLayout()
        brand = QVBoxLayout()
        title = QLabel("Jood TV Remote")
        title.setObjectName("title")
        subtitle = QLabel("Android TV control center")
        subtitle.setObjectName("subtitle")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        header.addLayout(brand)
        header.addStretch()

        self.connection_status = QLabel("● Disconnected")
        self.connection_status.setObjectName("status")
        header.addWidget(self.connection_status, alignment=Qt.AlignVCenter)
        header.addWidget(ActionButton("⚙ Settings", self.open_app_settings, False, 42))
        page.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self.scrollable_tab(self.make_remote_tab()), "Remote")
        self.tabs.addTab(self.scrollable_tab(self.make_apps_tab()), "Applications")
        self.tabs.addTab(self.scrollable_tab(self.make_tools_tab()), "Sharing & Tools")
        self.tabs.addTab(self.scrollable_tab(self.make_dashboard_tab()), "Device")
        page.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        self.feedback = QLabel("Connect to an authorized Android TV to begin.")
        self.feedback.setObjectName("feedback")
        self.feedback.setWordWrap(True)
        footer.addWidget(self.feedback, 1)
        footer.addWidget(ActionButton("Reboot", self.reboot_device, False, 40))
        page.addLayout(footer)

        self.setStyleSheet("""
            QWidget#root {
                background:#111214; color:#f5f5f7;
                font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial;
            }
            QLabel#title { font-size:24px; font-weight:750; color:#ffffff; }
            QLabel#subtitle, QLabel#feedback { color:#96979d; font-size:12px; }
            QLabel#status {
                color:#b8f3d0; font-weight:700; padding:8px 11px;
                background:#203329; border:1px solid #315641; border-radius:14px;
            }
            QFrame#panel, QFrame.card {
                background:#1d1e20; border:1px solid #303134; border-radius:18px;
            }
            QLabel.section { color:#e5e5e8; font-size:14px; font-weight:700; }
            QLabel.muted { color:#96979d; }
            QComboBox, QLineEdit {
                background:#252629; border:1px solid #393a3e; border-radius:12px;
                padding:10px 12px; color:#f5f5f7; min-height:20px;
                selection-background-color:#397edb;
            }
            QComboBox QAbstractItemView {
                background:#252629; color:#f5f5f7;
                selection-background-color:#397edb;
            }
            QPushButton {
                background:#303135; color:#f5f5f7; border:1px solid #414247;
                border-radius:13px; padding:10px 13px; font-weight:650;
            }
            QPushButton:hover { background:#414247; border-color:#606168; }
            QPushButton:pressed { background:#505158; }
            QPushButton[primary="true"] {
                background:#287bd7; border-color:#398de9; color:#ffffff;
            }
            QPushButton[primary="true"]:hover { background:#398de9; }
            QPushButton[appTile="true"] {
                background:#292a2d; border:1px solid #3b3c40;
                border-radius:14px; padding:10px 7px; min-height:56px;
            }
            QPushButton[appTile="true"]:hover { background:#383a40; }
            QFrame#dpadRing {
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #303135,stop:1 #1d1e20);
                border:2px solid #62518c; border-radius:145px;
            }
            QFrame#sidePill {
                background:#303135; border:1px solid #414247; border-radius:24px;
            }
            QFrame#bottomControls { background:transparent; border:0; }
            QFrame#touchSurface {
                background:#292a2c; border:1px solid #38393d; border-radius:25px;
            }
            QTabWidget::pane {
                border:1px solid #303134; border-radius:15px;
                background:#171819; top:-1px;
            }
            QTabBar::tab {
                background:#202123; color:#a7a8ad; padding:10px 14px;
                margin-right:3px; border-top-left-radius:9px; border-top-right-radius:9px;
            }
            QTabBar::tab:selected { background:#34363b; color:#ffffff; }
            QScrollArea { border:0; background:transparent; }
            QDialog { background:#171819; color:#f5f5f7; }
        """)

        self.create_settings_dialog()

    def scrollable_tab(self, widget):
        """Allow tab content to scroll on compact windows instead of clipping."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        area.setWidget(widget)
        return area

    def create_settings_dialog(self):
        """Create persistent settings controls; connection methods reuse these widgets."""
        self._settings_dialog = QDialog(self)
        dialog = self._settings_dialog
        dialog.setWindowTitle("Jood TV Remote — Settings")
        dialog.setMinimumWidth(430)
        dialog.setModal(False)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)

        title = QLabel("Connection settings")
        title.setStyleSheet("font-size:19px;font-weight:750;color:#ffffff;")
        description = QLabel(
            "Connect to an Android TV, discover devices on your network, "
            "or manage saved connections."
        )
        description.setWordWrap(True)
        description.setStyleSheet("color:#a2a5ad;")
        layout.addWidget(title)
        layout.addWidget(description)

        self.settings_device_status = QLabel("Current device: Not connected")
        self.settings_device_status.setWordWrap(True)
        self.settings_device_status.setStyleSheet(
            "background:#24262a;border:1px solid #393b40;border-radius:10px;"
            "padding:10px;color:#dfe4ec;"
        )
        layout.addWidget(self.settings_device_status)

        saved_label = QLabel("Saved connections")
        saved_label.setStyleSheet("font-weight:650;color:#dfe4ec;")
        layout.addWidget(saved_label)
        self.saved_combo = QComboBox()
        self.saved_combo.setMinimumHeight(42)
        self.saved_combo.setToolTip("Saved TV connections")
        self.saved_combo.currentIndexChanged.connect(self.saved_selection_changed)
        layout.addWidget(self.saved_combo)

        address_label = QLabel("TV IP address and port")
        address_label.setStyleSheet("font-weight:650;color:#dfe4ec;")
        layout.addWidget(address_label)
        self.ip_input = QLineEdit()
        self.ip_input.setPlaceholderText("192.168.1.50:5555")
        self.ip_input.returnPressed.connect(self.connect_device)
        layout.addWidget(self.ip_input)

        actions = QGridLayout()
        actions.setSpacing(8)
        actions.addWidget(ActionButton("Connect", self.connect_device, True, 44), 0, 0)
        actions.addWidget(ActionButton("Discover", self.discover_devices, False, 44), 0, 1)
        actions.addWidget(ActionButton("Save connection", self.save_current_device, False, 44), 1, 0)
        actions.addWidget(ActionButton("Refresh status", self.refresh_devices, False, 44), 1, 1)
        layout.addLayout(actions)
        layout.addWidget(ActionButton("Done", dialog.hide, True, 42))
        dialog.resize(480, 390)

    def open_app_settings(self):
        """Show connection and application preferences in a separate window."""
        self.settings_device_status.setText(
            f"Current device: {self.current_device or 'Not connected'}"
        )
        self.load_saved_devices()
        self._settings_dialog.show()
        self._settings_dialog.raise_()
        self._settings_dialog.activateWindow()

    def panel(self, layout=None):
        frame = QFrame()
        frame.setObjectName("panel")
        if layout is not None:
            frame.setLayout(layout)
        return frame

    def heading(self, text):
        label = QLabel(text)
        label.setProperty("class", "section")
        label.setStyleSheet("font-size:14px;font-weight:700;color:#b8c3d6;")
        return label

    def make_remote_tab(self):
        """Landscape remote inspired by the supplied tablet remote reference."""
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(22, 16, 22, 16)
        outer.setSpacing(13)

        # Top bar: selected room/device, settings and power.
        top = QHBoxLayout()
        self.room_indicator = QLabel("●  " + (self.current_device or "Choose your TV"))
        self.room_indicator.setStyleSheet(
            "font-size:17px;font-weight:700;color:#f4f4f5;padding:7px 12px;"
        )
        top.addStretch()
        top.addWidget(self.room_indicator)
        top.addStretch()
        top.addWidget(ActionButton("⚙", self.open_app_settings, False, 42))
        top.addWidget(ActionButton("⏻", lambda: self.send_key(self.KEYMAP["Power"]), False, 42))
        outer.addLayout(top)

        # Streaming app shortcuts.
        app_grid = QGridLayout()
        app_grid.setSpacing(12)
        quick_apps = [
            ("N", "Netflix", "com.netflix.ninja", "#e50914"),
            ("▶", "YouTube", "com.google.android.youtube.tv", "#e62117"),
            ("prime\nvideo", "Prime Video", "com.amazon.amazonvideo.livingroom", "#168be8"),
            ("Disney+", "Disney+", "com.disney.disneyplus", "#142c68"),
            ("HBO\nMAX", "HBO Max", "com.hbo.hbonow", "#52218a"),
            ("P", "Peacock", "com.peacocktv.peacockandroid", "#252525"),
        ]
        for col, (mark, name, package, color) in enumerate(quick_apps):
            tile = QPushButton(mark)
            tile.setProperty("appTile", True)
            tile.setCursor(Qt.PointingHandCursor)
            tile.setMinimumHeight(64)
            tile.setStyleSheet(
                f"QPushButton {{ background:{color}; color:white; border:0; "
                "border-radius:12px; font-size:18px; font-weight:800; padding:8px; }"
                "QPushButton:hover { border:2px solid #ffffff; }"
            )
            tile.setToolTip(f"Launch {name}")
            tile.clicked.connect(
                lambda checked=False, p=package: self.launch_package(p)
            )
            app_grid.addWidget(tile, 0, col)
        outer.addLayout(app_grid)

        # Center navigation ring. Four directional buttons surround OK.
        middle = QHBoxLayout()
        middle.addStretch(1)

        ring = QFrame()
        ring.setObjectName("dpadRing")
        ring.setFixedSize(290, 290)
        ring_layout = QGridLayout(ring)
        ring_layout.setContentsMargins(28, 28, 28, 28)
        ring_layout.setSpacing(9)

        def ring_button(label, action, primary=False):
            button = QPushButton(label)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(58, 58)
            button.setStyleSheet(
                "QPushButton { background:#343538; color:#f4f4f5; "
                "border:1px solid #48494d; border-radius:29px; "
                "font-size:23px; font-weight:700; padding:0; }"
                "QPushButton:hover { background:#4a4b50; border:1px solid #777982; }"
                + (
                    "QPushButton { background:#414247; border:2px solid #7460a8; }"
                    if primary else ""
                )
            )
            button.clicked.connect(
                lambda checked=False, a=action: self.send_key(self.KEYMAP[a])
            )
            return button

        ring_layout.addWidget(ring_button("⌃", "Up"), 0, 1, Qt.AlignCenter)
        ring_layout.addWidget(ring_button("‹", "Left"), 1, 0, Qt.AlignCenter)
        ring_layout.addWidget(ring_button("OK", "OK", True), 1, 1, Qt.AlignCenter)
        ring_layout.addWidget(ring_button("›", "Right"), 1, 2, Qt.AlignCenter)
        ring_layout.addWidget(ring_button("⌄", "Down"), 2, 1, Qt.AlignCenter)
        middle.addWidget(ring, 0, Qt.AlignCenter)
        middle.addStretch(1)
        outer.addLayout(middle, 1)

        # Bottom row: vertical volume, round system controls, vertical channel.
        bottom = QHBoxLayout()
        bottom.setSpacing(13)

        volume_panel = QFrame()
        volume_panel.setObjectName("sidePill")
        volume_layout = QVBoxLayout(volume_panel)
        volume_layout.setContentsMargins(8, 10, 8, 10)
        volume_layout.setSpacing(5)
        volume_layout.addWidget(ActionButton("+", lambda: self.send_key(self.KEYMAP["Volume Up"]), True, 42))
        vol_label = QLabel("VOL")
        vol_label.setAlignment(Qt.AlignCenter)
        vol_label.setStyleSheet("color:#eeeeef;font-size:11px;font-weight:700;")
        volume_layout.addWidget(vol_label)
        volume_layout.addWidget(ActionButton("−", lambda: self.send_key(self.KEYMAP["Volume Down"]), False, 42))
        bottom.addWidget(volume_panel, 1)

        system_panel = QFrame()
        system_panel.setObjectName("bottomControls")
        system_grid = QGridLayout(system_panel)
        system_grid.setContentsMargins(10, 10, 10, 10)
        system_grid.setSpacing(10)

        system_actions = [
            ("⌨", "Keyboard", "Menu"),
            ("⌂", "Home", "Home"),
            ("⠿", "Apps", "Menu"),
            ("◖", "Mute", "Mute"),
            ("🎙", "Voice", "Voice"),
            ("↩", "Back", "Back"),
        ]
        for index, (symbol, tooltip, action) in enumerate(system_actions):
            button = QPushButton(symbol)
            button.setToolTip(tooltip)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(66, 66)
            button.setStyleSheet(
                "QPushButton { background:#343538; color:#f2f2f4; "
                "border:1px solid #44454a; border-radius:33px; "
                "font-size:24px; padding:0; }"
                "QPushButton:hover { background:#4a4b50; }"
            )
            if action == "Voice":
                button.clicked.connect(lambda checked=False: self.send_key("231"))
            else:
                button.clicked.connect(
                    lambda checked=False, a=action: self.send_key(self.KEYMAP[a])
                )
            system_grid.addWidget(button, index // 3, index % 3)
        bottom.addWidget(system_panel, 6)

        channel_panel = QFrame()
        channel_panel.setObjectName("sidePill")
        channel_layout = QVBoxLayout(channel_panel)
        channel_layout.setContentsMargins(8, 10, 8, 10)
        channel_layout.setSpacing(5)
        channel_layout.addWidget(ActionButton("⌃", lambda: self.send_key("166"), False, 42))
        ch_label = QLabel("CH")
        ch_label.setAlignment(Qt.AlignCenter)
        ch_label.setStyleSheet("color:#eeeeef;font-size:11px;font-weight:700;")
        channel_layout.addWidget(ch_label)
        channel_layout.addWidget(ActionButton("⌄", lambda: self.send_key("167"), False, 42))
        bottom.addWidget(channel_panel, 1)

        outer.addLayout(bottom)

        shortcut_hint = QLabel(
            "Keyboard: arrows · Enter = select · Esc = back · H = home · Space = play/pause"
        )
        shortcut_hint.setObjectName("feedback")
        shortcut_hint.setAlignment(Qt.AlignCenter)
        outer.addWidget(shortcut_hint)
        return page

    def remote_button(self, label, action, height=58, primary=False):
        # QPushButton.clicked emits a checked (bool) argument. Keep it
        # separate from the captured action name, otherwise False/True
        # overwrites `action` and causes KeyError in KEYMAP.
        button = ActionButton(
            label,
            lambda checked=False, a=action: self.send_key(self.KEYMAP[a]),
            primary,
            height,
        )
        button.setMinimumWidth(68)
        return button

    def make_apps_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(self.heading("Installed applications"))
        row = QHBoxLayout()
        self.app_search = QLineEdit()
        self.app_search.setPlaceholderText("Filter package names…")
        self.app_search.textChanged.connect(self.filter_apps)
        row.addWidget(self.app_search, 1)
        row.addWidget(ActionButton("Load apps", self.load_apps, True, 44))
        layout.addLayout(row)
        self.apps_combo = QComboBox()
        self.apps_combo.setMinimumHeight(48)
        layout.addWidget(self.apps_combo)
        actions = QHBoxLayout()
        actions.addWidget(ActionButton("Launch selected", self.launch_selected_app, True))
        actions.addWidget(ActionButton("Force stop", self.stop_selected_app))
        layout.addLayout(actions)
        self.apps_count = QLabel("Load applications from the connected TV.")
        self.apps_count.setObjectName("feedback")
        layout.addWidget(self.apps_count)
        layout.addStretch()
        return page

    def make_tools_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        url_box = self.panel()
        url_layout = QVBoxLayout(url_box)
        url_layout.setContentsMargins(16, 16, 16, 16)
        url_layout.addWidget(self.heading("Send URL to TV"))
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://example.com")
        url_layout.addWidget(self.url_input)
        url_actions = QHBoxLayout()
        url_actions.addWidget(ActionButton("Paste clipboard", self.paste_clipboard))
        url_actions.addWidget(ActionButton("Open on TV", self.send_url, True))
        url_layout.addLayout(url_actions)
        layout.addWidget(url_box)

        file_box = self.panel()
        file_layout = QVBoxLayout(file_box)
        file_layout.setContentsMargins(16, 16, 16, 16)
        file_layout.addWidget(self.heading("Media and file sharing"))
        self.file_path = QLineEdit()
        self.file_path.setPlaceholderText("Choose a video, music, image or other file…")
        file_row = QHBoxLayout()
        file_row.addWidget(self.file_path, 1)
        file_row.addWidget(ActionButton("Browse", self.choose_file))
        file_layout.addLayout(file_row)
        file_actions = QHBoxLayout()
        file_actions.addWidget(ActionButton("Send to Movies", lambda: self.push_file("Movies"), True))
        file_actions.addWidget(ActionButton("Send to Music", lambda: self.push_file("Music")))
        file_actions.addWidget(ActionButton("Send to Download", lambda: self.push_file("Download")))
        file_layout.addLayout(file_actions)
        layout.addWidget(file_box)

        misc = QHBoxLayout()
        misc.addWidget(ActionButton("Screenshot TV", self.take_screenshot, True))
        misc.addWidget(ActionButton("Open Android Settings", self.open_settings))
        misc.addWidget(ActionButton("Refresh device info", self.refresh_dashboard))
        layout.addLayout(misc)
        layout.addStretch()
        return page

    def make_dashboard_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(self.heading("Connected device"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        fields = [
            ("Model", "model"), ("Manufacturer", "manufacturer"),
            ("Android version", "android"), ("SDK", "sdk"),
            ("CPU ABI", "abi"), ("Resolution", "resolution"),
            ("Density", "density"), ("IP address", "ip"),
            ("Storage", "storage"), ("Memory", "memory"),
        ]
        for index, (caption, key) in enumerate(fields):
            card = QFrame()
            card.setProperty("class", "card")
            card.setStyleSheet("QFrame {background:#191e2a;border:1px solid #293143;border-radius:12px;}")
            box = QVBoxLayout(card)
            box.setContentsMargins(13, 10, 13, 10)
            name = QLabel(caption)
            name.setStyleSheet("color:#91a0b8;font-size:11px;")
            value = QLabel("—")
            value.setWordWrap(True)
            value.setStyleSheet("color:#f2f5fb;font-size:14px;font-weight:650;")
            box.addWidget(name)
            box.addWidget(value)
            self.device_info_labels[key] = value
            grid.addWidget(card, index // 2, index % 2)
        layout.addLayout(grid)
        layout.addWidget(ActionButton("Refresh information", self.refresh_dashboard, True))
        layout.addStretch()
        return page

    # ---------- Keyboard ----------
    def install_shortcuts(self):
        mapping = {
            "Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right",
            "Return": "OK", "Enter": "OK", "Escape": "Back",
            "H": "Home", "Space": "Play/Pause",
            "Ctrl+Up": "Volume Up", "Ctrl+Down": "Volume Down",
        }
        for sequence, action in mapping.items():
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ApplicationShortcut)
            shortcut.activated.connect(lambda a=action: self.send_key(self.KEYMAP[a]))
            self.shortcuts.append(shortcut)

    # ---------- Connection and discovery ----------
    def refresh_devices(self):
        """Refresh ADB's currently connected device list without interrupting startup."""
        try:
            devices = self.connected_devices()
        except AdbError as exc:
            self.connection_status.setText("● ADB unavailable")
            self.feedback.setText(str(exc))
            return

        if self.current_device not in devices:
            self.current_device = ""

        if self.current_device:
            self.connection_status.setText(f"● {self.current_device}")
            self.connection_status.setStyleSheet(
                "color:#72d69a;background:#1d3028;padding:9px 13px;border-radius:12px;font-weight:700;"
            )
            self.feedback.setText(f"Connected to {self.current_device}")
        elif devices:
            self.feedback.setText(
                f"Found {len(devices)} authorized ADB device(s). Select/save a connection or use Discover."
            )
        else:
            self.connection_status.setText("● Disconnected")
            self.connection_status.setStyleSheet("")
            self.feedback.setText(
                "No connected TV yet. Enable Wireless debugging, then enter its IP or use Discover."
            )

    def load_saved_devices(self):
        saved = self.settings.value("devices", [])
        if isinstance(saved, str):
            try:
                saved = json.loads(saved)
            except json.JSONDecodeError:
                saved = []
        self.saved_combo.blockSignals(True)
        self.saved_combo.clear()
        for item in saved or []:
            if isinstance(item, dict) and item.get("address"):
                self.saved_combo.addItem(item.get("name") or item["address"], item["address"])
        self.saved_combo.blockSignals(False)

    def saved_devices(self):
        result = []
        for i in range(self.saved_combo.count()):
            result.append({"name": self.saved_combo.itemText(i),
                           "address": self.saved_combo.itemData(i)})
        return result

    def saved_selection_changed(self, index):
        if index >= 0:
            self.ip_input.setText(self.saved_combo.itemData(index) or "")

    def normalized_address(self, address):
        address = address.strip()
        if address and ":" not in address:
            address += ":5555"
        return address

    def connect_device(self):
        address = self.normalized_address(self.ip_input.text())
        if not address:
            self.show_error("Enter a TV IP address or discover devices.")
            return
        try:
            result = Adb.run(["connect", address], timeout=15)
            self.feedback.setText(result or f"ADB connect requested: {address}")
            QTimer.singleShot(500, lambda: self.select_connected(address))
        except AdbError as exc:
            self.show_error(str(exc))

    def select_connected(self, address):
        try:
            devices = self.connected_devices()
            if address not in devices:
                # ADB may normalize the response; check exact connected serials.
                matching = [d for d in devices if d.split(":")[0] == address.split(":")[0]]
                if matching:
                    address = matching[0]
                else:
                    self.show_error("TV is not authorized/connected. Check the TV prompt and wireless debugging settings.")
                    return
            self.current_device = address
            self.connection_status.setText(f"● {address}")
            self.connection_status.setStyleSheet(
                "color:#72d69a;background:#1d3028;padding:9px 13px;border-radius:12px;font-weight:700;"
            )
            self.feedback.setText(f"Connected to {address}")
            if hasattr(self, "room_indicator"):
                self.room_indicator.setText("●  " + address)
            self.refresh_dashboard()
        except AdbError as exc:
            self.show_error(str(exc))

    def connected_devices(self):
        output = Adb.run(["devices"])
        result = []
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                result.append(parts[0])
        return result

    def discover_devices(self):
        self.feedback.setText("Discovering ADB devices via mDNS…")
        QApplication.processEvents()
        found = []
        try:
            output = Adb.run(["mdns", "services"], timeout=8)
            for line in output.splitlines():
                # Typical adb output includes service name, service type and host:port.
                if "_adb-tls-connect._tcp" in line or "_adb._tcp" in line:
                    parts = line.split()
                    endpoint = next((p for p in reversed(parts)
                                     if p.count(":") >= 1 and p.rsplit(":", 1)[-1].isdigit()), None)
                    if endpoint and endpoint not in found:
                        found.append(endpoint)
        except AdbError:
            pass

        if not found:
            # Fallback: show devices already known to the local ADB server.
            try:
                found = self.connected_devices()
            except AdbError as exc:
                self.show_error(str(exc))
                return

        if not found:
            self.feedback.setText("No ADB devices discovered. Enable Wireless debugging and pair/connect the TV first.")
            QMessageBox.information(
                self, "No devices found",
                "ADB mDNS discovery found no TV.\n\nOn Android TV, enable Developer options > Wireless debugging. "
                "If pairing is required, use the pairing code/port shown by the TV, then connect using its connection port."
            )
            return

        self.ip_input.setText(found[0])
        self.feedback.setText("Discovered: " + ", ".join(found))
        if len(found) == 1:
            self.connect_device()
        else:
            choice, ok = QInputDialogCompat.choose(self, "Discovered TVs", found)
            if ok and choice:
                self.ip_input.setText(choice)
                self.connect_device()

    def save_current_device(self):
        address = self.normalized_address(self.ip_input.text() or self.current_device)
        if not address:
            self.show_error("Enter or connect to a TV address before saving.")
            return
        name, ok = QInputDialogCompat.text(self, "Save TV", "Connection name:", address)
        if not ok:
            return
        name = name.strip() or address
        saved = self.saved_devices()
        saved = [item for item in saved if item["address"] != address]
        saved.append({"name": name, "address": address})
        self.settings.setValue("devices", saved)
        self.load_saved_devices()
        index = self.saved_combo.findData(address)
        if index >= 0:
            self.saved_combo.setCurrentIndex(index)
        self.feedback.setText(f"Saved connection: {name}")

    # ---------- Remote actions ----------
    def require_device(self):
        try:
            devices = self.connected_devices()
        except AdbError as exc:
            self.show_error(f"Cannot query ADB devices: {exc}")
            return None

        # Prefer the explicitly connected device. If there is exactly one
        # authorized ADB target, select it automatically.
        if self.current_device and self.current_device in devices:
            return self.current_device

        if len(devices) == 1:
            self.current_device = devices[0]
            self.connection_status.setText(f"● {self.current_device}")
            self.connection_status.setStyleSheet(
                "color:#72d69a;background:#1d3028;padding:9px 13px;border-radius:12px;font-weight:700;"
            )
            return self.current_device

        if not devices:
            self.show_error(
                "No authorized ADB device is connected. Connect to the TV first; "
                "check that its Wireless debugging authorization is accepted."
            )
        else:
            self.show_error(
                "More than one ADB device is connected. Select/connect the intended TV first."
            )
        return None

    def send_key(self, key):
        device = self.require_device()
        if not device:
            return
        try:
            # Numeric Android keycodes: DPAD_LEFT=21, DPAD_RIGHT=22.
            # Sending the keyevent as an argument avoids shell quoting issues.
            Adb.run(
                ["shell", "input", "keyevent", str(key)],
                serial=device,
                timeout=8,
            )
            direction = {"21": "Left", "22": "Right", "19": "Up", "20": "Down"}.get(str(key))
            label = f"Sent {direction}" if direction else f"Sent keycode {key}"
            self.feedback.setText(f"{label} to {device}")
        except AdbError as exc:
            self.show_error(
                f"Could not send keycode {key} to {device}.\n\n{exc}\n\n"
                "Test from Terminal with: adb -s "
                + device + " shell input keyevent " + str(key)
            )

    def reboot_device(self):
        device = self.require_device()
        if not device:
            return
        answer = QMessageBox.question(
            self, "Reboot TV", "Reboot the connected Android TV?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer == QMessageBox.Yes:
            try:
                Adb.run(["reboot"], serial=device)
                self.feedback.setText("Reboot command sent.")
                self.current_device = ""
                self.connection_status.setText("● Reconnecting…")
            except AdbError as exc:
                self.show_error(str(exc))

    # ---------- Apps ----------
    def load_apps(self):
        device = self.require_device()
        if not device:
            return
        try:
            output = Adb.run(["shell", "pm", "list", "packages", "-3"], serial=device)
            packages = sorted(line.replace("package:", "", 1).strip()
                              for line in output.splitlines() if line.startswith("package:"))
            self.apps_combo.clear()
            self.apps_combo.addItems(packages)
            self.apps_count.setText(f"{len(packages)} third-party applications found.")
        except AdbError as exc:
            self.show_error(str(exc))

    def filter_apps(self, text):
        query = text.lower().strip()
        for i in range(self.apps_combo.count()):
            self.apps_combo.setItemData(i, self.apps_combo.itemText(i), Qt.DisplayRole)
        matches = [self.apps_combo.itemText(i) for i in range(self.apps_combo.count())
                   if query in self.apps_combo.itemText(i).lower()]
        current = self.apps_combo.currentText()
        self.apps_combo.blockSignals(True)
        self.apps_combo.clear()
        self.apps_combo.addItems(matches)
        if current in matches:
            self.apps_combo.setCurrentText(current)
        self.apps_combo.blockSignals(False)

    def launch_package(self, package):
        """Launch an app by package name (used by the Quick launch tiles)."""
        device = self.require_device()
        if not device:
            return
        package = str(package).strip()
        if not package:
            return
        try:
            Adb.run(
                [
                    "shell", "monkey", "-p", package, "-c",
                    "android.intent.category.LAUNCHER", "1",
                ],
                serial=device,
                timeout=15,
            )
            self.feedback.setText(f"Launch requested: {package}")
        except AdbError as exc:
            self.show_error(
                f"Could not launch {package}. The app may not be installed, "
                f"or it may not expose a launcher activity.\\n\\n{exc}"
            )

    def launch_selected_app(self):
        device = self.require_device()
        package = self.apps_combo.currentText()
        if not device or not package:
            return
        try:
            # monkey resolves the package's launcher activity on-device.
            Adb.run(["shell", "monkey", "-p", package, "-c",
                     "android.intent.category.LAUNCHER", "1"], serial=device)
            self.feedback.setText(f"Launch requested: {package}")
        except AdbError as exc:
            self.show_error(str(exc))

    def stop_selected_app(self):
        device = self.require_device()
        package = self.apps_combo.currentText()
        if not device or not package:
            return
        try:
            Adb.run(["shell", "am", "force-stop", package], serial=device)
            self.feedback.setText(f"Stopped: {package}")
        except AdbError as exc:
            self.show_error(str(exc))

    # ---------- URL and file sharing ----------
    def paste_clipboard(self):
        self.url_input.setText(QApplication.clipboard().text().strip())
        self.url_input.setFocus()

    def send_url(self):
        device = self.require_device()
        if not device:
            return
        url = self.url_input.text().strip() or QApplication.clipboard().text().strip()
        if not url:
            self.show_error("Enter a URL or copy one to the clipboard.")
            return
        if "://" not in url:
            url = "https://" + url
        # Quote the URI for the remote Android shell; avoid breaking on &, spaces, etc.
        remote = "am start -a android.intent.action.VIEW -d " + shlex.quote(url)
        try:
            Adb.run(["shell", remote], serial=device)
            self.feedback.setText(f"Opened URL on TV: {url}")
        except AdbError as exc:
            self.show_error(str(exc))

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose media or file")
        if path:
            self.file_path.setText(path)

    def push_file(self, folder):
        device = self.require_device()
        path = self.file_path.text().strip()
        if not device:
            return
        if not path or not Path(path).is_file():
            self.show_error("Choose an existing file first.")
            return
        destination = f"/sdcard/{folder}/"
        try:
            Adb.run(["shell", "mkdir", "-p", destination], serial=device)
            result = Adb.run(["push", path, destination], serial=device, timeout=180)
            self.feedback.setText(result or f"Copied {Path(path).name} to {destination}")
            # Ask Android's media provider to index the copied media.
            mime = self.mime_for(path)
            remote_uri = f"file://{destination}{Path(path).name}"
            remote = ("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE "
                      "-d " + shlex.quote(remote_uri))
            try:
                Adb.run(["shell", remote], serial=device, timeout=10)
            except AdbError:
                pass
        except AdbError as exc:
            self.show_error(str(exc))

    @staticmethod
    def mime_for(path):
        ext = Path(path).suffix.lower()
        return {
            ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
            ".flac": "audio/flac", ".wav": "audio/wav", ".mp4": "video/mp4",
            ".mkv": "video/x-matroska", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".png": "image/png",
        }.get(ext, "*/*")

    # ---------- Device dashboard and tools ----------
    def refresh_dashboard(self):
        device = self.require_device()
        if not device:
            return
        commands = {
            "model": ["getprop", "ro.product.model"],
            "manufacturer": ["getprop", "ro.product.manufacturer"],
            "android": ["getprop", "ro.build.version.release"],
            "sdk": ["getprop", "ro.build.version.sdk"],
            "abi": ["getprop", "ro.product.cpu.abi"],
            "resolution": ["wm", "size"],
            "density": ["wm", "density"],
        }
        try:
            for key, command in commands.items():
                value = Adb.run(["shell", *command], serial=device)
                self.device_info_labels[key].setText(value or "Unknown")
            ip = Adb.run(["shell", "sh", "-c", "ip route get 1.1.1.1 2>/dev/null | head -1"], serial=device)
            self.device_info_labels["ip"].setText(ip or "Unavailable")
            storage = Adb.run(["shell", "df", "-h", "/data"], serial=device)
            self.device_info_labels["storage"].setText(storage.splitlines()[-1] if storage else "Unavailable")
            mem = Adb.run(["shell", "cat", "/proc/meminfo"], serial=device)
            mem_total = next((line.strip() for line in mem.splitlines() if line.startswith("MemTotal:")), "Unavailable")
            self.device_info_labels["memory"].setText(mem_total)
            self.feedback.setText("Device information updated.")
        except AdbError as exc:
            self.show_error(str(exc))

    def take_screenshot(self):
        device = self.require_device()
        if not device:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save TV screenshot",
            str(Path.home() / "Desktop" / "android-tv.png"),
            "PNG image (*.png)"
        )
        if not path:
            return
        try:
            data = subprocess.run(
                ["adb", "-s", device, "exec-out", "screencap", "-p"],
                capture_output=True, timeout=20, check=False
            )
            if data.returncode != 0:
                raise AdbError(data.stderr.decode(errors="replace") or "Screenshot failed.")
            Path(path).write_bytes(data.stdout)
            self.feedback.setText(f"Screenshot saved: {path}")
        except (OSError, subprocess.TimeoutExpired, AdbError) as exc:
            self.show_error(str(exc))

    def open_settings(self):
        device = self.require_device()
        if not device:
            return
        try:
            Adb.run(["shell", "am", "start", "-a", "android.settings.SETTINGS"], serial=device)
            self.feedback.setText("Opened Android Settings.")
        except AdbError as exc:
            self.show_error(str(exc))

    def show_error(self, message):
        self.feedback.setText("Error: " + message)
        QMessageBox.warning(self, "Jood TV Remote", message)


class QInputDialogCompat:
    """Small wrappers to keep dialog imports localized."""
    @staticmethod
    def text(parent, title, label, default=""):
        from PySide6.QtWidgets import QInputDialog
        return QInputDialog.getText(parent, title, label, text=default)

    @staticmethod
    def choose(parent, title, choices):
        from PySide6.QtWidgets import QInputDialog
        return QInputDialog.getItem(parent, title, "Choose a TV:", choices, 0, False)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
