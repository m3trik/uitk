# !/usr/bin/python
# coding=utf-8
"""Which chord opens which menu: the binding table, the activation key, routes.

The persisted, host-namespaced chord -> menu table (the shipped defaults on
the key the user chose, forward-merged with what is stored on every
construction), the activation key elected from it and the ``GlobalShortcut``
that listens for it, the five chords (the key alone, and with a mouse
gesture) and the menu each opens, and their rows in the unified shortcut
editor: the key protected, each chord a pick of the start menus.

One part of :class:`~uitk.widgets.marking_menu._marking_menu.MarkingMenu`,
which inherits it; it holds no state of its own beyond the class-level
defaults it declares, and is never instantiated alone.
"""

from typing import Dict, Optional

from qtpy import QtCore

from uitk.managers.settings_manager import SettingsManager
from uitk.managers.shortcut_manager import GlobalShortcut, ShortcutManager
from ._resolver import MenuResolver


class _BindingsMixin:
    """Which chord opens which menu: the binding table, the activation key, routes."""

    _shortcut_instance: Optional["GlobalShortcut"] = None

    # The chords whose target menu the shortcut editor edits, each a row there:
    # the activation key alone, then with each mouse gesture. A row's value is
    # the menu it opens (picked from the start menus), its trigger the chord.
    _ROUTE_GESTURES = (
        ("default", ()),
        ("left", ("LeftButton",)),
        ("middle", ("MiddleButton",)),
        ("right", ("RightButton",)),
        ("left_right", ("LeftButton", "RightButton")),
    )
    #: How the editor guards what keeps the menu reachable (``__init__``'s
    #: ``protect``); class defaults serve a fixture built without ``__init__``.
    _protect: Optional[str] = "refuse"
    #: ``{start menu: reason}``: menus some chord must always open.
    _keep_reachable: Dict[str, str] = {}
    _BUTTON_LABELS = {
        "LeftButton": "Left",
        "MiddleButton": "Middle",
        "RightButton": "Right",
    }

    @classmethod
    def _reconcile_bindings(
        cls, defaults: dict, stored: Optional[dict]
    ) -> Optional[dict]:
        """Decide what binding dict (if any) to persist at construction.

        Returns the dict to write to persistent storage, or ``None`` when no
        write is needed:

        * ``stored is None`` (first run) → seed with ``defaults``.
        * ``stored`` present → ``{**defaults, **stored}`` so newly-shipped default
          keys are added while the user's customizations of existing keys win on
          overlap. Returns ``None`` when that merge equals the stored dict
          (already current — avoid a redundant write + ``changed`` signal).

        Without the forward-merge a user who ran an older version keeps a frozen
        binding set and never receives new defaults — the symptom that a newly
        added chord (e.g. ``F12+L+R``) silently falls through to a sibling menu
        because its binding was never present in the resolver's lookup.

        **Bindings for a different activation key are evicted first**, because a menu has exactly
        one activation key and the resolver elects it by taking the first ``Key_*`` it meets while
        walking this dict. Merging without eviction let several accumulate (measured in the wild:
        one store held ``F11``, ``Z``, ``F12`` *and* ``F10``), and then whichever landed first —
        pure insertion-order accident from some earlier session — silently became the live key.
        That also made ``key_show`` powerless to correct it: once the requested key already
        existed in the store with matching values, the merge equaled the stored dict, so nothing
        was rewritten and the stale leader kept winning every launch. The caller's ``key_show`` /
        ``bindings`` is therefore authoritative for *which key activates*; the store keeps the
        user's chord→menu customizations on that key.

        A ``None`` or non-dict ``stored`` (unset, or corrupt/legacy QSettings) is
        treated as first run and re-seeded with ``defaults`` — never spread into
        a dict literal, which would raise at construction.
        """
        if not defaults:
            return None
        if not isinstance(stored, dict):
            return dict(defaults)

        def elect(bindings):
            """The activation key the resolver would pick from ``bindings``.

            Deferring to the resolver rather than re-implementing "first ``Key_*`` wins" keeps
            this in step with ``_build_bindings``, which elects the live key the same way — and
            it auto-prefixes bare forms (``"F12|LeftButton"`` → ``Key_F12``), which a local
            prefix scan reports as None and therefore fails to evict.
            """
            return MenuResolver.parse_binding_keys(bindings)[1]

        wanted = elect(defaults)
        kept = stored
        if wanted:
            kept = {
                chord: target
                for chord, target in stored.items()
                if elect({chord: target}) in (wanted, None)
            }
        merged = {**defaults, **kept}
        # Compare against what is actually on disk, not the filtered copy — an eviction is
        # itself a reason to write, even when the surviving entries match the defaults.
        return merged if merged != stored else None

    @staticmethod
    def _reachable_menus(value) -> Dict[str, str]:
        """``keep_reachable`` as ``{menu: reason}``: a dict as given, names alone
        with no reason, nothing for ``None``."""
        if not value:
            return {}
        if isinstance(value, dict):
            return {str(menu): str(reason or "") for menu, reason in value.items()}
        if isinstance(value, str):
            return {value: ""}
        return {str(menu): "" for menu in value}

    @staticmethod
    def _rekeyed(bindings: dict, old_part: Optional[str], new_part: str) -> dict:
        """*bindings* with every chord's ``old_part`` key swapped for ``new_part``."""
        rebound = {}
        for chord_key, menu in bindings.items():
            parts = [new_part if p == old_part else p for p in str(chord_key).split("|")]
            rebound["|".join(parts)] = menu
        return rebound

    def _shipped_key_part(self) -> Optional[str]:
        """The activation key (``"Key_F12"``) the shipped bindings name."""
        return MenuResolver.parse_binding_keys(self.default_bindings)[1]

    def _seed_bindings(self) -> None:
        """Persist the starting chord table: the shipped one, on the key the user chose.

        The bindings given at construction are the SHIPPED table, so
        :attr:`default_bindings` and every reset in the shortcut editor return to
        it. The user's recorded key (:meth:`stored_activation_key`, written only
        by a rebind) replaces the shipped key in it first, so their choice
        outranks the default at every launch; then :meth:`_reconcile_bindings`
        merges it with the stored table. A no-op without bindings.
        """
        if not self._initial_bindings:
            return
        initial = dict(self._initial_bindings)
        shipped = self._shipped_key_part()
        chosen = self.stored_activation_key(getattr(self.sb, "context_tags", None))
        if chosen and shipped and chosen != shipped:
            initial = self._rekeyed(initial, shipped, chosen)
        self._initial_bindings = initial
        to_persist = self._reconcile_bindings(initial, self._bindings_store.get(None))
        if to_persist is not None:
            self._bindings_store.set(to_persist)

    @staticmethod
    def _binding_store_key(context_tags) -> str:
        """QSettings key for persisted bindings, namespaced by host context.

        The QSettings backend is shared across processes by ``(org, app)``, so a
        Maya and a Blender session would otherwise read/write the SAME
        ``marking_menu_bindings`` key — and their chords collide: ``F12+L+R`` maps
        to ``maya#startmenu`` in one host and ``blender#startmenu`` in the other,
        so whichever persisted last hijacks the key and the other host's chord
        resolves to a UI it doesn't even have. Namespacing by ``context_tags``
        (``..._maya`` / ``..._blender``) keeps each DCC's binding set independent;
        an empty/absent context (standalone) keeps the legacy un-suffixed key.

        The host suffix is computed by the shared
        :meth:`ShortcutManager.host_namespace_suffix`, the same one the
        shortcut/command store uses — so the two binding systems can never
        disagree on a host's identity.
        """
        return "marking_menu_bindings" + ShortcutManager.host_namespace_suffix(
            context_tags
        )

    @staticmethod
    def _user_key_store_key(context_tags) -> str:
        """QSettings key for the activation key the USER chose, host-namespaced
        like :meth:`_binding_store_key` (and by the same shared suffix helper,
        so the two stores can't disagree on a host's identity)."""
        return (
            "marking_menu_user_activation_key"
            + ShortcutManager.host_namespace_suffix(context_tags)
        )

    @property
    def _user_key_store(self):
        """The persisted user-chosen-activation-key ``SettingItem`` for this
        menu's host context. Written only by :meth:`set_activation_key` — see
        :meth:`stored_activation_key` for why that exclusivity is load-bearing."""
        key = self._user_key_store_key(getattr(self.sb, "context_tags", None))
        return getattr(self.sb.configurable, key)

    @classmethod
    def stored_activation_key(cls, context_tags=None) -> Optional[str]:
        """The activation key the USER chose for a host context (``"Key_F11"``), or ``None``.

        Written **only** by :meth:`set_activation_key` — i.e. by an actual rebind route
        (the shortcut editor, a host Preferences panel, or an adopted DCC-side keymap
        edit) — never by construction seeding the chord store. Presence is therefore
        provenance: ``None`` means the user never expressed a choice, so the caller's
        shipped default should apply — including a NEWLY shipped default, which must
        reach exactly the installs whose user never rebound. The menu applies it over
        the shipped table it is built with (:meth:`_seed_bindings`), so the user's
        choice outranks a startup script re-asserting its default at every launch.

        Readable **before** a menu exists: a host asks at launch, before construction,
        which key its menu will end up on. Reads the same host-namespaced store the live menu writes
        (:meth:`_user_key_store`) on the shared ``(org, app)`` backend. ``None`` when
        nothing is stored, the store is unreadable, or the value is not a plausible
        ``Key_*`` name (the write path only ever stores normalized, validated names).
        """
        try:
            configurable = SettingsManager(namespace="switchboard").branch(
                "configurable"
            )
            stored = getattr(configurable, cls._user_key_store_key(context_tags)).get(
                None
            )
        except (
            Exception
        ):  # unreadable/corrupt store — the caller falls back to its default
            return None
        # The write path stores only validated Qt key names, so anything else is
        # tampering/corruption. Declining it here matters: a host launches on this
        # value, and _build_bindings leaves the menu un-triggerable on a name
        # QtCore.Qt doesn't have — better the shipped default than a dead menu.
        if (
            not isinstance(stored, str)
            or not stored.startswith("Key_")
            or not hasattr(QtCore.Qt, stored)
        ):
            return None
        return stored

    @property
    def _bindings_store(self):
        """The persisted-bindings ``SettingItem`` for this menu's host context.

        See :meth:`_binding_store_key` for why the key is host-namespaced. The
        pre-namespace key is intentionally left orphaned — re-seeding each host
        from its own current defaults is the correct recovery from the prior
        shared-key collision (so a Blender session no longer inherits Maya's
        ``F12+L+R`` target, or vice versa).
        """
        key = self._binding_store_key(getattr(self.sb, "context_tags", None))
        return getattr(self.sb.configurable, key)

    @property
    def default_bindings(self) -> dict:
        """The original bindings passed at construction time."""
        return dict(self._default_bindings or {})

    @property
    def bindings(self) -> dict:
        """Get bindings from persistent storage."""
        return self._bindings_store.get({})

    @bindings.setter
    def bindings(self, value: dict):
        """Set bindings (auto-persists and triggers rebuild via callback)."""
        self._bindings_store.set(value)

    def on_bindings_changed(self, callback) -> None:
        """Subscribe to binding changes on this menu's persistent store.

        Public hook for a binding editor: it must listen on — and write to — the
        SAME host-namespaced store the menu reads (see :meth:`_binding_store_key`),
        or it desyncs from the live menu. Routing through ``bindings`` / this hook
        keeps that storage key an internal detail rather than something every
        editor reimplements.
        """
        self._bindings_store.changed.connect(callback)

    def _build_bindings(self, _value=None):
        """Parse and organize the input bindings into a unified lookup dict.

        Args:
            _value: Ignored. Accepts callback arg from on_change.
        """
        if not isinstance(self.bindings, dict):
            self.logger.warning("Bindings not configured correctly or invalid.")
            self._bindings = {}
            self._activation_key = None
            self._activation_key_str = None
            return

        normalized, activation_key_str = MenuResolver.parse_binding_keys(self.bindings)
        self._bindings = normalized
        self._activation_key_str = activation_key_str

        if activation_key_str and hasattr(QtCore.Qt, activation_key_str):
            self._activation_key = self._to_int(getattr(QtCore.Qt, activation_key_str))
        else:
            self._activation_key = None

        self.logger.debug(
            f"Activation key: {self._activation_key_str} ({self._activation_key})"
        )
        self.logger.debug(f"All bindings: {self._bindings}")

        if self._activation_key is None:
            if not self._bindings and self._initial_bindings:
                self.logger.warning("No bindings found. reverting to default bindings.")
                self.bindings = self._initial_bindings
                return

            self.logger.warning(
                "No activation key found in bindings. Include Key_* in at least one binding."
            )

        # Keep the unified shortcut-editor register in step with the live bindings
        # (activation key + chord→menu targets). Cheap and bind=False, so no
        # QShortcut churn; guarded for a switchboard predating the API.
        self._register_shortcut_editor_bindings()

    def _dispose_activation_shortcut(self) -> None:
        """Dispose the live activation ``GlobalShortcut`` (if any) and clear it.
        Shared by re-install (:meth:`_install_activation_shortcut`) and
        :meth:`retire`."""
        if self._shortcut_instance is None:
            return
        try:
            self._shortcut_instance.dispose()
        except Exception:
            self.logger.debug(
                "disposing prior activation shortcut failed", exc_info=True
            )
        self._shortcut_instance = None

    def _install_activation_shortcut(self) -> None:
        """(Re)create the application-scoped GlobalShortcut that shows the menu on
        the current activation key.

        Disposes any prior instance first, so changing the activation key never
        leaves the old key live. Shared by construction and
        :meth:`set_activation_key`; a no-op without a host parent — or on a
        retired instance (a stale editor callback must not re-arm activation
        on an instance a newer MarkingMenu has replaced).
        """
        if self._retired:
            return
        parent = getattr(self, "_activation_parent", None)
        if parent is None:
            return
        # Re-derive the live key from the freshly-parsed activation key so a
        # set_activation_key change actually MOVES the shortcut — reading a
        # cached self.key_show would re-bind the old key (the shortcut would stay
        # on F12 after the user picked F11). Fall back to F12 when the bindings
        # carry no valid activation key.
        if not self._activation_key:
            self.logger.warning("No valid activation key found; defaulting to F12.")
        self.key_show = self._activation_key or QtCore.Qt.Key_F12
        self._dispose_activation_shortcut()
        self._shortcut_instance = GlobalShortcut(
            self.key_show, parent, context=QtCore.Qt.ApplicationShortcut
        )
        self._shortcut_instance.pressed.connect(self._on_activation_press)
        self._shortcut_instance.released.connect(self._on_activation_release)

    def set_activation_key(self, new_key: str) -> None:
        """Rebind the marking menu's activation key across every chord, then let the
        host move its own half of the binding (``MarkingMenuHost.bind_activation_key``)
        -- also when the key is unchanged or invalid: a redundant call re-syncs a host
        half that drifted. See :meth:`_rebind_activation_key`."""
        self._rebind_activation_key(new_key)
        self._bind_host_activation()

    def _rebind_activation_key(self, new_key: str) -> None:
        """Rebind the marking menu's activation key across every chord.

        The activation key (``key_show``) is the shared prefix of *every* binding
        key (``Key_F12|LeftButton`` …), so changing it is a cross-cutting rewrite,
        not a single edit: each chord's ``Key_*`` part is swapped, the set is
        re-persisted (rebuilding the resolver + re-registering the editor entries),
        and the live activation ``GlobalShortcut`` is re-installed on the new key.
        Centralized here so the Settings panel and the shortcut editor share one
        implementation — the single source of truth for "what shows the menu".

        Accepts a Qt key name (``"Key_F11"``) or a bare / NativeText key
        (``"F11"``, auto-prefixed). A no-op when empty, unchanged, or not a valid
        ``QtCore.Qt.Key_*`` — the menu must always keep a working activation key
        (an invalid one leaves ``_activation_key`` None and the menu un-triggerable).

        Also records the key as the USER's chosen one (:meth:`stored_activation_key`),
        so it outranks a host's shipped default at the next launch, and forgets that
        record when the key IS the shipped one: a reset is no choice, so a newly
        shipped default still reaches this install.
        """
        if not new_key:
            return
        new_part = new_key if str(new_key).startswith("Key_") else f"Key_{new_key}"
        if not hasattr(QtCore.Qt, new_part):
            self.logger.warning(
                f"Ignoring invalid activation key {new_key!r} (no QtCore.Qt.{new_part})."
            )
            return
        old_part = self._activation_key_str
        if new_part == old_part:
            return

        # Persist -> _bindings_store.changed -> _build_bindings (reparse + refresh
        # the register). Then move the live activation shortcut onto the new key.
        self.bindings = self._rekeyed(self.bindings, old_part, new_part)
        # Record the choice as the USER's — the provenance :meth:`stored_activation_key`
        # reads at the next launch. Only rebind routes reach this method (construction
        # seeds the chord store directly), so a host's shipped default keeps applying
        # until the user actually chooses; choosing the shipped key is no choice.
        if new_part == self._shipped_key_part():
            self.sb.configurable.clear(
                self._user_key_store_key(getattr(self.sb, "context_tags", None))
            )
        else:
            self._user_key_store.set(new_part)
        self._install_activation_shortcut()

    def start_menu_names(self, short: bool = True) -> list:
        """Available ``#startmenu`` UI names, sorted.

        The set the shortcut editor's chord rows pick a target menu from.
        ``short=True`` strips the ``#startmenu`` tag ("cameras"); ``False`` keeps
        the registered filename ("cameras#startmenu"). Read from
        :meth:`Switchboard.ui_names`, so a menu built in code
        (``register_ui``) is a target as a ``.ui`` file is.
        """
        names = sorted(f for f in self.sb.ui_names() if "#startmenu" in f)
        return [n.replace("#startmenu", "") for n in names] if short else names

    # -- unified shortcut-editor register ("hotkey register" integration) ---

    def _activation_key_display(self) -> str:
        """Current activation key as an editor / NativeText string ("F12")."""
        return (self._activation_key_str or "Key_F12").replace("Key_", "")

    def _default_activation_key_str(self) -> str:
        """The *default* activation key ("F12") from the construction bindings —
        the editor's reset/default target for the activation-key entry."""
        for chord_key in self.default_bindings:
            for part in str(chord_key).split("|"):
                if part.startswith("Key_"):
                    return part.replace("Key_", "")
        return "F12"

    def _chord_key_for(self, buttons) -> str:
        """The normalized binding key for the current activation key + *buttons*."""
        return "|".join(sorted([self._activation_key_str or "Key_F12", *buttons]))

    def _route_display(self, buttons) -> str:
        """Human chord for a route, e.g. ``"F12 + Left"`` — the read-only trigger
        shown in the editor's Shortcut column (a gesture is still a trigger)."""
        key_disp = self._activation_key_display()
        if not buttons:
            return key_disp
        btns = " + ".join(self._BUTTON_LABELS.get(b, b) for b in buttons)
        return f"{key_disp} + {btns}"

    def get_route_target(self, buttons=()) -> str:
        """Full target menu (…#startmenu) bound to the activation key + *buttons*
        gesture, or "" when unbound.

        ``buttons`` is a sequence of Qt button-flag names (``("LeftButton",)``,
        ``("LeftButton", "RightButton")``); ``()`` = the key-only default.
        Key-agnostic — resolved against the *current* activation key, so it stays
        correct after :meth:`set_activation_key`. This is why the shortcut
        editor's chord rows bind by gesture rather than a captured key string.
        """
        return self.bindings.get(self._chord_key_for(buttons), "") or ""

    def set_route_target(self, buttons, menu: str) -> None:
        """Bind the activation key + *buttons* gesture to *menu* (a …#startmenu UI
        name). Persists via the host-namespaced store (auto rebuild + notify)."""
        bindings = dict(self.bindings)
        bindings[self._chord_key_for(buttons)] = menu
        self.bindings = bindings

    def _default_route_target(self, buttons) -> str:
        """The shipped target menu of the activation key + *buttons* chord."""
        normalized, key = MenuResolver.parse_binding_keys(self.default_bindings)
        return normalized.get(MenuResolver.normalize_key([key or "Key_F12", *buttons]), "")

    @staticmethod
    def _menu_label(menu: str) -> str:
        """``"cameras#startmenu"`` -> ``"Cameras Menu"``: a chord row's action."""
        return f"{menu.replace('#startmenu', '').replace('_', ' ').title()} Menu"

    def _route_guard(self, buttons, menu: str) -> Optional[str]:
        """Why pointing *buttons*' chord at *menu* would leave a kept menu
        (``keep_reachable``) with no chord, or ``None``."""
        current = self.get_route_target(buttons)
        if current == menu or current not in self._keep_reachable:
            return None
        others = [
            self.get_route_target(b) for _g, b in self._ROUTE_GESTURES if b != buttons
        ]
        if current in others:
            return None
        why = self._keep_reachable[current]
        return (
            f"{self._route_display(buttons)} is the only chord opening the "
            f"{self._menu_label(current)}"
            + (f": {why.rstrip('.')}." if why else ".")
            + f" Put the {self._menu_label(current)} on another chord first."
        )

    def _register_shortcut_editor_bindings(self) -> None:
        """Surface the marking-menu bindings in the unified shortcut editor.

        Registers the activation key as a **visible, editable, protected**
        external binding (its edit routes back through :meth:`set_activation_key`;
        ``protect`` keeps it from being cleared or taken by another shortcut), and
        each of the five chords as a row whose value is the menu it opens,
        picked from the start menus (``choices``) behind the chord (``trigger``);
        a ``keep_reachable`` menu's last chord is guarded. All are ``bind=False``:
        the register creates no ``QShortcut``; the marking menu's own activation
        ``GlobalShortcut`` owns the real key (a second one would collide, the
        ambiguous-overload failure). Re-run on every binding change so shown
        values, labels and targets stay live. No-op without an activation key, or
        on a switchboard predating the external-binding API (older uitk / a test
        double).
        """
        sb = getattr(self, "sb", None)
        if (
            sb is None
            or not hasattr(sb, "register_command")
            or not self._activation_key_str
        ):
            return
        try:
            sb.register_command(
                "marking_menu_show",
                label="Show Marking Menu",
                doc="Hold to open the marking menu; every menu chord starts with it.",
                sequence=self._default_activation_key_str(),
                scope="application",
                bind=False,
                protect=self._protect,
                value_getter=self._activation_key_display,
                on_rebind=lambda seq, _scope: self.set_activation_key(seq),
            )
            # Every start menu, and any menu a chord opens or shipped with that
            # is not one (still listed, so its row shows and resets it).
            menus = list(self.start_menu_names(short=False))
            for _gesture, buttons in self._ROUTE_GESTURES:
                for menu in (
                    self.get_route_target(buttons),
                    self._default_route_target(buttons),
                ):
                    if menu and menu not in menus:
                        menus.append(menu)
            choices = [(menu, self._menu_label(menu)) for menu in menus]
            guarded = self._protect if self._keep_reachable else None
            for gesture, buttons in self._ROUTE_GESTURES:
                target = self.get_route_target(buttons)
                chord = self._route_display(buttons)
                sb.register_command(
                    f"marking_menu_route_{gesture}",
                    # The action names WHAT the chord opens; the chord itself is
                    # the trigger in the Shortcut column.
                    label=self._menu_label(target) if target else "No Menu",
                    doc=(
                        f"{chord} opens the {self._menu_label(target)}."
                        if target
                        else f"{chord} opens no menu."
                    ),
                    sequence=self._default_route_target(buttons),
                    scope="application",
                    bind=False,
                    choices=choices,
                    trigger=chord,
                    protect=guarded,
                    guard=(
                        (lambda menu, b=buttons: self._route_guard(b, menu))
                        if guarded
                        else None
                    ),
                    value_getter=(lambda b=buttons: self.get_route_target(b)),
                    on_rebind=(
                        lambda menu, _scope, b=buttons: self.set_route_target(b, menu)
                    ),
                )
        except TypeError:
            # register_command predates the external-binding kwargs: the menu
            # keeps working, its bindings just aren't listed in the editor.
            self.logger.debug(
                "register_command lacks external-binding support; marking-menu "
                "bindings not surfaced in the editor.",
                exc_info=True,
            )
