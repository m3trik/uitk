# !/usr/bin/python
# coding=utf-8
"""Deterministic reproduction of the Blender "leaf click is dead" report.

Symptom (live, Blender only): clicking a leaf button in the marking menu or a
submenu — e.g. ``normals`` ▸ *Average* / *Set To Face* — intermittently does
nothing; the slot is never called and the user has to click again (up to four
times). Reproduced + diagnosed live in
``tentacle/tests/blender/normals_multiclick_check.py`` (real Blender, the real
buttons): with the grab held by the MENU, the named leaves fired **0/3**; with
the fix, **3/3**.

The precondition the simpler harnesses miss: the MarkingMenu is **holding the
mouse grab**. That happens whenever ``normals`` is reached through a *chord*
(hold the key + a mouse button → main/edit → Normals), which grabs the mouse via
``_transfer_mouse_control``. With the grab on the menu, a leaf's left **press**
is delivered to ``MarkingMenu`` instead of the button, and ``_sync_menu_to_state``
re-resolves ``buttons=LeftButton`` (key held) as the ``Key_F12|LeftButton``
**chord** — navigating the whole menu to ``cameras`` before the leaf can fire.
The click is "dead". (Live, the activation poller's 0.02s ``MouseTracking.track()``
periodically migrates the grab to the button under the cursor, which lets a click
through — so whether a given click works is a *race*, hence "up to four clicks".)

This is host-independent logic in the shared ``MarkingMenu`` (uitk), so the
*grab-held* state reproduces deterministically here with the same
``DriveableMarkingMenu`` harness the input-sequence tests use (the press is sent
straight to the menu, modeling the grab routing) — no flaky real Blender needed.
``test_genuine_chord_still_navigates`` is the control: the same press, but with
nothing clickable under the cursor, is a real chord and *must* still navigate (so
the fix must not break chords).
"""
import unittest
from unittest import mock

from qtpy import QtCore, QtGui, QtWidgets

from conftest import QtBaseTestCase
from test_marking_menu_integration import (
    DriveableMarkingMenu,
    StubUi,
    DEFAULT_BINDINGS,
)
from uitk.widgets.expandableList import ExpandableList


class MarkingMenuLeafClickWhileGrabHeld(QtBaseTestCase):
    """A leaf click while the MENU holds the mouse grab (a chord reach) must execute
    the leaf, not re-resolve the press as the ``F12|LeftButton`` chord and navigate
    away."""

    def setUp(self):
        super().setUp()
        self._drain_qt_events()

        self.parent = QtWidgets.QWidget()
        self.parent.resize(400, 400)
        self.parent.show()
        self.track_widget(self.parent)

        self.mm = DriveableMarkingMenu(self.parent, dict(DEFAULT_BINDINGS))
        # tentacle's launcher (Tcl.build) constructs with suppress_default_on_reentry=True.
        self.mm._suppress_default_on_reentry = True
        QtWidgets.QWidget.show(self.mm)
        self.track_widget(self.mm)

        # A submenu the user has navigated into (e.g. normals#submenu), tagged so
        # the menu's startmenu/submenu gates treat it as a live menu surface.
        self.submenu = StubUi("normals#submenu", parent=self.mm)
        self.submenu._tags = {"submenu"}
        self.submenu.tags = ["submenu"]
        self.mm.sb.register_ui(self.submenu)
        self.track_widget(self.submenu)

        # A real leaf button on that submenu, wired the way Switchboard wires a
        # slot button (``ui`` + ``base_name``), with a recorder on its slot.
        self.leaf = QtWidgets.QPushButton("Average Normals", self.submenu)
        self.leaf.setObjectName("tb004")
        self.leaf.ui = self.submenu
        self.leaf.base_name = lambda: "tb"
        self.fired = []
        self.leaf.clicked.connect(lambda *a: self.fired.append("tb004"))
        self.track_widget(self.leaf)

        # Put the user inside the submenu with the activation key held and the MENU
        # holding the grab — the live state after reaching normals through a chord
        # (_transfer_mouse_control grabbed the mouse). Sending the press straight to
        # self.mm below models the grab routing the leaf press to the menu.
        self.mm._activation_key_held = True
        self.mm._non_default_shown = True
        self.mm.sb.current_ui = self.submenu
        self.mm._current_widget = self.submenu
        try:
            self.mm.grabMouse()  # may no-op under offscreen QPA; the routing below models it
        except Exception:
            pass

    def _press(self, button, buttons_after):
        ev = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            button,
            buttons_after,
            QtCore.Qt.NoModifier,
        )
        QtWidgets.QApplication.sendEvent(self.mm, ev)
        QtWidgets.QApplication.processEvents()

    def _release(self, button, buttons_after):
        ev = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonRelease,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            button,
            buttons_after,
            QtCore.Qt.NoModifier,
        )
        QtWidgets.QApplication.sendEvent(self.mm, ev)
        QtWidgets.QApplication.processEvents()

    def test_leaf_click_while_grab_armed_must_not_navigate_away(self):
        """Cursor over the leaf, grab armed, activation held → a left press must
        keep the submenu visible so the leaf can fire.

        Regressed when mousePressEvent re-resolved the on-leaf press as the
        F12|LeftButton chord and jumped to 'cameras' — the dead click. Fixed by
        _is_menu_item_press classifying the press as a click, not a chord.
        """
        with mock.patch.object(
            QtWidgets.QApplication, "widgetAt", return_value=self.leaf
        ):
            self._press(QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)

        current = self.mm.sb.current_ui
        self.assertEqual(
            current.objectName(),
            "normals#submenu",
            "leaf-click press was re-resolved as the F12|LeftButton chord and "
            f"navigated to '{current.objectName()}' — the leaf can never fire "
            "(the live 'dead click').",
        )

    def test_leaf_slot_runs_on_click_while_grab_armed(self):
        """End to end — the user's literal symptom: the leaf's slot must be
        called. A full press+release over the leaf, grab armed, runs the leaf's
        ``clicked`` exactly once.

        Regressed when the press jumped the menu to 'cameras', so at release the
        leaf was no longer a descendant of the current_ui and the dispatcher
        skipped it (``self.fired`` stayed empty).
        """
        with mock.patch.object(
            QtWidgets.QApplication, "widgetAt", return_value=self.leaf
        ):
            self._press(QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
            self._release(QtCore.Qt.NoButton, QtCore.Qt.NoButton)

        self.assertEqual(
            self.fired,
            ["tb004"],
            "the leaf slot was never called — the click is dead "
            f"(current_ui is now '{self.mm.sb.current_ui.objectName()}').",
        )

    def test_release_dispatch_uses_event_position_not_drifted_cursor(self):
        """Under a pumped host loop (Blender) the cursor can move between the
        physical release and when the handler runs. The dispatch must resolve the
        leaf at the *release event* position, not the live (drifted) cursor — else
        the click is silently dropped (the intermittent dead click).

        Here the event lands on the leaf (10,10) but the live cursor has drifted
        to (900,900) over nothing. The leaf must still fire.
        """
        def _at(pt):
            return self.leaf if (pt.x(), pt.y()) == (10, 10) else None

        with mock.patch.object(
            QtWidgets.QApplication, "widgetAt", side_effect=_at
        ), mock.patch.object(
            QtGui.QCursor, "pos", return_value=QtCore.QPoint(900, 900)
        ):
            self._press(QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
            self._release(QtCore.Qt.NoButton, QtCore.Qt.NoButton)

        self.assertEqual(
            self.fired,
            ["tb004"],
            "release was resolved at the drifted cursor, not the event position "
            "— the click was dropped.",
        )

    def test_genuine_chord_still_navigates(self):
        """CONTROL: the same left press, but with nothing clickable under the
        cursor, is a real F12+LMB chord and MUST still navigate to 'cameras'.

        PASSES today and must keep passing after the fix — the fix differentiates
        an on-leaf click from a chord, it does not disable chords.

        "Nothing clickable under the cursor" must mock BOTH hit-tests empty:
        ``widgetAt`` (OS) AND ``childAt`` (the geometric fallback _owned_item_at
        adds). With only widgetAt mocked, childAt would geometrically find the
        leaf (it sits at the press point) and (correctly) read the press as a
        click — so an empty-space chord must null both.
        """
        with mock.patch.object(
            QtWidgets.QApplication, "widgetAt", return_value=None
        ), mock.patch.object(self.submenu, "childAt", return_value=None):
            self._press(QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)

        self.assertEqual(self.mm.sb.current_ui.objectName(), "cameras")
        self.assertEqual(self.fired, [], "no leaf was under the cursor")

    def test_right_press_over_leaf_is_a_chord_not_a_click(self):
        """A Middle/Right press is a chord selector, never an item click — even with
        the cursor over a leaf and the menu holding the grab. Guards the LeftButton
        discriminator in _is_menu_item_press (a leaf is only ever left-clicked); a
        Right press must resolve the F12|Right chord ('main'), not fire the leaf.
        """
        with mock.patch.object(
            QtWidgets.QApplication, "widgetAt", return_value=self.leaf
        ):
            self._press(QtCore.Qt.RightButton, QtCore.Qt.RightButton)

        self.assertEqual(
            self.mm.sb.current_ui.objectName(),
            "main",
            "a Right press over a leaf must resolve as the F12|Right chord, not a click",
        )
        self.assertEqual(self.fired, [], "the leaf must not fire on a non-Left press")


class InputHandoffDiagnostics(QtBaseTestCase):
    """The input-handoff diagnostics (``enable_input_logging``) must default OFF
    and never run their state capture on the hot event path unless explicitly
    enabled.

    Enabling that capture unconditionally — it calls ``QApplication.widgetAt()``
    inside ``mousePressEvent`` — segfaulted offscreen QPA on every press. The gate
    is a dedicated flag, NOT the log level: the class logger sits at NOTSET, so
    ``isEnabledFor(DEBUG)`` is True even when nothing is emitted.
    """

    def setUp(self):
        super().setUp()
        self._drain_qt_events()
        self.parent = QtWidgets.QWidget()
        self.parent.resize(200, 200)
        self.parent.show()
        self.track_widget(self.parent)
        self.mm = DriveableMarkingMenu(self.parent, dict(DEFAULT_BINDINGS))
        QtWidgets.QWidget.show(self.mm)
        self.track_widget(self.mm)

    def test_diagnostics_off_by_default(self):
        self.assertFalse(self.mm._input_logging_on)
        self.assertFalse(self.mm.mouse_tracking._input_logging_on)

    def test_press_does_not_capture_state_while_off(self):
        """Regression guard: with diagnostics off, a press must NOT invoke the
        (Qt-hit-test-touching) state capture — that eager call crashed offscreen."""
        with mock.patch.object(
            DriveableMarkingMenu, "_input_state", autospec=True
        ) as spy:
            ev = QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonPress,
                QtCore.QPointF(10, 10),
                QtCore.QPointF(10, 10),
                QtCore.Qt.LeftButton,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )
            try:
                self.mm.mousePressEvent(ev)  # press internals are not under test
            except Exception:
                pass
        spy.assert_not_called()

    def test_enable_disable_toggles_both_flags(self):
        """enable/disable flips the gate on BOTH the menu and its MouseTracking
        (separate class loggers). Logging I/O is mocked so the test neither writes
        a file nor mutates the shared class-logger level."""
        mt_cls = type(self.mm.mouse_tracking)
        with mock.patch.object(
            DriveableMarkingMenu, "set_log_file"
        ), mock.patch.object(
            DriveableMarkingMenu, "set_log_level"
        ), mock.patch.object(
            mt_cls, "set_log_file"
        ), mock.patch.object(
            mt_cls, "set_log_level"
        ):
            returned = self.mm.enable_input_logging("ignored.log")
            self.assertEqual(returned, "ignored.log")
            self.assertTrue(self.mm._input_logging_on)
            self.assertTrue(self.mm.mouse_tracking._input_logging_on)

            self.mm.disable_input_logging()
            self.assertFalse(self.mm._input_logging_on)
            self.assertFalse(self.mm.mouse_tracking._input_logging_on)


class LeafDispatchedByTheWidgetItself(QtBaseTestCase):
    """A leaf dispatched by a hosted widget's OWN input handling must end the
    gesture, exactly as one dispatched through ``_handle_widget_action`` does.

    Live report (Maya): *scene* ▸ submenu ▸ **Import** ▸ "Import Blender Scene".
    The slot opens a file dialog and the marking menu stays up underneath it,
    even after ``key_show`` is released.

    The cause is a coverage gap, not a slot bug. ``MarkingMenu`` ends the
    gesture on its own dispatch path (``_handle_widget_action`` hides BEFORE
    firing the leaf), but an ``ExpandableList`` sublist item is not a registered
    switchboard widget: its release is consumed by the list's own
    ``eventFilter``, which emitted ``on_item_interacted`` without telling the
    host anything happened. The overlay was then left to the only other
    teardown trigger -- the activation key's release -- and that trigger cannot
    fire here, because the native file dialog the slot opens takes the keyboard
    and Qt never sees the ``KeyRelease`` at all.

    So the dismissal has to happen on the DISPATCH. Asserted on the state the
    stranding is made of: the overlay still shown, the flyout still up, and the
    gesture still reading as held.
    """

    def setUp(self):
        super().setUp()
        self._drain_qt_events()

        self.parent = QtWidgets.QWidget()
        self.parent.resize(400, 400)
        self.parent.show()
        self.track_widget(self.parent)

        self.mm = DriveableMarkingMenu(self.parent, dict(DEFAULT_BINDINGS))
        QtWidgets.QWidget.show(self.mm)
        self.track_widget(self.mm)

        # The hosted page the list lives on (tentacle's ``scene#submenu``).
        self.submenu = StubUi("scene#submenu", parent=self.mm)
        self.submenu._tags = {"submenu"}
        self.submenu.tags = ["submenu"]
        self.mm.sb.register_ui(self.submenu)
        self.mm._current_widget = self.submenu
        self.mm.sb.current_ui = self.submenu
        self.submenu.show()
        self.track_widget(self.submenu)

        # The Import list, wired as ``scene``'s ``list001_init`` wires it.
        self.lst = ExpandableList(self.submenu)
        self.lst.setObjectName("list001")
        self.lst.ui = self.submenu
        self.lst.apply_preset("expand_overlay")
        self.root_item = self.lst.add("Import")
        self.root_item.sublist.add(["Import File", "Import Blender Scene"])
        self.lst.show()

        self.fired = []
        self.lst.on_item_interacted.connect(lambda w: self.fired.append(w.item_text()))

        # Mid-gesture: key held, menu up, the Import flyout open under the cursor.
        self.mm._activation_key_held = True
        self._drain_qt_events()
        self.lst._handle_widget_enter_event(self.root_item)
        self._drain_qt_events()

    def _leaf(self, text):
        return next(
            i for i in self.root_item.sublist.get_items() if i.item_text() == text
        )

    def _release_on(self, widget):
        event = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonRelease,
            QtCore.QPointF(widget.rect().center()),
            QtCore.QPointF(widget.mapToGlobal(widget.rect().center())),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
        )
        QtWidgets.QApplication.sendEvent(widget, event)
        self._drain_qt_events()

    def test_sublist_leaf_still_fires(self):
        """Control: the dismissal must not cost the click itself."""
        self._release_on(self._leaf("Import Blender Scene"))
        self.assertEqual(self.fired, ["Import Blender Scene"])

    def _release_on_menu(self, pos):
        """A release the MENU receives (it holds the grab), at the global *pos*."""
        event = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonRelease,
            QtCore.QPointF(self.mm.mapFromGlobal(pos)),
            QtCore.QPointF(pos),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
        )
        self.mm._action_dispatched = False  # as a new press leaves it
        QtWidgets.QApplication.sendEvent(self.mm, event)
        self._drain_qt_events()

    def test_a_left_press_on_a_plain_row_is_a_click_not_the_chord(self):
        """A list row is a label, which passes its press on to the menu; read as
        the F12|LeftButton chord, that jumped to 'cameras' and nothing was picked.
        Fixed: 2026-12-22
        """
        page = self.mm.sb.current_ui.objectName()
        leaf = self._leaf("Import Blender Scene")
        pos = leaf.mapToGlobal(leaf.rect().center())
        press = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress,
            QtCore.QPointF(self.mm.mapFromGlobal(pos)),
            QtCore.QPointF(pos),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )
        with mock.patch.object(QtWidgets.QApplication, "widgetAt", return_value=leaf):
            QtWidgets.QApplication.sendEvent(self.mm, press)
            self._drain_qt_events()
            self.assertEqual(self.mm.sb.current_ui.objectName(), page)
            self._release_on_menu(pos)
        self.assertEqual(self.fired, ["Import Blender Scene"])

    def test_a_release_on_a_disabled_item_picks_nothing_and_keeps_the_menu(self):
        """A disabled row was picked, and a page's disabled button clicked,
        whichever of the item and the menu received the release.
        Fixed: 2026-12-22
        """
        button = QtWidgets.QPushButton("Off", self.submenu)
        button.ui, button.base_name = self.submenu, lambda: "b"
        button.clicked.connect(lambda *_: self.fired.append("button"))
        row = self._leaf("Import Blender Scene")
        for item in (row, button):
            item.setEnabled(False)
            pos = item.mapToGlobal(item.rect().center())
            with mock.patch.object(
                QtWidgets.QApplication, "widgetAt", return_value=item
            ):
                self._release_on_menu(pos)
                self._release_on(item)
            self.assertEqual(self.fired, [])
            self.assertTrue(QtWidgets.QWidget.isVisible(self.mm))
            self.assertFalse(self.mm._action_dispatched, "the next release may act")
        self.assertTrue(self.root_item.sublist.isVisible())

        row.setEnabled(True)
        self._release_on(row)
        self.assertEqual(self.fired, ["Import Blender Scene"])

    def test_a_disabled_row_keeps_its_flyout_shut_and_closes_its_neighbor_s(self):
        """As a native menu's: pointing at it leaves the row before it."""
        sub = self.root_item.sublist
        near, off = self._leaf("Import File"), self._leaf("Import Blender Scene")
        near.sublist.add("a")
        off.sublist.add("b")
        off.setEnabled(False)
        sub._request_widget_open(near)
        self.assertTrue(near.sublist.isVisible())
        sub._request_widget_open(off)
        self.assertFalse(near.sublist.isVisible())
        self.assertFalse(off.sublist.isVisible())

    def test_a_release_the_list_absorbs_picks_nothing_and_keeps_the_menu(self):
        """A row slid under a pointer that never moved, or one under a scroll
        arrow, was not picked: the menu asks the list before it dispatches.
        Fixed: 2026-12-22
        """
        sub = self.root_item.sublist
        leaf = self._leaf("Import Blender Scene")
        pos = leaf.mapToGlobal(leaf.rect().center())
        with mock.patch.object(QtWidgets.QApplication, "widgetAt", return_value=leaf):
            sub._unaimed_pos = QtCore.QPoint(pos)
            self._release_on_menu(pos)
            self.assertEqual(self.fired, [])
            self.assertTrue(sub.isVisible(), "the list stays up to pick from")
            self.assertFalse(self.mm._action_dispatched, "the next release may act")

            sub._unaimed_pos = None
            self._release_on_menu(pos)
        self.assertEqual(self.fired, ["Import Blender Scene"])

    def test_sublist_leaf_ends_the_gesture(self):
        """The reported bug: the overlay is stranded over the slot's dialog."""
        self._release_on(self._leaf("Import Blender Scene"))
        self.assertFalse(
            QtWidgets.QWidget.isVisible(self.mm),
            "marking menu still up after a leaf dispatched its action",
        )
        self.assertFalse(self.mm._activation_key_held)

    def test_sublist_leaf_takes_the_flyout_down(self):
        self._release_on(self._leaf("Import Blender Scene"))
        self.assertFalse(self.root_item.sublist.isVisible())

    def test_dismissal_precedes_the_slot(self):
        """Ordering is the whole point: a slot that opens a modal dialog blocks
        inside the emit, so a dismissal scheduled after it comes too late."""
        seen = []
        self.lst.on_item_interacted.connect(
            lambda _w: seen.append(QtWidgets.QWidget.isVisible(self.mm))
        )
        self._release_on(self._leaf("Import File"))
        self.assertEqual(seen, [False], "menu was still up when the slot ran")

    def test_parent_row_is_navigation_not_an_action(self):
        """Releasing on a row that OWNS a populated sublist opens/keeps the
        flyout -- it is navigation, and must not end the gesture."""
        self._release_on(self.root_item)
        self.assertTrue(QtWidgets.QWidget.isVisible(self.mm))
        self.assertTrue(self.mm._activation_key_held)

    def test_embedded_list_does_not_dismiss_its_panel(self):
        """The host lookup must find a gesture surface and nothing else: the
        same list in a normal panel (a header menu row) must leave that panel
        open when an item is clicked."""
        panel = QtWidgets.QMainWindow()
        panel.resize(200, 200)
        panel.show()
        self.track_widget(panel)
        body = QtWidgets.QWidget(panel)
        panel.setCentralWidget(body)

        lst = ExpandableList(body)
        lst.apply_preset("hover_menu")
        root = lst.add("File")
        root.sublist.add(["Open"])
        lst.show()
        self._drain_qt_events()
        lst._handle_widget_enter_event(root)
        self._drain_qt_events()

        leaf = next(i for i in root.sublist.get_items() if i.item_text() == "Open")
        self._release_on(leaf)
        self.assertTrue(panel.isVisible())


if __name__ == "__main__":
    unittest.main()
