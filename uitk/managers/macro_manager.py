# !/usr/bin/python
# coding=utf-8
"""Commands bound to an application's own hotkeys: what there is, what is bound, presets.

A *macro* is an ``m_*`` method of a class. :class:`MacroManagerBase` finds the macros of the
class that inherits it and keeps their hotkeys, the same way in every application; the hotkeys
themselves are the application's, registered through a :class:`MacroHost`
(:attr:`MacroManagerBase.HOST`). A host library binds the class to its application and adds the
macros, overriding nothing::

    class MacroManager(MacroManagerBase, MacroEditorMixin):
        HOST = AppMacroHost()
        PRESET_PACKAGE = "apptk"
        PRESETS_DIR = os.path.join(os.path.dirname(__file__), "presets")

    class Macros(MacroManager, DisplayMacros, EditMacros): ...

A *binding* is ``{"key": <hotkey token>, "cat": <category>}``, the token as
``ptk.HotkeyUtils`` spells it (``"ctl+sht+i"``). A *binding set* maps a macro's name to its
binding and is what a preset file stores.

Shortcuts Qt itself answers are :mod:`uitk.managers.shortcut_manager`'s. Nothing here needs Qt, so
a process without it can apply a preset; the window over the macros is the shortcut editor's
``MacroEditorMixin``.
"""

import inspect
from collections import defaultdict
from typing import (
    Any,
    Callable,
    ClassVar,
    Dict,
    Iterable,
    List,
    Optional,
    Protocol,
    runtime_checkable,
)

import pythontk as ptk


@runtime_checkable
class MacroHost(Protocol):
    """How an application registers the hotkey of a macro."""

    def live(self, names: Iterable[str]) -> Dict[str, dict]:
        """The bindings the application holds now for the macros *names*. A macro or a
        field it knows nothing of may be left out."""

    def holds(self, name: str, key: str) -> bool:
        """Whether *key* already runs *name*, so that a preset need not register it again.
        An application where that costs nothing may always say no."""

    def bind(
        self,
        owner: type,
        name: str,
        key: Optional[str],
        cat: Optional[str] = None,
        ann: Optional[str] = None,
        **options: Any,
    ) -> Any:
        """Register the macro *name* of the class *owner* on *key*, with its category and
        its annotation. *options* are the application's own."""

    def release(self, name: str, key: Optional[str] = None) -> None:
        """Take *key* off the macro *name*; with none given, the key it is on now."""

    def persist(self) -> None:
        """Keep the changes, where the application saves hotkeys only as it closes."""

    def key_id(self, key: str) -> str:
        """*key*, a token without modifiers, spelled so that any two the application takes
        for the same key are equal."""


class PureMacroHost:
    """The hotkeys of no application, kept in memory: a process without one, and tests."""

    def __init__(self):
        self.bound: Dict[str, dict] = {}

    def live(self, names):
        return {name: dict(self.bound[name]) for name in names if name in self.bound}

    def holds(self, name, key):
        return self.bound.get(name, {}).get("key") == key

    def bind(self, owner, name, key, cat=None, ann=None, **options):
        self.bound[name] = {"key": key, "cat": cat or ""}

    def release(self, name, key=None):
        self.bound.pop(name, None)

    def persist(self):
        pass

    def key_id(self, key):
        return key.lower()


class _MacroManagerInternal:
    """Internal helpers for :class:`MacroManagerBase`."""

    # Words that keep one casing in a label ("Toggle UV Select Type") and a category.
    _LABEL_ACRONYMS = {"uv": "UV", "uvs": "UVs", "id": "ID", "ui": "UI", "3d": "3D"}

    _default_bindings_cache = None  # the shipped preset, read once

    @classmethod
    def _function(cls, name: str) -> Optional[Callable]:
        """The plain function behind the macro *name*, or None."""
        attr = inspect.getattr_static(cls, name, None)
        func = attr.__func__ if isinstance(attr, (staticmethod, classmethod)) else attr
        return func if callable(func) else None

    @classmethod
    def _normalize_key(cls, key: str) -> str:
        """The one spelling of *key*: its modifiers in order, its key as the application
        tells keys apart (:meth:`MacroHost.key_id`)."""
        *mods, key = ptk.HotkeyUtils.parse_key(key)
        held = [mod for mod, on in zip(ptk.HotkeyUtils.MOD_ORDER, mods) if on]
        return "+".join(held + [cls.HOST.key_id(key)])

    @classmethod
    def _preset_store(cls) -> "ptk.PresetStore":
        """The shipped presets and the user's own: the files the editor's preset row
        reads and writes."""
        return ptk.PresetStore(
            cls.PRESET_NAME, package=cls.PRESET_PACKAGE, builtin_dir=cls.PRESETS_DIR
        )

    @classmethod
    def _default_bindings(cls) -> Dict[str, dict]:
        """The shipped default preset's binding set, empty when there is none."""
        if cls._default_bindings_cache is None:
            try:
                cls._default_bindings_cache = cls.load_preset(cls.DEFAULT_PRESET)
            except (KeyError, ValueError, OSError):
                cls._default_bindings_cache = {}
        return cls._default_bindings_cache


class MacroManagerBase(_MacroManagerInternal):
    """The macros of a class and their hotkeys, over the application's :class:`MacroHost`.

    What the shortcut editor shows and asks is here too, as plain data.
    """

    #: The application's adapter. Each host library sets its own.
    HOST: ClassVar[MacroHost] = PureMacroHost()

    #: What a macro's name starts with.
    MACRO_PREFIX = "m_"
    #: The user's presets are ``<presets root>/<PRESET_PACKAGE>/<PRESET_NAME>/<name>.json``,
    #: a published place.
    PRESET_NAME = "macro_manager"
    PRESET_PACKAGE = ""
    #: The presets the host library ships, read-only, and the one applied when no other is.
    PRESETS_DIR: ClassVar[Optional[str]] = None
    DEFAULT_PRESET = "default"

    # ------------------------------------------------------------------
    # What there is, read from the class alone
    # ------------------------------------------------------------------

    @staticmethod
    def call_with_input(func: Callable, input_string: str) -> Any:
        """Call *func* with the arguments written in one string.

        Parameters:
            func: The function to call.
            input_string: ``"arg, key=value, ..."``; every value arrives as a string.

        Returns:
            What *func* returned.
        """
        args, kwargs = [], {}
        for token in input_string.split(","):
            key, *value = token.split("=")
            if len(value) == 1:
                kwargs[key.strip()] = value[0].strip()
            else:
                args.append(token.strip())
        return func(*args, **kwargs)

    @classmethod
    def list_available_macros(cls) -> Dict[str, str]:
        """Every macro of the class, sorted by name, with the first line of its docstring."""
        macros = {}
        for name in sorted(dir(cls)):
            func = cls._function(name) if name.startswith(cls.MACRO_PREFIX) else None
            if func:
                macros[name] = (func.__doc__ or "").strip().partition("\n")[0].strip()
        return macros

    @classmethod
    def macro_label(cls, name: str) -> str:
        """A macro's name for display: ``m_back_face_culling`` is "Back Face Culling"
        (acronyms like ``UV`` / ``ID`` are preserved)."""
        return ptk.HotkeyUtils.humanize_label(
            name, prefix=cls.MACRO_PREFIX, acronyms=cls._LABEL_ACRONYMS
        )

    @classmethod
    def macro_category(cls, name: str) -> str:
        """A macro's own category: the ``<Category>Macros`` class that defines it (a method
        of ``DisplayMacros`` is "Display"), or ``""`` when none does."""
        for klass in cls.__mro__:
            kname = klass.__name__
            if kname.endswith("Macros") and kname != "Macros" and name in vars(klass):
                stem = kname[: -len("Macros")]
                return cls._LABEL_ACRONYMS.get(stem.lower(), stem)
        return ""

    @classmethod
    def list_categories(cls) -> List[str]:
        """Every macro's own category (:meth:`macro_category`), once each, sorted."""
        cats = {cls.macro_category(name) for name in cls.list_available_macros()}
        cats.discard("")
        return sorted(cats)

    @classmethod
    def macro_help(cls, name: str) -> str:
        """A macro's whole docstring, dedented: its tooltip. ``""`` when it has none."""
        func = cls._function(name)
        return (inspect.getdoc(func) or "").strip() if func else ""

    # ------------------------------------------------------------------
    # Bindings
    # ------------------------------------------------------------------

    @classmethod
    def get_current_bindings(cls) -> Dict[str, dict]:
        """The binding of every macro as the application holds it now.

        Returns:
            ``{name: {"key", "cat"}}`` for every macro. An unbound one has an empty
            ``key``; a ``cat`` the application does not know is the macro's own category.
        """
        names = cls.list_available_macros()
        live = cls.HOST.live(names)
        bindings = {}
        for name in names:
            spec = live.get(name, {})
            bindings[name] = {
                "key": spec.get("key") or "",
                "cat": spec.get("cat") or cls.macro_category(name),
            }
        return bindings

    @classmethod
    def set_macro(
        cls,
        name: str,
        key: Optional[str] = None,
        cat: Optional[str] = None,
        ann: Optional[str] = None,
        **options: Any,
    ) -> Any:
        """Register a macro on a hotkey (:meth:`MacroHost.bind`).

        A key the macro already has may stay with it, as the application decides;
        :meth:`apply_bindings` moves a macro from one key to another.

        Parameters:
            name: The macro's method name.
            key: The hotkey token, modifiers first: ``"ctl+sht+i"``, ``"F3"``.
            cat: The macro's category.
            ann: The command's annotation.
            **options: The application's own.
        """
        return cls.HOST.bind(cls, name, key, cat, ann, **options)

    @classmethod
    def clear_hotkey(cls, name: str, key: Optional[str] = None) -> None:
        """Take a hotkey off a macro: *key*, or the one it is on now."""
        cls.HOST.release(name, key)

    @classmethod
    def apply_bindings(cls, bindings: Optional[Dict[str, dict]]) -> None:
        """Apply a binding set; an entry with no ``key`` clears that macro's hotkey.

        Only what differs from the application's own registry is applied, so applying the
        active preset at every launch registers and saves nothing that is already there. A
        bad entry is reported and the rest is applied.

        A macro moved to another key lets go of the old one first, since a host may only
        add keys. Not when the old key belongs to another entry of the set: that entry
        takes it over (two macros trading keys), and releasing it would undo that.
        """
        specs = {n: s for n, s in (bindings or {}).items() if isinstance(s, dict)}
        live = cls.get_current_bindings() if specs else {}
        targets = {cls._normalize_key(s["key"]) for s in specs.values() if s.get("key")}
        changed = False
        for name, spec in specs.items():
            key, cat = spec.get("key"), spec.get("cat")
            current = live.get(name, {})
            live_key = current.get("key")
            try:
                if not key:
                    if live_key:
                        cls.clear_hotkey(name)
                        changed = True
                    continue
                # Asked of the key, not read from `live`: a command on several keys
                # shows only one of them there, and not always the same one.
                if cls.HOST.holds(name, key) and (not cat or cat == current.get("cat")):
                    continue
                if live_key and cls._normalize_key(live_key) not in targets:
                    cls.clear_hotkey(name, key=live_key)
                cls.set_macro(name, key=key, cat=cat)
                changed = True
            except Exception as error:  # one bad entry must not stop the rest
                print(f"# Error: {cls.__module__}: apply_bindings({name}): {error} #")
        if changed:
            cls.HOST.persist()

    @classmethod
    def find_conflicts(
        cls, bindings: Optional[Dict[str, dict]]
    ) -> Dict[str, List[str]]:
        """``{normalized key: [macro, ...]}`` for each key a binding set gives twice."""
        by_key = defaultdict(list)
        for name, spec in (bindings or {}).items():
            key = spec.get("key") if isinstance(spec, dict) else None
            if key:
                by_key[cls._normalize_key(key)].append(name)
        return {key: names for key, names in by_key.items() if len(names) > 1}

    # ------------------------------------------------------------------
    # Presets
    # ------------------------------------------------------------------

    @classmethod
    def list_presets(cls) -> List[str]:
        """Every preset's name, shipped and the user's (whose own shadows a shipped one)."""
        return cls._preset_store().list()

    @classmethod
    def load_preset(cls, name: str) -> Dict[str, dict]:
        """The binding set saved as *name*."""
        data = cls._preset_store().load(name)
        return {k: v for k, v in data.items() if k != "_meta"}

    @classmethod
    def save_preset(cls, name: str, bindings: Optional[Dict[str, dict]] = None) -> str:
        """Save a binding set (the current one by default) as the user's preset *name* and
        make it the active one.

        Returns:
            The file's path.
        """
        if bindings is None:
            bindings = cls.get_current_bindings()
        store = cls._preset_store()
        path = store.save(name, {"_meta": {"version": 1}, **bindings})
        store.active = name
        return str(path)

    @classmethod
    def delete_preset(cls, name: str) -> bool:
        """Delete a preset of the user's; False for a shipped one, which stays."""
        return cls._preset_store().delete(name)

    @classmethod
    def get_active_preset(cls) -> Optional[str]:
        """The preset last saved, chosen or applied by name, or ``None``."""
        return cls._preset_store().active

    @classmethod
    def set_active_preset(cls, name: Optional[str]) -> None:
        """Make *name* the active preset; ``None`` for no preset."""
        cls._preset_store().active = name

    @classmethod
    def apply_saved_macros(cls, name: Optional[str] = None) -> None:
        """Apply a saved preset's bindings: what an application's launch calls.

        Parameters:
            name: The preset, which becomes the active one. By default the active preset,
                or the shipped one (:attr:`DEFAULT_PRESET`) when there is none. One that
                cannot be read falls back to the shipped one too.
        """
        store = cls._preset_store()
        for preset in (name or store.active or cls.DEFAULT_PRESET, cls.DEFAULT_PRESET):
            try:
                bindings = cls.load_preset(preset)
                break
            except (KeyError, ValueError, OSError):
                pass
        else:
            return
        cls.apply_bindings(bindings)
        if name:
            store.active = name

    # ------------------------------------------------------------------
    # What the editor asks: its groups are the categories
    # ------------------------------------------------------------------

    @classmethod
    def editor_categories(cls) -> List[str]:
        """The editor's groups: every macro's own category, and any other the
        application holds for one."""
        cats = {spec["cat"] for spec in cls.get_current_bindings().values()}
        return sorted(cats.union(cls.list_categories()) - {""})

    @classmethod
    def get_editor_registry(cls, category: str) -> List[dict]:
        """The editor's entries for the macros of *category*, by label.

        Each has the shape of ``Switchboard.get_shortcut_registry``, its keys as Qt
        sequences. An application's hotkey answers in all of it, so the scope is always
        ``application``: the same key in two categories is a conflict. ``default`` is the
        shipped preset's key, which is what the editor's reset goes back to.
        """
        to_qt = ptk.HotkeyUtils.key_to_qt_sequence
        bindings = cls.get_current_bindings()
        defaults = cls._default_bindings()
        entries = []
        for name, summary in cls.list_available_macros().items():
            spec = bindings.get(name, {})
            if (spec.get("cat") or cls.macro_category(name)) != category:
                continue
            entries.append(
                {
                    "method": name,
                    "name": cls.macro_label(name),
                    "doc": summary,
                    "current": to_qt(spec.get("key", "")),
                    "default": to_qt((defaults.get(name) or {}).get("key", "")),
                    "current_scope": "application",
                    "default_scope": "application",
                    "scope_editable": False,
                }
            )
        return sorted(entries, key=lambda e: e["name"].lower())

    @classmethod
    def apply_editor_binding(cls, name: str, sequence: str) -> None:
        """Move a macro to the Qt key sequence captured in the editor, keeping its
        category; ``""`` clears its hotkey. The edit is saved with a preset."""
        new_key = ptk.HotkeyUtils.qt_sequence_to_key(sequence)
        current = cls.get_current_bindings().get(name, {})
        old_key = current.get("key")
        if old_key and (
            not new_key or cls._normalize_key(old_key) != cls._normalize_key(new_key)
        ):
            cls.clear_hotkey(name, key=old_key)
        if new_key:
            cls.set_macro(name, key=new_key, cat=current.get("cat") or None)

    @classmethod
    def export_bindings(cls) -> Dict[str, dict]:
        """The current bindings a preset has to keep: every macro with a hotkey, and one
        without whose category is not its own."""
        return {
            name: spec
            for name, spec in cls.get_current_bindings().items()
            if spec["key"] or spec["cat"] != cls.macro_category(name)
        }

    @classmethod
    def import_bindings(cls, data: Optional[Dict[str, dict]]) -> int:
        """Make a loaded binding set the current one: clear every hotkey it leaves out,
        then apply it.

        Returns:
            How many entries the set has.
        """
        data = data or {}
        for name, spec in cls.get_current_bindings().items():
            if spec.get("key") and name not in data:
                cls.clear_hotkey(name, key=spec["key"])
        cls.apply_bindings(data)
        return len(data)
