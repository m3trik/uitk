# !/usr/bin/python
# coding=utf-8
"""Event handling utilities for Qt applications.

This module provides event filters and mouse tracking utilities for
enhanced widget interaction and event management.

Classes:
    EventFactoryFilter: Dynamic event filter with lazy handler resolution
        and scoped widget control. Allows forwarding events to custom handlers.
    MouseTracking: QObject subclass providing mouse enter/leave events for
        QWidget child widgets, useful for hover detection.
    TreeDragReparentFilter: Middle-button drag-to-reparent on a QTreeWidget,
        every drop reported to the host as one batch of (item, new parent).

Example:
    Using EventFactoryFilter to handle child widget events::

        class MyHandler:
            def child_mouseButtonPressEvent(self, widget, event):
                print(f"Clicked on {widget.objectName()}")

        handler = MyHandler()
        filter = EventFactoryFilter(
            forward_events_to=handler,
            event_name_prefix="child_",
            event_types={"MouseButtonPress"}
        )
        filter.install(my_widget)

    Using MouseTracking for hover effects::

        # MouseTracking has no Qt signals — it delivers synthetic
        # Enter/Leave/Move events to the child widgets under the cursor,
        # so the widgets' own event handlers (enterEvent/leaveEvent) fire.
        tracker = MouseTracking(parent_widget)
"""
# PEP 604 unions (``str | int``) appear in this module's signature
# annotations. Without this import they are evaluated at def-time and raise
# TypeError on Python 3.9 (a supported PySide2/Maya-2023 target), crashing the
# whole import. Deferring annotation evaluation keeps them as strings.
from __future__ import annotations

import weakref
from typing import Iterable
from qtpy import QtWidgets, QtCore, QtGui
import pythontk as ptk

#: EventFactoryFilter's handler-cache default: "not resolved yet", as opposed to
#: a cached ``None`` ("resolved: the target has no handler").
_UNRESOLVED = object()


class EventFactoryFilter(QtCore.QObject):
    """Efficient dynamic event filter with lazy handler resolution and scoped widget control.

    Parameters:
        parent (QObject): Optional parent object.
        forward_events_to (object): Target object that defines the event handler methods.
        event_name_prefix (str): Prefix prepended to handler method names. Example: 'child_' → 'child_mouseButtonPressEvent'.
        event_types (set[str | int]): Event types to watch, given as QEvent.Type enums or their string names.
        propagate_to_children (bool): If False (default), only calls handlers for widgets explicitly passed to `install()`.
    """

    def __init__(
        self,
        parent: QtCore.QObject = None,
        forward_events_to: object = None,
        event_name_prefix: str = "",
        event_types: set[str | int] = None,
        propagate_to_children: bool = False,
    ):
        super().__init__(parent)
        self.forward_events_to = forward_events_to or self
        self.event_name_prefix = event_name_prefix
        self.event_types: set[int] = {
            self._normalize_event_type(e) for e in (event_types or set())
        }
        self.propagate_to_children = propagate_to_children
        self._handler_cache: dict[tuple[int, int], callable | None] = {}
        self._installed_widgets: "weakref.WeakSet[QtCore.QObject]" = weakref.WeakSet()

    def install(self, widgets: QtCore.QObject | Iterable[QtCore.QObject]):
        """Install this event filter on one or more widgets."""

        for w in ptk.make_iterable(widgets):
            w.installEventFilter(self)
            if not self.propagate_to_children:
                self._installed_widgets.add(w)
                self._track_widget_lifecycle(w)

    def _track_widget_lifecycle(self, widget: QtCore.QObject):
        """Connect destroyed signal so we can auto-uninstall tracked widgets."""

        wr = weakref.ref(widget)

        def _on_destroyed(obj=None, wr=wr):
            dead_widget = wr()
            if dead_widget:
                self.uninstall(dead_widget)

        widget.destroyed.connect(_on_destroyed)

    def uninstall(self, widgets: QtCore.QObject | Iterable[QtCore.QObject]):
        """Uninstall this event filter from one or more widgets."""
        for w in ptk.make_iterable(widgets):
            try:
                w.removeEventFilter(self)
            except RuntimeError:
                # Object might be already deleted (C++ side)
                pass
            self._installed_widgets.discard(w)

    def is_installed(self, widget: QtCore.QObject) -> bool:
        """Return whether a widget is being tracked (only valid if propagate_to_children=False)."""
        return widget in self._installed_widgets

    def eventFilter(self, widget: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """Event filter method that processes events and calls the appropriate handler."""
        try:
            if widget is None:
                return False
        except RuntimeError:
            return False

        etype = event.type()

        if etype not in self.event_types:
            return False

        if not self.propagate_to_children and widget not in self._installed_widgets:
            return False

        cache_key = (id(self.forward_events_to), etype)
        # A miss is cached as None too, so .get() needs a distinct default: a
        # watched type the target has no handler for (MouseMove on a marking
        # menu page) must not re-run the name formatting + failing getattr on
        # every event.
        handler = self._handler_cache.get(cache_key, _UNRESOLVED)
        if handler is _UNRESOLVED:
            method_name = self._format_event_name(etype)
            handler = getattr(self.forward_events_to, method_name, None)
            self._handler_cache[cache_key] = handler

        if handler:
            try:
                return bool(handler(widget, event))
            except RuntimeError:
                return False

        return False

    def _normalize_event_type(self, etype: str | int) -> int:
        """Normalize event type to an integer value."""
        if isinstance(etype, int):
            return etype
        try:
            return getattr(QtCore.QEvent.Type, etype)
        except AttributeError:
            raise ValueError(f"Invalid QEvent type string: '{etype}'")

    def _default_event_name(self, event_type: int) -> str:
        """Return a default event name based on the event type."""
        try:  # Try to get name via QEvent.Type, fallback to int
            enum_member = QtCore.QEvent.Type(event_type)
            name = enum_member.name  # PySide6>=6.2
        except Exception:  # Fallback: manually map or just use the integer value
            name = f"Type{int(event_type)}"
        return (
            name[0].lower() + name[1:] + "Event" if name else f"type{event_type}Event"
        )

    def _format_event_name(self, event_type: int) -> str:
        return f"{self.event_name_prefix}{self._default_event_name(event_type)}"


class MouseTracking(QtCore.QObject, ptk.LoggingMixin):
    """MouseTracking is a QObject subclass that provides mouse enter and leave events for QWidget child widgets.
    It uses event filtering to track the mouse movement and send enter and leave events to the child widgets.

    Attributes:
        _prev_mouse_over (list): List of widgets that were previously under the mouse cursor.
        _mouse_over (list): List of widgets that are currently under the mouse cursor.
        _widgets (set): Set of child widgets of the parent.
        _filtered_widgets (set): Set of widgets that have been processed for special handling (widgets with a viewport).
        logger (Logger): Instance of a logger that logs mouse tracking events.

    Methods:
        eventFilter(self, widget, event): Filters events to track mouse move events and button press/release events.
        should_capture_mouse(self, widget): Checks if a widget should capture the mouse.
        track(self): Updates tracking data and sends enter, leave, and release events to widgets.
        follow(self): Does what a mouse move does, for content that moved under a still pointer.

    Parameters:
        parent (QWidget): Parent widget for the MouseTracking object.
        track_on_drag_only (bool, optional): If True, tracks mouse movement only when dragging. Defaults to True.
        log_level (int, optional): Logging level. Defaults to logging.WARNING.

    Raises:
        TypeError: If parent is not a QWidget derived type.
    """

    def __init__(
        self,
        parent,
        track_on_drag_only: bool = True,
        log_level="WARNING",
        auto_update: bool = True,
        buttons_provider=None,
    ):
        super().__init__(parent)

        if not isinstance(parent, QtWidgets.QWidget):
            raise TypeError("Parent must be a QWidget derived type")

        self.logger.setLevel(log_level)

        self.track_on_drag_only = track_on_drag_only
        self.auto_update = auto_update
        # Strategy hook for "is a mouse button held". ``None`` (default) queries Qt
        # live at call time (so patches/monkeypatches of QApplication.mouseButtons
        # are honored — never capture the bound method here); a host whose native
        # loop owns the mouse (Blender's GHOST) injects a provider that reads the
        # real button state, because Qt's query is blind to presses it never saw.
        # Without that, the drag-gated track() (Region hover-reveal + grab handoff)
        # never fires under such a host.
        self._buttons_provider = buttons_provider
        self._prev_mouse_over: set[QtWidgets.QWidget] = set()
        self._mouse_over: set[QtWidgets.QWidget] = set()
        self._filtered_widgets: "weakref.WeakSet[QtWidgets.QWidget]" = weakref.WeakSet()
        # Widget type -> owns a viewport. See _owns_viewport.
        self._viewport_by_type: dict[type, bool] = {}
        self._extra_widgets: "weakref.WeakSet[QtWidgets.QWidget]" = weakref.WeakSet()
        self._mouse_owner: QtWidgets.QWidget | None = None
        # The parent held the mouse when this drag took it. See _hand_back.
        self._from_parent = False
        # Gated by MarkingMenu.enable_input_logging — keeps the grab-handoff debug
        # records (and their objectName lookups) off the hot path unless a repro
        # is being recorded.
        self._input_logging_on = False

        parent.installEventFilter(self)

    def _buttons_held(self) -> bool:
        """Whether a mouse button is currently held, via the injected provider.

        See ``buttons_provider`` in :meth:`__init__`. With no provider, queries
        ``QApplication.mouseButtons()`` live (looked up at call time, not cached).
        Falls back to that same query if a provider raises, so a misbehaving host
        hook degrades to default behavior rather than killing hover tracking.
        """
        provider = self._buttons_provider
        if provider is None:
            return bool(QtWidgets.QApplication.mouseButtons())
        try:
            return bool(provider())
        except Exception:
            return bool(QtWidgets.QApplication.mouseButtons())

    def should_capture_mouse(self, widget):
        """Checks if a widget should capture the mouse."""
        widget_conditions = [
            # (QtWidgets.QPushButton, lambda widget: not widget.isDown()),
            (QtWidgets.QComboBox, lambda widget: not widget.view().isVisible()),
            (QtWidgets.QSlider, lambda widget: not widget.isSliderDown()),
            (QtWidgets.QScrollBar, lambda widget: not widget.isSliderDown()),
        ]
        for widget_type, condition in widget_conditions:
            if isinstance(widget, widget_type) and condition(widget):
                self.logger.debug(
                    f"Not capturing mouse for {widget_type.__name__} under specified condition"
                )
                return False
        return True

    def register_external_widgets(self, widgets):
        """Register widgets that should receive synthesized Enter/Leave events
        even though they are not children of the tracked parent.

        This is used for widgets reparented outside the tracked subtree (e.g.
        ExpandableList sublists, which are reparented to the window to avoid
        clipping) that need to participate in mouse-grab drag tracking.

        Parameters:
            widgets: Iterable of QWidget instances to register.
        """
        cache = getattr(self, "_widgets", None)
        for w in widgets:
            if w is None:
                continue
            self._extra_widgets.add(w)
            # Merge into the live tracking set immediately so registration
            # after the cache was last built (e.g. sublists created during
            # populate) takes effect without waiting for the next refresh.
            if cache is not None:
                try:
                    cache.add(w)
                    descendants = w.findChildren(QtWidgets.QWidget)
                except RuntimeError:
                    continue
                cache.update(descendants)
                # This merge mutates the tracking set without a rebuild, so it
                # owns the viewport scan for what it just added (scoped to the
                # new widgets: a full rescan here would be O(tracked) per
                # registration, and populate registers one sublist at a time).
                self._filter_viewport_widgets((w, *descendants))

    def update_child_widgets(self):
        """Updates the set of child widgets of the parent."""
        parent = self.parent()
        if hasattr(parent, "currentWidget") and callable(parent.currentWidget):
            current = parent.currentWidget()
            container = current if current else None
        else:
            container = parent
        widgets = (
            container.findChildren(QtWidgets.QWidget) if container is not None else []
        )

        # Keep only widgets in the SAME top-level window as the tracked container.
        # findChildren() recurses the QObject parent tree ACROSS window
        # boundaries, so a popup merely Qt-parented to a tracked widget — e.g. an
        # option-box dropdown Menu (a Qt.Tool window whose parent is the wrapped
        # button on a marking-menu page) — gets pulled in. The tracker would then
        # grabMouse() that popup's controls on hover and post a synthetic release
        # to its QAbstractButtons (checkboxes), killing their input. Such popups
        # own their own input and must be ignored. Explicitly-registered
        # foreign-window widgets (ExpandableList sublists) are re-added below via
        # _extra_widgets, so this filter never drops those.
        if container is not None:
            ref_window = container.window()
            widgets = [w for w in widgets if w.window() is ref_window]

        # External widgets (e.g. ExpandableList sublists reparented to the
        # window) are not in the parent's child tree, so we expand each one
        # to include its descendants — otherwise items added inside a
        # registered sublist would not receive synthesized hover events.
        extras = set()
        for w in self._extra_widgets:
            if w is None:
                continue
            try:
                extras.add(w)
                extras.update(w.findChildren(QtWidgets.QWidget))
            except RuntimeError:
                continue

        self._widgets: set[QtWidgets.QWidget] = set(widgets) | extras

        # Scroll-area widgets are given an event filter on their viewport. That
        # is a one-shot, per-widget decision, so it is made here — when a widget
        # enters the tracking set — not per MouseMove.
        self._filter_viewport_widgets()

    def follow(self):
        """Take in where the pointer is, as each mouse move does: :meth:`track`
        during a drag, let go of everything outside one.

        For a widget whose content moved under a pointer that did not.
        """
        if self.track_on_drag_only and not self._buttons_held():
            self._flush_hover_state()
        else:
            self.track()

    def track(self):
        """Drive enter/leave + grab handoff for whatever's under the cursor.

        Two mechanisms run in parallel:

          1. Synthetic ``QEnterEvent`` / ``QEvent.Leave`` dispatched here.
             This is the fallback path for non-grabbable widgets (e.g.
             :class:`Region`, ExpandableList sublists) which need hover
             notifications but can't take ``grabMouse``.

          2. Native enter/leave dispatched by Qt when
             :meth:`_handle_mouse_grab` transfers the grab to the cursor's
             top widget.  This path is what drives ``QStyleSheetStyle``'s
             ``:hover`` repaint — QSS subscribes to ``QHoverEvent`` (which
             Qt fires alongside the native enter/leave on a grab handoff),
             *not* to the synthetic ``QEnterEvent`` we send in (1).

        Both paths fire for grabbable widgets (the synthetic dispatch
        is harmless redundancy there), only path (1) for non-grabbable.
        Removing the grab handoff in (2) — even keeping (1) — silently
        breaks QSS ``:hover`` during a parent-grab drag (the marking-menu
        failure mode).
        """
        if (
            self._mouse_owner is not None
            and QtWidgets.QWidget.mouseGrabber() is not self._mouse_owner
        ):
            # Let go of behind us: that drag is over.
            self._mouse_owner = None
            self._from_parent = False

        cursor_pos = QtGui.QCursor.pos()
        top_widget = QtWidgets.QApplication.widgetAt(cursor_pos)

        is_tracked = top_widget in self._widgets
        new_mouse_over = {top_widget} if is_tracked else set()

        # Release only the widgets the cursor has LEFT. Releasing the widget
        # we're still over — then re-grabbing it in _handle_mouse_grab below —
        # churned releaseMouse()/grabMouse() on every MouseMove: each release
        # cleared _mouse_owner, defeating _grab_widget's "already own it" guard,
        # so the same widget was dropped and re-grabbed continuously. Every
        # release posts a native capture-change (ReleaseCapture on Win32), so the
        # churn was wasted hot-path work and a latent way to disrupt an
        # in-progress interaction. The cross-widget handoff (the QSS :hover path)
        # still fires because a real widget change leaves a non-empty difference.
        self._release_mouse_for_widgets(self._mouse_over - new_mouse_over)
        self._mouse_over = new_mouse_over

        for widget in self._prev_mouse_over - self._mouse_over:
            if self.is_widget_valid(widget):
                self._send_leave_event(widget)

        for widget in self._mouse_over - self._prev_mouse_over:
            if self.is_widget_valid(widget):
                self._send_enter_event(widget)

        # Only grab/release the mouse for tracked widgets to prevent
        # unrelated widgets (e.g. ExpandableList sublists reparented to the
        # window) from stealing the grab from the parent's drag tracking.
        if is_tracked and self.is_widget_valid(top_widget):
            self._handle_mouse_grab(top_widget)
        else:
            self._hand_back()

        self._prev_mouse_over = set(self._mouse_over)

    @staticmethod
    def is_widget_valid(widget):
        """Return True if the Qt widget and its C++ object still exist."""
        if widget is None:
            return False
        try:  # This will throw if the C++ object is deleted
            widget.objectName()
        except RuntimeError:
            return False
        return True

    @staticmethod
    def _let_go(widget):
        """Release *widget*'s grab, if it holds one: Qt's ``releaseMouse`` drops
        the grab whoever holds it, the parent's for a new drag included."""
        if QtWidgets.QWidget.mouseGrabber() is widget:
            widget.releaseMouse()

    def _release_mouse_for_widgets(self, widgets):
        """Releases mouse for given widgets if still valid."""
        for widget in widgets:
            if self.is_widget_valid(widget):
                try:
                    self._let_go(widget)
                except RuntimeError:
                    continue
                if widget is self._mouse_owner:
                    self._mouse_owner = None

    def _send_enter_event(self, widget):
        """Synthesize a ``QEnterEvent`` — fallback notification for
        non-grabbable widgets.

        For widgets that take the grab in :meth:`_handle_mouse_grab`,
        Qt's native dispatch on the grab handoff fires its own
        ``QEnterEvent`` + ``QHoverEvent``, which is what
        ``QStyleSheetStyle`` listens to for ``:hover`` repaint. This
        synthetic event is redundant for those widgets but harmless.

        For non-grabbable widgets (e.g. :class:`Region`, ExpandableList
        sublists) it's the ONLY hover signal they receive — relied on
        by code that observes ``enterEvent`` directly (custom tooltips,
        visibility-on-hover regions, etc.).
        """
        try:
            pos = QtGui.QCursor.pos()
            local_pos = widget.mapFromGlobal(pos)
            event = QtGui.QEnterEvent(
                QtCore.QPointF(local_pos),
                QtCore.QPointF(local_pos),
                QtCore.QPointF(pos),
            )
            QtWidgets.QApplication.sendEvent(widget, event)
        except RuntimeError:
            self.logger.debug("Widget deleted before enter event could be sent.")

    def _send_leave_event(self, widget):
        """Synthesize a ``QEvent.Leave``.  Mirror of
        :meth:`_send_enter_event` — see that docstring for why this is
        a fallback rather than the primary hover signal.
        """
        try:
            event = QtCore.QEvent(QtCore.QEvent.Type.Leave)
            QtWidgets.QApplication.sendEvent(widget, event)
        except RuntimeError:
            self.logger.debug("Widget deleted before leave event could be sent.")

    def _send_release_event(self, widget, button):
        """Sends a release event to a widget."""
        try:
            global_pos = QtGui.QCursor.pos()
            local_pos = widget.mapFromGlobal(global_pos)
            event = QtGui.QMouseEvent(
                QtCore.QEvent.Type.MouseButtonRelease,
                local_pos,
                global_pos,
                button,
                QtCore.Qt.MouseButtons(QtCore.Qt.NoButton),
                QtCore.Qt.KeyboardModifiers(QtCore.Qt.NoModifier),
            )
            QtWidgets.QApplication.postEvent(widget, event)
        except RuntimeError:
            self.logger.debug("Widget deleted before release event could be sent.")

    def _handle_mouse_grab(self, top_widget: QtWidgets.QWidget):
        """Transfer the mouse grab to the widget under the cursor.

        **Load-bearing for QSS ``:hover``.**  Calling ``grabMouse()``
        on the new top widget makes Qt fire its native enter/leave
        dispatch (Leave on the previous grabber, Enter + ``QHoverEvent``
        on the new one).  ``QStyleSheetStyle`` listens for that
        ``QHoverEvent`` to invalidate its rule cache and repaint with
        the ``:hover`` pseudostate.  Without this handoff, QSS hover
        styling silently dies during any parent-grab drag — the
        synthetic ``QEnterEvent`` from :meth:`_send_enter_event`
        doesn't substitute for it.

        Subsequent ``MouseMove`` events still reach the parent's
        :meth:`eventFilter` because the new grabber's default
        ``mouseMoveEvent`` ignores → propagates up to the parent.
        That's what keeps :meth:`track` firing as the cursor drags
        across sibling buttons.

        A disabled button does not ignore them, it swallows them, so its
        nearest enabled parent takes the grab for it. Somebody must: while
        nobody holds it, Qt drops every move of a drag whose press it never
        saw (a button held before the menu came up).
        """
        try:
            while top_widget is not None and not top_widget.isEnabled():
                top_widget = top_widget.parentWidget()
            if (
                top_widget
                and top_widget.isVisible()
                and self.should_capture_mouse(top_widget)
            ):
                # No logging on this per-MouseMove hot path: _grab_widget emits
                # the (input-logging-gated) "grab migrated" record only when the
                # owner actually changes. The previous ungated info() +
                # objectName() ran on every move even with logging disabled.
                self._grab_widget(top_widget)
            elif self._mouse_owner and self._buttons_held():
                # Keep the current owner if dragging
                pass
            else:
                self._hand_back()
        except RuntimeError:
            self.logger.debug("Could not grab mouse: widget may have been deleted.")

    def _grab_widget(self, widget: QtWidgets.QWidget):
        """Transfer the grab to ``widget`` when ownership changes.

        Releases the previous owner first so Qt sees a clean handoff;
        the new ``grabMouse()`` then triggers the native enter/leave +
        ``QHoverEvent`` dispatch described in :meth:`_handle_mouse_grab`.
        """
        if widget is self._mouse_owner or not self.is_widget_valid(widget):
            return

        if QtWidgets.QWidget.mouseGrabber() is self.parent():
            self._from_parent = True
        self._release_mouse_owner()
        widget.grabMouse()
        self._mouse_owner = widget
        if self._input_logging_on:
            self.logger.debug(f"[handoff] grab migrated to {widget.objectName()!r}")

    def _hand_back(self):
        """Let go of the mouse over what does not take it: to the parent, while
        the drag it was taken from the parent in goes on, else to nobody.

        Qt never saw the press of such a drag (a chord's, made before the menu
        came up), so it drops every move while nobody holds the mouse, and the
        drag would be dead from there on. A press Qt did see needs no holder,
        and one here would take a slider's own drag, or an open popup's, away.
        """
        if self._from_parent and self._buttons_held():
            self._grab_widget(self.parent())
        else:
            self._release_mouse_owner()

    def _release_mouse_owner(self):
        """Release the currently grabbed widget, if any."""

        if self._mouse_owner and self.is_widget_valid(self._mouse_owner):
            try:
                if self._input_logging_on:
                    self.logger.debug(
                        f"[handoff] releasing grab owner {self._mouse_owner.objectName()!r}"
                    )
                self._let_go(self._mouse_owner)
            except RuntimeError:
                pass
        self._mouse_owner = None

    def _filter_viewport_widgets(self, widgets=None):
        """Add special handling for newly tracked widgets that own a viewport.

        Called when the tracking set changes — :meth:`update_child_widgets`
        rebuilds it, :meth:`register_external_widgets` merges into it — never
        per ``MouseMove``. ``hasattr(widget, "viewport")`` is exception-driven
        for the plain QWidgets that make up nearly all of a tracked set, and the
        answer never changes for a given widget, so paying it on every mouse move
        was pure hot-path waste (re-measured 2026-08-23 on this machine: ~0.48 ms
        per scan at 50 tracked widgets, ~1.8 ms at 200 — against a 16.7 ms
        frame budget). The already-filtered
        guard is checked first, so a widget that already owns a viewport filter
        costs one set lookup on a rescan. A plain widget is never in
        ``_filtered_widgets``, so it reaches the viewport question on every
        rebuild — answered from :meth:`_owns_viewport`'s per-type memo, never a
        fresh probe (the rebuild runs on every marking-menu page swap,
        activation and focus-in; memoizing it took most of ~10 ms off a ~34 ms
        Maya activation press).

        Parameters:
            widgets (Iterable[QWidget], optional): Scan only these. Defaults to
                the whole tracking set (a full, idempotent rescan).
        """
        for widget in self._widgets if widgets is None else widgets:
            if widget in self._filtered_widgets:
                continue
            if self._owns_viewport(widget):
                self._filtered_widgets.add(widget)
                self._handle_viewport_widget(widget)

    def _owns_viewport(self, widget) -> bool:
        """Whether *widget* owns a ``viewport`` — probed once per widget TYPE.

        The probe is an exception-driven ``hasattr`` for the plain widgets that
        make up nearly all of a tracked set (microseconds each under Maya's
        PySide 6.5), and its answer is a fact of the class (``viewport`` is a
        ``QAbstractScrollArea`` method), so the first widget of a type answers
        for every later one. The memo is per tracker: no process-wide state to
        outlive a module reload.
        """
        wtype = type(widget)
        owns = self._viewport_by_type.get(wtype)
        if owns is None:
            owns = self._viewport_by_type[wtype] = hasattr(widget, "viewport")
        return owns

    def _handle_viewport_widget(self, widget):
        """Adds event filter to viewport instead of overwriting mouseMoveEvent."""
        if hasattr(widget, "viewport"):
            viewport = widget.viewport()
            if viewport:
                viewport.installEventFilter(self)
                self._filtered_widgets.add(viewport)

    def eventFilter(self, widget, event):
        """Filter mouse move and release events."""
        etype = event.type()

        if etype in (QtCore.QEvent.Type.MouseButtonPress, QtCore.QEvent.Type.Enter):
            if self.auto_update:
                self.update_child_widgets()

        if etype == QtCore.QEvent.Type.MouseMove:
            self.follow()
            return False  # a move is watched, never taken

        if etype == QtCore.QEvent.Type.MouseButtonRelease:
            top_widget = QtWidgets.QApplication.widgetAt(QtGui.QCursor.pos())
            if (
                isinstance(top_widget, QtWidgets.QAbstractButton)
                and not top_widget.isDown()
            ):
                self._send_release_event(top_widget, event.button())

        elif etype in (
            QtCore.QEvent.Type.Hide,
            QtCore.QEvent.Type.FocusOut,
            QtCore.QEvent.Type.WindowDeactivate,
        ):
            if self._input_logging_on and self._mouse_owner is not None:
                self.logger.debug(
                    f"[handoff] deactivation event ({etype}) on tracked parent "
                    f"-> release owner + flush"
                )
            self._release_mouse_owner()
            self._flush_hover_state()

        elif etype in (
            QtCore.QEvent.Type.WindowActivate,
            QtCore.QEvent.Type.FocusIn,
        ):
            # Reinitialize widget cache when window regains focus
            self._reinitialize_tracking()

        return super().eventFilter(widget, event)

    def _flush_hover_state(self):
        """Release grabbed widgets and emit leave events when tracking pauses."""
        self._release_mouse_owner()  # not always one of the widgets below
        self._from_parent = False

        if not (self._mouse_over or self._prev_mouse_over):
            return

        stale_widgets = self._mouse_over | self._prev_mouse_over
        self._release_mouse_for_widgets(stale_widgets)

        for widget in stale_widgets:
            if self.is_widget_valid(widget):
                self._send_leave_event(widget)

        self._mouse_over.clear()
        self._prev_mouse_over.clear()

    def _reinitialize_tracking(self):
        """Reinitialize tracking state when window regains focus.

        This ensures hover events work correctly after the user returns
        from working in another application or window.
        """
        # Refresh the widget cache to pick up any new/removed widgets. The
        # rebuild re-runs the viewport scan itself, so any widget added while
        # the window was deactivated is filtered here.
        self.update_child_widgets()

        # Clear stale state from before deactivation
        self._prev_mouse_over.clear()
        self._mouse_over.clear()

        self.logger.debug("Tracking reinitialized after window activation")


class TreeDragReparentFilter(QtCore.QObject):
    """Drag-to-reparent on a ``QTreeWidget``, reported as one batch of moves.

    Installed on the tree's viewport and on the tree (:meth:`install`):

    - A middle-button drag on the viewport is relayed as a left-button one
      (synthesised press / move / release), so Qt's own ``InternalMove``
      drag-drop performs the visual move. The relayed press selects the way
      a left press does, so a middle drag moves what a left drag from the
      same row would.
    - After each drop, *reparent_callback* is called ONCE with
      ``[(item, new_parent), ...]`` (``new_parent`` is ``None`` at the top
      level), so the host can mirror the move in its own model. The items
      are the tree's selection as the drop arrives -- exactly what
      ``QTreeWidget.dropEvent`` moves -- whichever button started the drag.

    The report is deferred to the next turn of the event loop. Qt delivers an
    item view's drop to the widget that accepted ``DragEnter`` -- the
    viewport -- and ``QTreeWidget.dropEvent`` moves the items only after the
    filters on it have run, so a parent read inside the filter is still the
    OLD one. Deferring also means a host that rebuilds the tree on the
    callback (deleting every ``QTreeWidgetItem``) does so after Qt is done
    with them, and one call per drop keeps a per-item callback from walking
    items the first rebuild already deleted.

    The tree must allow the move itself: ``setDragDropMode(InternalMove)`` and
    ``setDefaultDropAction(MoveAction)``.

    Parameters:
        parent (QObject): Optional owner.
        reparent_callback (callable): ``callback(moves)`` run after each drop.
    """

    def __init__(self, parent=None, *, reparent_callback=None):
        super().__init__(parent)
        self._mid_dragging = False
        self._reparent_callback = reparent_callback
        self._report_pending = False

    def install(self, tree: QtWidgets.QTreeWidget) -> None:
        """Install on *tree*'s viewport (drags, drops) and on *tree* itself."""
        tree.viewport().installEventFilter(self)
        tree.installEventFilter(self)

    @staticmethod
    def _synth_mouse(etype, event, button=QtCore.Qt.LeftButton):
        if hasattr(event, "position"):  # Qt 6
            pos, global_pos = event.position(), event.globalPosition()
        else:
            pos, global_pos = event.localPos(), event.screenPos()
        return QtGui.QMouseEvent(
            etype, pos, global_pos, button, button, event.modifiers()
        )

    def _report_after_drop(self, tree) -> None:
        """Queue the move report for once Qt has moved the dropped items.

        The items are read as the drop arrives: the selection is what
        ``QTreeWidget.dropEvent`` is about to move.
        """
        items = list(tree.selectedItems())
        if not items or self._report_pending:
            return
        self._report_pending = True

        def report():
            self._report_pending = False
            moves = []
            for item in items:
                try:
                    moves.append((item, item.parent()))
                except RuntimeError:  # deleted since the drop
                    continue
            if moves:
                self._reparent_callback(moves)

        QtCore.QTimer.singleShot(0, report)

    def eventFilter(self, obj, event):  # noqa: N802
        etype = event.type()
        is_tree = obj.inherits("QTreeWidget")

        if etype == QtCore.QEvent.Drop:
            # The drop ends a middle drag: the drag loop consumes the release
            # that would have (see the release branch below).
            self._mid_dragging = False
            if self._reparent_callback:
                self._report_after_drop(obj if is_tree else obj.parent())
            return super().eventFilter(obj, event)

        if is_tree:
            return super().eventFilter(obj, event)

        # --- viewport: a middle-button drag relayed as a left-button one ---
        if (
            etype == QtCore.QEvent.MouseButtonPress
            and event.button() == QtCore.Qt.MiddleButton
        ):
            self._mid_dragging = True
            QtCore.QCoreApplication.sendEvent(
                obj, self._synth_mouse(QtCore.QEvent.MouseButtonPress, event)
            )
            return True

        # Only a REAL middle-button move is relayed. The relay goes to this
        # same viewport, so it comes back through this filter -- carrying the
        # left button, it passes through to the view instead of being relayed
        # again (which nested until RecursionError).
        if (
            etype == QtCore.QEvent.MouseMove
            and self._mid_dragging
            and event.buttons() & QtCore.Qt.MiddleButton
        ):
            QtCore.QCoreApplication.sendEvent(
                obj, self._synth_mouse(QtCore.QEvent.MouseMove, event)
            )
            return True

        # ANY release ends a middle drag. The drag loop consumes the middle
        # release that ends a drag, so one dropped outside this view (no Drop
        # here) leaves only what follows it -- on Windows a LEFT release Qt
        # synthesises, which passes through to complete the relayed press.
        if etype == QtCore.QEvent.MouseButtonRelease and self._mid_dragging:
            self._mid_dragging = False
            if event.button() == QtCore.Qt.MiddleButton:
                QtCore.QCoreApplication.sendEvent(
                    obj, self._synth_mouse(QtCore.QEvent.MouseButtonRelease, event)
                )
                return True

        return super().eventFilter(obj, event)


# --------------------------------------------------------------------------------------------

if __name__ == "__main__":
    pass

# --------------------------------------------------------------------------------------------
# Notes
# --------------------------------------------------------------------------------------------
