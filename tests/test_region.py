# !/usr/bin/python
# coding=utf-8
"""Regression: ``Region.visible_on_mouse_over`` must track its own
connection state.

Bug (live report, Blender/PySide6 6.10.1): every ``Region`` construction
flooded the host console with two ``libpyside: Failed to disconnect``
RuntimeWarnings — ``__init__`` assigns the property its default ``False``,
and the setter unconditionally tried to disconnect signals that were never
connected. PySide2 raises ``RuntimeError`` there (silenced by the existing
``except``); PySide6 6.10 instead *emits a warning per call* and the except
silences nothing. The marking-menu overlay builds many Regions per page, so
a single DCC launch produced hundreds of warning lines. The same
by-current-value logic also double-connected on a repeated ``True`` (slots
fired twice per enter/leave).

Fix: the setter tracks ``_mouse_over_connections`` and connects/disconnects
only on a real state change.
"""
import unittest
import os
import warnings

from qtpy import QtWidgets

from conftest import QtBaseTestCase
from uitk.widgets.region import Region

# These tests construct top-level Regions (Region(None) → setVisible(True) →
# a native top-level window). Tearing that window down under the headless
# `offscreen` QPA plugin FLAKILY SIGSEGVs pytest mid-run on PySide6 6.10.x
# Linux (a deferred event dispatched into the half-torn-down widget) — it
# killed the publish CI at test_construction on one run and test_repeated_false
# on another, while passing on a third. Child Regions (the marking-menu
# overlay's) are unaffected. The visible_on_mouse_over disconnect-tracking
# these assert on is exercised on real displays / the Windows-offscreen local
# suite; skip only under offscreen. `startswith` matches Qt's `offscreen:<opts>`
# handling. Mirrors the suite's other offscreen carve-outs (e.g. the ignored
# test_marking_menu_integration.py).
_OFFSCREEN_QPA = os.environ.get("QT_QPA_PLATFORM", "").lower().startswith("offscreen")


@unittest.skipIf(
    _OFFSCREEN_QPA,
    "top-level Region teardown flakily SIGSEGVs the offscreen QPA on PySide6 "
    "6.10.x; exercised on real displays / Windows-offscreen local instead",
)
class TestRegionMouseOverConnections(QtBaseTestCase):
    def _make_region(self, **kwargs):
        region = Region(None, **kwargs)
        self.track_widget(region)
        return region

    def test_construction_emits_no_disconnect_warning(self):
        """Default ``visible_on_mouse_over=False`` must not attempt a
        disconnect (PySide6 6.10 emits a RuntimeWarning per attempt)."""
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            self._make_region()  # would raise pre-fix on PySide6 6.10

    def test_repeated_false_emits_no_disconnect_warning(self):
        region = self._make_region()
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            region.visible_on_mouse_over = False

    def test_repeated_true_does_not_double_connect(self):
        """A second ``True`` must not stack a duplicate connection. Detected
        through behavior: with a stacked duplicate, ONE opt-out disconnect
        leaves a live connection behind and enter still shows the child."""
        region = self._make_region()
        child = QtWidgets.QWidget(region)
        region.visible_on_mouse_over = True
        region.visible_on_mouse_over = True
        self.assertTrue(region._mouse_over_connections)

        region.visible_on_mouse_over = False
        self.assertFalse(region._mouse_over_connections)
        region.on_enter.emit()
        self.assertFalse(
            child.isVisible(),
            "a single opt-out must fully disconnect — a shown child means "
            "the repeated True stacked a duplicate connection",
        )

    def test_toggle_cycle_connects_and_disconnects(self):
        region = self._make_region()
        child = QtWidgets.QWidget(region)
        region.show()
        region.visible_on_mouse_over = True
        self.assertFalse(child.isVisible(), "children start hidden")
        region.on_enter.emit()
        self.assertTrue(child.isVisible(), "enter shows children while on")
        region.visible_on_mouse_over = False
        child.hide()
        region.on_enter.emit()
        self.assertFalse(child.isVisible(), "enter is inert after opt-out")


class TestAChildRegion(QtBaseTestCase):
    """As the marking menu holds them, so no native window is torn down."""

    def test_enter_and_leave_do_nothing_once_it_is_turned_off(self):
        """Maya's Qt kept both connections. Added: 2026-12-30"""
        host = self.track_widget(QtWidgets.QWidget())
        region = Region(host)
        child = QtWidgets.QWidget(region)
        region.visible_on_mouse_over = True
        region.visible_on_mouse_over = False
        child.hide()
        region.on_enter.emit()
        self.assertTrue(child.isHidden())
        child.show()
        region.on_leave.emit()
        self.assertFalse(child.isHidden())


if __name__ == "__main__":
    unittest.main()
