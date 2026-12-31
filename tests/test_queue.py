import time

import pytest

import jood_tv_core as core

FILES = ["1.mp4", "2.mkv", "3.mp4"]
LINKS = [f"http://mac/{name}" for name in FILES]


class Share:
    link = staticmethod(lambda name: f"http://mac/{name}")


@pytest.fixture
def play(tv, monkeypatch):
    monkeypatch.setattr(core.PlayQueue, "POLL", 0.03)
    monkeypatch.setattr(core.PlayQueue, "PATIENCE", 0.3)

    def start(names=FILES):
        notes = []
        queue = core.PlayQueue(tv, Share, names, lambda text, error: notes.append((text, error))).start()
        wait(lambda: notes)
        return queue, notes
    return start


def wait(ready, seconds=4):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        time.sleep(0.01)
    return bool(ready())


def finish_each(tv, queue):
    """Every video that starts also ends, until the queue is done."""
    def step():
        if tv.state:
            tv.state = "STOPPED"
        time.sleep(0.05)
        return not queue.active
    return wait(step, 6)


def test_plays_everything_in_order(tv, play):
    queue, notes = play()
    assert finish_each(tv, queue)
    assert tv.started == LINKS
    assert notes[1] == ("Playing 2 of 3 in Just Player: 2.mkv", False)
    assert notes[-1] == ("Played the whole folder", False)


def test_next_and_previous(tv, play):
    queue, _ = play()
    assert not queue.skip(-1)
    for step, count in ((1, 2), (1, 3)):
        assert queue.skip(step) and wait(lambda: len(tv.started) == count and not queue.step)
    assert not queue.skip(1)
    assert queue.skip(-1) and wait(lambda: len(tv.started) == 4)
    assert tv.started == [LINKS[0], LINKS[1], LINKS[2], LINKS[1]]
    queue.stop()


def test_stops_when_the_player_is_closed_or_the_tv_sleeps(tv, play):
    for change in ({"app": "home"}, {"awake": False}):
        queue, notes = play()
        time.sleep(0.1)
        tv.state = ""
        vars(tv).update(change)
        assert wait(lambda: not queue.active)
        assert "was closed" in notes[-1][0] and not notes[-1][1]
        tv.awake = True


def test_a_long_pause_waits(tv, play):
    queue, notes = play()
    tv.state = "PAUSED"
    time.sleep(0.6)
    assert queue.active and len(tv.started) == 1
    queue.stop()
    time.sleep(0.1)
    assert len(notes) == 1  # Stopping is quiet.


def test_network_drops(tv, play):
    queue, notes = play()
    tv.offline = True
    time.sleep(0.12)
    tv.offline = False
    assert finish_each(tv, queue) and tv.started == LINKS
    queue, notes = play()
    tv.offline = True
    assert wait(lambda: not queue.active) and notes[-1][1] and "can't be reached" in notes[-1][0]


def test_unplayable_files(tv, play):
    tv.unplayable = ("2.mkv",)
    queue, _ = play()
    assert finish_each(tv, queue) and tv.started == LINKS
    tv.started.clear()
    tv.unplayable = ("mac/",)
    queue, notes = play([*FILES, "4.mp4"])
    assert wait(lambda: not queue.active)
    assert len(tv.started) == 3 and "3 files in a row" in notes[-1][0]


def test_wmv_is_left_out(tv, play):
    queue, notes = play(["a.WMV", *FILES])
    assert "1 WMV/WMA left out" in notes[0][0]
    queue.stop()
    with pytest.raises(core.TvError, match="Choose VLC"):
        core.PlayQueue(tv, Share, ["a.wmv"], None)


def test_unexpected_problem_is_reported(tv, play):
    queue, notes = play()
    tv.status = lambda: 1 / 0
    assert wait(lambda: not queue.active) and notes[-1][1] and "ZeroDivisionError" in notes[-1][0]
