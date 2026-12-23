"""Shared by every test: real user data and the real network are off limits.

This file is imported before any ``mdi`` module, because mdi opens its log
file and looks for helper programs at import time.
"""

import gc
import os
import socket
import sys
import tempfile
import tkinter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SANDBOX = tempfile.mkdtemp(prefix="mdi-qa-")
for _var in ("APPDATA", "LOCALAPPDATA"):
    os.environ[_var] = os.path.join(SANDBOX, _var.lower())
    os.makedirs(os.environ[_var])

import pytest  # noqa: E402

_tk_used = []
_tk_init = tkinter.Tk.__init__


def _counted_init(self, *args, **kwargs):
    _tk_used.append(True)
    _tk_init(self, *args, **kwargs)


tkinter.Tk.__init__ = _counted_init


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Free the last test's closed windows here, on the main thread. Left to
    chance, a worker thread may do it, which Tcl doesn't survive."""
    if _tk_used:
        _tk_used.clear()
        gc.collect()


LOCAL = {"127.0.0.1", "localhost", "::1", None, ""}
_real_getaddrinfo = socket.getaddrinfo


def _local_only(host, *args, **kwargs):
    name = host.decode() if isinstance(host, bytes) else host
    if name not in LOCAL:
        raise socket.gaierror(11001, f"blocked by the test suite: {name}")
    return _real_getaddrinfo(host, *args, **kwargs)


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _local_only)
