# !/usr/bin/python
# coding=utf-8
"""Unit tests for Header widget.

This module tests the Header widget functionality including:
- Header creation and configuration
- Button configuration
- Pin/unpin functionality
- Dragging behavior
- Menu integration
- Title text management

Run standalone: python -m tests.test_header
"""

import unittest
from unittest.mock import MagicMock, patch

from conftest import QtBaseTestCase, setup_qt_application

# Ensure QApplication exists before importing Qt widgets
app = setup_qt_application()

from qtpy import QtWidgets, QtCore, QtGui, QtTest

from uitk.managers.icon_manager import IconManager
from uitk.widgets._layout_items import _LayoutItems
from uitk.widgets.header import Header, _DragRescaleGuard


def _enter_event():
    """A real hover event, valid on both bindings.

    Qt6 types ``enterEvent`` as taking a ``QEnterEvent`` (a bare
    ``QEvent(Enter)`` is a TypeError there); Qt5 types it as ``QEvent``, which
    ``QEnterEvent`` satisfies by inheritance.
    """
    pos = QtCore.QPointF(1, 1)
    return QtGui.QEnterEvent(pos, pos, pos)


def _pin_header(case, show=False, **kwargs):
    """A frameless window whose header carries a pin button.

    The fixture every pin-behavior class needs: the button has to exist for
    the pin paths to run at all, and the frameless flag keeps the header from
    auto-hiding behind an OS title bar. Pass ``show=True`` when the test reads
    a shown-only outcome (hover styling, ``isVisible`` after a dismissal).
    """
    window = case.track_widget(QtWidgets.QWidget())
    window.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
    layout = QtWidgets.QVBoxLayout(window)
    header = Header(parent=window, config_buttons=["pin"], **kwargs)
    layout.addWidget(header)
    if show:
        window.show()
        QtWidgets.QApplication.processEvents()
    return window, header


class TestHeaderCreation(QtBaseTestCase):
    """Tests for Header creation and initialization."""

    def test_creates_header_with_defaults(self):
        """Should create header with default settings."""
        header = self.track_widget(Header())
        self.assertIsNotNone(header)
        self.assertFalse(header.pinned)

    def test_creates_header_with_parent(self):
        """Should create header with parent widget."""
        parent = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(Header(parent=parent))
        self.assertEqual(header.parent(), parent)

    def test_creates_header_with_title(self):
        """Should create header with title via kwargs."""
        header = self.track_widget(Header(setTitle="My Title"))
        self.assertEqual(header.title(), "My Title")

    def test_has_container_layout(self):
        """Should have container layout for buttons."""
        header = self.track_widget(Header())
        self.assertIsNotNone(header.container_layout)
        self.assertIsInstance(header.container_layout, QtWidgets.QHBoxLayout)

    def test_has_open_hand_cursor(self):
        """Should have open hand cursor for dragging."""
        header = self.track_widget(Header())
        self.assertEqual(header.cursor().shape(), QtCore.Qt.OpenHandCursor)

    def test_has_fixed_height(self):
        """Should have fixed height of 19 pixels."""
        header = self.track_widget(Header())
        self.assertEqual(header.height(), 19)

    def test_has_bold_font(self):
        """Should have bold font."""
        header = self.track_widget(Header())
        self.assertTrue(header.font().bold())


class TestHeaderButtons(QtBaseTestCase):
    """Tests for Header button configuration."""

    def test_buttons_dict_empty_by_default(self):
        """Should have empty buttons dict when no buttons configured."""
        header = self.track_widget(Header())
        self.assertEqual(header.buttons, {})

    def test_config_buttons_adds_pin_button(self):
        """Should add pin button when configured."""
        header = self.track_widget(Header(config_buttons=["pin"]))
        self.assertIn("pin", header.buttons)

    def test_config_buttons_adds_multiple_buttons(self):
        """Should add multiple buttons when configured."""
        header = self.track_widget(Header(config_buttons=["menu", "pin"]))
        self.assertIn("menu", header.buttons)
        self.assertIn("pin", header.buttons)

    def test_a_header_carries_one_dismissal_button(self):
        """Pin and hide both dismiss the window: asked for both, a header keeps
        the first named, wherever they sit and however they are passed."""
        for asked, kept, dropped in (
            (("refresh", "menu", "collapse", "pin", "hide"), "pin", "hide"),
            (("hide", "menu", "pin"), "hide", "pin"),
        ):
            header = self.track_widget(Header(config_buttons=list(asked)))
            self.assertIn(kept, header.buttons, asked)
            self.assertNotIn(dropped, header.buttons, asked)
            self.assertEqual(
                list(header.buttons), [b for b in asked if b != dropped], asked
            )
            header.setConfigButtons(" ".join(asked))  # the Designer path too
            self.assertNotIn(dropped, header.buttons, asked)

    def test_config_buttons_ignores_unknown(self):
        """Should ignore unknown button names."""
        header = self.track_widget(Header(config_buttons=["unknown"]))
        self.assertNotIn("unknown", header.buttons)

    def test_has_buttons_returns_false_when_empty(self):
        """Should return False when no buttons exist."""
        header = self.track_widget(Header())
        self.assertFalse(header.has_buttons())

    def test_has_buttons_returns_true_when_buttons_exist(self):
        """Should return True when buttons exist."""
        header = self.track_widget(Header(config_buttons=["pin"]))
        self.assertTrue(header.has_buttons())

    def test_has_buttons_checks_specific_type(self):
        """Should check for specific button type."""
        header = self.track_widget(Header(config_buttons=["pin"]))
        self.assertTrue(header.has_buttons("pin"))
        self.assertFalse(header.has_buttons("hide"))

    def test_has_buttons_checks_list_of_types(self):
        """Should check for list of button types."""
        header = self.track_widget(Header(config_buttons=["pin"]))
        self.assertTrue(header.has_buttons(["pin", "hide"]))
        self.assertFalse(header.has_buttons(["hide", "menu"]))


class TestHeaderCreateButton(QtBaseTestCase):
    """Tests for Header create_button method."""

    def test_create_button_returns_push_button(self):
        """Should create QPushButton."""
        header = self.track_widget(Header())
        button = header.create_button("radio_off.svg", lambda: None)
        self.assertIsInstance(button, QtWidgets.QPushButton)

    def test_create_button_sets_object_name(self):
        """Should set object name when provided."""
        header = self.track_widget(Header())
        button = header.create_button(
            "radio_off.svg", lambda: None, button_type="test_button"
        )
        self.assertEqual(button.objectName(), "hdr_test_button")

    def test_create_button_has_arrow_cursor(self):
        """Should have arrow cursor on button."""
        header = self.track_widget(Header())
        button = header.create_button("radio_off.svg", lambda: None)
        self.assertEqual(button.cursor().shape(), QtCore.Qt.ArrowCursor)

    def test_create_button_connects_callback(self):
        """Should connect callback to clicked signal."""
        header = self.track_widget(Header())
        callback_called = []
        button = header.create_button(
            "radio_off.svg", lambda: callback_called.append(True)
        )
        button.click()
        self.assertTrue(callback_called)


class TestHeaderPinning(QtBaseTestCase):
    """Tests for Header pin/unpin functionality."""

    def test_pinned_default_false(self):
        """Should default to unpinned state."""
        header = self.track_widget(Header())
        self.assertFalse(header.pinned)

    def test_toggle_pin_changes_state(self):
        """Should toggle pinned state."""
        # Create header with a window parent to avoid errors
        window = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(
            Header(parent=window, config_buttons=["pin"], pin_on_drag_only=False)
        )
        initial_state = header.pinned
        header.toggle_pin()
        self.assertNotEqual(header.pinned, initial_state)

    def test_toggle_pin_emits_signal(self):
        """Should emit toggled signal when pin state changes."""
        window = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(
            Header(parent=window, config_buttons=["pin"], pin_on_drag_only=False)
        )
        signal_received = []
        header.toggled.connect(lambda state: signal_received.append(state))
        header.toggle_pin()
        self.assertEqual(len(signal_received), 1)

    def test_reset_pin_state_unpins(self):
        """Should reset to unpinned state."""
        window = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(Header(parent=window, config_buttons=["pin"]))
        header.pinned = True
        header.reset_pin_state()
        self.assertFalse(header.pinned)

    def test_reset_pin_state_emits_signal(self):
        """Should emit toggled signal when reset."""
        window = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(Header(parent=window, config_buttons=["pin"]))
        header.pinned = True
        signal_received = []
        header.toggled.connect(lambda state: signal_received.append(state))
        header.reset_pin_state()
        self.assertIn(False, signal_received)


class TestHeaderPinClickHides(QtBaseTestCase):
    """``pin_on_drag_only``: the pin button acts as a one-click hide.

    Feature: a click dismisses the window in either pin state (pinning is
    reached by dragging the header instead), and hover advertises that — the
    ``pinHides`` property drives the red QSS background, and while unpinned
    the icon swaps to the close glyph so the button reads as what it does.
    Added: 2026-07-29
    """

    def _window(self, **kwargs):
        return _pin_header(self, show=True, **kwargs)

    @staticmethod
    def _icon_name(button):
        info = IconManager.registered_info(button)
        return info["name"] if info else None

    # ── Click behavior ────────────────────────────────────────────────────

    def test_click_hides_window_without_pinning(self):
        """The whole point: one click dismisses, instead of pin-then-unpin."""
        window, header = self._window(pin_on_drag_only=True)
        header.buttons["pin"].click()
        self.assertFalse(header.pinned)
        self.assertFalse(window.isVisible())

    def test_pinned_click_unpins_and_hides(self):
        """Clicking a pinned button also dismisses (what the red hover means)."""
        window, header = self._window(pin_on_drag_only=True)
        header._set_pin_state(True)
        header.buttons["pin"].click()
        self.assertFalse(header.pinned)
        self.assertFalse(window.isVisible())

    def test_click_pins_in_classic_mode(self):
        """Classic mode is untouched: click pins, window stays up.

        Explicit ``False`` — the class-level default may have been flipped
        by a Switchboard-creating test earlier in the process.
        """
        window, header = self._window(pin_on_drag_only=False)
        header.buttons["pin"].click()
        self.assertTrue(header.pinned)
        self.assertTrue(window.isVisible())

    def test_drag_still_pins(self):
        """Dragging the header is the way to pin in click-to-hide mode."""
        window, header = self._window(pin_on_drag_only=True)

        # The 6-arg form (local + global/screen point) is the one both
        # bindings accept AND the only one that carries a global position —
        # the header's drag math reads globalPos(). Build and deliver one
        # event at a time: Qt6 pools mouse-event allocations, so holding two
        # at once aliases them onto the same underlying object.
        def _mouse(kind, x, y, button):
            return QtGui.QMouseEvent(
                kind,
                QtCore.QPointF(x, y),
                QtCore.QPointF(x, y),
                button,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )

        header.mousePressEvent(
            _mouse(QtCore.QEvent.MouseButtonPress, 0, 0, QtCore.Qt.LeftButton)
        )
        header.mouseMoveEvent(
            _mouse(QtCore.QEvent.MouseMove, 20, 20, QtCore.Qt.NoButton)
        )
        self.assertTrue(header.pinned)
        self.assertTrue(window.isVisible())

    def test_on_native_wayland_the_compositor_moves_the_window(self):
        """Wayland ignores a client's ``move()`` of its top-level, so a
        frameless uitk window could not be dragged at all: the drag goes to
        the compositor (``startSystemMove``), which owns the pointer until the
        release -- the drag state ends at once, and the drag still pins."""
        from uitk._bootstrap import Bootstrap

        window, header = self._window(pin_on_drag_only=True)
        handed = []

        def _mouse(kind, x, y, button):
            return QtGui.QMouseEvent(
                kind,
                QtCore.QPointF(x, y),
                QtCore.QPointF(x, y),
                button,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )

        start = window.pos()
        with (
            patch.object(Bootstrap, "positions_windows", return_value=False),
            patch.object(
                QtGui.QWindow,
                "startSystemMove",
                new=lambda handle: handed.append(handle) or True,
            ),
        ):
            header.mousePressEvent(
                _mouse(QtCore.QEvent.MouseButtonPress, 0, 0, QtCore.Qt.LeftButton)
            )
            header.mouseMoveEvent(
                _mouse(QtCore.QEvent.MouseMove, 20, 20, QtCore.Qt.NoButton)
            )
        self.assertEqual(handed, [window.windowHandle()])
        self.assertEqual(window.pos(), start)  # no client-side move
        self.assertFalse(header._dragging)
        self.assertTrue(header.pinned)

    # ── Hover affordance ──────────────────────────────────────────────────

    def test_hover_shows_close_icon_while_unpinned(self):
        window, header = self._window(pin_on_drag_only=True)
        button = header.buttons["pin"]
        QtWidgets.QApplication.sendEvent(button, _enter_event())
        self.assertEqual(self._icon_name(button), "close")
        QtWidgets.QApplication.sendEvent(button, QtCore.QEvent(QtCore.QEvent.Leave))
        self.assertEqual(self._icon_name(button), "radio_off")

    def test_hover_keeps_pin_icon_while_pinned(self):
        """Pinned state stays readable — only the background turns red."""
        window, header = self._window(pin_on_drag_only=True)
        header._set_pin_state(True)
        button = header.buttons["pin"]
        QtWidgets.QApplication.sendEvent(button, _enter_event())
        self.assertEqual(self._icon_name(button), "radio")

    def test_hover_does_not_swap_icon_in_classic_mode(self):
        window, header = self._window(pin_on_drag_only=False)
        button = header.buttons["pin"]
        QtWidgets.QApplication.sendEvent(button, _enter_event())
        self.assertEqual(self._icon_name(button), "radio_off")

    # ── QSS hook / mode plumbing ──────────────────────────────────────────

    def test_qss_property_tracks_mode(self):
        """The stylesheet's red-hover rule keys on this property."""
        window, header = self._window(pin_on_drag_only=True)
        button = header.buttons["pin"]
        self.assertEqual(button.property("pinHides"), True)
        header.pin_on_drag_only = False
        self.assertEqual(button.property("pinHides"), False)

    def test_mode_flip_restores_icon(self):
        """Leaving the mode while hovered must not strand the close icon."""
        window, header = self._window(pin_on_drag_only=True)
        button = header.buttons["pin"]
        QtWidgets.QApplication.sendEvent(button, _enter_event())
        header.pin_on_drag_only = False
        self.assertEqual(self._icon_name(button), "radio_off")

    def test_mode_survives_config_buttons_rebuild(self):
        """A rebuilt pin button is a new QPushButton — it must re-adopt the mode."""
        window, header = self._window(pin_on_drag_only=True)
        header.config_buttons("menu", "collapse", "pin")
        button = header.buttons["pin"]
        self.assertEqual(button.property("pinHides"), True)
        QtWidgets.QApplication.sendEvent(button, _enter_event())
        self.assertEqual(self._icon_name(button), "close")


class _PinnedWindow(QtWidgets.QWidget):
    """The pin surface ``MainWindow`` offers its header: a pin with a change
    signal, and a ``hide()`` the pin vetoes."""

    on_pinned_changed = QtCore.Signal(bool)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        self._pinned = False

    @property
    def pinned(self):
        return self._pinned

    def set_pinned(self, value):
        self._pinned = bool(value)
        self.on_pinned_changed.emit(self._pinned)

    def setVisible(self, visible):
        if not visible and self._pinned:
            return
        super().setVisible(visible)


class TestHeaderWindowPin(QtBaseTestCase):
    """A header and its window agree on the pin, and the hide button always
    hides: a ``.ui`` header (laid out, never ``attach_to``-ed) was never told
    of a pin set on its window, so its hide skipped the unpin and the window
    vetoed the hide -- "the hide button will not hide the opened ui"."""

    def _window(self, buttons=("hide",)):
        window = self.track_widget(_PinnedWindow())
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window, config_buttons=list(buttons))
        layout.addWidget(header)
        window.show()
        QtWidgets.QApplication.processEvents()
        return window, header

    def test_a_laid_out_header_follows_its_windows_pin(self):
        window, header = self._window(buttons=("pin",))
        window.set_pinned(True)
        self.assertTrue(header.pinned)
        window.set_pinned(False)
        self.assertFalse(header.pinned)

    def test_hide_dismisses_a_window_pinned_behind_the_headers_back(self):
        window, header = self._window()
        window._pinned = True  # set with no signal: any desync at all
        header.buttons["hide"].click()
        self.assertFalse(window.pinned)
        self.assertFalse(window.isVisible())


class TestHeaderDrag(QtBaseTestCase):
    @staticmethod
    def _mouse(kind, x, y, button=QtCore.Qt.NoButton):
        return QtGui.QMouseEvent(
            kind,
            QtCore.QPointF(x, y),
            QtCore.QPointF(x, y),
            button,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

    def _drag(self, window, header):
        """Press and move far enough to start a drag."""
        window.resize(400, 300)
        QtWidgets.QApplication.processEvents()
        header.mousePressEvent(
            self._mouse(QtCore.QEvent.MouseButtonPress, 0, 0, QtCore.Qt.LeftButton)
        )
        header.mouseMoveEvent(self._mouse(QtCore.QEvent.MouseMove, 20, 20))

    @staticmethod
    def _rescale(window, size):
        """What the window system does as a dragged window crosses to a screen
        of another scale: a spontaneous resize, through the window's QWindow
        (a plain ``resize()`` is the app's own). Waits for it to arrive -- on
        X11 it comes back from the server some turns later, so a fixed few
        turns read the old size (and an undo test passed with nothing to
        undo) -- then settles the guard's undo and its round trip."""
        arrived = []

        class _Spy(QtCore.QObject):
            def eventFilter(self, obj, event):
                if event.type() == QtCore.QEvent.Resize and event.spontaneous():
                    arrived.append(event.size())
                return False

        spy = _Spy()
        window.installEventFilter(spy)
        try:
            window.windowHandle().resize(size)
            for _ in range(400):  # at most ~2 s
                if arrived:
                    break
                QtTest.QTest.qWait(5)
        finally:
            window.removeEventFilter(spy)
        assert arrived, "the window system never resized the window"
        QtTest.QTest.qWait(50)

    def _release(self, header):
        header.mouseReleaseEvent(
            self._mouse(QtCore.QEvent.MouseButtonRelease, 40, 40, QtCore.Qt.LeftButton)
        )

    def test_a_drag_undoes_the_window_systems_rescale(self):
        """Between monitors of different scale, Qt's logical coordinates have
        a gap; while the drag's ``move()`` steps crossed it the window flipped
        between the screens and was rescaled each time (x1.25 a step at
        100%/125%), so it grew on every drag. Undone during the drag, and for
        a rescale landing just after the release."""
        window, header = _pin_header(self, show=True)
        self._drag(window, header)
        self._rescale(window, QtCore.QSize(500, 375))
        self.assertEqual(window.size(), QtCore.QSize(400, 300))
        self._release(header)
        self._rescale(window, QtCore.QSize(320, 240))
        self.assertEqual(window.size(), QtCore.QSize(400, 300))

    def test_after_the_drag_the_window_system_sizes_it_again(self):
        window, header = _pin_header(self, show=True)
        self._drag(window, header)
        self._release(header)
        QtTest.QTest.qWait(_DragRescaleGuard.GRACE_MS + 100)
        self._rescale(window, QtCore.QSize(500, 375))
        self.assertEqual(window.size(), QtCore.QSize(500, 375))

    def test_the_apps_own_resize_mid_drag_is_kept(self):
        window, header = _pin_header(self, show=True)
        self._drag(window, header)
        window.resize(400, 450)
        self._rescale(window, QtCore.QSize(500, 560))
        self._release(header)
        self.assertEqual(window.size(), QtCore.QSize(400, 450))

    def test_a_maximized_window_is_left_to_the_window_system(self):
        window, header = _pin_header(self, show=True)
        self._drag(window, header)
        window.windowState = lambda: QtCore.Qt.WindowMaximized
        self._rescale(window, QtCore.QSize(500, 375))
        self._release(header)
        self.assertEqual(window.size(), QtCore.QSize(500, 375))


class TestHeaderPinClickDefault(QtBaseTestCase):
    """Headers left unconfigured follow the process-wide pin-click default.

    This is the channel that carries ``UiHandler.pin_click_hides`` to headers
    the handler never styles — Menu chrome (option-box menus, persistent
    mode) and .ui-embedded headers are all built without the kwarg.
    Added: 2026-07-29
    """

    def setUp(self):
        super().setUp()
        self._saved_default = Header._pin_on_drag_only_default

    def tearDown(self):
        Header.set_default_pin_on_drag_only(self._saved_default)
        super().tearDown()

    def _pin_header(self, **kwargs):
        return _pin_header(self, **kwargs)

    def test_unconfigured_header_follows_class_default(self):
        Header.set_default_pin_on_drag_only(True)
        _, header = self._pin_header()
        self.assertTrue(header.pin_on_drag_only)
        Header.set_default_pin_on_drag_only(False)
        self.assertFalse(header.pin_on_drag_only)

    def test_explicit_mode_wins_over_default(self):
        Header.set_default_pin_on_drag_only(True)
        _, header = self._pin_header(pin_on_drag_only=False)
        self.assertFalse(header.pin_on_drag_only)

    def test_assigning_none_refollows_default(self):
        Header.set_default_pin_on_drag_only(True)
        _, header = self._pin_header(pin_on_drag_only=False)
        header.pin_on_drag_only = None
        self.assertTrue(header.pin_on_drag_only)

    def test_default_flip_lands_visually_on_next_show(self):
        """A default-following header re-syncs its QSS hook when re-shown —
        the path an already-built option-box menu header takes."""
        Header.set_default_pin_on_drag_only(False)
        window, header = self._pin_header()
        window.show()
        QtWidgets.QApplication.processEvents()
        button = header.buttons["pin"]
        self.assertEqual(button.property("pinHides"), False)
        window.hide()
        Header.set_default_pin_on_drag_only(True)
        window.show()
        QtWidgets.QApplication.processEvents()
        self.assertEqual(button.property("pinHides"), True)

    def test_menu_chrome_header_follows_default(self):
        """The user-facing case: an option-box/persistent Menu builds its
        header with no mode kwarg — one click must dismiss it when the
        default is on."""
        from uitk.widgets.menu import Menu

        Header.set_default_pin_on_drag_only(True)
        menu = self.track_widget(Menu(add_header=True, add_footer=False))
        menu.add("QLabel", setText="item")
        menu.ensure_chrome()
        header = menu.header
        self.assertIsNotNone(header)
        self.assertTrue(header.pin_on_drag_only)
        menu.show()
        QtWidgets.QApplication.processEvents()
        self.assertTrue(menu.isVisible())
        header.buttons["pin"].click()
        self.assertFalse(header.pinned)
        self.assertFalse(menu.isVisible())


class TestHeaderTitle(QtBaseTestCase):
    """Tests for Header title methods."""

    def test_set_title_updates_text(self):
        """Should update text when title is set."""
        header = self.track_widget(Header())
        header.setTitle("New Title")
        self.assertEqual(header.title(), "New Title")

    def test_title_returns_text(self):
        """Should return current text."""
        header = self.track_widget(Header())
        header.setText("Current Text")
        self.assertEqual(header.title(), "Current Text")

    def test_set_version_composes_with_title(self):
        """setVersion should append ' v<version>' after the title."""
        header = self.track_widget(Header())
        header.setTitle("Map Compositor")
        header.setVersion("1.2.3")
        self.assertEqual(header.version(), "1.2.3")
        self.assertEqual(header.title(), "Map Compositor")
        # The displayed text composes both
        self.assertIn("Map Compositor", header._composed_title())
        self.assertIn("v1.2.3", header._composed_title())

    def test_clearing_version_removes_suffix(self):
        """Passing an empty version should drop the suffix."""
        header = self.track_widget(Header())
        header.setTitle("App")
        header.setVersion("0.1.0")
        header.setVersion("")
        self.assertEqual(header._composed_title(), "App")


class TestHeaderAutoHideWithOsFrame(QtBaseTestCase):
    """When the top-level window has a native OS title bar, the header hides itself.

    Feature: avoids stacking two title bars in the same window.
    Added: 2026-05-16
    """

    def test_hides_when_window_has_os_frame(self):
        """Default auto_hide_with_os_frame=True should hide on non-frameless windows."""
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window)  # OS frame
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window)
        layout.addWidget(header)
        window.show()
        QtWidgets.QApplication.processEvents()
        # The auto-hide is deferred via QTimer.singleShot(0, ...); flush it
        QtCore.QCoreApplication.processEvents()
        self.assertFalse(header.isVisible())

    def test_visible_when_window_is_frameless(self):
        """Frameless windows should leave the header visible."""
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window)
        layout.addWidget(header)
        window.show()
        QtWidgets.QApplication.processEvents()
        QtCore.QCoreApplication.processEvents()
        self.assertTrue(header.isVisible())

    def test_opt_out_keeps_header_visible(self):
        """auto_hide_with_os_frame=False should keep the header visible on framed windows."""
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window)
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window, auto_hide_with_os_frame=False)
        layout.addWidget(header)
        window.show()
        QtWidgets.QApplication.processEvents()
        QtCore.QCoreApplication.processEvents()
        self.assertTrue(header.isVisible())


class TestHeaderMenu(QtBaseTestCase):
    """Tests for Header menu integration."""

    def test_menu_property_creates_menu(self):
        """Should create menu on first access."""
        header = self.track_widget(Header())
        menu = header.menu
        self.assertIsNotNone(menu)

    def test_menu_property_returns_same_instance(self):
        """Should return same menu instance on subsequent access."""
        header = self.track_widget(Header())
        menu1 = header.menu
        menu2 = header.menu
        self.assertIs(menu1, menu2)


class TestHeaderMenuButtonAutoVisibility(QtBaseTestCase):
    """The header menu button auto-hides with no content, auto-shows on add.

    The transient "No options" placeholder must not count as content.
    """

    def _shown_header(self):
        """Build a shown header (menu+hide) and let its deferred sync run."""
        container = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(container)
        header = Header(config_buttons=["menu", "hide"], auto_hide_with_os_frame=False)
        layout.addWidget(header)
        container.show()
        QtWidgets.QApplication.processEvents()
        QtWidgets.QApplication.processEvents()
        return header

    def test_menu_button_hidden_when_empty(self):
        """An empty menu keeps the menu button hidden once shown."""
        header = self._shown_header()
        self.assertFalse(header.buttons["menu"].isVisible())

    def test_menu_button_shows_when_content_added(self):
        """Adding real content auto-shows the menu button."""
        header = self._shown_header()
        header.menu.add(["Item A", "Item B"])
        QtWidgets.QApplication.processEvents()
        self.assertTrue(header.buttons["menu"].isVisible())

    def test_placeholder_does_not_count_as_content(self):
        """The 'No options' empty-state placeholder must not reveal the button."""
        header = self._shown_header()
        # Showing the (empty) menu inserts the transient placeholder.
        header.menu.setVisible(True)
        QtWidgets.QApplication.processEvents()
        self.assertFalse(header.menu.contains_items)
        header._sync_menu_button_visibility()
        self.assertFalse(header.buttons["menu"].isVisible())
        header.menu.setVisible(False)

    def test_a_menu_whose_items_are_all_hidden_is_empty(self):
        """Bug: Audio Clips on Blender hides every header item (the host cannot
        serve them), yet the menu button stayed and opened a blank popup --
        ``contains_items`` counted the hidden rows. Fixed: 2026-10-31"""
        from uitk.managers.field_visibility import FieldVisibility

        container = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(container)
        header = Header(config_buttons=["menu", "hide"], auto_hide_with_os_frame=False)
        layout.addWidget(header)
        menu = header.menu
        items = [
            menu.add("Separator", setTitle="Import"),
            menu.add("QCheckBox", setText="Convert", setObjectName="chk_convert"),
        ]
        gated = menu.add("QPushButton", setText="Export", setObjectName="btn_export")
        for item in items:
            FieldVisibility.set_widget_visible(item, False)  # a host exclusion
        gated.setVisible(False)  # a gate's hide
        container.show()  # the header's show re-syncs the button
        QtWidgets.QApplication.processEvents()
        self.assertFalse(menu.contains_items)
        self.assertFalse(header.buttons["menu"].isVisible())
        menu.setVisible(True)  # opened anyway: the "No options" placeholder
        QtWidgets.QApplication.processEvents()
        self.assertIsNotNone(menu._items.empty_placeholder)
        menu.setVisible(False)
        FieldVisibility.set_widget_visible(items[1], True)
        self.assertTrue(menu.contains_items)

    def test_an_item_the_shortcut_filter_hid_still_counts(self):
        """The bound-items filter restores its rows on the next show, so a row
        it hid is content, not absence."""
        header = self._shown_header()
        menu = header.menu
        item = menu.add("QPushButton", setText="Bound", setObjectName="btn_bound")
        item.setVisible(False)
        menu._items.shortcut_hidden_items.append(item)
        self.assertTrue(menu.contains_items)

    def test_never_accessing_menu_keeps_button_hidden(self):
        """No menu created (never accessed) => nothing to offer => hidden."""
        header = self._shown_header()
        # Touching `_menu` directly avoids force-creating via the property.
        self.assertIsNone(getattr(header, "_menu", None))
        self.assertFalse(header.buttons["menu"].isVisible())


class TestHeaderButtonDefinitions(QtBaseTestCase):
    """Tests for Header button definitions."""

    def test_has_button_definitions(self):
        """Should have button_definitions class attribute."""
        self.assertTrue(hasattr(Header, "button_definitions"))
        self.assertIsInstance(Header.button_definitions, dict)

    def test_button_definitions_has_menu_button(self):
        """Should have menu definition."""
        self.assertIn("menu", Header.button_definitions)

    def test_button_definitions_has_minimize_button(self):
        """Should have minimize definition."""
        self.assertIn("minimize", Header.button_definitions)

    def test_button_definitions_has_hide_button(self):
        """Should have hide definition."""
        self.assertIn("hide", Header.button_definitions)

    def test_button_definitions_has_pin_button(self):
        """Should have pin definition."""
        self.assertIn("pin", Header.button_definitions)

    def test_button_definitions_has_refresh_button(self):
        """Should have refresh definition."""
        self.assertIn("refresh", Header.button_definitions)

    def test_button_definitions_has_fullscreen_button(self):
        """Should have fullscreen definition."""
        self.assertIn("fullscreen", Header.button_definitions)

    def test_button_definition_contains_icon_and_method(self):
        """Should have (icon, method) tuple for each button."""
        for name, definition in Header.button_definitions.items():
            self.assertIsInstance(definition, tuple)
            self.assertEqual(len(definition), 2)


class TestHeaderFullscreenButton(QtBaseTestCase):
    """Tests for the fullscreen toggle button.

    Added: 2026-05-16
    """

    def test_config_buttons_adds_fullscreen_button(self):
        header = self.track_widget(Header(config_buttons=["fullscreen"]))
        self.assertIn("fullscreen", header.buttons)

    def test_toggle_fullscreen_calls_window_full_then_normal(self):
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window)
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window, config_buttons=["fullscreen"])
        layout.addWidget(header)
        window.showFullScreen = MagicMock()
        window.showNormal = MagicMock()
        window.isFullScreen = MagicMock(return_value=False)
        header.toggle_fullscreen()
        window.showFullScreen.assert_called_once()
        window.isFullScreen.return_value = True
        header.toggle_fullscreen()
        window.showNormal.assert_called_once()


class TestHeaderRefreshButton(QtBaseTestCase):
    """Tests for Header refresh button and signal."""

    def test_has_refresh_requested_signal(self):
        """Should expose a refresh_requested signal."""
        header = self.track_widget(Header())
        self.assertTrue(hasattr(header, "refresh_requested"))

    def test_config_buttons_adds_refresh_button(self):
        """Should add refresh button when configured."""
        header = self.track_widget(Header(config_buttons=["refresh"]))
        self.assertIn("refresh", header.buttons)

    def test_refresh_button_left_of_menu(self):
        """Should place refresh button to the left of the menu button."""
        header = self.track_widget(Header(config_buttons=["refresh", "menu"]))
        # The layout's widgets in order (the leading stretch is no widget).
        widgets = _LayoutItems.widgets(header.container_layout)
        self.assertLess(
            widgets.index(header.buttons["refresh"]),
            widgets.index(header.buttons["menu"]),
        )

    def test_trigger_refresh_emits_signal(self):
        """Should emit refresh_requested when trigger_refresh is called."""
        header = self.track_widget(Header(config_buttons=["refresh"]))
        received = []
        header.refresh_requested.connect(lambda: received.append(True))
        header.trigger_refresh()
        self.assertEqual(len(received), 1)

    def test_refresh_button_click_emits_signal(self):
        """Should emit refresh_requested when the refresh button is clicked."""
        header = self.track_widget(Header(config_buttons=["refresh"]))
        received = []
        header.refresh_requested.connect(lambda: received.append(True))
        header.buttons["refresh"].click()
        self.assertEqual(len(received), 1)


class TestHeaderHelpButton(QtBaseTestCase):
    """Tests for Header help button and set_help_text API."""

    def test_no_help_button_by_default(self):
        """Should not have a help button when set_help_text was never called."""
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        self.assertNotIn("help", header.buttons)

    def test_set_help_text_auto_adds_button(self):
        """Should add the help button automatically when set_help_text is called."""
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text("Hello world")
        self.assertIn("help", header.buttons)

    def test_the_help_button_carries_no_tooltip_text(self):
        """The card is the help's one presentation: a Qt tooltip of the same
        text could run off the screen (it can neither scroll nor be capped)."""
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text("Hello world")
        self.assertEqual(header.buttons["help"].toolTip(), "")
        self.assertEqual(header.help_text(), "Hello world")

    def test_set_help_text_updates_existing_button(self):
        """Should update the help without creating a second button."""
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text("First")
        first_button = header.buttons["help"]
        header.set_help_text("Second")
        self.assertIs(header.buttons["help"], first_button)
        self.assertEqual(header.help_text(), "Second")

    def test_help_text_accessor(self):
        """help_text() should return the current help button tooltip."""
        header = self.track_widget(Header())
        self.assertEqual(header.help_text(), "")
        header.set_help_text("Hi")
        self.assertEqual(header.help_text(), "Hi")

    def test_help_button_inserted_at_leftmost_slot(self):
        """Should insert the help button immediately right of the stretch."""
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text("Hi")
        self.assertIs(
            _LayoutItems.widgets(header.container_layout)[0], header.buttons["help"]
        )

    def test_config_buttons_can_include_help_explicitly(self):
        """Should accept 'help' as one of the config_buttons names."""
        header = self.track_widget(Header(config_buttons=["help", "hide"]))
        self.assertIn("help", header.buttons)

    def test_show_help_with_no_button_is_noop(self):
        """show_help() should silently do nothing when no help button exists."""
        header = self.track_widget(Header())
        header.show_help()  # must not raise

    def test_help_text_survives_config_buttons_rebuild(self):
        """Help text should persist when config_buttons is called later.

        Regression: previously config_buttons cleared the layout and the help
        button along with it — help text was silently lost on a rebuild.
        """
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text("Help me")
        header.config_buttons("refresh", "menu", "hide")
        self.assertIn("help", header.buttons)
        self.assertEqual(header.help_text(), "Help me")
        header.buttons["help"].click()  # the rebuilt button still shows it
        self.assertTrue(header._help_card.isVisible())
        header._help_card.hide()

    def test_a_help_spec_is_drawn_when_its_card_is_first_read(self):
        """A panel's help is declared once as data (``HELP_SPEC``, ``TooltipFormat.fmt``'s keywords): the header keeps
        the spec and draws it only when the card is first read, never while the panel is built."""
        from pythontk import TooltipFormat

        spec = {"title": "Light Rigs", "body": "Saves a <b>rig</b>.", "steps": ["Press <kbd>A</kbd>."]}
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text(spec, url="https://example.com/light_rig.md")
        self.assertIn("help", header.buttons)
        self.assertEqual(header._help_text, "", "nothing drawn at build")
        self.assertEqual(header.help_text(), TooltipFormat.fmt(**spec))
        self.assertIn("Full documentation", header.help_html())

    def test_a_help_spec_takes_the_hosts_terms(self):
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text({"body": "Repacks the {uv} set as {name}_v{n:02d}."}, terms={"uv": "map1"})
        self.assertIn("Repacks the map1 set as {name}_v{n:02d}.", header.help_text())

    def test_a_help_spec_with_a_keyword_fmt_lacks_is_refused_when_set(self):
        """Bug: a spec ``fmt`` cannot take was kept, then raised from every hover and click of the help button (the
        panel's build had swallowed a bad spec before the card was drawn lazily). Fixed: 2026-11-29."""
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        with self.assertRaises(TypeError) as refused:
            header.set_help_text({"title": "Tool", "bogus": "x"})
        self.assertIn("bogus", str(refused.exception))
        self.assertNotIn("help", header.buttons)

    def test_a_help_spec_survives_config_buttons_rebuild(self):
        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text({"body": "Help me"})
        header.config_buttons("refresh", "menu", "hide")
        self.assertIn("help", header.buttons)
        self.assertIn("Help me", header.help_text())

    def _shown_header(self, text, url=None):
        # Frameless: beside an OS title bar the header hides itself.
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.FramelessWindowHint)
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(config_buttons=["menu", "hide"])
        layout.addWidget(header)
        header.set_help_text(text, url=url)
        window.resize(300, 100)
        window.show()
        app.processEvents()
        return header

    def test_clicking_help_shows_the_card_under_the_button(self):
        header = self._shown_header("Sample help")
        button = header.buttons["help"]
        button.click()
        card = header._help_card
        self.assertTrue(card.isVisible())
        self.assertIn("Sample help", card.toPlainText())
        below = button.mapToGlobal(QtCore.QPoint(0, button.height()))
        self.assertEqual(card.geometry().top(), below.y())
        card.hide()

    def test_hovering_help_shows_the_card(self):
        """The button's tooltip event is the card's, not Qt's tooltip."""
        header = self._shown_header("Sample help")
        button = header.buttons["help"]
        event = QtGui.QHelpEvent(
            QtCore.QEvent.ToolTip,
            QtCore.QPoint(2, 2),
            button.mapToGlobal(QtCore.QPoint(2, 2)),
        )
        with patch.object(QtWidgets.QToolTip, "showText") as qt_tip:
            QtWidgets.QApplication.sendEvent(button, event)
        self.assertTrue(header._help_card.isVisible())
        qt_tip.assert_not_called()
        header._help_card.hide()

    def test_long_help_scrolls_inside_a_share_of_the_screen(self):
        """However long the help, the card never fills the screen's height."""
        header = self._shown_header("<b>Help</b>" + "<p>A line of help.</p>" * 400)
        header.show_help()
        card = header._help_card
        avail = header.buttons["help"].screen().availableGeometry()
        self.assertLessEqual(
            card.height(), int(avail.height() * Header.HELP_MAX_SCREEN_SHARE)
        )
        self.assertGreater(card.verticalScrollBar().maximum(), 0, "it scrolls")
        self.assertTrue(avail.contains(card.geometry()), "on the screen")
        card.hide()

    def test_short_help_fits_its_text(self):
        header = self._shown_header("Short help.")
        header.show_help()
        card = header._help_card
        self.assertEqual(card.verticalScrollBar().maximum(), 0, "no scrolling")
        self.assertLess(card.width(), 300, "as wide as its text, not the screen")
        card.hide()

    def test_long_help_lays_out_as_a_tooltip_does(self):
        """Hover and click read alike: the card breaks lines as wrap() does."""
        from pythontk import TooltipFormat

        header = self.track_widget(Header(config_buttons=["menu"]))
        long_help = " ".join(["Select the objects to export, then press Run."] * 4)
        header.set_help_text(long_help)
        html = header.help_html()
        self.assertEqual(html, TooltipFormat.wrap(long_help, rich=True))
        self.assertIn("<br>", html, "broken at the tooltip's width")

    def test_the_card_links_the_full_documentation(self):
        url = "https://example.com/docs/tool.md"
        header = self._shown_header("Short help.", url=url)
        self.assertEqual(header.help_url(), url)
        self.assertIn(f"href='{url}'", header.help_html())
        header.show_help()
        card = header._help_card
        self.assertTrue(card.openExternalLinks())
        self.assertIn("Full documentation", card.toPlainText())
        header.set_help_text("Other help.")  # url None: the link stays
        self.assertEqual(header.help_url(), url)
        header.set_help_text("Other help.", url="")
        self.assertNotIn("href", header.help_html())
        card.hide()

    def test_the_card_hides_once_the_pointer_has_left(self):
        header = self._shown_header("Sample help")
        header.show_help()
        card = header._help_card
        inside = card.geometry().center()
        away = card.geometry().bottomRight() + QtCore.QPoint(200, 200)
        with patch.object(QtGui.QCursor, "pos", return_value=inside):
            for _ in range(card.LEAVE_SAMPLES + 1):
                card._check_pointer()
        self.assertTrue(card.isVisible(), "over the card")
        with patch.object(QtGui.QCursor, "pos", return_value=away):
            card._check_pointer()
            self.assertTrue(card.isVisible(), "a grace to cross the gap")
            for _ in range(card.LEAVE_SAMPLES):
                card._check_pointer()
        self.assertFalse(card.isVisible())

    def test_hiding_the_window_hides_the_card(self):
        header = self._shown_header("Sample help")
        header.show_help()
        self.assertTrue(header.isVisible())
        header.window().hide()
        self.assertFalse(header._help_card.isVisible())

    def test_header_buttons_are_managed(self):
        """Header buttons are built in code and never registered, so the header
        routes them through the presenter itself."""
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        header = self.track_widget(Header(config_buttons=["menu", "hide"]))
        header.set_help_text("Help me")
        for name, button in header.buttons.items():
            self.assertIsNotNone(button.property(TooltipPresenter._FILTER_PROP), name)


class TestApplyStylesWithHelpButton(QtBaseTestCase):
    """Regression: ``UiHandler.apply_styles`` must not treat the auto-installed
    help button as a "configured" header, otherwise it skips applying the
    default header buttons and the UI loses its menu / collapse / hide chrome.

    Bug: a slot's ``header_init`` calling ``set_help_text`` populated
    ``header.buttons = {"help"}``. A later ``apply_styles`` call (or one
    interleaved with slot init) saw ``current = ("help",)`` and skipped
    its default-button setup, leaving only the help button visible.
    Fixed: 2026-05-27
    """

    def _apply(self, header, header_buttons):
        """Drive ``UiHandler.apply_styles``'s header-button branch directly."""
        from uitk.handlers.ui_handler import UiHandler
        from uitk import Switchboard

        sb = Switchboard()
        handler = UiHandler(switchboard=sb)
        # Stand-in for ``ui`` — apply_styles only reads ``ui.header`` and the
        # other branches no-op on AttributeError.
        ui = MagicMock()
        ui.header = header
        handler.apply_styles(ui, style={"header_buttons": header_buttons})

    def test_help_only_does_not_block_default_buttons(self):
        """If the only existing button is help, apply_styles should still add defaults."""
        header = self.track_widget(Header())
        header.set_help_text("Hi")
        self.assertEqual(set(header.buttons), {"help"})
        self._apply(header, ("menu", "collapse", "hide"))
        self.assertIn("menu", header.buttons)
        self.assertIn("collapse", header.buttons)
        self.assertIn("hide", header.buttons)
        # Help survives the rebuild (config_buttons preserves it).
        self.assertIn("help", header.buttons)

    def test_existing_non_help_buttons_block_default_buttons(self):
        """Explicit non-help buttons mean the slot already configured them — don't override."""
        header = self.track_widget(Header(config_buttons=["pin"]))
        self.assertEqual(set(header.buttons), {"pin"})
        self._apply(header, ("menu", "collapse", "hide"))
        # Slot's explicit choice is preserved; defaults are NOT applied.
        self.assertEqual(set(header.buttons), {"pin"})

    def test_no_buttons_applies_defaults(self):
        """Empty header gets defaults (existing behavior, regression-guarded)."""
        header = self.track_widget(Header())
        self.assertEqual(set(header.buttons), set())
        self._apply(header, ("menu", "collapse", "hide"))
        self.assertEqual(set(header.buttons), {"menu", "collapse", "hide"})


class TestHeaderWindowActions(QtBaseTestCase):
    """Tests for Header window action methods."""

    def _make_header_window(self, buttons=("collapse", "minimize", "hide")):
        """Create a window with a header inside a layout, shown and sized."""
        window = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(window)
        layout.setContentsMargins(0, 0, 0, 0)
        header = Header(parent=window, config_buttons=list(buttons))
        layout.addWidget(header)
        # Add a body sibling so collapse has something to hide
        body = QtWidgets.QLabel("body", parent=window)
        layout.addWidget(body)
        window.show()
        window.resize(400, 300)
        window.move(500, 300)
        app.processEvents()
        return window, header, body

    def tearDown(self):
        """Clear the class-level stacking registry between tests."""
        Header._minimized_headers.clear()
        # Reset class defaults that individual tests may have changed
        Header.MINIMIZE_STACK = "horizontal"
        super().tearDown()

    # ---- minimize basics ----

    def test_minimize_window_collapses_and_narrows(self):
        """Should collapse to header height and narrow to MINIMIZE_WIDTH."""
        window, header, _ = self._make_header_window()
        header.minimize_window()
        app.processEvents()
        self.assertTrue(header._minimized)
        self.assertTrue(header._collapsed)
        self.assertEqual(window.width(), Header.MINIMIZE_WIDTH)

    def test_minimize_window_sets_suppression_property(self):
        """Should set _header_minimized property on window."""
        window, header, _ = self._make_header_window()
        header.minimize_window()
        app.processEvents()
        self.assertTrue(window.property("_header_minimized"))

    def test_minimize_toggle_restores(self):
        """Calling minimize_window again should restore original size/pos."""
        window, header, _ = self._make_header_window()
        orig_pos = window.pos()
        orig_size = window.size()
        header.minimize_window()
        app.processEvents()
        header.minimize_window()  # toggle
        app.processEvents()
        self.assertFalse(header._minimized)
        self.assertFalse(header._collapsed)
        self.assertEqual(window.size(), orig_size)
        self.assertEqual(window.pos(), orig_pos)
        self.assertFalse(window.property("_header_minimized"))

    # ---- strip vs window state (maximized / fullscreen) ----

    def test_fullscreen_from_minimized_restores_content_first(self):
        """Bug: fullscreen pressed on a minimized strip filled the screen with
        the header alone -- the collapse (hidden content, fixed height)
        survived into fullscreen, and leaving fullscreen dropped back to the
        strip. Fullscreen now restores the window first.
        Fixed: 2026-10-17
        """
        buttons = ("collapse", "minimize", "fullscreen", "hide")
        window, header, body = self._make_header_window(buttons)
        orig_geo = window.geometry()
        header.minimize_window()
        app.processEvents()
        header.toggle_fullscreen()
        app.processEvents()
        self.assertTrue(window.isFullScreen())
        self.assertFalse(header._minimized)
        self.assertFalse(header._collapsed)
        self.assertFalse(body.isHidden())
        self.assertNotIn(header, Header._minimized_headers)
        self.assertGreater(window.height(), header.height() * 2)
        header.toggle_fullscreen()
        app.processEvents()
        self.assertFalse(window.isFullScreen())
        self.assertEqual(window.geometry(), orig_geo)

    def test_fullscreen_from_collapsed_expands_first(self):
        """Fullscreen on a collapsed strip expands it first (same bug)."""
        buttons = ("collapse", "fullscreen", "hide")
        window, header, body = self._make_header_window(buttons)
        header.toggle_collapse()
        app.processEvents()
        header.toggle_fullscreen()
        app.processEvents()
        self.assertTrue(window.isFullScreen())
        self.assertFalse(header._collapsed)
        self.assertFalse(body.isHidden())

    def test_maximize_from_minimized_restores_content_first(self):
        """Maximize on a minimized strip restores it first (same bug)."""
        buttons = ("minimize", "maximize", "hide")
        window, header, body = self._make_header_window(buttons)
        header.minimize_window()
        app.processEvents()
        header.toggle_maximize()
        app.processEvents()
        self.assertTrue(window.isMaximized())
        self.assertFalse(header._minimized)
        self.assertFalse(body.isHidden())

    def test_minimize_from_fullscreen_returns_to_fullscreen(self):
        """Bug (reverse direction): minimizing a fullscreen window and
        restoring it came back screen-sized but no longer fullscreen, with the
        pre-fullscreen geometry lost. The strip now leaves fullscreen and the
        restore returns to it -- the OS minimize/restore contract.
        Fixed: 2026-10-17
        """
        buttons = ("minimize", "fullscreen", "hide")
        window, header, body = self._make_header_window(buttons)
        orig_geo = window.geometry()
        header.toggle_fullscreen()
        app.processEvents()
        header.minimize_window()
        app.processEvents()
        self.assertFalse(window.isFullScreen())
        self.assertEqual(window.width(), Header.MINIMIZE_WIDTH)
        header.minimize_window()  # toggle: restore
        app.processEvents()
        self.assertTrue(window.isFullScreen())
        self.assertFalse(body.isHidden())
        header.toggle_fullscreen()
        app.processEvents()
        self.assertFalse(window.isFullScreen())
        self.assertEqual(window.geometry(), orig_geo)

    def test_collapse_from_maximized_returns_to_maximized(self):
        """Collapse/expand round-trips a maximized window (reverse direction)."""
        buttons = ("collapse", "maximize", "hide")
        window, header, body = self._make_header_window(buttons)
        orig_geo = window.geometry()
        header.toggle_maximize()
        app.processEvents()
        header.toggle_collapse()
        app.processEvents()
        self.assertFalse(window.isMaximized())
        self.assertTrue(body.isHidden())
        header.toggle_collapse()
        app.processEvents()
        self.assertTrue(window.isMaximized())
        self.assertFalse(body.isHidden())
        header.toggle_maximize()
        app.processEvents()
        self.assertEqual(window.geometry(), orig_geo)

    def test_strip_dragged_to_another_screen_reenters_there(self):
        """A collapsed fullscreen strip dragged to another screen re-enters
        fullscreen there, and leaving it lands on that screen -- the expand's
        in-place contract, not a teleport back to the original screen.
        Added: 2026-10-17
        """
        buttons = ("collapse", "fullscreen", "hide")
        window, header, _ = self._make_header_window(buttons)
        orig_geo = window.geometry()
        header.toggle_fullscreen()
        app.processEvents()
        header.toggle_collapse()
        app.processEvents()
        # Two side-by-side 800px screens; drag the strip onto the right one.
        left = MagicMock(**{"geometry.return_value": QtCore.QRect(0, 0, 800, 800)})
        right = MagicMock(**{"geometry.return_value": QtCore.QRect(800, 0, 800, 800)})

        def screen_at(point):
            return right if point.x() >= 800 else left

        window.move(1000, 300)
        app.processEvents()
        with patch.object(
            QtWidgets.QApplication, "screenAt", new=staticmethod(screen_at)
        ):
            header.toggle_collapse()
        app.processEvents()
        self.assertTrue(window.isFullScreen())
        header.toggle_fullscreen()
        app.processEvents()
        self.assertEqual(window.geometry(), orig_geo.translated(800, 0))

    def test_restore_clears_registry(self):
        """Restoring should remove header from _minimized_headers."""
        _, header, _ = self._make_header_window()
        header.minimize_window()
        app.processEvents()
        self.assertIn(header, Header._minimized_headers)
        header.restore_window()
        app.processEvents()
        self.assertNotIn(header, Header._minimized_headers)
        self.assertEqual(len(Header._minimized_headers), 0)

    # ---- horizontal stacking ----

    def test_horizontal_stacking_positions(self):
        """Multiple minimized windows should stack left-to-right.

        Bug: Before stacking, all minimized windows overlapped at the same
        lower-left corner position.
        Fixed: 2026-03-14
        """
        Header.MINIMIZE_STACK = "horizontal"
        pairs = [self._make_header_window() for _ in range(3)]
        for _, h, _ in pairs:
            h.minimize_window()
            app.processEvents()

        # Verify all three registered in the stacking list
        self.assertEqual(len(Header._minimized_headers), 3)

        # Test computed positions (deterministic) rather than actual window
        # coordinates which are platform/WM-dependent and can be flaky.
        screen = QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        xs = [
            h._compute_minimize_position(h.window(), avail, i).x()
            for i, (_, h, _) in enumerate(pairs)
        ]
        # Each window should be further right than the previous
        for i in range(1, len(xs)):
            self.assertGreater(
                xs[i], xs[i - 1], f"win{i} not to the right of win{i - 1}"
            )

    def test_horizontal_stacking_same_y(self):
        """Horizontally stacked windows should share the same y coordinate."""
        Header.MINIMIZE_STACK = "horizontal"
        pairs = [self._make_header_window() for _ in range(3)]
        for _, h, _ in pairs:
            h.minimize_window()
            app.processEvents()

        screen = QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        ys = [
            h._compute_minimize_position(h.window(), avail, i).y()
            for i, (_, h, _) in enumerate(pairs)
        ]
        for i in range(1, len(ys)):
            self.assertAlmostEqual(
                ys[i], ys[0], delta=4, msg=f"win{i} y differs too much from win0"
            )

    def test_horizontal_stacking_reflow_on_restore(self):
        """Restoring a middle window should close the gap in horizontal stack.

        Bug: If you minimized 3 windows (slots 0,1,2) then restored slot 1,
        slot 2 kept its old position, leaving a gap.
        Fixed: 2026-03-14
        """
        Header.MINIMIZE_STACK = "horizontal"
        pairs = [self._make_header_window() for _ in range(3)]
        for _, h, _ in pairs:
            h.minimize_window()
            app.processEvents()

        # Restore the middle one
        pairs[1][1].restore_window()
        app.processEvents()

        remaining = [(w, h) for w, h, _ in pairs if h._minimized]
        self.assertEqual(len(remaining), 2)
        # Verify computed reflow positions close the gap
        screen = QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        xs = [
            h._compute_minimize_position(h.window(), avail, i).x()
            for i, (_, h) in enumerate(remaining)
        ]
        self.assertGreater(xs[1], xs[0], "reflow didn't close gap")

    # ---- vertical stacking ----

    def test_vertical_stacking_positions(self):
        """Multiple minimized windows should stack bottom-to-top when vertical."""
        Header.MINIMIZE_STACK = "vertical"
        pairs = [self._make_header_window() for _ in range(3)]
        for _, h, _ in pairs:
            h.minimize_window()
            app.processEvents()

        screen = QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        ys = [
            h._compute_minimize_position(h.window(), avail, i).y()
            for i, (_, h, _) in enumerate(pairs)
        ]
        # Each window should be higher (smaller y) than the previous
        for i in range(1, len(ys)):
            self.assertLess(ys[i], ys[i - 1], f"win{i} not above win{i - 1}")

    def test_vertical_stacking_same_x(self):
        """Vertically stacked windows should share the same x coordinate."""
        Header.MINIMIZE_STACK = "vertical"
        pairs = [self._make_header_window() for _ in range(3)]
        for _, h, _ in pairs:
            h.minimize_window()
            app.processEvents()

        screen = QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        xs = [
            h._compute_minimize_position(h.window(), avail, i).x()
            for i, (_, h, _) in enumerate(pairs)
        ]
        for i in range(1, len(xs)):
            self.assertAlmostEqual(
                xs[i], xs[0], delta=4, msg=f"win{i} x differs too much from win0"
            )

    # ---- collapse / expand ----

    def test_collapse_hides_siblings(self):
        """Should hide body sibling and shrink to header height."""
        window, header, body = self._make_header_window()
        header.collapse_window()
        app.processEvents()
        self.assertTrue(header._collapsed)
        self.assertFalse(body.isVisible())

    def test_expand_restores_siblings(self):
        """Should restore body sibling and original size."""
        window, header, body = self._make_header_window()
        orig_size = window.size()
        header.collapse_window()
        app.processEvents()
        header.expand_window()
        app.processEvents()
        self.assertFalse(header._collapsed)
        self.assertTrue(body.isVisible())
        self.assertEqual(window.size(), orig_size)

    def test_collapse_with_fixed_width(self):
        """Should narrow the window when fixed_width is given."""
        window, header, _ = self._make_header_window()
        header.collapse_window(fixed_width=200)
        app.processEvents()
        self.assertEqual(window.width(), 200)
        self.assertTrue(header._collapsed)

    def test_expand_after_move_keeps_current_location(self):
        """Expanding a collapsed strip the user moved must not teleport back.

        Bug: expand_window restored the position saved at collapse time, so
        moving the collapsed strip and then expanding snapped the window back
        to wherever it had been collapsed. Expand now re-anchors the right
        edge at the strip's CURRENT position (equivalent to the old restore
        when the strip was never moved).
        Fixed: 2026-07-25
        """
        window, header, _ = self._make_header_window()
        # Capture the ACTUAL pre-collapse size — harness styling can nudge the
        # fixture's 400x300 request by a few px, so a hardcoded expectation is
        # platform-fragile (the sibling toggle-restore tests compare read-back
        # sizes for the same reason).
        orig_size = window.size()
        header.collapse_window(fixed_width=200)
        app.processEvents()
        window.move(400, 150)
        app.processEvents()
        header.expand_window()
        app.processEvents()
        # Size restored; right edge stays at the moved strip's right edge
        # (400 + 200 = 600).
        self.assertEqual(window.size(), orig_size)
        self.assertEqual(window.pos(), QtCore.QPoint(600 - window.width(), 150))

    def test_expand_without_move_restores_original_position(self):
        """Right-edge re-anchoring must reduce to the original position when
        the collapsed strip was never moved."""
        window, header, _ = self._make_header_window()
        orig_pos = window.pos()
        header.collapse_window(fixed_width=200)
        app.processEvents()
        header.expand_window()
        app.processEvents()
        self.assertEqual(window.pos(), orig_pos)

    def test_collapse_sets_geometry_suppression_property(self):
        """Collapse must flag the window so geometry persistence skips the
        strip geometry (mirrors the existing _header_minimized suppression).

        Bug: the move/resize save debounce persisted the collapsed strip's
        geometry; the next session's first show restored a header-high window
        with all content visible ("shows in a corrupted state").
        Fixed: 2026-07-25
        """
        window, header, _ = self._make_header_window()
        header.collapse_window()
        app.processEvents()
        self.assertTrue(window.property("_header_collapsed"))
        header.expand_window()
        app.processEvents()
        self.assertFalse(bool(window.property("_header_collapsed")))

    def test_toggle_collapse_auto_pins_when_pin_button_present(self):
        """Collapsing via the collapse button must pin an unpinned window.

        A collapsed strip is header-only, so an unpinned one that dismisses
        itself on focus loss leaves nothing to interact with.
        Added: 2026-07-29
        """
        _, header, _ = self._make_header_window(buttons=("collapse", "minimize", "pin"))
        self.assertFalse(header.pinned)
        header.toggle_collapse()
        app.processEvents()
        self.assertTrue(header._collapsed)
        self.assertTrue(header.pinned)

    def test_toggle_collapse_auto_pins_in_pin_on_drag_only_mode(self):
        """Auto-pin must bypass the click-to-hide pin mode.

        In pin_on_drag_only mode a pin *click* hides instead of pinning; the
        collapse auto-pin is a programmatic state change and must still pin.
        Added: 2026-07-29
        """
        _, header, _ = self._make_header_window(buttons=("collapse", "minimize", "pin"))
        header.pin_on_drag_only = True
        header.toggle_collapse()
        app.processEvents()
        self.assertTrue(header.pinned)

    def test_toggle_collapse_without_pin_button_leaves_state(self):
        """No pin button → no auto-pin (nothing advertises the pin state)."""
        _, header, _ = self._make_header_window()  # no 'pin' button
        header.toggle_collapse()
        app.processEvents()
        self.assertTrue(header._collapsed)
        self.assertFalse(header.pinned)

    def test_toggle_collapse_expand_leaves_pin_state(self):
        """Expanding must not unpin — the user may have pinned deliberately."""
        _, header, _ = self._make_header_window(buttons=("collapse", "minimize", "pin"))
        header.toggle_collapse()
        app.processEvents()
        header.toggle_collapse()
        app.processEvents()
        self.assertFalse(header._collapsed)
        self.assertTrue(header.pinned)

    def test_collapse_with_fixed_width_below_minimum(self):
        """Should collapse below the window's minimum width.

        Bug: Windows with a minimum width wider than MINIMIZE_WIDTH could not
        shrink because intermediate widget minimumWidth constraints were not
        cleared during collapse.
        Fixed: 2026-04-03
        """
        window, header, body = self._make_header_window()
        # Set a minimum width larger than the collapse target
        window.setMinimumWidth(350)
        body.setMinimumWidth(350)
        app.processEvents()

        header.collapse_window(fixed_width=200)
        app.processEvents()
        self.assertTrue(header._collapsed)
        self.assertEqual(window.width(), 200)

        # Expand and verify constraints are restored
        header.expand_window()
        app.processEvents()
        self.assertFalse(header._collapsed)
        self.assertEqual(window.minimumWidth(), 350)
        self.assertEqual(body.minimumWidth(), 350)

    # ---- basic window actions ----

    def test_hide_window_hides_parent(self):
        """Should hide parent window."""
        window, header, _ = self._make_header_window(buttons=("hide",))
        header.hide_window()
        self.assertFalse(window.isVisible())


class TestHeaderCollapseKeepsContentHidden(QtBaseTestCase):
    """A collapsed window is only as tall as its header, so nothing else may show.

    Both regressions here rendered as content drawn up inside the header strip:
    the window is pinned to the header's height while a sibling is still
    visible, so the layout puts that sibling over the header.
    """

    def _make(self):
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        layout = QtWidgets.QVBoxLayout(window)
        layout.setContentsMargins(0, 0, 0, 0)
        header = Header(parent=window, config_buttons=["collapse"])
        layout.addWidget(header)
        body = QtWidgets.QLabel("body", parent=window)
        layout.addWidget(body)
        return window, header, body

    def test_content_shown_while_collapsed_is_hidden_again(self):
        """The live symptom: a repopulating table climbed into the header strip.

        Content comes back on its own constantly — a table refilling on a
        selection change, a status row appearing, a group expanding — and the
        collapse had no way to notice.
        """
        window, header, body = self._make()
        window.show()
        window.resize(400, 300)
        app.processEvents()

        header.collapse_window()
        app.processEvents()
        self.assertFalse(body.isVisible())

        body.show()  # whatever a refresh would do
        app.processEvents()
        self.assertFalse(
            body.isVisible(),
            "content shown while collapsed must be re-hidden, not left to "
            "paint over the header",
        )
        self.assertLessEqual(header.y() + header.height(), window.height())

    def test_option_box_wrapped_field_stays_hidden_while_collapsed(self):
        """Live report (Shot Manifest): the CSV-path row painted inside the strip.

        That row is an option-box-wrapped field. The container the collapse
        hides mirrors the wrapped widget's visibility, and the Hide that Qt
        cascades to the field during the container's own hide re-showed it.
        """
        from uitk.widgets.optionBox._optionBox import OptionBox

        window, header, body = self._make()
        field = QtWidgets.QLineEdit("path", parent=window)
        window.layout().addWidget(field)
        container = self.track_widget(OptionBox(options=[]).wrap(field))
        window.show()
        window.resize(400, 300)
        app.processEvents()

        header.collapse_window()
        app.processEvents()
        self.assertFalse(container.isVisible(), "option-box row must be hidden")
        self.assertFalse(field.isVisible())
        self.assertLessEqual(header.y() + header.height(), window.height())

        header.expand_window()
        app.processEvents()
        self.assertTrue(container.isVisible())
        self.assertTrue(field.isVisible())

    def test_expand_still_restores_content_after_a_reassert(self):
        """The re-assert must not strand content hidden once expanded."""
        window, header, body = self._make()
        window.show()
        window.resize(400, 300)
        app.processEvents()

        header.collapse_window()
        app.processEvents()
        body.show()
        app.processEvents()

        header.expand_window()
        app.processEvents()
        self.assertTrue(body.isVisible())
        self.assertIsNone(body.property("header_hidden_state"))

    def test_collapse_before_first_show_still_hides_content(self):
        """``isVisible()`` is False for every child of an unshown window.

        Gating the hide on it meant a collapse that ran before the first show
        hid nothing at all, then pinned the window to the header's height with
        all its content still shown.
        """
        window, header, body = self._make()
        header.collapse_window()

        self.assertTrue(body.isHidden())
        self.assertTrue(body.property("header_hidden_state"))

    def test_content_in_a_nested_layout_is_reasserted_too(self):
        """The real shape of the affected panels — a filter row inside an HBox.

        ``LayoutRequest`` is posted to the nearest parent WIDGET, not to the
        nested layout, so the watch has to reach content nested any number of
        layouts deep rather than only direct children of the container.
        """
        window, header, body = self._make()
        row = QtWidgets.QHBoxLayout()
        window.layout().addLayout(row)
        combo = QtWidgets.QComboBox(window)
        row.addWidget(combo)
        window.show()
        window.resize(400, 300)
        app.processEvents()

        header.collapse_window()
        app.processEvents()
        self.assertFalse(combo.isVisible())

        combo.show()
        app.processEvents()
        self.assertFalse(combo.isVisible())

        header.expand_window()
        app.processEvents()
        self.assertTrue(combo.isVisible())

    def test_expand_unwatches_the_container_it_watched(self):
        """The removal must target the watched object, not ``parent()`` again.

        A header reparented while collapsed would otherwise strand the filter
        on the old container forever.
        """
        window, header, body = self._make()
        window.show()
        window.resize(400, 300)
        app.processEvents()

        header.collapse_window()
        self.assertIs(header._collapse_watch, window)
        header.expand_window()
        self.assertIsNone(header._collapse_watch)

    def test_a_deliberately_hidden_sibling_is_not_restored_by_expand(self):
        """Only what the collapse hid may come back — the state gate's whole job."""
        window, header, body = self._make()
        window.show()
        window.resize(400, 300)
        app.processEvents()

        body.hide()  # hidden by the tool, not by the collapse
        app.processEvents()
        header.collapse_window()
        app.processEvents()
        header.expand_window()
        app.processEvents()

        self.assertFalse(body.isVisible())


class TestHeaderAttachTo(QtBaseTestCase):
    """Tests for Header attach_to method."""

    def test_attach_to_widget_with_layout(self):
        """Should attach header to widget with layout."""
        widget = self.track_widget(QtWidgets.QWidget())
        QtWidgets.QVBoxLayout(widget)
        header = self.track_widget(Header())
        header.attach_to(widget)
        self.assertEqual(widget.header, header)

    def test_attach_to_widget_creates_layout(self):
        """Should create layout if widget has none."""
        widget = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(Header())
        header.attach_to(widget)
        self.assertIsNotNone(widget.layout())

    def test_attach_to_mainwindow_uses_central_widget(self):
        """Should attach to central widget of QMainWindow."""
        window = self.track_widget(QtWidgets.QMainWindow())
        central = QtWidgets.QWidget()
        QtWidgets.QVBoxLayout(central)
        window.setCentralWidget(central)
        header = self.track_widget(Header())
        header.attach_to(window)
        self.assertEqual(central.header, header)

    def test_attach_to_avoids_double_attachment(self):
        """Should not attach twice to same widget."""
        widget = self.track_widget(QtWidgets.QWidget())
        QtWidgets.QVBoxLayout(widget)
        header = self.track_widget(Header())
        header.attach_to(widget)
        header.attach_to(widget)  # Second attach should be ignored
        self.assertEqual(widget.header, header)


class TestHeaderToggledSignal(QtBaseTestCase):
    """Tests for Header toggled signal."""

    def test_has_toggled_signal(self):
        """Should have toggled signal."""
        header = self.track_widget(Header())
        self.assertTrue(hasattr(header, "toggled"))

    def test_toggled_signal_emits_bool(self):
        """Should emit boolean value."""
        window = self.track_widget(QtWidgets.QWidget())
        header = self.track_widget(Header(parent=window, config_buttons=["pin"]))
        received_values = []
        header.toggled.connect(lambda v: received_values.append(v))
        header.toggle_pin()
        self.assertTrue(all(isinstance(v, bool) for v in received_values))


class TestHeaderConfigButtonsMethod(QtBaseTestCase):
    """Tests for Header config_buttons method."""

    def test_config_buttons_accepts_list(self):
        """Should accept list of button names."""
        header = self.track_widget(Header())
        header.config_buttons(["menu", "hide"])
        self.assertIn("menu", header.buttons)
        self.assertIn("hide", header.buttons)

    def test_config_buttons_accepts_args(self):
        """Should accept button names as args."""
        header = self.track_widget(Header())
        header.config_buttons("menu", "hide")
        self.assertIn("menu", header.buttons)
        self.assertIn("hide", header.buttons)

    def test_config_buttons_clears_existing(self):
        """Should clear existing buttons before adding new ones."""
        header = self.track_widget(Header(config_buttons=["pin"]))
        header.config_buttons("hide")
        self.assertNotIn("pin", header.buttons)
        self.assertIn("hide", header.buttons)


class TestHeaderIconMethods(QtBaseTestCase):
    """Tests for Header icon methods."""

    def test_get_icon_path_returns_string(self):
        """Should return string path."""
        header = self.track_widget(Header())
        path = header.get_icon_path("radio_off.svg")
        self.assertIsInstance(path, str)

    def test_get_icon_path_includes_filename(self):
        """Should include filename in path."""
        header = self.track_widget(Header())
        path = header.get_icon_path("radio_off.svg")
        self.assertIn("radio_off.svg", path)

    def test_create_svg_icon_returns_qicon(self):
        """Should return QIcon."""
        header = self.track_widget(Header())
        icon = header.create_svg_icon("radio_off.svg")
        self.assertIsInstance(icon, QtGui.QIcon)


def _delete_cpp(obj):
    """Delete a widget's underlying C++ object so its Python wrapper goes stale.

    Simulates a window destroyed out from under the class-level registry:
    Qt-method access on the wrapper then raises RuntimeError, while plain Python
    attributes (e.g. ``_minimized``) still read off the surviving wrapper.
    """
    from qtpy import shiboken

    shiboken.delete(obj)


class TestHeaderMinimizedRegistryPruning(QtBaseTestCase):
    """Regression: a destroyed header lingering in ``_minimized_headers`` must
    not break the restore of a live minimized window.

    Bug: ``_minimized_headers`` held strong references. A window destroyed
    while minimized never runs ``restore_window``, so its Header stayed in the
    registry with a dangling C++ object. Restoring any *other* minimized window
    calls ``_reflow_minimized``, which walked the registry and called
    ``header.window()`` on the dead entry — ``RuntimeError: Internal C++ object
    (Header) already deleted``. Fix: ``_reflow_minimized`` drops entries that
    raise (or are no longer minimized).
    """

    def setUp(self):
        super().setUp()
        Header._minimized_headers.clear()

    def tearDown(self):
        Header._minimized_headers.clear()
        super().tearDown()

    def _registered_header(self):
        """A Header on a real window, manually registered as minimized."""
        window = self.track_widget(QtWidgets.QMainWindow())
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)
        header = Header(parent=central)
        header._minimized = True
        Header._minimized_headers.append(header)
        return window, header

    def test_dead_header_in_registry_does_not_break_restore(self):
        # A live minimized header, and a dead one that was never restored.
        _, live_header = self._registered_header()
        _, dead_header = self._registered_header()
        _delete_cpp(dead_header)
        self.assertIn(dead_header, Header._minimized_headers)

        # Restoring the live header triggers _reflow_minimized over the registry
        # (which still contains the dead entry). Pre-fix this raised RuntimeError.
        live_header.restore_window()

        # The dead entry is pruned; the live one was removed on its own restore.
        self.assertNotIn(dead_header, Header._minimized_headers)
        self.assertNotIn(live_header, Header._minimized_headers)

    def test_reflow_prunes_dead_entries(self):
        """_reflow_minimized alone drops dead entries without raising."""
        _, live_header = self._registered_header()
        _, dead_header = self._registered_header()
        _delete_cpp(dead_header)

        Header._reflow_minimized()  # must not raise

        self.assertIn(live_header, Header._minimized_headers)
        self.assertNotIn(dead_header, Header._minimized_headers)


class TestAutoHideReclaimsHeight(QtBaseTestCase):
    """When the header auto-hides under a native OS frame, the 19px it
    occupied is pure dead space on a fully-fixed window — the hide must end
    with the same content-max sync the CollapsableGroup toggles use, so the
    window snaps to its new cap instead of keeping a dead band until the
    next grip press (live: restored tentacle panels showed 19px tall)."""

    @staticmethod
    def _fixed_row(h=19):
        w = QtWidgets.QLabel("row")
        w.setMaximumHeight(h)
        return w

    def _window_with_header(self):
        win = QtWidgets.QWidget()  # non-frameless: header will auto-hide
        lay = QtWidgets.QVBoxLayout(win)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)
        header = Header(auto_hide_with_os_frame=True)
        lay.addWidget(header)
        lay.addWidget(self._fixed_row())
        lay.addWidget(self._fixed_row())
        return win, header

    def test_auto_hide_snaps_off_freed_height(self):
        win, header = self._window_with_header()
        self.track_widget(win)
        win.show()
        for _ in range(3):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
        # Simulate the restored-geometry ordering: the window still carries
        # the height it had while the header was visible.
        header.show()
        tall = win.sizeHint().height()
        win.resize(win.width(), tall)
        header._auto_hide_checked = False
        header._apply_auto_hide_with_os_frame()
        for _ in range(3):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
        self.assertFalse(header.isVisible())
        self.assertLess(
            win.height(),
            tall,
            "auto-hiding the header must reclaim its row, not leave a dead band",
        )


class TestHeaderPinOnTap(QtBaseTestCase):
    """``pin_on_tap`` / ``claim_hide_as_tap``: tap the activation key to keep
    the window, hold it to peek.

    The header can't see the key — the marking menu's key state sits on the
    far side of ``MainWindow.request_hide`` — so the decision is made from the
    only thing that does cross: how long the window had been visible when the
    hide request arrived. An auto-hide fires on key release, so that gap IS
    how long the key was held after the window came up.
    Added: 2026-08-27
    """

    def setUp(self):
        super().setUp()
        self._saved_default = Header._pin_on_tap_default

    def tearDown(self):
        Header.set_default_pin_on_tap(self._saved_default)
        super().tearDown()

    def _pin_header(self, **kwargs):
        return _pin_header(self, **kwargs)

    # ── The decision ──────────────────────────────────────────────────────

    def test_quick_request_pins(self):
        _, header = self._pin_header(pin_on_tap=True)
        self.assertTrue(header.claim_hide_as_tap(0))
        self.assertTrue(header.pinned)

    def test_late_request_is_not_claimed(self):
        _, header = self._pin_header(pin_on_tap=True)
        self.assertFalse(header.claim_hide_as_tap(Header.PIN_ON_TAP_MS))
        self.assertFalse(header.pinned)

    def test_never_shown_is_not_claimed(self):
        """``visible_duration_ms`` reports -1 for a window never on screen."""
        _, header = self._pin_header(pin_on_tap=True)
        self.assertFalse(header.claim_hide_as_tap(-1))
        self.assertFalse(header.claim_hide_as_tap(None))

    def test_header_without_a_pin_button_never_claims(self):
        """Sticky chrome has no pin button, so it can neither show the pinned
        state nor let the user undo it — and a pinned window refuses hide().
        Claiming there would strand the window on screen."""
        window = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window, config_buttons=["hide"], pin_on_tap=True)
        layout.addWidget(header)
        self.assertFalse(header.claim_hide_as_tap(0))
        self.assertFalse(header.pinned)

    def test_opted_out_header_never_claims(self):
        _, header = self._pin_header(pin_on_tap=False)
        self.assertFalse(header.claim_hide_as_tap(0))
        self.assertFalse(header.pinned)

    def test_already_pinned_header_does_not_reclaim(self):
        """A pinned window refuses hide requests on its own; claiming again
        would re-emit ``toggled`` for a state that never changed."""
        _, header = self._pin_header(pin_on_tap=True)
        header._set_pin_state(True)
        emitted = []
        header.toggled.connect(emitted.append)
        self.assertFalse(header.claim_hide_as_tap(0))
        self.assertEqual(emitted, [])

    # ── A tap switches the opening to hide behavior ────────────────────────

    def _icon_name(self, header):
        from uitk.managers.icon_manager import IconManager

        info = IconManager.registered_info(header.buttons["pin"])
        return info.get("name") if info else None

    def test_a_tap_turns_the_pin_button_into_a_hide_button(self):
        """Tapped open, the window is a standard window: the dismiss button is
        the normal hide (close) icon, not a filled pin, under either click mode."""
        for drag_only in (True, False):
            with self.subTest(pin_on_drag_only=drag_only):
                _, header = self._pin_header(pin_on_tap=True, pin_on_drag_only=drag_only)
                self.assertEqual(self._icon_name(header), "radio_off")
                self.assertTrue(header.claim_hide_as_tap(0))
                self.assertEqual(self._icon_name(header), "close")
                self.assertEqual(header.buttons["pin"].toolTip(), "Hide the window.")

    def test_the_hide_button_hides_and_the_next_opening_is_transient_again(self):
        window, header = self._pin_header(pin_on_tap=True, pin_on_drag_only=False)
        window.show()
        header.claim_hide_as_tap(0)
        header.buttons["pin"].click()  # classic toggle mode: still just hides
        self.assertFalse(window.isVisible())
        self.assertFalse(header.pinned)
        self.assertEqual(self._icon_name(header), "radio_off", "pin chrome again")

    def test_a_drag_pin_after_a_tap_is_a_real_pin(self):
        _, header = self._pin_header(pin_on_tap=True)
        header.claim_hide_as_tap(0)
        header._set_pin_state(True)  # what a header drag does
        self.assertEqual(self._icon_name(header), "radio")

    def test_a_window_it_has_left_no_longer_pins_it(self):
        """Maya's Qt kept the connection to the window before. Added: 2026-12-30"""

        class _Win(QtWidgets.QWidget):
            on_pinned_changed = QtCore.Signal(bool)
            pinned = False

        first, second = (self.track_widget(_Win()) for _ in range(2))
        header = Header(parent=first, config_buttons=["pin"])
        header.attach_to(first)
        header.attach_to(second)
        first.on_pinned_changed.emit(True)
        self.assertFalse(header.pinned)
        second.on_pinned_changed.emit(True)
        self.assertTrue(header.pinned)

    def test_claim_syncs_the_window(self):
        """The claim must land on the window too — that's what makes the
        follow-up request (both auto-hide paths fire) a no-op."""

        class _Win(QtWidgets.QWidget):
            on_pinned_changed = QtCore.Signal(bool)

            def __init__(self):
                super().__init__()
                self.pinned = False

            def set_pinned(self, value):
                self.pinned = bool(value)
                self.on_pinned_changed.emit(self.pinned)

        window = self.track_widget(_Win())
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window, config_buttons=["pin"], pin_on_tap=True)
        layout.addWidget(header)
        self.assertTrue(header.claim_hide_as_tap(0))
        self.assertTrue(window.pinned)

    # ── Default following (the UiHandler.pin_on_tap channel) ──────────────

    def test_unconfigured_header_follows_class_default(self):
        Header.set_default_pin_on_tap(True)
        _, header = self._pin_header()
        self.assertTrue(header.pin_on_tap)
        Header.set_default_pin_on_tap(False)
        self.assertFalse(header.pin_on_tap)

    def test_explicit_choice_wins_over_default(self):
        Header.set_default_pin_on_tap(True)
        _, header = self._pin_header(pin_on_tap=False)
        self.assertFalse(header.pin_on_tap)

    def test_assigning_none_refollows_default(self):
        Header.set_default_pin_on_tap(True)
        _, header = self._pin_header(pin_on_tap=False)
        header.pin_on_tap = None
        self.assertTrue(header.pin_on_tap)

    def test_independent_of_pin_click_mode(self):
        """The two pin preferences are orthogonal: one is what a *click*
        does, the other what an *auto-hide request* means."""
        _, header = self._pin_header(pin_on_drag_only=True, pin_on_tap=False)
        self.assertTrue(header.pin_on_drag_only)
        self.assertFalse(header.pin_on_tap)


class TestHeaderDragCursor(QtBaseTestCase):
    """The header's cursor follows the gesture — open hand at rest, closed hand
    while the window is being dragged, open hand again on release — and the
    open hand comes back on its own when Qt's hover bookkeeping has gone
    stale (the "cursor never changes until I click somewhere" report)."""

    def _make(self):
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        layout = QtWidgets.QVBoxLayout(window)
        header = Header(parent=window)
        layout.addWidget(header)
        layout.addWidget(QtWidgets.QLabel("body", parent=window))
        window.show()
        app.processEvents()
        return window, header

    # The 6-arg form carries the global position the drag math reads; one
    # event at a time (Qt6 pools mouse-event allocations).
    @staticmethod
    def _mouse(kind, x, y, button):
        return QtGui.QMouseEvent(
            kind,
            QtCore.QPointF(x, y),
            QtCore.QPointF(x, y),
            button,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

    def _drag(self, header):
        header.mousePressEvent(
            self._mouse(QtCore.QEvent.MouseButtonPress, 0, 0, QtCore.Qt.LeftButton)
        )
        header.mouseMoveEvent(
            self._mouse(QtCore.QEvent.MouseMove, 20, 20, QtCore.Qt.NoButton)
        )

    def test_closed_hand_while_dragging_open_hand_after(self):
        window, header = self._make()
        header.mousePressEvent(
            self._mouse(QtCore.QEvent.MouseButtonPress, 0, 0, QtCore.Qt.LeftButton)
        )
        self.assertEqual(
            header.cursor().shape(),
            QtCore.Qt.OpenHandCursor,
            "a press that has not moved is not a drag",
        )
        header.mouseMoveEvent(
            self._mouse(QtCore.QEvent.MouseMove, 20, 20, QtCore.Qt.NoButton)
        )
        self.assertEqual(header.cursor().shape(), QtCore.Qt.ClosedHandCursor)
        header.mouseReleaseEvent(
            self._mouse(QtCore.QEvent.MouseButtonRelease, 20, 20, QtCore.Qt.LeftButton)
        )
        self.assertEqual(header.cursor().shape(), QtCore.Qt.OpenHandCursor)
        self.assertTrue(
            header.testAttribute(QtCore.Qt.WA_SetCursor),
            "the header's own open hand must be restored, not unset",
        )

    def test_hide_mid_drag_releases_the_drag_cursor(self):
        """A tap-to-hide can hide the window before the release arrives."""
        window, header = self._make()
        self._drag(header)
        self.assertEqual(header.cursor().shape(), QtCore.Qt.ClosedHandCursor)
        window.hide()
        app.processEvents()
        self.assertEqual(header.cursor().shape(), QtCore.Qt.OpenHandCursor)


class TestHeaderHandSurvivesALostRelease(QtBaseTestCase):
    """A press Qt saw whose release never reached a widget window — the host
    took it in a window of its own, or it was never seen at all — leaves Qt's
    button-down widget stale. From then on every move in the process is routed
    to that widget, so the header gets no Enter and no HoverMove and the open
    hand never applies, until a real click somewhere resets Qt (the live
    report: "the header loses its hand after some use; Maya losing focus and
    regaining it brings it back").

    Input goes through each window's ``QWindow`` — the path the platform
    feeds. Moves are sent as the OS reports them (no button held), which QTest
    cannot do while it believes a button is down.
    """

    def _window(self, x, *widgets):
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        layout = QtWidgets.QVBoxLayout(window)
        layout.setContentsMargins(0, 0, 0, 0)
        for w in widgets:
            w.setParent(window)
            layout.addWidget(w)
        window.setGeometry(x, 100, 220, 120)
        window.show()
        self.qtest().qWaitForWindowExposed(window)
        return window

    def setUp(self):
        super().setUp()
        self.header = Header()
        self.body = QtWidgets.QPushButton("body")
        self.body.setFixedHeight(60)
        self.tool = self._window(100, self.header, self.body)
        self.pressed = QtWidgets.QPushButton("pressed elsewhere")
        self.other = self._window(400, self.pressed)
        self.foreign = QtGui.QWindow()  # the host's own native window
        self.foreign.setGeometry(700, 100, 100, 100)
        self.foreign.show()
        self.qtest().qWaitForWindowExposed(self.foreign)
        self.addCleanup(self.foreign.destroy)

    def _press_elsewhere(self):
        QTest = self.qtest()
        QTest.mousePress(
            self.other.windowHandle(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
            self.pressed.mapTo(self.other, self.pressed.rect().center()),
        )
        app.processEvents()

    def _release_elsewhere(self):
        """Put QTest's (and Qt's) button state back for the tests after."""
        self.qtest().mouseRelease(
            self.other.windowHandle(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
        )
        app.processEvents()

    def _move_over(self, widget, dx=0, buttons=QtCore.Qt.NoButton):
        local = QtCore.QPointF(
            widget.mapTo(self.tool, widget.rect().center() + QtCore.QPoint(dx, 0))
        )
        glob = QtCore.QPointF(self.tool.mapToGlobal(local.toPoint()))
        QtCore.QCoreApplication.sendEvent(
            self.tool.windowHandle(),
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseMove,
                local,
                local,
                glob,
                QtCore.Qt.NoButton,
                buttons,
                QtCore.Qt.NoModifier,
            ),
        )
        app.processEvents()

    def _hover_header(self):
        self._move_over(self.body)
        for dx in (0, 4, 8):
            self._move_over(self.header, dx)

    def _window_cursor(self):
        return self.tool.windowHandle().cursor().shape()

    def test_a_release_the_host_took_does_not_cost_the_hand(self):
        self._press_elsewhere()
        self.qtest().mouseRelease(
            self.foreign, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
        )
        app.processEvents()
        self._hover_header()
        self.assertTrue(self.header.underMouse(), "the header was never entered")
        self.assertEqual(self._window_cursor(), QtCore.Qt.OpenHandCursor)

    def test_a_release_never_seen_does_not_cost_the_hand(self):
        """Qt still believes the button is held: the OS's button-less move,
        not Qt's belief, is what says the press is over."""
        self._press_elsewhere()
        try:
            self._hover_header()
            self.assertTrue(self.header.underMouse(), "the header was never entered")
            self.assertEqual(self._window_cursor(), QtCore.Qt.OpenHandCursor)
        finally:
            self._release_elsewhere()

    def test_the_hand_leaves_with_the_pointer(self):
        """The repair restores Qt's own dispatch, not a hand pinned on the
        window: the body gets its own cursor back."""
        self._press_elsewhere()
        self.qtest().mouseRelease(
            self.foreign, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
        )
        app.processEvents()
        self._hover_header()
        self._move_over(self.body)
        self._move_over(self.body, 4)
        self.assertFalse(self.header.underMouse())
        self.assertNotEqual(self._window_cursor(), QtCore.Qt.OpenHandCursor)

    def test_a_drag_through_the_header_still_moves_the_window(self):
        """Moves with a button held are Qt's own press at work: nothing is
        repaired out from under a drag."""
        QTest = self.qtest()
        handle = self.tool.windowHandle()
        start = self.header.mapTo(self.tool, self.header.rect().center())
        before = self.tool.pos()
        QTest.mousePress(handle, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, start)
        try:
            for step in (10, 20, 30):
                QTest.mouseMove(handle, start + QtCore.QPoint(step, step))
                app.processEvents()
            self.assertEqual(
                self.header.cursor().shape(), QtCore.Qt.ClosedHandCursor
            )
        finally:
            QTest.mouseRelease(
                handle, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, start
            )
            app.processEvents()
        self.assertNotEqual(self.tool.pos(), before, "the drag never moved the window")


class TestNoContextSingleShot(unittest.TestCase):
    """No uitk module calls ``QTimer.singleShot(ms, context, callable)``.

    PySide 6.5.3 -- Maya 2025's -- has no such overload: the call raises
    ``TypeError``, so a header drag's release threw and left its rescale
    guard attached, and the UI Browser's first show threw inside its
    theming. CI runs a newer PySide that has it, so only this scan sees it.
    A deferral bound to an object's life is a child ``QTimer(owner)`` with
    ``setSingleShot(True)`` -- or ``singleShot(ms, receiver, "slot()")``.
    Lives here beside the drag guard it broke; it covers every module.
    """

    @staticmethod
    def _offenders(root):
        import ast

        offenders = []
        for path in sorted(root.rglob("*.py")):
            if "temp_tests" in path.parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "singleShot"
                    and len(node.args) >= 3
                    and not (
                        isinstance(node.args[2], ast.Constant)
                        and isinstance(node.args[2].value, str)
                    )
                ):
                    offenders.append(f"{path.relative_to(root)}:{node.lineno}")
        return offenders

    def test_no_uitk_module_calls_the_context_overload(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent / "uitk"
        self.assertEqual(self._offenders(root), [], self.__doc__.split("\n")[0])


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
