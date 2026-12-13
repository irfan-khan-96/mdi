"""Clipboard watch: which copied links are offered, and only once."""

import os
import tempfile
import tkinter as tk
import unittest
from unittest import mock

from mdi import clipwatch, gui
from mdi.clipwatch import Watcher, candidate, describe
from mdi.engine import Download
from mdi.manager import Manager


class CandidateTests(unittest.TestCase):
    def test_download_links_are_offered(self):
        for url in ("https://a.test/setup.exe", "https://a.test/x/Movie.MKV",
                    "https://a.test/dl/archive.tar.gz?token=1",
                    "https://a.test/My%20Report.pdf",
                    "  https://a.test/song.mp3  "):
            self.assertEqual(candidate(url), url.strip(), url)

    def test_ordinary_pages_and_other_text_are_not(self):
        for text in ("https://news.test/article", "https://a.test/page.html",
                     "https://a.test/", "hello world", "ftp://a.test/f.zip",
                     "https://a.test/f.zip https://b.test/g.zip",
                     "line one\nhttps://a.test/f.zip", "", None,
                     "https://a.test/" + "x" * 5000 + ".zip"):
            self.assertIsNone(candidate(text), repr(text)[:60])

    def test_video_pages_need_a_known_site(self):
        yt = lambda u: "youtu" in u
        self.assertEqual(candidate("https://youtu.be/abc", yt),
                         "https://youtu.be/abc")
        self.assertIsNone(candidate("https://youtu.be/abc"))
        self.assertIsNone(candidate("https://blog.test/post", yt))

    def test_notification_text(self):
        self.assertEqual(describe("https://a.test/d/My%20File.zip?x=1"),
                         "My File.zip")
        self.assertEqual(describe("https://youtu.be/abc"), "youtu.be")


class FakeClipboard:
    def __init__(self, text=""):
        self.text, self.seq = text, 1

    def copy(self, text):
        self.text, self.seq = text, self.seq + 1

    def read(self):
        if self.text is None:
            raise tk.TclError("clipboard empty")
        return self.text


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.clip = FakeClipboard("https://a.test/already-there.zip")
        self.p = mock.patch.object(clipwatch, "sequence", lambda: self.clip.seq)
        self.p.start()
        self.known = set()
        self.w = Watcher(self.clip.read, known=lambda u: u in self.known)
        self.w.start()

    def tearDown(self):
        self.p.stop()

    def test_what_was_copied_before_isnt_offered(self):
        self.assertIsNone(self.w.poll())

    def test_new_download_link_is_offered_once(self):
        self.clip.copy("https://a.test/new.zip")
        self.assertEqual(self.w.poll(), "https://a.test/new.zip")
        self.assertIsNone(self.w.poll())                  # no change
        self.clip.copy("something else")
        self.w.poll()
        self.clip.copy("https://a.test/new.zip")          # copied again
        self.assertIsNone(self.w.poll())

    def test_links_already_in_the_list_are_skipped(self):
        self.known.add("https://a.test/queued.iso")
        self.clip.copy("https://a.test/queued.iso")
        self.assertIsNone(self.w.poll())

    def test_clipboard_isnt_read_while_unchanged(self):
        reads = mock.Mock(side_effect=self.clip.read)
        self.w.read = reads
        for _ in range(5):
            self.w.poll()
        reads.assert_not_called()

    def test_images_or_empty_clipboard_are_fine(self):
        self.clip.copy(None)
        self.assertIsNone(self.w.poll())


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(Download, "start", lambda s: None),
                        mock.patch.object(Manager, "_loop", lambda s: None)]
        for p in self.patches:
            p.start()
        tmp = tempfile.mkdtemp()
        self.m = Manager(os.path.join(tmp, "s.json"),
                         os.path.join(tmp, "inbox"))
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = gui.App(self.root, self.m)
        self.app.notifier = mock.Mock()
        self.clip = FakeClipboard("old")
        self.app.clip = Watcher(self.clip.read)
        self.seq = mock.patch.object(clipwatch, "sequence",
                                     lambda: self.clip.seq)
        self.seq.start()

    def tearDown(self):
        self.seq.stop()
        self.root.destroy()
        for p in self.patches:
            p.stop()

    def test_off_by_default_and_silent(self):
        self.assertFalse(self.m.settings["watch_clipboard"])
        self.clip.copy("https://a.test/f.zip")
        self.app._offer_copied_link()
        self.app.notifier.notify.assert_not_called()

    def test_on_offers_and_click_opens_add_dialog(self):
        self.app.set_clipboard_watch(True)
        self.clip.copy("https://a.test/f.zip")
        self.app._offer_copied_link()
        title, text, payload = self.app.notifier.notify.call_args[0]
        self.assertEqual(title, "Download with MDI?")
        self.assertIn("f.zip", text)
        self.assertEqual(payload, ("add_url", "https://a.test/f.zip"))
        self.app.notifier.clicks = mock.Mock()
        self.app.notifier.clicks.empty.side_effect = [False, True]
        self.app.notifier.clicks.get_nowait.return_value = ("notification",
                                                            payload)
        with mock.patch.object(gui, "AddDialog") as add:
            self.app._handle_clicks()
        add.assert_called_once_with(self.app, "https://a.test/f.zip")

    def test_setting_is_saved(self):
        self.app.set_clipboard_watch(True)
        self.m.save()
        m2 = Manager(self.m.store_path, self.m.inbox)
        m2.shutdown()
        self.assertTrue(m2.settings["watch_clipboard"])


if __name__ == "__main__":
    unittest.main()
