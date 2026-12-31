"""How Jood TV Remote looks: colors, line icons and the remote's own buttons.

Everything is drawn here, so the app looks the same on macOS and Linux and needs no icon files.
"""

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSpinBox, QStyle,
    QStyleOptionButton, QWidget
)

LOOKS = {
    "light": {
        "bg": "#eeeeee", "card": "#f7f7f7", "field": "#ffffff", "line": "#dadada",
        "key": "#e1e1e1", "hover": "#d6d6d6", "down": "#c6c6c6", "ink": "#2b2b2b", "muted": "#686868",
        "off": "#a8a8a8", "power": "#e5281c", "error": "#b3261e", "on": "#d3d3d3",
        "strong": "#2b2b2b", "strong_hover": "#454545", "on_strong": "#ffffff",
        "toast": "#323232", "on_toast": "#ffffff",
    },
    "dark": {
        "bg": "#161618", "card": "#1d1d20", "field": "#242427", "line": "#303034",
        "key": "#2a2a2e", "hover": "#37373c", "down": "#46464c", "ink": "#f2f2f2", "muted": "#a3a3aa",
        "off": "#5f5f66", "power": "#ff5a4d", "error": "#ff9b8f", "on": "#46464c",
        "strong": "#f2f2f2", "strong_hover": "#ffffff", "on_strong": "#161618",
        "toast": "#f2f2f2", "on_toast": "#161618",
    },
}
_now = dict(LOOKS["light"])

STYLE = """
QWidget { color:%(ink)s; font-size:13px; }
QWidget#root, QWidget#page, QDialog, QMessageBox { background:%(bg)s; }
QScrollArea, QScrollArea > QWidget > QWidget#page { background:%(bg)s; border:0; }
QLabel { background:transparent; }
QLabel#muted { color:%(muted)s; font-size:12px; }
QLabel#section { font-weight:600; }
QLabel#nowTitle { font-size:14px; font-weight:600; }
QLabel#toast { background:%(toast)s; color:%(on_toast)s; border-radius:15px; padding:9px 18px; }
QLabel#toast[error="true"] { background:#b3261e; color:#ffffff; }
QFrame#panel { background:%(card)s; border:1px solid %(line)s; border-radius:14px; }
QFrame#bar { background:%(card)s; border:0; border-top:1px solid %(line)s; }
QFrame#cells { background:%(line)s; border:0; }
QPushButton {
    background:%(key)s; border:0; border-radius:15px; padding:8px 14px;
}
QPushButton:hover { background:%(hover)s; }
QPushButton:pressed { background:%(down)s; }
QPushButton:disabled { color:%(off)s; }
QPushButton[kind="primary"] { background:%(strong)s; color:%(on_strong)s; }
QPushButton[kind="primary"]:hover { background:%(strong_hover)s; }
QPushButton[kind="primary"]:disabled { background:%(key)s; color:%(off)s; }
QPushButton[kind="online"], QPushButton[kind="offline"], QPushButton[kind="heading"] {
    background:transparent; font-size:17px; font-weight:400; text-align:left; padding:4px 6px;
}
QPushButton[kind="offline"] { color:%(error)s; }
QPushButton[kind="time"] { background:transparent; padding:3px 4px; min-width:44px; font-size:12px; }
QPushButton[kind="time"]:hover { background:%(hover)s; }
QPushButton[kind="small"] { padding:5px 10px; font-size:12px; border-radius:11px; }
QLineEdit, QComboBox, QSpinBox {
    background:%(field)s; border:1px solid %(line)s; border-radius:10px; padding:8px 10px;
    selection-background-color:%(strong)s; selection-color:%(on_strong)s;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color:%(muted)s; }
QSpinBox::up-button, QSpinBox::down-button { background:transparent; border:0; width:26px; }
QSpinBox::up-arrow, QSpinBox::down-arrow { width:0; height:0; }
QCheckBox { spacing:8px; }
QCheckBox::indicator { width:16px; height:16px; border:1px solid %(off)s; border-radius:5px; background:%(field)s; }
QCheckBox::indicator:checked { background:%(strong)s; border-color:%(strong)s; }
QCheckBox::indicator:disabled { background:%(key)s; border-color:%(line)s; }
QComboBox::drop-down { border:0; width:24px; }
QComboBox QAbstractItemView, QListWidget, QMenu {
    background:%(field)s; border:1px solid %(line)s; border-radius:12px; padding:4px; outline:0;
    selection-background-color:%(on)s; selection-color:%(ink)s;
}
QListWidget::item { padding:9px; border-radius:8px; }
QListWidget::item:selected { background:%(on)s; color:%(ink)s; }
QMenu::item { padding:8px 26px 8px 10px; border-radius:8px; }
QMenu::item:selected { background:%(on)s; }
QMenu::icon { padding-left:8px; }
QMenu::separator { height:1px; background:%(line)s; margin:4px 8px; }
QScrollBar:vertical { background:transparent; width:10px; margin:2px; }
QScrollBar::handle:vertical { background:%(down)s; border-radius:3px; min-height:30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background:none; height:0; }
QSlider { min-height:20px; }
QSlider::groove:horizontal { height:4px; background:%(down)s; border-radius:2px; }
QSlider::sub-page:horizontal { background:%(ink)s; border-radius:2px; }
QSlider::handle:horizontal { width:14px; margin:-5px 0; background:%(ink)s; border-radius:7px; }
QSlider::handle:horizontal:disabled, QSlider::sub-page:horizontal:disabled { background:%(off)s; }
QToolTip { background:%(toast)s; color:%(on_toast)s; border:0; padding:4px 7px; }
"""


def use(name):
    """Switch the colors and return the matching style sheet."""
    _now.update(LOOKS.get(name, LOOKS["light"]))
    return STYLE % _now


def color(name):
    return QColor(_now[name])


# ---------- Icons ----------
# On a 24 by 24 grid. "line" is drawn with a pen, "fill" is filled. Commands: M, L, H, V, C, Z as in SVG,
# O x y radius = circle, R x y width height radius = rounded box, A x y radius start sweep = part of a circle.
SPEAKER = ("fill", "M3.5 9 H8 L13.5 4.5 V19.5 L8 15 H3.5 Z")
CLOCK = ("line", "O 12 12 8.5 M12 7 V12 L15.5 14")
ICONS = {
    "power": (("line", "A 12 13 8.5 128 284 M12 2.8 V12"),),
    "source": (("line", "M7.5 8.5 V4.5 H20.5 V19.5 H7.5 V15.5 M2.5 12 H15 M11.5 8.5 L15 12 L11.5 15.5"),),
    "apps": (("line", "R 4 4 6.4 6.4 1.4 R 13.6 4 6.4 6.4 1.4 R 4 13.6 6.4 6.4 1.4 R 13.6 13.6 6.4 6.4 1.4"),),
    "menu": (("line", "M8.5 5.5 H21 M8.5 12 H21 M8.5 18.5 H21"), ("fill", "O 3.8 5.5 1.3 O 3.8 12 1.3 O 3.8 18.5 1.3")),
    "numbers": (("fill", "O 12 12 9.5 M9.3 8.9 L12.2 6.8 H13.8 V17.2 H11.6 V9.4 L10.3 10.3 Z"),),
    "back": (("fill", "M10.2 4.2 L2.6 10.8 L10.2 17.4 V13.6 C15 13.6 18.6 14.8 21.4 19.4 C21.2 12.6 17.2 8.2 10.2 8 Z"),),
    "home": (("line", "M3 11.8 L12 4 L21 11.8 M6.2 13.6 V19.6 H17.8 V13.6"),),
    "up": (("line", "M5 15.5 L12 8.5 L19 15.5"),),
    "down": (("line", "M5 8.5 L12 15.5 L19 8.5"),),
    "left": (("line", "M15.5 4.5 L8 12 L15.5 19.5"),),
    "plus": (("line", "M12 4.5 V19.5 M4.5 12 H19.5"),),
    "minus": (("line", "M4.5 12 H19.5"),),
    "go-up": (("fill", "M12 7 L19.5 15.5 H4.5 Z"),),
    "go-down": (("fill", "M12 17 L4.5 8.5 H19.5 Z"),),
    "go-left": (("fill", "M7 12 L15.5 4.5 V19.5 Z"),),
    "go-right": (("fill", "M17 12 L8.5 19.5 V4.5 Z"),),
    "dots": (("fill", "O 5 12 1.9 O 12 12 1.9 O 19 12 1.9"),),
    "mute": (SPEAKER, ("line", "M17 9.5 L22 14.5 M22 9.5 L17 14.5")),
    "sound": (SPEAKER, ("line", "A 13 12 4.2 -48 96 A 13 12 8 -48 96")),
    "play": (("fill", "M7 4.2 L19.5 12 L7 19.8 Z"),),
    "pause": (("fill", "R 6 4.5 4 15 1 R 14 4.5 4 15 1"),),
    "rewind": (("fill", "M12 5.5 V18.5 L2.5 12 Z M21.5 5.5 V18.5 L12 12 Z"),),
    "forward": (("fill", "M12 5.5 V18.5 L21.5 12 Z M2.5 5.5 V18.5 L12 12 Z"),),
    "previous": (("fill", "R 4.5 5.5 2.4 13 0.8 M19.5 5.5 V18.5 L8.5 12 Z"),),
    "next": (("fill", "R 17.1 5.5 2.4 13 0.8 M4.5 5.5 V18.5 L15.5 12 Z"),),
    "keyboard": (("line", "R 2.5 6 19 12.5 2 M8 15 H16"), ("fill", "O 6.5 10 1 O 10.2 10 1 O 13.8 10 1 O 17.5 10 1")),
    "assistant": (("line", "R 9 3 6 11 3 M5.5 11 C5.5 19.5 18.5 19.5 18.5 11 M12 17.5 V21"),),
    "subtitles": (("line", "R 2.5 5 19 14 2 M6 15 H12 M15 15 H18 M6 11.3 H9 M12 11.3 H18"),),
    "touchpad": (("line", "R 4 3.5 16 17 2.5 M4 15 H20 M12 15 V20.5"),),
    "screen": (("line", "R 2.5 4.5 19 12.5 1.8 M8 20.5 H16 M12 17 V20.5"),),
    "settings": (("line", "M3 7 H12 M18 7 H21 M3 17 H6 M12 17 H21 O 15 7 2.8 O 9 17 2.8"),),
    "send": (("line", "M3.5 11 L20.5 3.5 L14.5 20.5 L11 13.5 Z M11 13.5 L20.5 3.5"),),
    "folder": (("line", "M2.8 5.5 H9.5 L11.5 8.2 H21.2 V19 H2.8 Z"),),
    "scenes": (("line", "M12 3 L14.3 9.7 L21 12 L14.3 14.3 L12 21 L9.7 14.3 L3 12 L9.7 9.7 Z"),),
    "info": (("line", "O 12 12 8.8 M12 11 V16.5"), ("fill", "O 12 7.6 1.25")),
    "timer": (CLOCK,),
    "moon": (("line", "M10 3.5 C3.5 6 2 13 6.5 17.5 C11 22 18 20.5 20.5 14 C13.5 16 8 10.5 10 3.5 Z"),),
    "sun": (("line", "O 12 12 4.2 M12 2.5 V4.5 M12 19.5 V21.5 M2.5 12 H4.5 M19.5 12 H21.5 M5.3 5.3 L6.7 6.7 "
                     "M17.3 17.3 L18.7 18.7 M5.3 18.7 L6.7 17.3 M17.3 6.7 L18.7 5.3"),),
    "camera": (("line", "M3 7.5 H7.5 L9 5 H15 L16.5 7.5 H21 V19 H3 Z O 12 13 3.4"),),
    "memory": (("line", "R 6 6 12 12 1.5 M9.5 3 V6 M14.5 3 V6 M9.5 18 V21 M14.5 18 V21 "
                        "M3 9.5 H6 M3 14.5 H6 M18 9.5 H21 M18 14.5 H21"),),
    "refresh": (("line", "A 12 12 8 60 290 M16.4 1.8 V5.4 H20"),),
    "restart": (("line", "A 12 12 8 120 -290 M7.6 1.8 V5.4 H4"),),
    "open": (("line", "M10 4 H4 V20 H20 V14 M14 4 H20 V10 M20 4 L11 13"),),
    "check": (("line", "M5 12.5 L10 17.5 L19.5 7"),),
    "close": (("line", "M5.5 5.5 L18.5 18.5 M18.5 5.5 L5.5 18.5"),),
    "eye": (("line", "M2.5 12 C7 4.5 17 4.5 21.5 12 C17 19.5 7 19.5 2.5 12 Z O 12 12 3"),),
    "eye-off": (("line", "M2.5 12 C7 4.5 17 4.5 21.5 12 C17 19.5 7 19.5 2.5 12 Z O 12 12 3 M4 20 L20 4"),),
    "star": (("line", "M12 3.2 L14.7 9 L21 9.7 L16.3 14 L17.6 20.3 L12 17.1 L6.4 20.3 L7.7 14 L3 9.7 L9.3 9 Z"),),
    "pencil": (("line", "M4 20 L5 15.5 L16.5 4 L20 7.5 L8.5 19 Z M14 6.5 L17.5 10"),),
    "copy": (("line", "R 8 8 12.5 12.5 2 M16 4 H5.5 C4.5 4 4 4.5 4 5.5 V16"),),
    "link": (("line", "M10 14 L14 10 M11 7.5 L13.5 5 C17 1.8 22.2 7 19 10.5 L16.5 13 "
                      "M13 16.5 L10.5 19 C7 22.2 1.8 17 5 13.5 L7.5 11"),),
    "list": (("line", "M3.5 6 H20.5 M3.5 11.5 H11 M3.5 17 H11"), ("fill", "M14.5 11 L21.5 15.2 L14.5 19.4 Z")),
    "trash": (("line", "M4 6.5 H20 M9 6.5 V4 H15 V6.5 M6 6.5 L7 20.5 H17 L18 6.5 M10 10.5 V16.5 M14 10.5 V16.5"),),
    "erase": (("line", "M8 5.5 H21 V18.5 H8 L2.5 12 Z M12 9.5 L17 14.5 M17 9.5 L12 14.5"),),
}
_paths = {}


def _path(text):
    path, words = QPainterPath(), text.split()
    # "M10.2" and "M 10.2" are the same.
    words = [part for word in words for part in ((word[0], word[1:]) if word[0].isalpha() and word[1:] else (word,))]
    index, command = 0, ""

    def take(count):
        nonlocal index
        numbers = [float(word) for word in words[index:index + count]]
        index += count
        return numbers
    while index < len(words):
        if words[index].isalpha():
            command = words[index]
            index += 1
        here = path.currentPosition()
        if command == "M":
            path.moveTo(*take(2))
        elif command == "L":
            path.lineTo(*take(2))
        elif command == "H":
            path.lineTo(take(1)[0], here.y())
        elif command == "V":
            path.lineTo(here.x(), take(1)[0])
        elif command == "C":
            path.cubicTo(*take(6))
        elif command == "O":
            x, y, radius = take(3)
            path.addEllipse(QPointF(x, y), radius, radius)
        elif command == "R":
            x, y, width, height, radius = take(5)
            path.addRoundedRect(x, y, width, height, radius, radius)
        elif command == "A":
            x, y, radius, start, sweep = take(5)
            box = QRectF(x - radius, y - radius, 2 * radius, 2 * radius)
            path.arcMoveTo(box, start)
            path.arcTo(box, start, sweep)
        elif command == "Z":
            path.closeSubpath()
        else:
            raise ValueError(f"Unknown command in an icon: {command}")
    return path


def draw_icon(painter, name, center, size, ink):
    """Draw an icon around a point."""
    if name not in _paths:
        _paths[name] = [(kind, _path(text)) for kind, text in ICONS[name]]
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(center.x() - size / 2, center.y() - size / 2)
    painter.scale(size / 24, size / 24)
    for kind, path in _paths[name]:
        # The thin outline around filled shapes rounds their corners a little.
        painter.setPen(QPen(ink, 2 if kind == "line" else 0.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(ink if kind == "fill" else Qt.NoBrush)
        painter.drawPath(path)
    painter.restore()


def icon(name, size=18):
    """The same icon for menus."""
    pixmap = QPixmap(QSize(size, size) * 3)
    pixmap.setDevicePixelRatio(3)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    draw_icon(painter, name, QPointF(size / 2, size / 2), size, color("ink"))
    painter.end()
    return QIcon(pixmap)


# ---------- Buttons ----------
class Button(QPushButton):
    def __init__(self, text, action, kind="", tip="", repeat=False, size=None):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)  # The arrow keys belong to the TV.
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


class DrawnButton(Button):
    """A button that paints itself. The icon can change; the color is a name from LOOKS."""

    def __init__(self, icon_name, text, action, tip="", ink="ink", **more):
        super().__init__(text, action, tip=tip or text, **more)
        self.icon_name, self.ink = icon_name, ink
        self.setAttribute(Qt.WA_Hover)

    def set_icon(self, name):
        if name != self.icon_name:
            self.icon_name = name
            self.update()

    def fill(self, normal):
        if not self.isEnabled():
            return color(normal)
        return color("down" if self.isDown() else "on" if self.isChecked() else
                     "hover" if self.underMouse() else normal)

    def pen(self):
        return color(self.ink if self.isEnabled() else "off")

    def sizeHint(self):
        return self.minimumSize()  # Text and style sheets don't decide the size of a drawn button.

    def caption(self, painter, box, size):
        font = self.font()
        font.setPixelSize(max(9, round(size)))
        painter.setFont(font)
        painter.setPen(color("muted" if self.isEnabled() else "off"))
        painter.drawText(box, Qt.AlignCenter, painter.fontMetrics().elidedText(
            self.text(), Qt.ElideRight, int(box.width())))


class Cell(DrawnButton):
    """A flat cell with an icon above its name."""

    def __init__(self, icon_name, text, action, tip="", height=70, **more):
        super().__init__(icon_name, text, action, tip, **more)
        self.setFixedHeight(height)
        self.setMinimumWidth(40)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.fill("bg"))
        small = self.height() < 66
        size, middle = (19 if small else 25), self.width() / 2
        draw_icon(painter, self.icon_name, QPointF(middle, self.height() * 0.38), size, self.pen())
        self.caption(painter, QRectF(3, self.height() * 0.62, self.width() - 6, self.height() * 0.3), 11 if small else 12.5)


class Cells(QFrame):
    """Cells in rows, with thin lines between them."""

    def __init__(self, cells, columns, below=True):
        super().__init__(objectName="cells")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 1, 0, 1 if below else 0)
        grid.setSpacing(1)
        for index, cell in enumerate(cells):
            grid.addWidget(cell, index // columns, index % columns)
        for column in range(columns):
            grid.setColumnStretch(column, 1)


class IconButton(DrawnButton):
    """A round button with only an icon. strong = dark, for the main action."""

    def __init__(self, icon_name, action, tip, size=34, strong=False, **more):
        super().__init__(icon_name, "", action, tip, **more)
        self.strong = strong
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        ink = self.pen()
        if self.strong:
            painter.setBrush(color("strong_hover" if self.underMouse() else "strong"))
            painter.drawEllipse(self.rect())
            ink = color("on_strong")
        elif self.isEnabled() and (self.isDown() or self.underMouse()):
            painter.setBrush(self.fill("hover"))
            painter.drawEllipse(self.rect())
        draw_icon(painter, self.icon_name, QRectF(self.rect()).center(), self.width() * 0.52, ink)


class Key(DrawnButton):
    """A round key, with its name below it when it has an icon and inside it when it has none."""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.fill("key"))
        side = self.width() if self.icon_name is None else self.height() * 0.72
        circle = QRectF((self.width() - side) / 2, 0, side, side)
        painter.drawEllipse(circle)
        if self.icon_name is None:
            font = self.font()
            font.setPixelSize(round(side * 0.36))
            painter.setFont(font)
            painter.setPen(self.pen())
            painter.drawText(circle, Qt.AlignCenter, self.text())
        else:
            draw_icon(painter, self.icon_name, circle.center(), side * 0.4, self.pen())
            self.caption(painter, QRectF(0, side, self.width(), self.height() - side), side * 0.21)


class PillHalf(DrawnButton):
    def __init__(self, icon_name, action, tip, top):
        super().__init__(icon_name, "", action, tip, repeat=True)
        self.top = top

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        if self.isDown() or self.underMouse():
            painter.setBrush(self.fill("key"))
            painter.setClipRect(self.rect())
            radius = self.width() / 2  # The rest of the pill lies outside this half.
            box = QRectF(self.rect()).adjusted(0, 0 if self.top else -2 * radius, 0, 2 * radius if self.top else 0)
            painter.drawRoundedRect(box, radius, radius)
        draw_icon(painter, self.icon_name, QPointF(self.width() / 2, self.height() * (0.48 if self.top else 0.52)),
                  self.width() * 0.45, self.pen())


class Pill(QWidget):
    """A tall key with two ends, such as volume up and down."""

    def __init__(self, text, top, bottom, on_wheel=None):
        super().__init__()
        self.text, self.value, self.on_wheel, self.turned = text, "", on_wheel, 0
        self.halves = [PillHalf(*top, True), PillHalf(*bottom, False)]
        for half in self.halves:
            half.setParent(self)

    def set_value(self, value):
        if value != self.value:
            self.value = value
            self.update()

    def resizeEvent(self, event):
        end = round(self.height() * 0.4)
        self.halves[0].setGeometry(0, 0, self.width(), end)
        self.halves[1].setGeometry(0, self.height() - end, self.width(), end)

    def wheelEvent(self, event):
        """One step for each notch of a mouse wheel, not for every tiny move of a trackpad."""
        if not self.on_wheel:
            return
        self.turned += event.angleDelta().y()
        while abs(self.turned) >= 120:
            step = 1 if self.turned > 0 else -1
            self.turned -= step * 120
            self.on_wheel(step)
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color("key"))
        painter.drawRoundedRect(self.rect(), self.width() / 2, self.width() / 2)
        font = self.font()
        font.setPixelSize(max(9, round(self.width() * 0.165)))
        painter.setFont(font)
        painter.setPen(color("muted"))
        middle = QRectF(self.rect())
        if self.value:
            painter.drawText(middle.adjusted(0, -font.pixelSize() * 1.35, 0, 0), Qt.AlignCenter, self.text)
            painter.setPen(color("ink"))
            painter.drawText(middle.adjusted(0, font.pixelSize() * 1.35, 0, 0), Qt.AlignCenter, self.value)
        else:
            painter.drawText(middle, Qt.AlignCenter, self.text)


class RingPart(Button):
    """One direction of the ring, or OK. The ring paints it; this only takes the clicks."""

    def __init__(self, name, action, tip, repeat):
        super().__init__("", action, tip=tip, repeat=repeat)
        self.name = name
        self.setAttribute(Qt.WA_Hover)

    def paintEvent(self, event):
        pass

    def event(self, event):
        result = super().event(event)
        if self.parentWidget() and event.type() in (
                event.Type.HoverEnter, event.Type.HoverLeave, event.Type.MouseButtonPress,
                event.Type.MouseButtonRelease, event.Type.MouseMove):
            self.parentWidget().update()
        return result


class Ring(QWidget):
    """The big round key: four directions around OK."""
    INNER = 60 / 146
    PARTS = {"up": 45, "left": 135, "down": 225, "right": 315}  # Where each quarter starts, in degrees

    def __init__(self, on_key):
        super().__init__()
        self.parts = {name: RingPart(name, lambda n=name: on_key(n), name.capitalize() + " (hold to repeat)", True)
                      for name in self.PARTS}
        self.parts["ok"] = RingPart("ok", lambda: on_key("ok"), "OK (Enter)", False)
        for part in self.parts.values():
            part.setParent(self)

    def shape(self, name):
        side = min(self.width(), self.height())
        outer = QRectF(1, 1, side - 2, side - 2)
        inset = side / 2 * (1 - self.INNER)
        inner = outer.adjusted(inset, inset, -inset, -inset)
        path = QPainterPath()
        if name == "ok":
            path.addEllipse(inner)
        else:
            start = self.PARTS[name]
            path.arcMoveTo(outer, start)
            path.arcTo(outer, start, 90)
            path.arcTo(inner, start + 90, -90)
            path.closeSubpath()
        return path

    def resizeEvent(self, event):
        self.setMask(QRegion(self.rect(), QRegion.Ellipse))  # The corners belong to the keys around it.
        for name, part in self.parts.items():
            part.setGeometry(self.rect())
            part.setMask(QRegion(self.shape(name).toFillPolygon().toPolygon()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height())
        painter.setPen(Qt.NoPen)
        for name, part in self.parts.items():
            if part.isDown() or part.underMouse():
                painter.setBrush(color("down" if part.isDown() else "key"))
                painter.drawPath(self.shape(name))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(color("down"), 1))
        inset = side / 2 * (1 - self.INNER)
        outer = QRectF(1, 1, side - 2, side - 2)
        painter.drawEllipse(outer)
        painter.drawEllipse(outer.adjusted(inset, inset, -inset, -inset))
        center, reach = outer.center(), side / 2 * 0.65
        for name, x, y in (("up", 0, -1), ("down", 0, 1), ("left", -1, 0), ("right", 1, 0)):
            draw_icon(painter, "go-" + name, center + QPointF(x * reach, y * reach), side * 0.1, color("ink"))
        font = self.font()
        font.setPixelSize(max(12, round(side * 0.085)))
        painter.setFont(font)
        painter.setPen(color("ink"))
        painter.drawText(outer, Qt.AlignCenter, "OK")


class Line(QLabel):
    """One line of text. When it is too long it ends in "…", and the tooltip has all of it."""

    def __init__(self, text, **more):
        super().__init__("", **more)
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.full = ""
        self.setText(text)

    def setText(self, text):
        self.full = " ".join(text.split())
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        self.ensurePolished()
        shown = self.fontMetrics().elidedText(self.full, Qt.ElideRight, self.width())
        super().setText(shown)
        self.setToolTip(self.full if shown != self.full else "")


class Choice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        draw_icon(QPainter(self), "down", QPointF(self.width() - 17, self.height() / 2), 14,
                  color("muted" if self.isEnabled() else "off"))


class Number(QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter, ink = QPainter(self), color("muted" if self.isEnabled() else "off")
        draw_icon(painter, "up", QPointF(self.width() - 15, self.height() * 0.34), 12, ink)
        draw_icon(painter, "down", QPointF(self.width() - 15, self.height() * 0.66), 12, ink)


class Check(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            box = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, self)
            draw_icon(QPainter(self), "check", QRectF(box).center(), 14, color("on_strong" if self.isEnabled() else "off"))


class Touchpad(QFrame):
    """Tap = OK, swipe = one step, long swipe = several steps, right-click = Back."""

    def __init__(self, on_key):
        super().__init__()
        self.on_key = on_key
        self.start = None
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Touchpad")
        hint = QLabel("Swipe to move\nClick for OK\nRight-click for Back", objectName="muted")
        hint.setAlignment(Qt.AlignCenter)
        QHBoxLayout(self).addWidget(hint)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(color("down"), 1))
        painter.setBrush(color("key"))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 28, 28)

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


class NumberPad(QWidget):
    def __init__(self, on_key):
        super().__init__()
        self.keys = [Key(None, digit, lambda d=digit: on_key(d), f"Number {digit}") for digit in "1234567890"]
        for key in self.keys:
            key.setParent(self)

    def resizeEvent(self, event):
        side = min(self.width() / 3.5, self.height() / 4.3)
        across, down = side * 1.25, (self.height() - side) / 3
        for index, key in enumerate(self.keys):
            line, column = divmod(index, 3) if index < 9 else (3, 1)
            key.setGeometry(round(self.width() / 2 + (column - 1) * across - side / 2), round(line * down),
                            round(side), round(side))


class RemoteArea(QWidget):
    """The keys at their places, growing and shrinking with the window. In a low window they move apart to fill it."""
    SIZE = QSize(506, 612)  # The drawing all the places below belong to

    def __init__(self):
        super().__init__()
        self.places = []
        self.setMinimumSize(320, 300)

    def add(self, widget, x, y, width, height):
        widget.setParent(self)
        self.places.append((widget, QRect(x, y, width, height)))
        return widget

    def resizeEvent(self, event):
        scale = min(self.width() / self.SIZE.width(), self.height() / self.SIZE.height(), 1.25)
        apart = min(self.width() / self.SIZE.width(), scale * 1.35)
        top = (self.height() - self.SIZE.height() * scale) / 2
        for widget, place in self.places:
            width, height = round(place.width() * scale), round(place.height() * scale)
            middle = self.width() / 2 + (place.x() + place.width() / 2 - self.SIZE.width() / 2) * apart
            widget.setGeometry(round(middle - width / 2), round(top + place.y() * scale), width, height)


class Strip(QWidget):
    """Buttons in one line. Those that don't fit are left out."""

    def __init__(self):
        super().__init__()
        self.buttons = []
        self.setFixedHeight(34)

    def fill(self, buttons):
        for button in self.buttons:
            button.hide()
            button.deleteLater()
        self.buttons = buttons
        for button in buttons:
            button.setParent(self)
        self.arrange()

    def resizeEvent(self, event):
        self.arrange()

    def arrange(self):
        gap, used, shown = 7, 0, []
        for button in self.buttons:
            width = button.sizeHint().width()
            if used + width > self.width():
                break
            shown.append((button, width))
            used += width + gap
        spare = max(0, (self.width() - used + gap) // 2)
        for button in self.buttons:
            button.setVisible(any(button is one for one, _ in shown))
        for button, width in shown:
            button.setGeometry(spare, 1, width, self.height() - 2)
            spare += width + gap
