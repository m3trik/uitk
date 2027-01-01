# !/usr/bin/python
# coding=utf-8
"""Which drawing an icon name shows: across the application, or on one button.

Code asks for an icon by what it is for (``"menu"``); the map says which drawing
of the set that is (``"more_vertical"``). ``IconManager.icon_map`` is the one
every icon is drawn through, and ``IconEditor`` edits it.

Not Qt's ``QIcon.fromTheme``: its theme is one per process, which inside a host
is the host's, and it knows no button. Not a ``StyleSheet`` token: those belong to
a theme, and an icon stays the one picked in every theme.
"""

from typing import Callable, Dict, Iterable, List, Optional

from uitk.managers.settings_manager import SettingsManager


class IconMap:
    """Icon names mapped to drawings, kept between sessions.

    A mapping is the application's, for every icon of that name, or one button's
    own, by the button's key (``IconManager.name_button``). A button's own wins
    over the application's, which wins over :attr:`DEFAULTS`; a name none of
    them maps draws itself. A mapping is one
    step: a drawing's own name is never looked up again, so ``"menu"`` mapped
    to ``"menu"`` draws the lines.

    Parameters:
        settings: The store. Defaults to one every uitk application shares.
        on_changed: Called, with no arguments, after each change.
    """

    #: The drawings uitk itself picks. Dots say "more for this item", which is
    #: what a uitk menu button opens, with a third of the lines' ink.
    DEFAULTS: Dict[str, str] = {"menu": "more_vertical"}

    KEY = "map"

    def __init__(
        self,
        settings: Optional[SettingsManager] = None,
        on_changed: Optional[Callable[[], None]] = None,
    ):
        self._settings = settings
        self._on_changed = on_changed
        self._data: Optional[dict] = None  # read on first use, never at import
        self._before: dict = {}  # what was shown before the edit in hand

    # ------------------------------------------------------------------ read
    def candidates(self, name: str, button: Optional[str] = None) -> List[str]:
        """The drawings *name* may show (on *button*), the first choice first.

        More than one, so a drawing that has since left the set falls back to
        the next instead of drawing nothing; *name* itself is always among them.
        """
        data = self._load()
        picks = [data["buttons"].get(button, {}).get(name)] if button else []
        picks += [data["application"].get(name), self.DEFAULTS.get(name), name]
        return list(dict.fromkeys(pick for pick in picks if pick))

    def own(self, button: Optional[str] = None) -> Dict[str, str]:
        """What the application maps, or *button* itself: ``{name: drawing}``, a copy."""
        data = self._load()
        return dict(data["buttons"].get(button, {}) if button else data["application"])

    def buttons(self) -> List[str]:
        """The buttons with a mapping of their own, by key, sorted."""
        return sorted(self._load()["buttons"])

    def export(self) -> dict:
        """The whole map, plain data: ``{"application": {name: drawing},
        "buttons": {key: {name: drawing}}}``. Takes :meth:`replace` back."""
        data = self._load()
        return {
            "application": dict(data["application"]),
            "buttons": {key: dict(names) for key, names in data["buttons"].items()},
        }

    # ------------------------------------------------------------------ edit
    def set(
        self, name: str, drawing: Optional[str], button: Optional[str] = None
    ) -> None:
        """Show *drawing* for *name*, everywhere or on *button* alone.

        Parameters:
            name: The icon name code asks for.
            drawing: The drawing to show, by its own name. None takes the
                mapping back; so does the drawing shown without one, which
                leaves nothing to reset.
            button: A button's key, or None for the application.
        """
        data = self._edit()
        own = data["buttons"].setdefault(button, {}) if button else data["application"]
        own.pop(name, None)
        if drawing and drawing != self.candidates(name, button)[0]:
            own[name] = drawing
        self._commit(data)

    def clear(self, buttons: Optional[Iterable[str]] = None) -> None:
        """Take back all the application maps, or all that *buttons*, by key, do."""
        data = self._edit()
        if buttons is None:
            data["application"].clear()
        else:
            for key in buttons:
                data["buttons"].pop(key, None)
        self._commit(data)

    def replace(self, data: dict) -> None:
        """Make the whole map *data* (:meth:`export`'s shape; ``{}`` empties it)."""
        self._edit()
        self._commit(self._clean(data))

    # -------------------------------------------------------------- internal
    @property
    def settings(self) -> SettingsManager:
        """The store, opened on first use."""
        if self._settings is None:
            self._settings = SettingsManager(org="uitk", app="IconMap")
        return self._settings

    def _forget_store(self) -> None:
        """Read the map again at the next use: another store has taken the place of
        the one it came from (:class:`uitk.testing.TestSandbox`)."""
        self._settings = self._data = None

    def _load(self) -> dict:
        if self._data is None:
            self._data = self._clean(self.settings.value(self.KEY, {}))
        return self._data

    def _edit(self) -> dict:
        """The map as stored now, to change and :meth:`_commit`: another open
        application may have written since this one read it."""
        self._before = self.export()
        self.settings.sync()
        self._data = None
        return self._load()

    def _commit(self, data: dict) -> None:
        data["buttons"] = {key: names for key, names in data["buttons"].items() if names}
        self._data = data
        self.settings.setValue(self.KEY, self.export())
        # Out now: one still pending would overwrite what another application
        # writes before this one's next turn of the event loop.
        self.settings.sync()
        if self._on_changed is not None and self._before != self.export():
            self._on_changed()

    @staticmethod
    def _clean(data) -> dict:
        """*data* in the map's shape, whatever is not a name and a drawing left out."""

        def names(value) -> Dict[str, str]:
            pairs = value.items() if isinstance(value, dict) else ()
            return {k: v for k, v in pairs if isinstance(v, str) and v}

        data = data if isinstance(data, dict) else {}
        buttons = data.get("buttons")
        buttons = buttons.items() if isinstance(buttons, dict) else ()
        cleaned = {key: names(value) for key, value in buttons}
        return {
            "application": names(data.get("application")),
            "buttons": {key: value for key, value in cleaned.items() if value},
        }
