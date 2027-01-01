# !/usr/bin/python
# coding=utf-8
from abc import ABC, abstractmethod, ABCMeta
from qtpy import QtWidgets, QtCore
import pythontk as ptk
from uitk.managers.value_manager import ValueManager
from uitk.widgets.mixins.attributes import AttributesMixin
from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter


class OptionButton(QtWidgets.QPushButton, AttributesMixin):
    """Icon-only push button used for every option-box action button.

    Defined once at module scope rather than re-declared inside
    ``ButtonOption.create_widget`` on every call — the class object (and its
    metaclass run) was previously rebuilt per option button.
    """


# Resolve metaclass conflict between QObject and ABC
class QObjectABCMeta(type(QtCore.QObject), ABCMeta):
    pass


class BaseOption(QtCore.QObject, ABC, metaclass=QObjectABCMeta):
    """Base class for all option plugins.

    All option plugins should inherit from this class and implement
    the required abstract methods. Options are modular, drop-in components
    that can be added to an OptionBox to extend its functionality.

    Attributes:
        wrapped_widget: The widget that this option is attached to
        widget: The UI widget that will be displayed in the OptionBox container
    """

    def __init__(self, wrapped_widget=None, order=None):
        """Initialize the option.

        Args:
            wrapped_widget: The widget this option will interact with (optional)
            order: Explicit sort position (int). When set, overrides the
                default type-based ordering used by OptionBox._sort_options.
                Lower values appear first. Options without an explicit order
                fall back to type-based grouping.
        """
        QtCore.QObject.__init__(self)
        self.wrapped_widget = wrapped_widget
        self.order = order
        self._widget = None
        # Owning OptionBox, recorded by on_wrap. Backs sibling_options() so an
        # option can coordinate with the others on the same field.
        self._option_box = None

    @classmethod
    def is_compatible(cls, widget) -> bool:
        """Whether this option type may attach to *widget*.

        Default: compatible with any widget. Override to restrict an option to
        compatible hosts — e.g. a text-field-only option that needs ``text`` /
        ``setText`` / ``textChanged``. :meth:`OptionBoxManager.add_option`
        consults this and **skips incompatible pairings with a warning**, so a
        plugin can be offered narrowly without every caller hand-checking widget
        types. This is the "plugins only seen by compatible widgets" hook.
        """
        return True

    @property
    def widget(self):
        """Get the widget for this option.

        Lazily creates the widget on first access.

        Returns:
            QtWidgets.QWidget: The widget instance
        """
        if self._widget is None:
            self._widget = self.create_widget()
            # Built in code, never registered: join the tooltip presenter here.
            TooltipPresenter.manage(self._widget)
            self.setup_widget()
        return self._widget

    @abstractmethod
    def create_widget(self):
        """Create and return the widget for this option.

        This method must be implemented by subclasses to create
        the actual UI widget that will be displayed.

        Returns:
            QtWidgets.QWidget: The created widget
        """
        pass

    def setup_widget(self):
        """Setup the widget after creation.

        Override this method to perform any additional setup
        after the widget has been created, such as connecting
        signals, setting properties, etc.
        """
        pass

    def on_wrap(self, option_box, container):
        """Called when the option is added to a wrapped widget.

        Records the owning OptionBox (so :meth:`sibling_options` works) and is
        the hook for any other wrap-time setup. **Overrides must call
        ``super().on_wrap(...)``** or the back-reference is lost. Re-entrant:
        the box calls this again on every layout rebuild.

        Args:
            option_box: The OptionBox instance
            container: The container widget
        """
        self._option_box = option_box

    def sibling_options(self):
        """The other options sharing this field's OptionBox (never ``self``).

        Empty until the option is wrapped. Lets one option coordinate with the
        rest of the field's controls without any of them knowing each other's
        concrete types — see :meth:`restore_default`.
        """
        box = self._option_box
        if box is None:
            return []
        return [o for o in box.get_options() if o is not self]

    def restore_default(self) -> None:
        """Return this option's *own* state to its default.

        The field-level counterpart to a value reset: a sibling ``ResetOption``
        calls this on every other option when the user resets the field, so a
        reset clears the field's option state (a lock, a disable) as well as
        its value. No-op by default — an option with no state of its own, or
        whose state is user data worth keeping (pinned/recent values), simply
        doesn't override it.

        "Default" means the saved one where :meth:`save_default` has written
        one, else the as-constructed one.
        """
        pass

    def save_default(self) -> bool:
        """Make this option's current state the one :meth:`restore_default` returns to.

        The other half of the reset grammar: a panel-wide *Save as Defaults*
        (``StateManager.save_defaults``, the Shift+Click of ``ResetGesture``)
        reaches a field's options through here, so a switch the user keeps off
        stays off across a reset exactly as a spin box's value does. Without
        it a toggle is the one control on a panel that a save cannot move.

        Returns:
            Whether a default was written (``False`` from the no-op default,
            and from an option whose persistence is disabled).
        """
        return False

    def clear_saved_default(self) -> bool:
        """Forget a :meth:`save_default`, so the as-constructed default applies again.

        Reached by a factory reset (``StateManager.clear_saved_defaults``),
        which runs before the values are restored — so :meth:`restore_default`
        then answers with the shipped state.

        Returns:
            Whether a saved default was removed.
        """
        return False

    def refresh(self) -> None:
        """Re-pull anything this option DERIVES from a source outside itself.

        Called on every show of the option box. No-op by default — an option
        whose state is its own (a toggle, a mode flag) has nothing to re-read.
        Override it when the option supplies a value the field displays and that
        value can change behind the field's back: a session-state restore lands
        AFTER the option was built, and a shared source can be edited in another
        panel while this one is already up.
        """
        pass

    def set_wrapped_widget(self, widget):
        """Set or update the wrapped widget.

        Args:
            widget: The widget to wrap
        """
        self.wrapped_widget = widget


class ButtonOption(BaseOption, ptk.LoggingMixin):
    """Base class for button-based options.

    Provides common functionality for options that are displayed as buttons.
    """

    def __init__(
        self,
        wrapped_widget=None,
        icon=None,
        tooltip=None,
        callback=None,
        checkable=False,
        order=None,
    ):
        """Initialize the button option.

        Args:
            wrapped_widget: The widget this option will interact with
            icon: Icon name or path for the button
            tooltip: Tooltip text for the button
            callback: Function to call when button is clicked
            checkable: If True, button toggles checked state (for popup menus)
            order: Explicit sort position (int). See BaseOption.
        """
        super().__init__(wrapped_widget, order=order)
        self.icon = icon
        self.tooltip = tooltip
        self.callback = callback
        self._checkable = checkable
        self._ignore_next_click = False
        self._click_block_timer = None

    def _adopt_popup_into_enclosing_menu(self, popup) -> None:
        """Adopt a popup this option just opened into its host ``Menu``, if any.

        When this option's button (``self._widget``) lives inside a ``Menu`` —
        the option-box popup, or a nested option box — the host menu's
        ``hide_on_leave`` must keep it open while the user interacts with the
        popup. The popup is parented to the wrapped widget (a sibling of the
        host), so it would otherwise fall outside the host's hover family.
        No-op when the button is not inside a ``Menu`` (the popup then stands
        alone with its own hide behavior). See ``Menu.adopt_transient`` /
        ``Menu.nearest_enclosing``.
        """
        from uitk.widgets.menu import Menu

        host = Menu.nearest_enclosing(self._widget)
        if host is not None and host is not popup:
            host.adopt_transient(popup)

    def create_widget(self):
        """Create a QPushButton widget."""
        from uitk.managers.icon_manager import IconManager

        # OptionButton (QPushButton + AttributesMixin) is defined at module
        # scope. NOTE: RichText mixin intentionally omitted — option buttons
        # only display icons.
        button = OptionButton()

        # Disable default/focus visuals that can introduce stray frame lines
        button.setAutoDefault(False)
        button.setDefault(False)
        button.setFocusPolicy(QtCore.Qt.NoFocus)

        # Opt out of MainWindow state persistence BEFORE registration
        # (register_widget only defaults restore_state=True when the attribute
        # is absent). Option buttons are controls, not value fields: meaningful
        # state is plugin-owned (Toggle/Pin/Recent persist through their own
        # SettingsManager), and a checkable launcher's checked state only
        # mirrors "my popup is open". Persisting that transient state was the
        # pin/recent-buttons-initialize-checked bug: opening the popup saved
        # clicked=True, the programmatic uncheck on close emits no clicked and
        # never re-saved, and the next session restored the menu-open visuals.
        button.restore_state = False

        # CRITICAL: Clear any default text to prevent artifacts
        # Using native Qt setText (not RichText's setRichText)
        button.setText("")

        # Double-check text is actually empty
        if button.text():
            self.logger.warning(
                f"OptionButton still has text after clearing: '{button.text()}' (len={len(button.text())})"
            )
            # Force clear using QPushButton's setText directly
            QtWidgets.QPushButton.setText(button, "")

        if self._checkable:
            button.setCheckable(True)

        if self.icon:
            IconManager.set_icon(button, self.icon, size=(15, 15))

        if self.tooltip:
            button.setToolTip(self.tooltip)

        return button

    def setup_widget(self):
        """Setup button connections."""
        if self.callback:
            self._widget.clicked.connect(self._handle_click)

    def _handle_click(self):
        """A hook. Handle click with debounce for checkable buttons."""
        if self._ignore_next_click:
            self._ignore_next_click = False
            # Restore the checked state since we're ignoring this click
            if self._checkable and self._widget:
                self._widget.setChecked(not self._widget.isChecked())
            return

        if self.callback:
            self.callback()

    def block_next_click(self):
        """Block the next click event (used when popup closes to prevent immediate reopen)."""
        from qtpy import shiboken

        self._ignore_next_click = True
        # Clear the flag after a short delay in case no click comes. One timer,
        # restarted; made again when a process quitting with the popup open
        # has already freed it.
        timer = self._click_block_timer
        if timer is None or not shiboken.isValid(timer):
            timer = self._click_block_timer = QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(self._clear_click_block)
        timer.start(200)  # 200ms window; a running timer restarts

    def _clear_click_block(self):
        """Clear the click block flag."""
        self._ignore_next_click = False

    def set_checked(self, checked):
        """Set the checked state of the button."""
        if self._widget and self._checkable:
            self._widget.setChecked(checked)

    def _swap_state_icon(self, icon_name, color=None, fallback_size=(17, 17)):
        """Idempotently swap this button's glyph/tint to a plugin-state visual.

        Skips the rasterize+setIcon when the registered glyph AND pinned tint
        already match — signal-driven re-runs (every valueChanged / store
        notification) stay visually and computationally free. ``color`` None
        renders auto-theme (and clears any previously pinned tint); an
        explicit color is *pinned* in IconManager, so theme sweeps and the
        parent OptionBox's size re-fits preserve it. ``registered_info``
        validates ownership (id reuse on a dead widget's entry), and the size
        set by the parent OptionBox is preserved so state swaps don't
        oscillate the icon size. No-op until the button exists.
        """
        if self._widget is None:
            return
        from uitk.managers.icon_manager import IconManager

        target = IconManager._normalize_color(color) if color else None
        info = IconManager.registered_info(self._widget)
        if info and info.get("name") == icon_name and info.get("color") == target:
            return
        IconManager.swap_icon(
            self._widget,
            icon_name,
            color=color,
            auto_theme=color is None,
            fallback_size=fallback_size,
        )

    # ------------------------------------------------------------------
    # Widget value helpers (shared by PinValuesOption, RecentValuesOption)
    # ------------------------------------------------------------------

    def _get_widget_value(self):
        """Read the current value from the wrapped widget."""
        widget = self.wrapped_widget
        if not widget:
            return None
        if hasattr(widget, "text"):
            return widget.text()
        if hasattr(widget, "value"):
            return widget.value()
        if hasattr(widget, "currentText"):
            return ValueManager.combo_value(widget, "text")
        if hasattr(widget, "toPlainText"):
            return widget.toPlainText()
        if hasattr(widget, "isChecked"):
            return widget.isChecked()
        return None

    def _find_parent_window(self):
        """Walk up the widget tree and return the first QMainWindow, QDialog, or top-level widget."""
        widget = self.wrapped_widget or self._widget
        while widget is not None:
            if widget.isWindow():
                return widget
            widget = widget.parentWidget()
        return None

    def _set_widget_value(self, value):
        """Write *value* to the wrapped widget."""
        widget = self.wrapped_widget
        if not widget or value is None:
            return
        try:
            if hasattr(widget, "setText"):
                widget.setText(str(value))
            elif hasattr(widget, "setValue"):
                widget.setValue(value)
            elif hasattr(widget, "setCurrentText"):
                widget.setCurrentText(str(value))
            elif hasattr(widget, "setPlainText"):
                widget.setPlainText(str(value))
            elif hasattr(widget, "setChecked"):
                widget.setChecked(bool(value))
        except Exception as e:
            self.logger.error(
                f"{type(self).__name__}: Error setting value: {e}", exc_info=True
            )


class HiddenWhileEmptyMixin:
    """Show a button option only while its wrapped field holds a value.

    Shared by :class:`ClearOption` (on by default) and :class:`ActionOption`
    (``hide_when_empty``): the text-signal hookup, the visibility rule, and the
    show-time re-check a state restore needs. ``_auto_hide`` holds the rule;
    :attr:`hide_when_empty` switches it on a built button.
    """

    _auto_hide = False
    _text_connected = False

    @property
    def hide_when_empty(self) -> bool:
        """Whether the button shows only while the field holds a value.

        Assign it where what an empty field does depends on a mode: a find
        button that browses for files in one scope and does nothing in another.
        """
        return self._auto_hide

    @hide_when_empty.setter
    def hide_when_empty(self, value: bool) -> None:
        self._auto_hide = bool(value)
        if self._auto_hide:
            self._watch_field()
        elif self._widget:
            self._widget.setVisible(True)

    def setup_widget(self):
        super().setup_widget()
        if self._auto_hide:
            self._watch_field()

    def _watch_field(self):
        """Hold the button's visibility to the field's value from now on."""
        if not self._widget:
            return
        # Here too, not only in set_wrapped_widget: an option's __init__
        # wraps its field before a subclass sets ``_auto_hide``.
        self._connect_text_signals(self.wrapped_widget)
        # Catch the button's own show events for the re-check below.
        self._widget.installEventFilter(self)
        # Initial state SYNCHRONOUSLY: an empty field's button must never
        # paint visible-then-hide (an init flash). Later text changes
        # update via the connected signals.
        self._update_visibility()

    def eventFilter(self, obj, event):
        if self._auto_hide and event.type() == QtCore.QEvent.Show and obj is self._widget:
            # Synchronous first so the shown state is correct on this very
            # paint; the deferred pass is the safety net for a state restore
            # that lands later in the same show cascade -- a no-op when the
            # state didn't change.
            self._update_visibility()
            QtCore.QTimer.singleShot(0, self._update_visibility)
        return super().eventFilter(obj, event)

    def set_wrapped_widget(self, widget):
        super().set_wrapped_widget(widget)
        if self._auto_hide:
            self._connect_text_signals(widget)

    def _connect_text_signals(self, widget):
        """Re-check visibility whenever the field's value changes."""
        if self._text_connected or not widget:
            return
        for name in ("textChanged", "currentTextChanged", "valueChanged"):
            signal = getattr(widget, name, None)
            if signal is not None and hasattr(signal, "connect"):
                signal.connect(self._update_visibility)
                self._text_connected = True
                return

    def _get_text(self):
        """The wrapped field's current value as text ("" when empty)."""
        widget = self.wrapped_widget
        if not widget:
            return ""
        if hasattr(widget, "text") and callable(widget.text):  # QLineEdit
            return widget.text()
        if hasattr(widget, "toPlainText"):  # QTextEdit, QPlainTextEdit
            return widget.toPlainText()
        if hasattr(widget, "currentText"):  # QComboBox
            return ValueManager.combo_value(widget, "text")
        # QSpinBox, QDoubleSpinBox: "empty" at the minimum.
        if hasattr(widget, "value") and hasattr(widget, "minimum"):
            return "" if widget.value() == widget.minimum() else str(widget.value())
        return ""

    def _update_visibility(self, *args):
        """Show the button only while the field holds a value."""
        if self._auto_hide and self._widget:
            self._widget.setVisible(bool(self._get_text()))


class GatingMixin:
    """Reusable *gating button* capability for option plugins.

    A gating button is one that controls the enabled state of other widgets:

    * it stays clickable while the widgets it gates are disabled (so the user
      can always toggle them back),
    * it enables/disables a set of widgets in sync with its state,
    * it swaps its own icon to a "disabled" tint while inactive,
    * it reports state changes via a ``toggled(bool)`` signal.

    These are exactly the behaviors :class:`ToggleOption` and
    :class:`DisableOption` need, and that :class:`ResetOption`'s bypass mode
    re-implements by hand. Centralizing them here keeps the "disable the parent
    widget but keep my button live" pattern correct and DRY everywhere.

    Consumers must:
        * be an option carrying ``self._widget`` (the button) and
          ``self.wrapped_widget``,
        * declare ``toggled = QtCore.Signal(bool)`` on themselves (Qt requires
          the signal on the concrete QObject subclass),
        * call :meth:`_init_gating` from ``__init__`` and
          :meth:`_install_keep_enabled` from ``setup_widget``.

    The mixin is intentionally *not* a QObject — it only adds helper methods, so
    it composes cleanly ahead of the QObject-derived option bases in the MRO.
    """

    def _init_gating(
        self,
        *,
        gated_widgets=(),
        gate_wrapped: bool = False,
        disabled_color: str = None,
        active_color: str = None,
        keep_enabled_when_wrapped_disabled: bool = True,
    ) -> None:
        self._gated_widgets = list(gated_widgets)
        self._gate_wrapped = bool(gate_wrapped)
        # Both state colors are overridable per option; ``None`` draws each in
        # the theme color of the switch look (``SwitchLook.token``).
        self._disabled_color = disabled_color
        self._active_color = active_color
        self._keep_enabled_when_wrapped_disabled = bool(
            keep_enabled_when_wrapped_disabled
        )

    def _install_keep_enabled(self) -> None:
        """Flag the button so the container's enabled-sync leaves it clickable.

        :meth:`OptionBoxContainer._sync_option_buttons_enabled` cascade-disables
        every option button when the wrapped widget is disabled — except those
        carrying the ``keepEnabledWhenWrappedDisabled`` property. Without this, a
        gating button that disables its own wrapped widget would disable *itself*
        and become impossible to re-enable.
        """
        if self._keep_enabled_when_wrapped_disabled and self._widget is not None:
            self._widget.setProperty("keepEnabledWhenWrappedDisabled", True)

    def _effective_gated(self):
        """Widgets this button enables/disables — the explicit set, plus the
        wrapped widget when ``gate_wrapped`` is set (deduped, ``None`` dropped)."""
        widgets = list(self._gated_widgets)
        if self._gate_wrapped and self.wrapped_widget is not None:
            widgets.append(self.wrapped_widget)
        seen, ordered = set(), []
        for w in widgets:
            if w is not None and id(w) not in seen:
                seen.add(id(w))
                ordered.append(w)
        return ordered

    def _apply_gating(self, active: bool) -> None:
        """Enable (``active`` True) or disable every effective gated widget."""
        for w in self._effective_gated():
            try:
                w.setEnabled(bool(active))
            except RuntimeError:
                # Underlying C++ widget already deleted; skip.
                pass

    def _apply_icon_state(
        self,
        active: bool,
        icon_active: str,
        icon_inactive: str = None,
        *,
        tooltip_active: str = None,
        tooltip_inactive: str = None,
        fallback_size=(15, 15),
        active_token: str = None,
        inactive_token: str = None,
    ) -> None:
        """Swap the button icon/tooltip between the active and inactive states.

        Active → ``icon_active`` in ``active_color`` (``None`` = auto theme:
        the theme color *active_token* names, else the icon color);
        inactive → ``icon_inactive`` (falls back to ``icon_active``) tinted
        ``disabled_color`` (``None``: the theme color *inactive_token* names). Single home of the ``IconManager.swap_icon`` dance
        shared by the gating options.
        """
        if self._widget is None:
            return
        from uitk.managers.icon_manager import IconManager

        if active:
            IconManager.swap_icon(
                self._widget,
                icon_active,
                color=self._active_color,
                auto_theme=self._active_color is None,
                fallback_size=fallback_size,
                token=active_token,
            )
            if tooltip_active is not None:
                self._widget.setToolTip(tooltip_active)
        else:
            IconManager.swap_icon(
                self._widget,
                icon_inactive or icon_active,
                color=self._disabled_color,
                auto_theme=self._disabled_color is None,
                fallback_size=fallback_size,
                token=inactive_token,
            )
            if tooltip_inactive is not None:
                self._widget.setToolTip(tooltip_inactive)
