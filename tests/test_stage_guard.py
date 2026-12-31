#!/usr/bin/python
# coding=utf-8
"""``uitk.testing.StageGuard``: an open panel reaches nothing of the person's.

A tool's real buttons are pressed with nobody there. One that opened a folder, a
page or a program did so on the desktop of the person at the computer; one that
closed or called a program found the one they had open. Each guard is held to what
it stops, to being gone after the last stage, and to failing closed: where one
cannot be put up, no panel is built.
"""

import contextlib
import errno
import json
import os
import socket
import subprocess
import sys
import textwrap
import time
import webbrowser
from unittest import mock

from conftest import QtBaseTestCase
import pythontk as ptk
from qtpy import QtCore, QtGui, QtWidgets
from uitk.testing import PanelStage, StageError, StageGuard, TestSandbox, panel_stage

ROOTS = [
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", repo))
    for repo in ("pythontk", "uitk")
]
#: A program with a port, as a DCC's command port is: prints it, answers until ended.
LISTENS = """
import socket
s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen()
print(s.getsockname()[1], flush=True)
while True: s.accept()
"""


def ways_out():
    """What the guards stand in for, to compare before and after."""
    return [
        QtCore.QSettings,
        os.environ.get(ptk.UserConfig.CONFIG_ROOT_ENV_VAR),
        subprocess.Popen,
        webbrowser.open,
        getattr(os, "startfile", None),
        QtGui.QDesktopServices.openUrl,
        socket.socket.connect,
        socket.socket.connect_ex,
        "connect" in vars(socket.socket),
        ptk.AppLauncher.hides_all(),
    ]


class TestWhatItStops(QtBaseTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other = cls._listener(cls.addClassCleanup)  # started before: a person's

    def setUp(self):
        super().setUp()
        # Under the guards, stand-ins: with one broken, nothing opens on a desktop.
        self.opened = mock.Mock()
        for owner, name in ((os, "startfile"), (QtGui.QDesktopServices, "openUrl")):
            if hasattr(owner, name):
                below = mock.patch.object(owner, name, self.opened)
                below.start()
                self.addCleanup(below.stop)
        self.before = ways_out()
        self.addCleanup(lambda: self.assertEqual(ways_out(), self.before))
        self.stage = PanelStage.open(QtWidgets.QWidget)
        self.addCleanup(self.stage.close)

    @staticmethod
    def _listener(cleanup):
        program = subprocess.Popen(
            [sys.executable, "-c", LISTENS], stdout=subprocess.PIPE, text=True
        )
        cleanup(program.stdout.close)
        cleanup(program.wait, 10)
        cleanup(program.kill)
        program.port = int(program.stdout.readline())
        return program

    @staticmethod
    def _connect(port, host="127.0.0.1"):
        with socket.socket() as sock:
            sock.settimeout(5)
            return sock.connect_ex((host, port))

    def test_a_folder_a_file_and_a_page(self):
        if hasattr(os, "startfile"):
            with self.assertRaisesRegex(OSError, "unseen panel"):
                os.startfile(os.path.dirname(__file__))
        with self.assertLogs("uitk.testing.stage_guard", "WARNING"):
            url = QtCore.QUrl.fromLocalFile(os.path.dirname(__file__))
            self.assertFalse(QtGui.QDesktopServices.openUrl(url))
        self.opened.assert_not_called()
        self.assertTrue(ptk.AppLauncher.hides_all())  # a file manager is refused by it

    def test_a_program_a_person_has_open(self):
        self.assertEqual(self._connect(self.other.port), errno.ECONNREFUSED)
        self.assertEqual(self._connect(self.other.port, "localhost"), errno.ECONNREFUSED)
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection(("127.0.0.1", self.other.port), timeout=5)
        with self.assertLogs("pythontk", "WARNING"):
            self.assertFalse(ptk.AppLauncher.close_process(self.other.pid, force=True))
        self.assertIsNone(self.other.poll())

    def test_its_own_and_one_it_started_are_reached(self):
        with socket.socket() as mine:
            mine.bind(("127.0.0.1", 0))
            mine.listen()
            self.assertEqual(self._connect(mine.getsockname()[1]), 0)
        self.assertEqual(self._connect(self._listener(self.addCleanup).port), 0)

    def test_whose_port_it_is_cannot_be_told(self):
        broken = mock.patch.object(ptk.NetUtils, "listening_ports", side_effect=OSError)
        with socket.socket() as mine, broken:
            mine.bind(("127.0.0.1", 0))
            mine.listen()
            with self.assertLogs("uitk.testing.stage_guard", "WARNING"):
                self.assertEqual(self._connect(mine.getsockname()[1]), errno.ECONNREFUSED)

    def test_this_machine_by_its_other_addresses_and_another_machine(self):
        """Only a port of this machine is looked up, whichever address names it."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way_out:
            if way_out.connect_ex(("192.0.2.1", 9)):  # sends nothing: a documentation address
                self.skipTest("no network")
            own = way_out.getsockname()[0]
        for host, asked in ((own, True), ("192.0.2.1", False)):
            nobody = mock.patch.object(ptk.NetUtils, "listening_ports", return_value=[])
            with self.subTest(host=host), nobody as ports, socket.socket() as sock:
                sock.setblocking(False)
                code = sock.connect_ex((host, 9))
                self.assertEqual(ports.called, asked)
                self.assertEqual(code == errno.ECONNREFUSED, asked)

    def test_the_guards_stand_until_the_outermost_block_ends(self):
        self.stage.close()
        self.assertFalse(StageGuard.is_up())
        self.assertEqual(ways_out(), self.before)
        with StageGuard.up():
            standing = ways_out()
            self.assertNotEqual(standing, self.before)
            for ends in ("closed", "raised"):
                with self.subTest(ends), contextlib.suppress(KeyError):
                    with PanelStage.open(QtWidgets.QWidget):
                        if ends == "raised":
                            raise KeyError(ends)
                self.assertTrue(StageGuard.is_up())
                self.assertEqual(ways_out(), standing)
        self.assertEqual(ways_out(), self.before)


class TestItFailsClosed(QtBaseTestCase):
    """No panel is built where it could be seen, or without every guard."""

    def _refused(self, says):
        built, before = [], ways_out()
        with self.assertRaisesRegex(StageError, says):
            PanelStage.open(lambda: built.append(1))
        self.assertEqual(built, [])
        self.assertEqual(ways_out(), before)
        self.assertFalse(StageGuard.is_up())

    def test_without_one_of_them(self):
        broken = {"side_effect": OSError("no room")}
        for owner, name in (
            (TestSandbox, "activated"),
            (TestSandbox, "tools"),
            (ptk.AppLauncher, "hide_all"),
            (StageGuard, "_shut_desktop"),
            (StageGuard, "_shut_ports"),
        ):
            with self.subTest(name), mock.patch.object(owner, name, **broken):
                self._refused("a guard is not up .no room")

    def test_on_a_desktop_a_person_sees(self):
        native = mock.Mock(**{"platformName.return_value": "windows"})
        seen = mock.patch.object(panel_stage.OffscreenApp, "ensure", return_value=native)
        for hidden in (False, True):
            where = mock.patch.object(
                ptk.AppLauncher, "on_hidden_desktop", staticmethod(lambda: hidden)
            )
            with self.subTest(hidden=hidden), seen, where:
                if not hidden:
                    self._refused("'windows', in front of a person")
                else:
                    PanelStage.open(QtWidgets.QWidget).close()

    def test_a_panel_that_fails_to_build_leaves_no_guard(self):
        before = ways_out()
        with self.assertRaises(ZeroDivisionError):
            PanelStage.open(lambda: 1 / 0)
        with self.assertRaisesRegex(StageError, "built no window but None"):
            PanelStage.open(lambda: None)
        self.assertEqual(ways_out(), before)


class TestThePersonsOwn(QtBaseTestCase):
    """In a process with nothing of a test's up: a suite's own sandbox would hide it."""

    CHILD = """
        import json, os, sys
        sys.path[:0] = {roots!r}
        from qtpy import QtCore, QtWidgets
        import pythontk as ptk
        from uitk.testing import PanelStage

        # A person's running program, as its bridge finds it: by a record in the cache.
        def records():
            return [str(ptk.UserConfig.cache_dir()), QtCore.QSettings("uitk", "x").fileName()]

        real = records()
        def build():
            panel = QtWidgets.QWidget()
            panel.records = records()
            panel.edit = QtWidgets.QLineEdit("a", panel, objectName="field")
            panel.setWindowTitle("an unseen panel")
            return panel
        with PanelStage.open(build) as stage:
            print("up", flush=True)
            for i in range(12):
                stage.type("field", "some words")
            path = stage.picture()
            inside = stage.panel.records
        print(json.dumps([real, inside, records(), path, os.path.isfile(path)]), flush=True)
    """

    def test_settings_window_and_picture(self):
        """Its settings and cache are never the person's; no window of its is on the
        desktop while it is driven; its picture outlives it."""
        script = textwrap.dedent(self.CHILD).format(roots=ROOTS)
        env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
        env.pop(ptk.UserConfig.CONFIG_ROOT_ENV_VAR, None)
        child = subprocess.Popen(
            [sys.executable, "-c", script], stdout=subprocess.PIPE, text=True, env=env
        )
        self.addCleanup(child.stdout.close)
        self.addCleanup(child.kill)
        self.assertEqual(child.stdout.readline().strip(), "up")
        seen, looks = set(), 0
        while child.poll() is None:
            seen.update(ptk.AppLauncher.get_window_titles(child.pid))
            looks += 1
            time.sleep(0.05)
        self.assertEqual(seen, set())
        self.assertGreater(looks, 5)
        real, inside, after, picture, kept = json.loads(child.stdout.read())
        self.addCleanup(os.remove, picture)
        self.assertTrue(kept)
        self.assertEqual(real, after)
        for own, sandboxed in zip(real, inside):
            self.assertNotEqual(own, sandboxed)
