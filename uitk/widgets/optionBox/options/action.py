# !/usr/bin/python
# coding=utf-8
"""Action option for OptionBox - provides customizable action buttons."""

from ._options import ButtonOption, HiddenWhileEmptyMixin
from ._persistence import PersistedOption


class ActionOption(HiddenWhileEmptyMixin, PersistedOption, ButtonOption):
    """A customizable action button option.

    This option can execute any callable when clicked, or trigger
    objects that have show(), execute(), run(), or trigger() methods.

    Example:
        def my_action():
            print("Action clicked!")

        action_option = ActionOption(callback=my_action, icon="settings", tooltip="Settings")
        option_box = OptionBox(options=[action_option])
        option_box.wrap(my_widget)
    """

    def __init__(
        self,
        wrapped_widget=None,
        callback=None,
        icon="menu",
        tooltip="Options",
        text=None,
        states=None,
        order=None,
        settings_key=None,
        hide_when_empty=False,
    ):
        """Initialize the action option.

        Args:
            wrapped_widget: The widget this option is attached to
            callback: Function or object to call/trigger when clicked
            icon: Icon name for the button (default: "menu" — the one name of
                every menu/options affordance codebase-wide, drawn as the icon
                map says; pass "option_box" for a Maya-style option box)
            tooltip: Tooltip text (default: "Options")
            text: Optional text to display instead of icon
            states: Optional list of state dicts for multi-state cycling.
                Each dict may contain 'icon', 'tooltip', and 'callback' keys.
                When provided, clicking cycles through the states.
                Per-state callbacks override the top-level callback.
            order: Explicit sort position (int). See BaseOption.
            settings_key: Optional explicit key for persistent storage.
                When omitted, the key is auto-derived from the wrapped
                widget's objectName (if available). Pass ``False`` to
                disable persistence entirely.
            hide_when_empty: Show the button only while the wrapped field
                holds a value, as the clear button does (an action that does
                nothing on an empty field: a search, a rename).
        """
        super().__init__(
            wrapped_widget=wrapped_widget,
            icon=icon,
            tooltip=tooltip,
            callback=lambda: self._handle_action(),
            order=order,
        )
        self._auto_hide = hide_when_empty
        self._action_handler = callback
        self._text = text
        self._state_cycle = None
        self._settings_key = settings_key
        self._settings = None
        # Persistence is only meaningful for state-cycling options. set_states()
        # initializes the settings handle and restores the persisted index; a
        # state-less option (plain action button / MenuOption) opens no QSettings.
        if states:
            self.set_states(states)

    def create_widget(self):
        """Create the action button widget."""
        button = super().create_widget()

        if not button.objectName():
            button.setObjectName("actionButton")

        if self._text:
            button.setText(self._text)

        button.setProperty("class", "ActionButton")

        # Attach the state cycle so the current state's visuals appear on
        # first render instead of the constructor defaults.
        if self._state_cycle:
            self._widget = button  # Host bookkeeping expects _widget set
            self._state_cycle.widget = button

        return button

    def set_action_handler(self, handler):
        """Set or update the action handler.

        Args:
            handler: Callable or object with show/execute/run/trigger method
        """
        self._action_handler = handler

    @property
    def current_state(self):
        """The current state index (0-based). Only meaningful when states are set.

        Assign it to sync the button's visuals to externally-owned app
        state — the change is applied (and persisted) but no state
        callback fires.
        """
        return self._state_cycle.current_state if self._state_cycle else 0

    @current_state.setter
    def current_state(self, index):
        if self._state_cycle:
            self._state_cycle.current_state = index

    def set_states(self, states):
        """Set multiple cycling states.

        Args:
            states: list of dicts, each with optional keys: icon, color,
                tooltip, callback (see :class:`IconStates`).
                e.g. [{"icon": "play", "tooltip": "Run", "callback": run_fn},
                      {"icon": "pause", "tooltip": "Pause", "callback": pause_fn},
                      {"icon": "stop",  "tooltip": "Stop",  "callback": stop_fn}]
        """
        from uitk.widgets.mixins.icon_states import IconStates

        self._state_cycle = IconStates(
            states,
            widget=self._widget,
            on_change=lambda _index: self._save_state(),
        )
        # States now exist, so persistence is meaningful — initialize the
        # settings handle lazily here (it is skipped at construction for the
        # no-states case) before restoring the persisted index.
        self._init_settings()
        self._load_state()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    # ``_resolve_settings_key`` comes from PersistedOption — it was an identical
    # copy of that mixin's, and the two had to agree for this option's keys to
    # land beside the other plugins'. ``_init_persistence`` is NOT used, because
    # persistence here is conditional on ``_state_cycle`` (see below); the settings
    # handle is still built by the mixin's factory, so the storage root and the
    # host suffix stay shared.
    SETTINGS_APP = "ActionOption"

    def _init_settings(self):
        if self._settings is not None:
            return
        # No states => nothing is ever persisted (current_state is only saved
        # while cycling, which requires states). Skip the SettingsManager /
        # QSettings construction entirely; this is the common MenuOption /
        # plain-action case and runs synchronously per widget at register time.
        if not self._state_cycle:
            return
        self._settings = PersistedOption.settings_for(
            self.SETTINGS_APP, self._resolve_settings_key(), self.wrapped_widget
        )

    def _save_state(self):
        self._store("current_state", self._state_cycle.current_state)

    def _load_state(self):
        if not self._settings:
            return
        saved = self._settings.value("current_state")
        if saved is not None and self._state_cycle:
            try:
                index = int(saved)
            except (ValueError, TypeError):
                return
            # notify=False: restoring a persisted index must not re-save it.
            self._state_cycle.set_current_state(index, notify=False)

    def _handle_action(self):
        """Handle the action click, cycling state if multi-state is active."""
        if self._state_cycle:
            self._state_cycle.activate(
                fallback=self._action_handler, runner=self._invoke_handler
            )
        else:
            self._invoke_handler(self._action_handler)

    def _invoke_handler(self, h):
        """Invoke *h*: call it directly, else try show/execute/run/trigger."""
        if h is None:
            return
        if callable(h):
            try:
                h()
            except Exception as e:
                self.logger.error(f"ActionOption handler error: {e}", exc_info=True)
        else:
            # Heuristic method lookup order
            for attr in ("show", "execute", "run", "trigger"):
                if hasattr(h, attr) and callable(getattr(h, attr)):
                    getattr(h, attr)()
                    break
            else:
                try:
                    h()
                except Exception:
                    self.logger.warning(
                        f"ActionOption handler {h!r} is not invokable", exc_info=True
                    )


class MenuOption(ActionOption):
    """A menu action option specifically for showing menus.

    This is a specialized version of ActionOption designed for
    displaying popup menus.

    Example:
        from uitk.widgets.menu import Menu

        menu = Menu()
        menu.add_item("Item 1", lambda: print("Item 1"))
        menu.add_item("Item 2", lambda: print("Item 2"))

        menu_option = MenuOption(menu=menu)
        option_box = OptionBox(options=[menu_option])
        option_box.wrap(my_widget)
    """

    def __init__(
        self, wrapped_widget=None, menu=None, icon="menu", tooltip="Show menu"
    ):
        """Initialize the menu option.

        Args:
            wrapped_widget: The widget this option is attached to
            menu: Menu object to show when clicked
            icon: Icon name for the button (default: "menu", matching the
                header's menu button — menu affordances share one glyph)
            tooltip: Tooltip text (default: "Show menu")
        """
        super().__init__(
            wrapped_widget=wrapped_widget,
            callback=self._show_menu,
            icon=icon,
            tooltip=tooltip,
        )
        self._menu = menu

    def set_menu(self, menu):
        """Set or update the menu.

        Args:
            menu: Menu object to show
        """
        self._menu = menu

    def set_wrapped_widget(self, widget):
        """Update wrapped widget and reparent menu if needed."""
        super().set_wrapped_widget(widget)
        if self._menu and widget:
            # Reparent menu to wrapped widget while preserving popup window flags
            # (Qt.Tool | Qt.FramelessWindowHint set by _setup_as_popup).
            # Calling setParent(widget) without flags resets the menu to a
            # plain child widget, preventing it from appearing as a popup.
            self._menu.setParent(widget, self._menu.windowFlags())

    def _show_menu(self):
        """Show the menu at the button position."""
        if not self._menu:
            return

        position = getattr(self._menu, "position", "bottom")
        self._menu.show_as_popup(anchor_widget=self._widget, position=position)

        # If this button lives inside another Menu (nested option box), adopt
        # this menu into that host so its hide_on_leave keeps it open while the
        # user interacts here. No-op for the common case where the button sits
        # in a bare option-box container.
        self._adopt_popup_into_enclosing_menu(self._menu)
