"""The main window: every button, key, link and label."""

import os
import threading
import time

import pytest
from conftest import close_window, FakeNotifier, sha

from mdi import addons, dialogs, engine, gui, media, selfupdate, texts
from mdi.engine import COMPLETED, DOWNLOADING, ERROR, PAUSED, QUEUED

MB = 1024 * 1024


@pytest.fixture
def filled(window, make_download, manager):
    """A window with one download in each resting state (nothing runs)."""
    def make(*ds, **kw):
        m = manager(max_parallel=0, **kw)      # 0: the queue starts nothing
        m.downloads += ds
        return window(m)
    return make


# ------------------------------------------------------------------- basics

def test_empty_window(env):
    assert env.root.title() == "MDI Downloader"
    assert env.rows() == []
    assert env.app.detail_label.cget("text") == texts.EMPTY_HINT
    assert env.app.status.cget("text").startswith("0 active · 0 B/s")
    env.root.geometry("10x10")
    env.pump()
    assert env.root.winfo_width() >= 640 and env.root.winfo_height() >= 320
    heads = [env.tree.heading(c)["text"] for c in env.tree["columns"]]
    assert heads == ["#", "File", "Size", "Progress", "Speed", "Time left",
                     "Conn.", "Status"]


@pytest.mark.parametrize("name", ["Resume", "Pause", "Remove"])
def test_buttons_with_nothing_selected(filled, make_download, name):
    d = make_download()
    env = filled(d)
    env.click(name)
    assert env.m.downloads == [d] and d.status == PAUSED


def test_rows_show_each_state(filled, make_download):
    ds = [make_download("a.bin", COMPLETED, 2048, 2048),
          make_download("b.bin", PAUSED, 2048, 512, resumable=True),
          make_download("c.bin", PAUSED, 2048, 512),
          make_download("d.bin", ERROR, None, error="HTTP 404 Not Found"),
          make_download("e.bin", QUEUED, None),
          make_download("файл 😀 {x} \\y [z] $w \"q\".bin", PAUSED, 0),
          make_download("v.mp4", DOWNLOADING, 1000, 250, kind="media",
                        speed=100.0)]
    env = filled(*ds)
    env.refresh()
    rows = env.rows()
    assert [r[0] for r in rows] == [str(i) for i in range(1, 8)]
    assert rows[0][1:4] == ("a.bin", "2.0 KB", "100.0%")
    assert rows[0][7] == "Completed"
    assert rows[1][3] == "25.0%" and rows[1][7] == "Paused"
    assert rows[2][7] == "Paused (no resume)"
    assert rows[3][2] == "?" and rows[3][7].startswith("⚠ The file isn't")
    assert rows[4][3] == "" and rows[4][7] == "Queued"
    assert rows[5][1] == ds[5].filename
    assert rows[6][3:7] == ("25.0%", "100 B/s", "0:07", "0")
    assert env.tree.item(ds[3].id, "tags") == (ERROR,)
    assert "1 active · 100 B/s" in env.app.status.cget("text")


def test_all_columns_fit_in_the_window(env):
    env.root.deiconify()
    env.pump()
    assert env.root.winfo_width() == 900          # the size MDI opens with
    total = sum(env.tree.column(c, "width") for c in env.tree["columns"])
    assert total <= env.tree.winfo_width()


def test_finished_video_shows_100_percent_after_reopening(
        filled, make_download, manager):
    env = filled(make_download("v.mp4", COMPLETED, 1000, 1000, kind="media"))
    env.refresh()
    assert env.rows()[0][3] == "100.0%"
    env.m.save()
    again = manager().downloads
    env2 = filled(*again)
    env2.refresh()
    assert env2.rows()[0][3] in ("100.0%", "100%")


def test_one_damaged_entry_doesnt_hide_the_rest(filled, make_download):
    """A hand-edited or damaged list where one size is text."""
    bad = make_download("bad", PAUSED)
    bad.size = "1000"
    env = filled(bad, make_download("good", PAUSED))
    env.app._refresh()
    env.pump()
    shown = [r[1] for r in env.rows()]
    env.take_errors()
    assert "good" in shown


def test_unnamed_download_shows_its_link(filled, make_download):
    d = make_download("x", QUEUED, None)
    d.filename, d.url = None, "http://127.0.0.1:9/dir/"
    env = filled(d)
    env.refresh()
    assert env.rows()[0][1] == d.url


def test_limit_in_the_status_bar(filled):
    env = filled(speed_limit=2.5)
    env.refresh()
    assert "(limit 2.5 MB/s)" in env.app.status.cget("text")


# ----------------------------------------------------------- pause / resume

def test_pause_and_resume_buttons(filled, make_download):
    q, p, e, c = (make_download(s, s) for s in (QUEUED, PAUSED, ERROR,
                                                COMPLETED))
    env = filled(q, p, e, c)
    env.select(q, p, e, c)
    env.click("Resume")
    env.click("Resume")
    assert [d.status for d in (q, p, e, c)] == [QUEUED] * 3 + [COMPLETED]
    env.click("Pause")
    env.click("Pause")
    assert [d.status for d in (q, p, e, c)] == [PAUSED] * 3 + [COMPLETED]


def test_pause_button_leaves_a_failed_download_failed(filled, make_download):
    """Select all, Pause: the failed one must keep its reason and its fix."""
    d = make_download("x", ERROR, error="HTTP 404 Not Found")
    env = filled(d)
    env.select(d)
    env.click("Pause")
    env.refresh()
    assert "isn't at this address" in env.cell(d, "status")


def test_space_toggles(filled, make_download):
    a, b = make_download("a", PAUSED), make_download("b", ERROR)
    env = filled(a, b)
    env.refresh()
    env.select(a, b)
    env.key(env.tree, "<space>")
    assert (a.status, b.status) == (QUEUED, QUEUED)
    env.key(env.tree, "<space>")
    assert (a.status, b.status) == (PAUSED, PAUSED)


# ------------------------------------------------------------ remove / undo

def test_remove_then_undo_with_keys(filled, make_download):
    ds = [make_download(str(i)) for i in range(4)]
    env = filled(*ds)
    env.refresh()
    env.select(ds[1], ds[3])
    env.key(env.tree, "<Delete>")
    env.key(env.tree, "<Delete>")                 # nothing selected any more
    assert env.m.downloads == [ds[0], ds[2]]
    assert env.app.undo_link.winfo_ismapped()
    assert "2 downloads" in env.app.undo_link.cget("text")
    env.key(env.tree, "<Control-z>")
    env.key(env.tree, "<Control-z>")
    assert env.m.downloads == ds
    env.refresh()
    assert [r[0] for r in env.rows()] == ["1", "2", "3", "4"]
    assert env.app.selected() == [ds[1], ds[3]]
    assert not env.app.undo_link.winfo_ismapped()


def test_undo_link_click(filled, make_download):
    d = make_download()
    env = filled(d)
    env.refresh()
    env.select(d)
    env.click("Remove")
    env.app.undo_link.event_generate("<Button-1>")
    env.pump()
    assert env.m.downloads == [d]


def test_undo_expires_and_the_part_file_goes(filled, make_download, tmp_path,
                                             monkeypatch):
    monkeypatch.setattr(gui, "UNDO_SECONDS", 1)
    part = tmp_path / "x.part"
    part.write_bytes(b"x")
    d = make_download("x", path=str(tmp_path / "x"))
    env = filled(d)
    env.refresh()
    env.select(d)
    env.click("Remove")
    env.wait(lambda: not part.exists())
    env.app.undo()
    assert env.m.downloads == []
    assert not env.app.undo_link.winfo_ismapped()


def test_second_removal_finalizes_the_first(filled, make_download, tmp_path):
    a = make_download("a", path=str(tmp_path / "a"))
    b = make_download("b", path=str(tmp_path / "b"))
    for n in "ab":
        (tmp_path / f"{n}.part").write_bytes(b"x")
    env = filled(a, b)
    env.refresh()
    env.select(a)
    env.click("Remove")
    env.select(b)
    env.click("Remove")
    env.wait(lambda: not (tmp_path / "a.part").exists())
    env.app.undo()
    assert env.m.downloads == [b] and (tmp_path / "b.part").exists()


@pytest.mark.parametrize("yes", [False, True])
def test_shift_delete(filled, make_download, tmp_path, yes):
    f = tmp_path / "f.bin"
    f.write_bytes(b"x")
    d = make_download("f.bin", COMPLETED, path=str(f))
    env = filled(d)
    env.refresh()
    env.key(env.tree, "<Shift-Delete>")
    assert env.boxes.calls == []                 # nothing selected
    env.boxes.answers["askyesno"] = yes
    env.select(d)
    env.key(env.tree, "<Shift-Delete>")
    name, args, kw = env.boxes.of("askyesno")[0]
    assert "can't be undone" in args[1] and kw["default"] == "no"
    if yes:
        env.wait(lambda: not f.exists())
        assert env.m.downloads == [] and env.rows() == []
    else:
        assert f.exists() and env.m.downloads == [d]


# --------------------------------------------------------------- selecting

def test_select_all_none_and_arrows(filled, make_download):
    ds = [make_download(str(i)) for i in range(3)]
    env = filled(*ds)
    env.refresh()
    env.key(env.tree, "<Down>")
    assert env.app.selected() == [ds[0]]
    env.key(env.tree, "<Down>")
    assert env.app.selected() == [ds[1]]
    env.key(env.tree, "<Control-a>")
    assert env.app.selected() == ds
    env.key(env.tree, "<Escape>")
    assert env.app.selected() == []
    env.key(env.tree, "<Up>")
    assert env.app.selected() == [ds[0]]


def test_arrows_in_an_empty_list(env):
    env.key(env.tree, "<Down>")
    env.key(env.tree, "<Return>")
    env.key(env.tree, "<space>")
    env.key(env.tree, "<Control-a>")
    assert env.app.selected() == []


# --------------------------------------------------- open, reveal, activate

def center(env, d, col="name"):
    env.tree.see(d.id)
    env.pump()
    x, y, w, h = env.tree.bbox(d.id, col)
    return x + w // 2, y + h // 2


def double_click(env, x, y):
    for seq in ("<Button-1>", "<ButtonRelease-1>", "<Button-1>",
                "<ButtonRelease-1>"):
        env.tree.event_generate(seq, x=x, y=y)
    env.pump()


def test_double_click_opens_a_finished_file(filled, make_download, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    d = make_download("f.txt", COMPLETED, path=str(f))
    env = filled(d)
    env.refresh()
    double_click(env, *center(env, d))
    assert env.opened == [("open", str(f))]


@pytest.mark.parametrize("where", ["header", "empty space"])
def test_double_click_beside_the_rows_does_nothing(filled, make_download,
                                                   tmp_path, where):
    """A finished file is selected; double-clicking elsewhere (say, to widen
    a column) must not open it."""
    f = tmp_path / "f.exe"
    f.write_text("x")
    d = make_download("f.exe", COMPLETED, path=str(f))
    env = filled(d)
    env.refresh()
    env.select(d)
    y = 8 if where == "header" else env.tree.winfo_height() - 10
    assert env.tree.identify_row(y) == ""
    double_click(env, 200, y)
    assert env.opened == []


def test_enter_on_each_state(filled, make_download, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    c = make_download("f.txt", COMPLETED, path=str(f))
    p = make_download("p", PAUSED)
    e = make_download("e", ERROR, error="HTTP 404 Not Found")
    env = filled(c, p, e)
    env.refresh()
    for d in (c, p, e):
        env.select(d)
        env.key(env.tree, "<Return>")
    assert env.opened == [("open", str(f))]
    assert p.status == QUEUED
    assert isinstance(env.dialog(), dialogs.FixDialog)


def test_opening_a_finished_file_that_was_moved_says_so(filled, make_download,
                                                        tmp_path):
    d = make_download("gone", COMPLETED, path=str(tmp_path / "gone"))
    env = filled(d)
    env.refresh()
    env.select(d)
    env.key(env.tree, "<Return>")
    assert env.boxes.calls or env.opened, "Enter did nothing at all"


def test_open_folder(filled, make_download, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    c = make_download("f.txt", COMPLETED, path=str(f))
    p = make_download("p", PAUSED, path=str(tmp_path / "p"))
    env = filled(c, p)
    env.refresh()
    env.click("Open folder")
    env.select(c)
    env.key(env.tree, "<Control-o>")
    env.select(p)
    env.click("Open folder")
    assert env.opened[0] == ("open", env.m.settings["download_dir"])
    assert env.opened[1][1][:2] == ["explorer", "/select,"]
    kind, arg = env.opened[2]
    assert str(tmp_path / "downloads") in str(arg) or \
        arg == os.path.dirname(p.save_dir)


def test_open_folder_that_no_longer_exists_says_so(filled, monkeypatch):
    """os.startfile raises for a missing folder."""
    def startfile(p):
        raise FileNotFoundError(2, "The system cannot find the file", p)
    env = filled()
    monkeypatch.setattr(dialogs.os, "startfile", startfile)
    env.click("Open folder")
    errors = env.take_errors()
    assert env.boxes.calls, errors[0].splitlines()[-1] if errors else ""


# ------------------------------------------------------- detail label / bar

def test_detail_area(filled, make_download):
    f = make_download("f", PAUSED, 1000, 500)
    s = engine.Segment(500, 999, 600)
    s.active = True
    f.segments.append(s)
    v = make_download("v", PAUSED, 1000, 250, kind="media")
    c = make_download("c", COMPLETED)
    n = make_download("n", QUEUED, None)
    e = make_download("e", ERROR, error="HTTP 404 Not Found")
    env = filled(f, v, c, n, e)
    env.refresh()
    canvas = env.app.canvas
    shapes = {}
    for d in (f, v, c, n, e):
        env.select(d)
        shapes[d.filename] = [canvas.type(i) for i in canvas.find_all()]
        text = env.app.detail_label.cget("text")
        assert ("Double-click" in text) if d is e else (d.url in text)
    assert shapes == {"f": ["rectangle", "rectangle", "line"],
                      "v": ["rectangle"], "c": ["rectangle"], "n": [],
                      "e": ["rectangle"] if e.downloaded else []}
    env.key(env.tree, "<Escape>")
    env.refresh()
    assert env.app.detail_label.cget("text") == texts.IDLE_HINT


# ------------------------------------------------------------ shortcuts etc

def test_add_button_and_keys_prefill_the_clipboard(env):
    for text, want in (("  http://127.0.0.1:9/a.zip\n",
                        "http://127.0.0.1:9/a.zip"),
                       ("hello", ""), ("http://a b", ""), ("", "")):
        env.clipboard = text
        for act in (lambda: env.click("Add URL"),
                    lambda: env.key(env.tree, "<Control-v>"),
                    lambda: env.key(env.tree, "<Control-n>")):
            act()
            dlg = env.dialog(dialogs.AddDialog)
            assert dlg.url.get() == want
            dlg.destroy()


@pytest.mark.parametrize("code,ch", [(0x56, "v"), (0x4E, "n")])
def test_ctrl_shortcuts_with_caps_lock_on(env, code, ch):
    """Real key codes with the Caps Lock state bit, as Windows sends them."""
    env.key(env.tree, "<KeyPress>", keycode=code, state=0x0004)
    assert env.dialogs(dialogs.AddDialog), "the plain key code should work"
    env.dialog().destroy()
    env.key(env.tree, "<KeyPress>", keycode=code, state=0x0006)
    assert env.dialogs(dialogs.AddDialog)


def test_f1_help(env):
    env.key(env.tree, "<F1>")
    assert env.boxes.of("showinfo")[0][1][1] == texts.SHORTCUTS_HELP


def test_settings_and_about_buttons(env):
    env.click("Settings")
    assert isinstance(env.dialog(), dialogs.SettingsDialog)
    env.dialog().destroy()
    about = [w for w in env.walk() if w.winfo_class() == "TButton"][6]
    about.invoke()
    env.pump()
    assert isinstance(env.dialog(), dialogs.AboutDialog)


# ------------------------------------------------------------------ closing

@pytest.mark.parametrize("answer", [False, True])
def test_closing_with_active_downloads_asks(filled, make_download, answer):
    d = make_download("x", QUEUED)
    env = filled(d)
    env.boxes.answers["askokcancel"] = answer
    env.app.quit()
    assert "1 download is still running" in env.boxes.text()
    assert env.alive() is not answer
    assert env.app.notifier.closed is answer


def test_closing_idle_doesnt_ask_and_finishes_a_removal(filled, make_download,
                                                        tmp_path):
    (tmp_path / "x.part").write_bytes(b"x")
    d = make_download("x", path=str(tmp_path / "x"))
    env = filled(d)
    env.refresh()
    env.select(d)
    env.click("Remove")
    env.app.quit()
    assert not env.alive() and env.boxes.calls == []
    assert not (tmp_path / "x.part").exists()


# ------------------------------------------------ notifications, clipboard

def test_finish_and_failure_notify(filled, make_download, tmp_path):
    f = tmp_path / "a"
    f.write_text("x")
    a = make_download("a", QUEUED, path=str(f))
    b = make_download("b", QUEUED)
    env = filled(a, b)
    env.refresh()
    a.status = COMPLETED
    env.refresh()
    b.status, b.error = ERROR, "HTTP 404 Not Found"
    env.refresh()
    env.refresh()
    sent = env.app.notifier.sent
    assert [s[0] for s in sent] == ["Download complete", "Download failed"]
    env.app.notifier.click(sent[0][2])
    env.app.notifier.click(None)                    # the tray icon itself
    env.app.notifier.click(("reveal", "no-such-id"))
    env.refresh()
    assert env.opened[0][1][0] == "explorer" and env.app.selected() == [a]
    env.app.notifier.click(sent[1][2])
    env.refresh()
    assert isinstance(env.dialog(), dialogs.FixDialog)


def test_no_notification_while_the_window_is_in_front(filled, make_download,
                                                      monkeypatch):
    a = make_download("a", QUEUED)
    env = filled(a)
    env.refresh()
    monkeypatch.setattr(gui, "is_foreground", lambda h: True)
    a.status = COMPLETED
    env.refresh()
    assert env.app.notifier.sent == []


def test_copied_link_offer(filled, monkeypatch):
    seq = [1]
    monkeypatch.setattr(gui.clipwatch, "sequence", lambda: seq[0])
    env = filled(watch_clipboard=True)

    def copy(text):
        env.clipboard = text
        seq[0] += 1
        env.refresh()
    copy("http://127.0.0.1:9/a.zip")
    copy("http://127.0.0.1:9/a.zip")
    copy("just text")
    sent = env.app.notifier.sent
    assert len(sent) == 1 and "a.zip" in sent[0][1]
    env.app.notifier.click(sent[0][2])
    env.refresh()
    assert env.dialog(dialogs.AddDialog).url.get().endswith("/a.zip")
    env.dialog().destroy()
    env.app.set_clipboard_watch(False)
    copy("http://127.0.0.1:9/b.zip")
    env.app.set_clipboard_watch(True)
    env.refresh()
    assert len(sent) == 1


def test_browser_request_brings_the_window_back(env):
    from mdi.nmhost import write_inbox
    env.root.withdraw()
    write_inbox("http://127.0.0.1:9/x", directory=env.m.inbox)
    env.refresh()
    assert env.root.state() == "normal" and len(env.rows()) == 1


# ------------------------------------------------------------- update link

@pytest.fixture
def updatable(monkeypatch):
    monkeypatch.setattr(selfupdate, "enabled", lambda: True)
    monkeypatch.setattr(selfupdate, "latest_known", "99.0.0")
    launched = []
    monkeypatch.setattr(selfupdate, "launch", launched.append)
    return launched


def test_update_link_appears_by_itself(env, updatable):
    env.refresh()
    link = env.app.update_link
    assert link.winfo_ismapped() and "99.0.0" in link.cget("text")


def test_update_cancelled(env, updatable, monkeypatch):
    monkeypatch.setattr(selfupdate, "download", lambda *a: 1 / 0)
    env.refresh()
    env.app.update_link.event_generate("<Button-1>")
    env.pump()
    assert env.boxes.of("askokcancel") and not env.app._update_busy


def test_update_downloads_installs_and_closes(env, updatable, monkeypatch):
    go = threading.Event()

    def download(version, progress):
        progress(42)
        go.wait(10)
        return "setup.exe"
    monkeypatch.setattr(selfupdate, "download", download)
    env.boxes.answers["askokcancel"] = True
    env.refresh()
    env.app.update_app()
    env.app.update_app()                              # impatient second click
    env.wait(lambda: "42%" in env.app.update_link.cget("text"))
    assert len(env.boxes.of("askokcancel")) == 1
    go.set()
    env.wait(lambda: updatable)
    env.wait(lambda: not env.alive())
    assert updatable == ["setup.exe"]


def test_update_download_failure(env, updatable, monkeypatch):
    def download(version, progress):
        raise OSError("no network")
    monkeypatch.setattr(selfupdate, "download", download)
    env.boxes.answers["askokcancel"] = True
    env.refresh()
    env.app.update_app()
    env.wait(lambda: env.boxes.of("showerror"))
    assert "no network" in env.boxes.text() and env.alive()
    assert "Update" in env.app.update_link.cget("text")


def test_installer_that_wont_start_is_reported(env, updatable, monkeypatch):
    """Antivirus blocks the installer: MDI must not just disappear."""
    def launch(path):
        raise OSError(5, "Access is denied")
    monkeypatch.setattr(selfupdate, "launch", launch)
    monkeypatch.setattr(selfupdate, "download", lambda v, p: "setup.exe")
    env.boxes.answers["askokcancel"] = True
    env.app.update_app()
    env.wait(lambda: not env.alive() or env.boxes.of("showerror"))
    assert env.boxes.of("showerror")


# ----------------------------------------------------------- HD video link

def test_helper_link(env, monkeypatch):
    need = ["ffmpeg", "deno"]
    monkeypatch.setattr(addons, "missing", lambda: list(need))
    env.app.show_addon_link()
    env.pump()
    link = env.app.addon_link
    assert link.winfo_ismapped() and "HD video" in link.cget("text")
    link.event_generate("<Button-1>")                     # answered "Cancel"
    env.pump()
    assert not env.app._addon_busy

    go = threading.Event()

    def install(keys, progress):
        progress("ffmpeg (1/2): 10%")
        go.wait(10)
        need.clear()
    monkeypatch.setattr(addons, "install", install)
    env.boxes.answers["askokcancel"] = True
    env.app.get_addons()
    env.app.get_addons()
    env.wait(lambda: "10%" in link.cget("text"))
    go.set()
    env.wait(lambda: env.boxes.of("showinfo"))
    assert not link.winfo_ismapped()
    assert len(env.boxes.of("askokcancel")) == 2


def test_helper_failure(env, monkeypatch):
    monkeypatch.setattr(addons, "missing", lambda: ["deno"])

    def install(keys, progress):
        raise ValueError("checksum")
    monkeypatch.setattr(addons, "install", install)
    env.boxes.answers["askokcancel"] = True
    env.app.get_addons()
    env.wait(lambda: env.boxes.of("showerror"))
    env.pump()
    assert "checksum" in env.boxes.text()
    assert env.app.addon_link.winfo_ismapped()


# ---------------------------------------------------------- responsiveness

def test_thousands_of_rows_refresh_quickly(filled, make_download):
    env = filled(*[make_download(f"{i}.bin") for i in range(3000)])
    env.refresh()
    t = time.perf_counter()
    for _ in range(5):
        env.app._refresh_once()
    assert (time.perf_counter() - t) / 5 < 0.1
    env.key(env.tree, "<Control-a>")
    t = time.perf_counter()
    env.app.remove()
    env.app.undo()
    assert time.perf_counter() - t < 5


def test_adding_a_big_playlist_doesnt_freeze_the_window(filled):
    """MDI accepts playlists of up to 1000 videos. The window's thread may
    not be busy for longer than about a second."""
    env = filled()
    urls = [f"http://127.0.0.1:9/watch?v={i:011}" for i in range(1000)]
    t = time.perf_counter()
    assert env.app.add_many(urls, None, "List", 8) == 1000
    assert time.perf_counter() - t < 1


def test_background_threads_never_touch_widgets(window, server):
    env = window(guard=True)
    data = os.urandom(3 * MB)
    d = env.m.add(server.add("/f.bin", data))
    bad = env.m.add(server.url("/none"))
    env.wait(lambda: d.status == COMPLETED and bad.status == ERROR)
    dlg = dialogs.AddDialog(env.app, "https://www.youtube.com/playlist?list=1")
    env.pump()
    dlg.destroy()
    env.app.quit()


def test_playlist_is_read_off_the_window_thread(env, monkeypatch):
    who = []

    def expand(url):
        who.append(threading.current_thread())
        return "T", []
    monkeypatch.setattr(media, "expand_playlist", expand)
    dlg = dialogs.AddDialog(env.app, "https://www.youtube.com/playlist?list=1")
    dlg.whole.set(True)
    env.click("Start", dlg)
    env.wait(lambda: who)
    assert who[0] is not threading.main_thread()
    env.wait(lambda: "no videos" in dlg.note.cget("text"))


# --------------------------------------------------------------- workflows

def test_journey_paste_download_open(window, server):
    env = window()
    data = os.urandom(3 * MB)
    env.clipboard = server.add("/dir/report.pdf", data)
    env.key(env.tree, "<Control-v>")
    dlg = env.dialog(dialogs.AddDialog)
    env.key(env.entries(dlg)[0], "<Return>")
    assert not env.dialogs()
    d = env.m.downloads[0]
    env.wait(lambda: d.status == COMPLETED)
    env.refresh()
    env.wait(lambda: env.cell(d, "status") == "Completed")
    assert env.cell(d, "progress") == "100.0%"
    env.select(d)
    env.key(env.tree, "<Return>")
    assert env.opened == [("open", d.path)] and sha(d.path) == sha(data)


def test_journey_pause_close_reopen_resume(window, server, manager):
    env = window()
    data = os.urandom(5 * MB)
    gate = threading.Event()
    d = env.m.add(server.add("/f.bin", data, gate=gate))
    env.wait(lambda: d.downloaded > 0)
    env.wait(lambda: env.tree.exists(d.id))
    env.select(d)
    env.click("Pause")
    gate.set()
    env.wait(lambda: d.status == PAUSED)
    env.app.quit()
    assert not env.alive()

    env2 = window(manager())
    d2 = env2.m.downloads[0]
    assert d2.status == PAUSED and 0 < d2.downloaded < len(data)
    env2.refresh()
    env2.select(d2)
    env2.click("Resume")
    env2.wait(lambda: d2.status == COMPLETED, 30)
    assert sha(d2.path) == sha(data)


def test_journey_close_mid_download_and_reopen(window, server, manager):
    env = window()
    env.boxes.answers["askokcancel"] = True
    data = os.urandom(5 * MB)
    gate = threading.Event()
    d = env.m.add(server.add("/f.bin", data, gate=gate))
    env.wait(lambda: d.downloaded > 0)
    threading.Timer(0.2, gate.set).start()
    env.app.quit()
    env2 = window(manager())
    d2 = env2.m.downloads[0]
    env2.wait(lambda: d2.status == COMPLETED, 30)
    assert sha(d2.path) == sha(data)


def test_journey_fix_a_dead_link(window, server):
    env = window()
    d = env.m.add(server.url("/old.zip"))
    env.wait(lambda: d.status == ERROR)
    env.refresh()
    env.select(d)
    env.key(env.tree, "<Return>")
    env.boxes.answers["askstring"] = server.add("/new.zip", b"zip")
    env.click("Paste new link…", env.dialog(dialogs.FixDialog))
    env.wait(lambda: d.status == COMPLETED)
    assert open(d.path, "rb").read() == b"zip"


def test_journey_remove_while_running_then_undo(window, server):
    env = window()
    data = os.urandom(4 * MB)
    gate = threading.Event()
    d = env.m.add(server.add("/f.bin", data, gate=gate))
    env.wait(lambda: d.downloaded > 0 and env.tree.exists(d.id))
    env.select(d)
    env.click("Remove")
    env.app.undo()
    gate.set()
    env.wait(lambda: d.status == COMPLETED, 30)
    assert sha(d.path) == sha(data) and len(env.rows()) == 1


def test_two_clicks_on_every_button_with_a_running_download(window, server):
    env = window()
    d = env.m.add(server.add("/f.bin", b"x" * 3 * MB, delay=0.02))
    env.wait(lambda: d.downloaded > 0 and env.tree.exists(d.id))
    env.select(d)
    for name in ("Pause", "Pause", "Resume", "Resume", "Pause", "Resume",
                 "Remove", "Remove"):
        env.click(name)
    env.app.undo()
    env.wait(lambda: d.status == COMPLETED, 60)


# ----------------------------------------------------------------- start-up

@pytest.fixture
def start(monkeypatch, tmp_path, window):
    """Run the real gui.main() with mainloop() replaced by one update."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    ran = []

    def loop(root, n=0):
        root.update()
        ran.append([str(c.cget("text")) for c in root.winfo_children()
                    if c.winfo_class() == "TLabel"])
        env = type("E", (), {"root": root, "alive": lambda s: True})()
        close_window(env)
    monkeypatch.setattr(gui.tk.Tk, "mainloop", loop)
    monkeypatch.setattr(gui.updater, "update_in_background", lambda v: None)
    managers = []
    real = gui.Manager

    def make():
        managers.append(real())
        return managers[-1]
    monkeypatch.setattr(gui, "Manager", make)
    yield lambda argv: (gui.main(argv), managers, ran)[1:]
    for m in managers:
        m._stop.set()


def test_start_with_links(start):
    managers, ran = start(["http://127.0.0.1:9/a", "junk"])
    assert [d.url for d in managers[0].downloads] == ["http://127.0.0.1:9/a"]
    assert len(ran) == 1


def test_installed_app_checks_for_updates_at_start(start, monkeypatch):
    called = []
    monkeypatch.setattr(selfupdate, "enabled", lambda: True)
    monkeypatch.setattr(selfupdate, "check_in_background",
                        lambda: called.append("check"))
    monkeypatch.setattr(selfupdate, "cleanup", lambda: called.append("clean"))
    start([])
    assert called == ["clean", "check"]


def test_second_start_hands_over_links(start, tmp_path, monkeypatch):
    from mdi import safety
    from conftest import Boxes
    boxes = Boxes()
    monkeypatch.setattr(gui, "messagebox", boxes)
    lock = safety.acquire_instance_lock()
    try:
        managers, ran = start(["http://127.0.0.1:9/a", "junk"])
        assert managers == [] and boxes.calls == []
        assert len(os.listdir(tmp_path / "MDI" / "inbox")) == 1
        start([])
        assert "already running" in boxes.text()
    finally:
        lock.close()


def test_missing_icons_dont_stop_the_app(window, monkeypatch, tmp_path):
    monkeypatch.setattr(gui, "ASSETS", str(tmp_path))
    monkeypatch.setattr(dialogs, "ASSETS", str(tmp_path))
    env = window()
    gui.set_icon(env.root)
    dialogs.AboutDialog(env.app)
    env.click("About")


assert DOWNLOADING and FakeNotifier


def test_scrollbar_is_visible(env):
    env.root.deiconify()
    env.pump()
    bar = next(w for w in env.tree.master.winfo_children()
               if w.winfo_class() == "TScrollbar")
    assert bar.winfo_ismapped() and bar.winfo_width() >= 10
    assert bar.winfo_x() + bar.winfo_width() <= env.tree.master.winfo_width()


def test_pausing_shows_until_it_has_stopped(filled, make_download):
    d = make_download("a.bin", DOWNLOADING, 1000, 10, resumable=True)
    env = filled(d)
    go = threading.Event()
    d._thread = threading.Thread(target=go.wait, args=(20,), daemon=True)
    d._thread.start()
    env.refresh()
    assert env.cell(d, "status") == "Downloading"
    d.pause()
    env.refresh()
    assert env.cell(d, "status") == "Pausing…"
    go.set()
    d._thread.join()


def test_downloads_go_on_if_the_installer_wont_start(env, updatable, server,
                                                     monkeypatch):
    def launch(path):
        raise OSError(5, "Access is denied")
    monkeypatch.setattr(selfupdate, "launch", launch)
    monkeypatch.setattr(selfupdate, "download", lambda v, p: "setup.exe")
    env.boxes.answers["askokcancel"] = True
    gate = threading.Event()
    data = os.urandom(3 * MB)
    d = env.m.add(server.add("/f.bin", data, gate=gate))
    env.wait(lambda: d.downloaded > 0)
    env.app.update_app()
    env.wait(lambda: env.boxes.of("showerror"))
    gate.set()
    env.wait(lambda: d.status == COMPLETED)
    assert sha(d.path) == sha(data)
    assert env.app.update_link.winfo_ismapped()
    assert not env.app.notifier.closed


def test_password_isnt_shown(filled, make_download):
    d = make_download("", PAUSED)
    d.filename, d.url = None, "http://me:hunter2@127.0.0.1:9/"
    env = filled(d)
    env.select(d)
    env.refresh()
    assert "hunter2" not in env.cell(d, "name")
    assert "hunter2" not in env.app.detail_label.cget("text")


@pytest.mark.parametrize("error,word", [
    (FileNotFoundError(2, "not found"), "exist any more"),
    (PermissionError(13, "Access is denied"), "Access is denied")])
def test_a_file_that_wont_open_is_explained(filled, make_download, tmp_path,
                                            monkeypatch, error, word):
    f = tmp_path / "f.bin"
    if isinstance(error, PermissionError):
        f.write_bytes(b"x")
    d = make_download("f.bin", COMPLETED, path=str(f))
    env = filled(d)
    env.refresh()
    env.select(d)

    def startfile(p):
        raise error
    monkeypatch.setattr(dialogs.os, "startfile", startfile)
    env.key(env.tree, "<Return>")
    assert env.boxes.of("showerror")
    assert word in env.boxes.text() and str(f) in env.boxes.text()
