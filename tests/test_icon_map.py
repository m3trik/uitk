# !/usr/bin/python
# coding=utf-8
"""The icon map: which drawing an icon name shows, everywhere or on one button.

Run standalone: python -m tests.test_icon_map
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtWidgets  # noqa: E402

from uitk.managers.icon_manager import IconManager  # noqa: E402
from uitk.managers.icon_map import IconMap  # noqa: E402
from uitk.managers.settings_manager import SettingsManager  # noqa: E402


def _image(icon, size=16):
    return icon.pixmap(QtCore.QSize(size, size)).toImage()


def _drawn(name, size=16, color=None):
    return _image(IconManager.render(name, size=(size, size), color=color), size)


class _MapCase(QtBaseTestCase):
    """Starts and ends on an empty process-wide map."""

    def setUp(self):
        super().setUp()
        IconManager.icon_map.replace({})
        self.addCleanup(IconManager.icon_map.replace, {})

    def button(self, key=None, name="menu", color=None):
        """A button drawn as icon *name*, named *key* as the switchboard does."""
        button = self.track_widget(QtWidgets.QPushButton())
        if key:
            IconManager.name_button(button, key)
        IconManager.set_icon(button, name, color=color)
        return button


class TestIconMap(QtBaseTestCase):
    """The data alone: no widget."""

    def setUp(self):
        super().setUp()
        self.settings = SettingsManager(app="test_icon_map")
        self.settings.clear()
        self.addCleanup(self.settings.clear)
        self.map = IconMap(settings=self.settings)

    def _first(self, name, button=None):
        return self.map.candidates(name, button)[0]

    def test_an_unmapped_name_draws_itself(self):
        self.assertEqual(self.map.candidates("save"), ["save"])

    def test_a_menu_button_is_vertical_dots_by_default(self):
        self.assertEqual(self.map.candidates("menu"), ["more_vertical", "menu"])

    def test_the_lines_can_be_put_back(self):
        self.map.set("menu", "menu")
        self.assertEqual(self._first("menu"), "menu")

    def test_a_button_wins_over_the_application_for_itself_alone(self):
        self.map.set("menu", "more")
        self.map.set("menu", "menu", button="exporter/b000")
        self.assertEqual(self._first("menu", "exporter/b000"), "menu")
        self.assertEqual(self._first("menu", "exporter/b001"), "more")
        self.assertEqual(self._first("menu"), "more")

    def test_reset_shows_what_is_under_it(self):
        self.map.set("menu", "more")
        self.map.set("menu", "menu", button="exporter/b000")
        self.map.set("menu", None, button="exporter/b000")
        self.assertEqual(self._first("menu", "exporter/b000"), "more")
        self.map.set("menu", None)
        self.assertEqual(self._first("menu", "exporter/b000"), "more_vertical")

    def test_picking_what_is_shown_anyway_stores_nothing(self):
        """Otherwise a row would read as changed and look the same."""
        self.map.set("save", "save")
        self.map.set("menu", "more_vertical")
        self.map.set("menu", "more")
        self.map.set("menu", "more", button="exporter/b000")
        self.assertEqual(self.map.export(), {"application": {"menu": "more"}, "buttons": {}})

    def test_clear_empties_the_application_s_or_the_buttons_named(self):
        self.map.set("menu", "more")
        for button in ("exporter/b000", "exporter/b001", "baker/b000"):
            self.map.set("menu", "menu", button=button)
        self.map.clear(["exporter/b000", "exporter/b001", "never/changed"])
        self.assertEqual(self.map.buttons(), ["baker/b000"])
        self.assertEqual(self.map.own(), {"menu": "more"})
        self.map.clear([])  # no button, not the application's
        self.assertEqual(self.map.own(), {"menu": "more"})
        self.map.clear()
        self.assertEqual(self.map.own(), {})
        self.assertEqual(self.map.buttons(), ["baker/b000"])

    def test_it_is_kept_between_sessions(self):
        self.map.set("menu", "more")
        self.map.set("save", "check", button="exporter/b000")
        self.assertEqual(
            IconMap(settings=self.settings).export(),
            {"application": {"menu": "more"}, "buttons": {"exporter/b000": {"save": "check"}}},
        )

    def test_two_open_applications_keep_each_other_s_edits(self):
        """The other one is a process: in one process Qt shares the file's cache."""
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "icons.ini")

            def settings():
                return SettingsManager(qsettings=QtCore.QSettings(path, QtCore.QSettings.IniFormat))

            here = IconMap(settings=settings())
            here.set("pin", "check")  # read and written before the other's edit
            code = (
                "import sys; from qtpy import QtCore; from uitk import IconMap, SettingsManager; "
                "q = QtCore.QSettings(sys.argv[1], QtCore.QSettings.IniFormat); "
                "IconMap(settings=SettingsManager(qsettings=q)).set('menu', 'more')"
            )
            subprocess.run(
                [sys.executable, "-c", code, path],
                check=True,
                env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)},
            )
            here.set("save", "check")
            self.assertEqual(here.own(), {"pin": "check", "menu": "more", "save": "check"})
            del here

    def test_an_edit_is_on_disk_before_it_is_announced(self):
        """Redrawing takes a while, and another application may edit meanwhile."""
        calls = []
        icon_map = IconMap(settings=self.settings, on_changed=lambda: calls.append("changed"))
        with mock.patch.object(type(self.settings), "sync", lambda _self: calls.append("sync")), mock.patch.object(
            type(self.settings), "setValue", lambda _self, *_: calls.append("write")
        ):
            icon_map.set("menu", "more")
        self.assertEqual(calls[-3:], ["write", "sync", "changed"])

    def test_a_stored_value_of_another_shape_is_ignored(self):
        for stored in ("text", ["menu"], {"application": "x", "buttons": {"a": 1, "b": {"menu": 3}}}):
            with self.subTest(stored=stored):
                self.settings.setValue(IconMap.KEY, stored)
                self.assertEqual(
                    IconMap(settings=self.settings).export(), {"application": {}, "buttons": {}}
                )

    def test_a_change_is_announced_and_a_non_change_is_not(self):
        calls = []
        icon_map = IconMap(settings=self.settings, on_changed=lambda: calls.append(1))
        icon_map.set("menu", "more")
        icon_map.set("menu", "more")
        self.assertEqual(len(calls), 1)


class TestIconsAreDrawnThroughTheMap(_MapCase):
    def test_get_draws_the_mapped_glyph(self):
        self.assertEqual(_image(IconManager.get("menu")), _drawn("more_vertical"))
        self.assertNotEqual(_drawn("menu"), _drawn("more_vertical"))

    def test_the_header_s_menu_button_shows_the_dots(self):
        from uitk.widgets.header import Header

        header = self.track_widget(Header(config_buttons=["menu"]))
        button = header.buttons["menu"]
        info = IconManager.registered_info(button)
        self.assertEqual(info["name"], "menu")
        size = info["size"][0]
        self.assertEqual(
            _image(button.icon(), size),
            _drawn("more_vertical", size, IconManager._last_update_color[id(button)]),
        )

    def test_a_drawing_that_left_the_set_falls_back(self):
        IconManager.icon_map.set("save", "no_such_drawing")
        IconManager.icon_map.set("save", "gone_too", button="exporter/b000")
        self.assertEqual(IconManager.resolve("save", "exporter/b000"), "save")

    def test_a_drawing_with_no_file_is_looked_for_once(self):
        """Another application's own drawing is missing in this one, and every
        icon call searched the disk for it (measured: 405 us, 0.9 unmapped)."""
        IconManager.icon_map.set("save", "another_product_s")
        IconManager.resolve("save")
        with mock.patch.object(Path, "exists", side_effect=AssertionError("searched again")):
            self.assertEqual(IconManager.resolve("save"), "save")

    def test_a_folder_registered_later_brings_its_drawing(self):
        IconManager.icon_map.set("save", "late_icon")
        self.assertEqual(IconManager.resolve("save"), "save")
        dirs = list(IconManager._icon_dirs)
        self.addCleanup(IconManager.clear_cache)
        self.addCleanup(IconManager._icon_dirs.__setitem__, slice(None), dirs)
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "late_icon.svg").write_text(
                '<svg viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8"
            )
            IconManager.register_icon_dir(folder)
            self.assertEqual(IconManager.resolve("save"), "late_icon")

    def test_a_button_shows_its_own_drawing_and_the_others_the_application_s(self):
        IconManager.icon_map.set("menu", "menu", button="exporter/b000")
        own, other, unnamed = self.button("exporter/b000"), self.button("exporter/b001"), self.button()
        color = IconManager._last_update_color[id(own)]
        self.assertEqual(_image(own.icon()), _drawn("menu", color=color))
        self.assertEqual(_image(other.icon()), _drawn("more_vertical", color=color))
        self.assertEqual(_image(unnamed.icon()), _drawn("more_vertical", color=color))

    def test_an_icon_set_before_the_button_is_named(self):
        """A Slots class may draw a button as it is built, before its widgets
        are initialized."""
        IconManager.icon_map.set("menu", "menu", button="exporter/b000")
        button = self.button(color="#ff0000")
        IconManager.name_button(button, "exporter/b000")
        self.assertEqual(_image(button.icon()), _drawn("menu", color="#ff0000"))

    def test_a_button_s_other_icon_is_not_the_one_chosen(self):
        """One that swaps its icon by state keeps telling the states apart."""
        IconManager.icon_map.set("play", "check", button="player/b000")
        button = self.button("player/b000", "play", color="#ff0000")
        self.assertEqual(_image(button.icon()), _drawn("check", color="#ff0000"))
        IconManager.swap_icon(button, "pause", color="#ff0000")
        self.assertEqual(_image(button.icon()), _drawn("pause", color="#ff0000"))

    def test_a_change_redraws_what_is_on_screen(self):
        themed, pinned = self.button("exporter/b000"), self.button("exporter/b000", color="#ff0000")
        other = self.button("exporter/b001")
        color = IconManager._last_update_color[id(themed)]

        IconManager.icon_map.set("menu", "more", button="exporter/b000")

        self.assertEqual(_image(themed.icon()), _drawn("more", color=color))
        self.assertEqual(_image(pinned.icon()), _drawn("more", color="#ff0000"))
        self.assertEqual(_image(other.icon()), _drawn("more_vertical", color=color))
        self.assertEqual(IconManager.registered_info(pinned)["name"], "menu")

    def test_the_buttons_listed_are_named_and_show_an_icon(self):
        named = self.button("exporter/b000")
        self.button()
        bare = self.track_widget(QtWidgets.QPushButton("Export"))
        IconManager.name_button(bare, "exporter/b001")
        mine = {k: w for k, w in IconManager.buttons().items() if k.startswith("exporter/")}
        self.assertEqual(mine, {"exporter/b000": named})

    def test_a_change_redraws_a_label(self):
        label = self.track_widget(QtWidgets.QLabel("Recent"))
        IconManager.set_label_icon(label, "folder")
        before = label.text()
        IconManager.icon_map.set("folder", "save")
        self.assertNotEqual(label.text(), before)
        self.assertEqual(label.property("iconLabelText"), "Recent")

    def test_a_label_given_other_text_since_keeps_it(self):
        label = self.track_widget(QtWidgets.QLabel("Recent"))
        IconManager.set_label_icon(label, "folder")
        label.setText("Something else")
        IconManager.icon_map.set("folder", "save")
        self.assertEqual(label.text(), "Something else")

    def test_a_change_redraws_tree_and_table_cells(self):
        from uitk.widgets.tableWidget import TableWidget
        from uitk.widgets.treeWidget import TreeWidget

        tree = self.track_widget(TreeWidget())
        item = QtWidgets.QTreeWidgetItem(tree, ["node"])
        tree.set_item_icon(item, "folder", color="#ff0000")
        table = self.track_widget(TableWidget())
        table.setRowCount(1)
        table.setColumnCount(1)
        table.actions.add(0, {"on": {"icon": "folder", "color": "#ff0000", "icon_size": (16, 16)}}, header_icon="folder")
        table.actions.set(0, 0, "on")

        IconManager.icon_map.set("folder", "save")

        self.assertEqual(_image(item.icon(0)), _drawn("save", color="#ff0000"))
        self.assertEqual(_image(table.item(0, 0).icon()), _drawn("save", color="#ff0000"))
        self.assertEqual(
            _image(table.horizontalHeaderItem(0).icon(), 14), _drawn("save", 14)
        )

    def test_names_lists_the_set_and_a_registered_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "product_icon.svg"), "w", encoding="utf-8") as f:
                f.write('<svg viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg"/>')
            dirs = list(IconManager._icon_dirs)
            self.addCleanup(IconManager._icon_dirs.__setitem__, slice(None), dirs)
            IconManager.register_icon_dir(folder)
            names = IconManager.names()
        self.assertEqual(names, sorted(set(names)))
        for name in ("menu", "more", "more_vertical", "product_icon"):
            self.assertIn(name, names)


class TestAPanelSButtons(_MapCase):
    """Which buttons the switchboard names: the ones the panel's Slots handle."""

    UI = (
        '<?xml version="1.0" encoding="UTF-8"?><ui version="4.0"><class>X</class>'
        '<widget class="QMainWindow" name="x"><widget class="QWidget" name="central">'
        '<layout class="QVBoxLayout" name="lay">'
        '<item><widget class="Header" name="header"/></item>'
        '<item><widget class="PushButton" name="b000"/></item>'
        '<item><widget class="QPushButton" name="b001"/></item>'
        '<item><widget class="QPushButton" name="unhandled"/></item>'
        "</layout></widget></widget><customwidgets>"
        "<customwidget><class>Header</class><extends>QLabel</extends><header>uitk.widgets.header.h</header></customwidget>"
        "<customwidget><class>PushButton</class><extends>QPushButton</extends><header>uitk.widgets.pushButton.h</header></customwidget>"
        "</customwidgets></ui>"
    )

    class ExporterSlots:
        def __init__(self, switchboard):
            self.sb = switchboard

        def header_init(self, widget):
            widget.config_buttons("menu")
            widget.menu.add("QCheckBox", setText="x")

        def b000_init(self, widget):
            IconManager.set_icon(widget, "undo", color="#ff0000")
            widget.option_box.menu.add("QCheckBox", setText="x")

        def b001(self):
            """Handled, with its icon set by other code."""

    def load(self, *names):
        from uitk.switchboard import Switchboard

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in names:
            Path(folder.name, f"{name}.ui").write_text(self.UI, encoding="utf-8")
        sb = Switchboard(ui_source=folder.name, slot_source=self.ExporterSlots, log_level="WARNING")
        uis = []
        for name in names:
            ui = self.track_widget(sb.get_ui(name))
            ui.show()
            for child in ("b001", "unhandled"):
                IconManager.set_icon(ui.findChild(QtWidgets.QPushButton, child), "redo")
            app.processEvents()
            uis.append(ui)
        return uis

    def test_only_the_panel_s_own_buttons_can_have_their_own_drawing(self):
        """Its header's and option boxes' are in every panel: the application's."""
        (ui,) = self.load("exporter")
        drawn = {IconManager.registered_info(w)["name"] for w in ui.findChildren(QtWidgets.QAbstractButton) if IconManager.registered_info(w)}
        self.assertLessEqual({"menu", "undo", "redo"}, drawn)  # all there to be listed
        mine = [key for key, w in IconManager.buttons().items() if w.window() is ui]
        self.assertEqual(sorted(mine), ["exporter/b000", "exporter/b001"])

    def test_a_panel_and_its_submenu_show_one_button_alike(self):
        IconManager.icon_map.set("undo", "save", button="exporter/b000")
        for ui in self.load("exporter", "exporter#submenu"):
            with self.subTest(ui=ui.objectName()):
                self.assertEqual(_image(ui.b000.icon()), _drawn("save", color="#ff0000"))


if __name__ == "__main__":
    unittest.main()
