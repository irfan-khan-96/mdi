"""The list, the queue and what survives a restart."""

import ctypes
import json
import os
import sys
import threading
import time
from contextlib import contextmanager

import pytest
from conftest import sha, stop_manager, wait_for

from mdi import engine, media
from mdi import manager as mgr
from mdi.engine import (COMPLETED, DOWNLOADING, ERROR, PAUSED, QUEUED,
                        Download)
from mdi.nmhost import write_inbox

MB = 1024 * 1024


@contextmanager
def locked(path):
    """Hold a file open with no sharing, like antivirus or a backup tool."""
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = ctypes.c_void_p
    h = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    assert h not in (None, ctypes.c_void_p(-1).value)
    try:
        yield
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


def write_state(tmp_path, data, name="state"):
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    p = folder / "mdi.json"
    p.write_text(data if isinstance(data, str) else json.dumps(data),
                 encoding="utf-8")
    return p


# ------------------------------------------------------------- persistence

def test_everything_survives_a_restart(manager, tmp_path):
    m = manager(connections=5, max_parallel=2, speed_limit=1.5,
                watch_clipboard=True)
    d = m.add("http://127.0.0.1:9/файл%20x.zip?a=1&b=2", start=False,
              headers={"Cookie": "s=1", "Referer": "http://r/"},
              filename="名前 😀.zip", quality="720", connections=3)
    d.size, d.resumable, d.etag, d.path = 1000, True, '"e"', "C:\\x\\y.zip"
    d.segments = [engine.Segment(0, 499, 100), engine.Segment(500, 999, 600)]
    d.error = "HTTP 404 Not Found"
    assert m.save()
    m2 = manager()
    e = m2.downloads[0]
    assert e.to_dict() == d.to_dict()
    assert e.downloaded == 200
    del m.settings["download_dir"], m2.settings["download_dir"]
    assert m2.settings == m.settings


def test_cookies_are_encrypted_on_disk_and_forgotten(manager):
    m = manager()
    d = m.add("http://127.0.0.1:9/x", headers={"Cookie": "SECRET=1"},
              start=False)
    with open(m.store_path, encoding="utf-8") as f:
        assert "SECRET" not in f.read()
    d.status = COMPLETED
    m.save()
    assert d.headers == {}


@pytest.mark.parametrize("text", ["", "{", "[]", "null", "\"x\"", "\x00" * 50,
                                  '{"downloads": 5, "settings": 7}'])
def test_corrupt_state_starts_empty_and_is_kept(manager, tmp_path, text):
    p = write_state(tmp_path, text)
    m = manager()
    assert m.downloads == [] and m.settings["connections"] == 8
    if "downloads" not in text:
        assert (tmp_path / "state" / "mdi.json.damaged").read_text(
            encoding="utf-8") == text
    assert p.name


def test_state_that_isnt_utf8(manager, tmp_path):
    p = write_state(tmp_path, "{}")
    p.write_bytes(b'{"settings": "\xff\xfe"}')
    assert manager().downloads == []
    assert (tmp_path / "state" / "mdi.json.damaged").exists()


def test_one_bad_record_doesnt_lose_the_others(manager, tmp_path):
    good = Download("http://127.0.0.1:9/ok", "d")
    good.status = PAUSED
    rec = good.to_dict()
    bad = [None, 5, {}, dict(rec, url="file:///x"), dict(rec, segments=[[]]),
           dict(rec, connections="8"), dict(rec, filename=5)]
    write_state(tmp_path, {"settings": {}, "downloads": bad + [rec]})
    assert [d.id for d in manager().downloads] == [good.id]


@pytest.mark.parametrize("given,want", [
    ({"connections": 99, "max_parallel": 0, "speed_limit": -4},
     (32, 1, 0.0)),
    ({"connections": "x", "max_parallel": None, "speed_limit": "fast"},
     (8, 3, 0.0)),
    ({"connections": 2.9, "speed_limit": 1e99}, (2, 3, 10000.0))])
def test_settings_out_of_range(manager, tmp_path, given, want):
    write_state(tmp_path, {"settings": given})
    s = manager().settings
    assert (s["connections"], s["max_parallel"], s["speed_limit"]) == want


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file locks")
def test_list_locked_at_start_isnt_lost(manager, tmp_path):
    """Antivirus or a backup holds mdi.json while MDI starts. Once it lets
    go, MDI must not replace the user's list with an empty one."""
    d = Download("http://127.0.0.1:9/precious", "d")
    d.status = PAUSED
    p = write_state(tmp_path, {"settings": {}, "downloads": [d.to_dict()]})
    with locked(p):
        m = manager()
    m.save()                             # the scheduler does this within 10 s
    kept = "".join(f.read_text(encoding="utf-8")
                   for f in (tmp_path / "state").iterdir() if f.is_file())
    assert "precious" in kept


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file locks")
def test_locked_list_comes_back_by_itself(manager, tmp_path):
    d = Download("http://127.0.0.1:9/precious", "d")
    d.status = PAUSED
    p = write_state(tmp_path, {"settings": {"connections": 5},
                               "downloads": [d.to_dict()]})
    with locked(p):
        m = manager()
        m.add("http://127.0.0.1:9/new", start=False)
        assert m.save() is False
    wait_for(lambda: len(m.downloads) == 2)    # the scheduler's next save
    assert [x.url[-3:] for x in m.downloads] == ["ous", "new"]
    assert m.settings["connections"] == 5
    assert m.save() is True
    assert len(manager().downloads) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file locks")
def test_locked_while_saving_is_retried(manager, tmp_path):
    m = manager()
    m.add("http://127.0.0.1:9/a", start=False)
    with locked(m.store_path):
        m.add("http://127.0.0.1:9/b", start=False)
        assert m.save() is False
    assert m.save() is True
    assert len(manager().downloads) == 2


def test_crash_while_writing_keeps_the_old_list(manager, monkeypatch):
    m = manager()
    m.add("http://127.0.0.1:9/a", start=False)

    def boom(*a, **k):
        a[1].write('{"settings": {}, "downl')
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(mgr.json, "dump", boom)
    assert m.save() is False
    monkeypatch.undo()
    assert len(manager().downloads) == 1


# ------------------------------------------------------------------- queue

def test_parallel_limit_and_order(manager, server):
    gate = threading.Event()
    m = manager(max_parallel=2)
    ds = [m.add(server.add(f"/{i}.bin", b"x" * 400_000, gate=gate, free=0,
                           ranges=False)) for i in range(4)]
    wait_for(lambda: sum(d.status == DOWNLOADING for d in ds) == 2)
    time.sleep(1.2)
    assert [d.status for d in ds] == [DOWNLOADING] * 2 + [QUEUED] * 2
    gate.set()
    wait_for(lambda: all(d.status == COMPLETED for d in ds), 30)


def test_a_failure_doesnt_block_the_queue(manager, server):
    m = manager(max_parallel=1)
    bad = m.add(server.url("/missing"))
    good = m.add(server.add("/ok", b"x"))
    wait_for(lambda: good.status == COMPLETED)
    assert bad.status == ERROR


@pytest.mark.parametrize("url", [
    "", "   ", "notaurl", "ftp://x/y", "file:///c:/x", "javascript:alert(1)",
    "http://", "http:///x", "http://a b/", "http://x/\ny", "http://[::1",
    "http://x/" + "a" * 9000, None, 5, b"http://x/"])
def test_bad_links_are_refused(manager, url):
    m = manager()
    with pytest.raises(ValueError):
        m.add(url)
    assert m.downloads == []


def test_spaces_around_a_link_are_trimmed(manager):
    assert manager().add("  http://127.0.0.1:9/x\n", start=False).url == \
        "http://127.0.0.1:9/x"


@pytest.mark.parametrize("url", ["http://127.0.0.1:abc/x",
                                 "http://127.0.0.1:99999/x"])
def test_impossible_port_is_refused_at_once(manager, url):
    with pytest.raises(ValueError):
        manager().add(url, start=False)


# ---------------------------------------------------------- closing the app

def test_running_download_continues_next_time(manager, server):
    data = os.urandom(4 * MB)
    gate = threading.Event()
    m = manager()
    d = m.add(server.add("/f.bin", data, gate=gate))
    wait_for(lambda: d.downloaded > 0)
    threading.Timer(0.3, gate.set).start()
    m.shutdown()
    m2 = manager()
    d2 = m2.downloads[0]
    assert d2.downloaded > 0 or d2.is_running
    wait_for(lambda: d2.status == COMPLETED, 30)
    assert sha(d2.path) == sha(data)


def test_paused_just_before_closing_stays_paused(manager, server):
    gate = threading.Event()
    m = manager()
    d = m.add(server.add("/f.bin", b"x" * 4 * MB, gate=gate))
    wait_for(lambda: d.downloaded > 0)
    m.pause(d)                         # the user's choice
    threading.Timer(0.3, gate.set).start()
    m.shutdown()
    saved = json.load(open(m.store_path, encoding="utf-8"))
    assert saved["downloads"][0]["status"] == PAUSED


def test_closing_while_the_server_is_busy_continues_next_time(manager, server):
    m = manager()
    d = m.add(server.add("/f.bin", b"x", plan=[503] * 9))
    wait_for(lambda: server.seen)
    time.sleep(0.2)
    m.shutdown()
    assert d.status == QUEUED, d.error


def test_closing_with_a_stalled_download_is_bounded(manager, server):
    m = manager()
    d = m.add(server.add("/f.bin", b"x" * 4 * MB, gate=threading.Event()))
    wait_for(lambda: d.downloaded > 0)
    t = time.monotonic()
    m.shutdown()
    assert time.monotonic() - t < 8
    saved = json.load(open(m.store_path, encoding="utf-8"))
    assert saved["downloads"][0]["status"] == QUEUED


# --------------------------------------------------------- removal and undo

def test_undo_restores_place_and_state(manager, make_download):
    m = manager()
    m.downloads += [make_download(f"{i}", s, error="e" if s == ERROR else "")
                    for i, s in enumerate((PAUSED, COMPLETED, ERROR, PAUSED))]
    before = [(d.id, d.status, d.error) for d in m.downloads]
    taken = m.take([m.downloads[3], m.downloads[0]])
    assert len(m.downloads) == 2
    m.restore(taken)
    assert [(d.id, d.status, d.error) for d in m.downloads] == before


def test_undo_of_a_failed_download_keeps_the_failure(manager, make_download):
    m = manager()
    d = make_download("x", ERROR, error="HTTP 404 Not Found")
    m.downloads.append(d)
    m.restore(m.take([d]))
    assert (d.status, d.error) == (ERROR, "HTTP 404 Not Found")


def test_discard_deletes_partial_but_not_finished_files(manager, tmp_path,
                                                        make_download):
    m = manager()
    part, done = tmp_path / "p.bin", tmp_path / "d.bin"
    (tmp_path / "p.bin.part").write_bytes(b"x")
    done.write_bytes(b"x")
    a = make_download("p.bin", PAUSED, path=str(part))
    b = make_download("d.bin", COMPLETED, path=str(done))
    m.downloads += [a, b]
    m.discard(m.take([a, b]))
    assert not (tmp_path / "p.bin.part").exists() and done.exists()
    m.downloads.append(b)
    m.discard(m.take([b]), delete_finished=True)
    assert not done.exists()


def test_removing_a_video_spares_the_same_video_added_again(
        manager, tmp_path, make_download):
    """Remove a video, add it again within the undo time: the clean-up of
    the first must not delete the second one's partial files."""
    m = manager()
    stem = str(tmp_path / "Clip [abc]")
    old = make_download("Clip.mp4", PAUSED, kind="media", media_stem=stem)
    m.downloads.append(old)
    taken = m.take([old])
    new = make_download("Clip.mp4", PAUSED, kind="media", media_stem=stem)
    m.downloads.append(new)
    part = tmp_path / "Clip [abc].f399.mp4.part"
    part.write_bytes(b"x" * 1000)
    m.discard(taken)
    assert part.exists()


def test_remove_waits_and_cleans(manager, server):
    gate = threading.Event()
    m = manager()
    d = m.add(server.add("/f.bin", b"x" * 4 * MB, gate=gate))
    wait_for(lambda: d.downloaded > 0)
    threading.Timer(0.3, gate.set).start()
    m.remove(d, delete_files=True)
    assert m.downloads == [] and not os.path.exists(d.part_path)


def test_locked_file_doesnt_stop_the_cleanup(manager, tmp_path, make_download):
    m = manager()
    files, taken = [], []
    for i in range(2):
        p = tmp_path / f"{i}.bin"
        p.write_bytes(b"x")
        files.append(p)
        m.downloads.append(make_download(p.name, COMPLETED, path=str(p)))
    taken = m.take(list(m.downloads))
    with locked(files[0]):
        m.discard(taken, delete_finished=True)
    assert files[0].exists() and not files[1].exists()


def test_find_ignores_finished(manager, make_download):
    m = manager()
    d = make_download("x", COMPLETED)
    m.downloads.append(d)
    assert m.find(d.url) is None
    d.status = ERROR
    assert m.find(d.url) is d


# ------------------------------------------------------------------- inbox

def test_inbox(manager):
    m = manager()
    os.makedirs(m.inbox)
    write_inbox("http://127.0.0.1:9/good.bin", {"Cookie": "a=1"},
                "名前.bin", m.inbox)
    bad = {"a": "{", "b": "[]", "c": '{"url": "file:///x"}', "d": "{}",
           "e": json.dumps({"url": "http://x/", "pad": "x" * 2_000_000})}
    for n, text in bad.items():
        with open(os.path.join(m.inbox, n + ".json"), "w") as f:
            f.write(text)
    with open(os.path.join(m.inbox, "half.tmp"), "w") as f:
        f.write("{")
    assert m.process_inbox() == 1
    assert m.downloads[0].filename == "名前.bin"
    assert m.downloads[0].headers == {"Cookie": "a=1"}
    assert os.listdir(m.inbox) == ["half.tmp"]
    assert m.process_inbox() == 0


def test_inbox_is_taken_in_batches(manager):
    m = manager()
    for i in range(60):
        write_inbox(f"http://127.0.0.1:9/{i}", directory=m.inbox)
    assert (m.process_inbox(), m.process_inbox()) == (50, 10)


def test_scheduler_starts_and_logs_failures(manager, server, caplog):
    m = manager()
    m.add(server.url("/none?token=SECRET"))
    import logging
    logging.getLogger("mdi").addHandler(caplog.handler)
    try:
        wait_for(lambda: "failed" in caplog.text)
    finally:
        logging.getLogger("mdi").removeHandler(caplog.handler)
    assert "SECRET" not in caplog.text


def test_quality_is_checked(manager):
    m = manager()
    assert m.add("http://127.0.0.1:9/a", start=False,
                 quality="junk").quality == "best"
    assert m.add("http://127.0.0.1:9/b", start=False,
                 quality="audio").quality == "audio"


def test_finished_video_still_counts_as_complete_after_restart(
        manager, make_download):
    m = manager()
    m.downloads.append(make_download("v.mp4", COMPLETED, size=1000, got=1000,
                                     kind="media"))
    m.save()
    d = manager().downloads[0]
    assert d.downloaded == 1000


def test_apply_limit(manager):
    manager()
    mgr.apply_speed_limit(2)
    assert engine.LIMITER.rate == 2 * MB
    mgr.apply_speed_limit(0)
    assert engine.LIMITER.rate == 0


def test_partial_files(make_download, tmp_path):
    assert mgr.partial_files(make_download()) == []
    v = make_download(kind="media", media_stem=None)
    assert mgr.partial_files(v) == media.leftovers(None) == []


assert stop_manager


def test_password_in_a_link_is_encrypted_and_forgotten(manager, server):
    m = manager()
    url = server.add("/f.bin", b"x").replace("http://", "http://me:hunter2@")
    d = m.add(url, start=False)
    text = open(m.store_path, encoding="utf-8").read()
    if sys.platform == "win32":
        assert "hunter2" not in text
    assert manager().downloads[0].url == url
    m.resume(d)
    wait_for(lambda: d.status == COMPLETED)
    m.save()
    assert "hunter2" not in d.url
    assert json.load(open(m.store_path, encoding="utf-8"))[
        "downloads"][0]["login"] is None


def test_cleanup_waits_for_no_names_when_the_video_was_added_again(
        manager, tmp_path, make_download):
    """The new entry hasn't asked the site yet, so it has no file names."""
    m = manager()
    stem = str(tmp_path / "Clip [abc]")
    old = make_download("Clip.mp4", PAUSED, kind="media", media_stem=stem)
    m.downloads.append(old)
    taken = m.take([old])
    m.downloads.append(Download(old.url, str(tmp_path)))
    part = tmp_path / "Clip [abc].f399.mp4.part"
    part.write_bytes(b"x")
    m.discard(taken)
    assert part.exists()
    m.downloads.clear()
    m.discard(taken)
    assert not part.exists()


def test_the_queue_can_go_on_after_shutdown(manager, server):
    m = manager()
    d = m.add(server.add("/f.bin", b"x"), start=False)
    m.shutdown()
    m.resume(d)
    m.start_queue()
    wait_for(lambda: d.status == COMPLETED)


def test_video_progress_from_an_older_version(manager, make_download):
    d = make_download("v.mp4", COMPLETED, size=1000, kind="media").to_dict()
    del d["media_got"]
    assert Download.from_dict(d).downloaded == 1000


@pytest.mark.parametrize("field,value", [
    ("size", "1000"), ("etag", 5), ("status", None), ("error", []),
    ("added", "x"), ("path", 7), ("resumable", "yes"), ("quality", {})])
def test_a_wrong_type_doesnt_lose_the_entry(manager, tmp_path, field, value):
    rec = dict(Download("http://127.0.0.1:9/ok", "d").to_dict(),
               status=PAUSED)
    write_state(tmp_path, {"settings": {}, "downloads": [
        dict(rec, **{field: value})]})
    m = manager()
    m._stop.set()
    assert [d.url for d in m.downloads] == [rec["url"]]
    assert getattr(m.downloads[0], field) != value


@pytest.mark.parametrize("saved,want", [
    (0.04, 0.04), (0.001, 0.01), (float("nan"), 0.0), (2.5, 2.5)])
def test_small_saved_limits(manager, tmp_path, saved, want):
    write_state(tmp_path, {"settings": {"speed_limit": saved}})
    assert manager().settings["speed_limit"] == want


def test_usual_ports_are_accepted():
    for url in ("http://a.test/", "http://a.test:/", "http://a.test:65535/",
                "http://[::1]:8080/x"):
        assert mgr.check_url(url) == url
