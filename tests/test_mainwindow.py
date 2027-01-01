# !/usr/bin/python
# coding=utf-8
"""Unit tests for MainWindow widget.

This module tests the MainWindow widget functionality including:
- MainWindow creation and initialization
- Widget registration and management
- Signal handling (on_show, on_hide, on_close, on_focus, on_child_changed)
- Window geometry save/restore
- State management integration
- Tag editing
- Style sheet locking
- Event filter behavior

Run standalone: python -m tests.test_mainwindow
"""

import unittest
from unittest.mock import MagicMock

from conftest import QtBaseTestCase, setup_qt_application

# Ensure QApplication exists before importing Qt widgets
app = setup_qt_application()

from qtpy import QtWidgets, QtCore


class MockSwitchboard:
    """Mock switchboard for testing MainWindow without full Switchboard dependency."""

    def __init__(self):
        self.current_ui = None
        self.app = QtWidgets.QApplication.instance()
        # default_signals must be a dict, not a method
        self.default_signals = {
            "QPushButton": "clicked",
            "QCheckBox": "stateChanged",
            "QLineEdit": "textChanged",
        }

    def convert_to_legal_name(self, name):
        """Convert name to a legal Python identifier."""
        return name.replace(" ", "_").replace("-", "_")

    def get_base_name(self, name):
        """Get base name without tags."""
        if "#" in name:
            return name.split("#")[0]
        return name

    def has_tags(self, widget, tags=None):
        """Check if widget has specified tags."""
        widget_tags = getattr(widget, "tags", set())
        if tags is None:
            return bool(widget_tags)
        if isinstance(tags, str):
            tags = {tags}
        return bool(widget_tags & set(tags))

    def edit_tags(self, target, add=None, remove=None, clear=False, reset=False):
        """Edit tags on a widget."""
        if isinstance(target, str):
            return target
        return None

    def _get_widget_from_ui(self, ui, attr_name):
        """Get widget by object name."""
        return ui.findChild(QtWidgets.QWidget, attr_name)

    def get_slots_instance(self, widget):
        """Get slots instance for widget."""
        return MagicMock()

    def get_ui_relatives(self, ui, upstream=False, downstream=False):
        """Get related UIs."""
        return []

    def get_widget(self, name, ui):
        """Get widget from UI by name."""
        return None

    def center_widget(self, widget, pos=None):
        """Center widget at position."""
        pass

    def init_slot(self, widget):
        """Initialize slot for widget."""
        pass

    def call_slot(self, widget, *args, **kwargs):
        """Call slot for widget."""
        pass

    def connect_slot(self, widget, slot=None):
        """Connect slot to widget."""
        pass


class TestMainWindowCreation(QtBaseTestCase):
    """Tests for MainWindow creation and initialization."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_creates_mainwindow_with_name(self):
        """Should create MainWindow with specified name."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertEqual(window.objectName(), "TestWindow")

    def test_creates_mainwindow_with_parent(self):
        """Should create MainWindow with parent widget."""
        from uitk.widgets.mainWindow import MainWindow

        parent = self.track_widget(QtWidgets.QWidget())
        window = self.track_widget(MainWindow("TestWindow", self.sb, parent=parent))
        self.assertEqual(window.parent(), parent)

    def test_creates_mainwindow_with_central_widget(self):
        """Should create MainWindow with central widget."""
        from uitk.widgets.mainWindow import MainWindow

        central = QtWidgets.QWidget()
        window = self.track_widget(
            MainWindow("TestWindow", self.sb, central_widget=central)
        )
        self.assertEqual(window.centralWidget(), central)

    def test_creates_mainwindow_with_tags(self):
        """Should create MainWindow with specified tags."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(
            MainWindow("TestWindow", self.sb, tags={"tag1", "tag2"})
        )
        self.assertIn("tag1", window.tags)
        self.assertIn("tag2", window.tags)

    def test_stores_switchboard_reference(self):
        """Should store reference to switchboard instance."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertEqual(window.sb, self.sb)

    def test_initializes_settings_manager(self):
        """Should initialize settings manager."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertIsNotNone(window.settings)

    def test_initializes_state_manager(self):
        """Should initialize state manager."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertIsNotNone(window.state)

    def test_default_is_not_initialized(self):
        """Should start with is_initialized=False."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertFalse(window.is_initialized)


class TestMainWindowTooltipsWhileInactive(QtBaseTestCase):
    """Qt shows a tooltip only under the active window (or a window parented
    to it): a tool panel beside the window last clicked showed none until it
    was clicked. A MainWindow sets ``WA_AlwaysShowToolTips``, which Qt reads
    from the top-level window alone."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_the_attribute_is_set_and_a_callers_own_wins(self):
        from uitk.widgets.mainWindow import MainWindow

        always = QtCore.Qt.WA_AlwaysShowToolTips
        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(window.testAttribute(always))
        quiet = self.track_widget(
            MainWindow("Quiet", self.sb, WA_AlwaysShowToolTips=False)
        )
        self.assertFalse(quiet.testAttribute(always))

    def test_an_inactive_window_shows_a_tooltip_on_a_real_hover(self):
        """The whole route: a real pointer move, Qt's own wake-up and its
        gate, the presenter. A plain window beside it is the control."""
        from qtpy import QtTest

        from uitk.widgets.mainWindow import MainWindow

        # Side by side and clear of other tests' windows: the offscreen
        # platform delivers a move to a window the target overlaps.
        other = self.track_widget(QtWidgets.QWidget())
        other.setGeometry(1500, 900, 300, 120)
        plain = self.track_widget(QtWidgets.QWidget())
        plain.setGeometry(900, 600, 300, 120)
        central = QtWidgets.QWidget()
        window = self.track_widget(
            MainWindow(
                "TestWindow",
                self.sb,
                central_widget=central,
                restore_window_size=False,
                ensure_on_screen=False,
                fit_to_content_on_show=False,
            )
        )
        window.setGeometry(900, 900, 300, 120)
        style = self._quick_tips()
        buttons = []
        for parent in (plain, central):
            button = QtWidgets.QPushButton("x", parent)
            button.setObjectName("b000")
            button.setToolTip("tip")
            button.setGeometry(10, 10, 80, 30)
            button.setStyle(style)
            buttons.append(button)
        for w in (other, plain, window):
            w.show()
        other.activateWindow()
        QtTest.QTest.qWait(50)
        if QtWidgets.QApplication.activeWindow() is not other:
            self.skipTest("this platform did not activate the other window")
        self.assertFalse(window.geometry().intersects(plain.geometry()))
        self._restore_pointer_after()

        self.assertFalse(self._hover_shows_a_tip(buttons[0]), "Qt's own rule")
        self.assertTrue(self._hover_shows_a_tip(buttons[1]))
        self.assertEqual(QtWidgets.QToolTip.text(), "tip")

    def _quick_tips(self):
        """A style whose tooltips wake at once: Qt asks the hovered widget's
        style for the delay (700 ms), which the test would otherwise wait."""

        class QuickTips(QtWidgets.QProxyStyle):
            def styleHint(self, hint, option=None, widget=None, returnData=None):
                if hint == QtWidgets.QStyle.SH_ToolTip_WakeUpDelay:
                    return 20
                return super().styleHint(hint, option, widget, returnData)

        style = QuickTips()
        self.addCleanup(style.deleteLater)
        return style

    def _restore_pointer_after(self):
        """Put the offscreen pointer back where it was once the test ends.

        A synthesized MOVE leaves it where it went for the rest of the process
        (a click does not move it), and a later test that reads
        ``QCursor.pos()`` -- a popup's outside-press check -- then sees a
        pointer nowhere near its own window. Offscreen only: elsewhere
        ``setPos`` would move the person's real pointer.
        """
        from qtpy import QtGui

        if QtGui.QGuiApplication.platformName() == "offscreen":
            self.addCleanup(QtGui.QCursor.setPos, QtGui.QCursor.pos())

    def _hover_shows_a_tip(self, widget) -> bool:
        """Move the pointer onto *widget* and wait out Qt's wake-up delay."""
        from qtpy import QtTest

        QtWidgets.QToolTip.hideText()
        self.addCleanup(QtWidgets.QToolTip.hideText)
        wake = widget.style().styleHint(
            QtWidgets.QStyle.SH_ToolTip_WakeUpDelay, None, widget
        )
        centre = widget.rect().center()
        QtTest.QTest.mouseMove(widget, centre - QtCore.QPoint(3, 0))
        QtTest.QTest.mouseMove(widget, centre)
        QtTest.QTest.qWait(wake + 150)
        return QtWidgets.QToolTip.isVisible()


class TestMainWindowSignals(QtBaseTestCase):
    """Tests for MainWindow signal emissions."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_has_on_show_signal(self):
        """Should have on_show signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_show"))

    def test_has_on_hide_signal(self):
        """Should have on_hide signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_hide"))

    def test_has_on_close_signal(self):
        """Should have on_close signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_close"))

    def test_has_on_focus_in_signal(self):
        """Should have on_focus_in signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_focus_in"))

    def test_has_on_focus_out_signal(self):
        """Should have on_focus_out signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_focus_out"))

    def test_on_activated_fires_when_the_window_becomes_active(self):
        """A click into a child (a table) activates the window without focusing
        it, so on_focus_in never fires; on_activated does -- and only on the
        change TO active. Added: 2026-10-22"""
        from unittest import mock
        from qtpy import QtCore, QtWidgets
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        fired = []
        window.on_activated.connect(lambda: fired.append(True))
        change = QtCore.QEvent(QtCore.QEvent.ActivationChange)
        with mock.patch.object(window, "isActiveWindow", return_value=False):
            QtWidgets.QApplication.sendEvent(window, change)
        self.assertEqual(fired, [], "deactivated: nothing")
        with mock.patch.object(window, "isActiveWindow", return_value=True):
            QtWidgets.QApplication.sendEvent(window, change)
        self.assertEqual(fired, [True])

    def test_has_on_child_registered_signal(self):
        """Should have on_child_registered signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_child_registered"))

    def test_has_on_child_changed_signal(self):
        """Should have on_child_changed signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(hasattr(window, "on_child_changed"))

    def test_emits_on_show_when_shown(self):
        """Should emit on_show signal when window is shown."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        signal_received = []
        window.on_show.connect(lambda: signal_received.append(True))
        window.show()
        self.assertTrue(signal_received)

    def test_emits_on_hide_when_hidden(self):
        """Should emit on_hide signal when window is hidden."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.show()
        signal_received = []
        window.on_hide.connect(lambda: signal_received.append(True))
        window.hide()
        self.assertTrue(signal_received)


class TestEmbeddedFooterBeforeSlots(QtBaseTestCase):
    """A Slots class built while the central widget's children register reads
    ``ui.footer``: the ``.ui``'s embedded footer is adopted before then.

    Setting the central widget registers its children, and the first child with
    a ``*_init`` slot builds the Slots class; an ``__init__`` that read
    ``ui.footer`` there got ``None`` (the footer was adopted after)."""

    def test_a_childs_slot_init_sees_the_embedded_footer(self):
        from uitk.widgets.footer import Footer
        from uitk.widgets.mainWindow import MainWindow

        seen = []
        sb = MockSwitchboard()
        sb.init_slot = lambda widget: seen.append(widget.ui.footer)

        central = QtWidgets.QWidget()
        central.setObjectName("central_widget")  # named, so it registers
        layout = QtWidgets.QVBoxLayout(central)
        button = QtWidgets.QPushButton("Go")
        button.setObjectName("b000")
        layout.addWidget(button)
        footer = Footer()
        footer.setObjectName("footer")
        layout.addWidget(footer)

        # A loaded .ui arrives polished; parenting a polished widget sends
        # ChildPolished at once, which is what registers it mid-set.
        central.ensurePolished()
        window = self.track_widget(MainWindow("TestWindow", sb, central_widget=central))
        self.assertTrue(seen, "no child registered while the central widget was set")
        self.assertIs(seen[0], footer)
        self.assertIs(window.footer, footer)


class TestMainWindowWidgetRegistration(QtBaseTestCase):
    """Tests for MainWindow widget registration."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_widgets_set_starts_empty(self):
        """Should start with empty widgets set."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertEqual(len(window.widgets), 0)

    def test_register_widget_adds_to_set(self):
        """Should add widget to widgets set when registered."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test")
        widget.setObjectName("testButton")
        widget.setParent(central)

        window.register_widget(widget)
        self.assertIn(widget, window.widgets)

    def test_register_widget_sets_ui_reference(self):
        """Should set ui reference on registered widget."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test")
        widget.setObjectName("testButton")
        widget.setParent(central)

        window.register_widget(widget)
        self.assertEqual(widget.ui, window)

    def test_register_widget_routes_its_tooltip_through_the_presenter(self):
        """Registration is uitk's one chokepoint every UI widget passes, so it is
        where Qt's raw tooltip display is swapped for the presenter's: a long
        authored tooltip shows wrapped instead of as one screen-wide line."""
        from qtpy import QtGui

        from uitk.widgets.mainWindow import MainWindow
        from pythontk import TooltipFormat

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)
        widget = QtWidgets.QPushButton("Test", central)
        widget.setObjectName("testButton")
        long_tip = " ".join(["Exports the selected objects to the output folder."] * 4)
        widget.setToolTip(long_tip)
        window.register_widget(widget)
        window.show()
        app.processEvents()

        pos = QtCore.QPoint(2, 2)
        QtWidgets.QApplication.sendEvent(
            widget,
            QtGui.QHelpEvent(QtCore.QEvent.ToolTip, pos, widget.mapToGlobal(pos)),
        )
        self.addCleanup(QtWidgets.QToolTip.hideText)
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(long_tip))

    def test_register_widget_skips_no_object_name(self):
        """Should skip widget without object name."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test")
        # No object name set
        widget.setParent(central)

        window.register_widget(widget)
        self.assertNotIn(widget, window.widgets)

    def test_register_widget_emits_signal(self):
        """Should emit on_child_registered signal when widget is registered."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test")
        widget.setObjectName("testButton")
        widget.setParent(central)

        signal_received = []
        window.on_child_registered.connect(lambda w: signal_received.append(w))
        window.register_widget(widget)
        self.assertIn(widget, signal_received)

    def test_register_widget_skips_duplicate(self):
        """Should not register widget twice."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test")
        widget.setObjectName("testButton")
        widget.setParent(central)

        window.register_widget(widget)
        window.register_widget(widget)  # Try to register again
        # Should still only be in set once
        count = sum(1 for w in window.widgets if w == widget)
        self.assertEqual(count, 1)

    def test_register_widget_shadowing_method_keeps_method_callable(self):
        """A widget whose objectName matches a MainWindow method (e.g. a group named
        'move') must NOT clobber that method — the attribute setattr is skipped so
        window.move stays callable (regression: center_widget / header-drag call
        window.move(pos) and crashed with "'<widget>' object is not callable")."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QWidget()
        widget.setObjectName("move")  # collides with QWidget.move
        widget.setParent(central)

        window.register_widget(widget)
        self.assertTrue(callable(window.move))
        self.assertIsNot(window.move, widget)
        window.move(10, 20)  # would raise "'QWidget' object is not callable" pre-fix

    def test_register_widget_shadowing_method_still_registers(self):
        """The shadowing widget is still fully registered (in the widgets set and
        reachable via findChild) — only the convenience attribute is withheld."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QWidget()
        widget.setObjectName("move")
        widget.setParent(central)

        window.register_widget(widget)
        self.assertIn(widget, window.widgets)
        self.assertIs(window.findChild(QtWidgets.QWidget, "move"), widget)

    def test_register_widget_non_shadowing_name_binds_attribute(self):
        """The guard must not over-fire: an ordinary objectName (not a method) is
        still bound as a convenience attribute."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test")
        widget.setObjectName("b023")
        widget.setParent(central)

        window.register_widget(widget)
        self.assertIs(window.b023, widget)


class TestQtInternalWidgetsAreNotRegistered(QtBaseTestCase):
    """Qt's own "qt_"-prefixed internals must never register as panel widgets.

    A compound control builds internal children with reserved objectNames -- a
    spin box's editor is always "qt_spinbox_lineedit", a scroll area's viewport
    always "qt_scrollarea_viewport". Registering them made every spin box on a
    panel share ONE state key, so the last-edited field's text was restored
    into all the others (live on duplicate_linear: Weight Bias 1 instead of
    0.5, Weight Curve 1 instead of 10) and then persisted under their real keys
    by the resulting valueChanged.
    """

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()
        # MainWindow.register_widget looks default_signals up by the resolved
        # derived_type, which is a CLASS -- the mock's string keys never match,
        # so state keys would all come back None and prove nothing.
        self.sb.default_signals[QtWidgets.QDoubleSpinBox] = "valueChanged"
        self.sb.default_signals[QtWidgets.QLineEdit] = "textChanged"

    def _window_with(self, *widgets):
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("QtInternals", self.sb))
        central = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(central)
        window.setCentralWidget(central)
        for w in widgets:
            central.layout().addWidget(w)
        return window

    def test_spinbox_editor_is_not_registered(self):
        """The internal editor is skipped; the spin box itself still registers."""
        box = QtWidgets.QDoubleSpinBox()
        box.setObjectName("s000")
        window = self._window_with(box)

        window.register_children()

        editor = box.findChild(QtWidgets.QLineEdit, "qt_spinbox_lineedit")
        self.assertIsNotNone(editor, "Qt no longer names the spin-box editor")
        self.assertIn(box, window.widgets)
        self.assertNotIn(editor, window.widgets)

    def test_register_widget_rejects_a_qt_internal_name_directly(self):
        """The guard lives in register_widget, so every entry point is covered."""
        box = QtWidgets.QDoubleSpinBox()
        box.setObjectName("s000")
        window = self._window_with(box)
        editor = box.findChild(QtWidgets.QLineEdit, "qt_spinbox_lineedit")

        window.register_widget(editor)

        self.assertNotIn(editor, window.widgets)

    def test_registration_still_recurses_past_an_internal_container(self):
        """A user widget inside a scroll area's viewport must still register."""
        area = QtWidgets.QScrollArea()
        area.setObjectName("scroll000")
        content = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(content)
        inner = QtWidgets.QPushButton("Inner")
        inner.setObjectName("b000")
        content.layout().addWidget(inner)
        area.setWidget(content)
        window = self._window_with(area)

        window.register_children()

        viewport = area.viewport()
        self.assertEqual(viewport.objectName(), "qt_scrollarea_viewport")
        self.assertNotIn(viewport, window.widgets)
        self.assertIn(inner, window.widgets, "recursion must pass through internals")

    def test_no_two_registered_widgets_share_a_state_key(self):
        """A shared key is what let one field's value overwrite another's.

        Two spin boxes carry two editors both named "qt_spinbox_lineedit"; with
        them registered, both resolve to "qt_spinbox_lineedit/textChanged" and
        whichever saved last is restored into the other's field.
        """
        a = QtWidgets.QDoubleSpinBox()
        a.setObjectName("s000")
        b = QtWidgets.QDoubleSpinBox()
        b.setObjectName("s011")
        window = self._window_with(a, b)

        window.register_children()

        keys = [window.state._get_state_key(w) for w in window.widgets]
        keys = [k for k in keys if k]
        self.assertTrue(keys, "no widget produced a state key -- test is inert")
        duplicates = {k for k in keys if keys.count(k) > 1}
        self.assertEqual(duplicates, set(), f"widgets collapsed onto one key: {keys}")

    def test_a_stored_internal_value_cannot_leak_into_another_field(self):
        """The behavior the shared key produced, asserted end to end.

        A store written before this guard still holds
        "qt_spinbox_lineedit/textChanged"; restoring a panel must ignore it
        rather than stamp it into every spin box. Seeded through save_value
        because the key belongs to no registered widget any more.
        """
        a = QtWidgets.QDoubleSpinBox()
        a.setObjectName("s000")
        a.setRange(-1e9, 1e9)
        a.setValue(0.0)
        b = QtWidgets.QDoubleSpinBox()
        b.setObjectName("s011")
        b.setRange(1.0, 100.0)
        b.setValue(10.0)
        window = self._window_with(a, b)
        window.register_children()
        window.state.save_value("qt_spinbox_lineedit/textChanged", "1")

        window.restored_widgets.clear()
        for widget in list(window.widgets):
            window.perform_restore_state(widget, force=True)

        self.assertEqual(a.value(), 0.0, "foreign text leaked into s000")
        self.assertEqual(b.value(), 10.0, "foreign text leaked into s011")


class TestMainWindowPinned(QtBaseTestCase):
    """Tests for MainWindow pinned state."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_is_pinned_default_false(self):
        """Should default to not pinned."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertFalse(window.is_pinned)

    def test_is_pinned_true_when_set_pinned(self):
        """Should be pinned when set_pinned(True) is called."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.set_pinned(True)
        self.assertTrue(window.is_pinned)

    def test_set_visible_respects_pinned(self):
        """Should not hide when pinned."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.show()
        window.set_pinned(True)
        window.setVisible(False)
        # Should still be visible when pinned
        self.assertTrue(window.isVisible())


class TestMainWindowGeometry(QtBaseTestCase):
    """Tests for MainWindow geometry save/restore."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_restore_window_size_default_true(self):
        """Should default to restore_window_size=True."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(window.restore_window_size)

    def test_restore_window_size_can_be_disabled(self):
        """Should be able to disable restore_window_size."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(
            MainWindow("TestWindow", self.sb, restore_window_size=False)
        )
        self.assertFalse(window.restore_window_size)

    def test_save_window_geometry_requires_restore_enabled(self):
        """Should not save geometry when restore is disabled."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(
            MainWindow("TestWindow", self.sb, restore_window_size=False)
        )
        # Should not raise, but should do nothing
        window.save_window_geometry()

    def test_clear_saved_geometry(self):
        """Should clear saved geometry from settings."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        # Should not raise
        window.clear_saved_geometry()

    def test_adjust_size_when_no_stored_geometry(self):
        """Should call adjustSize when no stored geometry exists.

        Bug: Window would show at a default/degenerate size when no geometry
        was stored, rather than auto-sizing to fit content.
        Fixed: adjustSize() fallback added to restore_window_geometry().
        """
        from uitk.widgets.mainWindow import MainWindow

        # Create a window with some content
        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        label = QtWidgets.QLabel("Hello World - test content")
        layout.addWidget(label)

        window = self.track_widget(
            MainWindow("TestGeomClear", self.sb, central_widget=central)
        )
        # Clear any previously stored geometry
        window.clear_saved_geometry()

        # Show window — restore_window_geometry runs on first show
        window.show()
        QtWidgets.QApplication.processEvents()

        # Window should have a non-degenerate size from adjustSize
        self.assertGreater(window.width(), 0)
        self.assertGreater(window.height(), 0)

    def test_geometry_persists_across_sessions(self):
        """Should save geometry on hide and restore on next show.

        Simulates two sessions: first session saves geometry, second restores it.
        """
        from uitk.widgets.mainWindow import MainWindow

        # Use a unique name so QSettings don't collide with other tests
        name = "TestGeomPersist"

        # --- Session 1: show, resize, hide (saves geometry) ---
        window1 = self.track_widget(
            MainWindow(name, self.sb, central_widget=QtWidgets.QWidget())
        )
        window1.clear_saved_geometry()
        window1.show()
        QtWidgets.QApplication.processEvents()

        window1.resize(400, 300)
        QtWidgets.QApplication.processEvents()

        window1.hide()  # triggers save_window_geometry
        QtWidgets.QApplication.processEvents()

        # --- Session 2: new window with same name should restore ---
        window2 = self.track_widget(
            MainWindow(name, self.sb, central_widget=QtWidgets.QWidget())
        )
        window2.show()
        QtWidgets.QApplication.processEvents()

        self.assertEqual(window2.width(), 400)
        self.assertEqual(window2.height(), 300)

        # Cleanup stored settings
        window2.clear_saved_geometry()

    @staticmethod
    def _short_content(growable=True):
        """Central widget whose natural height (~40px) is far below a resize.

        ``growable=True`` (the Macro-Manager profile this contract protects)
        leaves the child free to consume extra height; ``False`` fixes it, so
        any extra height is dead space by definition.
        """
        w = QtWidgets.QWidget()
        lyt = QtWidgets.QVBoxLayout(w)
        lyt.setContentsMargins(0, 0, 0, 0)
        label = QtWidgets.QLabel("content")
        label.setMinimumHeight(40)
        if not growable:
            label.setMaximumHeight(40)
        lyt.addWidget(label)
        return w

    def test_restored_geometry_is_authoritative_over_fit(self):
        """A restored size survives on-show fit — both width AND height kept.

        The DRY contract: once a geometry is saved (the user resized the window),
        that size is authoritative on the next session and fit_to_content_on_show
        does NOT trim it — as long as the content can actually use the space.
        This is what lets a growable list/table window keep a hand-expanded
        height across sessions with NO per-window opt-out — the bug the Macro
        Manager previously needed fit_to_content_on_show=False to dodge.
        (For content that CANNOT use the space, see
        ``test_restored_dead_space_is_trimmed_when_content_fixed``.)
        """
        from uitk.widgets.mainWindow import MainWindow

        name = "TestRestoredAuthoritative"

        # --- Session 1: stretch wide + tall (well past the 40px content), save ---
        window1 = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._short_content())
        )
        window1.clear_saved_geometry()
        window1.show()
        QtWidgets.QApplication.processEvents()
        window1.resize(500, 600)
        QtWidgets.QApplication.processEvents()
        window1.hide()  # saves 500x600
        QtWidgets.QApplication.processEvents()

        # --- Session 2: restore on show; fit must be skipped (fit default True) ---
        window2 = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._short_content())
        )
        self.assertTrue(window2.fit_to_content_on_show, "fit stays at its default")
        window2.show()
        QtWidgets.QApplication.processEvents()

        # The deliberately-expanded height is NOT trimmed back to content.
        self.assertEqual(window2.width(), 500)
        self.assertEqual(
            window2.height(),
            600,
            f"Restored height must survive fit: height={window2.height()} "
            f"(content min={window2.minimumSizeHint().height()})",
        )

        window2.clear_saved_geometry()

    def test_restored_dead_space_is_trimmed_when_content_fixed(self):
        """A restored oversize does NOT survive when every child is fixed.

        The complement of the authoritative-restore contract: when the content
        cannot use the extra height (all children height-fixed), the restored
        stretch is dead space — the scene-exporter "phantom extra
        header/footer" band — and the on-show fit's content-max sync must trim
        it. Width (children are width-expanding) stays authoritative.
        """
        from uitk.widgets.mainWindow import MainWindow

        name = "TestRestoredDeadSpaceTrimmed"

        window1 = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._short_content(False))
        )
        window1.clear_saved_geometry()
        window1.show()
        QtWidgets.QApplication.processEvents()
        window1.resize(500, 600)  # 560px of dead space over the fixed 40px
        QtWidgets.QApplication.processEvents()
        window1.hide()  # saves 500x600
        QtWidgets.QApplication.processEvents()

        window2 = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._short_content(False))
        )
        window2.show()
        QtWidgets.QApplication.processEvents()

        self.assertEqual(window2.width(), 500)
        self.assertLessEqual(
            window2.height(),
            44,
            f"Fixed-height content must not restore into dead space: "
            f"height={window2.height()}",
        )
        # And the lock must be ACTIVE from the first show — not deferred to
        # the first grip press. Offscreen can mask a missing explicit max
        # (the platform may honor layout hints a live WM ignores), so assert
        # the explicit constraint, which is what live Windows/DCCs obey.
        self.assertLess(
            window2.maximumHeight(),
            16777215,
            "content-max lock must be applied on first show, not on grip press",
        )

        window2.clear_saved_geometry()

    def test_first_show_without_saved_geometry_fits_to_content(self):
        """With nothing to restore, on-show fit still trims trailing dead space.

        Guards the other half of the contract: the fix only skips the fit when a
        geometry was *restored*; a first-ever show (no saved size) must still snap
        to content so there's no dead band below the content.
        """
        from uitk.widgets.mainWindow import MainWindow

        name = "TestFirstShowFits"

        window = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._short_content())
        )
        window.clear_saved_geometry()  # ensure first-ever show (nothing restored)
        window.resize(500, 600)  # oversize before show; fit should trim it
        window.show()
        QtWidgets.QApplication.processEvents()

        self.assertLess(window.height(), 600)
        self.assertLessEqual(
            abs(window.height() - window.minimumSizeHint().height()),
            2,
            f"Height should snap to content: height={window.height()}, "
            f"minHint={window.minimumSizeHint().height()}",
        )

        window.clear_saved_geometry()

    def test_restore_disabled_ignores_saved_geometry_on_show(self):
        """A restore_window_size=False window must not apply saved geometry on show.

        Catches the persistence-loop primitive: a transient bad size
        (e.g. 200x100 from a layout pass) gets save-on-hide → restore-on-show
        and locks the window to that bad size forever. The opt-out must
        block the restore path, not just the save path.
        """
        from uitk.widgets.mainWindow import MainWindow

        name = "TestRestoreOptOut"

        # Seed QSettings with a deliberately small geometry as a prior
        # "session" would have done.
        seeder = self.track_widget(
            MainWindow(name, self.sb, central_widget=QtWidgets.QWidget())
        )
        seeder.clear_saved_geometry()
        seeder.show()
        QtWidgets.QApplication.processEvents()
        seeder.resize(200, 100)
        QtWidgets.QApplication.processEvents()
        seeder.hide()
        QtWidgets.QApplication.processEvents()

        # Now open a new window with the same name but persistence disabled.
        # It must NOT shrink to 200x100.
        # fit_to_content_on_show is disabled here so the pre-show resize below
        # survives: this test isolates the saved-geometry restore path, which is
        # orthogonal to the on-show content fit (that snaps height to content).
        opted_out = self.track_widget(
            MainWindow(
                name,
                self.sb,
                central_widget=QtWidgets.QLabel("content sized larger than 200x100"),
                restore_window_size=False,
                fit_to_content_on_show=False,
            )
        )
        opted_out.resize(640, 480)
        opted_out.show()
        QtWidgets.QApplication.processEvents()

        self.assertGreaterEqual(
            opted_out.width(),
            400,
            f"opt-out window shrunk to saved geometry: {opted_out.width()}x{opted_out.height()}",
        )
        self.assertGreaterEqual(
            opted_out.height(),
            300,
            f"opt-out window shrunk to saved geometry: {opted_out.width()}x{opted_out.height()}",
        )

        # Cleanup
        seeder.clear_saved_geometry()

    def test_restore_disabled_does_not_save_on_hide(self):
        """A restore_window_size=False window must not overwrite saved
        geometry on hide.

        Catches the other half of the loop: even if a stale value is
        present, an opt-out window must not write its own (potentially
        bad) size back on every hide cycle.
        """
        from uitk.widgets.mainWindow import MainWindow

        name = "TestSaveOptOut"

        # Seed a known geometry the opt-out window must NOT clobber.
        seeder = self.track_widget(
            MainWindow(name, self.sb, central_widget=QtWidgets.QWidget())
        )
        seeder.clear_saved_geometry()
        seeder.show()
        QtWidgets.QApplication.processEvents()
        seeder.resize(800, 600)
        QtWidgets.QApplication.processEvents()
        seeder.hide()
        QtWidgets.QApplication.processEvents()

        seeded = seeder.settings.getByteArray("window_geometry")
        self.assertTrue(seeded, "seeder did not persist geometry — test setup broken")

        opted_out = self.track_widget(
            MainWindow(
                name,
                self.sb,
                central_widget=QtWidgets.QWidget(),
                restore_window_size=False,
            )
        )
        opted_out.show()
        QtWidgets.QApplication.processEvents()
        opted_out.resize(120, 80)  # transient bad size
        QtWidgets.QApplication.processEvents()
        opted_out.hide()
        QtWidgets.QApplication.processEvents()

        after = opted_out.settings.getByteArray("window_geometry")
        self.assertEqual(
            bytes(after),
            bytes(seeded),
            "restore_window_size=False window overwrote saved geometry on hide",
        )

        opted_out.clear_saved_geometry()


class TestMainWindowStyleSheet(QtBaseTestCase):
    """Tests for MainWindow stylesheet locking."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_lock_style_default_false(self):
        """Should default to lock_style=False."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertFalse(window.lock_style)

    def test_set_stylesheet_when_unlocked(self):
        """Should apply stylesheet when not locked."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.setStyleSheet("background: red;")
        self.assertIn("red", window.styleSheet())

    def test_set_stylesheet_blocked_when_locked(self):
        """Should not apply stylesheet when locked."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.setStyleSheet("background: blue;")
        window.lock_style = True
        window.setStyleSheet("background: red;")
        # Should still have blue, not red
        self.assertIn("blue", window.styleSheet())

    def test_reset_style_restores_original(self):
        """Should restore original stylesheet on reset."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        original = window.styleSheet()
        window.setStyleSheet("background: green;")
        window.reset_style()
        self.assertEqual(window.styleSheet(), original)


class TestMainWindowFooter(QtBaseTestCase):
    """Tests for MainWindow footer functionality."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_add_footer_default_false(self):
        """Should default to add_footer=False — Footers must be embedded in .ui files.

        The lazy-construct path is opt-in so MainWindow doesn't tack a Footer
        onto every legacy UI that didn't declare one.
        """
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertFalse(window.add_footer)

    def test_add_footer_can_be_disabled(self):
        """Should be able to disable footer."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb, add_footer=False))
        self.assertFalse(window.add_footer)

    def test_creates_footer_with_central_widget(self):
        """Should create footer when central widget is set and add_footer=True."""
        from uitk.widgets.mainWindow import MainWindow

        central = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(central)
        window = self.track_widget(
            MainWindow("TestWindow", self.sb, central_widget=central, add_footer=True)
        )
        # Footer should be created
        self.assertIsNotNone(window.footer)

    def test_no_footer_when_default(self):
        """With add_footer=False (default), no Footer should be auto-created."""
        from uitk.widgets.mainWindow import MainWindow

        central = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(central)
        window = self.track_widget(
            MainWindow("TestWindow", self.sb, central_widget=central)
        )
        self.assertIsNone(window.footer)

    def test_adopts_embedded_footer_even_when_opted_out(self):
        """An embedded child named 'footer' must be adopted regardless of add_footer."""
        from uitk.widgets.mainWindow import MainWindow
        from uitk.widgets.footer import Footer

        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        embedded = Footer(add_size_grip=False)
        embedded.setObjectName("footer")
        layout.addWidget(embedded)

        window = self.track_widget(
            MainWindow(
                "TestWindow",
                self.sb,
                central_widget=central,
                add_footer=False,
            )
        )
        self.assertIs(window.footer, embedded)


class TestMainWindowIsCurrentUI(QtBaseTestCase):
    """Tests for MainWindow is_current_ui property."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_is_current_ui_returns_bool(self):
        """Should return boolean for is_current_ui."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        result = window.is_current_ui
        self.assertIsInstance(result, bool)

    def test_is_current_ui_setter_accepts_true(self):
        """Should accept True for is_current_ui setter."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.is_current_ui = True
        # Should set current_ui on switchboard
        self.assertEqual(self.sb.current_ui, window)

    def test_is_current_ui_setter_rejects_non_bool(self):
        """Should reject non-boolean values for is_current_ui setter."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        with self.assertRaises(ValueError):
            window.is_current_ui = "invalid"


class TestMainWindowLegalName(QtBaseTestCase):
    """Tests for MainWindow name conversion methods."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_legal_name_callable(self):
        """Should have legal_name as callable."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(callable(window.legal_name))

    def test_legal_name_returns_converted_name(self):
        """Should return converted name from switchboard."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("Test Window", self.sb))
        result = window.legal_name()
        self.assertEqual(result, "Test_Window")

    def test_base_name_callable(self):
        """Should have base_name as callable."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        self.assertTrue(callable(window.base_name))

    def test_base_name_returns_base(self):
        """Should return base name without tags."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow#tag", self.sb))
        result = window.base_name()
        self.assertEqual(result, "TestWindow")


class TestMainWindowEditTags(QtBaseTestCase):
    """Tests for MainWindow edit_tags method."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_edit_tags_on_self_when_no_target(self):
        """Should edit tags on self when target is None."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        # Should not raise - edits window's own tags
        window.edit_tags(add="newtag")


class TestMainWindowDeferred(QtBaseTestCase):
    """Tests for MainWindow deferred method execution."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_trigger_deferred_executes_methods(self):
        """Should execute deferred methods when triggered."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        executed = []
        window._deferred[0] = [lambda: executed.append(1)]
        window.trigger_deferred()
        self.assertEqual(executed, [1])

    def test_trigger_deferred_clears_after_execution(self):
        """Should clear deferred methods after execution."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window._deferred[0] = [lambda: None]
        window.trigger_deferred()
        self.assertEqual(len(window._deferred), 0)

    def test_trigger_deferred_respects_priority(self):
        """Should execute deferred methods in priority order."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        executed = []
        window._deferred[1] = [lambda: executed.append("second")]
        window._deferred[0] = [lambda: executed.append("first")]
        window.trigger_deferred()
        self.assertEqual(executed, ["first", "second"])


class TestMainWindowSlots(QtBaseTestCase):
    """Tests for MainWindow slots property."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_slots_property_returns_from_switchboard(self):
        """Should return slots from switchboard."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        # Should call get_slots_instance on switchboard
        result = window.slots
        self.assertIsNotNone(result)


class TestMainWindowGetattr(QtBaseTestCase):
    """Tests for MainWindow __getattr__ magic method."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_getattr_raises_for_unknown_attribute(self):
        """Should raise AttributeError for unknown attribute."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        with self.assertRaises(AttributeError):
            _ = window.nonexistent_widget

    def test_getattr_finds_child_widget(self):
        """Should find child widget by object name."""
        from uitk.widgets.mainWindow import MainWindow

        central = QtWidgets.QWidget()
        window = self.track_widget(
            MainWindow("TestWindow", self.sb, central_widget=central)
        )

        button = QtWidgets.QPushButton("Test", central)
        button.setObjectName("myButton")

        result = window.myButton
        self.assertEqual(result, button)


# =============================================================================
# Edge Case Tests
# =============================================================================


class TestMainWindowEdgeCases(QtBaseTestCase):
    """Edge case tests for MainWindow."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_empty_name(self):
        """Should handle empty name."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("", self.sb))
        self.assertEqual(window.objectName(), "")

    def test_unicode_name(self):
        """Should handle unicode name."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("Café ★ 🚀", self.sb))
        self.assertEqual(window.objectName(), "Café ★ 🚀")

    def test_special_chars_in_name(self):
        """Should handle special characters in name."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("Test-Window_123", self.sb))
        self.assertEqual(window.objectName(), "Test-Window_123")

    def test_show_hide_rapid_cycle(self):
        """Should handle rapid show/hide cycles."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        for _ in range(10):
            window.show()
            window.hide()
        self.assertFalse(window.isVisible())

    def test_multiple_central_widgets(self):
        """Should handle changing central widget."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central1 = QtWidgets.QWidget()
        central2 = QtWidgets.QWidget()
        window.setCentralWidget(central1)
        window.setCentralWidget(central2)
        self.assertEqual(window.centralWidget(), central2)


class TestMainWindowSignalEdgeCases(QtBaseTestCase):
    """Edge case tests for MainWindow signals."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_signal_with_no_slots_connected(self):
        """Should handle signals with no slots connected."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        # Show/hide should not raise when no signals connected
        window.show()
        window.hide()

    def test_multiple_signal_connections(self):
        """Should handle multiple connections to same signal."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        results = []
        window.on_show.connect(lambda: results.append(1))
        window.on_show.connect(lambda: results.append(2))
        window.on_show.connect(lambda: results.append(3))
        window.show()
        self.assertEqual(len(results), 3)


class TestMainWindowRegistrationEdgeCases(QtBaseTestCase):
    """Edge case tests for widget registration."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_register_deeply_nested_widget(self):
        """Should register deeply nested widgets."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        # Create deeply nested structure
        parent = central
        for i in range(5):
            child = QtWidgets.QWidget(parent)
            child.setObjectName(f"level{i}")
            parent = child

        button = QtWidgets.QPushButton("Deep Button", parent)
        button.setObjectName("deepButton")
        window.register_widget(button)
        self.assertIn(button, window.widgets)

    def test_register_widget_with_special_name(self):
        """Should handle widgets with special characters in name."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        widget = QtWidgets.QPushButton("Test", central)
        widget.setObjectName("button_001#tag")
        window.register_widget(widget)
        self.assertIn(widget, window.widgets)


class TestMainWindowStyleEdgeCases(QtBaseTestCase):
    """Edge case tests for stylesheet handling."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_empty_stylesheet(self):
        """Should handle empty stylesheet."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.setStyleSheet("")
        self.assertEqual(window.styleSheet(), "")

    def test_complex_stylesheet(self):
        """Should handle complex stylesheet."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        complex_style = """
            QMainWindow { background: #333; }
            QPushButton { padding: 10px; border-radius: 5px; }
            QPushButton:hover { background: #555; }
        """
        window.setStyleSheet(complex_style)
        self.assertIn("QMainWindow", window.styleSheet())


class TestMainWindowDeferredEdgeCases(QtBaseTestCase):
    """Edge case tests for deferred execution."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_empty_deferred_queue(self):
        """Should handle empty deferred queue."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        window.trigger_deferred()  # Should not raise

    def test_exception_in_deferred_method(self):
        """Should handle exception in deferred method."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))

        def raising_method():
            raise ValueError("test error")

        window._deferred[0] = [raising_method]
        # Should handle exception gracefully
        try:
            window.trigger_deferred()
        except ValueError:
            pass  # Expected behavior - exception propagates


class TestEventFilterNoDuplicate(QtBaseTestCase):
    """Regression tests for MainWindow.eventFilter.

    Bug: Two identical eventFilter definitions existed in MainWindow.
    The first (correct) version guards with `watched is self`; the second
    (shadowing) version omitted this guard. The second was removed.
    Fixed: 2026-03-01
    """

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_event_filter_only_defined_once(self):
        """MainWindow should have exactly one eventFilter definition (no shadowing)."""
        import inspect
        from uitk.widgets.mainWindow import MainWindow

        source = inspect.getsource(MainWindow)
        count = source.count("def eventFilter(")
        self.assertEqual(
            count,
            1,
            f"Expected exactly 1 eventFilter definition, found {count} (duplicate shadowing bug).",
        )

    def test_event_filter_guards_watched_is_self(self):
        """eventFilter should only handle ChildPolished when watched is self."""
        import inspect
        from uitk.widgets.mainWindow import MainWindow

        source = inspect.getsource(MainWindow.eventFilter)
        self.assertIn(
            "watched is self",
            source,
            "eventFilter must guard with 'watched is self' to avoid processing events from other objects.",
        )

    def test_event_filter_registers_child_on_polish(self):
        """eventFilter should register a new child widget when ChildPolished fires."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        child = QtWidgets.QPushButton("Dynamic")
        child.setObjectName("dynamicBtn")
        child.setParent(central)

        # Simulate ChildPolished event with watched=window (self)
        event = QtCore.QChildEvent(QtCore.QEvent.ChildPolished, child)
        window.eventFilter(window, event)
        self.assertIn(child, window.widgets)

    def test_event_filter_ignores_other_watched_objects(self):
        """eventFilter should NOT register children when watched is not self."""
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("TestWindow", self.sb))
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)

        child = QtWidgets.QPushButton("Other")
        child.setObjectName("otherBtn")
        child.setParent(central)

        other_widget = QtWidgets.QWidget()
        event = QtCore.QChildEvent(QtCore.QEvent.ChildPolished, child)
        window.eventFilter(other_widget, event)
        self.assertNotIn(child, window.widgets)


class TestSettingsManagerBranch(QtBaseTestCase):
    """Regression tests for SettingsManager.branch.

    Bug: Two identical branch() definitions existed in SettingsManager.
    The first uses _ns_key() (DRY), the second inlined the same logic.
    The second was removed.
    Fixed: 2026-03-01
    """

    def test_branch_only_defined_once(self):
        """SettingsManager should have exactly one branch definition."""
        import inspect
        from uitk.managers.settings_manager import SettingsManager

        source = inspect.getsource(SettingsManager)
        count = source.count("def branch(")
        self.assertEqual(
            count,
            1,
            f"Expected exactly 1 branch definition, found {count} (duplicate shadowing bug).",
        )

    def test_branch_returns_settings_manager(self):
        """branch() should return a new SettingsManager instance."""
        from uitk.managers.settings_manager import SettingsManager

        parent = SettingsManager(org="test_org", app="test_app")
        child = parent.branch("child_ns")
        self.assertIsInstance(child, SettingsManager)

    def test_branch_uses_sub_namespace(self):
        """branch() should create a sub-namespace under the parent."""
        from uitk.managers.settings_manager import SettingsManager

        parent = SettingsManager(org="test_org", app="test_app", namespace="root")
        child = parent.branch("sub")
        self.assertEqual(child.namespace, "root/sub")

    def test_branch_from_no_namespace(self):
        """branch() from a manager with no namespace should use the branch name directly."""
        from uitk.managers.settings_manager import SettingsManager

        parent = SettingsManager(org="test_org", app="test_app")
        child = parent.branch("top")
        self.assertEqual(child.namespace, "top")

    def test_branch_shares_qsettings(self):
        """branch() should share the same QSettings backend."""
        from uitk.managers.settings_manager import SettingsManager

        parent = SettingsManager(org="test_org", app="test_app")
        child = parent.branch("child_ns")
        self.assertIs(child.settings, parent.settings)


class TestSyncWidgetValues(QtBaseTestCase):
    """Regression tests for MainWindow.sync_widget_values via get_ui_relatives.

    Bug: UIs sharing the same base name but with divergent tag paths
    (e.g. 'main#startmenu' and 'main#lower#submenu') were not found as
    relatives because get_ui_relatives relied on strict hierarchical
    prefix-matching.  Changed to base-name + tag-depth matching.
    Fixed: 2026-03-01
    """

    def setUp(self):
        super().setUp()
        from collections import namedtuple
        from uitk.switchboard import Switchboard
        from uitk.widgets.mainWindow import MainWindow
        from uitk.managers.settings_manager import SettingsManager

        self.SettingsManager = SettingsManager

        self.sb = Switchboard(ui_source=None)
        UiEntry = namedtuple("Ui", ["filename", "filepath"])

        self.sb.registry.ui_registry.named_tuples.extend(
            [
                UiEntry("sync_test", "/fake/sync_test.ui"),
                UiEntry("sync_test#submenu", "/fake/sync_test#submenu.ui"),
                UiEntry("sync_test#startmenu", "/fake/sync_test#startmenu.ui"),
                UiEntry("sync_test#lower#submenu", "/fake/sync_test#lower#submenu.ui"),
            ]
        )

        # Simple pair: sync_test <-> sync_test#submenu
        self.ui_base = self.track_widget(
            MainWindow(
                "sync_test",
                self.sb,
                settings=SettingsManager(org="test_sync_mw", app="base"),
            )
        )
        self.ui_sub = self.track_widget(
            MainWindow(
                "sync_test#submenu",
                self.sb,
                settings=SettingsManager(org="test_sync_mw", app="sub"),
            )
        )
        # Divergent pair: sync_test#startmenu <-> sync_test#lower#submenu
        self.ui_start = self.track_widget(
            MainWindow(
                "sync_test#startmenu",
                self.sb,
                settings=SettingsManager(org="test_sync_mw", app="start"),
            )
        )
        self.ui_lower = self.track_widget(
            MainWindow(
                "sync_test#lower#submenu",
                self.sb,
                settings=SettingsManager(org="test_sync_mw", app="lower"),
            )
        )

        self.sb.loaded_ui["sync_test"] = self.ui_base
        self.sb.loaded_ui["sync_test#submenu"] = self.ui_sub
        self.sb.loaded_ui["sync_test#startmenu"] = self.ui_start
        self.sb.loaded_ui["sync_test#lower#submenu"] = self.ui_lower

        # Create matching checkboxes on every UI
        for ui in (self.ui_base, self.ui_sub, self.ui_start, self.ui_lower):
            c = QtWidgets.QWidget()
            ui.setCentralWidget(c)
            chk = QtWidgets.QCheckBox("toggle")
            chk.setObjectName("chk_sync")
            chk.setParent(c)
            ui.register_widget(chk)

    def tearDown(self):
        for ui in (self.ui_base, self.ui_sub, self.ui_start, self.ui_lower):
            ui.close()
        for app_name in ("base", "sub", "start", "lower"):
            self.SettingsManager(org="test_sync_mw", app=app_name).clear()
        super().tearDown()

    # --- simple pair ---
    def test_sync_base_to_submenu(self):
        """Value change on base UI should propagate to #submenu."""
        self.ui_base.chk_sync.setChecked(True)
        self.assertTrue(self.ui_sub.chk_sync.isChecked())

    def test_sync_submenu_to_base(self):
        """Value change on #submenu should propagate to base UI."""
        self.ui_sub.chk_sync.setChecked(True)
        self.assertTrue(self.ui_base.chk_sync.isChecked())

    # --- divergent pair ---
    def test_sync_startmenu_to_lower_submenu(self):
        """Value change on #startmenu should propagate to #lower#submenu."""
        self.ui_start.chk_sync.setChecked(True)
        self.assertTrue(
            self.ui_lower.chk_sync.isChecked(),
            "Divergent-path UIs sharing same base name must sync",
        )

    def test_sync_lower_submenu_to_startmenu(self):
        """Value change on #lower#submenu should propagate to #startmenu."""
        self.ui_lower.chk_sync.setChecked(True)
        self.assertTrue(
            self.ui_start.chk_sync.isChecked(),
            "Divergent-path UIs sharing same base name must sync",
        )

    # --- relatives API ---
    def test_get_relatives_finds_divergent_paths(self):
        """get_ui_relatives must find UIs with divergent tags but same base."""
        relatives = self.sb.get_ui_relatives(
            self.ui_start, upstream=True, downstream=True
        )
        names = {r.objectName() for r in relatives}
        self.assertIn(
            "sync_test#lower#submenu",
            names,
            "Divergent-path relative not found",
        )

    def test_get_relatives_excludes_self(self):
        """get_ui_relatives must not include the target UI itself."""
        relatives = self.sb.get_ui_relatives(
            self.ui_start, upstream=True, downstream=True
        )
        names = {r.objectName() for r in relatives}
        self.assertNotIn("sync_test#startmenu", names)


class TestMainWindowGeometryPinned(QtBaseTestCase):
    """Tests for geometry persistence when window is pinned (never hidden)."""

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_pinned_window_saves_geometry_on_resize(self):
        """Pinned window should save geometry on resize even without hide.

        Bug: save_window_geometry() only ran in hideEvent/closeEvent. Pinned
        windows block setVisible(False) and request_hide(), so the geometry
        was never persisted. If the session ended without an explicit hide
        (e.g. Maya shutdown), the next session had no stored geometry and
        adjustSize() produced a small window.
        Fixed: 2026-04-01
        """
        from uitk.widgets.mainWindow import MainWindow

        name = "TestPinnedGeom"

        # --- Session 1: show, pin, resize (NO hide) ---
        window1 = self.track_widget(
            MainWindow(name, self.sb, central_widget=QtWidgets.QWidget())
        )
        window1.clear_saved_geometry()
        window1.show()
        QtWidgets.QApplication.processEvents()

        window1.set_pinned(True)
        window1.resize(600, 450)
        QtWidgets.QApplication.processEvents()

        # Wait for the debounce timer (500ms) to fire and save geometry
        from qtpy.QtTest import QTest

        QTest.qWait(700)
        QtWidgets.QApplication.processEvents()

        # Verify hide is blocked by pin
        window1.setVisible(False)
        self.assertTrue(window1.isVisible(), "Pin should block hide")

        # Destroy without hiding (simulates Maya crash / process exit)
        # Do NOT call hide — that would trigger the old save path
        saved_geometry = window1.settings.getByteArray("window_geometry")
        self.assertIsNotNone(
            saved_geometry,
            "Geometry should be saved on resize even when pinned",
        )

        # --- Session 2: new window restores the pinned session's size ---
        window2 = self.track_widget(
            MainWindow(name, self.sb, central_widget=QtWidgets.QWidget())
        )
        window2.show()
        QtWidgets.QApplication.processEvents()

        self.assertEqual(window2.width(), 600)
        self.assertEqual(window2.height(), 450)

        # Cleanup
        window2.clear_saved_geometry()

    def test_a_closed_window_saves_no_more(self):
        """Bug: a window closed within the debounce saved again when the timer
        ran out, over the size a newer window of its name had saved.
        Fixed: 2026-12-31"""
        from uitk.widgets.mainWindow import MainWindow

        sizes = ((400, 300), (600, 450))
        for ends in ("close", "hide"):
            with self.subTest(ends):
                for size in sizes:
                    window = self.track_widget(
                        MainWindow("TestClosedGeom", self.sb, central_widget=QtWidgets.QWidget())
                    )
                    window.show()
                    QtWidgets.QApplication.processEvents()
                    window.resize(*size)
                    QtWidgets.QApplication.processEvents()
                    getattr(window, ends)()
                    self.assertFalse(window._geometry_save_timer.isActive())
                window.clear_saved_geometry()


class TestStateLoadFiresConnectedSlots(QtBaseTestCase):
    """Regression: state.load() must fire connected slots so controllers
    that track selection via currentTextChanged/currentIndexChanged etc.
    get their internal state updated during session restore.

    Bug: init_slot() wraps _perform_state_init in widget.blockSignals(True),
    so even though block_signals_on_restore defaults to False, the outer
    block suppressed signal emission during setCurrentIndex. Result:
    the combo UI showed the restored value but connected slots never ran.
    Fixed: 2026-05-01
    """

    def setUp(self):
        super().setUp()
        from uitk.switchboard import Switchboard
        from uitk.widgets.mainWindow import MainWindow
        from uitk.managers.settings_manager import SettingsManager
        from collections import namedtuple

        self.SettingsManager = SettingsManager
        self.sb = Switchboard(ui_source=None)
        UiEntry = namedtuple("Ui", ["filename", "filepath"])
        self.sb.registry.ui_registry.named_tuples.append(
            UiEntry("state_fire_test", "/fake/state_fire_test.ui")
        )
        self.ui = self.track_widget(
            MainWindow(
                "state_fire_test",
                self.sb,
                settings=SettingsManager(org="test_state_fire", app="main"),
                central_widget=QtWidgets.QWidget(),
            )
        )
        self.sb.loaded_ui["state_fire_test"] = self.ui

    def tearDown(self):
        self.ui.close()
        self.SettingsManager(org="test_state_fire", app="main").clear()
        super().tearDown()

    def test_combo_slot_fires_during_state_restore(self):
        """state.load() via setCurrentIndex must invoke connected slots."""
        cmb = QtWidgets.QComboBox()
        cmb.setObjectName("cmb_fire_test")
        cmb.setParent(self.ui.centralWidget())
        cmb.addItems(["alpha", "beta", "gamma"])
        cmb.setCurrentIndex(0)
        self.ui.register_widget(cmb)
        cmb.restore_state = True

        # Save index 2 (gamma) to QSettings
        self.ui.state.save(cmb, 2)

        # Track slot invocation
        received = []
        cmb.currentTextChanged.connect(lambda s: received.append(s))

        # Simulate the init_slot outer blockSignals(True) wrap
        cmb.blockSignals(True)
        try:
            self.ui.state.load(cmb)
        finally:
            cmb.blockSignals(False)

        self.assertEqual(cmb.currentIndex(), 2, "Value must be restored")
        self.assertEqual(cmb.currentText(), "gamma")
        self.assertEqual(
            received,
            ["gamma"],
            "Connected slot must fire during state restore even "
            "when widget signals are externally blocked",
        )

    def test_block_signals_on_restore_true_suppresses_slot(self):
        """When block_signals_on_restore=True, connected slots must NOT fire."""
        cmb = QtWidgets.QComboBox()
        cmb.setObjectName("cmb_block_test")
        cmb.setParent(self.ui.centralWidget())
        cmb.addItems(["alpha", "beta", "gamma"])
        cmb.setCurrentIndex(0)
        self.ui.register_widget(cmb)
        cmb.restore_state = True
        cmb.block_signals_on_restore = True

        self.ui.state.save(cmb, 2)

        received = []
        cmb.currentTextChanged.connect(lambda s: received.append(s))

        self.ui.state.load(cmb)

        self.assertEqual(cmb.currentIndex(), 2, "Value must still be restored")
        self.assertEqual(
            received, [], "Slot must NOT fire when block_signals_on_restore=True"
        )

    def test_apply_preserves_outer_blocked_state(self):
        """apply() must restore the original signalsBlocked state after finishing."""
        cmb = QtWidgets.QComboBox()
        cmb.setObjectName("cmb_preserve_test")
        cmb.setParent(self.ui.centralWidget())
        cmb.addItems(["alpha", "beta"])
        self.ui.register_widget(cmb)
        cmb.restore_state = True

        cmb.blockSignals(True)
        self.assertTrue(cmb.signalsBlocked())
        self.ui.state.apply(cmb, 1)
        self.assertTrue(cmb.signalsBlocked(), "Outer blocked state must be preserved")
        cmb.blockSignals(False)

    def test_reset_all_does_not_leak_block_signals_attribute(self):
        """reset_all must not leave block_signals_on_restore=True on widgets
        that never had the attribute (module default is False)."""
        cmb = QtWidgets.QComboBox()
        cmb.setObjectName("cmb_reset_leak_test")
        cmb.setParent(self.ui.centralWidget())
        cmb.addItems(["alpha", "beta"])
        self.ui.register_widget(cmb)
        cmb.restore_state = True

        # Capture default, then change value
        self.ui.state.capture_default(cmb)
        cmb.setCurrentIndex(1)

        # Before reset: attribute not set (so getattr returns module default False)
        self.assertFalse(getattr(cmb, "block_signals_on_restore", False))

        self.ui.state.reset_all()

        # After reset: attribute still effectively False
        self.assertFalse(
            getattr(cmb, "block_signals_on_restore", False),
            "reset_all must not leave block_signals_on_restore=True on widgets "
            "that never had it set",
        )


class TestRunWhenReady(QtBaseTestCase):
    """``MainWindow.run_when_ready`` defers a callback until the UI's children
    are registered (first show), or runs it immediately if already shown.

    Backs the extapps panels' cross-widget setup: a slot ``__init__`` can run
    before its child widgets exist, so wiring that spans widgets is routed here.
    """

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def test_defers_until_first_show(self):
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("RWR", self.sb))
        calls = []
        window.run_when_ready(lambda: calls.append(1))
        self.assertEqual(calls, [], "callback must not run before first show")
        window.show()
        self._drain_qt_events()
        self.assertEqual(calls, [1], "callback must run once on first show")

    def test_runs_immediately_when_already_initialized(self):
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(MainWindow("RWR2", self.sb))
        window.show()
        self._drain_qt_events()
        self.assertTrue(window.is_initialized)
        calls = []
        window.run_when_ready(lambda: calls.append(1))
        self.assertEqual(
            calls, [1], "callback must run immediately once the UI is shown"
        )

    @staticmethod
    def _two_pages():
        """Two fixed 40px pages, as a panel whose wiring shows one of them."""
        w = QtWidgets.QWidget()
        lyt = QtWidgets.QVBoxLayout(w)
        lyt.setContentsMargins(0, 0, 0, 0)
        lyt.setSpacing(0)
        for name in ("page_a", "page_b"):
            label = QtWidgets.QLabel(name, objectName=name)
            label.setFixedHeight(40)
            lyt.addWidget(label)
        return w

    def _show_hiding_page_b(self, window):
        """Show *window*, its first-show wiring hiding page_b (a picker binding
        its pages: the File Converter's From)."""
        page_b = window.centralWidget().findChild(QtWidgets.QLabel, "page_b")
        window.run_when_ready(lambda: page_b.setVisible(False))
        window.show()
        self._drain_qt_events()

    def test_first_show_fits_what_the_wiring_leaves(self):
        """The first show sizes the window for the content its first-show
        wiring leaves showing, not the content before it.

        Bug: a page hidden by the wiring left the window at the height of
        both pages (the File Converter opened stretched) until the footer's
        grip was pressed.
        """
        from uitk.widgets.mainWindow import MainWindow

        window = self.track_widget(
            MainWindow("RWRFit", self.sb, central_widget=self._two_pages())
        )
        window.clear_saved_geometry()
        self._show_hiding_page_b(window)

        self.assertLessEqual(window.height(), 44, f"height={window.height()}")
        window.clear_saved_geometry()

    def test_restored_size_is_held_to_what_the_wiring_leaves(self):
        """A restored size is clamped to the content the first-show wiring
        leaves: fixed rows that hid take their height with them, from the
        first show, not the first grip press."""
        from uitk.widgets.mainWindow import MainWindow

        name = "RWRRestored"
        seeder = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._two_pages())
        )
        seeder.clear_saved_geometry()
        seeder.show()
        self._drain_qt_events()
        seeder.resize(300, 80)  # both pages, as the last session closed
        self._drain_qt_events()
        seeder.hide()  # saves 300x80
        self._drain_qt_events()

        window = self.track_widget(
            MainWindow(name, self.sb, central_widget=self._two_pages())
        )
        self._show_hiding_page_b(window)

        self.assertEqual(window.width(), 300)
        self.assertLessEqual(window.height(), 44, f"height={window.height()}")
        self.assertLessEqual(window.maximumHeight(), 44, "the content's max is locked")
        window.clear_saved_geometry()


class TestRequestHideTapToPin(QtBaseTestCase):
    """``request_hide`` gives an opted-in header first refusal on the request.

    Feature: one activation key covers both intents. Keep holding it and the
    release dismisses the window it opened (peek); let go right after the
    window appears and the window pins open instead (open-to-use). The split
    is timing only -- how long the window had been visible when the hide
    request landed -- because the key state is not observable from the window.
    Added: 2026-08-27
    """

    def setUp(self):
        super().setUp()
        self.sb = MockSwitchboard()

    def _window(self, **header_kwargs):
        """A shown MainWindow whose header carries a pin button."""
        from uitk.widgets.mainWindow import MainWindow
        from uitk.widgets.header import Header

        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        header = Header(config_buttons=["pin"], **header_kwargs)
        header.setObjectName("header")
        layout.addWidget(header)

        window = self.track_widget(
            MainWindow("TapToPin", self.sb, central_widget=central)
        )
        window.show()
        QtWidgets.QApplication.processEvents()
        return window, header

    def test_tap_pins_instead_of_hiding(self):
        """The feature: a hide arriving on the heels of the show keeps the
        window, pinned."""
        window, header = self._window(pin_on_tap=True)
        self.assertFalse(window.request_hide(), "the request must be refused")
        self.assertTrue(window.pinned)
        self.assertTrue(header.pinned, "the pin button must show the new state")
        self.assertTrue(window.isVisible())

    def test_hold_still_hides(self):
        """Past the window, the same request dismisses as it always has."""
        from qtpy.QtTest import QTest
        from uitk.widgets.header import Header

        window, _ = self._window(pin_on_tap=True)
        QTest.qWait(Header.PIN_ON_TAP_MS + 50)
        self.assertTrue(window.request_hide())
        self.assertFalse(window.pinned)
        self.assertFalse(window.isVisible())

    def test_opt_out_hides_immediately(self):
        """Off (the default): timing is irrelevant, every request dismisses."""
        window, _ = self._window(pin_on_tap=False)
        self.assertTrue(window.request_hide())
        self.assertFalse(window.isVisible())

    def test_second_request_is_a_no_op(self):
        """Both auto-hide paths fire per key release (the lifecycle signal and
        the marking menu's own sweep); the pin absorbs the follow-up."""
        window, _ = self._window(pin_on_tap=True)
        window.request_hide()
        self.assertFalse(window.request_hide())
        self.assertTrue(window.isVisible())

    def test_never_shown_window_is_not_a_tap(self):
        """No show, no clock -- a hide request must not pin a window that was
        never on screen."""
        from uitk.widgets.mainWindow import MainWindow
        from uitk.widgets.header import Header

        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        header = Header(config_buttons=["pin"], pin_on_tap=True)
        header.setObjectName("header")
        layout.addWidget(header)
        window = self.track_widget(
            MainWindow("TapToPinUnshown", self.sb, central_widget=central)
        )
        self.assertEqual(window.visible_duration_ms(), -1)
        self.assertFalse(header.claim_hide_as_tap(window.visible_duration_ms()))

    def test_reshow_restarts_the_clock(self):
        """A window hidden and re-shown gets a fresh tap window -- otherwise
        only the first launch of a session could be kept."""
        from qtpy.QtTest import QTest
        from uitk.widgets.header import Header

        window, _ = self._window(pin_on_tap=True)
        QTest.qWait(Header.PIN_ON_TAP_MS + 50)
        self.assertTrue(window.request_hide())
        window.show()
        QtWidgets.QApplication.processEvents()
        self.assertFalse(window.request_hide())
        self.assertTrue(window.pinned)


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
