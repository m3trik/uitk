#!/usr/bin/python
# coding=utf-8
"""Every panel opened unseen (``uitk.testing.PanelSweep``): what one raises or logs is
an issue that names it, and the next is still opened."""

import logging
import os
import unittest
import warnings
from unittest import mock

from conftest import setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtWidgets

from uitk.testing import PanelSweep, StageGuard


def panel(*says):
    """What builds a panel that calls each of *says* as it is made."""

    def build():
        for say in says:
            say()
        return QtWidgets.QLabel("a panel")

    return build


def raises():
    raise RuntimeError("no such scene")


def row_of(height, wrap=None):
    """What builds a panel of one 19 px field in a row held to *height*."""

    def build():
        window, row = QtWidgets.QWidget(), QtWidgets.QGroupBox()
        field = QtWidgets.QSpinBox(row, prefix="Width: ")
        field.setObjectName("s000")
        field.setGeometry(0, 0, 80, 19)
        row.setObjectName("levels")
        row.setFixedSize(100, height)
        layout = QtWidgets.QVBoxLayout(window)
        layout.addWidget(wrap(row) if wrap else row)
        return window

    return build


def scrolled(row):
    area = QtWidgets.QScrollArea()
    area.setFixedSize(60, 12)
    area.setWidget(row)
    return area


class TestPanelSweep(unittest.TestCase):
    def setUp(self):
        self.logger = logging.getLogger("a panel's own")
        self.logger.propagate = False  # as a class's own logger with its handlers
        self.addCleanup(setattr, self.logger, "propagate", True)
        self.logger.addHandler(logging.NullHandler())

    def found(self, panels, only=""):
        with mock.patch.dict(os.environ, {PanelSweep.ONLY: only}):
            report = PanelSweep(panels).run()
        return report, [(i.location, i.severity) for i in report.issues]

    def test_quiet_panels_are_ok(self):
        report, issues = self.found(
            {"a": panel(lambda: self.logger.info("ready")), "b": panel()}
        )
        self.assertTrue(report.ok, report)
        self.assertEqual((report.opened, issues), (["a", "b"], []))

    def test_one_set_of_guards_stands_over_them_all(self):
        """Between two panels too: what the first left running reaches nothing."""
        real, up = StageGuard._shut_ports, []
        shut = mock.patch.object(
            StageGuard, "_shut_ports", side_effect=lambda lift: (up.append(1), real(lift))
        )
        with shut:
            self.assertTrue(self.found({"a": panel(), "b": panel()})[0].ok)
        self.assertEqual(up, [1])
        self.assertFalse(StageGuard.is_up())

    def test_what_one_says_or_raises_is_named_and_the_rest_still_open(self):
        later = lambda: QtCore.QTimer.singleShot(0, raises)
        report, issues = self.found(
            {
                "warns": panel(lambda: self.logger.warning("no %s", "preset")),
                "fails": panel(lambda: self.logger.error("lost")),
                "python": panel(lambda: warnings.warn("old", RuntimeWarning)),
                "raises": panel(raises),
                "later": panel(later),
                "quiet": panel(),
            }
        )
        self.assertFalse(report.ok)
        self.assertEqual(
            issues,
            [
                ("warns", "warning"),
                ("fails", "error"),
                ("python", "warning"),
                ("raises", "error"),
                ("later", "error"),
            ],
        )
        self.assertEqual(report.opened, ["warns", "fails", "python", "quiet"])
        for words in ("no preset", "lost", "old", "no such scene"):
            self.assertIn(words, str(report))
        self.assertEqual(logging.Logger.handle.__name__, "handle", "left listening")

    def test_what_a_panel_may_say_is_no_issue(self):
        says = panel(
            lambda: self.logger.error("Painter not found. Install it."),
            lambda: self.logger.error("lost"),
        )
        report = PanelSweep({"a": says}, expected=["not found. "]).run()
        self.assertEqual([i.message for i in report.issues], ["a panel's own: lost"])

    def test_a_widget_cut_by_what_holds_it_is_named(self):
        report, issues = self.found({"a": row_of(15), "b": row_of(19)})
        self.assertEqual(issues, [("a", "warning")])
        self.assertEqual(report.opened, ["a", "b"])
        self.assertEqual(
            report.issues[0].message,
            "s000 'Width: 0' (QSpinBox) shows 80 x 15 of its 80 x 19 px: "
            "levels (QGroupBox) cuts it",
        )

    def test_one_folded_away_or_scrolled_is_not_cut(self):
        report, issues = self.found({"folded": row_of(0), "scrolled": row_of(19, scrolled)})
        self.assertEqual(issues, [], report)

    def test_it_keeps_to_the_panels_named(self):
        panels = {"a": panel(), "b": panel(raises), "c": panel()}
        self.assertEqual(self.found(panels, "c,a")[0].opened, ["c", "a"])
        with self.assertRaisesRegex(ValueError, "no panel d"):
            self.found(panels, "a,d")


if __name__ == "__main__":
    unittest.main()
