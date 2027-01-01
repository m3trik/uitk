# !/usr/bin/python
# coding=utf-8
"""Toggle option for OptionBox — a persisted binary on/off button.

Unlike :class:`ActionOption` (a one-shot or N-state cycling action), a
:class:`ToggleOption` is a *stateful* boolean, its glyph drawn in the theme's
check color while on (``ICON_CHECKED``, a checked check box's fill) and
in its off color while off (``ICON_OFF``: the ground lifted toward the icon
color), the one look every switch shares. A toggle that needs a color of its
own passes ``active_color`` / ``disabled_color``.

Common pattern (line-edit filter gate)::

    le.option_box.add_toggle(
        icon="filter",
        tooltip_on="Filter enabled. Click to disable.",
        tooltip_off="Filter disabled. Click to enable.",
        initial=current_flag,
    )
    le.option_box.find_option(ToggleOption).toggled.connect(on_filter_changed)

The toggle does *not* clear or disable its wrapped widget by default — that
loses user input. Pass ``gated_widgets=[le]`` if you genuinely want the
wrapped control disabled while off (e.g. a write-only field).
"""

from typing import Iterable, Optional, Union

from qtpy import QtCore

from ._options import ButtonOption, GatingMixin
from ._persistence import PersistedOption


class BinaryToggleOption(GatingMixin, PersistedOption, ButtonOption):
    """Shared base for binary on/off option buttons.

    Implements the full state machine — ``is_on`` / :meth:`set_on`, click
    handling, persistence, gating, and the icon/tooltip swap — for any option
    that is fundamentally a *stateful boolean*. :class:`ToggleOption` (a generic
    persisted toggle) and :class:`DisableOption` (the universal "disable this
    widget" button) are **siblings** built on this base, rather than one being a
    subclass of the other. Keeping them siblings is deliberate: it avoids an
    ``isinstance`` subclass relationship between two concrete option types, which
    (because the option hierarchy uses ``ABCMeta``) can trip CPython's abc
    subclass-cache and intermittently mis-report ``issubclass``. ``_sort_options``
    keys off the two leaf classes (see ``_optionBox._TYPE_TO_KEY``) so both still
    group as a "toggle".

    Subclasses typically only set ``SETTINGS_APP`` and tweak the default icon /
    tooltips / gating; the constructor and behavior live here (see
    :class:`ToggleOption` for the full argument reference)."""

    SETTINGS_APP = "ToggleOption"

    #: Whether on is the checked look (``SwitchLook``: the glyph in the check
    #: color, framed in the highlight color) and off the unchecked one. False
    #: where on is a field's ordinary state and off the user's choice
    #: (:class:`DisableOption`).
    CHECKED_WHEN_ON = True

    #: Settings keys: the live state, and the default a :meth:`save_default`
    #: writes for :meth:`restore_default` to return to.
    _STATE_KEY = "is_on"
    _DEFAULT_KEY = "default_on"

    toggled = QtCore.Signal(bool)

    #: The value protocol (``state_value`` / ``set_state_value``): with an
    #: ``objectName``, what puts a toggle in the presets that cover its field.
    state_signal = "toggled"

    def __init__(
        self,
        wrapped_widget=None,
        *,
        icon: str = "filter",
        icon_off: Optional[str] = None,
        tooltip_on: str = "Enabled. Click to disable.",
        tooltip_off: str = "Disabled. Click to enable.",
        initial: bool = True,
        disabled_color: Optional[str] = None,
        active_color: Optional[str] = None,
        gated_widgets: Iterable = (),
        gate_wrapped: bool = False,
        keep_enabled_when_wrapped_disabled: bool = True,
        settings_key: Optional[Union[str, bool]] = None,
        order: Optional[int] = None,
    ):
        # callback=None — we wire ``clicked → _handle_click`` ourselves in
        # ``setup_widget`` to avoid the bound-method storage that
        # ``ButtonOption`` does when ``callback`` is truthy. Storing the
        # bound method would create a self→callback→self reference cycle
        # purely to satisfy ButtonOption's ``if self.callback:`` gate.
        super().__init__(
            wrapped_widget=wrapped_widget,
            icon=icon,
            tooltip=tooltip_on,
            callback=None,
            order=order,
        )
        self._icon_on = icon
        self._icon_off = icon_off or icon
        self._tooltip_on = tooltip_on
        self._tooltip_off = tooltip_off
        self._initial = bool(initial)
        self._is_on = self._initial

        # Gating behavior (gated widgets, keep-live flag, disabled tint, icon
        # swap) lives in GatingMixin — shared by both subclasses.
        self._init_gating(
            gated_widgets=gated_widgets,
            gate_wrapped=gate_wrapped,
            disabled_color=disabled_color,
            active_color=active_color,
            keep_enabled_when_wrapped_disabled=keep_enabled_when_wrapped_disabled,
        )

        self._init_persistence(settings_key)
        self._load_state()  # may override _is_on before any UI exists

    # ------------------------------------------------------------------
    # Public state API
    # ------------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        """Current state. ``True`` = enabled, ``False`` = disabled."""
        return self._is_on

    def set_on(self, value: bool, *, emit: bool = True) -> None:
        """Programmatically set the toggle state.

        Args:
            value: Target state.
            emit: When ``True`` (default), emit :attr:`toggled` if state
                actually changed. Pass ``False`` for silent restoration
                (preset loading, settings sync, test setup).
        """
        new = bool(value)
        if new == self._is_on:
            return
        self._is_on = new
        self._apply_visuals()
        self._apply_gating(self._is_on)
        self._save_state()
        if emit:
            self.toggled.emit(self._is_on)

    def state_value(self) -> bool:
        """The state, as a preset stores it."""
        return self._is_on

    def set_state_value(self, value) -> bool:
        """Take a stored state; ``False`` refuses one that is no bool."""
        if not isinstance(value, bool):
            return False
        self.set_on(value)
        return True

    def restore_default(self) -> None:
        """Return the toggle to its default state.

        Called by a sibling ``ResetOption`` when the user resets the field, so
        a reset also clears the toggle (a spacing *lock*, a *disable*). Routed
        through :meth:`set_on`, so the cleared state persists and ``toggled``
        fires exactly as it would for a click.

        The default is the one :meth:`save_default` stored, else the
        constructed ``initial``.
        """
        self.set_on(self._default_on())

    def save_default(self) -> bool:
        """Make the current state the one :meth:`restore_default` returns to."""
        return self._store(self._DEFAULT_KEY, bool(self._is_on))

    def clear_saved_default(self) -> bool:
        """Forget a :meth:`save_default`; ``initial`` is the default again."""
        return self._forget(self._DEFAULT_KEY)

    # ------------------------------------------------------------------
    # ButtonOption overrides
    # ------------------------------------------------------------------

    def setup_widget(self):
        # ButtonOption.setup_widget is a no-op here (callback=None passed in
        # __init__). Wire the click ourselves so the single connection target
        # is unambiguous and the bound method isn't stored on ``self.callback``.
        super().setup_widget()
        self._widget.clicked.connect(self._handle_click)
        # Keep the button clickable even when its wrapped widget is disabled
        # (otherwise gate_wrapped / an externally-disabled host would trap it).
        self._install_keep_enabled()
        # Apply current state visuals + gating now that the widget exists.
        # Done unconditionally on setup so initial=False is reflected.
        self._apply_visuals()
        self._apply_gating(self._is_on)

    def _handle_click(self):
        # User-driven flip — delegate to set_on so post-state work
        # (visuals, gating, persistence, emission) lives in one place.
        self.set_on(not self._is_on)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _apply_visuals(self):
        # Icon/tooltip swap lives in GatingMixin._apply_icon_state.
        from uitk.widgets.mixins.switch_look import SwitchLook

        self._apply_icon_state(
            self._is_on,
            self._icon_on,
            self._icon_off,
            tooltip_active=self._tooltip_on,
            tooltip_inactive=self._tooltip_off,
            active_token=SwitchLook.token(self.CHECKED_WHEN_ON),
            inactive_token=SwitchLook.token(not self.CHECKED_WHEN_ON),
        )
        SwitchLook.set_checked(self._widget, self._is_on == self.CHECKED_WHEN_ON)

    def _save_state(self):
        """A hook. Keep the state for the next session."""
        self._store(self._STATE_KEY, bool(self._is_on))

    def _load_state(self):
        """A hook. Open at the last session's state; failing that, at the default
        (a saved one, else the constructed ``initial`` already in place)."""
        saved = self._stored_bool(self._STATE_KEY)
        if saved is None:
            saved = self._stored_bool(self._DEFAULT_KEY)
        if saved is not None:
            self._is_on = saved

    def _default_on(self) -> bool:
        """What :meth:`restore_default` returns to: a saved default, else ``initial``."""
        stored = self._stored_bool(self._DEFAULT_KEY)
        return self._initial if stored is None else stored

    def _stored_bool(self, key: str) -> Optional[bool]:
        """*key* from this option's settings as a bool, ``None`` when unset.
        QSettings stringifies bools on some backends."""
        if not self._settings:
            return None
        value = self._settings.value(key)
        if value is None:
            return None
        if isinstance(value, str):
            return value.lower() in ("1", "true", "yes")
        return bool(value)


class ToggleOption(BinaryToggleOption):
    """Persisted binary toggle button.

    Args:
        wrapped_widget: The widget this option is attached to (used for
            objectName-based persistence keying and parenting).
        icon: Icon name (the check color when on, the off color when off).
            Defaults to ``"filter"`` since that is the most common toggle
            use-case; pass any other icon name for non-filter toggles.
        icon_off: Optional alternate icon shown in the off state. When omitted
            the same icon is shown in the off-state color.
        tooltip_on: Tooltip while the toggle is on.
        tooltip_off: Tooltip while the toggle is off.
        initial: Starting state (default ``True``). Overridden by any value
            previously persisted under ``settings_key``.
        disabled_color: Hex string used to tint the icon when off. ``None``
            (default) draws it in the theme's off color (``ICON_OFF``).
        active_color: Hex string used to tint the icon when on. ``None``
            (default) draws it in the theme's check color (``ICON_CHECKED``).
        gated_widgets: Optional iterable of widgets to disable while the
            toggle is off. Caller owns lifecycle — toggle does not restore
            gated state on destruction.
        gate_wrapped: When ``True``, the wrapped widget itself is included in
            the gated set (disabled while off). Pairs with
            ``keep_enabled_when_wrapped_disabled`` so the button stays live.
        keep_enabled_when_wrapped_disabled: When ``True`` (default), the toggle
            button stays clickable even when the wrapped widget is disabled —
            so a toggle that disables its own row can always re-enable it. The
            container's enabled-sync honors this via the
            ``keepEnabledWhenWrappedDisabled`` widget property.
        settings_key: Persistence namespace. ``str`` for explicit key,
            ``None`` to auto-derive from the wrapped widget's objectName,
            or ``False`` to opt out (consumer owns external storage).
        order: Explicit sort position. See :class:`BaseOption`.

    Signals:
        toggled(bool): Emitted whenever the on/off state changes from a
            user click or a ``set_on(...)`` call with ``emit=True``. Not
            emitted for initial-state or persisted-state restoration.
    """

    # The full state machine lives in BinaryToggleOption; ToggleOption is the
    # generic persisted toggle (filter-style defaults inherited from the base).
    SETTINGS_APP = "ToggleOption"
