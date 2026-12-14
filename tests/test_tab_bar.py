# !/usr/bin/python
# coding=utf-8
"""A row of tabs naming a panel's modes: keys, the saved value, the modes it drives."""

import os
import tempfile
import unittest

from qtpy import QtCore, QtWidgets

from conftest import QtBaseTestCase, setup_qt_application

setup_qt_application()

_UI = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>Modes</class>
 <widget class="QMainWindow" name="modes">
  <widget class="QWidget" name="centralwidget">
   <layout class="QVBoxLayout" name="vlayout">
    <item><widget class="TabBar" name="tabs"/></item>
    <item><widget class="QLabel" name="page_bake"/></item>
    <item><widget class="QLabel" name="page_manage"/></item>
   </layout>
  </widget>
 </widget>
 <customwidgets>
  <customwidget>
   <class>TabBar</class>
   <extends>QTabBar</extends>
   <header>uitk.widgets.tab_bar</header>
  </customwidget>
 </customwidgets>
 <resources/>
 <connections/>
</ui>
"""


class TabBarTestCase(QtBaseTestCase):
    def _bar(self, *tabs):
        from uitk import TabBar

        bar = self.track_widget(TabBar())
        for tab in tabs or (("Bake", "bake"), ("Manage", "manage")):
            bar.add_tab(*tab)
        return bar


class TestKeys(TabBarTestCase):
    def test_a_tab_is_called_by_its_key(self):
        bar = self._bar()

        self.assertEqual(bar.keys(), ("bake", "manage"))
        self.assertEqual(bar.current_key(), "bake")

    def test_a_tab_given_no_key_is_called_by_its_label(self):
        bar = self._bar(("Bake",), ("Manage", "manage"))

        self.assertEqual(bar.keys(), ("Bake", "manage"))

    def test_a_tab_carries_its_tooltip(self):
        bar = self._bar(("Bake", "bake", "What a new bake covers."))

        self.assertEqual(bar.tabToolTip(0), "What a new bake covers.")

    def test_a_key_makes_its_tab_current(self):
        bar = self._bar()

        self.assertTrue(bar.set_current_key("manage"))
        self.assertEqual(bar.currentIndex(), 1)

    def test_a_key_no_tab_carries_leaves_the_bar_where_it_is(self):
        bar = self._bar()
        bar.set_current_key("manage")

        self.assertFalse(bar.set_current_key("retired"))
        self.assertEqual(bar.current_key(), "manage")

    def test_an_empty_bar_has_no_current_key(self):
        from uitk import TabBar

        self.assertIsNone(self.track_widget(TabBar()).current_key())


class TestAnnounces(TabBarTestCase):
    """``key_changed`` carries the current tab's key."""

    def test_a_change_of_tab_is_announced_by_key(self):
        bar = self._bar()
        heard = []
        bar.key_changed.connect(heard.append)

        bar.setCurrentIndex(1)

        self.assertEqual(heard, ["manage"])

    def test_a_first_tab_is_announced_by_its_key_never_its_label(self):
        """It becomes current as it is added, before it holds its key."""
        from uitk import TabBar

        bar = self.track_widget(TabBar())
        heard = []
        bar.key_changed.connect(heard.append)

        bar.add_tab("Bake", "bake")
        bar.add_tab("Manage", "manage")

        self.assertEqual(heard, ["bake"])

    def test_an_emptied_bar_announces_nothing(self):
        bar = self._bar(("Bake", "bake"))
        heard = []
        bar.key_changed.connect(heard.append)

        bar.removeTab(0)

        self.assertEqual(heard, [])


class TestValue(TabBarTestCase):
    """The bar's value is its current key (the ``state_value`` protocol)."""

    def test_the_value_read_is_the_current_key(self):
        from uitk import ValueManager

        bar = self._bar()
        bar.setCurrentIndex(1)

        self.assertEqual(ValueManager.get_value(bar), "manage")

    def test_a_value_written_opens_its_tab(self):
        from uitk import ValueManager

        bar = self._bar()

        self.assertTrue(ValueManager.set_value(bar, "manage"))
        self.assertEqual(bar.currentIndex(), 1)

    def test_a_value_no_tab_carries_is_refused(self):
        from uitk import ValueManager

        bar = self._bar()

        self.assertFalse(ValueManager.set_value(bar, "retired"))
        self.assertEqual(bar.currentIndex(), 0)


class TestSize(TabBarTestCase):
    def test_tabs_fill_a_bar_of_fixed_height(self):
        """A style sizes a tab to its text: under it, a strip of the row's
        ground showed below every tab."""
        bar = self._bar()
        bar.setFixedHeight(19)
        bar.resize(240, 19)
        bar.show()
        QtWidgets.QApplication.processEvents()

        self.assertEqual({bar.tabRect(i).height() for i in range(bar.count())}, {19})

    def test_tabs_share_the_rows_whole_width(self):
        bar = self._bar()
        bar.resize(240, 19)
        bar.show()
        QtWidgets.QApplication.processEvents()

        self.assertEqual(bar.tabRect(0).left(), 0)
        self.assertEqual(bar.tabRect(bar.count() - 1).right(), 239)

    def test_the_row_never_forces_its_panel_wider(self):
        bar = self._bar(("A very long mode name", "a"), ("Another long mode name", "b"))

        self.assertEqual(bar.minimumSizeHint().width(), 0)


class TestDrivesAMode(TabBarTestCase):
    """``FieldVisibility.bind`` reads the bar's key as the mode."""

    def _panel(self):
        from uitk import FieldVisibility

        host = self.track_widget(QtWidgets.QWidget())
        box = QtWidgets.QVBoxLayout(host)
        bar = self._bar()
        self.bake, self.manage = (
            QtWidgets.QLabel("bake", host),
            QtWidgets.QLabel("manage", host),
        )
        for widget in (bar, self.bake, self.manage):
            box.addWidget(widget)
        self.changes = []
        fields = FieldVisibility(on_change=self.changes.append)
        fields.define("bake", [self.bake]).define("manage", [self.manage])
        host.show()
        return bar, fields

    def test_binding_shows_the_current_tabs_fields(self):
        bar, fields = self._panel()
        fields.bind(bar)

        self.assertEqual(fields.mode, "bake")
        self.assertTrue(self.bake.isVisible())
        self.assertFalse(self.manage.isVisible())

    def test_a_click_on_a_tab_shows_its_fields(self):
        bar, fields = self._panel()
        fields.bind(bar)

        bar.setCurrentIndex(1)

        self.assertEqual(fields.mode, "manage")
        self.assertFalse(self.bake.isVisible())
        self.assertTrue(self.manage.isVisible())
        self.assertEqual(self.changes, ["bake", "manage"])

    def test_a_combo_box_still_binds(self):
        bar, fields = self._panel()
        combo = QtWidgets.QComboBox(bar.parentWidget())
        combo.addItem("Bake", "bake")
        combo.addItem("Manage", "manage")
        fields.bind(combo)

        combo.setCurrentIndex(1)

        self.assertEqual(fields.mode, "manage")


class TestTheSavedTab(QtBaseTestCase):
    """A panel reopens on the tab a user left, named by its key."""

    ORG, APP = "uitk_tab_bar_test", "main"

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        with open(os.path.join(self.tmp.name, "modes.ui"), "w", encoding="utf-8") as f:
            f.write(_UI)
        self._clear()

    def tearDown(self):
        self._clear()
        self.tmp.cleanup()
        super().tearDown()

    def _clear(self):
        from uitk.managers.settings_manager import SettingsManager

        store = SettingsManager(org=self.ORG, app=self.APP)
        store.settings.clear()
        store.settings.sync()

    def _drain(self):
        for _ in range(10):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 12)

    def _session(self, tabs):
        from uitk.managers.settings_manager import SettingsManager
        from uitk.managers.state_manager import StateManager
        from uitk.switchboard import Switchboard

        class Modes:
            def __init__(s, switchboard, **_):
                s.sb = switchboard
                s.ui = switchboard.loaded_ui.modes
                s.picked = []

            def tabs_init(s, widget):
                if not widget.count():
                    for tab in tabs:
                        widget.add_tab(*tab)

            def tabs(s, key, widget=None):
                s.picked.append(key)

        sb = Switchboard(
            ui_source=self.tmp.name, slot_source=Modes, log_level="WARNING"
        )
        ui = sb.loaded_ui.modes
        self.track_widget(ui)
        sb.settings = SettingsManager(
            org=self.ORG, app=self.APP, namespace="switchboard"
        )
        ui.settings = sb.settings.branch(ui.objectName())
        ui.state = StateManager(ui.settings)
        ui.register_children()
        self._drain()
        return sb, ui

    def _end(self, sb, ui):
        ui.settings.sync()
        ui.close()
        sb.deleteLater()
        self._drain()

    def test_the_loader_builds_the_bar_from_a_ui_file(self):
        from uitk import TabBar

        sb, ui = self._session((("Bake", "bake"), ("Manage", "manage")))

        self.assertIsInstance(ui.tabs, TabBar)
        self.assertEqual(ui.tabs.keys(), ("bake", "manage"))

    def test_a_click_reaches_the_slot_named_for_the_bar(self):
        sb, ui = self._session((("Bake", "bake"), ("Manage", "manage")))

        ui.tabs.setCurrentIndex(1)
        self._drain()

        self.assertEqual(ui.slots.picked[-1:], ["manage"])

    def test_the_tab_left_is_the_tab_reopened(self):
        sb, ui = self._session((("Bake", "bake"), ("Manage", "manage")))
        ui.tabs.setCurrentIndex(1)
        self._drain()
        self._end(sb, ui)

        sb2, ui2 = self._session((("Bake", "bake"), ("Manage", "manage")))

        self.assertEqual(ui2.tabs.current_key(), "manage")

    def test_a_reordered_row_reopens_the_same_mode(self):
        """Saved by key, never by index: an index names another tab once the
        row gains or reorders one."""
        sb, ui = self._session((("Bake", "bake"), ("Manage", "manage")))
        ui.tabs.setCurrentIndex(1)
        self._drain()
        self._end(sb, ui)

        sb2, ui2 = self._session(
            (("Review", "review"), ("Bake", "bake"), ("Manage", "manage"))
        )

        self.assertEqual(ui2.tabs.current_key(), "manage")

    def test_a_saved_tab_the_row_no_longer_has_opens_on_the_first(self):
        sb, ui = self._session((("Bake", "bake"), ("Manage", "manage")))
        ui.tabs.setCurrentIndex(1)
        self._drain()
        self._end(sb, ui)

        sb2, ui2 = self._session((("Bake", "bake"), ("Review", "review")))

        self.assertEqual(ui2.tabs.current_key(), "bake")


if __name__ == "__main__":
    unittest.main()
