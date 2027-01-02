import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QRawFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea

import jood_tv_core as core
import jood_tv_look as look
import jood_tv_remote as app
from conftest import PretendTv


@pytest.fixture
def window(config, library, monkeypatch):
    monkeypatch.setattr(app, "Tv", PretendTv)
    monkeypatch.setattr(core, "pick_device", lambda config, preferred="": "192.168.1.50:5555")
    monkeypatch.setattr(core.PlayQueue, "POLL", 0.05)
    qt = QApplication.instance() or QApplication([])
    made = app.MainWindow(config)

    def until(ready, seconds=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not ready():
            qt.processEvents()
            time.sleep(0.005)
        return bool(ready())
    made.until = until
    made.show()
    assert until(lambda: made.tv and made.apps and made.hidden)
    yield made
    made.close()


@pytest.fixture
def sharing(window, library):
    window.share_folder.setText(str(library))
    window.start_share()
    assert window.until(lambda: window.share)
    return window


def choose(window, package):
    rows = [window.app_list.item(i) for i in range(window.app_list.count())]
    window.app_list.setCurrentItem(next(r for r in rows if r.data(Qt.UserRole) == package))


def test_hide_button_switches(window):
    choose(window, "to.sflix.app")
    assert window.hide_button.text() == "Hide"
    window.hide_button.click()
    assert window.until(lambda: window.hide_button.text() == "Show") and "to.sflix.app" in window.hidden
    window.hide_button.click()
    assert window.until(lambda: window.hide_button.text() == "Hide") and "to.sflix.app" in window.apps


def test_player_choice_is_shared_by_both_tabs(window):
    window.set_player("just")
    assert [box.currentText() for box in window.player_boxes] == ["Just Player"] * 2
    assert core.Config(window.config.path).player == "just"


def test_play_all_uses_the_chosen_player(sharing):
    window, note = sharing, sharing.feedback.text
    window.play_all_shared()
    assert window.until(lambda: window.tv.started) and window.tv.started[-1].endswith("playlist.m3u8")
    window.set_player("just")
    window.play_all_shared()
    assert window.until(lambda: "Playing 1 of 5 in Just Player" in note())
    window.tv.state = "STOPPED"
    assert window.until(lambda: "Playing 2 of 5" in note())
    window.media("next")
    assert window.until(lambda: "Playing 3 of 5" in note())
    window.play_shared()  # Playing one file ends Play all.
    assert not window.queue


def test_play_all_survives_a_short_network_drop(sharing):
    window = sharing
    window.set_player("just")
    window.play_all_shared()
    assert window.until(lambda: "Playing 1 of 5" in window.feedback.text())
    queue, before = window.queue, window.tv
    before.offline = True
    window.poll()
    assert window.until(lambda: window.tv and window.tv is not before)
    before.offline = False
    assert window.queue is queue and queue.active
    before.state = "STOPPED"
    assert window.until(lambda: "Playing 2 of 5" in window.feedback.text())
    window.connected("192.168.1.60:5555")  # Another TV
    assert not window.queue and not queue.active


def test_every_button_symbol_is_in_the_bundled_font(window):
    before = QApplication.font()
    app.add_symbols(QApplication.instance())  # As on Linux
    assert "Jood Symbols" in QApplication.font().families()
    QApplication.setFont(before)
    font = QRawFont(str(app.ASSETS / "symbols.ttf"), 16)
    source = "".join(open(module.__file__, encoding="utf-8").read() for module in (app, look))
    used = {character for character in source if ord(character) > 0x2100}
    assert font.isValid() and used
    assert not [f"{character} {ord(character):X}" for character in used if not font.supportsCharacter(ord(character))]


def keys(window):
    sent = [command[4:] for command in window.tv.commands if command.startswith("KEY ")]
    window.tv.commands.clear()
    return sent


def button(window, tip):
    return next(b for b in window.findChildren(QPushButton) if b.toolTip().startswith(tip))


def test_every_key_of_the_remote(window):
    keys(window)
    for tip, key in (("Input source", "source"), ("Menu", "menu"), ("Back (Esc)", "back"), ("Home", "home"),
                     ("Channel up", "chup"), ("Channel down", "chdown"), ("Volume up", "volup"),
                     ("Volume down", "voldown"), ("Mute", "mute"), ("Turn the TV on or off", "sleep")):
        found = button(window, tip)
        assert found.isVisible(), tip
        QTest.mouseClick(found, Qt.LeftButton)
        assert keys(window) == [key], tip


def test_the_ring_knows_where_it_was_clicked(window):
    """Real clicks at places in the window, so the parts must not cover each other or the keys around them."""
    ring, side = window.ring, window.ring.width()
    keys(window)
    for x, y, key in ((.5, .5, "ok"), (.5, .15, "up"), (.5, .85, "down"), (.15, .5, "left"), (.85, .5, "right"),
                      (.38, .17, "up"), (.17, .38, "left"), (.5, .33, "ok")):
        point = QPoint(int(side * x), int(side * y))
        target = window.childAt(ring.mapTo(window, point))
        QTest.mouseClick(target, Qt.LeftButton, pos=target.mapFrom(ring, point))
        assert keys(window) == [key], (x, y)
    for tip in ("Extra buttons", "Mute", "Channel down", "Volume down"):
        found = button(window, tip)
        assert window.childAt(found.mapTo(window, found.rect().center())) is found, tip


def test_numbers_and_touchpad_take_the_place_of_the_ring(window):
    window.numbers_button.click()
    assert window.numbers.isVisible() and not window.ring.isVisible()
    keys(window)
    for key in window.numbers.keys:
        key.click()
    assert keys(window) == [f"num{digit}" for digit in "1234567890"]
    assert [core.KEYS[f"num{digit}"] for digit in range(10)] == list(range(7, 17))  # Android's own codes
    assert "4" not in core.KEYS  # "joodtv key 4" still means key code 4, which is Back.
    window.numbers_button.click()
    assert window.ring.isVisible()
    window.go_to("extra")
    window.touch_toggle.click()
    assert window.page() == "remote" and window.touchpad.isVisible() and window.config.data["touchpad"]
    window.show_pad("touch")
    assert window.ring.isVisible() and not window.config.data["touchpad"]


def test_mirroring_an_iphone(window):
    window.go_to("device")
    window.iphone_button.click()
    assert window.until(lambda: window.iphone_hint.text() == core.IPHONE_STORE)
    window.tv.added = {"com.realtek.airplay2": ".Main"}
    window.iphone_button.click()
    assert window.until(lambda: window.iphone_hint.text() == core.IPHONE_STEPS)


def test_going_to_a_page_and_back(window):
    assert window.device_button.text() == "192.168.1.50:5555"
    menu = window.open_menu()
    names = [action.text() for action in menu.actions() if action.text()]
    assert names == ["Apps", "Type && send", "Share a folder", "Scenes", "TV details", "Choose a TV…", "Dark look"]
    menu.actions()[0].trigger()
    menu.close()
    assert window.page() == "apps" and window.device_button.text() == "Apps"
    window.back_button.click()
    assert window.page() == "remote"


def test_keyboard(window, monkeypatch):
    monkeypatch.setattr(QApplication, "activeWindow", staticmethod(lambda: window))
    keys(window)
    for key in (Qt.Key_Up, Qt.Key_Return, Qt.Key_7, Qt.Key_Escape):
        QTest.keyClick(window, key)
    assert keys(window) == ["up", "ok", "num7", "back"]
    window.go_to("scenes")
    QTest.keyClick(window, Qt.Key_Escape)  # Leaves the page first, so the TV doesn't go back too.
    assert window.page() == "remote" and not keys(window)


def test_look_is_remembered(window):
    assert look.color("bg").name() == look.LOOKS["light"]["bg"]
    window.set_look("dark")
    assert look.color("bg").name() == look.LOOKS["dark"]["bg"] and core.Config(window.config.path).data["look"] == "dark"
    window.set_look("light")
    assert set(look.LOOKS["light"]) == set(look.LOOKS["dark"])


def test_every_icon_can_be_drawn():
    for name, parts in look.ICONS.items():
        for _, text in parts:
            box = look._path(text).boundingRect()
            assert not box.isEmpty() or name == "minus", name
            assert box.left() >= 1 and box.top() >= 1 and box.right() <= 23 and box.bottom() <= 23, name


def test_player_bar_is_full_width_with_the_title_below(window):
    bar = window.now_playing
    places = [button(window, tip).mapTo(bar, QPoint(0, 0)).x() + button(window, tip).width() / 2
              for tip in ("Previous", "Back a few", "Play / pause", "Forward a few", "Next")]
    steps = [b - a for a, b in zip(places, places[1:])]
    assert max(steps) - min(steps) <= 3 and places[-1] - places[0] > 0.8 * bar.width()
    assert window.now_title.y() > window.play_button.y() + window.play_button.height() - 1
    window.now_title.setText("A very long title " * 12)
    assert window.now_title.text().endswith("…") and window.now_title.toolTip().startswith("A very long title A very")
    window.now_title.setText("Short")
    assert window.now_title.text() == "Short" and not window.now_title.toolTip()


@pytest.mark.parametrize("height", [640, 714, 715, 780])
def test_nothing_overlaps_in_a_low_window(window, height):
    window.resize(390, height)
    window.seek_row.show()  # The bar is at its tallest while something plays.
    window.until(lambda: False, 0.1)
    assert window.height() == height
    keys_end = max(b.mapTo(window, b.rect().bottomLeft()).y() for b in (window.mute_button, button(window, "Extra buttons")))
    below = window.favorites_box if window.favorites_box.isVisible() else window.now_playing
    assert keys_end <= below.mapTo(window, QPoint(0, 0)).y()
    assert window.now_playing.geometry().bottom() < height


def test_pages_fit_the_narrowest_window(window):
    window.resize(window.minimumSize())
    for name in window.page_names:
        window.go_to(name)
        window.until(lambda: False, 0.05)
        for area in window.pages.currentWidget().findChildren(QScrollArea):
            assert area.widget().width() <= area.viewport().width(), name
