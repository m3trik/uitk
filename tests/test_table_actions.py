# !/usr/bin/python
# coding=utf-8
"""Tests for ``TableWidget`` action columns (``table_actions.TableActions``)."""

import unittest

from qtpy import QtCore, QtWidgets
from qtpy.QtTest import QTest
from conftest import QtBaseTestCase, setup_qt_application

from uitk.widgets.tableWidget import TableWidget
from uitk.widgets.delegates.centered_icon import ACTION_NONINTERACTIVE_ROLE

app = setup_qt_application()


class TestAddBeforeColumnsExist(unittest.TestCase):
    """``actions.add`` on a not-yet-populated table must be safe.

    Panels register their action columns at ``*_init`` time, often before
    ``setColumnCount`` / ``TableWidget.add`` has created the columns. Qt 6.5's
    ``QHeaderView.setSectionResizeMode`` on a nonexistent section is a native
    access violation (hard-crashed Maya 2025 at Reference Manager launch), so
    ``_apply_sizing`` must skip out-of-range columns and rely on ``_reapply``
    once the columns exist.
    """

    def setUp(self):
        self.table = TableWidget()

    def tearDown(self):
        self.table.deleteLater()

    def test_add_on_zero_column_table_does_not_touch_the_header(self):
        self.assertEqual(self.table.columnCount(), 0)
        # Would access-violate on Qt 6.5 without the out-of-range guard.
        self.table.actions.add(1, states={"on": {"icon": "link"}})
        self.assertIn(1, self.table.actions._columns)

    def test_reapply_sizes_the_column_once_it_exists(self):
        self.table.actions.add(1, states={"on": {"icon": "link"}})
        self.table.setColumnCount(3)
        self.table.actions._reapply()
        header = self.table.horizontalHeader()
        self.assertEqual(
            header.sectionResizeMode(1), QtWidgets.QHeaderView.ResizeMode.Fixed
        )

    def test_sizing_applies_immediately_when_columns_already_exist(self):
        self.table.setColumnCount(3)
        self.table.actions.add(2, states={"on": {"icon": "link"}})
        header = self.table.horizontalHeader()
        self.assertEqual(
            header.sectionResizeMode(2), QtWidgets.QHeaderView.ResizeMode.Fixed
        )


class TestNonInteractiveStateSuppressesHover(unittest.TestCase):
    """A state without an ``action`` callback must flag its cell non-interactive.

    Regression: the display-mode column's ``"unavailable"`` state (no action)
    still showed a mouse-hover brighten, reading as clickable even though the
    override isn't applicable to that row. ``set`` now marks such cells via
    ``ACTION_NONINTERACTIVE_ROLE`` so the icon delegate suppresses the hover cue.
    """

    def setUp(self):
        self.table = TableWidget()
        self.table.setColumnCount(2)
        self.table.setRowCount(1)
        self.table.actions.add(
            1,
            states={
                "active": {"icon": "grid", "action": lambda r, c: None},
                "unavailable": {"icon": "grid"},  # no action -> inert
            },
        )

    def tearDown(self):
        self.table.deleteLater()

    def test_actionless_state_flags_cell_noninteractive(self):
        self.table.actions.set(0, 1, "unavailable")
        item = self.table.item(0, 1)
        self.assertTrue(item.data(ACTION_NONINTERACTIVE_ROLE))

    def test_clear_takes_a_state_down(self):
        """A flag that no longer applies: no icon, no tooltip, an inert click.
        Added: 2026-10-22"""
        clicked = []
        self.table.actions.add(
            1, states={"active": {"icon": "grid", "tooltip": "tip",
                                  "action": lambda r, c: clicked.append(r)}},
        )
        self.table.actions.set(0, 1, "active")
        self.table.actions.clear(0, 1)
        item = self.table.item(0, 1)
        self.assertIsNone(self.table.actions.get(0, 1))
        self.assertTrue(item.icon().isNull())
        self.assertEqual(item.toolTip(), "")
        self.assertTrue(item.data(ACTION_NONINTERACTIVE_ROLE))
        self.table.actions._on_click(0, 1)
        self.assertEqual(clicked, [])

    def test_clear_resets_style_and_an_unflagged_cell(self):
        """A cleared cell keeps none of its state's colors, and a cell that
        never held a state is made inert too, so a blank cell never reads as
        clickable beside a cleared one. Added: 2026-10-24"""
        self.table.actions.add(
            1, states={"warn": {"icon": "grid", "background": "#330000",
                                "foreground": "#ff0000",
                                "action": lambda r, c: None}},
        )
        self.table.actions.set(0, 1, "warn")
        self.table.actions.clear(0, 1)
        item = self.table.item(0, 1)
        self.assertIsNone(item.data(QtCore.Qt.BackgroundRole))
        self.assertIsNone(item.data(QtCore.Qt.ForegroundRole))
        self.table.setRowCount(2)
        self.table.setItem(1, 1, QtWidgets.QTableWidgetItem())
        self.table.actions.clear(1, 1)
        self.assertTrue(self.table.item(1, 1).data(ACTION_NONINTERACTIVE_ROLE))

    def test_action_state_clears_the_flag(self):
        # Reusing a cell that was previously inert must restore interactivity.
        self.table.actions.set(0, 1, "unavailable")
        self.table.actions.set(0, 1, "active")
        item = self.table.item(0, 1)
        self.assertFalse(item.data(ACTION_NONINTERACTIVE_ROLE))


class TestAStateStaysWithItsRow(QtBaseTestCase):
    """A state was kept by row number, so after a sort a row showing one state
    ran another's action (measured: the cell drawn ``off`` answered ``on``)."""

    def setUp(self):
        super().setUp()
        self.hits = []
        self.table = self.track_widget(TableWidget())
        self.table.add([["a", ""], ["b", ""]], headers=["name", "flag"])
        self.table.actions.add(
            1,
            states={
                name: {
                    "icon": icon,
                    "tooltip": name,
                    "action": lambda row, col, n=name: self.hits.append(n),
                }
                for name, icon in (("on", "lock"), ("off", "lock_open"))
            },
        )
        self.table.actions.set(0, 1, "on")
        self.table.actions.set(1, 1, "off")

    def _rows(self):
        rows = range(self.table.rowCount())
        return {self.table.item(r, 0).text(): self.table.actions.get(r, 1) for r in rows}

    def test_a_sort_moves_the_state_with_its_row(self):
        self.table.sortItems(0, QtCore.Qt.DescendingOrder)
        self.assertEqual(self.table.item(0, 0).text(), "b")
        self.assertEqual(self._rows(), {"a": "on", "b": "off"})
        self.table.actions._on_click(0, 1)
        self.assertEqual(self.hits, [self.table.item(0, 1).toolTip()])

    def test_a_row_inserted_above_takes_no_state(self):
        self.table.insertRow(0)
        self.assertIsNone(self.table.actions.get(0, 1))
        self.assertEqual(self.table.actions.get(1, 1), "on")

    def test_drawing_the_icons_again_changes_nothing_else(self):
        self.table.item(0, 1).setToolTip("the panel's own words")
        edits = []
        self.table.cellChanged.connect(lambda *cell: edits.append(cell))
        self.table.refresh_item_icons()
        self.assertEqual(self.table.item(0, 1).toolTip(), "the panel's own words")
        self.assertEqual(edits, [])
        self.assertEqual(self._rows(), {"a": "on", "b": "off"})


class TestActionColumnPressAndDrag(QtBaseTestCase):
    """A press or drag on an action column reaches the action, modifiers and all.

    Panels read the modifier per row from ``QApplication.keyboardModifiers()``
    inside the action (the Channels Lock / Key columns: a press sets, Alt+press
    clears, Ctrl+press on Key breaks a connection), and a drag applies the same
    to every row it crosses -- so no modifier may swallow the gesture, and a
    drag quicker than Qt's move sampling must still cover the rows in between.
    """

    ROWS = 4

    def setUp(self):
        super().setUp()
        self.hits = []
        table = self.track_widget(TableWidget())
        table.setColumnCount(2)
        table.setRowCount(self.ROWS)
        table.actions.add(1, states=self._states())
        for row in range(self.ROWS):
            table.setItem(row, 0, QtWidgets.QTableWidgetItem(f"row{row}"))
            table.actions.set(row, 1, "on")
        table.resize(300, 260)
        table.show()
        app.processEvents()
        self.table = table

    def _states(self):
        return {
            "on": {"icon": "lock", "action": self._record},
            "off": {"icon": "lock_open"},  # no action -> inert
        }

    def _record(self, row, _col):
        alt = QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.AltModifier
        self.hits.append((row, bool(alt)))

    def _center(self, row):
        return self.table.visualRect(self.table.model().index(row, 1)).center()

    def _drag(self, rows, modifier):
        viewport = self.table.viewport()
        QTest.mousePress(
            viewport, QtCore.Qt.LeftButton, modifier, self._center(rows[0])
        )
        for row in rows[1:]:
            QTest.mouseMove(viewport, self._center(row))
        QTest.mouseRelease(
            viewport, QtCore.Qt.LeftButton, modifier, self._center(rows[-1])
        )
        app.processEvents()

    def _fast_drag(self, first, last, modifier=QtCore.Qt.NoModifier):
        """Press on *first*, one move to *last*, release -- the rows between
        get no mouse-move of their own, as in any drag quicker than Qt's
        move sampling."""
        self._drag([first, last], modifier)

    def test_alt_click_fires_the_action_with_alt_held(self):
        QTest.mouseClick(
            self.table.viewport(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.AltModifier,
            self._center(1),
        )
        app.processEvents()
        self.assertEqual(self.hits, [(1, True)])

    def test_alt_drag_fires_every_crossed_row_with_alt_held(self):
        self._drag([0, 1, 2], QtCore.Qt.AltModifier)
        self.assertEqual(self.hits, [(0, True), (1, True), (2, True)])

    def test_plain_drag_fires_every_crossed_row(self):
        self._drag([0, 1, 2], QtCore.Qt.NoModifier)
        self.assertEqual(self.hits, [(0, False), (1, False), (2, False)])

    def test_ctrl_drag_fires_every_crossed_row(self):
        """Ctrl is a per-row modifier on an action column (the Channels Key
        column breaks a connection on Ctrl), so a Ctrl-drag must reach every
        row -- an action column has no selection for Ctrl to extend."""
        self._drag([0, 1, 2], QtCore.Qt.ControlModifier)
        self.assertEqual([row for row, _alt in self.hits], [0, 1, 2])

    def test_a_fast_drag_fires_the_rows_it_skipped_over(self):
        """Mouse moves are sampled: a quick drag lands events on a few rows
        only, leaving the ones in between untouched (reliably just the first
        and the last)."""
        self._fast_drag(0, 3)
        self.assertEqual([row for row, _alt in self.hits], [0, 1, 2, 3])

    def test_a_fast_drag_upwards_fires_them_in_crossing_order(self):
        self._fast_drag(3, 0)
        self.assertEqual([row for row, _alt in self.hits], [3, 2, 1, 0])

    def test_a_fast_drag_leaves_out_hidden_rows(self):
        self.table.setRowHidden(2, True)
        app.processEvents()
        self._fast_drag(0, 3)
        self.assertEqual([row for row, _alt in self.hits], [0, 1, 3])

    def test_a_row_crossed_twice_fires_once(self):
        """A drag back to where it started also emits ``clicked`` -- that row
        must not fire a second time on top of the drag dispatch."""
        self._drag([0, 2, 0], QtCore.Qt.NoModifier)
        self.assertEqual([row for row, _alt in self.hits], [0, 1, 2])

    def _drag_out_to(self, first, point):
        """Drag off row *first* and out to *point*, past the table's rows."""
        viewport = self.table.viewport()
        QTest.mousePress(
            viewport, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, self._center(first)
        )
        QTest.mouseMove(viewport, point)
        QTest.mouseRelease(viewport, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, point)
        app.processEvents()

    def test_a_drag_into_the_empty_space_below_covers_the_last_rows(self):
        """Dragging out past the end is how one covers the final rows."""
        last = self.table.visualRect(self.table.model().index(self.ROWS - 1, 1))
        self._drag_out_to(0, QtCore.QPoint(last.center().x(), last.bottom() + 25))
        self.assertEqual([row for row, _alt in self.hits], [0, 1, 2, 3])

    def test_a_drag_above_the_first_row_covers_the_top_rows(self):
        self._drag_out_to(3, QtCore.QPoint(self._center(3).x(), -25))
        self.assertEqual([row for row, _alt in self.hits], [3, 2, 1, 0])

    def _add_drag_action(self):
        batches = []
        self.table.actions.add(
            1,
            states=self._states(),
            drag_action=lambda rows, col: batches.append(rows),
        )
        return batches

    def test_a_drag_action_gets_every_crossed_row_in_one_call(self):
        batches = self._add_drag_action()
        self._drag([0, 1, 2], QtCore.Qt.AltModifier)
        self.assertEqual(batches, [[0, 1, 2]])
        self.assertEqual(self.hits, [], "the per-row actions must not fire too")

    def test_a_drag_action_leaves_out_rows_without_an_action(self):
        batches = self._add_drag_action()
        self.table.actions.set(1, 1, "off")
        self._drag([0, 1, 2], QtCore.Qt.NoModifier)
        self.assertEqual(batches, [[0, 2]])

    def test_a_click_still_fires_the_state_action(self):
        batches = self._add_drag_action()
        QTest.mouseClick(
            self.table.viewport(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
            self._center(2),
        )
        app.processEvents()
        self.assertEqual((self.hits, batches), ([(2, False)], []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
