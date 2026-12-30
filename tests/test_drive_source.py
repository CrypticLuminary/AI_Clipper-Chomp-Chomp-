from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import shutil
import socket

import pytest

from chomp.media import exec_checked
from chomp.streambridge.acquire import Limits, acquire
from chomp.streambridge import network
from chomp.streambridge.source import BridgeError, resolve

ID = "1ABcdEFg_hiJKlmN-opQR"
SHARE = f"https://drive.google.com/file/d/{ID}/view"
DOWNLOAD = f"https://drive.usercontent.google.com/download?id={ID}&export=download"
PERMISSION = {"rights_ref": "Synthetic authorized media", "confirmed": True}


@pytest.mark.parametrize("url", [
    SHARE + "?usp=sharing", f"https://drive.google.com/open?id={ID}",
    f"https://drive.google.com/uc?export=download&id={ID}", DOWNLOAD,
])
def test_canonical_public_drive_source(url):
    source = resolve(url)
    assert (source.platform, source.source_id, source.canonical_url) == ("google_drive", ID, SHARE)


@pytest.mark.parametrize("url", [
    f"https://drive.google.com/drive/folders/{ID}",
    f"https://docs.google.com/document/d/{ID}/edit",
    SHARE + "?resourcekey=abc", f"https://drive.google.com/open?id={ID}&id={ID}",
    f"http://drive.google.com/file/d/{ID}/view", SHARE + "#fragment",
    f"https://drive.google.com/file/d/{ID}/view/other",
    f"https://drive.google.com.evil.example/file/d/{ID}/view",
    f"https://drive.google.com/file/d/{ID}%2fother/view",
])
def test_unsupported_drive_links_do_not_resolve_as_public_files(url):
    with pytest.raises(BridgeError):
        resolve(url)


def test_drive_not_a_live_feed():
    with pytest.raises(BridgeError):
        resolve(SHARE, kind="creator_live_feed")


class Response(BytesIO):
    def __init__(self, body=b"", mime="video/mp4", status=200, location=None):
        super().__init__(body)
        self.status = status
        self.headers = {"Content-Length": str(len(body)), "Content-Type": mime}
        if location:
            self.headers["Location"] = location

    def getheader(self, key, default=None):
        return self.headers.get(key, default)

    def getheaders(self):
        return list(self.headers.items())


@pytest.fixture
def video(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg unavailable")
    path = tmp_path / "standalone.mp4"
    exec_checked(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=160x90:r=8:d=2",
                  "-f", "lavfi", "-i", "sine=duration=2", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(path)])
    return path


def test_public_drive_transfer_pins_content_and_local_original_is_copyless(video, tmp_path):
    body = video.read_bytes()
    digest = sha256(body).hexdigest()
    calls = []

    @contextmanager
    def opener(url, **kw):
        calls.append(url)
        yield Response(body), url

    root = tmp_path / "acquire"
    first = acquire(SHARE, root, opener=opener, **PERMISSION)
    second = acquire(SHARE, root, opener=opener, **PERMISSION)
    pinned = acquire(SHARE, root, expected_sha256=digest, opener=opener, **PERMISSION)
    cached = acquire(SHARE, root, expected_sha256=digest, opener=opener, **PERMISSION)
    assert calls == [DOWNLOAD] * 3
    assert first.path == second.path == pinned.path == cached.path
    assert first.method == "google_drive_public" and first.media_id == "sha256:" + digest
    assert not second.cache_hit and cached.cache_hit
    assert len(list((root / "media").glob("*.mp4"))) == 1
    local = acquire(SHARE, root, media_file=video, **PERMISSION)
    assert local.method == "creator_file" and local.path == video.resolve()
    assert calls == [DOWNLOAD] * 3


@pytest.mark.parametrize(("confirmed", "mime", "body", "limit", "code"), [
    (False, "video/mp4", b"x", 10, "permission_required"),
    (True, "text/html", b"<html>confirmation</html>", 100, "media_unavailable"),
    (True, "video/mp4", b"x" * 20, 10, "storage_limit"),
    (True, "video/mp4", b"not a real video", 100, "invalid_media"),
])
def test_drive_blocks_permission_html_and_invalid_media(tmp_path, confirmed, mime, body, limit, code):
    calls = []

    @contextmanager
    def opener(url, **_):
        calls.append(url)
        yield Response(body, mime), url

    root = tmp_path / "acquire"
    with pytest.raises(BridgeError) as error:
        acquire(SHARE, root, rights_ref=PERMISSION["rights_ref"], confirmed=confirmed,
                limits=Limits(max_bytes=limit, retries=0), opener=opener)
    assert error.value.code == code
    assert len(calls) == int(confirmed)
    if code == "media_unavailable":
        assert "select it as a local recording" in str(error.value)
    assert not list(root.glob("media/*.mp4"))


@pytest.mark.parametrize(("redirect", "expected_error"), [
    ("https://drive.google.com/uc?id=test", None),
    ("https://accounts.google.com/signin", "media_unavailable"),
    ("https://localhost/private", "unsafe_media_url"),
    ("https://drive.google.com.evil.example/private", "unsafe_media_url"),
])
def test_drive_redirects_stay_on_trusted_origins_without_credentials(monkeypatch, redirect, expected_error):
    called = []

    class HTTPS:
        def __init__(self, host, addresses, timeout):
            assert addresses == ["public"]
            called.append(host)
        def request(self, method, path, headers):
            assert method == "GET"
            assert not {k.lower() for k in headers} & {"authorization", "cookie"}
        def getresponse(self):
            return Response(status=302, location=redirect) if len(called) == 1 else Response(b"fixture")
        def close(self):
            pass

    monkeypatch.setattr(network, "PinnedHTTPS", HTTPS)
    monkeypatch.setattr(network, "public_addresses", lambda _: ["public"])
    if expected_error:
        with pytest.raises(BridgeError) as error:
            with network.open_media(DOWNLOAD, timeout=1):
                pytest.fail("Unauthorized redirect returned content")
        assert error.value.code == expected_error
        assert called == ["drive.usercontent.google.com"]
    else:
        with network.open_media(DOWNLOAD, timeout=1) as (res, url):
            assert res.read() == b"fixture"
            assert url == redirect
        assert called == ["drive.usercontent.google.com", "drive.google.com"]


def test_drive_public_address_check_still_applies(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))])
    with pytest.raises(BridgeError) as error:
        with network.open_media(DOWNLOAD, timeout=1):
            pytest.fail("Non-public DNS should never be connected")
    assert error.value.code == "unsafe_media_url"
