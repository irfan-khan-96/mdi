"""Harness for driving the real window against a local file server."""

import gc
import hashlib
import logging
import re
import threading
import time
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import ttk

import pytest

from mdi import dialogs, engine, flows, gui, media, selfupdate
from mdi.manager import Manager


def bug(number, why, raises=None):
    """A correct test that fails because of a known bug (see BUGS.md).
    Strict: once the bug is fixed the test must lose this mark."""
    return pytest.mark.xfail(
        strict=True, reason=f"BUG-{number:02}: {why}",
        raises=raises or (AssertionError, pytest.fail.Exception))


def wait_for(cond, timeout=15.0, pump=None, what="condition"):
    """Poll ``cond`` until true. ``pump`` runs between polls (Tk events)."""
    end = time.monotonic() + timeout
    while True:
        got = cond()
        if got:
            return got
        if time.monotonic() > end:
            raise AssertionError(f"timed out after {timeout}s waiting for {what}")
        if pump:
            pump()
        time.sleep(0.01)


def sha(data) -> str:
    if not isinstance(data, bytes):
        with open(data, "rb") as f:
            data = f.read()
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------- file server

class Resource:
    """One URL. ``plan`` is a list of status codes used up before the normal
    answer; ``gate`` holds the body back after ``free`` bytes."""

    def __init__(self, data=b"", *, ranges=True, headers=None, ctype=None,
                 length=True, redirect=None, plan=(), gate=None, free=327680,
                 delay=0.0, drop=0, etag='"v1"', status=None, chunked=False,
                 plan_ranges_only=False, before=None):
        self.data, self.ranges, self.headers = data, ranges, headers or {}
        self.ctype, self.length, self.redirect = ctype, length, redirect
        self.plan, self.gate, self.free = list(plan), gate, free
        self.delay, self.drop, self.etag = delay, drop, etag
        self.status, self.chunked = status, chunked
        self.plan_ranges_only, self.before = plan_ranges_only, before
        self.lock = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        srv = self.server
        rng = self.headers.get("Range")
        srv.seen.append((self.headers.get("Host", "").rsplit(":", 1)[0],
                         self.path, dict(self.headers), rng))
        res = srv.routes.get(self.path.split("?")[0])
        if res is None:
            return self.send_error(404)
        if res.before:
            res.before(self)
        if res.redirect:
            self.send_response(302)
            self.send_header("Location", res.redirect)
            return self.end_headers()
        with res.lock:
            planned = None
            if res.plan and not (res.plan_ranges_only and rng == "bytes=0-"):
                planned = res.plan.pop(0)
            drop = res.drop > 0 and rng != "bytes=0-"
            if drop:
                res.drop -= 1
        if planned:
            self.send_response(planned)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        data = res.data
        start, end = 0, len(data) - 1
        m = re.match(r"bytes=(\d+)-(\d*)", rng or "")
        if m and res.ranges and data:
            start = int(m.group(1))
            end = min(end, int(m.group(2)) if m.group(2) else end)
            if start > end:
                return self.send_error(416)
            self.send_response(res.status or 206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        elif m and res.ranges:
            return self.send_error(416)
        else:
            self.send_response(res.status or 200)
        if res.length:
            self.send_header("Content-Length", str(end - start + 1))
        if res.etag:
            self.send_header("ETag", res.etag)
        if res.ctype:
            self.send_header("Content-Type", res.ctype)
        for k, v in res.headers.items():
            self.send_header(k, v)
        self.end_headers()
        body = data[start:end + 1]
        try:
            for i in range(0, len(body), 65536):
                if drop and i >= len(body) // 2:
                    self.wfile.flush()
                    self.connection.close()
                    return
                if res.gate is not None and i >= res.free and \
                        rng != "bytes=0-":
                    while not res.gate.wait(0.1):
                        if srv.closing:
                            return
                self.wfile.write(body[i:i + 65536])
                if res.delay:
                    time.sleep(res.delay)
        except (OSError, ValueError):
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.routes, self.seen, self.closing = {}, [], False
        threading.Thread(target=self.serve_forever, args=(0.02,),
                         daemon=True).start()

    def handle_error(self, *a):
        pass

    def add(self, path, data=b"", **kw):
        self.routes[path] = Resource(data, **kw)
        return self.url(path)

    def url(self, path, host="127.0.0.1"):
        return f"http://{host}:{self.server_port}{path}"

    def stop(self):
        self.closing = True
        self.shutdown()
        self.server_close()


@pytest.fixture
def server():
    s = Server()
    yield s
    s.stop()


@pytest.fixture
def manager(tmp_path):
    made = []

    def make(name="state", **settings):
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        m = Manager(str(folder / "mdi.json"), str(folder / "inbox"))
        m.settings["download_dir"] = str(tmp_path / "downloads")
        m.settings.update(settings)
        made.append(m)
        return m
    yield make
    for m in made:
        stop_manager(m)
    engine.LIMITER.set(0)


def stop_manager(m):
    m._stop.set()
    m._thread.join(5)
    for d in m.downloads:
        d._halt.set()


# ------------------------------------------------------------------ window

class Boxes:
    """Stands in for messagebox, filedialog and simpledialog. Answers come
    from ``answers``; every call is recorded."""

    def __init__(self):
        self.calls, self.answers = [], {}

    def __getattr__(self, name):
        if name.startswith("_") or name not in (
                "showinfo", "showerror", "showwarning", "askyesno",
                "askokcancel", "askdirectory", "askstring"):
            raise AttributeError(name)

        def call(*args, **kw):
            self.calls.append((name, args, kw))
            default = {"askyesno": False, "askokcancel": False,
                       "askdirectory": "", "askstring": None}.get(name, "ok")
            return self.answers.get(name, default)
        return call

    def of(self, name):
        return [c for c in self.calls if c[0] == name]

    def text(self):
        return "\n".join(str(a) for _, args, _ in self.calls for a in args)


class FakeNotifier:
    def __init__(self):
        import queue
        self.clicks, self.sent, self.closed = queue.Queue(), [], False

    def notify(self, title, text, payload=None):
        self.sent.append((title, text, payload))

    def click(self, payload):
        self.clicks.put(("notification", payload))

    def close(self):
        self.closed = True


class _Catch(logging.Handler):
    def __init__(self, into):
        super().__init__(logging.ERROR)
        self.into = into

    def emit(self, record):
        import traceback
        tb = "".join(traceback.format_exception(*record.exc_info)) \
            if record.exc_info else ""
        self.into.append(record.getMessage() + "\n" + tb)


class ThreadGuard:
    """Wraps the Tcl interpreter and notes calls from other threads."""

    def __init__(self, tkapp, errors):
        self.__dict__.update(_tk=tkapp, _errors=errors,
                             _owner=threading.get_ident())

    def __getattr__(self, name):
        if threading.get_ident() != self._owner:
            self._errors.append(f"Tk .{name} used from thread "
                                f"{threading.current_thread().name}")
        return getattr(self._tk, name)

    def __setattr__(self, name, value):
        setattr(self._tk, name, value)


class Env:
    """The running window plus what tests need to drive and inspect it."""

    def __init__(self, root, manager, app, boxes, errors, opened):
        self.root, self.m, self.app = root, manager, app
        self.boxes, self.errors, self.opened = boxes, errors, opened
        self.clipboard = ""

    @property
    def tree(self):
        return self.app.tree

    def pump(self):
        self.root.update()

    def wait(self, cond, timeout=15.0, what="condition"):
        return wait_for(cond, timeout, self.pump, what)

    def refresh(self):
        self.app._refresh_once()
        self.pump()

    def take_errors(self):
        got = list(self.errors)
        self.errors.clear()
        return got

    def rows(self):
        return [self.tree.item(i, "values") for i in self.tree.get_children()]

    def cell(self, d, col):
        return self.tree.set(d.id, col)

    def select(self, *ds):
        self.tree.selection_set([d.id for d in ds])
        self.pump()

    def walk(self, top=None):
        for w in (top or self.root).winfo_children():
            yield w
            yield from self.walk(w)

    def button(self, text, top=None):
        for w in self.walk(top):
            if isinstance(w, (ttk.Button, ttk.Checkbutton)) and \
                    str(w.cget("text")) == text and \
                    (top is not None or w.winfo_toplevel() is self.root):
                return w
        raise AssertionError(f"no button {text!r}")

    def click(self, text, top=None):
        self.button(text, top).invoke()
        if self.alive():
            self.pump()

    def alive(self):
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False

    def dialogs(self, kind=tk.Toplevel):
        return [w for w in self.root.winfo_children() if isinstance(w, kind)]

    def dialog(self, kind=tk.Toplevel):
        found = self.dialogs(kind)
        assert found, f"no {kind.__name__} is open"
        return found[-1]

    def entries(self, top):
        return [w for w in self.walk(top)
                if type(w) in (ttk.Entry, ttk.Spinbox)]

    def type_into(self, entry, text):
        entry.delete(0, "end")
        entry.insert(0, text)
        self.pump()

    def key(self, widget, sequence, **kw):
        """A key press on a visible, focused widget."""
        top = widget.winfo_toplevel()
        top.deiconify()
        top.lift()
        self.wait(widget.winfo_viewable, what="widget to be visible")

        def focused():
            widget.focus_force()
            self.pump()
            return self.root.focus_get() is widget
        self.wait(focused, what="keyboard focus")
        widget.event_generate(sequence, **kw)
        if self.alive():
            self.pump()

    def labels(self, top):
        return "\n".join(str(w.cget("text")) for w in self.walk(top)
                         if isinstance(w, ttk.Label))


def close_window(env):
    """Cancel every pending after() callback, then destroy the window."""
    if not env.alive():
        return
    for job in env.root.tk.splitlist(env.root.tk.call("after", "info")):
        env.root.after_cancel(job)
    env.root.destroy()


@pytest.fixture
def window(tmp_path, monkeypatch, manager):
    """Factory: ``env = window()`` opens the real main window."""
    envs, errors = [], []
    boxes, opened = Boxes(), []
    for mod in (gui, dialogs, flows):
        monkeypatch.setattr(mod, "messagebox", boxes)
    for mod in (dialogs, flows):
        monkeypatch.setattr(mod, "filedialog", boxes)
    monkeypatch.setattr(flows, "simpledialog", boxes)
    monkeypatch.setattr(gui, "Notifier", FakeNotifier)
    monkeypatch.setattr(gui, "is_foreground", lambda hwnd: False)
    monkeypatch.setattr(dialogs.os, "startfile",
                        lambda p: opened.append(("open", p)), raising=False)
    monkeypatch.setattr(dialogs.subprocess, "Popen",
                        lambda args, **k: opened.append(("run", args)))
    monkeypatch.setattr(selfupdate, "latest_known", None)
    if media._extractors is None:         # load once; about a second
        media.warm_up()
        wait_for(lambda: media._extractors is not None, 60)
    catch = _Catch(errors)
    logging.getLogger("mdi").addHandler(catch)

    def make(m=None, guard=False, **settings):
        m = m or manager(**settings)
        root = tk.Tk()
        if guard:
            root.tk = ThreadGuard(root.tk, errors)
        env = None

        def clip_get(**kw):
            if not env or not env.clipboard:
                raise tk.TclError("CLIPBOARD selection doesn't exist")
            return env.clipboard
        root.clipboard_get = clip_get
        root.clipboard_clear = lambda **k: setattr(env, "clipboard", "")
        root.clipboard_append = lambda s, **k: setattr(
            env, "clipboard", env.clipboard + s)
        app = gui.App(root, m)
        env = Env(root, m, app, boxes, errors, opened)

        def failed(*exc):
            import traceback
            errors.append("".join(traceback.format_exception(*exc)))
        root.report_callback_exception = failed
        root.update()
        envs.append(env)
        return env

    yield make
    for env in envs:
        stop_manager(env.m)
        close_window(env)
    logging.getLogger("mdi").removeHandler(catch)
    envs.clear()
    gc.collect()                 # Tk objects must die on this thread
    assert not errors, "errors inside the window:\n" + "\n".join(errors)


@pytest.fixture
def env(window):
    return window()


@pytest.fixture
def make_download(tmp_path):
    """A list entry in any state, without running it."""
    def make(name="file.bin", status=engine.PAUSED, size=1000, got=0,
             error="", kind="file", **attrs):
        d = engine.Download(f"http://127.0.0.1:9/{name}",
                            str(tmp_path / "downloads"))
        d.filename, d.status, d.size, d.error, d.kind = (
            name, status, size, error, kind)
        if kind == "media":
            d._media_got = got
        elif size:
            d.segments = [engine.Segment(0, size - 1, got)]
        for k, v in attrs.items():
            setattr(d, k, v)
        return d
    return make


@pytest.fixture
def quick(monkeypatch):
    """Retries wait milliseconds rather than seconds."""
    class Halt(threading.Event().__class__):
        def wait(self, timeout=None):
            return super().wait(None if timeout is None
                                else min(timeout, 0.02))
    real = engine.Download.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        self._halt = Halt()
    monkeypatch.setattr(engine.Download, "__init__", init)
