import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt
from PySide6.QtGui import QRawFont
from PySide6.QtWidgets import QApplication

import jood_tv_core as core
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
    source = open(app.__file__, encoding="utf-8").read()
    used = {character for character in source if ord(character) > 0x2100}
    assert font.isValid() and used
    assert not [f"{character} {ord(character):X}" for character in used if not font.supportsCharacter(ord(character))]
