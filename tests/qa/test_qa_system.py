"""Everything around the engine: updates, helpers, yt-dlp, the native host,
the command line, notifications and Windows integration."""

import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import zipfile

import pytest
from conftest import bug, wait_for

from mdi import (__version__, addons, advice, cli, clipwatch, engine, install,
                 media, nmhost, safety, selfupdate, texts, updater, winshell)
from mdi.engine import (COMPLETED, DOWNLOADING, ERROR, PAUSED, QUEUED,
                        Download)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(safety.__file__)))
WIN = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    for v in ("APPDATA", "LOCALAPPDATA"):
        (tmp_path / v).mkdir()
        monkeypatch.setenv(v, str(tmp_path / v))
    monkeypatch.setattr(selfupdate, "latest_known", None)


# ------------------------------------------------------------ self-update

def release(monkeypatch, tag, body=b"installer", **change):
    name = f"MDI-Setup-{tag[1:]}.exe"
    base = f"https://github.com/{selfupdate.REPO}/releases/download/{tag}/"
    digest = hashlib.sha256(body).hexdigest()
    files = {base + name: body,
             base + "SHA256SUMS.txt": f"{digest}  {name}\n".encode()}
    rel = {"tag_name": tag, "assets": [
        {"name": name, "browser_download_url": base + name,
         "digest": "sha256:" + digest},
        {"name": "SHA256SUMS.txt",
         "browser_download_url": base + "SHA256SUMS.txt"}]}
    rel.update(change)
    calls = []

    def get(url, limit, progress=None, accept=None):
        calls.append(url)
        if url.startswith(selfupdate.API):
            return json.dumps(rel).encode()
        if progress:
            progress(50, 100)
        return files[url]
    monkeypatch.setattr(addons, "_get", get)
    return calls


def test_new_version_is_found_once_a_day(monkeypatch):
    calls = release(monkeypatch, "v99.0.0")
    assert selfupdate.check() == "99.0.0"
    assert selfupdate.check() == "99.0.0"
    assert len(calls) == 1
    selfupdate.check(force=True)
    assert len(calls) == 2


@pytest.mark.parametrize("tag", ["v" + __version__, "v0.0.1"])
def test_same_or_older_version_isnt_offered(monkeypatch, tag):
    release(monkeypatch, tag)
    assert selfupdate.check() is None


@pytest.mark.parametrize("tag", ["", "latest", "v1.2", "1.2.3", "v1.2.3-rc1",
                                 "v1.2.3; rm"])
def test_odd_release_names_are_errors(monkeypatch, tag):
    release(monkeypatch, tag or "v")
    assert selfupdate.check() is None
    assert selfupdate.load_state()["error"]


def test_versions_compare_as_numbers(monkeypatch):
    monkeypatch.setattr(selfupdate, "__version__", "1.9.0")
    release(monkeypatch, "v1.10.0")
    assert selfupdate.check() == "1.10.0"


@bug(27, "a check time in the future stops checks")
def test_check_works_after_the_clock_was_wrong(monkeypatch):
    """The PC's clock was once years ahead; checks must not stop until then."""
    release(monkeypatch, "v99.0.0")
    selfupdate._save_state({"checked": time.time() + 5 * 365 * 86400})
    assert selfupdate.check() == "99.0.0"


@pytest.mark.parametrize("bad", ["yesterday", None, [1]])
@bug(27, "a damaged check time raises", TypeError)
def test_check_never_raises_on_a_damaged_state_file(monkeypatch, bad):
    release(monkeypatch, "v99.0.0")
    selfupdate._save_state({"checked": bad})
    selfupdate.check()


def test_state_file_with_garbage():
    with open(selfupdate._state_path(), "w") as f:
        f.write("{oops")
    assert selfupdate.load_state() == {}


def test_download_is_verified_and_saved(monkeypatch):
    release(monkeypatch, "v99.0.0")
    seen = []
    path = selfupdate.download("99.0.0", seen.append)
    assert open(path, "rb").read() == b"installer" and seen == [50]
    selfupdate.cleanup()
    assert not os.path.exists(path)


@pytest.mark.parametrize("version", ["", "1.2", "../../x", "1.2.3/.."])
def test_download_refuses_odd_versions(version):
    with pytest.raises(ValueError):
        selfupdate.download(version)


def test_launch_uses_the_silent_arguments(monkeypatch):
    got = []
    monkeypatch.setattr(selfupdate.subprocess, "Popen",
                        lambda a, **k: got.append(a))
    selfupdate.launch("C:\\setup.exe")
    assert got[0][0] == "C:\\setup.exe" and "/RELAUNCH=1" in got[0]


def test_source_checkout_never_self_updates():
    assert selfupdate.enabled() is False


# ---------------------------------------------------------- yt-dlp updater

def fake_ytdlp(version, extra=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("yt_dlp/__init__.py", "")
        z.writestr("yt_dlp/version.py", f"__version__ = '{version}'\n")
        for n in extra:
            z.writestr(n, "x")
    return b.getvalue()


def ytdlp_release(monkeypatch, tag, body, sums=None):
    sums = sums or f"{hashlib.sha256(body).hexdigest()}  yt-dlp\n"

    def get(url, limit, accept=None):
        if url == updater.API_LATEST:
            return json.dumps({"tag_name": tag}).encode()
        return sums.encode() if url.endswith("SUMS") else body
    monkeypatch.setattr(updater, "_get", get)


def test_ytdlp_update_and_activation(monkeypatch):
    ytdlp_release(monkeypatch, "2099.01.01", fake_ytdlp("2099.01.01"))
    assert updater.update("2020.01.01") == "2099.01.01"
    assert updater.update("2020.01.01") is None            # not due again
    path = list(sys.path)
    try:
        assert updater.activate() == "2099.01.01"
        assert sys.path[0] == updater.zip_path()
    finally:
        sys.path[:] = path
        monkeypatch.setattr(updater, "active_version", None)


@pytest.mark.parametrize("body,sums", [
    (b"not a zip", None), (fake_ytdlp("2098.01.01"), None),
    (fake_ytdlp("2099.01.01"), "0" * 64 + "  yt-dlp\n"),
    (fake_ytdlp("2099.01.01"), "nothing here\n")])
def test_bad_ytdlp_downloads_are_rejected(monkeypatch, body, sums):
    ytdlp_release(monkeypatch, "2099.01.01", body, sums)
    with pytest.raises(Exception):
        updater.update("2020.01.01")
    assert not os.path.exists(updater.zip_path())
    assert [n for n in os.listdir(updater.folder())
            if n.endswith(".download")] == []
    assert updater.load_state()["error"]


def test_damaged_ytdlp_copy_isnt_used(monkeypatch):
    ytdlp_release(monkeypatch, "2099.01.01", fake_ytdlp("2099.01.01"))
    updater.update("2020.01.01")
    with open(updater.zip_path(), "ab") as f:
        f.write(b"!")
    assert updater.activate() is None


@bug(27, "a check time in the future stops checks")
def test_ytdlp_check_works_after_the_clock_was_wrong(monkeypatch):
    ytdlp_release(monkeypatch, "2099.01.01", fake_ytdlp("2099.01.01"))
    updater._save_state({"checked": time.time() + 5 * 365 * 86400})
    assert updater.update("2020.01.01") == "2099.01.01"


# ----------------------------------------------------------------- helpers

def test_failed_second_helper_keeps_the_first(monkeypatch):
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("ff/bin/ffmpeg.exe", "a")
        z.writestr("ff/bin/ffprobe.exe", "b")
        z.writestr("ff/bin/../../evil.exe", "c")
    body = body.getvalue()
    monkeypatch.setattr(addons, "release_asset", lambda a: (
        ("u", hashlib.sha256(body).hexdigest())
        if a.key == "ffmpeg" else ("u", "0" * 64)))
    monkeypatch.setattr(addons, "_get",
                        lambda url, limit, progress=None, accept=None: body)
    said = []
    with pytest.raises(ValueError):
        addons.install(["ffmpeg", "deno"], said.append)
    assert sorted(os.listdir(addons.tools_dir())) == ["ffmpeg.exe",
                                                      "ffprobe.exe"]
    assert "ffmpeg (1/2): checking…" in said


def test_get_reports_progress_and_limits(server):
    url = server.add("/x", b"x" * 3_000_000)
    seen = []
    assert len(addons._get(url, 10**7, lambda g, t: seen.append(g / t))) == \
        3_000_000
    assert seen[-1] == 1
    with pytest.raises(ValueError):
        addons._get(url, 1000)
    with pytest.raises(ValueError):
        updater._get(url, 1000)
    assert len(updater._get(url, 10**7, "x/y")) == 3_000_000


# ----------------------------------------------------------- video downloads

class FakeYDL:
    """yt-dlp's interface as MDI uses it, writing local files."""
    info: dict = {}
    script = staticmethod(lambda ydl, info: None)
    last = None

    def __init__(self, opts):
        self.opts = opts
        FakeYDL.last = self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def extract_info(self, url, download=False):
        got = self.info[url] if url in self.info else self.info["*"]
        if isinstance(got, Exception):
            raise got
        return dict(got)

    def prepare_filename(self, info):
        return os.path.join(os.path.dirname(self.opts["outtmpl"]),
                            f"{info['title']} [{info['id']}].mp4")

    def process_ie_result(self, info, download):
        path = self.prepare_filename(info)
        self.script(self, info)
        with open(path, "wb") as f:
            f.write(b"v" * 1000)
        return dict(info, requested_downloads=[{"filepath": path}])


@pytest.fixture
def ydl(monkeypatch):
    monkeypatch.setattr(media, "yt_dlp",
                        type("M", (), {"YoutubeDL": FakeYDL}))
    monkeypatch.setattr(media, "has_ffmpeg", lambda: True)
    FakeYDL.info = {"*": {"title": "Clip", "id": "a1", "filesize": 1000}}
    FakeYDL.script = staticmethod(lambda ydl, info: None)
    return FakeYDL


def video(tmp_path, url="http://127.0.0.1:9/watch"):
    d = Download(url, str(tmp_path / "v"))
    d.kind = "media"
    return d


def run(d):
    d.start()
    d.join(20)
    return d


def test_video_success(ydl, tmp_path):
    d = video(tmp_path)

    def script(y, info):
        hook = y.opts["progress_hooks"][0]
        hook({"status": "downloading", "downloaded_bytes": 400, "speed": 9})
        assert d.downloaded == 400 and d.speed == 9
        hook({"status": "finished", "total_bytes": 600})
        hook({"status": "downloading", "downloaded_bytes": 100})
        assert d.downloaded == 700
    ydl.script = staticmethod(script)
    run(d)
    assert (d.status, d.error) == (COMPLETED, "")
    assert d.filename == "Clip [a1].mp4"
    assert d.size == d.downloaded == os.path.getsize(d.path)


def test_video_pause(ydl, tmp_path):
    d = video(tmp_path)

    def script(y, info):
        d.pause()
        y.opts["progress_hooks"][0]({"status": "downloading",
                                     "downloaded_bytes": 1})
    ydl.script = staticmethod(script)
    run(d)
    assert d.status == PAUSED and d.path is None


@pytest.mark.parametrize("err,action", [
    ("ERROR: Unsupported URL: http://x", None),
    ("ERROR: [youtube] x: Private video. Sign in", None),
    ("ERROR: HTTP Error 429: Too Many Requests", "retry"),
    ("ERROR: something new broke", "update_ytdlp"),
    ("ERROR: This video is not available", "js_setup")])
def test_video_failures_are_explained(ydl, tmp_path, monkeypatch, err, action):
    monkeypatch.setattr(media, "challenge_ready", lambda: False)
    ydl.info = {"*": RuntimeError(err)}
    d = run(video(tmp_path))
    assert d.status == ERROR and not d.error.startswith("ERROR")
    assert advice.explain(d.error, d.kind)[1] == action


def test_playlist_link_takes_the_first_video(ydl, tmp_path):
    ydl.info = {"http://127.0.0.1:9/list": {
        "_type": "playlist", "entries": [{"url": "http://127.0.0.1:9/v1"}]},
        "http://127.0.0.1:9/v1": {"title": "One", "id": "1"},
        "http://127.0.0.1:9/none": {"_type": "playlist", "entries": []}}
    d = run(video(tmp_path, "http://127.0.0.1:9/list"))
    assert d.filename == "One [1].mp4"
    d = run(video(tmp_path, "http://127.0.0.1:9/none"))
    assert d.status == ERROR and "empty" in d.error


def test_video_title_that_disguises_the_type(ydl, tmp_path):
    ydl.info = {"*": {"title": "a\u202e4pm", "id": "1"}}
    d = run(video(tmp_path))
    assert "\u202e" not in d.filename and os.path.exists(d.path)


def test_missing_result_file(ydl, tmp_path, monkeypatch):
    monkeypatch.setattr(FakeYDL, "process_ie_result",
                        lambda self, info, download: info)
    d = run(video(tmp_path))
    assert d.status == ERROR and "missing" in d.error


def test_web_page_link_becomes_a_video(ydl, tmp_path, server):
    d = run(Download(server.add("/w", b"<html>", ctype="text/html"),
                     str(tmp_path / "v")))
    assert (d.kind, d.status) == ("media", COMPLETED)


def test_old_yt_dlp_never_sees_cookies(ydl, tmp_path, monkeypatch):
    for version, sent in (((2020, 1, 1), False), ((2026, 1, 1), True)):
        monkeypatch.setattr(media, "version", lambda v=version: v)
        d = video(tmp_path)
        d.headers = {"Cookie": "a=1", "Referer": "http://r/"}
        run(d)
        assert ("Cookie" in ydl.last.opts["http_headers"]) is sent


@pytest.mark.parametrize("quality", [k for k, _ in media.QUALITIES] + ["?"])
@pytest.mark.parametrize("ffmpeg", [True, False])
def test_formats_are_valid_for_yt_dlp(quality, ffmpeg):
    import yt_dlp
    fmt = media.format_options(quality, ffmpeg)["format"]
    yt_dlp.YoutubeDL({"quiet": True}).build_format_selector(fmt)


def test_playlist_expansion(ydl):
    ydl.info = {"https://www.youtube.com/playlist?list=PL1": {
        "title": "Мой список", "entries": [
            {"url": "https://a/1"}, None, {"title": "[Private video]",
                                           "url": "https://a/2"},
            {"url": "not a link"}, {"webpage_url": "https://a/3"}]}}
    assert media.expand_playlist(
        "https://www.youtube.com/watch?v=x&list=PL1") == (
        "Мой список", ["https://a/1", "https://a/3"])
    ydl.info = {"*": RuntimeError("ERROR: gone")}
    with pytest.raises(RuntimeError, match="^gone$"):
        media.expand_playlist("https://a/")


@pytest.mark.parametrize("url,yes", [
    ("https://www.youtube.com/watch?v=x&list=PL1", True),
    ("https://www.youtube.com/playlist?list=PL1", True),
    ("https://www.youtube.com/watch?v=x", False), ("", False),
    ("http://[bad", False)])
def test_looks_like_playlist(url, yes):
    assert media.looks_like_playlist(url) is yes


def test_leftovers(tmp_path):
    stem = "Clip [a1]"
    temp = [".f399.mp4.part", ".f251.webm", ".temp.mp4", ".mp4.ytdl",
            ".mp4.part-Frag3"]
    for n in [stem + t for t in temp] + [stem + ".mp4", "Clip [a12].mp4.part"]:
        (tmp_path / n).write_bytes(b"")
    got = {os.path.basename(p) for p in media.leftovers(str(tmp_path / stem))}
    assert got == {stem + t for t in temp}
    assert media.leftovers(str(tmp_path / "no" / "x")) == []


# --------------------------------------------------------------- native host

def frame(obj):
    raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
    return struct.pack("<I", len(raw)) + raw


def test_native_message_framing():
    assert nmhost.read_message(io.BytesIO(frame({"a": 1}))) == {"a": 1}
    assert nmhost.read_message(io.BytesIO(b"")) is None
    for bad in (frame([1]), frame(b"{"), frame(b"\xff"),
                struct.pack("<I", 9) + b"x", struct.pack("<I", 1 << 30)):
        with pytest.raises(ValueError):
            nmhost.read_message(io.BytesIO(bad))
    out = io.BytesIO()
    nmhost.send_message(out, {"ok": "é"})
    out.seek(0)
    assert nmhost.read_message(out) == {"ok": "é"}


def test_native_host_requests(monkeypatch):
    launched = []
    monkeypatch.setattr(nmhost, "launch_gui", lambda: launched.append(1))
    assert nmhost.handle({"type": "ping"})["ok"]
    assert not nmhost.handle({"type": "?"})["ok"]
    assert not nmhost.handle({"type": "add", "url": "file:///x"})["ok"]
    assert launched == []
    assert nmhost.handle({"type": "add", "url": "http://x/a", "cookies": "s=1",
                          "filename": "n" * 999})["ok"]
    rec = json.load(open(os.path.join(nmhost.inbox_dir(),
                                      os.listdir(nmhost.inbox_dir())[0])))
    assert launched == [1] and "s=1" not in json.dumps(rec)
    assert len(rec["filename"]) == 255
    lock = safety.acquire_instance_lock()
    assert nmhost.handle({"type": "add", "url": "http://x/b"})["ok"]
    assert launched == [1]                     # already running
    lock.close()


def test_native_host_process_checks_the_caller(tmp_path):
    script = os.path.join(ROOT, "mdi", "nmhost.py")
    for origin, code in ((nmhost.expected_origin(), 0),
                         ("chrome-extension://evil/", 1)):
        r = subprocess.run([sys.executable, script, origin],
                           input=frame({"type": "ping"}), capture_output=True,
                           env=dict(os.environ), timeout=60)
        assert r.returncode == code, r.stderr
        assert (b'"ok": true' in r.stdout) == (code == 0)


@WIN
def test_launch_falls_back_when_breakaway_is_forbidden(monkeypatch):
    calls = []

    def popen(args, creationflags=0, **k):
        calls.append(creationflags)
        if creationflags & 0x01000000:
            raise OSError("denied")
    monkeypatch.setattr(nmhost.subprocess, "Popen", popen)
    nmhost.launch_gui()
    assert len(calls) == 2 and not calls[1] & 0x01000000


@WIN
def test_browser_registration(monkeypatch, capsys):
    """Registry calls are recorded, never made."""
    keys = {}

    class Key:
        def __init__(self, name):
            self.name = name

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    import winreg
    monkeypatch.setattr(winreg, "CreateKey", lambda r, n: Key(n))
    monkeypatch.setattr(winreg, "SetValueEx",
                        lambda k, n, r, t, v: keys.__setitem__(k.name, v))

    def delete(root, name):
        if name not in keys:
            raise FileNotFoundError(name)
        del keys[name]
    monkeypatch.setattr(winreg, "DeleteKey", delete)
    install.install()
    assert len(keys) == 4 and len(set(keys.values())) == 1
    manifest = json.load(open(install.manifest_path()))
    assert manifest["allowed_origins"] == [nmhost.expected_origin()]
    assert os.path.exists(manifest["path"])
    install.uninstall()
    install.uninstall()                        # twice is harmless
    assert keys == {} and os.listdir(install.host_dir()) == []


# -------------------------------------------------------------- command line

def test_cli_success(server, tmp_path, capsys):
    url = server.add("/f.bin", b"x" * 1000)
    assert cli.main([url, "-o", str(tmp_path / "o"), "-n", "2"]) == 0
    assert (tmp_path / "o" / "f.bin").read_bytes() == b"x" * 1000
    assert "Saved to" in capsys.readouterr().out


def test_cli_failure_and_bad_link(server, capsys):
    assert cli.main([server.url("/none")]) == 1
    assert "404" in capsys.readouterr().out
    assert cli.main(["ftp://x/"]) == 2


def test_cli_ctrl_c_then_resume(server, tmp_path, monkeypatch, capsys):
    gate = threading.Event()
    data = os.urandom(4 << 20)
    url = server.add("/f.bin", data, gate=gate)
    real, n = time.sleep, [0]

    def sleep(s):
        if s == 0.5 and threading.current_thread() is threading.main_thread():
            n[0] += 1
            if n[0] == 5:
                threading.Timer(0.2, gate.set).start()
                raise KeyboardInterrupt
        real(s)
    monkeypatch.setattr(cli.time, "sleep", sleep)
    args = [url, "-o", str(tmp_path / "o")]
    assert cli.main(args) == 130
    assert cli.main(args) == 0
    assert "Resuming" in capsys.readouterr().out
    assert (tmp_path / "o" / "f.bin").read_bytes() == data


@bug(16, "older queued downloads go first")
def test_cli_downloads_what_was_asked_first(server, tmp_path):
    """An interrupted earlier download must not hold up the new one."""
    from mdi.manager import Manager
    m = Manager(os.path.join(safety.app_dir(), "cli.json"))
    m._stop.set()
    m._thread.join()
    m.add(server.add("/old.bin", b"x" * 400_000, gate=threading.Event(),
                     ranges=False), save_dir=str(tmp_path / "o"))
    url = server.add("/new.bin", b"y")
    done = []
    t = threading.Thread(target=lambda: done.append(
        cli.main([url, "-o", str(tmp_path / "o")])), daemon=True)
    t.start()
    t.join(6)
    server.closing = True                       # lets the old one go
    server.routes.clear()
    ok = list(done)
    t.join(60)
    assert ok == [0]


@bug(30, "printing the path crashes")
def test_cli_output_with_a_unicode_name_in_a_pipe(server, tmp_path):
    server.add("/a.bin", b"x", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''%E6%96%87.bin"})
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    r = subprocess.run([sys.executable, "-m", "mdi.cli", server.url("/a.bin"),
                        "-o", str(tmp_path / "o")], capture_output=True,
                       cwd=ROOT, env=env, timeout=60)
    assert (tmp_path / "o" / "文.bin").exists()
    assert r.returncode == 0, r.stderr.decode(errors="replace")[-300:]


# -------------------------------------------------------- texts and advice

@pytest.mark.parametrize("n,text", [
    (None, "?"), (0, "0 B"), (1023, "1023 B"), (1024, "1.0 KB"),
    (1536, "1.5 KB"), (5 << 30, "5.0 GB"), (3 << 40, "3.00 TB")])
def test_fmt_size(n, text):
    assert texts.fmt_size(n) == text


@pytest.mark.parametrize("s,text", [(None, ""), (-1, ""), (0, "0:00"),
                                    (59.9, "0:59"), (3600, "1:00:00"),
                                    (360000, "100:00:00")])
def test_fmt_eta(s, text):
    assert texts.fmt_eta(s) == text


@pytest.mark.parametrize("error,action", [
    ("[Errno 13] Permission denied: 'C:\\\\Program Files\\\\openssl.zip.part'",
     "change_folder"),
    ("[Errno 13] Permission denied: 'D:\\\\changed on the server\\\\x.part'",
     "change_folder"),
    ("[WinError 3] The system cannot find the path: 'D:\\\\ssl\\\\x'",
     "change_folder")])
@bug(20, "rules also match the file path")
def test_words_in_the_file_name_dont_confuse_the_advice(error, action):
    assert advice.explain(error)[1] == action


def test_every_action_has_a_label():
    actions = {a for *_, a in advice._RULES if a} | {"update_ytdlp"}
    assert actions == set(advice.ACTION_LABELS)
    assert advice.explain(None)[1] == "retry"
    assert advice.explain("", "media")[1] == "update_ytdlp"


def fake(name, status, size=100, got=0, **k):
    d = Download("http://x/" + name, ".")
    d.filename, d.status, d.size = name, status, size
    d.segments = [engine.Segment(0, size - 1, got)] if size else []
    for a, v in k.items():
        setattr(d, a, v)
    return d


def test_toggle_plan():
    assert texts.toggle_plan([]) is None
    assert texts.toggle_plan([fake("a", COMPLETED)]) is None
    assert texts.toggle_plan([fake("a", PAUSED), fake("b", QUEUED)]) == "pause"
    assert texts.toggle_plan([fake("a", ERROR), fake("b", COMPLETED)]) == \
        "resume"


def test_overall_progress():
    assert texts.overall_progress([]) is None
    assert texts.overall_progress([fake("a", DOWNLOADING, None)]) is None
    assert texts.overall_progress([fake("a", DOWNLOADING, 100, 50),
                                   fake("b", DOWNLOADING, 300, 300)]) == .875


def test_notifications():
    done = [fake(f"{i}.bin", COMPLETED) for i in range(5)]
    bad = [fake("x", ERROR, error="HTTP 404 Not Found")]
    title, text, payload = texts.notification_for(done, [])
    assert title.startswith("5") and "2 more" in text
    title, text, payload = texts.notification_for(done[:1], bad)
    assert payload == ("fix", bad[0].id) and "1 other" in text
    assert texts.notification_for([], bad * 2)[0].startswith("2")


def test_status_notes(monkeypatch):
    monkeypatch.setattr(media, "yt_dlp", None)
    assert "video sites OFF" in texts.status_notes()
    monkeypatch.setattr(media, "available", lambda: True)
    monkeypatch.setattr(media, "age_days", lambda: 90)
    monkeypatch.setattr(updater, "load_state", lambda: {"error": "x"})
    assert "90 days" in texts.status_notes()
    monkeypatch.setattr(updater, "load_state", dict)
    assert texts.status_notes() == ""


# --------------------------------------------------------------- clipboard

@pytest.mark.parametrize("text,offered", [
    ("http://x/a.ZIP", True), ("  http://x/a.pdf\n", True),
    ("http://x/a%2Ezip", True), ("http://x/page.html", False),
    ("http://x/a.zip http://x/b.zip", False), ("see http://x/a.zip", False),
    ("http://x/?f=a.zip", False), ("x" * 5000, False), ("", False),
    (None, False), ("ftp://x/a.zip", False)])
def test_what_the_clipboard_watch_offers(text, offered):
    assert (clipwatch.candidate(text) is not None) is offered


# ----------------------------------------------------------- notifications

@WIN
@bug(26, "emoji count double", ValueError)
def test_notification_with_long_emoji_text(monkeypatch):
    """Windows counts UTF-16 units; emoji are two each. The shell call is
    replaced so nothing pops up."""
    n = winshell.Notifier()
    sent = []
    monkeypatch.setattr(winshell, "_register_app_id", lambda: None)
    monkeypatch.setattr(winshell.shell32, "Shell_NotifyIconW",
                        lambda op, p: sent.append(op) or 1)
    try:
        n.notify("Download complete", "short", ("reveal", "1"))
        assert sent
        n.notify("😀" * 60, "😀" * 200 + ".mp4", ("reveal", "1"))
    finally:
        n.close()


@WIN
def test_notification_clicks(monkeypatch):
    n = winshell.Notifier()
    n._payload = ("reveal", "7")
    n._wndproc(0, winshell.WM_APP_TRAY, 0, winshell.NIN_BALLOONUSERCLICK)
    n._wndproc(0, winshell.WM_APP_TRAY, 0, winshell.WM_LBUTTONUP)
    assert n.clicks.get(timeout=1) == ("notification", ("reveal", "7"))
    assert n.clicks.get(timeout=1) == ("icon", None)
    n.close()
    n.notify("after", "close")                  # ignored


# ------------------------------------------------------------------ safety

def test_instance_lock():
    a = safety.acquire_instance_lock()
    assert a and safety.acquire_instance_lock() is None
    a.close()
    b = safety.acquire_instance_lock()
    assert b
    b.close()


def test_protect_round_trip():
    v = {"Cookie": "ключ=😀"}
    assert safety.unprotect(safety.protect(v)) == v
    assert safety.protect({}) is None
    for junk in (None, 5, {}, {"dpapi": "!!"}, {"dpapi": "AAAA"}):
        assert safety.unprotect(junk, "d") == "d"


def test_headers_are_filtered():
    got = safety.clean_headers({"COOKIE": "a=1\r\nX: y", "Host": "evil",
                                "referer": "javascript:1", "Cookie2": "x"})
    assert got == {"Cookie": "a=1X: y"}
    assert safety.clean_headers(None) == {}


def test_redact():
    assert safety.redact("https://u:p@h:8/p?token=1#f") == "https://h:8/p?…"
    assert safety.redact("http://h:bad/") == "<invalid url>"


def test_log_rotates():
    import logging.handlers
    h = [h for h in safety.get_logger().handlers
         if isinstance(h, logging.handlers.RotatingFileHandler)]
    assert h and h[0].maxBytes == 1 << 20 and h[0].backupCount == 3


assert re and wait_for
