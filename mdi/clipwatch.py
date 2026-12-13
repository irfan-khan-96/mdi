"""Clipboard watch: offer to download links you copy (Settings, off by
default).

Only links that look like downloads are offered: a file with a known
extension, or a page on a video site yt-dlp supports. Copying an ordinary
web page link does nothing. The offer is a Windows notification, so it
never takes focus away from what you're doing; clicking it opens the Add
dialog with the link filled in. Each link is offered once.

On Windows the clipboard is only read when its sequence number changes,
so checking twice a second costs next to nothing.
"""

from __future__ import annotations

import sys
import urllib.parse

from .safety import check_url

# Things people download, as opposed to pages they read.
DOWNLOAD_EXTENSIONS = {
    # archives and disk images
    "zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz", "zst", "iso", "img",
    "dmg", "cab",
    # programs and packages
    "exe", "msi", "msix", "appx", "apk", "deb", "rpm", "appimage", "pkg",
    "jar", "whl", "nupkg",
    # video and audio
    "mp4", "mkv", "webm", "mov", "avi", "wmv", "flv", "m4v", "ts", "mp3",
    "m4a", "flac", "wav", "ogg", "opus", "aac",
    # documents and data
    "pdf", "epub", "mobi", "djvu", "docx", "xlsx", "pptx", "odt", "csv",
    "json", "sqlite", "db", "bin", "dat", "torrent",
    # images people save in bulk
    "psd", "raw", "dng", "tif", "tiff",
}
MAX_TEXT = 4096          # longer clipboard text is never a single link


def candidate(text: str, is_video_site=None) -> str | None:
    """The link to offer for this clipboard text, or None."""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        return None
    text = text.strip()
    if not text or any(c in text for c in " \t\r\n"):
        return None                      # one link only, nothing else
    try:
        url = check_url(text)
    except ValueError:
        return None
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path).lower()
    name = path.rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if name.endswith((".tar.gz", ".tar.xz", ".tar.bz2")) or \
            ext in DOWNLOAD_EXTENSIONS:
        return url
    if is_video_site and is_video_site(url):
        return url
    return None


def describe(url: str) -> str:
    """Short text for the notification: the file name, or the site."""
    parts = urllib.parse.urlsplit(url)
    name = urllib.parse.unquote(parts.path.rsplit("/", 1)[-1])
    return name if "." in name else (parts.hostname or url)


if sys.platform == "win32":
    import ctypes
    _seq = ctypes.windll.user32.GetClipboardSequenceNumber
    _seq.restype = ctypes.c_uint32

    def sequence() -> int | None:
        return int(_seq())
else:
    def sequence() -> int | None:
        return None                      # elsewhere: compare the text


class Watcher:
    """Decides, once per refresh, whether the clipboard holds a new link
    worth offering. ``read`` returns the clipboard text (or raises)."""

    def __init__(self, read, is_video_site=None, known=lambda url: False):
        self.read, self.is_video_site, self.known = read, is_video_site, known
        self._seq = None
        self._last_text = None
        self._offered: set[str] = set()

    def start(self) -> None:
        """Begin watching. What's on the clipboard now is never offered."""
        self._seq = sequence()
        self._last_text = self._text()

    def _text(self) -> str | None:
        try:
            return self.read()
        except Exception:  # noqa: BLE001 - empty / non-text clipboard
            return None

    def poll(self) -> str | None:
        seq = sequence()
        if seq is not None:
            if seq == self._seq:
                return None              # unchanged: don't even read it
            self._seq = seq
        text = self._text()
        if text == self._last_text:
            return None
        self._last_text = text
        url = candidate(text, self.is_video_site)
        if not url or url in self._offered or self.known(url):
            return None
        self._offered.add(url)
        return url

