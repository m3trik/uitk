# !/usr/bin/python
# coding=utf-8
"""Switchboard-side keyboard shortcut machinery.

This module is paired with :mod:`uitk.managers.shortcut_manager`:

* The generic primitives (``GlobalShortcut``, ``ShortcutManager``,
  ``ShortcutMixin``, scope-name <-> ``Qt.ShortcutContext`` helpers)
  live in ``uitk.managers.shortcut_manager`` and can be used by any
  widget independent of Switchboard.

* The Switchboard-only pieces (the ``@Shortcut`` slot-decorator and
  ``_Shortcuts``, behind the Switchboard, which scans Slot classes for decorated
  methods, applies user overrides from ``ui.settings``, and live-binds
  ``QShortcut`` objects on the main window) live here.

Public surface re-exported from :mod:`uitk.switchboard`:
    Shortcut — slot-method decorator, e.g. ``@Shortcut("Ctrl+S")``.
"""

import inspect
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from qtpy import QtCore, QtGui, QtWidgets

from uitk.managers.shortcut_manager import (
    GlobalShortcut,
    SCOPE_NAME_TO_CONTEXT,
    ShortcutManager,
)


class Shortcut:
    """Decorator to assign a keyboard shortcut to a slot method.

    This decorator attaches metadata to the function that the Switchboard uses
    to automatically register QShortcuts when the slots class is instantiated.

    Args:
        sequence (str): Key sequence (e.g., "Ctrl+S", "Alt+F4").
        context (QtCore.Qt.ShortcutContext, optional): The context for the shortcut.
            Defaults to Qt.WindowShortcut (Available when parent window is focused).
            Use Qt.WidgetShortcut for widget-specific scope.
        name (str, optional): A human-readable name for the action (for Settings/UI).
            Defaults to the function name.
        doc (str, optional): A description of the action. Defaults to function docstring.
        robust (bool, optional): If True, uses GlobalShortcut with event filtering,
            which is more reliable in complex hosts (like Maya) and supports release events.
            Defaults to False (standard QShortcut).
        hidden (bool, optional): If True, the binding is omitted from the shortcut
            editor's default view (still listed under the editor's "Show hidden"
            toggle, so it remains discoverable and collision-checked). Use for
            conventional/functional keys that should not clutter the list.
            Defaults to False. May be overridden per-binding at runtime via
            :meth:`Switchboard.set_binding_hidden`.
        editable (bool, optional): If False, the binding is shown in the editor
            but cannot be rebound by the user (a fixed, semantic key). Defaults
            to True.
    """

    def __init__(
        self,
        sequence: str,
        context: QtCore.Qt.ShortcutContext = QtCore.Qt.WindowShortcut,
        name: Optional[str] = None,
        doc: Optional[str] = None,
        robust: bool = False,
        hidden: bool = False,
        editable: bool = True,
    ):
        self.sequence = sequence
        self.context = context
        self.name = name
        self.doc = doc
        self.robust = robust
        self.hidden = hidden
        self.editable = editable

    def __call__(self, func: Callable) -> Callable:
        func._shortcut_meta = {
            "sequence": self.sequence,
            "context": self.context,
            "name": self.name,
            "doc": self.doc,
            "robust": self.robust,
            "hidden": self.hidden,
            "editable": self.editable,
        }
        return func


class _Shortcuts:
    """Keyboard shortcuts behind the Switchboard: slot shortcuts, UI-less
    commands and the cold-start standins for application-scoped bindings. Owns the
    command registry and every live shortcut it made; reads the Switchboard
    (settings, ``context_tags``, loaded UIs, slot instances) at call time, since a
    host sets its context tags after construction.
    """

    def __init__(self, sb):
        self._sb = sb
        # UI-less, shortcut-bindable commands: name -> spec, and name -> live
        # shortcut. Bound lazily once a host window exists (on_ui_loaded), so
        # registration order is free.
        self.commands: dict = {}
        self.command_shortcuts: dict = {}
        # Cold-start standins for *application*-scoped slot shortcuts whose owning
        # UI hasn't been built yet: (ui_name, method) -> QShortcut. An app-scoped
        # binding should fire from a fresh session without first opening its tool,
        # but register_slots_shortcuts only runs when the UI is built. These
        # host-owned standins build-then-invoke on press and are disposed the moment
        # the real UI builds (its real shortcut takes over). Scanned once, on the
        # first on_ui_loaded with a visible host.
        self.deferred_slot_shortcuts: dict = {}
        self.deferred_slots_scanned: bool = False

    @staticmethod
    def _as_bool(value: Any) -> bool:
        """Coerce a persisted settings value to ``bool``.

        The QSettings backend may round-trip a bool as a real ``bool`` or as a
        ``"true"``/``"false"`` / ``"1"``/``"0"`` string depending on platform, so a
        bare ``bool(value)`` would read the string ``"false"`` as ``True``. Normalize
        both forms here.
        """
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    # ─────────────────────────────────────────────────────────────────
    # Host-namespaced persistence
    #
    # QSettings is shared across processes by ``(org, app)``, so a Maya and a
    # Blender session would otherwise read/write the SAME ``shortcuts.*``
    # overrides — a shortcut assigned in one host silently appears (or, worse,
    # collides) in the other. The key prefix is namespaced by the host's
    # ``context_tags`` (``shortcuts_maya.`` / ``shortcuts_blender.`` / plain
    # ``shortcuts.`` for standalone), mirroring
    # ``MarkingMenu._binding_store_key`` so BOTH binding systems key off the same
    # host identity and can't drift apart.
    # ─────────────────────────────────────────────────────────────────

    def host_suffix(self) -> str:
        """Host-context suffix: ``"_maya"`` / ``"_blender"`` / ``""`` (standalone).
        Delegates to the shared :func:`host_namespace_suffix` so it stays identical
        to the marking-menu binding store's scheme (drift would re-introduce
        cross-host collisions). Underpins both :meth:`shortcut_ns` (shortcut/command
        keys) and :meth:`host_namespaced_branch` (per-panel widget-state branches)."""
        return ShortcutManager.host_namespace_suffix(
            getattr(self._sb, "context_tags", None)
        )

    def shortcut_ns(self) -> str:
        """Settings-key prefix for every slot/command override, host-namespaced
        (e.g. ``"shortcuts_maya."``). Single source of truth for the prefix so the
        write path, the read/registry path, and the deferred-bind scan can't
        drift apart — drift would re-introduce the cross-host collision."""
        return f"shortcuts{self.host_suffix()}."

    def host_namespaced_branch(self, name: str) -> str:
        """Host-namespace a per-panel settings BRANCH name (e.g. ``"mirror"`` ->
        ``"mirror_maya"``), the widget-state analog of :meth:`shortcut_ns`.

        Single source of truth for ``Switchboard.add_ui`` (the branch a loaded
        UI's ``ui.settings``/``ui.state`` actually uses),
        ``MainWindow._relative_state`` (the not-loaded sibling fallback), and
        ``get_shortcut_registry`` (reads overrides from that same branch without
        force-loading the UI) — drift between them would re-introduce the
        cross-host collision this namespacing exists to prevent.
        """
        return name + self.host_suffix()

    #: Suffixes of the settings twins stored beside a slot override's sequence.
    _SLOT_KEY_TWINS = ("", ".scope", ".hidden", ".editable")

    def slot_shortcut_key(self, slots_cls_name: str, method: str, settings=None) -> str:
        """The settings key for a slot's shortcut override, ``{ns}{class}.{method}``.

        The one builder shared by the bind, registry and write paths. Given the
        UI's *settings* store, it also carries an override across a rename of
        the slots class to the ``<Base>Slots`` convention (``Edit`` ->
        ``EditSlots``). Binding survives such a rename (``find_slots_class``
        tries both names), but the override is keyed by the class name, so the
        rename would silently orphan every saved binding. When the new key holds
        nothing and the legacy ``{ns}<Base>.{method}`` key is present, the
        legacy value and its ``.scope`` / ``.hidden`` / ``.editable`` twins are
        copied to the new key. The legacy keys are left in place, as
        :meth:`migrate_shortcuts_to_host_namespace` leaves its source keys, and
        a value already under the new key is never overwritten.

        Parameters:
            slots_cls_name: The slots class name (the key namespace).
            method: The slot method name.
            settings: The per-UI store (``value`` / ``setValue``) to migrate
                in, or ``None`` to only build the key.

        Returns:
            str: The settings key.
        """
        ns = self.shortcut_ns()
        key = f"{ns}{slots_cls_name}.{method}"
        base = slots_cls_name[: -len(self._sb.SLOT_SUFFIX)]
        if (
            settings is None
            or not base
            or not slots_cls_name.endswith(self._sb.SLOT_SUFFIX)
            or settings.value(key) is not None
        ):
            return key
        legacy = f"{ns}{base}.{method}"
        if settings.value(legacy) is None:
            return key
        for twin in self._SLOT_KEY_TWINS:
            value = settings.value(legacy + twin)
            if value is not None and settings.value(key + twin) is None:
                settings.setValue(key + twin, value)
        return key

    def migrate_shortcuts_to_host_namespace(self) -> None:
        """One-shot: copy legacy un-suffixed ``shortcuts.*`` overrides into this
        host's namespaced keys, so existing customizations survive the move to
        host-namespaced persistence.

        Before namespacing, Maya and Blender shared one ``shortcuts.*`` set. On
        first run each host *copies* that shared set into its own namespace and
        then diverges; the legacy keys are deliberately left orphaned so the
        *other* host can still seed from them (re-running clears nothing). A
        host that already has a namespaced key wins — a value the user changed
        post-migration is never clobbered. Standalone (no suffix) keeps the
        legacy keys as-is. Idempotent via a per-host marker.

        Writes TWO twins per legacy key: one under the legacy key's own branch
        (``head``, for a global bucket like ``commands``/``configurable`` that
        ``Switchboard.add_ui`` never renames) and one under ``head + suffix``
        (for a per-panel branch — ``add_ui`` now host-namespaces the branch
        itself, so a window/widget-scope override must land where the loaded
        UI's ``ui.settings`` will actually look for it). The extra twin under a
        global bucket is simply unused dead data — nothing ever branches
        ``"commands" + suffix`` — so writing both unconditionally is safe
        without needing to know which ``head`` values are panel names.
        """
        suffix = self.host_suffix()
        if not suffix:
            return  # standalone keeps the legacy un-suffixed keys (no collision)
        marker = f"shortcuts_migrated{suffix}"
        if self._sb.configurable.value(marker):
            return
        legacy_prefix = "shortcuts."
        host_prefix = f"shortcuts{suffix}."
        for key in self._sb.settings.keys():
            head, sep, tail = key.partition("/")
            if not sep or not tail.startswith(legacy_prefix):
                continue
            leaf = tail[len(legacy_prefix) :]
            for twin_head in (head, self.host_namespaced_branch(head)):
                twin = f"{twin_head}/{host_prefix}{leaf}"
                if self._sb.settings.value(twin) is None:
                    self._sb.settings.setValue(twin, self._sb.settings.value(key))
        self._sb.configurable.setValue(marker, True)

    @staticmethod
    def excluded_slot(ui: QtWidgets.QWidget, name: str) -> bool:
        """Whether the slot *name* on *ui* is one this host cannot serve: a
        widget of that name, or a group holding it, is hidden by a hard
        exclusion (``hidden_by_policy == "requires"``: a ``requires`` tag,
        tentacle's ``Slots.requires`` or ``Slots.hide_unless``). Such a slot is
        no shortcut target: not listed, not bound, and a key bound before the
        hide does nothing."""
        find = getattr(ui, "findChildren", None)
        for widget in find(QtWidgets.QWidget, name) if find is not None else ():
            node = widget
            while node is not None and node is not ui:
                if getattr(node, "hidden_by_policy", None) == "requires":
                    return True
                node = node.parentWidget()
        return False

    def register_slots_shortcuts(
        self, ui: QtWidgets.QWidget, slots_instance: object
    ) -> None:
        slots_cls_name = slots_instance.__class__.__name__
        self._sb.logger.debug(
            f"[register_slots_shortcuts] Scanning {slots_cls_name} for shortcuts..."
        )

        # Collect property names from the MRO so we can skip them.
        # inspect.getmembers calls getattr() on every attribute, which
        # triggers @property getters.  If a getter has side-effects (e.g.
        # lazy init that validates external state) it can raise and crash
        # the entire registration.  Skipping properties is safe here
        # because shortcut metadata lives on regular methods, never on
        # properties.
        _property_names: set = set()
        for _cls in type(slots_instance).__mro__:
            for _k, _v in vars(_cls).items():
                if isinstance(_v, property):
                    _property_names.add(_k)

        for name in sorted(dir(slots_instance)):
            if name in _property_names:
                continue
            try:
                method = getattr(slots_instance, name)
            except Exception:
                continue
            if not inspect.ismethod(method):
                continue
            # 1. Check for metadata from decorator
            meta = getattr(method, "_shortcut_meta", {})

            # 2. Check for attribute-style definition (dynamic assignment in __init__)
            # Support func.shortcut = "Ctrl+S"
            attr_seq = getattr(method, "shortcut", None)
            if attr_seq and not meta.get("sequence"):
                meta["sequence"] = attr_seq
                meta["context"] = getattr(
                    method, "shortcut_context", QtCore.Qt.WindowShortcut
                )

            # 3. Resolve the effective binding: decorator default + user
            # override (sequence + scope). The override is read BEFORE the
            # empty-check below, so a shortcut the user assigned via the editor to
            # an UNDECORATED slot (no @Shortcut default) is still re-created on
            # the next session. The previous `if not default_sequence: continue`
            # bailed first, silently dropping every editor-assigned binding on a
            # plain widget slot until the user reassigned it.
            default_sequence = meta.get("sequence")  # None for undecorated slots
            final_sequence = default_sequence
            default_context = meta.get("context", QtCore.Qt.WindowShortcut)
            final_context = default_context
            settings_key = self.slot_shortcut_key(
                slots_cls_name, name, getattr(ui, "settings", None)
            )
            scope_settings_key = f"{settings_key}.scope"

            if hasattr(ui, "settings"):
                user_override = ui.settings.value(settings_key)
                # A *present* override wins, including an empty string — that is
                # an explicit "no shortcut" (the user cleared a binding that has
                # a non-empty decorator default). Only a *missing* override
                # (``None``) falls through to the default. ``if user_override:``
                # would wrongly resurrect the default for a cleared binding.
                if user_override is not None:
                    final_sequence = user_override
                scope_override = ui.settings.value(scope_settings_key)
                # Validate against known scopes so legacy/garbage values
                # silently fall back to the decorator default.
                if scope_override in SCOPE_NAME_TO_CONTEXT:
                    final_context = ShortcutManager.scope_name_to_context(
                        scope_override
                    )

            # Nothing to bind: no decorator default AND no (non-empty) override.
            if not final_sequence:
                continue
            # A slot the host cannot serve takes no key (excluded_slot).
            if self.excluded_slot(ui, name):
                continue

            # 4. Register
            self._create_switchboard_shortcut(
                ui,
                slots_instance,
                method,
                name,
                final_sequence,
                final_context,
                meta.get("robust", False),
            )

        # The UI is now built, so its real (UI-context) shortcuts above own
        # their keys. Drop any cold-start standins for this UI — a leftover
        # standin on the same app-scoped key would make Qt's activation
        # ambiguous (neither fires). No-op when there were none.
        self.dispose_deferred_slot_shortcuts(ui.objectName())

    @staticmethod
    def _adapt_shortcut_callback(callback: Callable) -> Callable:
        """Return a zero-arg callable for a shortcut trigger.

        A shortcut/GlobalShortcut trigger passes no arguments, but slots/commands
        often expect ``widget``; inject ``widget=None`` for those. Shared by the
        slot (:meth:`_create_switchboard_shortcut`) and command
        (:meth:`bind_command`) binders.
        """
        try:
            wants_widget = "widget" in inspect.signature(callback).parameters
        except (TypeError, ValueError):
            wants_widget = False  # builtins / C funcs without an introspectable sig
        return (lambda: callback(widget=None)) if wants_widget else callback

    def _create_switchboard_shortcut(
        self,
        ui: QtWidgets.QWidget,
        slots_instance: object,
        method: callable,
        method_name: str,
        sequence: str,
        context: int = QtCore.Qt.WindowShortcut,
        robust: bool = False,
    ):
        """Internal helper to create and connect the QShortcut object."""
        parent = ui  # Default parent is the Main Window
        if context == QtCore.Qt.ApplicationShortcut:
            # Application scope must fire even when this slot's window is hidden
            # (that's the whole point of "anywhere in the host app"). A QShortcut
            # is disabled while its owner widget is hidden — regardless of scope —
            # so own it by an always-visible host window instead of the slot UI,
            # which is hidden whenever the tool isn't open. See
            # resolve_application_host for the Qt rationale.
            parent = ShortcutManager.resolve_application_host(ui)
        elif context == QtCore.Qt.WidgetShortcut:
            # If strictly widget scoped, we might need a specific widget provided.
            # But normally Switchboard shortcuts are Window scoped (Global implementations).
            pass

        key_seq = QtGui.QKeySequence(sequence)

        if robust:
            # robust=True uses GlobalShortcut with event filter (e.g. for Maya)
            shortcut = GlobalShortcut(key_seq, parent, context=context)
        else:
            shortcut = QtWidgets.QShortcut(key_seq, parent)
            shortcut.setContext(context)

        # Adapt the call: a shortcut trigger sends no arguments, so inject
        # widget=None for slots that expect a widget. Checked at the press as
        # well: a panel's *_init can hide its widget after this binds.
        call = self._adapt_shortcut_callback(method)

        def wrapper():
            if not self.excluded_slot(ui, method_name):
                call()
        if robust:
            shortcut.pressed.connect(wrapper)
        else:
            shortcut.activated.connect(wrapper)

        # Store to prevent GC and enable Live Re-binding
        if not hasattr(slots_instance, "_connected_shortcuts"):
            # Map: method_name -> QShortcut
            slots_instance._connected_shortcuts = {}

        slots_instance._connected_shortcuts[method_name] = shortcut

        self._sb.logger.debug(
            f"[shortcut] Bound '{sequence}' -> {slots_instance.__class__.__name__}.{method_name}"
        )

    def widget_has_shortcut(self, widget: QtWidgets.QWidget) -> bool:
        name = widget.objectName()
        ui = getattr(widget, "ui", None)
        if not name or ui is None:
            return False
        slots_instance = self._sb.get_slots_instance(ui)
        connected = getattr(slots_instance, "_connected_shortcuts", None) or {}
        return name in connected

    def get_shortcut_registry(self, ui: QtWidgets.QWidget) -> List[Dict[str, Any]]:
        # Get the slots instance for this UI
        slots_instance = self._sb.get_slots_instance(ui)
        if not slots_instance:
            return []

        slots_cls_name = slots_instance.__class__.__name__

        # Candidate slots: widget objectNames in the live UI tree that have a
        # matching public slot method, plus any @shortcut-decorated method.
        widget_names = {
            w.objectName()
            for w in ui.findChildren(QtWidgets.QWidget)
            if w.objectName() and not w.objectName().startswith("qt_")
        }
        slot_method_names = {
            name
            for name in widget_names
            if callable(getattr(slots_instance, name, None))
            and not name.endswith("_init")
            and not name.startswith("_")
        }
        for name, method in inspect.getmembers(
            slots_instance, predicate=inspect.ismethod
        ):
            if getattr(method, "_shortcut_meta", {}).get("sequence"):
                slot_method_names.add(name)
        slot_method_names = {
            name for name in slot_method_names if not self.excluded_slot(ui, name)
        }

        # Override store: the live UI's per-UI QSettings, or None when the UI
        # carries no settings store.
        return self._build_shortcut_entries(
            slots_cls_name,
            slot_method_names,
            lambda n: getattr(slots_instance, n, None),
            getattr(ui, "settings", None),
        )

    def _build_shortcut_entries(
        self,
        slots_cls_name: str,
        slot_method_names,
        resolve_method,
        settings,
    ) -> List[Dict[str, Any]]:
        """Build shortcut-registry entries from resolved inputs.

        The single source of truth for an entry's shape and its default /
        current (override) resolution, shared by the live
        :meth:`get_shortcut_registry` (instance + live widget tree) and the
        static, no-instantiation path that lists every UI at once.

        Parameters:
            slots_cls_name: Slots class name — the QSettings key namespace.
            slot_method_names: Candidate method names to emit entries for.
            resolve_method: ``name -> method/function`` (a bound method for the
                live path, an unbound function for the static path) or ``None``.
            settings: The store holding user overrides (the same
                ``{_shortcut_ns}{cls}.{method}`` keys the live UI writes — the
                prefix is host-namespaced, see :meth:`shortcut_ns`; a key saved
                under the class's pre-``Slots`` name is carried forward, see
                :meth:`slot_shortcut_key`), or ``None`` when no store is
                available.
        """
        settings_value = settings.value if settings is not None else (lambda _k: None)
        registry: List[Dict[str, Any]] = []
        for name in sorted(slot_method_names):
            method = resolve_method(name)
            if not method or not callable(method):
                continue

            meta = getattr(method, "_shortcut_meta", {})
            attr_seq = getattr(method, "shortcut", None)

            default = meta.get("sequence", attr_seq)
            doc = meta.get("doc") or method.__doc__ or ""

            default_context = meta.get("context", QtCore.Qt.WindowShortcut)
            default_scope = ShortcutManager.context_to_scope_name(default_context)

            # Current = user override when present. Present-but-empty ("") is an
            # explicit clear (no shortcut); only a missing override (None)
            # reverts to the default. See the note in ``_register_shortcuts``.
            current = default
            current_scope = default_scope
            settings_key = self.slot_shortcut_key(slots_cls_name, name, settings)
            override = settings_value(settings_key)
            if override is not None:
                current = override
            scope_override = settings_value(f"{settings_key}.scope")
            # Only honor overrides that map to a known scope. Anything else
            # (legacy bad data, manual edits, mis-typed values) is ignored so
            # the user falls back to the decorator default rather than a
            # stuck/garbage scope label.
            if scope_override in SCOPE_NAME_TO_CONTEXT:
                current_scope = scope_override

            # Visibility / editability: the declarative decorator (or command
            # spec) default, overridable per-binding at runtime via the
            # ``.hidden`` / ``.editable`` settings twins (written by
            # :meth:`set_binding_hidden` / :meth:`set_binding_editable`). A
            # *missing* override (None) keeps the declared default; a present
            # value wins. Read through the same ``settings_value`` reader the
            # sequence/scope overrides use, so slots and commands share one
            # mechanism (DRY).
            hidden = bool(meta.get("hidden", False))
            editable = bool(meta.get("editable", True))
            hidden_override = settings_value(f"{settings_key}.hidden")
            if hidden_override is not None:
                hidden = _Shortcuts._as_bool(hidden_override)
            editable_override = settings_value(f"{settings_key}.editable")
            if editable_override is not None:
                editable = _Shortcuts._as_bool(editable_override)

            registry.append(
                {
                    "class": slots_cls_name,
                    "method": name,
                    "name": meta.get("name", name),
                    "current": current,
                    "default": default,
                    "current_scope": current_scope,
                    "default_scope": default_scope,
                    "doc": inspect.cleandoc(doc).split("\n")[0] if doc else "",
                    "hidden": hidden,
                    "editable": editable,
                }
            )

        return registry

    def get_static_shortcut_registry(self, ui_name: str) -> List[Dict[str, Any]]:
        slots_cls = self._sb.find_slots_class(
            self._sb.get_base_name(ui_name), allow_sole_fallback=True
        )
        if slots_cls is None:
            return []

        # Public slot methods whose names match a declared widget, plus any
        # @shortcut-decorated method (read from the class — unbound functions).
        widget_names = self._ui_widget_names(ui_name)
        slot_method_names = {
            name
            for name in widget_names
            if callable(getattr(slots_cls, name, None))
            and not name.endswith("_init")
            and not name.startswith("_")
        }
        for name, func in inspect.getmembers(slots_cls, predicate=inspect.isfunction):
            if getattr(func, "_shortcut_meta", {}).get("sequence"):
                slot_method_names.add(name)

        # Read overrides from the SAME per-UI, host-namespaced settings branch
        # the loaded UI uses (see ``Switchboard.add_ui`` /
        # ``_host_namespaced_branch``), so a binding persisted while the UI was
        # open is reflected here without rebuilding.
        settings = self._sb.ui_settings(ui_name)
        return self._build_shortcut_entries(
            slots_cls.__name__,
            slot_method_names,
            lambda n: getattr(slots_cls, n, None),
            settings,
        )

    def _ui_widget_names(self, ui_name: str) -> set:
        """Widget objectNames declared in a UI's ``.ui`` file, or in the layout a
        UI built in code starts from (no instantiation).

        Mirrors what :meth:`get_shortcut_registry` reads from a live tree via
        ``findChildren(QWidget)``: every ``<widget>`` name except the top-level
        window itself (which ``findChildren`` also excludes) and Qt-internal
        ``qt_*`` names. Returns an empty set if the file can't be resolved/read.
        """
        import xml.etree.ElementTree as ET

        actual = self._sb.find_ui_filename(ui_name, unique_match=True)
        filepath = (
            self._sb.registry.ui_registry.get(filename=actual, return_field="filepath")
            if actual
            else None
        )
        if actual and not filepath:
            built = self._sb._built_ui(actual)
            filepath = built and built.layout
        if not filepath:
            return set()
        try:
            root = ET.parse(filepath).getroot()
        except (ET.ParseError, OSError):
            return set()

        top = root.find("widget")  # the main window element itself
        top_name = top.get("name") if top is not None else None
        tags = self._sb.context_tags

        def excluded(w) -> bool:
            """A ``requires`` tag this host shares nothing with (the static
            half of :meth:`excluded_slot`)."""
            requires = w.findtext("property[@name='requires']/string")
            if not (requires and tags):
                return False
            wanted = {t for t in re.split(r"[|,\s]+", requires) if t}
            return bool(wanted) and not (wanted & tags)

        return {
            name
            for w in root.iter("widget")
            if (name := w.get("name"))
            and name != top_name
            and not name.startswith("qt_")
            and not excluded(w)
        }

    def set_user_shortcut(
        self,
        ui: QtWidgets.QWidget,
        slot_name: str,
        sequence: str,
        scope: Optional[str] = None,
    ) -> None:
        slots_instance = self._sb.get_slots_instance(ui)
        if not slots_instance:
            return

        cls_name = slots_instance.__class__.__name__
        key = self.slot_shortcut_key(cls_name, slot_name, getattr(ui, "settings", None))
        scope_key = f"{key}.scope"

        # 1. Update Persistent Settings. Treat empty scope the same as
        # None — don't write garbage that the registry would have to
        # filter on read.
        if hasattr(ui, "settings"):
            ui.settings.setValue(key, sequence)
            if scope:
                ui.settings.setValue(scope_key, scope)

        # 2. Resolve target context for live rebind
        method = getattr(slots_instance, slot_name, None)
        meta = getattr(method, "_shortcut_meta", {}) if method else {}
        default_context = meta.get("context", QtCore.Qt.WindowShortcut)

        # Empty/None scope is treated identically: fall through to the
        # existing override (if any) or the decorator default. This keeps
        # the read and write paths aligned — neither persists nor honors
        # a "" scope. Stored overrides are also validated against the
        # known scope set so legacy bad data can't sneak through.
        if scope and scope in SCOPE_NAME_TO_CONTEXT:
            target_context = ShortcutManager.scope_name_to_context(scope)
        elif hasattr(ui, "settings"):
            existing_scope = ui.settings.value(scope_key)
            target_context = (
                ShortcutManager.scope_name_to_context(existing_scope)
                if existing_scope in SCOPE_NAME_TO_CONTEXT
                else default_context
            )
        else:
            target_context = default_context

        # 3. Live re-bind — recreate rather than mutate in place.
        #
        # A scope change can require a *different owner widget* than the live
        # shortcut has: switching to application scope must re-own the shortcut
        # by an always-visible host window (a hidden owner disables it even at
        # ApplicationShortcut scope), and switching back to window scope must
        # re-own it by this UI. QShortcut.setContext alone can't do that, so
        # tear the old one down and rebuild it with the correct owner for the
        # target context. Recreation is cheap (one QShortcut) and keeps the
        # creation logic in a single place.
        existing_shortcuts = getattr(slots_instance, "_connected_shortcuts", {})
        old = existing_shortcuts.pop(slot_name, None)
        if old is not None:
            self.dispose_shortcut(old)

        if sequence and method:
            self._create_switchboard_shortcut(
                ui,
                slots_instance,
                method,
                slot_name,
                sequence,
                target_context,
                meta.get("robust", False),
            )
            self._sb.logger.info(
                f"[set_user_shortcut] Rebound {slot_name} to {sequence} "
                f"({ShortcutManager.context_to_scope_name(target_context)})"
            )

    def dispose_shortcuts(self) -> int:
        disposed = sum(
            self.dispose_slots_shortcuts(slots_instance)
            for slots_instance in self._sb.slot_instances.values()
        )

        for shortcut in list(self.command_shortcuts.values()):
            self.dispose_shortcut(shortcut)
            disposed += 1
        self.command_shortcuts.clear()

        return disposed

    def dispose_slots_shortcuts(self, slots_instance: object) -> int:
        """Dispose the shortcuts bound to *slots_instance*'s slots; returns how many."""
        bound = getattr(slots_instance, "_connected_shortcuts", None)
        if not bound:
            return 0
        for shortcut in list(bound.values()):
            self.dispose_shortcut(shortcut)
        disposed = len(bound)
        bound.clear()
        return disposed

    @staticmethod
    def dispose_shortcut(shortcut) -> None:
        """Tear down a QShortcut/GlobalShortcut created by this class.

        Disable first so the outgoing shortcut is inert immediately — its
        replacement is created right after, and a still-live old shortcut on
        the same sequence could otherwise fire (or fire ambiguously) in the
        window before ``deleteLater`` is processed. GlobalShortcut also needs
        its static self-reference dropped, which ``dispose`` handles.
        """
        try:
            if isinstance(shortcut, GlobalShortcut):
                shortcut.dispose()
            else:
                shortcut.setEnabled(False)
                shortcut.deleteLater()
        except RuntimeError:
            pass  # underlying C++ object already gone

    # ─────────────────────────────────────────────────────────────────
    # Programmatic, UI-less commands
    #
    # A *command* is a shortcut-bindable action with no owning UI, widget, or
    # slots class — e.g. the Switchboard's own navigation verbs
    # (``show_prev_ui``, ``repeat_last``). Registered in code via
    # :meth:`register_command`, they surface in the shortcut editor exactly
    # like slot shortcuts (the editor lists them under a "Commands"
    # pseudo-UI with a color-coded "no UI" tag) and persist their overrides
    # under the Switchboard's own settings, namespaced ``shortcuts.Commands.*``
    # — the same key shape a UI uses, just rooted at ``self._sb.settings``
    # instead of a per-UI branch. This is the registry path that lets a
    # command appear in the editor even when it ships *unbound* (the
    # ``@Shortcut`` decorator path required a non-empty default sequence).
    # ─────────────────────────────────────────────────────────────────

    #: Settings namespace / pseudo-class name for commands. Shared by the
    #: entry builder, the binder, and ``set_command_shortcut`` so the read
    #: and write keys can't drift.
    _COMMAND_NS = "Commands"

    #: How a protected binding answers a change that would break it: ``refuse``
    #: leaves it unchanged and says why; ``warn`` says why and lets the person
    #: go ahead (the editor asks; an API caller passes ``force=True``).
    PROTECT_MODES = ("refuse", "warn")

    def command_settings(self):
        """The store holding command overrides (``shortcuts.Commands.*``)."""
        return self._sb.settings.branch("commands")

    def command_key(self, name: str) -> str:
        """The settings key for command *name* (mirrors the slot key shape,
        host-namespaced via :meth:`shortcut_ns`)."""
        return f"{self.shortcut_ns()}{self._COMMAND_NS}.{name}"

    def register_command(
        self,
        name: str,
        callback: Optional[Callable] = None,
        *,
        label: Optional[str] = None,
        sequence: str = "",
        scope: str = "application",
        doc: str = "",
        hidden: bool = False,
        editable: bool = True,
        bind: bool = True,
        on_rebind: Optional[Callable[[str, str], None]] = None,
        value_getter: Optional[Callable[[], str]] = None,
        protect: Optional[str] = None,
        guard: Optional[Callable[[str], Optional[str]]] = None,
        choices: Optional[Sequence[Tuple[str, str]]] = None,
        trigger: Optional[str] = None,
    ) -> str:
        if protect is not None and protect not in self.PROTECT_MODES:
            raise ValueError(
                f"protect={protect!r}: expected one of {self.PROTECT_MODES} or None"
            )
        spec = {
            "name": name,
            "callback": callback,
            "label": label or name.replace("_", " ").title(),
            "sequence": sequence,
            "scope": scope,
            "doc": doc or ((callback.__doc__ if callback else "") or ""),
            "hidden": hidden,
            "editable": editable,
            "protect": protect,
            "guard": guard,
            # A value picked from a list (``(value, label)`` pairs) behind a fixed
            # trigger, rather than a captured key: e.g. the menu a chord opens.
            "choices": [tuple(c) for c in choices] if choices else None,
            "trigger": trigger,
            # Externally-owned / display-only binding support (see the docstring):
            # ``bind=False`` skips the register-created QShortcut; ``value_getter``
            # supplies the live current value; ``on_rebind`` receives editor edits.
            "bind": bind,
            "on_rebind": on_rebind,
            "value_getter": value_getter,
        }
        spec["_carrier"] = self._make_command_carrier(spec)
        self.commands[name] = spec
        self.bind_command(name)
        return name

    def unregister_command(self, name: str) -> None:
        self.commands.pop(name, None)
        shortcut = self.command_shortcuts.pop(name, None)
        if shortcut is not None:
            self.dispose_shortcut(shortcut)

    def _make_command_carrier(self, spec: dict) -> Callable:
        """Wrap a command spec as a callable carrying ``_shortcut_meta``.

        Lets :meth:`get_command_registry` reuse :meth:`_build_shortcut_entries`
        verbatim — that builder reads default sequence / scope / name / doc off
        ``_shortcut_meta``, exactly what a ``@Shortcut``-decorated method exposes.
        """

        def carrier(*args, **kwargs):
            cb = spec["callback"]
            return cb(*args, **kwargs) if cb else None

        carrier._shortcut_meta = {
            "sequence": spec["sequence"],
            "context": ShortcutManager.scope_name_to_context(spec["scope"]),
            "name": spec["label"],
            "doc": spec["doc"],
            "hidden": spec.get("hidden", False),
            "editable": spec.get("editable", True),
        }
        carrier.__doc__ = spec["doc"]
        return carrier

    def get_command_registry(self) -> List[Dict[str, Any]]:
        commands = self.commands
        if not commands:
            return []
        entries = self._build_shortcut_entries(
            self._COMMAND_NS,
            set(commands),
            lambda n: commands.get(n, {}).get("_carrier"),
            self.command_settings(),
        )
        for entry in entries:
            entry["command"] = True
            spec = commands.get(entry["method"], {})
            entry["protect"] = spec.get("protect")
            if spec.get("choices"):
                entry["choices"] = list(spec["choices"])
                entry["trigger"] = spec.get("trigger") or ""
            # An externally-owned binding (bind=False) reads its live current
            # value from the owner, not command settings (never written for it),
            # so the editor shows + colors the real state (e.g. the marking
            # menu's current activation key).
            getter = commands.get(entry["method"], {}).get("value_getter")
            if getter is not None:
                try:
                    entry["current"] = getter() or ""
                except Exception:  # a flaky getter must not break the whole list
                    self._sb.logger.debug(
                        f"[command] value_getter for {entry['method']!r} raised",
                        exc_info=True,
                    )
        return entries

    def command_change_blocker(
        self, name: str, value: str
    ) -> Optional[Tuple[str, str]]:
        """Why setting command *name* to *value* would break a protection.

        Returns ``(mode, reason)`` -- *mode* one of :attr:`PROTECT_MODES` -- or
        ``None`` when the change is free. A protected command refuses an empty
        value (it must keep working); its ``guard`` vets any other value. A
        guard alone (no ``protect``) refuses.

        A protected binding's key taken by ANOTHER binding is the editor's
        conflict check (it sees every binding); this answers for the binding
        being changed.
        """
        spec = self.commands.get(name)
        if spec is None:
            return None
        mode = spec.get("protect") or "refuse"
        if spec.get("protect") and not value:
            return (
                mode,
                f"{spec['label']} must keep a value: without it, it stops working.",
            )
        guard = spec.get("guard")
        if guard is not None:
            reason = guard(value)
            if reason:
                return mode, reason
        return None

    def set_command_shortcut(
        self,
        name: str,
        sequence: str,
        scope: Optional[str] = None,
        force: bool = False,
    ) -> bool:
        if name not in self.commands:
            return False
        if not force and self.command_change_blocker(name, sequence) is not None:
            return False
        spec = self.commands[name]
        on_rebind = spec.get("on_rebind")
        if on_rebind is not None:
            on_rebind(sequence, scope or spec.get("scope", "application"))
            return True
        store = self.command_settings()
        key = self.command_key(name)
        store.setValue(key, sequence)
        if scope:
            store.setValue(f"{key}.scope", scope)
        self.bind_command(name)
        return True

    def _set_command_flag(self, name: str, flag: str, value: bool) -> None:
        """Persist + live-apply a command's ``hidden``/``editable`` flag override.

        Writes the ``.{flag}`` settings twin read back by
        :meth:`_build_shortcut_entries` (the same path slot/command entries use
        for sequence/scope) and updates the in-memory spec + carrier meta so an
        entry built from the live command reflects the change immediately. A
        no-op for an unknown command. Shared by the two public mutators.
        """
        spec = self.commands.get(name)
        if spec is None:
            return
        value = bool(value)
        spec[flag] = value
        spec["_carrier"]._shortcut_meta[flag] = value
        self.command_settings().setValue(f"{self.command_key(name)}.{flag}", value)

    def set_binding_hidden(self, name: str, hidden: bool = True) -> None:
        self._set_command_flag(name, "hidden", hidden)

    def set_binding_editable(self, name: str, editable: bool = True) -> None:
        self._set_command_flag(name, "editable", editable)

    def _resolve_command_binding(self, name: str):
        """Return the effective ``(sequence, scope_name)`` for command *name*.

        Override (present, incl. empty = explicit clear) wins over the spec
        default; a garbage/legacy scope override falls back to the default.
        """
        spec = self.commands[name]
        store = self.command_settings()
        key = self.command_key(name)
        seq = store.value(key)
        if seq is None:
            seq = spec["sequence"]
        scope = store.value(f"{key}.scope")
        if scope not in SCOPE_NAME_TO_CONTEXT:
            scope = spec["scope"]
        return seq, scope

    def command_host(self) -> Optional[QtWidgets.QWidget]:
        """A live starting widget to own command shortcuts, or None.

        Resolution defers to :func:`resolve_application_host` (called by
        :meth:`bind_command`) for the final DCC-host upgrade; this just needs a
        good *starting* widget.

        A persistent, visible Switchboard UI is preferred over
        ``app.activeWindow()`` — and that ordering is the fix for a real bug:
        commands are (re)bound the moment the user assigns a key in the shortcut
        editor, at which point the active window *is* that editor, an ephemeral
        tool window. Qt disables an application-scoped shortcut whose owner
        window is hidden, so owning the command by the editor made it silently
        inert as soon as the editor closed (it "never worked"). The shortcut
        editor is not a registered Switchboard UI, so preferring ``loaded_ui``
        skips it for the host's real, lasting windows.

        The marking menu's transient surfaces (``startmenu``/``submenu``) are
        skipped: they're visible only mid-gesture and vanish on release, so
        owning a command by one would make it inert again — the same skip
        :meth:`show_prev_ui` applies when reopening a window.

        When no Switchboard UI is visible it falls back to an always-visible
        *application* host via :func:`resolve_application_host` (the DCC main
        window, else any visible non-transient top-level) — **not**
        ``app.activeWindow()``. That was a real persistence bug: at next-session
        startup ``on_ui_loaded`` fires while the just-loaded UI is still hidden
        and nothing is the active window, so the old fallback returned ``None``,
        ``_bind_command`` bailed, and the persisted command silently never bound
        (it "didn't persist"). The DCC host is up at that point, so binding to it
        succeeds. Returns ``None`` only when nothing is on screen at all —
        binding is retried on the next ``on_ui_loaded`` / current-UI change.
        """
        for ui in self._sb.loaded_ui.values():
            try:
                if ui.has_tags(self._sb.STACKED_TAGS):
                    continue
                if ui.isVisible():
                    return ui
            except RuntimeError:
                continue
        # An always-visible application host (DCC window / visible top-level).
        host = ShortcutManager.resolve_application_host(None)
        if host is None:
            return None
        try:
            if hasattr(host, "has_tags") and host.has_tags(self._sb.STACKED_TAGS):
                return None  # never own a command by a transient surface
        except RuntimeError:
            return None
        return host

    def bind_command(self, name: str) -> None:
        """(Re)create the live shortcut for command *name* from its current
        sequence/scope. Disposes any prior shortcut first; a no-op when the
        command is unbound or no host window exists yet."""
        spec = self.commands.get(name)
        if spec is None:
            return
        if not spec.get("bind", True):
            return  # externally-owned / display-only: the register creates no shortcut

        old = self.command_shortcuts.pop(name, None)
        if old is not None:
            self.dispose_shortcut(old)

        sequence, scope = self._resolve_command_binding(name)
        if not sequence:
            return  # unbound

        host = self.command_host()
        if host is None:
            return  # defer until a window exists (on_ui_loaded)

        shortcut = self.make_host_shortcut(
            sequence,
            host,
            self._adapt_shortcut_callback(spec["callback"]),
            ShortcutManager.scope_name_to_context(scope),
        )
        self.command_shortcuts[name] = shortcut
        self._sb.logger.debug(
            f"[command] Bound '{sequence}' ({scope}) -> command '{name}'"
        )

    @staticmethod
    def make_host_shortcut(
        sequence: str,
        host: QtWidgets.QWidget,
        on_press: Callable,
        context: QtCore.Qt.ShortcutContext = QtCore.Qt.ApplicationShortcut,
    ) -> QtWidgets.QShortcut:
        """Create a host-owned plain ``QShortcut`` wired to *on_press*.

        Shared by the command binder and the cold-start deferred-slot binder.
        Both are *fire-on-press* actions that never use key release, so this
        deliberately uses a plain ``QShortcut`` (``activated``) rather than
        :class:`GlobalShortcut`.

        Why this matters — a real bug, found live in Maya: ``GlobalShortcut``
        gates ``pressed`` on an internal ``_is_down`` latch that only its
        application-level event filter clears, on seeing the matching
        ``KeyRelease``. In a DCC host that release is routinely *missed* — the
        native viewport has focus, or focus shifts while the action runs — and
        the stuck latch used to swallow every subsequent press: the command
        fired once, then went dead for the session (reported as "the global
        commands don't persist / stop working"). ``GlobalShortcut._on_press``
        now self-heals that latch, so the *deadness* is gone — but a
        fire-on-press action still has no use for the machinery: it would pay
        for an app-wide event filter and receive a synthetic ``released`` it
        must ignore. A plain ``QShortcut.activated`` fires on every press with
        no latch at all, and is exactly what :meth:`register_slots_shortcuts`
        uses for ordinary (non-robust) slot shortcuts — so commands and
        cold-start slot standins behave identically to the slot shortcuts that
        already persist reliably.

        Application scope must be owned by an always-visible window (a
        ``QShortcut`` whose owner is hidden is inert even at
        ``ApplicationShortcut`` scope — see :func:`resolve_application_host`);
        window/widget scopes keep the given *host* as the owner.
        """
        parent = (
            ShortcutManager.resolve_application_host(host)
            if context == QtCore.Qt.ApplicationShortcut
            else host
        )
        shortcut = QtWidgets.QShortcut(QtGui.QKeySequence(sequence), parent)
        shortcut.setContext(context)
        # Match the prior GlobalShortcut behavior: one fire per physical press,
        # never auto-repeat while the chord is held (a held "repeat last" would
        # otherwise machine-gun the action).
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(on_press)
        return shortcut

    def bind_pending_commands(self, *args) -> None:
        """Bind every command whose live shortcut is missing OR stale.

        Wired to ``on_ui_loaded``. Two jobs:

        * **Pending** — a command registered before any host window existed has
          no live shortcut yet; bind it now that one does.
        * **Stale (self-heal)** — a command is *eagerly* bound during
          :meth:`register_command`, which runs in ``Switchboard.__init__``. If
          the host assigns ``context_tags`` only *after* construction (the
          ``MarkingMenu(switchboard=…)`` reuse path) — or the resolved value
          otherwise changes — that eager bind resolved its sequence under the
          wrong, un-suffixed settings namespace and latched a stale key (e.g.
          the legacy ``shortcuts.Commands.repeat_last_command`` default instead
          of the host-namespaced ``shortcuts_maya.…`` value the user actually
          set). The old pass bound only *missing* commands, so that stale
          binding was never corrected and the user's real key silently never
          bound — the proven "repeat-last doesn't persist across sessions"
          report (a dead ``Ctrl+Shift+R`` was bound, never the assigned ``M``).
          Rebinding whenever the live key no longer matches the
          currently-resolved sequence lets the binding self-correct on the first
          UI load, independent of how the drift arose (late tags, settings
          edit, in-process module reload).

        Both the key *and* the scope are compared: a binding can drift in scope
        alone (e.g. the legacy namespace had it window-scoped, the host
        namespace application-scoped), and a stale ``WindowShortcut`` owned by an
        always-visible host is inert exactly when an app-scoped binding should
        fire — so a key-only check would silently leave it mis-scoped.
        """
        for name in list(self.commands):
            if not self.commands[name].get("bind", True):
                continue  # externally-owned / display-only: nothing to (re)bind
            live = self.command_shortcuts.get(name)
            if live is None:
                self.bind_command(name)  # pending: never bound yet
                continue
            sequence, scope = self._resolve_command_binding(name)
            try:
                in_sync = live.key().toString() == (sequence or "") and (
                    live.context() == ShortcutManager.scope_name_to_context(scope)
                )
            except RuntimeError:
                in_sync = False  # underlying C++ shortcut gone -> rebind
            if not in_sync:
                self.bind_command(name)  # stale: persisted binding drifted

    # ─────────────────────────────────────────────────────────────────
    # Cold-start application-scoped slot shortcuts
    #
    # An application-scoped shortcut assigned to a *slot* (via the editor) is
    # normally created by :meth:`register_slots_shortcuts` when its UI is built.
    # But tool UIs are lazy, so on a fresh session — before the tool is ever
    # opened — the binding has no live shortcut and the shortcut is dead even
    # though the editor still lists it as assigned. These standins close that
    # gap: at the first ``on_ui_loaded`` we read the persisted *application*-
    # scoped overrides straight from settings (no UI build), and own a
    # host-window ``QShortcut`` per binding that builds-then-invokes the
    # slot on press. The standin is disposed the instant its UI is actually
    # built (see :meth:`register_slots_shortcuts`), handing the key to the real
    # UI-context shortcut. Window-scoped shortcuts need no standin — they only
    # fire while their window is focused, which already requires it to be open.
    # ─────────────────────────────────────────────────────────────────

    def ui_names_with_shortcut_overrides(self) -> set:
        """UI names that have any persisted shortcut override for THIS host.

        Reads the host-namespaced prefix (see :meth:`shortcut_ns`) so a Maya
        session's deferred-bind scan ignores Blender's overrides. One settings
        scan, so the (per-UI, XML-parsing) :meth:`get_static_shortcut_registry`
        is only paid for UIs the user has actually customized — not every
        registered UI. The ``commands`` branch is skipped: it's the command
        store, not a UI.
        """
        prefix = self.shortcut_ns()
        suffix = self.host_suffix()
        names = set()
        for key in self._sb.settings.keys():
            head, sep, tail = key.partition("/")
            if sep and head != "commands" and tail.startswith(prefix):
                # ``head`` is the per-panel settings BRANCH, host-namespaced via
                # ``_host_namespaced_branch`` (``mirror`` -> ``mirror_maya``).
                # Invert it so the real UI name reaches ``get_static_shortcut_registry``
                # / ``loaded_ui.peek`` — else the branch name resolves no slot
                # class and the app-scoped standin never binds. Dedupes cleanly
                # with any migrated-user plain twin (``mirror`` and ``mirror_maya``
                # both collapse to ``mirror``).
                if suffix and head.endswith(suffix):
                    head = head[: -len(suffix)]
                names.add(head)
        return names

    def bind_deferred_slot_shortcuts(self, *args) -> None:
        """Eagerly bind application-scoped slot shortcuts for UIs not yet built.

        Wired to ``on_ui_loaded``; runs the scan once, the first time a visible
        host window is available (so the standins have a valid owner). Skips
        already-built UIs — their real shortcuts own the keys — and is a no-op
        when nothing is customized.
        """
        if self.deferred_slots_scanned:
            return
        host = self.command_host()
        if host is None:
            return  # no visible owner yet; retry on the next on_ui_loaded

        for ui_name in self.ui_names_with_shortcut_overrides():
            if self._sb.loaded_ui.peek(ui_name) is not None:
                continue  # built -> register_slots_shortcuts owns its shortcuts
            try:
                registry = self._sb.get_static_shortcut_registry(ui_name)
            except Exception:
                self._sb.logger.debug(
                    f"[deferred-slot] static registry failed for {ui_name!r}",
                    exc_info=True,
                )
                continue
            for entry in registry:
                if entry.get("current_scope") != "application":
                    continue
                sequence = entry.get("current") or ""
                if sequence:
                    self._create_deferred_slot_shortcut(
                        ui_name, entry["method"], sequence, host
                    )
        self.deferred_slots_scanned = True

    def _create_deferred_slot_shortcut(
        self, ui_name: str, method: str, sequence: str, host
    ) -> None:
        """Own a host-window standin shortcut that builds-then-invokes a slot."""
        key = (ui_name, method)
        if key in self.deferred_slot_shortcuts:
            return
        self.deferred_slot_shortcuts[key] = self.make_host_shortcut(
            sequence, host, self.make_deferred_slot_callback(ui_name, method)
        )
        self._sb.logger.debug(
            f"[deferred-slot] Bound '{sequence}' -> {ui_name}.{method} (until built)"
        )

    def make_deferred_slot_callback(self, ui_name: str, method: str) -> Callable:
        """Build the UI (if needed), resolve the slot, and invoke it.

        Building the UI runs :meth:`register_slots_shortcuts`, which disposes
        this standin and creates the real host-owned shortcut for subsequent
        presses. The slot runs without the window being shown — an app-wide
        shortcut fires the action, it doesn't pop the tool open.
        """

        def fire():
            ui = self._sb.get_ui(ui_name)
            if ui is None:
                return
            instance = self._sb.get_slots_instance(ui)
            slot = getattr(instance, method, None) if instance else None
            if slot is not None and self.excluded_slot(ui, method):
                return  # built, and the host cannot serve it
            if slot is None:
                self._sb.logger.debug(
                    f"[deferred-slot] {ui_name}.{method} not found after build"
                )
                return
            self._adapt_shortcut_callback(slot)()

        return fire

    def dispose_deferred_slot_shortcuts(self, ui_name: str) -> None:
        """Tear down every standin for *ui_name* — its real shortcuts now own
        the keys (a leftover standin would make Qt's activation ambiguous)."""
        store = self.deferred_slot_shortcuts
        if not store:
            return
        for key in [k for k in store if k[0] == ui_name]:
            self.dispose_shortcut(store.pop(key))
