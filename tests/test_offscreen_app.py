#!/usr/bin/python
# coding=utf-8
"""``OffscreenApp``: the application of a process no one looks at.

Left bare, Qt's offscreen platform on Windows draws a box for every letter, in
another style and palette, so a panel's sizes and pictures were not a person's.
A process that has an application keeps it; one whose application holds no
widgets (a DCC's headless Python, once it has started) is told so, since the
first widget would end the process without a word.
"""

import json
import os
import subprocess
import sys
import textwrap
import unittest

from conftest import PACKAGE_ROOT, QtBaseTestCase
from qtpy import QtWidgets
from uitk import OffscreenApp


class TestOffscreenApp(QtBaseTestCase):
    def _child(self, body):
        """What *body* leaves in ``report``, run by a fresh interpreter told no platform."""
        roots = [str(PACKAGE_ROOT.parent / "pythontk"), str(PACKAGE_ROOT)]
        script = (
            f"import json, os, sys\nsys.path[:0] = {roots!r}\n"
            "from qtpy import QtGui, QtWidgets\nfrom uitk import OffscreenApp\nreport = {}\n"
            f"{textwrap.dedent(body)}\nprint(json.dumps(report), flush=True)\n"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("QT_QPA")}
        done = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=120
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.splitlines()[-1])

    def test_it_draws_as_the_desktop_does_and_exits_with_a_widget_up(self):
        report = self._child(
            """
            app = OffscreenApp.ensure()
            assert OffscreenApp.ensure() is app
            label = QtWidgets.QLabel("iiii")
            wide = QtWidgets.QLabel("WWWW")
            label.show()
            report.update(
                platform=app.platformName(), style=app.style().objectName(),
                font=[app.font().family(), app.font().pointSize()],
                dark=app.palette().window().color().lightness() < 80,
                letters=wide.sizeHint().width() > 2 * label.sizeHint().width(),
                quits=app.quitOnLastWindowClosed(),
                left=[k for k in os.environ if k.startswith("QT_QPA")],
            )
            """
        )
        self.assertEqual(report["platform"], "offscreen")
        self.assertTrue(report["letters"], "every letter is as wide: boxes, not a font")
        self.assertTrue(report["dark"])
        self.assertFalse(report["quits"])
        self.assertEqual(report["left"], [], "a program it starts would inherit it")
        if os.name == "nt":
            self.assertEqual(report["font"], ["Segoe UI", 9])
            self.assertEqual(report["style"], "windows11")

    def test_one_that_holds_no_widgets_is_named(self):
        report = self._child(
            """
            kept = QtGui.QGuiApplication(["x", "-platform", "offscreen"])
            try:
                OffscreenApp.ensure()
            except RuntimeError as error:
                report["said"] = str(error)
            """
        )
        self.assertIn("QGuiApplication, which holds no widgets", report["said"])

    def test_one_that_runs_is_left_as_it_is(self):
        app = QtWidgets.QApplication.instance()
        look = (app.style().objectName(), app.font().toString(), app.palette().cacheKey())
        self.assertIs(OffscreenApp.ensure(), app)
        after = (app.style().objectName(), app.font().toString(), app.palette().cacheKey())
        self.assertEqual(look, after)


if __name__ == "__main__":
    unittest.main()
