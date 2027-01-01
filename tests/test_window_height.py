# !/usr/bin/python
# coding=utf-8
"""How a window follows the height of what it is holding."""

import unittest
import unittest.mock

from qtpy import QtWidgets

from conftest import QtBaseTestCase, setup_qt_application

setup_qt_application()


class _RecordingLayout(QtWidgets.QVBoxLayout):
    """Names itself in a shared log every time it is activated."""

    def __init__(self, name, log):
        super().__init__()
        self._name = name
        self._log = log

    def activate(self):
        self._log.append(self._name)
        return super().activate()


class WindowHeightTestCase(QtBaseTestCase):
    def _window(self, rows=5, row_height=40, plain=False, growable=False):
        """A window whose content needs *rows* x *row_height* pixels.

        *plain* builds a bare ``QWidget`` host -- what a tool gets when its
        fields live in a popup menu or a dialog rather than a ``MainWindow``.

        *growable* adds a child that can use extra height. Without one the
        content maximum equals the content minimum, so every path here snaps
        to the content and extra height is dead space by definition -- which
        is correct, and is not the case a preserved delta is about.
        """
        host = QtWidgets.QWidget() if plain else QtWidgets.QMainWindow()
        central = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(central)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        for index in range(rows):
            row = QtWidgets.QLabel(f"row{index}", central)
            row.setFixedHeight(row_height)
            box.addWidget(row)
        if growable:
            filler = QtWidgets.QTextEdit(central)
            filler.setSizePolicy(
                QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Expanding
            )
            box.addWidget(filler)
        if plain:
            outer = QtWidgets.QVBoxLayout(host)
            outer.setContentsMargins(0, 0, 0, 0)
            outer.addWidget(central)
        else:
            host.setCentralWidget(central)
        self.track_widget(host)
        host.show()
        QtWidgets.QApplication.processEvents()
        return host, central


class TestAdjustBy(WindowHeightTestCase):
    """The shape that PRESERVES height the user added by hand."""

    def test_a_delta_moves_the_height_and_leaves_the_width(self):
        from uitk import WindowHeight

        win, _central = self._window(growable=True)
        win.resize(300, 400)
        QtWidgets.QApplication.processEvents()

        WindowHeight.adjust_by(win, -60, baseline=400)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.width(), 300)
        self.assertEqual(win.height(), 340)

    def test_zero_is_a_no_op(self):
        from uitk import WindowHeight

        win, _central = self._window()
        win.resize(300, 400)
        QtWidgets.QApplication.processEvents()

        WindowHeight.adjust_by(win, 0)

        self.assertEqual(win.height(), 400)

    def test_the_baseline_wins_over_the_current_height(self):
        """Qt may have auto-grown the window to meet its new layout minimum
        before the call lands, and that growth IS the caller's delta."""
        from uitk import WindowHeight

        win, _central = self._window(growable=True)
        win.resize(300, 500)
        QtWidgets.QApplication.processEvents()

        WindowHeight.adjust_by(win, 40, baseline=300)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.height(), 340, "measured from the baseline, not 500")

    def test_a_shrink_stops_at_the_content_floor(self):
        from uitk import WindowHeight
        from uitk.widgets.mixins.size_grip import SizeGripMixin

        win, central = self._window()
        floor = SizeGripMixin.content_min_height(win)

        WindowHeight.adjust_by(win, -10_000, baseline=win.height())
        QtWidgets.QApplication.processEvents()

        self.assertGreaterEqual(win.height(), floor)
        self.assertGreaterEqual(win.height(), central.minimumSizeHint().height())

    def test_a_shrink_by_the_whole_height_is_still_a_shrink(self):
        """A delta that sums to zero is a height like any other, never the
        mark :meth:`restore` reads as "no height yet"."""
        from uitk import WindowHeight
        from uitk.widgets.mixins.size_grip import SizeGripMixin

        win, _central = self._window(growable=True)
        win.resize(300, 400)
        QtWidgets.QApplication.processEvents()
        floor = SizeGripMixin.content_min_height(win)

        WindowHeight.adjust_by(win, -400, baseline=400)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.height(), floor)


class TestFitToContent(WindowHeightTestCase):
    """The shape that SNAPS, for a change no one measured in pixels."""

    def test_it_trims_a_window_taller_than_its_content(self):
        from uitk import WindowHeight

        win, central = self._window(rows=3)
        win.resize(300, 600)
        QtWidgets.QApplication.processEvents()

        WindowHeight.fit_to_content(win)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.width(), 300)
        self.assertLess(win.height(), 600)
        self.assertGreaterEqual(win.height(), central.minimumSizeHint().height())

    def test_a_window_whose_layout_states_no_height_is_left_alone(self):
        """A marking-menu submenu positions its content absolutely in a
        layout-less central: fitting it to a hint of zero collapsed it to a
        sliver with the real content rendered detached."""
        from uitk import WindowHeight

        win = self.track_widget(QtWidgets.QMainWindow())
        central = QtWidgets.QWidget()
        win.setCentralWidget(central)
        win.resize(300, 220)
        win.show()
        QtWidgets.QApplication.processEvents()
        before = win.height()

        WindowHeight.fit_to_content(win)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.height(), before)


class TestFitToTable(WindowHeightTestCase):
    """The snap of a window whose growable child is a table: the table's rows
    are the height it wants, which no layout hint states."""

    def _window_of(self, rows):
        win = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(win)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QtWidgets.QLabel("Title"))
        table = QtWidgets.QTableWidget(rows, 2)
        layout.addWidget(table, 1)
        win.resize(300, 500)
        win.show()
        QtWidgets.QApplication.processEvents()
        return win, table

    def test_the_window_is_as_tall_as_its_rows_and_what_surrounds_them(self):
        from uitk import WindowHeight

        win, table = self._window_of(rows=3)
        around = win.height() - table.height()

        WindowHeight.fit_to_table(win)

        rows = sum(table.rowHeight(r) for r in range(3))
        border = 2
        self.assertEqual(win.width(), 300)
        self.assertEqual(
            win.height(), table.horizontalHeader().height() + border + rows + around
        )

    def test_a_long_table_stops_at_85_percent_of_the_screen(self):
        from uitk import WindowHeight

        win, _table = self._window_of(rows=400)

        WindowHeight.fit_to_table(win)

        available = win.screen().availableGeometry().height()
        self.assertEqual(win.height(), int(available * 0.85))

    def test_with_no_rows_the_window_takes_its_own_size(self):
        from uitk import WindowHeight

        win, _table = self._window_of(rows=0)

        WindowHeight.fit_to_table(win)

        self.assertEqual(win.size(), win.sizeHint())


class TestRestore(WindowHeightTestCase):
    """The shape that RETURNS, for content that takes turns in one window:
    each turn has a height of its own."""

    def test_content_that_can_use_it_returns_to_its_height(self):
        """A page with a table comes back as tall as it was left."""
        from uitk import WindowHeight

        win, _central = self._window(rows=3, growable=True)
        width = win.width()

        WindowHeight.restore(win, 600)
        QtWidgets.QApplication.processEvents()

        self.assertEqual((win.width(), win.height()), (width, 600))

    def test_fixed_rows_never_take_a_height_they_cannot_use(self):
        """Every visible child fixed: a height from another page would open
        gaps between the rows. They stand at their own."""
        from uitk import WindowHeight

        win, central = self._window(rows=3)
        win.resize(300, 600)
        QtWidgets.QApplication.processEvents()

        WindowHeight.restore(win, 600)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.width(), 300)
        self.assertEqual(win.height(), central.minimumSizeHint().height())

    def test_content_with_no_height_yet_keeps_the_height_it_can_use(self):
        """A table shown for the first time takes the room the window has: a
        window that shrank to the table's bare size hint was then dragged
        back out by hand."""
        from uitk import WindowHeight

        win, _central = self._window(rows=3, growable=True)
        win.resize(300, 900)
        QtWidgets.QApplication.processEvents()

        WindowHeight.restore(win)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.height(), 900)

    def test_content_with_no_height_yet_is_never_shorter_than_it_asks_for(self):
        from uitk import WindowHeight

        win, _central = self._window(rows=3, growable=True)
        hint = win.sizeHint().height()
        win.setMinimumHeight(0)
        win.resize(300, 10)
        QtWidgets.QApplication.processEvents()
        self.assertLess(win.height(), hint)

        WindowHeight.restore(win)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.height(), win.sizeHint().height())

    def test_fixed_rows_with_no_height_yet_stand_at_their_own(self):
        """Nothing showing can use the window's height, so it is dropped."""
        from uitk import WindowHeight

        win, central = self._window(rows=3)
        win.resize(300, 900)
        QtWidgets.QApplication.processEvents()

        WindowHeight.restore(win)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(win.height(), central.minimumSizeHint().height())

    def test_a_height_below_what_the_content_needs_grows_to_it(self):
        from uitk import WindowHeight

        win, central = self._window(rows=2, growable=True)
        for index in range(6):
            row = QtWidgets.QLabel(f"more{index}", central)
            row.setFixedHeight(40)
            central.layout().addWidget(row)

        WindowHeight.restore(win, 100)
        QtWidgets.QApplication.processEvents()

        self.assertGreaterEqual(win.height(), 8 * 40)


class TestActivateLayouts(WindowHeightTestCase):
    """Leaves-up, for EVERY host -- not only for a ``MainWindow``.

    The rule used to live on ``MainWindow`` with a hand-kept copy in
    ``CollapsableGroup`` for other hosts, and the copy activated the window's
    own layout first and then walked children parent-first: the order the
    original's comment says hands back the PREVIOUS content's height.
    """

    def _nested(self, depth=4):
        log = []
        host = self.track_widget(QtWidgets.QWidget())
        host.setLayout(_RecordingLayout("level0", log))
        parent = host
        for level in range(1, depth):
            nested = QtWidgets.QWidget(parent)
            nested.setLayout(_RecordingLayout(f"level{level}", log))
            parent.layout().addWidget(nested)
            parent = nested
        leaf = QtWidgets.QLabel("leaf", parent)
        leaf.setFixedHeight(20)
        parent.layout().addWidget(leaf)
        host.show()
        QtWidgets.QApplication.processEvents()
        return host, log

    def test_a_plain_host_activates_deeper_layouts_first(self):
        from uitk import WindowHeight

        host, log = self._nested()
        log.clear()

        WindowHeight.activate_layouts(host)

        seen = {}
        for index, name in enumerate(log):
            seen.setdefault(name, index)
        ordered = [name for name, _ in sorted(seen.items(), key=lambda kv: kv[1])]
        self.assertTrue(ordered, "no layout was activated at all")
        self.assertEqual(
            ordered,
            sorted(ordered, reverse=True),
            f"layouts activated parent-first: {ordered}",
        )

    def test_depth_counts_widgets_up_to_the_window(self):
        from uitk import WindowHeight

        host, _log = self._nested(depth=3)
        inner = host.findChild(QtWidgets.QWidget)
        self.assertEqual(WindowHeight._depth(host, host.layout()), 0)
        self.assertGreater(
            WindowHeight._depth(host, inner.layout()),
            WindowHeight._depth(host, host.layout()),
        )


class TestFitHost(WindowHeightTestCase):
    """Given a widget, fit whatever window it is in."""

    def test_a_host_that_states_its_own_fit_is_asked_in_its_own_terms(self):
        """A panel may fit differently; asking it by name keeps that."""
        from uitk import WindowHeight

        win, central = self._window()
        calls = []
        win.fit_height_to_content = lambda: calls.append(1)

        WindowHeight.fit_host(central.findChild(QtWidgets.QLabel))

        self.assertEqual(calls, [1])

    def test_anything_else_is_asked_to_adjust_its_size(self):
        """What a popup menu does, and the reason a tool needs no fit of its
        own: the same call works for a panel and for a menu."""
        from uitk import WindowHeight

        host, _central = self._window(rows=2, plain=True)
        host.resize(300, 500)
        QtWidgets.QApplication.processEvents()

        WindowHeight.fit_host(host.findChild(QtWidgets.QLabel))
        QtWidgets.QApplication.processEvents()

        self.assertLess(host.height(), 500)

    def test_no_widget_is_no_error(self):
        """A registry that gates nothing has nothing to resolve a window from."""
        from uitk import WindowHeight

        WindowHeight.fit_host(None)

    def test_a_height_returns_the_host_to_it_and_asks_for_no_fit(self):
        from uitk import WindowHeight

        win, central = self._window(rows=3, growable=True)
        calls = []
        win.fit_height_to_content = lambda: calls.append(1)

        WindowHeight.fit_host(central.findChild(QtWidgets.QLabel), height=600)
        QtWidgets.QApplication.processEvents()

        self.assertEqual(calls, [])
        self.assertEqual(win.height(), 600)


class TestFitHostLater(WindowHeightTestCase):
    """The deferred form, for a widget that has just shown or hidden its parts."""

    def _recording(self, shown=True):
        win, central = self._window()
        calls = []
        win.fit_height_to_content = lambda: calls.append(1)
        if not shown:
            win.hide()
        return central.findChild(QtWidgets.QLabel), calls

    @staticmethod
    def _turn():
        from qtpy import QtCore

        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(30, loop.quit)
        loop.exec_() if hasattr(loop, "exec_") else loop.exec()

    def test_it_fits_on_the_next_turn_not_now(self):
        """A container asked while it is still hiding children measures the
        layout it is leaving."""
        from uitk import WindowHeight

        row, calls = self._recording()
        WindowHeight.fit_host_later(row)
        self.assertEqual(calls, [], "not synchronously")
        self._turn()
        self.assertEqual(calls, [1])

    def test_calls_in_one_turn_fit_once(self):
        from uitk import WindowHeight

        row, calls = self._recording()
        for _ in range(3):
            WindowHeight.fit_host_later(row)
        self._turn()
        self.assertEqual(calls, [1])
        WindowHeight.fit_host_later(row)
        self._turn()
        self.assertEqual(calls, [1, 1], "the next turn may fit again")

    def test_a_height_alone_never_fits(self):
        from uitk import WindowHeight

        row, calls = self._recording()
        with unittest.mock.patch.object(WindowHeight, "restore") as restore:
            WindowHeight.fit_host_later(row, height=600)
            self._turn()
        self.assertEqual(calls, [])
        restore.assert_called_once_with(row.window(), 600)

    def test_a_fit_and_a_height_in_one_turn_fit(self):
        """Whoever asked for a fit needs the window at its content's height;
        a height to return to asked for less."""
        from uitk import WindowHeight

        for first in (600, None):
            row, calls = self._recording()
            WindowHeight.fit_host_later(row, height=first)
            WindowHeight.fit_host_later(row, height=None if first else 600)
            self._turn()
            self.assertEqual(calls, [1], f"height first: {first}")

    def test_the_last_height_asked_in_one_turn_is_the_one_returned_to(self):
        from uitk import WindowHeight

        row, _calls = self._recording()
        with unittest.mock.patch.object(WindowHeight, "restore") as restore:
            WindowHeight.fit_host_later(row, height=400)
            WindowHeight.fit_host_later(row, height=WindowHeight.NATURAL)
            self._turn()
        restore.assert_called_once_with(row.window(), WindowHeight.NATURAL)

    def test_a_window_not_on_screen_is_left_to_its_show(self):
        """A fit queued during a build lands after the show and overrides the
        size that show restored."""
        from uitk import WindowHeight

        row, calls = self._recording(shown=False)
        WindowHeight.fit_host_later(row)
        self._turn()
        self.assertEqual(calls, [])

    def test_no_widget_is_no_error(self):
        from uitk import WindowHeight

        WindowHeight.fit_host_later(None)

    def _main_window(self):
        """A uitk ``MainWindow`` -- it fits itself on its FIRST show only."""
        from uitk.switchboard import Switchboard
        from uitk.widgets.mainWindow import MainWindow

        central = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(central).addWidget(QtWidgets.QLabel("row", central))
        win = MainWindow(
            "fit_on_show_probe",
            Switchboard(log_level="WARNING"),
            central_widget=central,
            log_level="WARNING",
        )
        self.track_widget(win)
        calls = []
        win.fit_height_to_content = lambda: calls.append(1)
        return win, central.findChild(QtWidgets.QLabel), calls

    def test_a_window_hidden_since_a_show_fits_when_shown_again(self):
        """Content changed while a once-shown window was hidden (a mode switched
        from elsewhere) came back at the height of what it had left: the
        window fits itself on its first show only.
        Fixed: 2026-10-04
        """
        from uitk import WindowHeight

        win, row, calls = self._main_window()
        win.show()
        self._turn()
        win.hide()
        before = len(calls)
        for _ in range(2):
            WindowHeight.fit_host_later(row)
        self._turn()
        self.assertEqual(len(calls), before, "not while hidden")
        win.show()
        self._turn()
        self.assertEqual(len(calls), before + 1, "on the show it comes back with")
        win.hide()
        win.show()
        self._turn()
        self.assertEqual(len(calls), before + 1, "once")

    def test_a_height_asked_while_hidden_is_returned_to_on_the_next_show(self):
        from uitk import WindowHeight

        win, row, calls = self._main_window()
        win.show()
        self._turn()
        win.hide()
        before = len(calls)
        with unittest.mock.patch.object(WindowHeight, "restore") as restore:
            WindowHeight.fit_host_later(row, height=600)
            win.show()
            self._turn()
        restore.assert_called_once_with(win, 600)
        self.assertEqual(len(calls), before, "returned to, not fitted")

    def test_a_change_waiting_for_the_next_show_is_pending(self):
        """A hidden window has not moved yet: the height it has is the one it
        is about to leave, as while a fit is queued."""
        from uitk import WindowHeight

        win, row, _calls = self._main_window()
        win.show()
        self._turn()
        self.assertFalse(WindowHeight.is_pending(row))
        win.hide()

        WindowHeight.fit_host_later(row, height=600)

        self.assertTrue(WindowHeight.is_pending(row))
        win.show()
        self._turn()
        self.assertFalse(WindowHeight.is_pending(row))

    def test_a_window_never_shown_is_left_to_its_first_show(self):
        """Its first show sizes it (fitting or restoring); a fit queued during
        the build would land after that show and override the restore."""
        from uitk import WindowHeight

        win, row, calls = self._main_window()
        WindowHeight.fit_host_later(row)
        win.show()
        shown = len(calls)
        self._turn()
        self.assertEqual(len(calls), shown)


if __name__ == "__main__":
    unittest.main()
