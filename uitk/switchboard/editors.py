# !/usr/bin/python
# coding=utf-8
"""The bundled editor windows behind ``Switchboard.editors``.

The Switchboard ships five top-level editor windows that operate on its
state — :class:`StyleEditor`, :class:`IconEditor`, :class:`ShortcutEditor`,
:class:`SwitchboardBrowser` and :class:`PresetEditor`. Without a central exposure point each caller
re-implements the same five-line pattern of "cache, probe for deletion,
recreate if dead, show, raise". The registry centralizes that:

    self.sb.editors.show("style_editor")   # opens / focuses by name
    self.sb.editors.browser                # property access
    self.sb.editors.show("ui_browser").raise_()

An editor's name is its window title's (``"UI Browser"`` -> ``"ui_browser"``),
so the launcher row it gets reads like the header of the window it opens.

Editor instances are cached on the registry — re-showing the same window
across invocations rather than spawning a new one — and auto-recover when
the underlying Qt object has been deleted (e.g. the user clicked the OS
close button and Qt destroyed the C++ side).

Mirrors the spirit of :class:`mayatk.MayaUiHandler`'s "use what's given,
otherwise stand one up" pattern; the registry doesn't need a host instance
because the Switchboard itself is the ambient host.
"""

from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Optional


if TYPE_CHECKING:  # pragma: no cover
    from qtpy import QtWidgets


class _EditorRegistry:
    """Lazy, auto-recovering cache of singleton editors bound to a Switchboard.

    The registry hands out one instance per editor name and rebuilds the
    instance if a stale C++ pointer is detected. Parent resolution prefers
    the switchboard's marking-menu handler (so editors land in the same
    window tree as other floating tools) and falls back to the
    switchboard's QObject parent.
    """

    # Editor names → factory specs. Each spec is a (module_path, class_name,
    # needs_switchboard[, kwargs]) tuple resolved lazily so importing the module
    # doesn't drag every editor module into memory. The optional 4th element is a
    # dict of extra constructor kwargs (e.g. a focused-launch flag).
    #
    # A name is its window title's, lowercased with underscores: the launcher
    # lists the editors by name beside the UIs, whose rows read like their
    # headers.
    _EDITORS: Dict[str, tuple] = {
        "style_editor": ("uitk.widgets.editors.style_editor", "StyleEditor", False),
        # Its own window, not a page of the Style Editor: that one's values
        # belong to a theme, and an icon stays the one picked in every theme.
        "icon_editor": ("uitk.widgets.editors.icon_editor", "IconEditor", True),
        "shortcut_editor": (
            "uitk.widgets.editors.shortcut_editor.registry_editor",
            "ShortcutEditor",
            True,
        ),
        # The same editor pinned to the ⌘ Commands view with the UI selector
        # hidden — the marking menu's key, the menu each chord opens and the
        # navigation commands; its toggle lists every shortcut. Cached
        # separately from "shortcut_editor" so the full customizer and this
        # focused view are independent windows.
        "marking_menu_shortcuts": (
            "uitk.widgets.editors.shortcut_editor.registry_editor",
            "ShortcutEditor",
            True,
            {"focus": "commands"},
        ),
        "ui_browser": (
            "uitk.widgets.editors.switchboard_browser",
            "SwitchboardBrowser",
            True,
        ),
        # Every preset of every tool (lock, collections, backup / import) --
        # needs no switchboard: it reads the presets root, never a loaded UI.
        "preset_editor": (
            "uitk.widgets.editors.preset_editor",
            "PresetEditor",
            False,
        ),
    }

    #: What each editor does, one sentence: the launcher's Description column.
    _DESCRIPTIONS: Dict[str, str] = {
        "style_editor": "Pick a theme and tune its colors and metrics, saved as presets.",
        "icon_editor": "Pick the drawing an icon shows, everywhere or on one button.",
        "shortcut_editor": "Search, edit and reset every shortcut, with presets and import/export.",
        "marking_menu_shortcuts": "Set the menu key, the menu each chord opens and the navigation keys.",
        "ui_browser": "Search, launch and tag every registered UI and app.",
        "preset_editor": "Browse, lock, hide and share every tool's presets in one tree.",
    }

    #: Former editor names, still opened through the deprecation window:
    #: ``{old: (new, remove_in)}``.
    _RENAMED: Dict[str, str] = {
        # It holds the marking menu's key and chords, not every global shortcut.
        "global_shortcuts": "marking_menu_shortcuts",
    }

    def __init__(self, sb):
        self._sb = sb
        self._cache: Dict[str, Any] = {}
        # Hooks run once, immediately after each editor is built. Lets
        # host packages (tentacle/mayatk) wire DCC-specific configuration
        # (e.g. Maya collision checkers) without coupling uitk to them.
        self._post_build_hooks: Dict[str, List[Callable]] = {}
        self.add_post_build_hook("style_editor", self._offer_icon_editor)

    # ── Public API ──────────────────────────────────────────────────────────

    def names(self) -> Iterable[str]:
        """Return the editor names this registry knows how to build."""
        return tuple(self._EDITORS.keys())

    def description(self, name: str) -> str:
        """What editor *name* does, in one sentence (``""`` when unknown)."""
        return self._DESCRIPTIONS.get(name, "")

    def add_post_build_hook(self, name: str, hook: Callable) -> None:
        """Register a callable to run when *name* editor is first built.

        The hook receives the editor instance:
        ``hook(editor) -> None``. Hooks fire once per build or
        :meth:`adopt` (which means again after the editor is destroyed and
        recreated). Registration is idempotent — adding the same hook twice
        has no effect.

        Args:
            name: Editor name (one of :meth:`names`).
            hook: ``Callable[[editor], None]``.
        """
        name = self._known(name)
        bucket = self._post_build_hooks.setdefault(name, [])
        if hook not in bucket:
            bucket.append(hook)

    def get(self, name: str) -> "QtWidgets.QWidget":
        """Return a live editor instance for *name*.

        Constructs on first access; subsequent accesses return the cached
        instance unless the Qt object has been destroyed, in which case
        the registry rebuilds transparently.
        """
        name = self._known(name)
        cached = self.peek(name)
        if cached is not None:
            return cached
        instance = self._build(name)
        self._cache[name] = instance
        return instance

    def peek(self, name: str) -> Optional["QtWidgets.QWidget"]:
        """Return the live instance of *name* if one is built, else None.

        Never builds -- the probe for "is this editor open" questions that
        must not construct a window to answer them.
        """
        cached = self._cache.get(name)
        if cached is not None and self._sb._widget_is_alive(cached):
            return cached
        return None

    def adopt(self, name: str, widget: "QtWidgets.QWidget") -> bool:
        """Make *widget*, built outside the registry, the *name* editor.

        For an editor constructed directly (``SwitchboardBrowser(switchboard=sb)``):
        once adopted, :meth:`get` / :meth:`show` / :meth:`peek` return it -- so
        the launcher's row for *name* reports and raises that window instead of
        building a second -- and the post-build hooks run on it as on a build
        here. A live editor already cached wins: adoption never replaces one.

        Parameters:
            name: Editor name (one of :meth:`names`).
            widget: The editor instance.

        Returns:
            True when *widget* is (now) the cached editor.

        Raises:
            KeyError: *name* is not an editor this registry knows.
        """
        name = self._known(name)
        cached = self.peek(name)
        if cached is not None:
            return cached is widget
        self._cache[name] = widget
        self._run_post_build_hooks(name, widget)
        return True

    def requires_switchboard(self, name: str) -> bool:
        """Whether *name* operates on this switchboard's registry.

        True for the UI Browser and the Shortcut and Icon Editors, which list
        the registered UIs; False for editors reading their own stores (the
        Style and Preset Editors).
        """
        name = self._known(name)
        return bool(self._EDITORS[name][2])

    def show(self, name: str, *, raise_window: bool = True) -> "QtWidgets.QWidget":
        """Show, optionally raise / activate, and return the named editor.

        Folds the four-step pattern from every caller (cache check, deletion
        probe, show, raise) into one call. The presentation half — including
        the popup-context recovery a menu-triggered editor needs — is
        :meth:`~uitk.widgets.windowPanel.WindowPanel.present`, shared with
        every other uitk window (a non-``WindowPanel`` editor, should one ever
        be registered, falls back to a plain show).
        """
        editor = self.get(name)
        present = getattr(editor, "present", None)
        if callable(present):
            return present(raise_window=raise_window)
        editor.show()  # not a WindowPanel — nothing to recover from
        if raise_window:
            editor.raise_()
            editor.activateWindow()
        return editor

    # ── Property shortcuts ──────────────────────────────────────────────────

    @property
    def style(self) -> "QtWidgets.QWidget":
        return self.get("style_editor")

    @property
    def icons(self) -> "QtWidgets.QWidget":
        return self.get("icon_editor")

    @property
    def shortcut(self) -> "QtWidgets.QWidget":
        return self.get("shortcut_editor")

    @property
    def browser(self) -> "QtWidgets.QWidget":
        return self.get("ui_browser")

    @property
    def presets(self) -> "QtWidgets.QWidget":
        return self.get("preset_editor")

    # ── Internal ────────────────────────────────────────────────────────────

    def _known(self, name: str) -> str:
        """*name*, checked against the editors this registry knows.

        Raises:
            KeyError: *name* is not an editor this registry knows.
        """
        if name in self._RENAMED:
            new = self._RENAMED[name]
            import pythontk as ptk

            ptk.Deprecation.warn(
                f"sb.editors {name!r}",
                f"sb.editors {new!r}",
                remove_in="1.17.0",  # a literal: the release gate reads the window off it
                kind="value",
                since="2026-12-14",
                stacklevel=3,
            )
            return new
        if name not in self._EDITORS:
            raise KeyError(
                f"Unknown editor {name!r}. Available: {', '.join(self.names())}"
            )
        return name

    def _offer_icon_editor(self, style_editor) -> None:
        """Put the Icon Editor in the Style Editor's menu: how a tool looks is
        looked for there, and the Style Editor itself knows no switchboard."""
        style_editor.header.menu.add(
            "QPushButton",
            setObjectName="btn_icon_editor",
            setText="Icon Editor…",
            setToolTip=self.description("icon_editor"),
            clicked=lambda *_: self.show("icon_editor"),
        )

    def _resolve_parent(self):
        """Pick the most appropriate parent for a freshly-built editor.

        Prefers ``sb.handlers.marking_menu`` so editors join the same
        floating-window tree as the marking-menu-launched UIs. Falls back
        to the switchboard's QObject parent (which always exists since
        Switchboard inherits from QObject) — typically the host DCC's
        main window.
        """
        handlers = getattr(self._sb, "handlers", None)
        marking_menu = getattr(handlers, "marking_menu", None) if handlers else None
        if marking_menu is not None:
            return marking_menu
        return self._sb.parent()

    def _build(self, name: str):
        """Instantiate the editor by name, importing its module on demand."""
        spec = self._EDITORS[name]
        module_path, class_name, needs_switchboard = spec[0], spec[1], spec[2]
        extra_kwargs = spec[3] if len(spec) > 3 else {}
        import importlib

        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)

        parent = self._resolve_parent()
        if needs_switchboard:
            instance = cls(switchboard=self._sb, parent=parent, **extra_kwargs)
        else:
            instance = cls(parent=parent, **extra_kwargs)

        # An editor that adopted itself while constructing (the browser does)
        # has had its hooks run already.
        if self._cache.get(name) is not instance:
            self._run_post_build_hooks(name, instance)
        return instance

    def _run_post_build_hooks(self, name: str, instance) -> None:
        """Run *name*'s post-build hooks on *instance*; a failing hook is logged."""
        for hook in self._post_build_hooks.get(name, ()):
            try:
                hook(instance)
            except Exception as exc:  # noqa: BLE001
                logger = getattr(self._sb, "logger", None)
                if logger is not None:
                    logger.warning(
                        f"[editors] Post-build hook {hook} raised for {name!r}: {exc}"
                    )
