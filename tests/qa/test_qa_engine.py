"""Downloads against a real local server: integrity, retries, resume, names
and disk trouble."""

import base64
import builtins
import os
import threading
import time

import pytest
from conftest import sha, wait_for

from mdi import engine, safety
from mdi.advice import explain
from mdi.engine import (COMPLETED, ERROR, MIN_SPLIT, PAUSED, QUEUED, Download,
                        FatalError, RateLimiter, Segment, filename_from_response,
                        sanitize_filename, unique_path)

MB = 1024 * 1024


@pytest.fixture
def get(tmp_path):
    """Start a download and return it; ``run=True`` waits for the end."""
    made = []

    def start(url, run=True, connections=8, folder="downloads", **kw):
        d = Download(url, str(tmp_path / folder), connections, **kw)
        made.append(d)
        d.start()
        if run:
            d.join(60)
            assert not d.is_running
        return d
    yield start
    for d in made:
        d._halt.set()
        d.join(5)


def finished(d, data):
    assert (d.status, d.error) == (COMPLETED, "")
    assert os.path.getsize(d.path) == len(data)
    assert sha(d.path) == sha(data)
    assert not os.path.exists(d.path + ".part")


# ---------------------------------------------------------------- integrity

@pytest.mark.parametrize("size", [
    0, 1, 2, 65535, 65536, 65537, MIN_SPLIT - 1, MIN_SPLIT, MIN_SPLIT + 1,
    2 * MIN_SPLIT, 8 * MIN_SPLIT - 1, 8 * MIN_SPLIT + 1])
def test_boundary_sizes_arrive_intact(server, get, size):
    data = os.urandom(size)
    finished(get(server.add("/f.bin", data)), data)


@pytest.mark.parametrize("connections", [1, 2, 7, 32])
def test_any_number_of_connections(server, get, connections):
    data = os.urandom(5 * MB + 77)
    finished(get(server.add("/f.bin", data), connections=connections), data)


@pytest.mark.parametrize("asked,used", [(0, 1), (-5, 1), (1, 1), (32, 32),
                                        (33, 32), (10**9, 32)])
def test_connections_are_clamped(asked, used):
    assert Download("http://x/", ".", asked).connections == used


@pytest.mark.parametrize("opts", [
    {"ranges": False}, {"ranges": False, "length": False},
    {"etag": None}, {"ranges": False, "etag": None}])
def test_servers_with_fewer_features(server, get, opts):
    data = os.urandom(2 * MB + 5)
    d = get(server.add("/f.bin", data, **opts))
    finished(d, data)
    assert d.size == len(data)


def test_slow_part_is_split_and_still_intact(server, get):
    """Idle connections steal work from the slow one."""
    data = os.urandom(6 * MB)
    res_url = server.add("/f.bin", data, delay=0.01)
    d = get(res_url, connections=3)
    finished(d, data)
    segs = sorted((s.start, s.end) for s in d.segments)
    assert segs[0][0] == 0 and segs[-1][1] == len(data) - 1
    assert all(a[1] + 1 == b[0] for a, b in zip(segs, segs[1:]))


def test_next_segment_splits_the_biggest_piece():
    d = Download("http://x/", ".")
    d.resumable, d.size = True, 10 * MIN_SPLIT
    big = Segment(0, 8 * MIN_SPLIT - 1)
    small = Segment(8 * MIN_SPLIT, 10 * MIN_SPLIT - 1)
    big.active = small.active = True
    d.segments = [big, small]
    new = d._next_segment()
    assert new.start == big.end + 1 == 4 * MIN_SPLIT
    assert new.end == 8 * MIN_SPLIT - 1


def test_small_remainders_are_not_split():
    d = Download("http://x/", ".")
    d.resumable, d.size = True, 2 * MIN_SPLIT
    s = Segment(0, 2 * MIN_SPLIT - 2)
    s.active = True
    d.segments = [s]
    assert d._next_segment() is None


# ------------------------------------------------------------------ retries

@pytest.mark.parametrize("code", [500, 502, 503, 504, 408, 429])
def test_busy_server_is_retried(server, get, quick, code):
    data = os.urandom(3 * MB)
    finished(get(server.add("/f.bin", data, plan=[code, code])), data)


@pytest.mark.parametrize("code", [400, 401, 403, 404, 410, 451])
def test_refusals_fail_at_once(server, get, code):
    d = get(server.add("/f.bin", b"x", plan=[code] * 9))
    assert d.status == ERROR and str(code) in d.error
    assert len(server.seen) == 1


def test_dropped_connections_continue_where_they_stopped(server, get, quick):
    data = os.urandom(4 * MB)
    finished(get(server.add("/f.bin", data, drop=3), connections=2), data)


def test_dropped_connection_without_ranges_starts_over(server, get, quick):
    data = os.urandom(2 * MB)
    d = get(server.add("/f.bin", data, ranges=False, drop=1))
    finished(d, data)


def test_server_that_never_recovers_ends_in_an_error(server, get, quick):
    d = get(server.add("/f.bin", b"x" * 3 * MB, plan=[500] * 999,
                       plan_ranges_only=True), connections=2)
    assert d.status == ERROR
    assert explain(d.error)[1] == "retry"


def test_all_connections_told_to_slow_down_at_once(server, get, quick,
                                                   monkeypatch):
    """The server answers 429 to every connection at the same moment, then
    works. One connection has to stay and finish."""
    data = os.urandom(4 * MB)
    together = threading.Barrier(4)
    url = server.add("/f.bin", data, plan=[429] * 4, plan_ranges_only=True)
    real = Download._shed_connection

    def shed(self, seg):         # only lines the threads up; logic untouched
        answer = real(self, seg)
        try:
            together.wait(1)
        except threading.BrokenBarrierError:
            pass
        return answer
    monkeypatch.setattr(Download, "_shed_connection", shed)
    finished(get(url, connections=4), data)


def test_retry_after_is_respected_and_capped():
    class E:
        def __init__(self, v):
            self.headers = {"Retry-After": v} if v is not None else {}
    assert engine._retry_after(E("5")) == 5
    assert engine._retry_after(E("99999")) == 120
    assert engine._retry_after(E("-3")) == 0
    assert engine._retry_after(E("Wed, 21 Oct 2026 07:28:00 GMT")) == 0
    assert engine._retry_after(E(None)) == 0


def test_html_without_yt_dlp_is_explained(server, get, monkeypatch):
    from mdi import media
    monkeypatch.setattr(media, "yt_dlp", None)
    d = get(server.add("/p", b"<html>", ctype="text/html; charset=utf-8"))
    assert explain(d.error)[1] == "video_setup"


def test_range_reply_for_another_offset_is_refused(server, get, monkeypatch):
    real = engine._request

    def shifted(url, headers, start=None, end=None):
        return real(url, headers, start + 1 if start and start > 0 else start,
                    end)
    monkeypatch.setattr(engine, "_request", shifted)
    d = get(server.add("/f.bin", os.urandom(3 * MB)), connections=3)
    assert d.status == ERROR and "wrong byte range" in d.error


# --------------------------------------------------------- pause and resume

def test_pause_and_resume_keep_the_bytes(server, get):
    data = os.urandom(4 * MB)
    gate = threading.Event()
    d = get(server.add("/f.bin", data, gate=gate), run=False)
    wait_for(lambda: d.downloaded > 0)
    d.pause()
    gate.set()
    d.join(10)
    assert d.status == PAUSED
    kept = d.downloaded
    assert 0 < kept < len(data)
    saved = d.to_dict()["segments"]
    n = len(server.seen)
    d.resume()
    assert d.status == QUEUED
    d.start()
    d.join(30)
    finished(d, data)
    asked = [r[6:].split("-") for *_, r in server.seen[n:] if r != "bytes=0-"]
    # what each connection still asks for starts where it had stopped
    assert {int(a) for a, _ in asked} >= {
        pos for _, end, pos in saved if pos <= end}


def test_resume_after_restart_from_saved_state(server, get, tmp_path):
    data = os.urandom(4 * MB)
    gate = threading.Event()
    d = get(server.add("/f.bin", data, gate=gate), run=False)
    wait_for(lambda: d.downloaded > 0)
    saved = d.to_dict()                       # as written while downloading
    d.pause()
    gate.set()
    d.join(10)
    again = Download.from_dict(saved)
    assert again.status == QUEUED
    again.start()
    again.join(30)
    finished(again, data)


def test_file_changed_while_paused_starts_over(server, get):
    old, new = os.urandom(3 * MB), os.urandom(3 * MB)
    gate = threading.Event()
    url = server.add("/f.bin", old, gate=gate)
    d = get(url, run=False)
    wait_for(lambda: d.downloaded > 0)
    d.pause()
    gate.set()
    d.join(10)
    server.add("/f.bin", new, etag='"v2"')
    d.resume()
    d.start()
    d.join(30)
    finished(d, new)


def test_part_file_deleted_while_paused(server, get):
    data = os.urandom(3 * MB)
    gate = threading.Event()
    d = get(server.add("/f.bin", data, gate=gate), run=False)
    wait_for(lambda: d.downloaded > 0)
    d.pause()
    gate.set()
    d.join(10)
    os.remove(d.part_path)
    d.resume()
    d.start()
    d.join(30)
    finished(d, data)


def test_pausing_while_the_first_connection_is_retried(server, get):
    """The server is down for a moment; the user presses Pause."""
    d = get(server.add("/f.bin", b"x", plan=[503] * 9), run=False)
    wait_for(lambda: server.seen)
    time.sleep(0.2)
    d.pause()
    d.join(10)
    assert (d.status, d.error) == (PAUSED, "")


def test_resume_pressed_while_still_stopping(server, get):
    data = os.urandom(3 * MB)
    gate = threading.Event()
    d = get(server.add("/f.bin", data, gate=gate), run=False)
    wait_for(lambda: d.downloaded > 0)
    d.pause()
    d.resume()
    gate.set()
    d.join(10)
    assert d.status == QUEUED
    d.start()
    d.join(30)
    finished(d, data)


def test_pausing_a_failed_download_keeps_the_reason():
    d = Download("http://x/", ".")
    d.status, d.error = ERROR, "HTTP 404 Not Found"
    d.pause()
    assert d.status == ERROR


def test_pausing_a_stalled_connection_is_quick(server, get):
    """The server stops sending. Pause shouldn't wait for the 30 s timeout."""
    d = get(server.add("/f.bin", b"x" * 3 * MB, gate=threading.Event()),
            run=False)
    wait_for(lambda: d.downloaded > 0)
    time.sleep(0.3)
    d.pause()
    d.join(3)
    assert d.status == PAUSED


# -------------------------------------------------------------------- speed

def test_speed_is_never_negative():
    """After a restart from byte 0 the count drops; speed must not."""
    d = Download("http://x/", ".")
    d.segments = [Segment(0, None, 5_000_000)]
    d._samples.append((time.monotonic() - 2, 5_000_000))
    d.segments = [Segment(0, None, 10)]
    d._sample_speed()
    assert d.speed >= 0


def test_eta():
    d = Download("http://x/", ".")
    d.size, d.segments = 1000, [Segment(0, 999, 500)]
    assert d.eta is None
    d.speed = 100
    assert d.eta == 5
    d.size = None
    assert d.eta is None


def test_limiter_holds_the_rate_and_pause_interrupts():
    lim = RateLimiter()
    lim.set(1000)
    t = time.monotonic()
    lim.take(500)                 # 0.5 s of data minus the 0.25 s burst
    assert 0.15 < time.monotonic() - t < 1.5
    halt = threading.Event()
    threading.Timer(0.1, halt.set).start()
    t = time.monotonic()
    lim.take(100_000, halt)
    assert time.monotonic() - t < 2
    lim.set(0)
    t = time.monotonic()
    lim.take(10**12)
    assert time.monotonic() - t < 0.1
    assert lim.read_size(10) == 10


# -------------------------------------------------------------------- names

@pytest.mark.parametrize("bad,good", [
    ("a/b\\c:d*e?f\"g<h>i|j.txt", "a_b_c_d_e_f_g_h_i_j.txt"),
    ("../../etc/passwd", "_.._etc_passwd"), ("", "download"),
    ("...", "download"), ("  x.txt  ", "x.txt"), ("CON", "_CON"),
    ("nul.txt", "_nul.txt"), ("COM1.log", "_COM1.log"), ("a\x00b\nc", "a_b_c"),
    ("файл 文件.zip", "файл 文件.zip"), ("evil\u202efdp.exe", "evilfdp.exe")])
def test_sanitize_filename(bad, good):
    assert sanitize_filename(bad) == good


@pytest.mark.parametrize("name", ["x" * 500 + ".tar", "文" * 400 + ".zip",
                                  "😀" * 200 + ".mp4", "n" * 199 + "." + "e" * 300])
def test_long_names_can_be_created(tmp_path, name):
    """NTFS allows 255 UTF-16 units, and MDI adds " (1)" and ".part"."""
    safe = sanitize_filename(name)
    assert os.path.splitext(safe)[1]
    assert len((safe + ".part").encode("utf-16-le")) // 2 <= 255


@pytest.mark.parametrize("header,name", [
    ('attachment; filename="report final.pdf"', "report final.pdf"),
    ("attachment; filename=plain.zip", "plain.zip"),
    ('attachment; filename="a;b.txt"', "a;b.txt"),
    ("attachment; filename=x.txt; filename*=UTF-8''r%C3%A9sum%C3%A9.pdf",
     "résumé.pdf"),
    ("attachment; filename*=nonsense''a%20b.txt", "a b.txt"),
    ("inline", "url name.bin"), ("", "url name.bin"),
    ('attachment; filename="..\\..\\evil.exe"', "_.._evil.exe")])
def test_name_from_headers(header, name):
    got = filename_from_response({"Content-Disposition": header},
                                 "http://x/dir/url%20name.bin?q=1")
    assert got == name


def test_utf8_name_sent_raw(server, get):
    """Many servers put UTF-8 straight into filename="..."; browsers cope."""
    raw = "résumé 文件.pdf".encode().decode("latin-1")
    d = get(server.add("/f", b"%PDF", headers={
        "Content-Disposition": f'attachment; filename="{raw}"'}))
    assert d.filename == "résumé 文件.pdf"


def test_link_with_unicode_characters(server, get):
    data = b"hello"
    server.add("/%D1%84%D0%B0%D0%B9%D0%BB.txt", data)
    d = get(server.url("/файл.txt"))
    assert (d.status, d.filename) == (COMPLETED, "файл.txt"), d.error


def test_link_with_a_user_name_and_password(server, get, quick):
    server.add("/f.bin", b"hello")
    url = server.url("/f.bin").replace("http://", "http://me:secret@")
    d = get(url)
    assert d.status == COMPLETED, d.error


def test_extension_added_from_the_content_type(server, get):
    d = get(server.add("/export", b"%PDF", ctype="application/pdf"))
    assert d.filename == "export.pdf"
    d = get(server.add("/export2", b"??", ctype="application/octet-stream"))
    assert d.filename == "export2"


def test_existing_files_are_never_overwritten(server, get, tmp_path):
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "f.bin").write_bytes(b"mine")
    d = get(server.add("/f.bin", b"new"))
    assert d.filename == "f (1).bin"
    assert (tmp_path / "downloads" / "f.bin").read_bytes() == b"mine"


def test_file_appearing_during_the_download(server, get, tmp_path):
    gate = threading.Event()
    data = b"n" * 200_000
    d = get(server.add("/f.bin", data, gate=gate, ranges=False), run=False)
    wait_for(lambda: d.path and os.path.exists(d.part_path))
    with open(d.path, "wb") as f:
        f.write(b"mine")
    gate.set()
    d.join(20)
    # the .part of this very download also counts as "taken" -> next number
    assert d.status == COMPLETED and sha(d.path) == sha(data)
    assert (tmp_path / "downloads" / "f.bin").read_bytes() == b"mine"


def test_two_downloads_of_the_same_name_at_once(server, get, monkeypatch):
    """Both pick their file name at the same moment. The disk-space call is
    only used to line the two threads up."""
    a, b = os.urandom(MB), os.urandom(MB)
    together = threading.Barrier(2)
    real = engine.shutil.disk_usage

    def usage(path):
        try:
            together.wait(1)
        except threading.BrokenBarrierError:
            pass
        return real(path)
    monkeypatch.setattr(engine.shutil, "disk_usage", usage)
    d1 = get(server.add("/one/f.bin", a), run=False)
    d2 = get(server.add("/two/f.bin", b), run=False)
    for d in (d1, d2):
        d.join(30)
    assert d1.path != d2.path
    finished(d1, a)
    finished(d2, b)


def test_many_downloads_of_one_name(server, get):
    """Without lining anything up: same names and even the same link."""
    data = [os.urandom(MB) for _ in range(8)]
    ds = [get(server.add(f"/{i % 7}/f.bin", data[i % 7]), run=False)
          for i in range(8)]
    for d in ds:
        d.join(30)
    assert len({d.path for d in ds}) == 8
    for i, d in enumerate(ds):
        finished(d, data[i % 7])


def test_name_taken_after_the_part_file_was_deleted(server, get, tmp_path):
    """The .part was deleted while paused and another download now uses that
    name: resuming must not write into the other one's file."""
    a, b = os.urandom(3 * MB), os.urandom(3 * MB)
    gate = threading.Event()
    d1 = get(server.add("/one/f.bin", a, gate=gate), run=False)
    wait_for(lambda: d1.downloaded > 0)
    d1.pause()
    gate.set()
    d1.join(30)
    os.remove(d1.part_path)
    server.add("/one/f.bin", a)
    d2 = get(server.add("/two/f.bin", b))
    assert d2.path == d1.path
    d1.start()
    d1.join(30)
    finished(d1, a)
    finished(d2, b)
    assert d1.path != d2.path


def test_giving_up_a_piece_keeps_the_last_connection():
    d = Download("http://x/", ".")
    d.segments = [Segment(0, 9), Segment(10, 19)]
    for s in d.segments:
        s.active = True
    assert d._shed_connection(d.segments[0]) is True
    assert [s.active for s in d.segments] == [False, True]
    assert d._shed_connection(d.segments[1]) is False
    assert d.segments[1].active


def test_unique_path_counts_up(tmp_path):
    for n in ("a.txt", "a (1).txt", "a (2).txt.part"):
        (tmp_path / n).write_bytes(b"")
    assert os.path.basename(unique_path(str(tmp_path), "a.txt")) == "a (3).txt"


# ------------------------------------------------------------- disk trouble

def test_not_enough_space(server, get, monkeypatch):
    monkeypatch.setattr(engine.shutil, "disk_usage",
                        lambda p: type("U", (), {"free": 10 * MB}))
    d = get(server.add("/f.bin", b"x" * MB))
    assert d.status == ERROR
    assert explain(d.error)[1] == "change_folder"


def test_folder_that_cannot_be_created(server, get, tmp_path):
    (tmp_path / "afile").write_text("x")
    d = get(server.add("/f.bin", b"x"), folder="afile/sub")
    assert d.status == ERROR
    assert explain(d.error)[1] == "change_folder", d.error


@pytest.mark.parametrize("known_size", [True, False])
def test_folder_deleted_while_paused(server, get, known_size):
    data = b"x" * 300_000
    gate = threading.Event()
    d = get(server.add("/f.bin", data, gate=gate, ranges=known_size,
                       length=known_size), run=False)
    wait_for(lambda: d.path and os.path.exists(d.part_path))
    d.pause()
    gate.set()
    d.join(10)
    os.remove(d.part_path)
    os.rmdir(d.save_dir)
    d.resume()
    d.start()
    d.join(30)
    assert d.status == COMPLETED or explain(d.error)[1] == "change_folder", \
        d.error


def test_disk_fills_up_during_the_download(server, get, quick, monkeypatch):
    class Full:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def __getattr__(self, n):
            return getattr(self.f, n)

        def write(self, data):
            raise OSError(28, "No space left on device")

    def opener(path, mode="r", *a, **k):
        f = builtins.open(path, mode, *a, **k)
        return Full(f) if k.get("buffering") == 0 else f
    monkeypatch.setattr(engine, "open", opener, raising=False)
    d = get(server.add("/f.bin", b"x" * 200_000))
    assert d.status == ERROR
    advice, action = explain(d.error)
    assert "space" in advice.lower() and action == "change_folder", \
        (d.error, advice)


def test_target_locked_at_the_very_end(server, get, monkeypatch):
    """Antivirus holds the finished .part; trying again must not refetch."""
    data = os.urandom(2 * MB)
    real, fail = os.replace, [True]

    def replace(a, b):
        if fail and a.endswith(".part"):
            fail.clear()
            raise PermissionError(13, "Permission denied")
        return real(a, b)
    monkeypatch.setattr(engine.os, "replace", replace)
    d = get(server.add("/f.bin", data))
    assert d.status == ERROR
    n = len(server.seen)
    d.resume()
    d.start()
    d.join(20)
    finished(d, data)
    assert len(server.seen) == n + 1          # just the check, no data


# ---------------------------------------------------------------- redirects

def test_redirect_is_followed_and_named_after_the_target(server, get):
    server.add("/real.zip", b"zip")
    d = get(server.add("/go", redirect="/real.zip"))
    assert (d.status, d.filename) == (COMPLETED, "real.zip")


def test_cookies_stay_with_their_site(server, get):
    server.add("/real.zip", b"zip")
    url = server.add("/go", redirect=server.url("/real.zip", "localhost"))
    d = get(url, headers={"Cookie": "s=1", "Referer": "http://a/"})
    assert d.status == COMPLETED
    sent = {(host, h.get("Cookie")) for host, _, h, _ in server.seen}
    assert ("127.0.0.1", "s=1") in sent
    assert all(c is None for host, c in sent if host == "localhost")


@pytest.mark.parametrize("target", ["file:///c:/windows/win.ini",
                                    "ftp://127.0.0.1/x"])
def test_redirect_to_other_protocols_is_refused(server, get, target, quick):
    d = get(server.add("/go", redirect=target))
    assert d.status == ERROR and not d.path


def test_redirect_loop_ends(server, get, quick):
    d = get(server.add("/loop", redirect="/loop"))
    assert d.status == ERROR


def test_zone_mark_has_no_secrets(server, get):
    d = get(server.add("/f.bin", b"x") + "?token=SECRET",
            headers={"Referer": "http://site/page?sid=SECRET"})
    with open(d.path + ":Zone.Identifier", encoding="utf-8") as f:
        text = f.read()
    assert "ZoneId=3" in text and "SECRET" not in text


def test_wrong_state_shapes_are_rejected():
    for bad in ({}, {"url": "http://x/"}, {"url": "http://x/", "id": "1"}):
        with pytest.raises(KeyError):
            Download.from_dict(bad)
    with pytest.raises(FatalError):
        raise engine.WebPageError("is a FatalError")


def test_login_in_the_link(server, get):
    """Every connection sends it, the way browsers do, and never elsewhere."""
    data = os.urandom(3 * MB)
    server.add("/f.bin", data)
    url = server.url("/f.bin").replace("http://", "http://m%C3%A9:se%40cret@")
    d = get(url)
    finished(d, data)
    want = "Basic " + base64.b64encode("mé:se@cret".encode()).decode()
    assert len(server.seen) > 1
    assert {h.get("Authorization") for _, _, h, _ in server.seen} == {want}
    assert "cret" not in d.shown_url

    server.seen.clear()
    server.add("/away", redirect=server.url("/f.bin", host="localhost"))
    d = get(server.url("/away").replace("http://", "http://me:secret@"))
    finished(d, data)
    elsewhere = [h for host, _, h, _ in server.seen if host == "localhost"]
    assert elsewhere and not any("Authorization" in h for h in elsewhere)


@pytest.mark.parametrize("url,sent", [
    ("http://a.test/x?q=1#f", "http://a.test/x?q=1#f"),
    ("http://bücher.de:81/ü?q=ф&a=%20", "http://xn--bcher-kva.de:81/%C3%BC?q=%D1%84&a=%20"),
    ("http://ü:p@a.test/", "http://%C3%BC:p@a.test/")])
def test_what_is_sent_for_a_unicode_link(url, sent):
    assert safety.ascii_url(url) == sent


def test_host_name_that_cannot_exist_is_refused():
    with pytest.raises(ValueError, match="host name"):
        safety.check_url("http://" + "ü" * 70 + ".de/")


def test_same_site_in_both_spellings_keeps_cookies():
    assert safety.same_host("http://bücher.de/", "http://xn--bcher-kva.de/x")
    assert not safety.same_host("http://bücher.de/", "http://bucher.de/")


@pytest.mark.parametrize("length", [True, False])
def test_pausing_a_stall_never_looks_finished(server, get, length):
    """Without a known size, the end of the data means "done". The end that
    comes from pausing must not."""
    data = os.urandom(3 * MB)
    gate = threading.Event()
    url = server.add("/f.bin", data, gate=gate, ranges=False, length=length)
    server.routes["/f.bin"].before = None
    d = get(url, run=False)
    wait_for(lambda: d.downloaded > 0 or not d.is_running)
    time.sleep(0.2)
    d.pause()
    d.join(3)
    if d.status != COMPLETED:            # (it may have finished before)
        assert d.status == PAUSED
        gate.set()
        d.start()
        d.join(30)
    finished(d, data)


def test_write_errors_arent_blamed_on_the_connection():
    advice, action = explain("couldn't write the file: [Errno 22] Invalid")
    assert "disk" in advice and action == "retry"


def test_latin1_name_sent_raw(server, get):
    """The older convention must keep working next to raw UTF-8."""
    d = get(server.add("/f", b"%PDF", headers={
        "Content-Disposition": 'attachment; filename="r\xe9sum\xe9.pdf"'}))
    assert d.filename == "r\xe9sum\xe9.pdf"


def test_shortening_never_splits_an_emoji():
    for n in range(195, 206):
        name = sanitize_filename("x" * (n % 2) + "\U0001f600" * n + ".mp4")
        name.encode("utf-8")                  # half an emoji would raise
        assert name.endswith("\U0001f600.mp4")


def test_folder_deleted_while_paused_is_made_again(server, get):
    data = os.urandom(300_000)
    gate = threading.Event()
    d = get(server.add("/f.bin", data, gate=gate, ranges=False, length=False),
            run=False)
    wait_for(lambda: d.path and os.path.exists(d.part_path))
    d.pause()
    gate.set()
    d.join(10)
    os.remove(d.part_path)
    os.rmdir(d.save_dir)
    d.start()
    d.join(30)
    finished(d, data)
