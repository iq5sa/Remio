import pytest

import jood_tv_core as core
from conftest import HOME


def test_status_lists_every_player(tv):
    tv.app, tv.state = core.JUST, "PLAYING"
    status = tv.status()
    assert status["app"] == core.JUST and status["awake"]
    assert status["media"]["package"] == core.JUST
    assert status["sessions"] == {core.JUST: "PLAYING", core.VLC: "STOPPED"}


def test_status_without_answers():
    status = core.parse_status("")
    assert status["media"] is None and status["sessions"] == {} and status["timer"] is None


def test_hide_and_show(tv):
    assert list(tv.apps(hidden=True)) == ["com.example.off"]  # The one without an icon is left out.
    tv.hide_app("to.sflix.app")
    assert "to.sflix.app" not in tv.apps() and "to.sflix.app" in tv.apps(hidden=True)
    assert tv.match_app("sflix", hidden=True) == "to.sflix.app"
    with pytest.raises(core.TvError, match="hidden. Show it first"):
        tv.match_app("sflix")
    with pytest.raises(core.TvError, match="hidden on this TV"):
        tv.launch("to.sflix.app")
    tv.show_app("to.sflix.app")
    assert "to.sflix.app" in tv.apps()
    with pytest.raises(core.TvError, match="not hidden"):
        tv.match_app("sflix", hidden=True)


@pytest.mark.parametrize("package", [HOME, *sorted(core.KEEP_SHOWN)])
def test_needed_apps_cannot_be_hidden(tv, package):
    with pytest.raises(core.TvError, match="can't be hidden"):
        tv.hide_app(package)
    assert not any("disable-user" in command for command in tv.commands)


def test_refused_hide_is_reported(tv):
    tv.refusal = "Error: java.lang.SecurityException: no"
    with pytest.raises(core.TvError, match="did not hide.*SecurityException"):
        tv.hide_app("to.sflix.app")


def test_just_player_command_quotes_everything(tv):
    tv.play_link("http://a/it's.mp4?x=1&y=2", title="It's $HOME", shared=True, player="just")
    assert tv.commands[-1] == (
        "am force-stop com.brouken.player; am start -n com.brouken.player/.PlayerActivity "
        """-a android.intent.action.VIEW -d 'http://a/it'"'"'s.mp4?x=1&y=2' -t 'video/*' """
        """--es title 'It'"'"'s $HOME' 2>&1""")


@pytest.mark.parametrize("state,leaves", [
    ("PLAYING", True), ("PAUSED", True), ("BUFFERING", True), ("STOPPED", False), ("", False)])
def test_just_player_keeps_your_place(tv, state, leaves):
    """It saves the position when you leave it, so go Home before closing it mid-video."""
    tv.state = state
    tv.play_in_just("http://a/b.mp4")
    assert tv.commands[-1].startswith("input keyevent 3; sleep 1; ") is leaves


def test_just_player_limits_are_explained(tv, monkeypatch):
    monkeypatch.setattr(core, "trusted_https", lambda url: False)
    for link, subtitle, reason in (("http://a/b.wmv", "", "WMV"), ("https://a/b.mp4", "", "certificate"),
                                   ("http://a/b.mp4", "/tmp/s.srt", "Choose VLC")):
        with pytest.raises(core.TvError, match=reason):
            tv.play_link(link, subtitle, player="just")
    assert not tv.started
    tv.hide_app(core.JUST)
    with pytest.raises(core.TvError, match="hidden on this TV"):
        tv.play_in_just("http://a/b.mp4")


def test_player_choice_is_saved(config):
    assert config.player == "vlc"
    config.set("player", "just")
    assert core.Config(config.path).player == "just"
    config.set("player", "junk")
    assert config.player == "vlc"
