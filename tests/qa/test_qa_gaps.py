"""Branches the other files don't reach, found with branch coverage."""

import io
import os
import runpy
import sys
import threading

import pytest
from conftest import bug, sha, wait_for

from mdi import (addons, engine, gui, install, media, nmhost, safety,
                 selfupdate, texts, updater, winshell)
from mdi.engine import COMPLETED, ERROR, Download

MB = 1024 * 1024
WIN = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def half_done(server, tmp_path, data, **kw):
    gate = threading.Event()
    d = Download(server.add("/f.bin", data, gate=gate, **kw),
                 str(tmp_path / "d"))
    d.start()
    wait_for(lambda: d.downloaded > 0)
    d.pause()
    gate.set()
    d.join(10)
    d.resume()
    return d


def test_shortened_part_file_isnt_trusted(server, tmp_path):
    """Something cut the partial file while MDI was paused."""
    data = os.urandom(4 * MB)
    d = half_done(server, tmp_path, data)
    with open(d.part_path, "r+b") as f:
        f.truncate(1000)
    d.start()
    d.join(30)
    assert d.status == ERROR or sha(d.path) == sha(data)


def test_part_file_that_grew_is_cut_back(server, tmp_path):
    data = os.urandom(4 * MB)
    d = half_done(server, tmp_path, data)
    with open(d.part_path, "ab") as f:
        f.write(b"extra")
    d.start()
    d.join(30)
    assert d.status == COMPLETED and sha(d.path) == sha(data)


def test_server_stops_accepting_ranges_midway(server, tmp_path):
    url = server.add("/f.bin", b"x" * 3 * MB)

    def before(h):
        if h.headers.get("Range") != "bytes=0-":
            server.routes["/f.bin"].ranges = False
    server.routes["/f.bin"].before = before
    d = Download(url, str(tmp_path))
    d.start()
    d.join(20)
    assert d.status == ERROR and "byte ranges" in d.error


def test_part_file_locked_by_another_program(server, tmp_path):
    from test_qa_manager import locked
    d = half_done(server, tmp_path, os.urandom(4 * MB))
    with locked(d.part_path):
        d.start()
        d.join(20)
    assert d.status == ERROR and "denied" in d.error.lower()
    d.resume()
    d.start()
    d.join(30)
    assert d.status == COMPLETED


def test_playlist_entries_mdi_cannot_use_are_skipped(window, manager):
    env = window(manager(max_parallel=0))
    assert env.app.add_many(["ftp://x/1", "http://127.0.0.1:9/2"], None,
                            "../..", 8) == 1
    save = env.m.downloads[0].save_dir
    assert os.path.dirname(save) == env.m.settings["download_dir"]


def test_state_path_that_cannot_be_written(manager, tmp_path):
    m = manager()
    m.store_path = str(tmp_path / "missing" / "mdi.json")
    assert m.save() is False


# ------------------------------------------------------------------ updates

@pytest.fixture
def own(tmp_path, monkeypatch):
    for v in ("APPDATA", "LOCALAPPDATA"):
        (tmp_path / v).mkdir()
        monkeypatch.setenv(v, str(tmp_path / v))


@pytest.mark.parametrize("break_it,text", [
    (lambda r: r["assets"].pop(), "missing"),
    (lambda r: r["assets"][0].pop("digest"), "no checksum"),
    (lambda r: r["assets"][0].update(digest="sha256:" + "0" * 64), "agree"),
    (lambda r: r["assets"][0].update(browser_download_url="https://evil/x"),
     "address")])
def test_tampered_releases_are_refused(own, monkeypatch, break_it, text):
    import json
    from test_qa_system import release
    release(monkeypatch, "v99.0.0")
    real = addons._get

    def get(url, limit, progress=None, accept=None):
        data = real(url, limit, progress, accept)
        if url.startswith(selfupdate.API):
            rel = json.loads(data)
            break_it(rel)
            return json.dumps(rel).encode()
        return data
    monkeypatch.setattr(addons, "_get", get)
    with pytest.raises(ValueError, match=text):
        selfupdate.download("99.0.0")
    assert not os.path.exists(selfupdate.updates_dir())


def test_installer_with_changed_bytes_is_refused(own, monkeypatch):
    from test_qa_system import release
    release(monkeypatch, "v99.0.0")
    real = addons._get
    monkeypatch.setattr(addons, "_get", lambda url, *a, **k: (
        b"evil" if url.endswith(".exe") else real(url, *a, **k)))
    with pytest.raises(ValueError, match="checksum"):
        selfupdate.download("99.0.0")


def test_offline_check_keeps_the_known_version(own, monkeypatch):
    selfupdate._save_state({"checked": 0, "latest": "99.0.0"})
    monkeypatch.setattr(selfupdate, "latest_known", None)

    def offline(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(addons, "_get", offline)
    assert selfupdate.check() == "99.0.0"
    assert selfupdate.load_state()["error"] == "offline"


def test_background_checks_run_and_swallow_errors(own, monkeypatch):
    ran = []
    monkeypatch.setattr(selfupdate, "check", lambda: ran.append("mdi"))

    def update(current):
        ran.append("ytdlp")
        raise OSError("offline")
    monkeypatch.setattr(updater, "update", update)
    selfupdate.check_in_background()
    updater.update_in_background("1")
    wait_for(lambda: len(ran) == 2)


def test_broken_ytdlp_copy_is_dropped_for_good(own, monkeypatch):
    from test_qa_system import fake_ytdlp, ytdlp_release
    ytdlp_release(monkeypatch, "2099.01.01", fake_ytdlp("2099.01.01"))
    updater.update("2020.01.01")
    path, mods = list(sys.path), dict(sys.modules)
    try:
        assert updater.activate()
        updater.deactivate()
        assert updater.zip_path() not in sys.path
        assert updater.activate() is None
        assert updater.update("2020.01.01", force=True) is None
    finally:
        sys.path[:] = path
        sys.modules.update(mods)
        updater.active_version = None


# --------------------------------------------------------------- the others

def test_js_steps(monkeypatch):
    monkeypatch.setattr(addons, "has_js_runtime", lambda: False)
    monkeypatch.setitem(sys.modules, "yt_dlp_ejs", None)
    steps = texts.js_setup_steps()
    assert steps[0].startswith("pip install") and \
        steps[1] == texts.JS_ENGINE_STEP
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert texts.js_setup_steps()[0] == "install a newer MDI"


def test_video_support_missing_or_broken(monkeypatch):
    monkeypatch.setattr(media, "yt_dlp", None)
    assert media.is_video_site("https://youtu.be/x") is False
    with pytest.raises(RuntimeError):
        media.expand_playlist("https://a/")
    monkeypatch.setattr(media, "version", lambda: (0,))
    assert media.age_days() is None

    class Bad:
        @staticmethod
        def suitable(url):
            raise ValueError
    monkeypatch.setattr(media, "yt_dlp", object())
    monkeypatch.setattr(media, "_extractors", [Bad])
    assert media.is_video_site("x") is False


@WIN
def test_is_installed(monkeypatch, tmp_path):
    import winreg

    def missing(*a):
        raise FileNotFoundError
    monkeypatch.setattr(winreg, "OpenKey", missing)
    assert install.is_installed() is False
    monkeypatch.setattr(winreg, "OpenKey", lambda *a: io.BytesIO())
    monkeypatch.setattr(winreg, "QueryValue", lambda k, n: str(tmp_path))
    assert install.is_installed() is True


def test_native_host_main(own, monkeypatch):
    from test_qa_system import frame

    def run(origin, data):
        out = io.BytesIO()
        monkeypatch.setattr(sys, "argv", ["x"] + origin)
        monkeypatch.setattr(sys, "stdin", type("I", (), {
            "buffer": io.BytesIO(data)}))
        monkeypatch.setattr(sys, "stdout", type("O", (), {"buffer": out}))
        return nmhost.main(), out.getvalue()
    me = [nmhost.expected_origin()]
    assert run([], b"")[0] == 1
    assert run(me, b"") == (0, b"")
    assert run(me, b"\xff\xff\xff\xff")[0] == 1
    code, out = run(me, frame({"type": "ping"}))
    assert code == 0 and b'"ok": true' in out


def test_python_dash_m_mdi_starts_the_window(monkeypatch):
    called = []
    monkeypatch.setattr(gui, "main", lambda: called.append(1))
    runpy.run_module("mdi", run_name="__main__")
    assert called == [1]


@WIN
def test_app_identity_registry_calls(monkeypatch):
    import winreg
    values, deleted = [], []
    monkeypatch.setattr(winreg, "CreateKey", lambda r, n: io.BytesIO())
    monkeypatch.setattr(winreg, "SetValueEx",
                        lambda k, n, r, t, v: values.append((n, v)))
    monkeypatch.setattr(winreg, "DeleteKey", lambda r, n: deleted.append(n))
    winshell._register_app_id()
    winshell.unregister_app_id()
    assert ("DisplayName", "MDI Downloader") in values
    assert deleted and deleted[0].endswith(winshell.APP_ID)


@WIN
def test_second_notification_reuses_the_icon(monkeypatch):
    ops = []
    monkeypatch.setattr(winshell, "_register_app_id", lambda: None)
    monkeypatch.setattr(winshell.shell32, "Shell_NotifyIconW",
                        lambda op, p: ops.append(op) or 1)
    n = winshell.Notifier()
    n.notify("a", "b")
    n.notify("c", "d")
    n.close()
    n.close()
    assert ops == [0, 4, 1, 2]


def test_foreground_and_taskbar_without_a_window():
    assert winshell.is_foreground(0) is False
    t = winshell.Taskbar(0)
    t.set(0.5)
    t.clear()


def test_zone_mark_on_a_missing_file(tmp_path):
    safety.mark_of_the_web(str(tmp_path / "none"), "http://x/")
    assert os.listdir(tmp_path) == []


def test_ssl_context_works_without_certifi(monkeypatch):
    monkeypatch.setitem(sys.modules, "certifi", None)
    ctx = engine._ssl_context()
    assert ctx.check_hostname
