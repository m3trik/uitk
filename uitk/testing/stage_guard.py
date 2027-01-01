# !/usr/bin/python
# coding=utf-8
"""What an open panel cannot reach: the person's settings, desktop and programs."""

import errno
import ipaddress
import logging
import os
import socket
from contextlib import ExitStack, contextmanager
from typing import Iterator

import pythontk as ptk
from qtpy import QtGui

from uitk.testing.test_sandbox import TestSandbox

logger = logging.getLogger(__name__)


class _StageGuardInternal:
    """Each guard, put up on an ``ExitStack`` that takes it down."""

    #: How many blocks stand, one inside another, and what takes the guards down.
    _standing = 0
    _lift = None

    @staticmethod
    def _stand_in(lift, owner, name, value) -> None:
        """``owner.name`` is *value* until *lift* unwinds."""
        own = vars(owner)
        if name in own:
            lift.callback(setattr, owner, name, own[name])
        else:  # inherited: taking the stand-in away shows it again
            lift.callback(delattr, owner, name)
        setattr(owner, name, value)

    @classmethod
    def _shut_desktop(cls, lift) -> None:
        """No folder, file or page opens in a program of the person's."""

        def startfile(path, *args, **kwargs):
            raise OSError(f"not opened from an unseen panel: {path}")

        def open_url(url, *args, **kwargs):
            logger.warning(f"not opened from an unseen panel: {url.toString()}")
            return False

        if hasattr(os, "startfile"):
            cls._stand_in(lift, os, "startfile", startfile)
        cls._stand_in(lift, QtGui.QDesktopServices, "openUrl", staticmethod(open_url))

    @classmethod
    def _shut_ports(cls, lift) -> None:
        """No connection to a program on this machine but this process and what it starts."""
        connect, connect_ex = socket.socket.connect, socket.socket.connect_ex

        def is_here(host) -> bool:
            """Whether *host* is this machine, by any of its addresses: the way to
            one's own address starts from it (a UDP ``connect`` sends nothing)."""
            try:
                found = socket.getaddrinfo(host or "0.0.0.0", 9, type=socket.SOCK_DGRAM)
            except OSError:
                return False  # no such host: the connect says so itself
            for family, kind, _proto, _name, address in found:
                ip = ipaddress.ip_address(address[0].partition("%")[0])
                if ip.is_loopback or ip.is_unspecified:
                    return True
                with socket.socket(family, kind) as probe:
                    if not connect_ex(probe, address):
                        if probe.getsockname()[0] == address[0]:
                            return True
            return False

        def refused(sock, address) -> bool:
            if sock.family not in (socket.AF_INET, socket.AF_INET6):
                return False
            if not is_here(address[0]):
                return False
            try:
                listening = ptk.NetUtils.listening_ports()
            except Exception:  # noqa: BLE001 - whose port it is cannot be told
                logger.warning("no connection from an unseen panel", exc_info=True)
                return True
            holders = {pid for port, pid in listening if port == address[1]}
            ours = ptk.AppLauncher.started_unseen
            return not holders or not all(p == os.getpid() or ours(p) for p in holders)

        def guarded(self, address):
            if refused(self, address):
                raise ConnectionRefusedError(
                    errno.ECONNREFUSED,
                    f"port {address[1]} is no program's an unseen panel started",
                )
            return connect(self, address)

        def guarded_ex(self, address):
            if refused(self, address):
                return errno.ECONNREFUSED
            return connect_ex(self, address)

        cls._stand_in(lift, socket.socket, "connect", guarded)
        cls._stand_in(lift, socket.socket, "connect_ex", guarded_ex)


class StageGuard(_StageGuardInternal):
    """One set of guards over this process, up while a :meth:`up` block stands.

    - Settings, presets, the temp root and the trash are a sandbox's
      (:class:`uitk.testing.TestSandbox`), so nothing saved is read or written, and
      the record a person's running program leaves for a bridge is not found.
    - A program a button starts opens where no one sees it, and one it did not
      start is never closed (``ptk.AppLauncher.hide_all``).
    - A folder, a file or a page is not opened, nor a browser.
    - A port of this machine is reached only when this process or a program it
      started listens on it: a person's program behind a fixed port is refused.
    - A program installed on demand lands in the sandbox (``ptk.TestSandbox.tools``),
      and no shortcut to one is written.

    Not covered: a program started by ``multiprocessing``, ``asyncio``, Qt, or a class
    made from ``subprocess.Popen`` before the guards; a socket made by Qt or
    ``asyncio``; a pipe; a file written where a running program watches for one;
    another machine; a store an object opened before the guards and keeps; a worker, or a timer no window
    of the panel owns, still running once they are down.
    """

    @classmethod
    @contextmanager
    def up(cls) -> Iterator[None]:
        """The guards stand inside the block; one inside another joins them.

        Raises:
            Exception: One could not go up. Those that did are down again, and the
                block does not run.
        """
        if not cls._standing:
            with ExitStack() as lift:
                lift.enter_context(TestSandbox.activated())
                lift.enter_context(TestSandbox.tools())
                lift.enter_context(ptk.AppLauncher.hide_all())
                cls._shut_desktop(lift)
                cls._shut_ports(lift)
                cls._lift = lift.pop_all()
        cls._standing += 1
        try:
            yield
        finally:
            cls._standing -= 1
            if not cls._standing:
                lift, cls._lift = cls._lift, None
                lift.close()

    @classmethod
    def is_up(cls) -> bool:
        """Whether the guards stand."""
        return bool(cls._standing)
