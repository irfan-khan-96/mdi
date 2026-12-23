"""Add, Fix, Settings and About, through their real widgets."""

import threading

import pytest

from mdi import dialogs, engine, flows, media, selfupdate, updater
from mdi.dialogs import (AboutDialog, AddDialog, FixDialog, SettingsDialog,
                         limit_text, parse_limit, run_in_background)
from mdi.engine import COMPLETED, ERROR, PAUSED, QUEUED

YT = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
PL = "https://www.youtube.com/playlist?list=PL1"


@pytest.fixture
def env(window, manager):
    return window(manager(max_parallel=0))        # the queue starts nothing


def add(env, url="", **fields):
    dlg = AddDialog(env.app, url)
    env.pump()
    folder, name, conns = env.entries(dlg)[1:4]
    for w, key in ((folder, "folder"), (name, "name"), (conns, "conns")):
        if key in fields:
            env.type_into(w, fields[key])
    return dlg


# --------------------------------------------------------------------- Add

def test_add_with_every_field(env, tmp_path):
    dlg = add(env, folder=str(tmp_path / "other"), name="имя?.zip", conns="3")
    env.type_into(env.entries(dlg)[0], "http://127.0.0.1:9/a.zip")
    env.click("Start", dlg)
    d = env.m.downloads[0]
    assert (d.url, d.save_dir, d.filename, d.connections, d.status) == (
        "http://127.0.0.1:9/a.zip", str(tmp_path / "other"), "имя_.zip", 3,
        QUEUED)
    assert not env.dialogs()


@pytest.mark.parametrize("url", ["", "  ", "x", "ftp://a/b", "http://a b",
                                 "http://", "http://x/" + "a" * 9000])
def test_add_refuses_and_stays_open(env, url):
    dlg = add(env, url)
    env.click("Start", dlg)
    assert env.boxes.of("showerror") and env.m.downloads == []
    assert dlg.winfo_exists()


def test_add_error_text_reads_well(env):
    dlg = add(env, "")
    env.click("Start", dlg)
    assert "URL" in env.boxes.text()


@pytest.mark.parametrize("typed,used", [
    ("", 8), ("abc", 8), ("0", 8), ("-3", 1), ("999", 32), ("4.7", 4),
    ("1", 1)])
def test_add_connections(env, typed, used):
    dlg = add(env, "http://127.0.0.1:9/a", conns=typed)
    env.click("Start", dlg)
    assert env.m.downloads[0].connections == used


def test_add_blank_folder_uses_the_default(env):
    env.click("Start", add(env, "http://127.0.0.1:9/a", folder="  "))
    assert env.m.downloads[0].save_dir == env.m.settings["download_dir"]


def test_add_browse(env, tmp_path):
    dlg = add(env, "http://127.0.0.1:9/a")
    before = dlg.dir.get()
    env.click("…", dlg)
    assert dlg.dir.get() == before                    # cancelled
    env.boxes.answers["askdirectory"] = str(tmp_path)
    env.click("…", dlg)
    assert dlg.dir.get() == str(tmp_path)
    assert env.boxes.of("askdirectory")[0][2]["initialdir"] == before


def test_add_cancel_and_escape(env):
    dlg = add(env, "http://127.0.0.1:9/a")
    env.click("Cancel", dlg)
    dlg = add(env, "http://127.0.0.1:9/a")
    env.key(env.entries(dlg)[0], "<Escape>")
    assert env.m.downloads == [] and not env.dialogs()


def test_enter_on_the_cancel_button_doesnt_start(env):
    """Tab to Cancel and press Enter."""
    dlg = add(env, "http://127.0.0.1:9/a")
    env.key(env.button("Cancel", dlg), "<Return>")
    assert env.m.downloads == []


def test_double_enter_adds_once(env):
    dlg = add(env, "http://127.0.0.1:9/a")
    entry = env.entries(dlg)[0]
    env.key(entry, "<Return>")
    assert not dlg.winfo_exists() and len(env.m.downloads) == 1


def test_quality_box(env):
    dlg = add(env, "http://127.0.0.1:9/a.zip")
    assert not dlg.quality_box.winfo_ismapped()
    assert dlg.chosen_quality() is None
    env.type_into(env.entries(dlg)[0], YT)
    env.wait(dlg.quality_box.winfo_ismapped)
    assert dlg.quality.get() == "Best"
    dlg.quality_box.current(2)
    env.click("Start", dlg)
    assert env.m.downloads[0].quality == "720"
    dlg = add(env, YT)
    assert dlg.quality.get() == "Best"
    dlg.destroy()


def test_quality_appears_once_the_site_list_has_loaded(env, monkeypatch):
    ready = [None]
    monkeypatch.setattr(media, "is_video_site", lambda u: ready[0])
    dlg = add(env, YT)
    assert not dlg.quality_box.winfo_ismapped()
    ready[0] = True
    env.wait(dlg.quality_box.winfo_ismapped)


def test_playlist_option(env, monkeypatch):
    dlg = add(env, PL)
    box = dlg.whole_box
    assert box.winfo_ismapped()
    box.invoke()
    env.type_into(env.entries(dlg)[0], "http://127.0.0.1:9/a")
    assert not box.winfo_ismapped() and dlg.whole.get() is False
    env.type_into(env.entries(dlg)[0], PL)
    box.invoke()
    go = threading.Event()
    calls = []

    def expand(url):
        calls.append(url)
        go.wait(10)
        return "Mix: a/b", [f"http://127.0.0.1:9/v{i}" for i in (1, 2, 2, 3)]
    monkeypatch.setattr(media, "expand_playlist", expand)
    env.click("Start", dlg)
    assert "Reading" in dlg.note.cget("text")
    dlg._ok()                                   # Enter again meanwhile
    go.set()
    env.wait(lambda: not env.dialogs())
    assert calls == [PL]
    assert [d.url[-2:] for d in env.m.downloads] == ["v1", "v2", "v3"]
    assert env.m.downloads[0].save_dir.endswith("Mix_ a_b")
    assert len(env.rows()) == 3


def test_playlist_failure_and_cancel(env, monkeypatch):
    def fail(url):
        raise RuntimeError("private")
    monkeypatch.setattr(media, "expand_playlist", fail)
    dlg = add(env, PL)
    dlg.whole_box.invoke()
    env.click("Start", dlg)
    env.wait(lambda: env.boxes.of("showerror"))
    assert "private" in env.boxes.text()
    assert dlg.start_btn.instate(["!disabled"])
    go = threading.Event()
    monkeypatch.setattr(media, "expand_playlist",
                        lambda u: (go.wait(10), ("T", ["http://127.0.0.1:9/"]))[1])
    before = set(threading.enumerate())
    env.click("Start", dlg)
    reader = set(threading.enumerate()) - before
    assert reader
    env.click("Cancel", dlg)
    go.set()
    env.wait(lambda: not any(t.is_alive() for t in reader))
    polled = []                    # the dialog would look every 250 ms
    env.root.after(600, lambda: polled.append(True))
    env.wait(lambda: polled)
    assert env.m.downloads == []


# ---------------------------------------------------------------- Settings

def settings(env):
    dlg = SettingsDialog(env.app)
    env.pump()
    return dlg, env.entries(dlg)


def test_settings_save_and_persist(env, manager, tmp_path):
    env.m.settings["max_parallel"] = 3
    dlg, (folder, conns, par, limit) = settings(env)
    env.type_into(folder, str(tmp_path / "новый"))
    env.type_into(conns, "16")
    env.type_into(par, "5")
    env.type_into(limit, "2,5")
    env.button("Offer to download links I copy (files and video pages)",
               dlg).invoke()
    env.click("Save", dlg)
    want = {"download_dir": str(tmp_path / "новый"), "connections": 16,
            "max_parallel": 5, "speed_limit": 2.5, "watch_clipboard": True}
    assert env.m.settings == want
    assert engine.LIMITER.rate == 2.5 * 1024 * 1024
    from mdi.manager import Manager
    m = Manager(env.m.store_path)
    m._stop.set()
    assert m.settings == want
    engine.LIMITER.set(0)


def test_settings_cancel_changes_nothing(env):
    before = dict(env.m.settings)
    dlg, fields = settings(env)
    for w in fields:
        env.type_into(w, "7")
    env.click("Cancel", dlg)
    assert env.m.settings == before


@pytest.mark.parametrize("conns,par,want", [
    ("0", "0", (1, 1)), ("99", "99", (32, 10)), ("-1", "-1", (1, 1))])
def test_settings_are_clamped(env, conns, par, want):
    dlg, (_, c, p, _) = settings(env)
    env.type_into(c, conns)
    env.type_into(p, par)
    env.click("Save", dlg)
    s = env.m.settings
    assert (s["connections"], s["max_parallel"]) == want


@pytest.mark.parametrize("bad", ["", "abc"])
def test_one_bad_setting_doesnt_discard_the_next(env, bad):
    """Connections is blank or nonsense; the other number was changed."""
    env.m.settings["max_parallel"] = 3
    dlg, (_, c, p, _) = settings(env)
    env.type_into(c, bad)
    env.type_into(p, "6")
    env.click("Save", dlg)
    assert env.m.settings["connections"] == 8
    assert env.m.settings["max_parallel"] == 6


def test_settings_blank_folder_keeps_the_old_one(env):
    old = env.m.settings["download_dir"]
    dlg, (folder, *_) = settings(env)
    env.type_into(folder, "   ")
    env.click("Save", dlg)
    assert env.m.settings["download_dir"] == old


def test_settings_browse(env, tmp_path):
    dlg, (folder, *_) = settings(env)
    env.boxes.answers["askdirectory"] = str(tmp_path)
    env.click("…", dlg)
    assert folder.get() == str(tmp_path)


def test_settings_escape_closes_like_the_other_dialogs(env):
    dlg, (folder, *_) = settings(env)
    env.key(folder, "<Escape>")
    assert not env.dialogs()


@pytest.mark.parametrize("text,mb", [
    ("", 0), ("0", 0), ("2", 2), ("2.5", 2.5), ("2,5", 2.5), (" 3 MB/s ", 3),
    ("-1", 0), ("99999", 10000), ("abc", 7), ("1.2.3", 7)])
def test_parse_limit(text, mb):
    assert parse_limit(text, 7) == mb
    assert parse_limit(limit_text(mb), 7) == mb


@pytest.mark.parametrize("text", ["0.04", "0.01"])
def test_a_tiny_limit_isnt_turned_into_no_limit(text):
    assert parse_limit(text, 0) > 0


def test_nan_isnt_a_limit():
    assert parse_limit("nan", 2.0) == 2.0


# --------------------------------------------------------------------- Fix

def failed(env, make_download, error, kind="file", **kw):
    d = make_download("f.bin", ERROR, error=error, kind=kind, **kw)
    env.m.downloads.append(d)
    env.refresh()
    dlg = FixDialog(env.app, d)
    env.pump()
    return d, dlg


def test_fix_retry(env, make_download):
    d, dlg = failed(env, make_download, "timed out")
    assert "Details: timed out" in env.labels(dlg)
    env.click("Try again", dlg)
    assert d.status == QUEUED and not env.dialogs()


def test_fix_close_and_escape(env, make_download):
    d, dlg = failed(env, make_download, "timed out")
    env.click("Close", dlg)
    dlg = FixDialog(env.app, d)
    env.key(env.button("Close", dlg), "<Escape>")
    assert d.status == ERROR and not env.dialogs()


def test_fix_enter_on_close_doesnt_run_the_fix(env, make_download, tmp_path):
    """The "Start over" fix deletes the partial file."""
    part = tmp_path / "f.bin.part"
    part.write_bytes(b"x")
    d, dlg = failed(env, make_download, "file changed on the server",
                    path=str(tmp_path / "f.bin"))
    env.key(env.button("Close", dlg), "<Return>")
    assert part.exists() and d.status == ERROR


def test_fix_without_a_remedy(env, make_download):
    d, dlg = failed(env, make_download, "Private video", "media")
    buttons = [w.cget("text") for w in env.walk(dlg)
               if w.winfo_class() == "TButton"]
    assert buttons == ["Close"]


def test_fix_new_link(env, make_download):
    d, dlg = failed(env, make_download, "HTTP 403 Forbidden",
                    headers={"Cookie": "a=1", "Referer": "http://r/"})
    old = d.url
    env.click("Paste new link…", dlg)                    # cancelled
    assert d.url == old and d.status == ERROR
    env.boxes.answers["askstring"] = "junk"
    env.app.apply_fix(d, "new_link")
    assert env.boxes.of("showerror") and d.url == old
    env.boxes.answers["askstring"] = " http://other.test/f.bin "
    env.app.apply_fix(d, "new_link")
    assert d.url == "http://other.test/f.bin" and d.status == QUEUED
    assert d.headers == {"Referer": "http://r/"} and d.downloaded == 0


def test_fix_folder(env, make_download, tmp_path):
    part = tmp_path / "f.bin.part"
    part.write_bytes(b"x")
    d, dlg = failed(env, make_download, "[Errno 13] Permission denied",
                    path=str(tmp_path / "f.bin"))
    env.click("Choose folder…", dlg)
    assert part.exists() and d.status == ERROR           # cancelled
    env.boxes.answers["askdirectory"] = str(tmp_path / "new")
    env.app.apply_fix(d, "change_folder")
    assert not part.exists()
    assert (d.save_dir, d.path, d.status) == (str(tmp_path / "new"), None,
                                              QUEUED)


def test_fix_start_over(env, make_download, tmp_path):
    part = tmp_path / "f.bin.part"
    part.write_bytes(b"x")
    d, dlg = failed(env, make_download, "file changed on the server",
                    path=str(tmp_path / "f.bin"))
    env.click("Start over", dlg)
    assert not part.exists() and d.segments == [] and d.status == QUEUED


def test_fix_video_setup(env, make_download):
    d, dlg = failed(env, make_download, "this link is a web page, not a file")
    env.click("Copy setup command", dlg)
    assert env.clipboard == "pip install yt-dlp"
    assert "Copied" in env.boxes.text()


@pytest.mark.parametrize("result,text", [
    ("2099.01.01", "updated to 2099.01.01"), (None, "already the latest"),
    (OSError("offline"), "Couldn't update yt-dlp: offline")])
def test_fix_update_ytdlp(env, make_download, monkeypatch, result, text):
    def update(current, force):
        assert force
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(updater, "update", update)
    d, dlg = failed(env, make_download, "weird", "media")
    env.click("Update now", dlg)
    env.wait(lambda: env.boxes.calls)
    assert text in env.boxes.text()


def test_fix_js_helper(env, make_download, monkeypatch):
    steps = [["pip install x", flows.JS_ENGINE_STEP]]
    monkeypatch.setattr(flows, "js_setup_steps", lambda: steps[0])
    d, dlg = failed(env, make_download, media.NEEDS_JS, "media")
    env.click("Set up helper…", dlg)
    assert env.clipboard == "pip install x"
    got = []
    monkeypatch.setattr(env.app, "get_addons",
                        lambda keys, then_retry: got.append((keys, then_retry)))
    steps[0] = [flows.JS_ENGINE_STEP]
    env.app.apply_fix(d, "js_setup")
    assert got == [(["deno"], d)]
    steps[0] = []
    env.app.apply_fix(d, "js_setup")
    assert d.status == QUEUED


def test_unknown_fix_does_nothing(env, make_download):
    d, dlg = failed(env, make_download, "x")
    env.app.apply_fix(d, None)
    assert d.status == ERROR


# ------------------------------------------------------------------- About

def test_about(env, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    dlg = AboutDialog(env.app)
    env.pump()
    from mdi import __version__
    assert __version__ in env.labels(dlg)
    link = [w for w in env.walk(dlg) if w.winfo_class() == "TLabel"
            and "github.com" in str(w.cget("text"))][0]
    link.event_generate("<Button-1>")
    assert opened == [dialogs.PROJECT_URL]
    env.click("Close", dlg)
    dlg = AboutDialog(env.app)
    env.key(dlg, "<Escape>")
    dlg = AboutDialog(env.app)
    env.key(dlg, "<Return>")
    assert not env.dialogs()


@pytest.mark.parametrize("newer,state,text", [
    ("99.0.0", {}, "99.0.0 is available"), (None, {}, "latest version"),
    (None, {"error": "x"}, "Couldn't reach GitHub")])
def test_about_check(env, monkeypatch, newer, state, text):
    monkeypatch.setattr(selfupdate, "enabled", lambda: True)
    monkeypatch.setattr(selfupdate, "check", lambda force: newer)
    monkeypatch.setattr(selfupdate, "load_state", lambda: state)
    dlg = AboutDialog(env.app)
    env.pump()
    env.click("Check for updates", dlg)
    env.wait(lambda: text in dlg.update_note.cget("text"))
    assert dlg.check_btn.instate(["!disabled"])


def test_about_closed_while_checking(env, monkeypatch):
    go = threading.Event()
    monkeypatch.setattr(selfupdate, "enabled", lambda: True)
    monkeypatch.setattr(selfupdate, "check", lambda force: go.wait(10))
    dlg = AboutDialog(env.app)
    env.pump()
    env.click("Check for updates", dlg)
    assert "Checking" in dlg.update_note.cget("text")
    env.click("Close", dlg)
    go.set()
    for _ in range(40):
        env.pump()
        threading.Event().wait(0.01)


# ------------------------------------------------------------------ helper

def test_run_in_background(env):
    ticks, got = [], []
    go = threading.Event()
    run_in_background(env.root, lambda: (go.wait(10), 5)[1],
                      lambda ok, err: got.append((ok, err)),
                      lambda: ticks.append(1), every=10)
    env.wait(lambda: len(ticks) > 2)
    go.set()
    env.wait(lambda: got)
    run_in_background(env.root, lambda: 1 / 0,
                      lambda ok, err: got.append((ok, type(err))), every=10)
    env.wait(lambda: len(got) == 2)
    assert got == [(5, None), (None, ZeroDivisionError)]


assert COMPLETED and PAUSED


def test_settings_keys_work_without_clicking_first(env):
    """Right after opening: Esc closes, Enter saves."""
    dlg, _ = settings(env)
    assert dlg.focus_lastfor() is dlg
    env.key(dlg, "<Escape>")
    assert not env.dialogs()
    dlg, (_, conns, *_) = settings(env)
    env.type_into(conns, "4")
    env.key(conns, "<Return>")
    assert not env.dialogs() and env.m.settings["connections"] == 4
