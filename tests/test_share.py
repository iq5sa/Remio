import http.client
import os
import socket
import time

import pytest

from jood_tv_core import local_ip
from jood_tv_share import Share, episode, find_subtitle

pytestmark = pytest.mark.skipif(not local_ip() or local_ip().startswith("127."), reason="needs a network")


@pytest.fixture
def share(library, config):
    running = Share(str(library), config).start()
    yield running
    running.stop()


def get(share, path, method="GET", **headers):
    connection = http.client.HTTPConnection(share.base[7:], timeout=8)
    connection.putrequest(method, path, skip_accept_encoding=True)
    for name, value in headers.items():
        connection.putheader(name, value)
    connection.endheaders()
    answer = connection.getresponse()
    body = answer.read()
    connection.close()
    return answer.status, dict(answer.getheaders()), body


def path(share, name):
    return share.link(name)[len(share.base):]


def test_serves_only_media(share, library):
    assert share.files() == ["big.mkv", "it's 100% #1 & fun?.mp4", "Season 1/Show S01E02.mp4",
                             "Season 1/Show S01E10.mp4", "فيلم.mp4"]
    for name in share.files():
        status, _, body = get(share, path(share, name))
        assert status == 200 and body == (library / name).read_bytes()


def test_ranges(share, library):
    data, link = (library / "big.mkv").read_bytes(), path(share, "big.mkv")
    status, headers, body = get(share, link, Range="bytes=1000-1999")
    assert status == 206 and body == data[1000:2000] and headers["Content-Range"] == f"bytes 1000-1999/{len(data)}"
    assert get(share, link, Range="bytes=2999000-")[2] == data[2999000:]
    assert get(share, link, Range="bytes=-500")[2] == data[-500:]
    assert get(share, link, Range=f"bytes={len(data)}-")[0] == 416
    status, headers, body = get(share, link, "HEAD")
    assert status == 200 and headers["Content-Length"] == str(len(data)) and not body


def test_private_files_stay_private(share):
    folder, one = share.code(), share.code("big.mkv")
    for bad in ("/big.mkv", "/", f"/{'0' * 20}/big.mkv", f"/{one}/Season%201/Show%20S01E02.mp4", f"/{one}/",
                f"/{folder}/../outside.mp4", f"/{folder}/%2e%2e/outside.mp4", f"/{folder}/..%2foutside.mp4",
                f"/{folder}//etc/hosts", f"/{folder}/link.mp4", f"/{folder}/passwords.txt", f"/{folder}/.env",
                f"/{folder}/passwords.srt", f"/{folder}/.hidden/h.mp4", f"/{folder}/Season%201",
                f"/{folder}/big.mkv%00", f"/{folder}/%ff%fe.mp4"):
        status, _, body = get(share, bad)
        assert status == 404 and b"private" not in body, bad


def test_pages(share):
    status, _, page = get(share, f"/{share.code()}/")
    assert status == 200 and "فيلم" in page.decode() and b"passwords" not in page and b"&amp; fun" in page
    playlist = get(share, f"/{share.code()}/playlist.m3u8")[2].decode()
    assert playlist.startswith("#EXTM3U") and playlist.count(share.base) == 5


def test_subtitles(share, library):
    assert os.path.basename(find_subtitle(library / "Season 1/Show S01E02.mp4")) == "Show.S01E02.1080p.ar.srt"
    assert not find_subtitle(library / "Season 1/Show S01E10.mp4")
    assert episode("A Show S01E03.mp4") == episode("A.Show.S01E03.Episode.3.1080p.WEB-DL.ar.srt")
    # Just Player asks for the video's own name with .srt, using the video's code.
    beside = path(share, "Season 1/Show S01E02.mp4")[:-4]
    assert get(share, beside + ".srt")[2] == b"subtitle"
    assert get(share, beside + ".ass")[0] == 404
    assert get(share, path(share, "Season 1/Show S01E10.mp4")[:-4] + ".srt")[0] == 404


def test_stopping_cuts_streams(share, library, config):
    host, port = share.base[7:].split(":")
    viewer = socket.create_connection((host, int(port)))
    viewer.sendall(f"GET {path(share, 'big.mkv')} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
    viewer.recv(1000)
    time.sleep(0.2)
    assert share.streaming
    code = share.code()
    share.stop()
    time.sleep(0.3)
    assert not share.streaming
    with pytest.raises(OSError):
        socket.create_connection((host, int(port)), 1)
    viewer.close()
    assert Share(str(library), config).code() == code  # Links still work next time.


def test_links_to_hidden_files_stay_private(share, library):
    (library / "visible.mp4").symlink_to(library / ".hidden/h.mp4")
    (library / "shown.mp4").symlink_to(library / "big.mkv")  # A link to a shared file is fine.
    assert "visible.mp4" not in share.files() and "shown.mp4" in share.files()
    assert get(share, f"/{share.code()}/visible.mp4")[0] == 404
    assert get(share, path(share, "shown.mp4"))[0] == 200
