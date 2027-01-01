# !/usr/bin/python
# coding=utf-8
"""The Icon Editor: the window over ``IconManager.icon_map``.

Run standalone: python -m tests.test_icon_editor
"""

import tempfile
import unittest
from pathlib import Path

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtWidgets  # noqa: E402

from uitk.managers.icon_manager import IconManager  # noqa: E402
from uitk.managers.settings_manager import SettingsManager  # noqa: E402
from uitk.switchboard import Switchboard  # noqa: E402
from uitk.widgets.footer import Footer  # noqa: E402

#: A panel of two buttons; what they show is its Slots class's to say.
UI = (
    '<?xml version="1.0" encoding="UTF-8"?><ui version="4.0"><class>X</class>'
    '<widget class="QMainWindow" name="x"><widget class="QWidget" name="central">'
    '<layout class="QVBoxLayout" name="lay">'
    '<item><widget class="QPushButton" name="b000"/></item>'
    '<item><widget class="QPushButton" name="b001"/></item>'
    "</layout></widget></widget></ui>"
)


class _Slots:
    def __init__(self, switchboard):
        self.sb = switchboard


class SpinnerSlots(_Slots):
    """Sets icons: one in an init, one from a comprehension in a helper."""

    def b000_init(self, widget):
        IconManager.set_icon(widget, "undo")
        widget.setToolTip("Go back a page.\nShift: ten pages.")

    def b001_init(self, widget):
        self._dress([widget])

    @staticmethod
    def _dress(widgets):
        return [IconManager.set_icon(w, "redo") for w in widgets]


class PlainerSlots(_Slots):
    """No icon anywhere."""

    def b000(self):
        pass


class OutsideSlots(_Slots):
    """Its icon is set by code outside the class, so it shows only once loaded."""

    def b000_init(self, widget):
        _set_elsewhere(widget)


class TardySlots(_Slots):
    """Sets its icon a turn of the event loop after it is built."""

    def __init__(self, switchboard):
        super().__init__(switchboard)
        QtCore.QTimer.singleShot(0, self._initialize_ui)

    def _initialize_ui(self):
        IconManager.set_icon(self.sb.loaded_ui.tardy.b000, "link")

    def b000(self):
        pass


class FootedSlots(_Slots):
    """Its icon buttons are rows its footer builds."""

    def central_init(self, widget):
        rows = (("b007", "save", "Save It", "Keeps the work."),)
        Footer(widget).add_slot_buttons(rows)

    def b007(self):
        pass


def _set_elsewhere(widget):
    IconManager.set_icon(widget, "link")


class _EditorCase(QtBaseTestCase):
    NAMES = ("footed", "outside", "plainer", "spinner", "spinner#submenu", "tardy")

    def setUp(self):
        super().setUp()
        # The map and the live buttons are the process's, as they are in an
        # application: other tests' buttons may still be alive.
        live = dict(IconManager._widget_icons)
        IconManager._widget_icons.clear()
        self.addCleanup(IconManager._widget_icons.update, live)
        IconManager.icon_map.replace({})
        self.addCleanup(IconManager.icon_map.replace, {})
        settings = SettingsManager(namespace="icon_editor")
        settings.clear()
        self.addCleanup(settings.clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in self.NAMES:
            Path(folder.name, f"{name}.ui").write_text(UI, encoding="utf-8")
        self.sb = Switchboard(
            ui_source=folder.name,
            slot_source=[SpinnerSlots, PlainerSlots, OutsideSlots, TardySlots, FootedSlots],
            log_level="WARNING",
        )
        self.editor = self.track_widget(self.sb.editors.get("icon_editor"))

    def loaded(self):
        return [name for name in self.NAMES if self.sb.loaded_ui.peek(name) is not None]

    def targets(self):
        combo = self.editor.cmb_ui
        return [combo.itemText(i) for i in range(combo.count())]

    def panel_button(self, key, icon, text="", tooltip=""):
        """A live button of a panel, named *key* as the switchboard does."""
        button = self.track_widget(QtWidgets.QPushButton(text))
        button.setObjectName(key.rpartition("/")[2])
        button.setToolTip(tooltip)
        IconManager.name_button(button, key)
        IconManager.set_icon(button, icon)
        return button

    def row(self, name, button=None):
        """``(drawn as, resettable)`` of a row, by what it maps."""
        editor = self.editor
        row = editor.row_of(name, button)
        if row is None:
            return None
        return (
            editor.table.item(row, editor.COL_DRAWING).text(),
            editor.table.actions.get(row, editor.COL_RESET) == "own",
        )

    def pick(self, drawing):
        """Click *drawing* in the grid, as a person does."""
        grid = self.editor.grid
        for index in range(grid.count()):
            if grid.item(index).data(QtCore.Qt.UserRole) == drawing:
                grid.itemClicked.emit(grid.item(index))
                return
        self.fail(f"no drawing {drawing!r} in the grid")

    def shown(self):
        table = self.editor.table
        return [
            table.item(row, self.editor.COL_NAME).text()
            for row in range(table.rowCount())
            if not table.isRowHidden(row)
        ]

    def drawings(self):
        grid = self.editor.grid
        items = [grid.item(i) for i in range(grid.count())]
        return [i.data(QtCore.Qt.UserRole) for i in items if not i.isHidden()]


class TestIconEditor(_EditorCase):
    def test_every_icon_and_every_drawing_is_listed(self):
        names = IconManager.names()
        self.assertEqual(self.shown(), names)
        self.assertEqual(self.drawings(), names)

    def test_uitk_s_own_choice_is_shown_and_is_not_resettable(self):
        self.assertEqual(self.row("menu"), ("more_vertical", False))
        self.assertEqual(self.row("save"), ("", False))

    def test_a_drawing_clicked_is_the_selected_icon_s(self):
        self.editor.select("menu")
        self.pick("more")
        self.assertEqual(IconManager.icon_map.own(), {"menu": "more"})
        self.assertEqual(self.row("menu"), ("more", True))
        self.assertEqual(self.editor.selected(), ("menu", None))  # still on it
        self.assertEqual(self.editor.grid.currentItem().data(QtCore.Qt.UserRole), "more")

    def test_the_list_stays_where_it_was_scrolled_to(self):
        self.editor.show()
        app.processEvents()
        bar = self.editor.table.verticalScrollBar()
        self.editor.select("menu")
        bar.setValue(bar.maximum() // 2)
        before = bar.value()
        self.assertGreater(before, 0)
        self.pick("more")
        app.processEvents()
        self.assertEqual(bar.value(), before)

    def test_a_drawing_clicked_with_no_icon_selected_maps_nothing(self):
        self.editor.table.clearSelection()
        self.pick("more")
        self.assertEqual(IconManager.icon_map.export(), {"application": {}, "buttons": {}})

    def test_a_preset_is_the_whole_map(self):
        IconManager.icon_map.set("menu", "more")
        IconManager.icon_map.set("save", "check", button="exporter/b000")
        saved = IconManager.icon_map.export()
        self.editor.save_preset("mine")
        self.addCleanup(self.editor.delete_preset, "mine")
        IconManager.icon_map.replace({})
        self.assertTrue(self.editor.load_preset("mine"))
        self.assertEqual(IconManager.icon_map.export(), saved)
        self.assertEqual(self.row("menu"), ("more", True))


    def test_it_opens_at_its_own_size_however_long_the_list(self):
        for ui_name in (None, "spinner"):
            with self.subTest(ui_name=ui_name):
                SettingsManager(namespace="icon_editor").clear()
                editor = self.track_widget(type(self.editor)(self.sb))
                size = editor.size()
                editor.show()
                editor.show_ui(ui_name)
                app.processEvents()
                self.assertEqual(editor.size(), size)

    def test_its_icons_are_in_its_theme_s_color_and_follow_it(self):
        """They were drawn as the window was shown, before it had its theme."""
        other = self.track_widget(QtWidgets.QWidget())
        self.editor.show()
        colors = set()
        for theme, others in (("dark", "high-contrast"), ("high-contrast", "dark")):
            with self.subTest(theme=theme):
                if theme != "dark":  # what it opens in
                    self.editor.style.set(theme=theme)
                type(self.editor.style)(other).set(theme=others)  # the last one themed
                color = self.editor.style.get_icon_color(self.editor)
                colors.add(color)
                expected = IconManager.render("stop", (16, 16), color).pixmap(16, 16).toImage()
                self.assertEqual(self.glyph(self.editor.grid, "stop"), expected)
                self.assertEqual(self.glyph(self.editor.table, "stop"), expected)
        self.assertEqual(len(colors), 2, colors)

    def glyph(self, view, name):
        if view is self.editor.table:
            item = view.item(self.editor.row_of(name), self.editor.COL_NAME)
        else:
            item = view.item(IconManager.names().index(name))
        return item.icon().pixmap(16, 16).toImage()


class TestTheFilters(_EditorCase):
    def test_the_list_s_reads_the_name_and_the_drawing_and_leaves_the_icons(self):
        self.editor.le_filter.setText("*more_vert*")
        self.assertEqual(self.shown(), ["menu", "more_vertical"])
        self.editor.le_filter.setText("save, menu")
        self.assertEqual(self.shown(), ["menu", "save"])
        self.assertEqual(self.drawings(), IconManager.names())
        self.editor.le_filter.setText("")
        self.assertEqual(self.shown(), IconManager.names())

    def test_the_icons_own_leaves_the_list(self):
        self.editor.le_icons.setText("more*, !more_vertical")
        expected = [n for n in IconManager.names() if n.startswith("more") and n != "more_vertical"]
        self.assertIn("more", expected)
        self.assertEqual(self.drawings(), expected)
        self.assertEqual(self.shown(), IconManager.names())

    def test_the_icons_filter_outlives_an_edit_and_a_reopening(self):
        self.editor.le_icons.setText("more*")
        before = self.drawings()
        self.editor.select("menu")
        self.pick("more")
        self.editor.refresh()
        self.assertEqual(self.drawings(), before)
        again = self.track_widget(type(self.editor)(self.sb))
        self.assertEqual((again.le_icons.text(), again.le_filter.text()), ("more*", ""))


class TestTheUis(_EditorCase):
    """Target UI: the application, then each UI with an icon button."""

    def test_it_opens_on_the_application_and_builds_no_ui(self):
        self.assertIsNone(self.editor.ui_name)
        self.assertEqual(self.loaded(), [])

    def test_a_ui_that_sets_icons_is_listed_once_and_the_others_are_hidden(self):
        self.assertEqual(self.targets(), ["Application", "footed", "spinner", "tardy"])
        self.assertTrue(self.editor.chk_hide_empty.isChecked())

    def test_the_hidden_ones_can_be_listed_and_stay_listed(self):
        self.editor.chk_hide_empty.setChecked(False)
        self.assertEqual(self.targets(), ["Application", "footed", "outside", "plainer", "spinner", "tardy"])
        self.assertEqual(self.loaded(), [])
        again = self.track_widget(type(self.editor)(self.sb))
        self.assertFalse(again.chk_hide_empty.isChecked())

    def test_a_ui_whose_footer_builds_its_icon_buttons_is_listed(self):
        """Materials was missing until it had been opened once. Added: 2026-12-30"""
        self.assertIn("footed", self.targets())
        self.assertEqual(self.loaded(), [])
        self.editor.show_ui("footed")
        app.processEvents()
        self.assertEqual(self.row("save", "footed/b007"), ("save", False))

    def test_picking_a_ui_never_opened_lists_its_buttons(self):
        self.assertTrue(self.editor.show_ui("spinner"))
        self.assertEqual(self.loaded(), ["spinner", "spinner#submenu"])
        self.assertEqual(self.shown(), ["b001", "Go back a page"])
        self.assertEqual(self.row("undo", "spinner/b000"), ("undo", False))
        self.assertFalse(any(self.sb.loaded_ui.peek(name).isVisible() for name in self.loaded()))

    def test_a_button_whose_icon_is_set_once_its_ui_is_up_is_listed(self):
        self.editor.show_ui("tardy")
        app.processEvents()
        self.assertEqual(self.shown(), ["b000"])
        self.assertEqual(self.editor.footer.getDefaultStatusText(), self.editor.HINT)

    def test_a_ui_whose_icon_is_set_outside_its_slots_is_listed_once_loaded(self):
        self.editor.chk_hide_empty.setChecked(False)
        self.editor.show_ui("outside")
        self.assertEqual(self.shown(), ["b000"])
        self.editor.chk_hide_empty.setChecked(True)
        self.assertEqual(self.targets(), ["Application", "footed", "outside", "spinner", "tardy"])
        self.assertEqual(self.editor.ui_name, "outside")

    def test_a_ui_with_none_says_so(self):
        self.editor.chk_hide_empty.setChecked(False)
        self.editor.show_ui("plainer")
        self.assertEqual(self.shown(), [])
        self.assertIn("no icon button", self.editor.footer.getDefaultStatusText())
        self.editor.chk_hide_empty.setChecked(True)  # gone from the list: back to the first
        self.assertIsNone(self.editor.ui_name)
        self.assertEqual(self.shown(), IconManager.names())

    def test_a_name_not_listed_is_not_shown(self):
        self.assertFalse(self.editor.show_ui("plainer"))
        self.assertIsNone(self.editor.ui_name)

    def test_a_ui_of_another_application_s_is_listed_while_its_button_is_changed(self):
        IconManager.icon_map.set("save", "check", button="elsewhere/b007")
        self.editor.refresh()
        self.assertEqual(self.targets(), ["Application", "elsewhere", "footed", "spinner", "tardy"])
        self.editor.show_ui("elsewhere")
        self.assertEqual(self.shown(), ["b007"])
        self.assertEqual(self.row("save", "elsewhere/b007"), ("check", True))

    def test_a_panel_opened_since_is_listed_when_the_window_is_back_in_front(self):
        self.editor.show_ui("spinner")
        self.editor.select("undo", "spinner/b000")
        self.panel_button("newcomer/b000", "save", text="Save")
        app.sendEvent(self.editor, QtCore.QEvent(QtCore.QEvent.WindowActivate))
        self.assertEqual(self.targets(), ["Application", "footed", "newcomer", "spinner", "tardy"])
        self.assertEqual(self.editor.selected(), ("undo", "spinner/b000"))

    def test_showing_the_window_keeps_the_ui_and_the_selection(self):
        self.editor.show_ui("spinner")
        self.editor.select("undo", "spinner/b000")
        self.editor.show()
        self.assertEqual(self.editor.ui_name, "spinner")
        self.assertEqual(self.editor.selected(), ("undo", "spinner/b000"))


class TestAUiSButtons(_EditorCase):
    KEY = "toolbox/b000"

    def setUp(self):
        super().setUp()
        self.button = self.panel_button(self.KEY, "undo", tooltip="Go back a page.\nShift: ten pages.")
        self.editor.refresh()
        self.editor.show_ui("toolbox")

    def test_a_button_is_listed_by_what_it_says(self):
        self.panel_button("toolbox/b001", "save", text="&Save && Close", tooltip="Not read.")
        self.panel_button("toolbox/b002", "redo", text="<b>Redo</b> it")
        self.panel_button("toolbox/b003", "link")
        self.panel_button("toolbox_two/b003", "link", text="Another UI's")
        self.editor.populate()
        self.assertEqual(self.shown(), ["b003", "Go back a page", "Redo it", "Save & Close"])

    def test_a_drawing_clicked_is_that_button_s_alone(self):
        other = self.panel_button("toolbox/b001", "undo")
        self.editor.populate()
        self.assertEqual(self.row("undo", self.KEY), ("undo", False))
        self.assertTrue(self.editor.select("undo", self.KEY))
        self.pick("check")
        self.assertEqual(
            IconManager.icon_map.export(), {"application": {}, "buttons": {self.KEY: {"undo": "check"}}}
        )
        self.assertEqual(self.row("undo", self.KEY), ("check", True))
        self.assertEqual(self.editor.selected(), ("undo", self.KEY))
        self.assertEqual(IconManager.registered_info(self.button)["drawing"], "check")
        self.assertEqual(IconManager.registered_info(other)["drawing"], "undo")

    def test_the_application_s_choice_shows_but_is_not_reset_here(self):
        IconManager.icon_map.set("undo", "check")
        self.editor.populate()
        self.assertEqual(self.row("undo", self.KEY), ("check", False))

    def test_the_reset_cell_takes_back_the_button_s_own(self):
        IconManager.icon_map.set("undo", "more")
        IconManager.icon_map.set("undo", "check", button=self.KEY)
        self.editor.populate()
        self.editor.table.actions._on_click(self.editor.row_of("undo", self.KEY), self.editor.COL_RESET)
        self.assertEqual(IconManager.icon_map.export(), {"application": {"undo": "more"}, "buttons": {}})
        self.assertEqual(self.row("undo", self.KEY), ("more", False))

    def test_reset_list_is_the_ui_s_shown_alone(self):
        IconManager.icon_map.set("undo", "more")
        IconManager.icon_map.set("undo", "check", button=self.KEY)
        IconManager.icon_map.set("undo", "check", button="spinner/b000")
        self.editor.populate()
        self.editor.reset_list()
        self.assertEqual(
            IconManager.icon_map.export(),
            {"application": {"undo": "more"}, "buttons": {"spinner/b000": {"undo": "check"}}},
        )
        self.editor.show_ui(None)
        self.editor.reset_list()
        self.assertEqual(
            IconManager.icon_map.export(), {"application": {}, "buttons": {"spinner/b000": {"undo": "check"}}}
        )

    def test_the_footer_s_reset_speaks_the_shared_click_and_keeps_its_icon(self):
        """It is a ``ResetGesture``: the tooltip every reset control has, no
        Shift row (a list's changes have no default to save), and no words
        written over its icon."""
        from uitk.managers.reset_gesture import ResetGesture

        IconManager.icon_map.set("undo", "check", button=self.KEY)
        self.editor.populate()
        button = self.editor.footer.findChild(QtWidgets.QPushButton, "btn_reset")
        self.assertIsNotNone(button.findChild(ResetGesture))
        self.assertIn("Reset to the defaults", button.toolTip())
        self.assertNotIn("Shift", button.toolTip())
        button.click()
        self.assertEqual(IconManager.icon_map.export(), {"application": {}, "buttons": {}})
        self.assertEqual(button.text(), "")


class TestItOpensFromTheStyleEditor(_EditorCase):
    def test_the_style_editor_s_menu_opens_it(self):
        style = self.track_widget(self.sb.editors.get("style_editor"))
        button = style.header.menu.btn_icon_editor
        self.assertFalse(self.editor.isVisible())
        button.click()
        self.assertTrue(self.editor.isVisible())
        self.assertIs(self.sb.editors.icons, self.editor)


if __name__ == "__main__":
    unittest.main()
