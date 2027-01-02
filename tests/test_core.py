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


@pytest.fixture
def vlc(tv, monkeypatch, tmp_path):
    """The real VLC code on the pretend TV, with nothing copied anywhere."""
    pushed = []
    monkeypatch.setattr(core, "adb", lambda *args, **options: pushed.append([str(a) for a in args]) or "")
    monkeypatch.setattr(core, "LAST_LINK", tmp_path / "state" / "last")
    shell = tv.shell
    tv.reply = "Starting: Intent\nStatus: ok"
    tv.shell = lambda command, timeout=0: (shell(command), tv.reply)[1] if "am start" in command else shell(command)
    tv.pushed = pushed
    return tv


def test_vlc_link_and_subtitle(vlc, tmp_path):
    subtitle = tmp_path / "it's.SRT"
    subtitle.write_text("x")
    core.Tv.play_in_vlc(vlc, " http://a/it's.mp4?x=1&y=2 ", str(subtitle))
    assert vlc.pushed == [["push", str(subtitle), "/sdcard/Download/tvvlc/subtitle.srt"]]
    assert vlc.commands[-1] == (
        "am force-stop org.videolan.vlc; sleep 1; am start -W -a android.intent.action.VIEW "
        """-d 'http://a/it'"'"'s.mp4?x=1&y=2' -t 'video/*' -p org.videolan.vlc --ez from_start true """
        "--es subtitles_location /sdcard/Download/tvvlc/subtitle.srt 2>&1")
    assert core.LAST_LINK.read_text() == "http://a/it's.mp4?x=1&y=2\n/sdcard/Download/tvvlc/subtitle.srt\n"
    assert core.LAST_LINK.stat().st_mode & 0o777 == 0o600  # Links can hold private codes.


def test_vlc_problems_are_explained(vlc, tmp_path):
    (tmp_path / "a.txt").write_text("x")
    for link, subtitle, reason in (("movie.mp4", "", "full link"), ("http://a/b", "/no/such.srt", "No such"),
                                   ("http://a/b", str(tmp_path / "a.txt"), "not a subtitle")):
        with pytest.raises(core.TvError, match=reason):
            core.Tv.play_in_vlc(vlc, link, subtitle)
    assert not vlc.commands and not vlc.pushed
    vlc.reply = "Error: Activity not started, unable to resolve Intent { x }"
    with pytest.raises(core.TvError, match="not installed"):
        core.Tv.play_in_vlc(vlc, "http://a/b")
    vlc.off.add(core.VLC)
    with pytest.raises(core.TvError, match="hidden on this TV"):
        core.Tv.play_in_vlc(vlc, "http://a/b")
    vlc.reply = "Starting: Intent\nStatus: timeout"
    with pytest.raises(core.TvError, match="did not open"):
        core.Tv.play_in_vlc(vlc, "http://a/b")
    assert not core.LAST_LINK.exists()


def test_mirroring_an_iphone(tv):
    assert tv.open_receiver() == ""  # Without a receiver, the TV only shows where to get one.
    assert "details?id=io.github.jqssun.airplay" in tv.commands[-1] and "-p com.android.vending" in tv.commands[-1]
    tv.added = {core.AIRPLAY_RECEIVER: ".MainActivity"}
    assert tv.open_receiver() == core.AIRPLAY_RECEIVER
    tv.added["com.realtek.airplay2"] = ".Main"  # The TV's own one wins.
    assert tv.open_receiver() == "com.realtek.airplay2"
    assert tv.commands[-2:] == ["input keyevent 224", "am start -n com.realtek.airplay2/.Main 2>&1"]
    del tv.added[core.AIRPLAY_RECEIVER]
    tv.hide_app("com.realtek.airplay2")
    with pytest.raises(core.TvError, match="AirPlay is hidden on this TV"):
        tv.open_receiver()


def test_iphone_command(tv, config, monkeypatch, capsys):
    monkeypatch.setattr(core, "Config", lambda: config)
    monkeypatch.setattr(core, "Tv", lambda serial, config: tv)
    monkeypatch.setattr(core, "pick_device", lambda config: tv.serial)
    assert core.main(["iphone"]) == 0
    assert capsys.readouterr().out.startswith("No AirPlay app was found")
    tv.added = {"com.realtek.airplay2": ".Main"}
    assert core.main(["iphone"]) == 0
    assert capsys.readouterr().out.startswith("Opened AirPlay on the TV. On the iPhone, open Control Center")


def test_version(capsys):
    assert core.main(["--version"]) == 0
    assert capsys.readouterr().out == f"Jood TV Remote {core.VERSION}\n"


def test_missing_adb_is_explained(monkeypatch, tmp_path):
    monkeypatch.setattr(core.shutil, "which", lambda name: None)
    monkeypatch.setattr(core.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(core.Path, "exists", lambda self: False)
    for system, hint in (("darwin", "brew install"), ("linux", "apt install adb")):
        monkeypatch.setattr(core.sys, "platform", system)
        with pytest.raises(core.TvError, match=hint):
            core.find_adb()


def test_settings_are_private(tmp_path):
    """They hold the secret behind the share links, so other users of this computer can't read them."""
    path = tmp_path / "config.json"
    path.write_text("{}")
    path.chmod(0o644)  # As older versions left it
    config = core.Config(path)
    config.set("player", "just")
    assert path.stat().st_mode & 0o777 == 0o600
    assert [entry.name for entry in tmp_path.iterdir()] == ["config.json"]
