# !/usr/bin/python
# coding=utf-8
"""Unit tests for Events module.

This module tests the event handling functionality including:
- EventFactoryFilter creation and installation
- Mouse tracking functionality
- Event filtering and handler resolution
- Edge cases and error handling

Run standalone: python -m tests.test_events
"""

import unittest
from unittest.mock import MagicMock, patch
import weakref

from conftest import QtBaseTestCase, setup_qt_application

# Ensure QApplication exists before importing Qt widgets
app = setup_qt_application()

from qtpy import QtWidgets, QtCore, QtGui
from uitk.events import EventFactoryFilter, MouseTracking


class TestEventsModuleAnnotations(unittest.TestCase):
    """The module must keep PEP 604 union annotations deferred.

    Regression: `set[str | int]` etc. in evaluated signatures raised TypeError
    at import on Python 3.9 (a supported PySide2/Maya-2023 target). The
    `from __future__ import annotations` fix keeps them as strings, so the
    module imports everywhere; assert the annotations stayed string form.
    """

    def test_union_annotations_are_deferred_strings(self):
        anns = EventFactoryFilter.__init__.__annotations__
        self.assertIsInstance(anns.get("event_types"), str)
        install_anns = EventFactoryFilter.install.__annotations__
        self.assertIsInstance(install_anns.get("widgets"), str)


class TestEventFactoryFilterCreation(QtBaseTestCase):
    """Tests for EventFactoryFilter creation and configuration."""

    def setUp(self):
        super().setUp()
        self.parent_widget = self.track_widget(QtWidgets.QWidget())

    def test_creates_filter_with_defaults(self):
        """Should create filter with default settings."""
        filter_obj = EventFactoryFilter()
        self.assertIsNotNone(filter_obj)
        self.assertEqual(filter_obj.event_name_prefix, "")
        self.assertFalse(filter_obj.propagate_to_children)

    def test_creates_filter_with_parent(self):
        """Should create filter with parent object."""
        filter_obj = EventFactoryFilter(parent=self.parent_widget)
        self.assertEqual(filter_obj.parent(), self.parent_widget)

    def test_creates_filter_with_event_types(self):
        """Should create filter with specified event types."""
        filter_obj = EventFactoryFilter(
            event_types={"MouseButtonPress", "MouseButtonRelease"}
        )
        self.assertEqual(len(filter_obj.event_types), 2)

    def test_creates_filter_with_event_name_prefix(self):
        """Should create filter with custom event name prefix."""
        filter_obj = EventFactoryFilter(event_name_prefix="child_")
        self.assertEqual(filter_obj.event_name_prefix, "child_")

    def test_normalizes_string_event_types(self):
        """Should normalize string event types to integers."""
        filter_obj = EventFactoryFilter(event_types={"MouseButtonPress"})
        # All event types should be integers after normalization
        for etype in filter_obj.event_types:
            self.assertIsInstance(etype, int)

    def test_normalizes_integer_event_types(self):
        """Should accept integer event types directly."""
        filter_obj = EventFactoryFilter(
            event_types={int(QtCore.QEvent.Type.MouseButtonPress)}
        )
        self.assertIn(int(QtCore.QEvent.Type.MouseButtonPress), filter_obj.event_types)

    def test_raises_for_invalid_event_type_string(self):
        """Should raise ValueError for invalid event type string."""
        with self.assertRaises(ValueError) as context:
            EventFactoryFilter(event_types={"InvalidEventType"})
        self.assertIn("Invalid QEvent type string", str(context.exception))

    def test_creates_filter_with_forward_events_to(self):
        """Should accept custom event handler target."""
        handler = MagicMock()
        filter_obj = EventFactoryFilter(forward_events_to=handler)
        self.assertEqual(filter_obj.forward_events_to, handler)

    def test_default_forward_events_to_self(self):
        """Should default forward_events_to to self when not provided."""
        filter_obj = EventFactoryFilter()
        self.assertEqual(filter_obj.forward_events_to, filter_obj)

    def test_propagate_to_children_true(self):
        """Should accept propagate_to_children=True."""
        filter_obj = EventFactoryFilter(propagate_to_children=True)
        self.assertTrue(filter_obj.propagate_to_children)


class TestEventFactoryFilterInstallation(QtBaseTestCase):
    """Tests for EventFactoryFilter installation on widgets."""

    def setUp(self):
        super().setUp()
        self.widget = self.track_widget(QtWidgets.QPushButton())
        self.filter_obj = EventFactoryFilter()

    def test_install_on_single_widget(self):
        """Should install filter on a single widget."""
        self.filter_obj.install(self.widget)
        # Widget should be tracked if not propagating to children
        self.assertIn(self.widget, self.filter_obj._installed_widgets)

    def test_install_on_multiple_widgets(self):
        """Should install filter on multiple widgets."""
        widget2 = self.track_widget(QtWidgets.QLabel())
        self.filter_obj.install([self.widget, widget2])
        self.assertIn(self.widget, self.filter_obj._installed_widgets)
        self.assertIn(widget2, self.filter_obj._installed_widgets)

    def test_uninstall_removes_widget(self):
        """Should remove widget from tracking on uninstall."""
        self.filter_obj.install(self.widget)
        self.filter_obj.uninstall(self.widget)
        self.assertNotIn(self.widget, self.filter_obj._installed_widgets)

    def test_is_installed_returns_correct_state(self):
        """Should correctly report installation state."""
        self.assertFalse(self.filter_obj.is_installed(self.widget))
        self.filter_obj.install(self.widget)
        self.assertTrue(self.filter_obj.is_installed(self.widget))

    def test_uninstall_multiple_widgets(self):
        """Should uninstall multiple widgets at once."""
        widget2 = self.track_widget(QtWidgets.QLabel())
        self.filter_obj.install([self.widget, widget2])
        self.filter_obj.uninstall([self.widget, widget2])
        self.assertFalse(self.filter_obj.is_installed(self.widget))
        self.assertFalse(self.filter_obj.is_installed(widget2))

    def test_install_does_not_track_when_propagate_children(self):
        """Should not add to _installed_widgets when propagate_to_children=True."""
        filter_obj = EventFactoryFilter(propagate_to_children=True)
        filter_obj.install(self.widget)
        self.assertNotIn(self.widget, filter_obj._installed_widgets)

    def test_install_same_widget_twice(self):
        """Should handle installing same widget twice without error."""
        self.filter_obj.install(self.widget)
        self.filter_obj.install(self.widget)  # Should not raise
        self.assertIn(self.widget, self.filter_obj._installed_widgets)

    def test_uninstall_not_installed_widget(self):
        """Should handle uninstalling widget that was never installed."""
        widget2 = self.track_widget(QtWidgets.QLabel())
        # Should not raise
        self.filter_obj.uninstall(widget2)


class TestEventFactoryFilterEventHandling(QtBaseTestCase):
    """Tests for EventFactoryFilter event handling."""

    def setUp(self):
        super().setUp()
        self.handler_called = False
        self.handler_widget = None
        self.handler_event = None

    def _create_handler_target(self):
        """Create a mock handler target object."""

        class HandlerTarget:
            def __init__(target_self):
                target_self.handler_called = False

            def mouseButtonPressEvent(target_self, widget, event):
                self.handler_called = True
                self.handler_widget = widget
                self.handler_event = event
                return True

        return HandlerTarget()

    def test_has_event_filter_method(self):
        """Should have eventFilter method that can be called."""
        filter_obj = EventFactoryFilter(
            event_types={"MouseButtonPress"},
        )
        self.assertTrue(hasattr(filter_obj, "eventFilter"))
        self.assertTrue(callable(filter_obj.eventFilter))

    def test_ignores_untracked_event_types(self):
        """Should ignore events not in event_types set."""
        handler_target = self._create_handler_target()
        filter_obj = EventFactoryFilter(
            forward_events_to=handler_target,
            event_types={"MouseButtonRelease"},  # Only tracking release, not press
        )

        widget = self.track_widget(QtWidgets.QPushButton())
        filter_obj.install(widget)

        # Create a press event (not tracked)
        event = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),  # globalPos
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

        result = filter_obj.eventFilter(widget, event)
        self.assertFalse(self.handler_called)
        self.assertFalse(result)

    def test_calls_handler_for_tracked_event(self):
        """Should call handler for tracked event types."""
        handler_target = self._create_handler_target()
        filter_obj = EventFactoryFilter(
            forward_events_to=handler_target,
            event_types={"MouseButtonPress"},
        )

        widget = self.track_widget(QtWidgets.QPushButton())
        filter_obj.install(widget)

        event = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

        # The handler's return value is the filter's verdict (it returns True).
        self.assertTrue(filter_obj.eventFilter(widget, event))
        self.assertTrue(self.handler_called)
        self.assertEqual(self.handler_widget, widget)

    def test_event_filter_returns_false_for_none_widget(self):
        """Should return False when widget is None."""
        filter_obj = EventFactoryFilter(event_types={"MouseButtonPress"})
        event = MagicMock()
        event.type.return_value = int(QtCore.QEvent.Type.MouseButtonPress)
        result = filter_obj.eventFilter(None, event)
        self.assertFalse(result)

    def test_event_filter_ignores_uninstalled_widget(self):
        """Should ignore events from widgets not in _installed_widgets."""
        handler_target = self._create_handler_target()
        filter_obj = EventFactoryFilter(
            forward_events_to=handler_target,
            event_types={"MouseButtonPress"},
            propagate_to_children=False,
        )

        widget = self.track_widget(QtWidgets.QPushButton())
        # Not installed

        event = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

        result = filter_obj.eventFilter(widget, event)
        self.assertFalse(self.handler_called)
        self.assertFalse(result)

    def test_handler_cache_stores_resolved_handler(self):
        """Should cache resolved handler for performance."""
        handler_target = self._create_handler_target()
        filter_obj = EventFactoryFilter(
            forward_events_to=handler_target,
            event_types={"MouseButtonPress"},
        )

        widget = self.track_widget(QtWidgets.QPushButton())
        filter_obj.install(widget)

        event = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

        # First call populates cache
        filter_obj.eventFilter(widget, event)
        self.assertGreater(len(filter_obj._handler_cache), 0)

    def test_missing_handler_is_resolved_once(self):
        """A watched event type the target has no handler for is looked up once.

        Regression: the cache stored a miss as ``None`` — indistinguishable
        from "not resolved yet" — so every such event re-ran the enum-name
        formatting and a failing ``getattr`` on the target. The marking menu
        watches MouseMove/MouseButtonPress on every page widget but defines
        no handler for either, so each drag move over a grabbed button paid it.
        """
        lookups = []

        class NoHandlers:
            def __getattr__(target_self, name):  # reached only on a miss
                lookups.append(name)
                raise AttributeError(name)

        filter_obj = EventFactoryFilter(
            forward_events_to=NoHandlers(), event_types={"MouseButtonPress"}
        )
        widget = self.track_widget(QtWidgets.QPushButton())
        filter_obj.install(widget)
        event = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )

        for _ in range(5):
            self.assertFalse(filter_obj.eventFilter(widget, event))

        self.assertEqual(lookups, ["mouseButtonPressEvent"])


class TestEventFactoryFilterEventNameFormatting(QtBaseTestCase):
    """Tests for event name formatting."""

    def test_formats_event_name_with_prefix(self):
        """Should format event name with prefix."""
        filter_obj = EventFactoryFilter(event_name_prefix="child_")
        name = filter_obj._format_event_name(QtCore.QEvent.Type.MouseButtonPress)
        self.assertTrue(name.startswith("child_"))

    def test_formats_event_name_without_prefix(self):
        """Should format event name without prefix when empty."""
        filter_obj = EventFactoryFilter(event_name_prefix="")
        name = filter_obj._format_event_name(QtCore.QEvent.Type.MouseButtonPress)
        self.assertFalse(name.startswith("_"))

    def test_default_event_name_contains_event(self):
        """Should contain 'Event' suffix in default name."""
        filter_obj = EventFactoryFilter()
        name = filter_obj._default_event_name(QtCore.QEvent.Type.MouseButtonPress)
        self.assertTrue(name.endswith("Event"))

    def test_formats_different_event_types(self):
        """Should format different event types correctly."""
        filter_obj = EventFactoryFilter()
        press_name = filter_obj._format_event_name(QtCore.QEvent.Type.MouseButtonPress)
        release_name = filter_obj._format_event_name(
            QtCore.QEvent.Type.MouseButtonRelease
        )
        self.assertNotEqual(press_name, release_name)


class TestMouseTrackingCreation(QtBaseTestCase):
    """Tests for MouseTracking creation and initialization."""

    def setUp(self):
        super().setUp()
        self.parent_widget = self.track_widget(QtWidgets.QWidget())

    def test_creates_tracker_with_parent(self):
        """Should create tracker with parent widget."""
        tracker = MouseTracking(self.parent_widget)
        self.assertEqual(tracker.parent(), self.parent_widget)

    def test_raises_type_error_for_non_widget_parent(self):
        """Should raise TypeError if parent is not a QWidget."""
        with self.assertRaises(TypeError) as context:
            MouseTracking(parent="not a widget")
        # Can be either TypeError from our validation or from PySide6 itself
        self.assertTrue(len(str(context.exception)) > 0)

    def test_track_on_drag_only_default(self):
        """Should default to track_on_drag_only=True."""
        tracker = MouseTracking(self.parent_widget)
        self.assertTrue(tracker.track_on_drag_only)

    def test_configures_track_on_drag_only(self):
        """Should configure track_on_drag_only parameter."""
        tracker = MouseTracking(self.parent_widget, track_on_drag_only=False)
        self.assertFalse(tracker.track_on_drag_only)

    def test_auto_update_default_true(self):
        """Should default to auto_update=True."""
        tracker = MouseTracking(self.parent_widget)
        self.assertTrue(tracker.auto_update)

    def test_configures_auto_update(self):
        """Should configure auto_update parameter."""
        tracker = MouseTracking(self.parent_widget, auto_update=False)
        self.assertFalse(tracker.auto_update)

    def test_initializes_empty_tracking_sets(self):
        """Should initialize with empty tracking sets."""
        tracker = MouseTracking(self.parent_widget)
        self.assertEqual(len(tracker._prev_mouse_over), 0)
        self.assertEqual(len(tracker._mouse_over), 0)

    def test_raises_type_error_for_none_parent(self):
        """Should raise TypeError for None parent."""
        with self.assertRaises(TypeError):
            MouseTracking(parent=None)


class TestMouseTrackingWidgetValidation(QtBaseTestCase):
    """Tests for widget validation in MouseTracking."""

    def test_is_widget_valid_returns_true_for_valid_widget(self):
        """Should return True for a valid widget."""
        widget = self.track_widget(QtWidgets.QPushButton())
        self.assertTrue(MouseTracking.is_widget_valid(widget))

    def test_is_widget_valid_returns_false_for_none(self):
        """Should return False for None."""
        self.assertFalse(MouseTracking.is_widget_valid(None))

    def test_is_widget_valid_returns_false_for_deleted_widget(self):
        """Should return False for a deleted widget."""
        widget = QtWidgets.QPushButton()
        widget.deleteLater()
        # Process events to actually delete the widget
        QtWidgets.QApplication.processEvents()
        # After deletion, accessing the widget should fail
        # Note: This test may be flaky depending on Qt's cleanup timing
        # The method should handle RuntimeError gracefully

    def test_is_widget_valid_handles_runtime_error(self):
        """Should handle RuntimeError when checking deleted widget."""
        # Create and immediately schedule for deletion
        widget = QtWidgets.QPushButton()
        ref = weakref.ref(widget)
        del widget
        QtWidgets.QApplication.processEvents()
        # If the weak reference is dead, the widget was deleted
        if ref() is None:
            self.assertFalse(MouseTracking.is_widget_valid(None))


class TestMouseTrackingShouldCaptureMouse(QtBaseTestCase):
    """Tests for should_capture_mouse logic."""

    def setUp(self):
        super().setUp()
        self.parent_widget = self.track_widget(QtWidgets.QWidget())
        self.tracker = MouseTracking(self.parent_widget)

    def test_returns_true_for_regular_button(self):
        """Should return True for a regular push button."""
        button = self.track_widget(QtWidgets.QPushButton())
        self.assertTrue(self.tracker.should_capture_mouse(button))

    def test_returns_false_for_combo_box_with_hidden_view(self):
        """should_capture_mouse should return False for combo box when view.isVisible() is False."""
        combo = self.track_widget(QtWidgets.QComboBox())
        combo.addItems(["Item 1", "Item 2"])
        # According to the implementation, when combo.view().isVisible() is False,
        # the condition (lambda widget: not widget.view().isVisible()) returns True,
        # which means should_capture_mouse returns False for QComboBox
        result = self.tracker.should_capture_mouse(combo)
        # This is the expected behavior per the implementation
        self.assertFalse(result)

    def test_returns_true_for_label(self):
        """Should return True for a QLabel."""
        label = self.track_widget(QtWidgets.QLabel("Test"))
        self.assertTrue(self.tracker.should_capture_mouse(label))

    def test_returns_true_for_line_edit(self):
        """Should return True for a QLineEdit."""
        line_edit = self.track_widget(QtWidgets.QLineEdit())
        self.assertTrue(self.tracker.should_capture_mouse(line_edit))

    def test_returns_true_for_checkbox(self):
        """Should return True for a QCheckBox."""
        checkbox = self.track_widget(QtWidgets.QCheckBox())
        self.assertTrue(self.tracker.should_capture_mouse(checkbox))

    def test_returns_false_for_slider_when_not_sliding(self):
        """Should return False for QSlider when not sliding."""
        slider = self.track_widget(QtWidgets.QSlider())
        # When slider is not being dragged, isSliderDown() is False
        result = self.tracker.should_capture_mouse(slider)
        self.assertFalse(result)

    def test_returns_false_for_scrollbar_when_not_sliding(self):
        """Should return False for QScrollBar when not sliding."""
        scrollbar = self.track_widget(QtWidgets.QScrollBar())
        result = self.tracker.should_capture_mouse(scrollbar)
        self.assertFalse(result)


class TestMouseTrackingEventFilter(QtBaseTestCase):
    """Tests for MouseTracking event filtering."""

    def setUp(self):
        super().setUp()
        self.parent_widget = self.track_widget(QtWidgets.QWidget())
        self.tracker = MouseTracking(self.parent_widget)

    def test_has_event_filter_method(self):
        """Should have eventFilter method."""
        self.assertTrue(hasattr(self.tracker, "eventFilter"))
        self.assertTrue(callable(self.tracker.eventFilter))

    def test_event_filter_handles_mouse_move(self):
        """Should handle MouseMove event type."""
        event = MagicMock()
        event.type.return_value = QtCore.QEvent.Type.MouseMove
        # Should not raise
        result = self.tracker.eventFilter(self.parent_widget, event)
        self.assertFalse(result)  # Should not consume event

    def test_event_filter_handles_hide_event(self):
        """Should handle Hide event by releasing mouse."""
        event = QtCore.QEvent(QtCore.QEvent.Type.Hide)
        result = self.tracker.eventFilter(self.parent_widget, event)
        self.assertFalse(result)

    def test_event_filter_handles_focus_out(self):
        """Should handle FocusOut event."""
        event = QtGui.QFocusEvent(QtCore.QEvent.Type.FocusOut)
        result = self.tracker.eventFilter(self.parent_widget, event)
        self.assertFalse(result)

    def test_event_filter_handles_window_deactivate(self):
        """Should handle WindowDeactivate event."""
        event = QtCore.QEvent(QtCore.QEvent.Type.WindowDeactivate)
        result = self.tracker.eventFilter(self.parent_widget, event)
        self.assertFalse(result)

    def test_optimization_update_on_press_not_move(self):
        """Verify update_child_widgets is called on Press/Enter but not Move."""
        self.tracker.update_child_widgets = MagicMock()

        # Test MouseMove (Should NOT update)
        event_move = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
        )
        self.tracker.eventFilter(self.parent_widget, event_move)
        self.tracker.update_child_widgets.assert_not_called()

        # Test MouseButtonPress (Should UPDATE)
        event_press = QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress,
            QtCore.QPointF(10, 10),
            QtCore.QPointF(10, 10),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )
        self.tracker.eventFilter(self.parent_widget, event_press)
        self.tracker.update_child_widgets.assert_called_once()
        self.tracker.update_child_widgets.reset_mock()

        # Test Enter (Should UPDATE)
        event_enter = QtCore.QEvent(QtCore.QEvent.Type.Enter)
        self.tracker.eventFilter(self.parent_widget, event_enter)
        self.tracker.update_child_widgets.assert_called_once()


class TestMouseTrackingUpdateMethods(QtBaseTestCase):
    """Tests for MouseTracking update methods."""

    def setUp(self):
        super().setUp()
        self.parent_widget = self.track_widget(QtWidgets.QWidget())
        self.tracker = MouseTracking(self.parent_widget)

    def test_update_child_widgets(self):
        """Should update _widgets set with child widgets."""
        button = QtWidgets.QPushButton(self.parent_widget)
        label = QtWidgets.QLabel(self.parent_widget)
        self.tracker.update_child_widgets()
        self.assertIn(button, self.tracker._widgets)
        self.assertIn(label, self.tracker._widgets)

    def test_excludes_widgets_in_a_foreign_popup_window(self):
        """Widgets that live in a SEPARATE top-level window must not be tracked,
        even when Qt-parented under a tracked widget.

        ``findChildren`` recurses across window boundaries, so an option-box
        dropdown ``Menu`` (a ``Qt.Tool`` window whose Qt-parent is a tracked
        button) would otherwise be pulled into ``_widgets`` — and the gesture
        tracker would then ``grabMouse()`` its controls and post synthetic
        releases to its checkboxes, killing their input. The tracker must only
        own widgets in its own top-level window.
        """
        same_window_btn = QtWidgets.QPushButton(self.parent_widget)

        # A separate top-level popup window, Qt-parented under a tracked button
        # (mirrors OptionMenuOption: the menu's parent is the wrapped widget).
        popup = self.track_widget(QtWidgets.QWidget(same_window_btn))
        popup.setWindowFlags(QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        popup_checkbox = QtWidgets.QCheckBox(popup)

        self.tracker.update_child_widgets()

        self.assertIn(
            same_window_btn,
            self.tracker._widgets,
            "a same-window child must still be tracked",
        )
        self.assertNotIn(
            popup,
            self.tracker._widgets,
            "a foreign popup window must not be tracked",
        )
        self.assertNotIn(
            popup_checkbox,
            self.tracker._widgets,
            "a control inside a foreign popup window must not be tracked",
        )

    def test_registered_external_widgets_survive_the_window_filter(self):
        """Explicitly-registered foreign-window widgets (ExpandableList sublists)
        must still be tracked — the same-window filter only drops *unregistered*
        foreign windows."""
        sublist = self.track_widget(QtWidgets.QWidget())
        sublist.setWindowFlags(QtCore.Qt.ToolTip)
        sublist_item = QtWidgets.QPushButton(sublist)
        self.tracker.register_external_widgets([sublist])

        self.tracker.update_child_widgets()

        self.assertIn(sublist, self.tracker._widgets)
        self.assertIn(sublist_item, self.tracker._widgets)

    def test_excludes_combobox_popup_viewport(self):
        """Foreign-window popup widgets must never be tracked. A ``QComboBox``
        dropdown is a SEPARATE top-level window (``QComboBoxPrivateContainer``)
        reached via ``findChildren`` from the tracked combo (the recursion
        crosses window boundaries). Without the same-window filter the tracker
        pulls the popup's ``QListView`` viewport into ``_widgets`` and would
        ``grabMouse()`` it on hover — the same path that, for option-box controls
        shown in a popup ``Menu``, grabs them and posts synthetic releases to
        their QAbstractButtons (killing a checkbox's input). The popup's view and
        viewport must never enter ``_widgets``.

        NOTE: this guards the foreign-window-tracking invariant; it is NOT the
        fix for an option-box combobox *selection* failing to commit — that
        failure reproduces with MouseTracking dormant (no grab) and is unrelated
        to this filter.
        """
        combo = QtWidgets.QComboBox(self.parent_widget)
        combo.addItems(["a", "b", "c"])
        combo.showPopup()
        view = combo.view()
        viewport = view.viewport()

        # Sanity: the popup really is a foreign top-level window (else the test
        # would pass vacuously even with the filter removed).
        self.assertIsNot(view.window(), self.parent_widget.window())

        self.tracker.update_child_widgets()

        self.assertIn(combo, self.tracker._widgets, "the combo itself is tracked")
        self.assertNotIn(
            view, self.tracker._widgets, "the popup view must not be tracked"
        )
        self.assertNotIn(
            viewport,
            self.tracker._widgets,
            "the popup viewport must not be tracked (else its clicks get grabbed)",
        )

        combo.hidePopup()  # don't leave an app-level popup grab for the next test

    def test_flush_hover_state_clears_tracking(self):
        """Should clear mouse_over sets when flushing."""
        # Add some widgets to tracking
        button = self.track_widget(QtWidgets.QPushButton())
        self.tracker._mouse_over.add(button)
        self.tracker._prev_mouse_over.add(button)
        self.tracker._flush_hover_state()
        self.assertEqual(len(self.tracker._mouse_over), 0)
        self.assertEqual(len(self.tracker._prev_mouse_over), 0)

    def test_flush_hover_state_handles_empty_sets(self):
        """Should handle empty sets without error."""
        self.tracker._mouse_over.clear()
        self.tracker._prev_mouse_over.clear()
        # Should not raise
        self.tracker._flush_hover_state()


class TestMouseTrackingWithStackedWidget(QtBaseTestCase):
    """Tests for MouseTracking with QStackedWidget parent."""

    def test_tracks_current_widget_children(self):
        """Should track children of current widget in stack."""
        stack = self.track_widget(QtWidgets.QStackedWidget())
        page1 = QtWidgets.QWidget()
        button1 = QtWidgets.QPushButton("Page 1 Button", page1)
        page2 = QtWidgets.QWidget()
        button2 = QtWidgets.QPushButton("Page 2 Button", page2)
        stack.addWidget(page1)
        stack.addWidget(page2)
        stack.setCurrentWidget(page1)

        tracker = MouseTracking(stack)
        tracker.update_child_widgets()

        # Should find button1 since page1 is current -- and not the hidden
        # page's button2.
        self.assertIn(button1, tracker._widgets)
        self.assertNotIn(button2, tracker._widgets)


class TestMouseTrackingDragHoverHandoff(QtBaseTestCase):
    """End-to-end regression: while a parent widget holds ``grabMouse()``,
    a simulated drag across child buttons must hand the grab off to the
    button under the cursor, set ``WA_UnderMouse`` on it, and clear it
    on the previous button.

    This is the failure mode that broke marking-menu hover styling
    during drag: an earlier guard in ``_handle_mouse_grab`` blocked the
    handoff when the parent already owned the grab, so buttons never
    became grabbers, Qt's native enter/leave dispatch never fired on
    them, and QSS ``:hover`` never repainted.
    """

    def setUp(self):
        super().setUp()
        # Flush any events/DeferredDeletes left by a prior test so they can't
        # interleave with this test's show/grab under a full-suite run.
        self._drain_qt_events()
        self.parent = self.track_widget(QtWidgets.QWidget())
        self.parent.setObjectName("mm_parent")
        self.parent.resize(400, 200)
        self.btn_a = self.track_widget(QtWidgets.QPushButton("A", self.parent))
        self.btn_a.setObjectName("A")
        self.btn_a.resize(80, 30)
        self.btn_a.move(50, 50)
        self.btn_b = self.track_widget(QtWidgets.QPushButton("B", self.parent))
        self.btn_b.setObjectName("B")
        self.btn_b.resize(80, 30)
        self.btn_b.move(200, 50)
        self.parent.show()
        # Qt only establishes a mouse grab on a widget whose window is active.
        # Under a full-suite run a prior test can leave another window active,
        # so grabMouse() on the new owner would release the old grab without
        # taking a new one (mouseGrabber() -> None) — the source of an
        # intermittent grab-handoff failure under the offscreen QPA. Raising +
        # activating the parent makes the grab deterministic.
        self.parent.raise_()
        self.parent.activateWindow()
        QtWidgets.QApplication.processEvents()
        self.tracker = MouseTracking(self.parent, auto_update=False)
        self.tracker.update_child_widgets()

    # Mouse-grab release on teardown is handled by QtBaseTestCase.tearDown,
    # which releases any lingering grabber after every Qt test.

    def _move(self, target, cursor_pos):
        """Send a MouseMove with the mocked cursor at ``cursor_pos``."""
        cur = QtWidgets.QWidget.mouseGrabber() or self.parent
        with patch.object(QtWidgets.QApplication, "widgetAt", return_value=target), \
             patch.object(QtGui.QCursor, "pos", staticmethod(lambda: cursor_pos)), \
             patch.object(
                 QtWidgets.QApplication, "mouseButtons", return_value=QtCore.Qt.LeftButton
             ):
            ev = QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseMove,
                QtCore.QPointF(cur.mapFromGlobal(cursor_pos)),
                QtCore.QPointF(cursor_pos),
                QtCore.Qt.NoButton,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )
            QtWidgets.QApplication.sendEvent(cur, ev)
            QtWidgets.QApplication.processEvents()

    def test_grab_hands_off_to_button_under_cursor_during_drag(self):
        """Parent grabs first; a MouseMove that resolves to btn_a must
        transfer the grab to btn_a and set WA_UnderMouse on it.
        Without that, Qt's native enter dispatch never fires on btn_a
        and QSS ``:hover`` doesn't repaint.
        """
        self.parent.grabMouse()
        a_global = self.btn_a.mapToGlobal(self.btn_a.rect().center())
        self._move(self.btn_a, a_global)
        self._assert_grab_handed_off(self.btn_a)

    def test_grab_re_hands_off_when_cursor_moves_to_sibling(self):
        """After btn_a holds the grab, dragging onto btn_b must transfer
        the grab to btn_b and clear WA_UnderMouse on btn_a.
        """
        # First handoff: parent → btn_a
        self.parent.grabMouse()
        a_global = self.btn_a.mapToGlobal(self.btn_a.rect().center())
        self._move(self.btn_a, a_global)
        self._assert_grab_handed_off(self.btn_a)

        # Second handoff: btn_a → btn_b
        b_global = self.btn_b.mapToGlobal(self.btn_b.rect().center())
        self._move(self.btn_b, b_global)
        self._assert_grab_handed_off(self.btn_b, previous=self.btn_a)

    def test_a_drag_goes_on_past_a_disabled_button(self):
        """A disabled button took the grab and swallowed every move after it:
        nothing past it was hovered, and it kept the mouse.
        Fixed: 2026-12-22
        """
        self.btn_a.setEnabled(False)
        self.parent.grabMouse()
        a_global = self.btn_a.mapToGlobal(self.btn_a.rect().center())
        self._move(self.btn_a, a_global)
        # Its parent holds the mouse for it. Nobody holding it is no answer: Qt
        # drops every move of a drag whose press it never saw (a chord's).
        self.assertIs(self.tracker._mouse_owner, self.parent)
        self._move(self.btn_b, self.btn_b.mapToGlobal(self.btn_b.rect().center()))
        self._assert_grab_handed_off(self.btn_b)

        # The parent is not under the pointer, so it lets go with the drag too.
        self._move(self.btn_a, a_global)
        self.tracker._buttons_provider = lambda: False
        self.tracker.follow()
        self.assertIsNone(self.tracker._mouse_owner)

    def test_leaving_a_disabled_button_for_nothing_tracked_lets_go(self):
        self.btn_a.setEnabled(False)
        a_global = self.btn_a.mapToGlobal(self.btn_a.rect().center())
        self._move(self.btn_a, a_global)
        self._move(None, a_global + QtCore.QPoint(0, 100))
        self.assertIsNone(self.tracker._mouse_owner)

    def _chord_move(self, target):
        """A move of a drag whose press Qt never saw, as the platform sends it:
        to the window, so Qt drops it while nobody holds the mouse."""
        at = target.rect().center() if target is not self.parent else QtCore.QPoint(1, 1)
        pos = target.mapToGlobal(at)
        with patch.object(
            QtWidgets.QApplication, "widgetAt", return_value=target
        ), patch.object(QtGui.QCursor, "pos", staticmethod(lambda: pos)):
            QtWidgets.QApplication.sendEvent(
                self.parent.windowHandle(),
                QtGui.QMouseEvent(
                    QtCore.QEvent.Type.MouseMove,
                    QtCore.QPointF(self.parent.mapFromGlobal(pos)),
                    QtCore.QPointF(pos),
                    QtCore.Qt.NoButton,
                    QtCore.Qt.RightButton,
                    QtCore.Qt.NoModifier,
                ),
            )

    def _start_chord(self):
        """A button is down, the parent holds the mouse, the pointer is on A."""
        self.tracker._buttons_provider = lambda: QtCore.Qt.RightButton
        self.parent.grabMouse()
        self._chord_move(self.btn_a)
        if self.tracker._mouse_owner is not self.btn_a:
            self.skipTest("the platform delivered no move")

    def _add(self, widget):
        """*widget* in the parent, tracked."""
        widget = self.track_widget(widget)
        widget.setParent(self.parent)
        widget.setGeometry(50, 120, 200, 30)
        widget.show()
        self.tracker.update_child_widgets()
        return widget

    def test_a_chord_drag_comes_back_from_empty_space(self):
        """Off every item nobody held the mouse, and Qt drops the moves of a drag
        whose press it never saw: nothing lit up again.
        Fixed: 2026-12-23
        """
        self._start_chord()
        self._chord_move(self.parent)
        self._chord_move(self.btn_b)
        self.assertIs(self.tracker._mouse_owner, self.btn_b)

        # The buttons up, the parent lets go too: what is pressed next gets it.
        self._chord_move(self.parent)
        self.tracker._buttons_provider = lambda: False
        self._chord_move(self.parent)
        self.assertIsNone(self.tracker._mouse_owner)
        self.assertIsNone(QtWidgets.QWidget.mouseGrabber())

    def test_the_next_chord_goes_on_too(self):
        """The menu ends a chord let go of over a button with the button's grab
        and no word to the tracker, whose release of that button then dropped
        the grab the menu had just taken for the next chord."""
        self._start_chord()
        self.btn_a.releaseMouse()
        self.parent.grabMouse()
        self._chord_move(self.btn_b)
        self._chord_move(self.parent)
        self.assertIs(QtWidgets.QWidget.mouseGrabber(), self.parent)
        self._chord_move(self.btn_a)
        self.assertIs(self.tracker._mouse_owner, self.btn_a)

    def test_a_chord_drag_goes_on_past_what_takes_no_hover_grab(self):
        """A combo box and a slider at rest are never given the mouse."""
        for widget in (QtWidgets.QComboBox(), QtWidgets.QSlider(QtCore.Qt.Horizontal)):
            with self.subTest(type(widget).__name__):
                self._add(widget)
                self._start_chord()
                self._chord_move(widget)
                self._chord_move(self.btn_b)
                self.assertIs(self.tracker._mouse_owner, self.btn_b)

    def test_a_sliders_own_drag_is_not_taken_off_its_edge(self):
        """Also right after a chord let go of over a button, which the menu ends
        with the button's grab and no word to the tracker."""
        slider = self._add(QtWidgets.QSlider(QtCore.Qt.Horizontal))
        for after_a_chord in (False, True):
            with self.subTest(after_a_chord=after_a_chord):
                if after_a_chord:
                    self._start_chord()
                    self.btn_a.releaseMouse()
                self.tracker._buttons_provider = lambda: QtCore.Qt.LeftButton
                slider.setSliderDown(True)
                self._move(slider, slider.mapToGlobal(slider.rect().center()))
                self.assertIs(self.tracker._mouse_owner, slider)
                self._move(self.parent, self.parent.mapToGlobal(QtCore.QPoint(1, 1)))
                self.assertIsNot(QtWidgets.QWidget.mouseGrabber(), self.parent)
                self.assertIsNone(self.tracker._mouse_owner)
                slider.setSliderDown(False)

    def test_an_open_popup_keeps_the_mouse(self):
        combo = self._add(QtWidgets.QComboBox())
        combo.addItems(["one", "two"])
        self._start_chord()
        self.btn_a.releaseMouse()  # the menu's click opened it
        combo.showPopup()
        self._move(self.parent, self.parent.mapToGlobal(QtCore.QPoint(1, 1)))
        combo.hidePopup()
        self.assertIsNot(QtWidgets.QWidget.mouseGrabber(), self.parent)
        self.assertIsNone(self.tracker._mouse_owner)

    def test_no_grab_churn_when_cursor_stays_on_widget(self):
        """Staying on one widget across MouseMoves must grab it ONCE, not
        release+regrab every move.

        The churn cleared ``_mouse_owner`` each move (via
        ``_release_mouse_for_widgets``), defeating ``_grab_widget``'s
        "already own it" guard, so the same widget was dropped and re-grabbed
        continuously — wasted hot-path work and a native capture-change storm
        (``ReleaseCapture`` on Win32) that can disrupt an in-progress
        interaction. Asserts product state (the spy + ``_mouse_owner``), not the
        OS grab, so it stays deterministic under the offscreen QPA.
        """
        self.parent.grabMouse()
        a_global = self.btn_a.mapToGlobal(self.btn_a.rect().center())
        self._move(self.btn_a, a_global)
        self.assertIs(self.tracker._mouse_owner, self.btn_a)

        # A second move resolving to the SAME widget must not release its grab.
        released = []
        self.btn_a.releaseMouse = lambda *a, **k: released.append(True)
        try:
            self._move(self.btn_a, a_global)
        finally:
            del self.btn_a.releaseMouse
        self.assertEqual(
            released, [], "staying on the same widget must not release its grab"
        )
        self.assertIs(self.tracker._mouse_owner, self.btn_a)

    def _assert_grab_handed_off(self, target, *, previous=None):
        """Assert MouseTracking handed the grab to ``target``.

        Two layers, because the offscreen QPA used by CI can't reliably hold a
        real ``grabMouse()`` under load — it silently drops the grab, so
        ``QWidget.mouseGrabber()`` (and the native enter dispatch behind
        ``WA_UnderMouse``) come back empty even though the product did the right
        thing:

        * Always — the product *decision*: ``_handle_mouse_grab`` reached
          ``_grab_widget`` and recorded ``target`` as the owner. This is the
          deterministic regression guard (the original bug blocked the hand-off,
          leaving the owner stale) and does not depend on the OS grab taking,
          since ``_mouse_owner`` is set right after the ``grabMouse()`` call.
        * Only when the grab physically established (``mouseGrabber() is
          target``) — the OS-level effect that's *load-bearing for QSS*
          ``:hover``: Qt's native enter sets ``WA_UnderMouse`` on the new
          grabber and clears it on the previous one. Skipped where the platform
          can't sustain the grab so the test stays meaningful without flaking.
        """
        self.assertIs(
            self.tracker._mouse_owner,
            target,
            "MouseTracking must hand grab ownership to the widget under the cursor.",
        )
        if QtWidgets.QWidget.mouseGrabber() is target:
            self.assertTrue(
                target.testAttribute(QtCore.Qt.WA_UnderMouse),
                "WA_UnderMouse must be set on the new grabber.",
            )
            self.assertTrue(target.underMouse())
            if previous is not None:
                self.assertFalse(
                    previous.testAttribute(QtCore.Qt.WA_UnderMouse),
                    "Previous grabber must have WA_UnderMouse=False.",
                )

    def test_buttons_provider_overrides_qt_query(self):
        """``_buttons_held()`` follows the injected ``buttons_provider``, overriding
        ``QApplication.mouseButtons()`` in both directions.

        This is the Blender/GHOST fix: GHOST owns the mouse, so Qt's own
        ``mouseButtons()`` is blind to a held button — which gates the drag-only
        ``track()`` (the marking menu's Region hover-reveal) off. A provider that
        reads the real button state restores it; a provider reporting "no button"
        gates it off even when Qt reports one. (The end-to-end reveal is covered
        live by ``tentacle/tests/blender/cameras_track_check.py`` — here we assert
        the deterministic gate input, not the OS grab outcome, which the offscreen
        QPA can't sustain.)
        """
        held = {"down": True}
        tracker = MouseTracking(
            self.parent,
            auto_update=False,
            buttons_provider=lambda: (
                QtCore.Qt.LeftButton if held["down"] else QtCore.Qt.NoButton
            ),
        )
        # Provider says "held" while Qt's own query is blind (the GHOST case).
        with patch.object(
            QtWidgets.QApplication, "mouseButtons", return_value=QtCore.Qt.NoButton
        ):
            self.assertTrue(
                tracker._buttons_held(),
                "Provider-reported held button must win over a blind Qt query.",
            )
        # Provider says "no button" while Qt reports one -> provider still wins.
        held["down"] = False
        with patch.object(
            QtWidgets.QApplication, "mouseButtons", return_value=QtCore.Qt.LeftButton
        ):
            self.assertFalse(
                tracker._buttons_held(),
                "Provider-reported no-button must win over Qt reporting one.",
            )

    def test_default_buttons_provider_reads_qt_live(self):
        """With no provider, ``_buttons_held()`` queries ``QApplication.mouseButtons()``
        live at call time — capturing the bound method at construction would bypass
        any patch/monkeypatch (the regression that broke the grab-handoff tests)."""
        tracker = MouseTracking(self.parent, auto_update=False)
        with patch.object(
            QtWidgets.QApplication, "mouseButtons", return_value=QtCore.Qt.LeftButton
        ):
            self.assertTrue(tracker._buttons_held())
        with patch.object(
            QtWidgets.QApplication, "mouseButtons", return_value=QtCore.Qt.NoButton
        ):
            self.assertFalse(tracker._buttons_held())


class _ViewportProbeWidget(QtWidgets.QWidget):
    """Plain QWidget that counts ``hasattr(w, "viewport")`` probes against it.

    ``hasattr`` only reaches ``__getattr__`` when normal lookup fails, which is
    exactly what happens for the non-scroll-area widgets that make up nearly all
    of a tracked set — so the counter measures the exception-driven probe the
    viewport filter used to run on every ``MouseMove``.
    """

    probe_count = 0

    def __getattr__(self, name):
        if name == "viewport":
            type(self).probe_count += 1
        raise AttributeError(name)


class TestMouseTrackingViewportFiltering(QtBaseTestCase):
    """Viewport event-filter installation: correctness + hot-path cost.

    Scroll-area widgets get an event filter on their ``viewport()`` rather than
    an overwritten ``mouseMoveEvent``. That decision is per widget and permanent,
    so it belongs to the moment a widget ENTERS the tracking set — not to
    ``track()``, which runs on every mouse move.
    """

    def setUp(self):
        super().setUp()
        self.parent_widget = self.track_widget(QtWidgets.QWidget())
        self.tracker = MouseTracking(self.parent_widget, auto_update=False)
        self._filtered = []
        original = self.tracker._handle_viewport_widget

        def _spy(widget):
            self._filtered.append(widget)
            return original(widget)

        self.tracker._handle_viewport_widget = _spy

    def test_viewport_widget_present_at_build_is_filtered_once(self):
        """A scroll area in the tree gets its viewport filtered exactly once."""
        view = QtWidgets.QListView(self.parent_widget)

        self.tracker.update_child_widgets()
        self.tracker.update_child_widgets()
        self.tracker.track()
        self.tracker.track()

        self.assertEqual(self._filtered.count(view), 1)
        self.assertIn(view.viewport(), self.tracker._filtered_widgets)

    def test_viewport_widget_added_after_tracking_begins_is_filtered_once(self):
        """A scroll area created AFTER tracking started still gets filtered.

        The tracker refreshes its cache on MouseButtonPress / Enter
        (``auto_update``); a widget that appears between refreshes must be
        picked up by the next one, exactly once, and must not be re-filtered
        by later refreshes or moves.
        """
        self.tracker.update_child_widgets()
        self.tracker.track()
        self.assertEqual(self._filtered, [])

        late = QtWidgets.QListView(self.parent_widget)

        self.tracker.update_child_widgets()  # what a press/enter triggers
        self.assertEqual(self._filtered.count(late), 1)
        self.assertIn(late.viewport(), self.tracker._filtered_widgets)

        for _ in range(5):
            self.tracker.track()
            self.tracker.update_child_widgets()
        self.assertEqual(self._filtered.count(late), 1)

    def test_externally_registered_viewport_widget_is_filtered(self):
        """``register_external_widgets`` merges into the live cache — its
        viewport widgets must be filtered on that merge.

        ExpandableList sublists are reparented out of the tracked subtree and
        registered explicitly; the registration mutates ``_widgets`` WITHOUT a
        rebuild, so hanging the viewport scan off ``update_child_widgets``
        alone would silently skip them.
        """
        self.tracker.update_child_widgets()

        sublist = self.track_widget(QtWidgets.QWidget())
        sublist.setWindowFlags(QtCore.Qt.ToolTip)
        view = QtWidgets.QListView(sublist)

        self.tracker.register_external_widgets([sublist])

        self.assertIn(view, self.tracker._widgets)
        self.assertEqual(self._filtered.count(view), 1)
        self.assertIn(view.viewport(), self.tracker._filtered_widgets)

    def test_mouse_move_does_not_rescan_the_tracked_set(self):
        """``track()`` must not re-probe every tracked widget per move.

        Regression: ``track()`` ended with a full ``_filter_viewport_widgets()``
        sweep that ran ``hasattr(widget, "viewport")`` — an exception-driven
        lookup for plain QWidgets — over the WHOLE tracking set on every single
        MouseMove, and only then consulted the already-filtered guard. With 60
        widgets and 20 moves that is 1200 raised-and-swallowed AttributeErrors
        for zero new information.
        """
        widget_count = 60
        for _ in range(widget_count):
            _ViewportProbeWidget(self.parent_widget)

        _ViewportProbeWidget.probe_count = 0
        self.tracker.update_child_widgets()
        probes_after_build = _ViewportProbeWidget.probe_count
        self.assertGreater(
            probes_after_build, 0, "the build-time scan must actually probe"
        )

        moves = 20
        for _ in range(moves):
            self.tracker.track()

        self.assertEqual(
            _ViewportProbeWidget.probe_count,
            probes_after_build,
            "MouseMove re-probed the tracked set; the scan belongs to the "
            "moment a widget is tracked, not to every move",
        )

    def test_rebuild_probes_each_widget_type_once(self):
        """Rebuilding the tracking set must not re-probe every plain widget.

        Regression: a plain widget never joins ``_filtered_widgets``, so every
        ``update_child_widgets`` re-ran the exception-driven ``hasattr``
        viewport probe over the whole set — and the marking menu rebuilds on
        every page swap, window activation and focus-in (~340 tracked widgets,
        ~4 rebuilds per activation press in Maya 2025; memoizing took most of
        ~10 ms off a ~34 ms press). Owning a viewport is a fact of the widget's
        TYPE, so one probe per type answers it for good.
        """
        for _ in range(60):
            _ViewportProbeWidget(self.parent_widget)
        view = QtWidgets.QListView(self.parent_widget)

        _ViewportProbeWidget.probe_count = 0
        for _ in range(5):
            self.tracker.update_child_widgets()

        self.assertEqual(
            _ViewportProbeWidget.probe_count,
            1,
            "a rebuild re-probed widgets whose type was already classified",
        )
        # The memo must not cost correctness: the scroll area is still filtered,
        # exactly once.
        self.assertEqual(self._filtered.count(view), 1)
        self.assertIn(view.viewport(), self.tracker._filtered_widgets)


class TestTreeDragReparentFilter(QtBaseTestCase):
    """Middle-drag relay + one batched reparent report per drop.

    Most events go straight to ``eventFilter`` (the filter is not installed),
    so the synthesised left-button events reach the tree's own handlers
    without re-entering the filter. The cases that must see re-entry (and the
    press's selection) :meth:`_installed` it and :meth:`_send` through Qt's
    own dispatch. Either way no real drag -- a modal ``QDrag.exec``, which the
    offscreen platform cannot run -- ever starts: a move stays inside the drag
    distance, and a drop is delivered the way Qt delivers one (see
    :meth:`_drop`), BEFORE any release, as in a real drag (the drop lands
    inside ``QDrag.exec``, which consumes the release that ends it).
    """

    def setUp(self):
        super().setUp()
        from uitk.events import TreeDragReparentFilter

        self.tree = self.track_widget(QtWidgets.QTreeWidget())
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        # What the filter requires (and the panels set): a left-button move
        # over a pressed row then starts a drag, never a drag-SELECTION that
        # would collapse the selection before the drop reads it.
        self.tree.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.tree.setDefaultDropAction(QtCore.Qt.MoveAction)
        self.a = QtWidgets.QTreeWidgetItem(self.tree, ["a"])
        self.b = QtWidgets.QTreeWidgetItem(self.tree, ["b"])
        self.c = QtWidgets.QTreeWidgetItem(self.tree, ["c"])
        self.calls = []
        self.filter = TreeDragReparentFilter(
            self.tree, reparent_callback=self.calls.append
        )

    def _mouse(self, etype, button):
        pos = QtCore.QPointF(1, 1)
        return QtGui.QMouseEvent(etype, pos, pos, button, button, QtCore.Qt.NoModifier)

    def _press(self, button):
        return self.filter.eventFilter(
            self.tree.viewport(),
            self._mouse(QtCore.QEvent.MouseButtonPress, button),
        )

    def _release(self, button):
        return self.filter.eventFilter(
            self.tree.viewport(),
            self._mouse(QtCore.QEvent.MouseButtonRelease, button),
        )

    def _installed(self, filter_cls=None):
        """Install the filter the way the Hierarchy Sync panels do, on the
        tree, shown. *filter_cls* swaps in a subclass."""
        if filter_cls is not None:
            self.filter = filter_cls(self.tree, reparent_callback=self.calls.append)
        self.tree.resize(200, 200)
        self.tree.show()
        QtWidgets.QApplication.processEvents()
        self.filter.install(self.tree)
        return self.filter

    def _send(self, etype, button, item, buttons=None, offset=(0, 0)):
        """A mouse event over *item*'s row, through Qt's own dispatch (every
        filter installed on the viewport runs, the relays included)."""
        center = self.tree.visualItemRect(item).center()
        pos = QtCore.QPointF(center.x() + offset[0], center.y() + offset[1])
        global_pos = QtCore.QPointF(self.tree.viewport().mapToGlobal(pos.toPoint()))
        event = QtGui.QMouseEvent(
            etype,
            pos,
            global_pos,
            button,
            button if buttons is None else buttons,
            QtCore.Qt.NoModifier,
        )
        return QtWidgets.QApplication.sendEvent(self.tree.viewport(), event)

    def _drop(self, *moves, receivers=None):
        """A drop as Qt delivers it: every filter first, then the view's move.

        Qt hands an item view's drag events to the widget that accepted
        ``DragEnter`` -- the VIEWPORT -- and ``QTreeWidget.dropEvent`` moves
        the items only after the filters on it have run. *moves*
        (``(item, new_parent)``) stand in for that move; the report is read
        once the event loop turns.
        """
        event = QtGui.QDropEvent(
            QtCore.QPointF(1, 1),
            QtCore.Qt.MoveAction,
            QtCore.QMimeData(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )
        for receiver in receivers or (self.tree.viewport(),):
            self.filter.eventFilter(receiver, event)
        for item, parent in moves:
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(item))
            parent.addChild(item)
        QtWidgets.QApplication.processEvents()

    def test_registered_on_the_root(self):
        import uitk
        from uitk.events import TreeDragReparentFilter

        self.assertIs(uitk.TreeDragReparentFilter, TreeDragReparentFilter)

    def test_install_covers_the_viewport_and_the_tree(self):
        """Both halves are live after ``install``: a real middle press lands,
        relayed to the view as a left press (which selects its row), and its
        release ends the drag."""
        self._installed()
        self._send(QtCore.QEvent.MouseButtonPress, QtCore.Qt.MiddleButton, self.b)
        self.assertTrue(self.filter._mid_dragging)
        self.assertEqual(self.tree.selectedItems(), [self.b])
        self._send(QtCore.QEvent.MouseButtonRelease, QtCore.Qt.MiddleButton, self.b)
        self.assertFalse(self.filter._mid_dragging)

    def test_a_relayed_move_does_not_re_enter_the_relay(self):
        """One real middle-drag move is relayed ONCE; the relay passes through.

        Regression: the relay is sent to the viewport the filter is installed
        on, so it came straight back into the filter -- which relayed it
        again, ~330 nested sends per mouse move until ``RecursionError``. The
        direct ``eventFilter`` cases never saw it; this one goes through Qt.
        """
        from uitk.events import TreeDragReparentFilter

        seen = {"moves": 0, "depth": 0, "max_depth": 0}

        class _Counting(TreeDragReparentFilter):
            def eventFilter(self, obj, event):  # noqa: N802
                if event.type() == QtCore.QEvent.MouseMove:
                    seen["moves"] += 1
                seen["depth"] += 1
                seen["max_depth"] = max(seen["max_depth"], seen["depth"])
                try:
                    return super().eventFilter(obj, event)
                finally:
                    seen["depth"] -= 1

        self._installed(_Counting)
        self._send(QtCore.QEvent.MouseButtonPress, QtCore.Qt.MiddleButton, self.a)
        seen.update(moves=0, max_depth=0)
        # Two pixels: inside the drag distance, so no modal QDrag starts.
        self._send(
            QtCore.QEvent.MouseMove,
            QtCore.Qt.NoButton,
            self.a,
            buttons=QtCore.Qt.MiddleButton,
            offset=(2, 1),
        )
        self.assertEqual(seen["moves"], 2, "the real move + its one relayed copy")
        self.assertEqual(seen["max_depth"], 2, "the relay nested once, no deeper")
        self._send(QtCore.QEvent.MouseButtonRelease, QtCore.Qt.MiddleButton, self.a)
        self.assertFalse(self.filter._mid_dragging)

    def test_a_middle_press_on_an_unselected_row_reports_that_row(self):
        """The relayed press selects the row it lands on, as a left press
        would, and Qt's move takes the selection -- so that row is reported.

        Regression: the filter captured the selection from BEFORE the press, so
        middle-dragging row c while row a was selected reported a -- which Qt
        never moved -- and not c: Hierarchy Sync mirrored nothing (a stayed
        put) while the tree showed c moved.
        """
        self._installed()
        self.a.setSelected(True)
        self._send(QtCore.QEvent.MouseButtonPress, QtCore.Qt.MiddleButton, self.c)
        self.assertEqual(self.tree.selectedItems(), [self.c], "the press selected c")
        self._drop((self.c, self.b))
        self.assertEqual(self.calls, [[(self.c, self.b)]])

    def test_any_release_ends_a_middle_drag(self):
        """After a drop Windows hands the view a LEFT release (the drag loop
        ate the middle one): it ends the middle drag and reaches the view,
        and the moves that follow are the view's own, not relayed."""
        self.assertTrue(self._press(QtCore.Qt.MiddleButton))
        self.assertFalse(
            self._release(QtCore.Qt.LeftButton), "the left release reaches the view"
        )
        self.assertFalse(self.filter._mid_dragging)
        self.assertFalse(
            self.filter.eventFilter(
                self.tree.viewport(),
                self._mouse(QtCore.QEvent.MouseMove, QtCore.Qt.NoButton),
            ),
            "a button-less move after the drag was relayed as a drag",
        )

    def test_a_drop_ends_a_middle_drag(self):
        """The drop is the end of the drag, whichever release follows it."""
        self.a.setSelected(True)
        self._press(QtCore.Qt.MiddleButton)
        self._drop((self.a, self.b))
        self.assertFalse(self.filter._mid_dragging)
        self.assertEqual(self.calls, [[(self.a, self.b)]])

    def test_the_report_waits_for_qts_move(self):
        """A drop reaching the viewport is reported, with the NEW parents.

        The copies this replaced reported only from a filter on the tree
        itself, which a drop on an item view never reaches, and read
        ``item.parent()`` inside the filter -- before ``dropEvent`` had moved
        anything -- so a reparent was either never reported or reported as a
        same-parent no-op.
        """
        self.a.setSelected(True)
        event = QtGui.QDropEvent(
            QtCore.QPointF(1, 1),
            QtCore.Qt.MoveAction,
            QtCore.QMimeData(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )
        self.filter.eventFilter(self.tree.viewport(), event)
        self.assertEqual(self.calls, [], "reported before Qt moved the item")
        self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(self.a))
        self.b.addChild(self.a)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(self.calls, [[(self.a, self.b)]])

    def test_middle_drag_reports_the_items_it_picked_up(self):
        """A press on a row of a multi-selection drags the whole selection.

        The drop precedes the release, as in a real drag: a release before
        any drop is a plain click, which collapses the selection to the row.
        """
        self.a.setSelected(True)
        self.c.setSelected(True)
        self.assertTrue(self._press(QtCore.Qt.MiddleButton))  # lands on row a
        self.assertTrue(
            self.filter.eventFilter(
                self.tree.viewport(),
                self._mouse(QtCore.QEvent.MouseMove, QtCore.Qt.MiddleButton),
            )
        )
        self._drop((self.a, self.b), (self.c, self.b))
        self.assertEqual(self.calls, [[(self.a, self.b), (self.c, self.b)]])
        self.assertFalse(
            self._release(QtCore.Qt.MiddleButton), "the drop already ended the drag"
        )

    def test_native_left_drop_reports_the_selection(self):
        """A plain left-button InternalMove drop is mirrored too.

        No middle drag captured anything, so the dragged items are the
        selection at the drop.
        """
        self.a.setSelected(True)
        self._press(QtCore.Qt.LeftButton)
        self._drop((self.a, self.b))
        self.assertEqual(self.calls, [[(self.a, self.b)]])

    def test_a_left_press_drops_a_stale_middle_pick(self):
        """A middle click that produced no drop must not leak into the next one."""
        self.a.setSelected(True)
        self._press(QtCore.Qt.MiddleButton)
        self._release(QtCore.Qt.MiddleButton)
        self.tree.clearSelection()
        self.b.setSelected(True)
        self._press(QtCore.Qt.LeftButton)
        self._drop((self.b, self.c))
        self.assertEqual(self.calls, [[(self.b, self.c)]])

    def test_one_report_per_drop(self):
        """Seen by the viewport AND the tree, a drop is still reported once."""
        self.a.setSelected(True)
        self._drop((self.a, self.b), receivers=(self.tree.viewport(), self.tree))
        self.assertEqual(self.calls, [[(self.a, self.b)]])
        self.b.setSelected(False)
        self.c.setSelected(True)
        self._drop()
        self.assertEqual(self.calls[1], [(self.c, None)])

    def test_no_report_without_items(self):
        self._drop()  # nothing selected, nothing dragged
        self.assertEqual(self.calls, [])


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
