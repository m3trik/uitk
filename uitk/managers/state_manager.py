# !/usr/bin/python
# coding=utf-8
import enum
import weakref
from contextlib import contextmanager
from typing import Any, Mapping, Optional, Union
from qtpy import QtWidgets, QtCore
import pythontk as ptk
from uitk.managers.settings_manager import SettingsManager
from uitk.managers.value_manager import ValueManager


class StateManager(ptk.LoggingMixin):
    """Manages widget state persistence using QSettings.

    This class has been refactored to use WidgetValueManager for all value
    getting/setting operations, eliminating code duplication and ensuring
    consistent behavior across the codebase.

    Widget Attributes:
    - restore_state (bool): If True, widget state is saved/restored. Default: True
    - block_signals_on_restore (bool): If True, signals are blocked during state
      restoration to prevent side effects. Set to True for widgets where restore
      should be cosmetic only (no slot execution). Default: False

    Protections:
    - Skips applying None values to text-based widgets to prevent clearing valid text
    - Only saves primitive types (int, float, str, bool) to prevent state corruption
    - Handles non-stateful signals (like 'clicked') by not triggering state sync
    """

    # Sentinel returned by ``_coerce_for_store`` for values QSettings can't
    # round-trip — distinct from a legitimately stored ``None``.
    _UNSUPPORTED = object()
    # Sentinel returned by ``_read_stored`` for a key that holds nothing.
    _NO_VALUE = object()
    # Key prefix under which ``save_defaults`` persists a widget's saved
    # default, beside its session value (``<name>/<signal>``).
    _SAVED_DEFAULTS_PREFIX = "defaults/"
    # Key prefix of the non-widget values ``save_custom`` persists.
    _CUSTOM_PREFIX = "custom/"

    # Index-based widgets (combo boxes) report ``-1`` for "no selection",
    # which they briefly do while their model is being (re)populated.
    _INDEX_SIGNAL = "currentIndexChanged"
    _NO_SELECTION = -1

    # Combo persistence modes (opt in per widget via ``widget.restore_by``).
    #
    # ``"index"`` (default) stores ``currentIndexChanged``'s integer index --
    # correct only for a *static* item list. ``"text"`` / ``"data"`` store the
    # selected item's text / ``itemData`` instead -- a STABLE identity that
    # survives the list being reordered, grown, or shrunk between sessions.
    # Use them for a combo whose items are rebuilt at runtime (e.g. populated
    # from a directory scan): an index saved against one population silently
    # selects the wrong item -- or, when the list is now shorter, falls out of
    # range and resets the combo to item 0 -- on the next session's restore.
    # An identity-mode combo that retires an entry names its successor in
    # ``widget.renamed_items`` (``{old: new}``; :meth:`_identity_index`).
    _RESTORE_MODES = ("index", "text", "data")

    def __init__(
        self,
        qsettings: Union[QtCore.QSettings, SettingsManager],
        log_level="WARNING",
    ):
        super().__init__()
        self.set_log_level(log_level)
        self.qsettings = qsettings
        # A SettingsManager store owns serialization (its setValue encodes,
        # its value() decodes); encoding here too would double-encode. For a
        # raw QSettings (or any other duck-typed store) this manager encodes.
        self._store_encodes = isinstance(qsettings, SettingsManager)
        # Weak keys: a plain dict pins every registered widget for the
        # manager's lifetime, and reset_all would then iterate wrappers
        # whose C++ object is long gone.
        self._defaults = weakref.WeakKeyDictionary()
        self._save_suppressed = 0
        self._applying_defaults = 0

    def _get_settings(self, widget: QtWidgets.QWidget) -> QtCore.QSettings:
        return self.qsettings

    @classmethod
    def rename_widget_key(
        cls, key: str, renames: Mapping[str, Optional[str]]
    ) -> Optional[str]:
        """*key*, one this manager stores, with its widget renamed per *renames*.

        The one reader of this manager's key format outside it: a panel renamed
        or merged carries its stored values under its widgets' names now
        (``PanelRenames``). A session value ``<objectName>/<signal>`` and a saved
        default ``defaults/<objectName>/<signal>`` follow their widget; a custom
        value (``custom/<key>``) names no widget, and is returned as it is, as is
        any key not of this format.

        Parameters:
            key: A key of the panel's store.
            renames: ``{former objectName: its name now}``; ``None`` for a
                widget whose values are not carried.

        Returns:
            str: The key the renamed widget's value is stored under, or ``None``
            when its widget is renamed to ``None``.
        """
        if key.startswith(cls._CUSTOM_PREFIX):
            return key
        prefix = cls._SAVED_DEFAULTS_PREFIX
        if not key.startswith(prefix):
            prefix = ""
        name, sep, rest = key[len(prefix) :].partition("/")
        if not sep:
            return key
        now = renames.get(name, name)
        return None if now is None else f"{prefix}{now}/{rest}"

    @staticmethod
    def _default_signal(widget: QtWidgets.QWidget) -> Optional[str]:
        """The value signal a registered widget's slot is wired to, else ``None``.

        A widget registered with a Switchboard carries ``derived_type`` and
        ``default_signals``; one given only a default (:meth:`set_default`)
        carries neither, and is read and written through ``ValueManager``'s
        generic accessors.
        """
        return getattr(widget, "derived_type", None) and widget.default_signals()

    def _get_state_key(
        self, widget: QtWidgets.QWidget, prefix: str = ""
    ) -> Optional[str]:
        """Returns the state key for a widget based on its objectName and signal type."""
        if not getattr(widget, "restore_state", False):
            return None
        name = widget.objectName()
        signal_name = self._default_signal(widget)
        if not name or not signal_name:
            self.logger.debug(f"Invalid state key: name={name}, signal={signal_name}")
            return None
        return f"{prefix}{name}/{signal_name}"

    @classmethod
    def _restore_mode(cls, widget: QtWidgets.QWidget) -> str:
        """Resolve a widget's combo-persistence mode (see :data:`_RESTORE_MODES`).

        Reads ``widget.restore_by`` (default / unrecognized -> ``"index"``), so
        every existing widget keeps the prior index-based behavior unless it
        explicitly opts in.
        """
        mode = getattr(widget, "restore_by", "index") or "index"
        return mode if mode in cls._RESTORE_MODES else "index"

    def _get_current_value(self, widget: QtWidgets.QWidget) -> Any:
        """Get the current value from the widget using ValueManager."""
        # Stable-identity combo modes capture text / data, not the index, so the
        # stored value matches what :meth:`apply` looks up on restore.
        mode = self._restore_mode(widget)
        if mode == "text" and hasattr(widget, "currentText"):
            return ValueManager.combo_value(widget, "text")
        if mode == "data" and hasattr(widget, "currentData"):
            return ValueManager.combo_value(widget, "data")
        signal_name = self._default_signal(widget)
        if signal_name:
            # Use signal-based approach for compatibility
            return ValueManager.get_value_by_signal(widget, signal_name)
        else:
            # Fallback to direct value getting
            return ValueManager.get_value(widget)

    @contextmanager
    def _restore_signal_scope(self, widget: QtWidgets.QWidget):
        """Block/unblock *widget* per ``block_signals_on_restore`` for a value
        application, then restore the caller's prior blocked state.

        Default (``False``) leaves signals live so dependent slots fire on
        restore. Saving/restoring the prior state (rather than force-unblocking)
        keeps an outer ``blockSignals(True)`` context — e.g. ``init_slot`` —
        intact afterwards. Shared by :meth:`apply` and :meth:`_apply_combo_identity`.
        """
        block_signals = getattr(widget, "block_signals_on_restore", False)
        previously_blocked = widget.signalsBlocked()
        widget.blockSignals(block_signals)
        try:
            yield
        finally:
            widget.blockSignals(previously_blocked)

    def apply(self, widget: QtWidgets.QWidget, value: Any) -> bool:
        """Apply the given value to the widget using ValueManager.

        Returns:
            False when the widget was left as it was because *value* does not
            fit it -- an index past its items, a value its setter can't read
            (text in a number field), a text / data no item carries -- or the
            write raised. True when it was applied, or when there was nothing
            to apply (``None`` for a text field, a combo's ``-1`` "no
            selection"). ``PresetManager.load`` counts a False as a setting
            the preset can no longer give the panel.
        """
        # Stable-identity combo modes select by text / data (not index), which
        # sidesteps the out-of-range index guard below entirely.
        mode = self._restore_mode(widget)
        if mode != "index" and hasattr(widget, "setCurrentIndex"):
            return self._apply_combo_identity(widget, value, mode)

        signal_name = self._default_signal(widget)

        if signal_name == self._INDEX_SIGNAL and value == self._NO_SELECTION:
            # "No selection" is a transient never stored (see _write_value),
            # so there is nothing to apply -- not a value that failed to fit.
            return True

        # A stored index can outrun a not-yet-populated model (e.g. a
        # combobox whose items load lazily, or a surface restored before its
        # init runs). Applying it would silently clamp/no-op, and a later
        # change could then persist the wrong (lower) index. Skip until the
        # model is large enough; the value stays on disk for a fuller restore.
        if signal_name == self._INDEX_SIGNAL and isinstance(value, int) and value >= 0:
            count = getattr(widget, "count", None)
            if callable(count) and value >= count():
                self.logger.debug(
                    f"Skipping out-of-range index {value} for "
                    f"{widget.objectName()} (count={count()})"
                )
                return False

        # Don't apply None values for text-based widgets to prevent clearing valid text
        if value is None:
            if (hasattr(widget, "text") and callable(widget.text)) or (
                hasattr(widget, "toPlainText") and callable(widget.toPlainText)
            ):
                # Skip applying None to text-bearing widgets (QPushButton,
                # QLineEdit, QTextEdit, ...) — it would clear valid text or
                # write the literal string "None".
                self.logger.debug(
                    f"Skipping apply of None value to text widget {widget.objectName()}"
                )
                return True

        # Honor ``block_signals_on_restore`` (default False) so an outer
        # blockSignals(True) — e.g. init_slot — can't silently suppress the
        # connected slot during state restore.
        with self._restore_signal_scope(widget):
            try:
                if signal_name:
                    # Use signal-based approach for compatibility with existing behavior
                    applied = ValueManager.set_value_by_signal(
                        widget, value, signal_name, block_signals=False
                    )
                else:
                    # Fallback to direct value setting
                    applied = ValueManager.set_value(widget, value, block_signals=False)

                # Force visual update since signals may be blocked
                widget.update()
            except Exception as e:
                self.logger.debug(
                    f"Could not apply value '{value}' to widget {widget}: {e}"
                )
                return False
        if not applied:
            self.logger.debug(
                f"{widget.objectName()} refused {value!r}; it keeps its value."
            )
        return applied

    @staticmethod
    def _legacy_combo_index(widget: QtWidgets.QWidget, value: Any) -> int:
        """*value* read as an index saved under the old ``"index"`` mode, or -1.

        Only for the legacy-index migration (:meth:`_apply_combo_identity`,
        :meth:`_legacy_restore_index`). QSettings' ini
        backend returns everything as text, so a stored index arrives as
        ``"2"`` rather than ``2`` and both have to be accepted.

        Out of range returns -1 rather than clamping: a list that has SHRUNK
        since the value was written has no item the old index can honestly mean,
        and picking a neighbor would be the silent mis-selection this whole
        mode exists to end. ``bool`` is excluded because it is an ``int``
        subclass and a checkbox-ish value is not a position.
        """
        if isinstance(value, bool) or value is None:
            return -1
        try:
            index = int(str(value).strip())
        except (TypeError, ValueError):
            return -1
        # A combo whose list changed in the same release it left index mode
        # names the list it saved against (``widget.legacy_items``, in order,
        # ``None`` for an item with no successor): the index names its OLD
        # item, found by text (or data) in the new list.
        legacy = getattr(widget, "legacy_items", None)
        if legacy is not None:
            if not 0 <= index < len(legacy) or legacy[index] is None:
                return -1
            found = widget.findText(str(legacy[index]))
            if found < 0 and hasattr(widget, "findData"):
                found = widget.findData(legacy[index])
            return found if found is not None and found >= 0 else -1
        return index if 0 <= index < widget.count() else -1

    @staticmethod
    def _identity_index(widget: QtWidgets.QWidget, value: Any, mode: str) -> int:
        """The item whose text / data IS *value* (by *mode*), or -1.

        A combo that retired an entry names its successor
        (``widget.renamed_items``, ``{old: new}`` in the mode's own terms): a
        stored *old* that no item holds is read as *new*, so a selection saved
        before the rename still restores, a session's and a saved preset's
        alike. An entry still listed is itself, whatever the mapping says.
        """

        def find(identity: Any) -> int:
            index = (
                widget.findText(str(identity))
                if mode == "text"
                else widget.findData(identity)
            )
            return -1 if index is None else index

        index = find(value)
        if index < 0:
            renamed = getattr(widget, "renamed_items", None) or {}
            try:
                successor = renamed.get(value)
            except TypeError:  # unhashable data names no retired entry
                successor = None
            if successor is not None:
                index = find(successor)
        return index

    def _legacy_restore_index(self, widget: QtWidgets.QWidget, value: Any) -> int:
        """The row restoring *value* selects through the legacy reading, or -1.

        An identity-mode combo whose stored *value* matches no item's text /
        data but is an in-range integer -- an index saved under the old
        ``"index"`` mode -- restores to that row (:meth:`_apply_combo_identity`).
        :meth:`load` asks before applying, and once the combo shows that row it
        stores the item's identity in the index's place -- when that identity
        restores the same row (no earlier row shares it).
        """
        mode = self._restore_mode(widget)
        if mode == "index" or value is None or not hasattr(widget, "findText"):
            return -1
        if self._identity_index(widget, value, mode) >= 0:
            return -1
        return self._legacy_combo_index(widget, value)

    def _apply_combo_identity(
        self, widget: QtWidgets.QWidget, value: Any, mode: str
    ) -> bool:
        """Select a combo item by stable identity (``text`` / ``data``).

        The text/data counterpart of :meth:`apply`'s index path: it resolves the
        target item via ``findText`` / ``findData`` and selects it, honoring
        ``block_signals_on_restore`` exactly as the index path does (default
        ``False`` -> the selection signal fires so dependent slots run on
        restore). A value that's no longer present -- e.g. the saved preset was
        deleted between sessions -- is a no-op: the combo keeps its current
        selection rather than being forced to item 0.

        MIGRATION: a value stored while the widget was still on ``"index"``
        mode is an integer, which no ``findText``/``findData`` can match. Rather
        than discard every choice already on disk the first time a combo opts
        in, an unmatched value that is integral and in range is read ONCE as a
        legacy index, and :meth:`load` then stores the item's identity in its
        place (never this method: :meth:`apply` also loads presets under
        ``suppress_save``, which must write nothing). Text/data is always tried
        FIRST, so a combo whose items are literally named "1", "2", ... still
        matches by name rather than by position.

        Returns:
            False when no item is *value* (nor a legacy index for one) or the
            selection raised; True when selected, or *value* is ``None``.
        """
        # ``None`` is the *absence* of a stored selection, not a request to pick
        # an item literally named "None" (which ``findText(str(None))`` would do).
        if value is None:
            return True
        with self._restore_signal_scope(widget):
            try:
                index = self._identity_index(widget, value, mode)
                if index < 0:
                    legacy = self._legacy_combo_index(widget, value)
                    if legacy >= 0:
                        self.logger.debug(
                            f"Restore-by-{mode}: {value!r} not found in "
                            f"{widget.objectName()}; reading it as a legacy "
                            "index saved under the previous persistence mode."
                        )
                        index = legacy
                if index >= 0:
                    widget.setCurrentIndex(index)
                    widget.update()
                    return True
                self.logger.debug(
                    f"Restore-by-{mode}: {value!r} not in {widget.objectName()}; "
                    "keeping current selection."
                )
            except Exception as e:
                self.logger.debug(
                    f"Could not restore {widget.objectName()} by {mode}={value!r}: {e}"
                )
        return False

    @contextmanager
    def suppress_save(self):
        """Context manager that temporarily suppresses QSettings writes.

        Use this when applying values to widgets (e.g. loading a preset)
        without overwriting the user's session state in QSettings.

        Example::

            with state_manager.suppress_save():
                state_manager.apply(widget, preset_value)
        """
        self._save_suppressed += 1
        try:
            yield
        finally:
            self._save_suppressed -= 1

    @contextmanager
    def _applying(self):
        """Mark a reset in progress (see :attr:`is_applying`)."""
        self._applying_defaults += 1
        try:
            yield
        finally:
            self._applying_defaults -= 1

    @property
    def is_applying(self) -> bool:
        """True while values are applied FOR the user rather than BY them.

        A preset or session restore (:meth:`suppress_save`) or a reset
        (:meth:`reset_all` / :meth:`reset`). A handler that turns one field's
        edit into edits of OTHER fields -- a ``link_spinboxes`` lock -- must
        only re-baseline then: a reset applies field by field, and a lock
        whose saved default is ON is back on before the values land, so every
        reset field shoved its delta into its locked siblings.
        """
        return bool(self._save_suppressed or self._applying_defaults)

    def _coerce_for_store(self, value: Any) -> Any:
        """Coerce a value into something the backing store round-trips losslessly.

        Returns :data:`_UNSUPPORTED` for types that can't be persisted, so
        callers can distinguish "drop this write" from a stored ``None``.
        """
        # PySide6 Qt enums (e.g. Qt.CheckState from checkState()) are not
        # int subclasses — without this coercion the primitive-type gate
        # below silently dropped tri-state checkbox state.
        if isinstance(value, enum.Enum):
            value = value.value
        if isinstance(value, (dict, list, tuple, int, float, str, bool)):
            # A SettingsManager store encodes on write itself; encoding here
            # too would double-encode (and its read side would decode only
            # once). Raw QSettings gets the shared encoding — containers
            # JSON-encoded, ambiguous strings ("1.10", "true") quoted so
            # load()'s decode restores them verbatim.
            return (
                value
                if self._store_encodes
                else SettingsManager.encode_stored_value(value)
            )
        return self._UNSUPPORTED

    def save(self, widget: QtWidgets.QWidget, value: Any = None) -> None:
        """Save the current value of the widget to QSettings.

        If no value is provided, it attempts to retrieve it automatically
        using the widget's default signal mapping.

        Writes are silently skipped when ``suppress_save`` is active.

        Parameters:
            widget (QtWidgets.QWidget): The widget whose state should be saved.
            value (Any, optional): The value to save. If None, it will be derived.
        """
        if self._save_suppressed:
            return

        # In a stable-identity combo mode the change signal still delivers an
        # INDEX (``currentIndexChanged``); ignore it and capture the text/data
        # identity instead, so what's stored matches what ``apply`` restores.
        mode = self._restore_mode(widget)
        if value is None or mode != "index":
            value = self._get_current_value(widget)
            # Don't persist a transient "no selection" (empty text / absent
            # data) -- the identity-mode analog of the index mode's -1 guard.
            # A repopulate that briefly empties the combo would otherwise wipe
            # the stored selection before the real value is re-applied.
            if mode != "index" and (value is None or value == ""):
                return

        key = self._get_state_key(widget)
        if not key:
            return

        self.save_value(key, value)

    def save_value(self, key: str, value: Any) -> bool:
        """Serialize and persist ``value`` at an explicit state ``key``.

        Lower-level companion to :meth:`save`: it writes (and per-write
        syncs) without needing a live widget wrapper, so a value can be
        mirrored into a *related surface's* store — see
        ``MainWindow.sync_widget_values``. Shares save()'s serialization and
        the no-selection guard, keeping a single write chokepoint.

        Writes are silently skipped when ``suppress_save`` is active.

        Returns:
            ``True`` when the value was written.
        """
        if self._save_suppressed:
            return False
        return self._write_value(key, value)

    def _write_value(self, key: str, value: Any) -> bool:
        """:meth:`save_value` past ``suppress_save``: the one write path.

        Only for a write that re-spells what *key* already stores -- the
        legacy-index rewrite in :meth:`load`, which a window runs inside the
        suppression that keeps init-time values from being saved.
        """
        # Combo/index widgets briefly report ``-1`` (no selection) while
        # their model is being (re)populated; persisting that transient
        # would wipe a valid stored index. The real selection saves on the
        # next change.
        if value == self._NO_SELECTION and key.endswith(f"/{self._INDEX_SIGNAL}"):
            self.logger.debug(f"Skipping no-selection (-1) transient for {key}")
            return False

        stored = self._coerce_for_store(value)
        if stored is self._UNSUPPORTED:
            self.logger.debug(f"Unsupported type for {key}: {type(value)}")
            return False

        try:
            self.qsettings.setValue(key, stored)
            self._sync_store()
            self.logger.debug(f"Stored state: {key} -> {stored}")
            return True
        except Exception as e:
            self.logger.warning(f"Failed to store state for {key}: {e}")
            return False

    def _sync_store(self) -> None:
        """Flush the store now.

        Belt-and-braces sync alongside the canonical ``MainWindow.on_close`` /
        ``on_hide`` sync wires. Some host apps (notably Maya on Windows) can
        exit without delivering closeEvent to child windows, dropping QSettings'
        in-memory write cache. Per-write sync makes state durable regardless of
        how the process tears down. Cheap on Windows (registry writes are
        sub-millisecond); for high-frequency signals (slider drag) on slower
        QSettings backends, consider adding a debounce in
        ``sync_widget_values`` upstream rather than removing this sync.
        """
        sync = getattr(self.qsettings, "sync", None)
        if callable(sync):
            sync()

    def _read_stored(self, key: str, widget: QtWidgets.QWidget = None) -> Any:
        """The decoded value stored at *key*, or :data:`_NO_VALUE` when absent.

        Decode is the mirror of the encode side, so it keys off the STORE, not
        the widget: a SettingsManager store has already decoded (its value()
        pairs with its encoding setValue) — a second decode would be lossy
        ("1.10" -> 1.1). A raw QSettings store holds what _coerce_for_store
        encoded (containers JSON-encoded, ambiguous strings quoted), so it
        decodes here; non-JSON legacy strings fall through verbatim.
        """
        value = self._get_settings(widget).value(key)
        if value is None:
            return self._NO_VALUE
        if self._store_encodes:
            return value
        return SettingsManager.decode_stored_value(value)

    def load(self, widget: QtWidgets.QWidget) -> None:
        """Load the saved value from QSettings and apply it to the widget."""
        key = self._get_state_key(widget)
        if not key:
            return

        if widget not in self._defaults:
            self._defaults[widget] = self._get_current_value(widget)

        try:
            parsed_value = self._read_stored(key, widget)
            if parsed_value is not self._NO_VALUE:
                legacy = self._legacy_restore_index(widget, parsed_value)
                with self.suppress_save():
                    self.apply(widget, parsed_value)
                if legacy >= 0 and widget.currentIndex() == legacy:
                    # Store what the legacy index named, now: left on disk, the
                    # integer is read again next session against whatever the
                    # list has become -- the drift identity modes exist to end.
                    # Past ``suppress_save``: a window restores inside one, and
                    # this re-spells the stored selection, never a new value --
                    # hence only once the combo SHOWS that row (an apply that
                    # failed, or a slot that moved it, stores nothing), and only
                    # an identity that restores that same row: two rows sharing
                    # a text / data cannot be told apart by it, and storing it
                    # would move the choice to the first of them.
                    identity = self._get_current_value(widget)
                    mode = self._restore_mode(widget)
                    if (
                        identity is not None
                        and identity != ""
                        and self._identity_index(widget, identity, mode) == legacy
                    ):
                        self._write_value(key, identity)
                self.logger.debug(f"Loaded state: {key} -> {parsed_value}")
        except EOFError:
            self.logger.debug(f"EOFError reading state for {key}")

    @staticmethod
    def for_widget(widget: QtWidgets.QWidget) -> Optional["StateManager"]:
        """The state manager that owns *widget*, or ``None``.

        Walks *widget* and its ancestors for the first ``state`` exposing
        ``reset`` (a ``MainWindow``'s). A popup ``Menu`` reparented on show
        severs that chain, so a widget advertising ``owner_window()`` (duck-typed:
        ``Menu``) is asked for its host before the walk continues.
        """
        curr = widget
        while curr is not None:
            state = getattr(curr, "state", None)
            if callable(getattr(state, "reset", None)):
                return state
            owner_window = getattr(curr, "owner_window", None)
            if callable(owner_window):
                host = owner_window()
                state = getattr(host, "state", None)
                if callable(getattr(state, "reset", None)):
                    return state
            curr = curr.parentWidget()
        return None

    def _reset_targets(self, widgets=None) -> list:
        """The widgets a defaults operation acts on.

        Live widgets with a captured default, limited to *widgets* when given
        (e.g. one menu's fields). ``exclude_from_reset`` opts a widget out of
        every defaults operation — reset, save and forget alike.
        """
        scope = None if widgets is None else set(widgets)
        targets = []
        for widget in list(self._defaults.keys()):
            # A live wrapper can outlast its C++ object; touching it raises
            # RuntimeError. Drop the entry instead of crashing the caller.
            try:
                widget.objectName()
            except RuntimeError:
                self._defaults.pop(widget, None)
                continue

            if scope is not None and widget not in scope:
                continue

            if getattr(widget, "exclude_from_reset", False):
                self.logger.debug(
                    f"Skipping {widget.objectName()} (exclude_from_reset=True)"
                )
                continue

            targets.append(widget)
        return targets

    def reset_all(
        self, block_signals: bool = False, widgets=None, factory: bool = False
    ) -> None:
        """Reset widgets to their defaults (see :meth:`default_for`).

        Parameters:
            block_signals: If True, block signals during reset. If False (default),
                signals will fire which ensures proper UI updates.
            widgets: Optional iterable limiting the reset to these widgets (e.g.
                one menu's items). ``None`` (default) resets every widget.
            factory: Forget the widgets' saved defaults first (see
                :meth:`save_defaults`), so they return to the factory defaults.

        Note:
            Widgets with `exclude_from_reset=True` attribute will be skipped.
        """
        if factory:
            self.clear_saved_defaults(widgets)
        targets = self._reset_targets(widgets)
        with self._applying():
            self._reset_targets_to_defaults(targets, block_signals)

    def _reset_targets_to_defaults(self, targets, block_signals: bool) -> None:
        """The two passes of :meth:`reset_all`, over its resolved *targets*."""
        # Per-field option state is cleared FIRST, in its own pass, because some
        # of it CHANGES WHAT APPLYING A VALUE DOES. A ``link_spinboxes`` lock
        # links its field's value changes to its locked siblings' by an equal
        # delta: with the locks still live, the first field's reset shoves a
        # delta into every other locked field, and the deltas compound down the
        # pass — a three-field panel reset landed on (8, 13, 0) instead of
        # (0, 0, 0). Clearing per widget inside the apply loop is not enough;
        # it only shortens the window. An excluded field keeps its lock (it is
        # opting out of the reset entirely) and is still safe: propagation is
        # driven by the lock on the field being *changed*. Nor is the order
        # alone enough, which is why the whole reset runs under
        # :attr:`is_applying`: a lock whose saved (or initial) default is ON is
        # back ON before the values land.
        for widget in targets:
            self._restore_option_defaults(widget)

        for widget in targets:
            default_value = self.default_for(widget)
            # Temporarily override block_signals_on_restore if specified.
            # Default matches module-wide default (False) so widgets that
            # never had the attribute don't inherit it as True post-reset.
            had_attr = hasattr(widget, "block_signals_on_restore")
            original_block = getattr(widget, "block_signals_on_restore", False)
            widget.block_signals_on_restore = block_signals
            try:
                self.apply(widget, default_value)
                self._sync_stored_default(widget, default_value)
            finally:
                if had_attr:
                    widget.block_signals_on_restore = original_block
                else:
                    try:
                        del widget.block_signals_on_restore
                    except AttributeError:
                        widget.block_signals_on_restore = original_block

    def reset(self, widget: QtWidgets.QWidget) -> None:
        """Reset a widget to its default (see :meth:`default_for`)."""
        if widget in self._defaults:
            default = self.default_for(widget)
            with self._applying():
                self.apply(widget, default)
            self._sync_stored_default(widget, default)

    def _sync_stored_default(
        self, widget: QtWidgets.QWidget, default_value: Any
    ) -> None:
        """Let a stored-value override on the widget re-sync to the new default.

        An option-box *reset* toggle in bypass mode holds a snapshot of the
        user's value while the field shows its default; without this, a
        centralized reset-to-default would leave that snapshot stale and
        restoring the field would resurrect the old value over the reset. A
        widget advertises ``sync_stored_default(default)`` (a duck-typed hook)
        while it carries such an override; we call it right after the default is
        applied. Decoupled by design — StateManager doesn't import the option.
        """
        hook = getattr(widget, "sync_stored_default", None)
        if callable(hook):
            try:
                hook(default_value)
            except Exception as e:
                self.logger.debug(f"sync_stored_default hook failed: {e}")

    def _restore_option_defaults(self, widget: QtWidgets.QWidget) -> None:
        """Return the widget's option-box plugins to their own defaults.

        A panel-wide "Reset to Defaults" resets *fields*, not just values — so a
        per-field lock or disable toggle clears with the value it was modifying,
        matching what that field's own reset button does.
        """
        self._option_box_call(widget, "restore_option_defaults")

    def _option_box_call(self, widget: QtWidgets.QWidget, method: str) -> int:
        """Run *method* on *widget*'s option-box manager; ``0`` when it has none.

        The one bridge from a field's value state to its option state -- reset,
        save-as-default and factory-reset all cross here. Read through the
        cached ``_option_box_manager`` rather than the ``option_box`` property:
        the property CREATES a manager on first access (it is auto-patched onto
        every QWidget), so touching it here would spin one up for every widget
        in the panel. Duck-typed both ways — StateManager doesn't import the
        option box, and a widget that never had one is skipped.
        """
        mgr = getattr(widget, "_option_box_manager", None)
        call = getattr(mgr, method, None)
        if not callable(call):
            return 0
        try:
            done = call()
        except Exception as e:
            self.logger.debug(f"{method} failed: {e}")
            return 0
        # The counting methods answer with one; the fluent ones answer with
        # the manager, which counts as nothing rather than as a failure.
        return done if isinstance(done, int) else 0

    def clear(self, widget: QtWidgets.QWidget) -> None:
        """Removes the stored state for the widget from QSettings."""
        key = self._get_state_key(widget)
        if key:
            self._get_settings(widget).remove(key)
            self.logger.debug(f"Cleared stored state for: {key}")

    def has_default(self, widget: QtWidgets.QWidget) -> bool:
        """Check if a widget has a stored default value."""
        return widget in self._defaults

    def is_at_default(self, widget: QtWidgets.QWidget) -> bool:
        """Whether *widget* holds the value a reset puts it at.

        Compared in the stored form (a combo's index, text or data, per its
        ``restore_by``), so it answers for any widget a reset reaches.

        Returns:
            ``False`` when *widget* has no default (see :meth:`default_for`).
        """
        if widget not in self._defaults:
            return False
        return self._get_current_value(widget) == self.default_for(widget)

    # ---- saved defaults ---------------------------------------------------
    # A widget's FACTORY default is ``_defaults`` (captured from the UI before
    # any restore). A SAVED default is the user's "make these the defaults",
    # persisted under ``_SAVED_DEFAULTS_PREFIX`` beside the session value: it
    # survives sessions and wins over the factory default until forgotten.

    def default_for(self, widget: QtWidgets.QWidget) -> Any:
        """The value a reset puts *widget* at.

        Returns:
            Its saved default when one is stored, else its factory default
            (``None`` when it has neither).
        """
        key = self._saved_default_key(widget)
        if key:
            saved = self._read_stored(key, widget)
            if saved is not self._NO_VALUE:
                return saved
        return self._defaults.get(widget)

    def save_defaults(self, widgets=None) -> int:
        """Make the widgets' current values — and their option state — their defaults.

        A field is its value *and* its switches: a panel where a toggle can't
        be saved as a default is one where the same gesture answers "saved"
        for half the controls the user just set (see
        ``BaseOption.save_default``, the mirror of the option pass
        :meth:`reset_all` already makes).

        Parameters:
            widgets: Optional iterable limiting the save; ``None`` saves every
                widget with a captured default.

        Returns:
            How many defaults were written (none while ``suppress_save`` is
            active).
        """
        if self._save_suppressed:
            return 0
        saved = 0
        for widget in self._reset_targets(widgets):
            key = self._saved_default_key(widget)
            ValueManager.take_typed(widget)
            if key and self.save_value(key, self._get_current_value(widget)):
                saved += 1
            saved += self._option_box_call(widget, "save_option_defaults")
        return saved

    def clear_saved_defaults(self, widgets=None) -> int:
        """Forget saved defaults, so the widgets' factory defaults apply again.

        Option state included (``BaseOption.clear_saved_default``), and before
        :meth:`reset_all` restores anything — so a factory reset puts the
        switches back at what the panel shipped, not at what was saved over it.

        Parameters:
            widgets: Optional iterable limiting the clear; ``None`` clears all.

        Returns:
            How many saved defaults were removed.
        """
        if self._save_suppressed:
            return 0
        cleared = 0
        for widget in self._reset_targets(widgets):
            key = self._stored_default_key(widget)
            if key:
                self._get_settings(widget).remove(key)
                cleared += 1
            cleared += self._option_box_call(widget, "clear_option_defaults")
        if cleared:
            self._sync_store()
        return cleared

    def has_saved_defaults(self, widgets=None) -> bool:
        """Whether any of the widgets (default: all) has a saved default."""
        return any(self._stored_default_key(w) for w in self._reset_targets(widgets))

    def _saved_default_key(self, widget: QtWidgets.QWidget) -> Optional[str]:
        return self._get_state_key(widget, prefix=self._SAVED_DEFAULTS_PREFIX)

    def _stored_default_key(self, widget: QtWidgets.QWidget) -> Optional[str]:
        """*widget*'s saved-default key when one is stored, else ``None``."""
        key = self._saved_default_key(widget)
        if key and self._read_stored(key, widget) is not self._NO_VALUE:
            return key
        return None

    # Dynamic (C++) property under which a captured default is mirrored onto the
    # widget's QObject. ``_defaults`` is keyed by the Python *wrapper*; a dynamic
    # property lives on the underlying C++ object and so survives a wrapper swap
    # (an option-box wrap or deferred-widget revive re-resolves the same widget
    # to a NEW wrapper). See :meth:`capture_default`.
    _DEFAULT_PROP = "_uitk_captured_default"
    # Types a Qt dynamic property round-trips losslessly. A default outside this
    # set (e.g. an arbitrary combo ``itemData`` object) is kept only in
    # ``_defaults`` and simply forgoes the cross-wrapper guarantee — acceptable,
    # as the reset-after-revive bug this guards is a value-widget (spin box)
    # concern, and combos persist by stable identity anyway (``restore_by``).
    _PROP_SAFE_TYPES = (bool, int, float, str)

    def _read_default_property(self, widget: QtWidgets.QWidget) -> Any:
        """Return the widget's mirrored-default value, or ``None`` if none was set.

        Only simple, non-``None`` values are ever mirrored (see
        :meth:`_mirror_default_property`), so a ``None`` read unambiguously means
        "no mirror" — no need to enumerate ``dynamicPropertyNames`` to tell an
        absent property from one set to ``None``.
        """
        try:
            return widget.property(self._DEFAULT_PROP)
        except (RuntimeError, AttributeError):
            return None

    def _mirror_default_property(self, widget: QtWidgets.QWidget, value: Any) -> None:
        """Mirror a captured default onto the widget's C++ object so it outlives
        a Python-wrapper swap. Only simple, QVariant-round-trippable types."""
        if isinstance(value, self._PROP_SAFE_TYPES):
            try:
                widget.setProperty(self._DEFAULT_PROP, value)
            except (RuntimeError, AttributeError):
                pass

    def capture_default(self, widget: QtWidgets.QWidget) -> None:
        """Capture the current widget value as its default.

        This should be called early during widget registration, before any
        init methods or state restoration that might modify the value.
        Only captures for widgets with restore_state=True.

        A widget re-registered under a NEW Python wrapper (an option-box wrap —
        e.g. ``add_reset_buttons`` — or a deferred-widget revive re-resolves the
        same C++ widget to a fresh wrapper) is absent from the wrapper-keyed
        ``_defaults`` even though its ``.ui`` default was already captured under
        the prior wrapper. By the time that re-registration runs, the widget's
        state has typically been RESTORED, so capturing the live value here would
        store the *persisted* value as the "default" — the bug where a per-field
        reset restores the session value instead of the default. The first
        (pre-restore) capture mirrors the default onto a C++ dynamic property,
        which survives the wrapper swap; re-adopt it rather than re-capturing a
        post-restore value.
        """
        if not getattr(widget, "restore_state", False):
            return
        if widget in self._defaults:
            return
        mirrored = self._read_default_property(widget)
        if mirrored is not None:
            self._defaults[widget] = mirrored
            return
        value = self._get_current_value(widget)
        if value is not None:
            self._defaults[widget] = value
            self._mirror_default_property(widget, value)
            self.logger.debug(f"Captured default for {widget.objectName()}: {value}")

    def set_default(self, widget: QtWidgets.QWidget, value: Any) -> None:
        """Explicitly set a widget's default value.

        Use this in init methods to override the .ui file default with a
        post-initialization default value.

        Parameters:
            widget: The widget to set the default for.
            value: The value to use as the default.
        """
        self._defaults[widget] = value
        # Mirror onto the C++ object too, so the explicit default (like a
        # captured one) survives a later wrapper swap — see capture_default.
        self._mirror_default_property(widget, value)
        self.logger.debug(f"Set explicit default for {widget.objectName()}: {value}")

    # ---- custom key/value persistence ------------------------------------

    def save_custom(self, key: str, value: Any) -> None:
        """Persist an arbitrary key/value pair through QSettings.

        Use this for non-widget data that needs to survive between sessions
        (e.g. splitter sizes, column widths, last-used paths).

        Values are JSON-encoded when they are lists, dicts, or tuples.
        Primitive types (int, float, str, bool) are stored directly.
        """
        if self._save_suppressed:
            return
        stored = self._coerce_for_store(value)
        if stored is self._UNSUPPORTED:
            self.logger.debug(f"Unsupported type for custom key {key}: {type(value)}")
            return
        self.qsettings.setValue(f"{self._CUSTOM_PREFIX}{key}", stored)

    def load_custom(self, key: str, default: Any = None) -> Any:
        """Retrieve a previously stored custom key/value pair.

        Returns *default* if the key has never been set.
        """
        if self._store_encodes:
            # SettingsManager.value() already decodes stored values and
            # returns the default verbatim on a missing key; decoding again
            # would mangle strings like "1.10" a second time.
            return self.qsettings.value(f"{self._CUSTOM_PREFIX}{key}", default)
        decoded = SettingsManager.decode_stored_value(
            self.qsettings.value(f"{self._CUSTOM_PREFIX}{key}")
        )
        return default if decoded is None else decoded

    def clear_custom(self, key: str) -> None:
        """Remove a single custom key from storage."""
        self.qsettings.remove(f"{self._CUSTOM_PREFIX}{key}")


# -----------------------------------------------------------------------------

if __name__ == "__main__":
    ...


# -----------------------------------------------------------------------------
# Notes
# -----------------------------------------------------------------------------

"""
Refactoring Notes:
==================
This StateManager has been refactored to use WidgetValueManager for all value operations.

Removed methods (now handled by WidgetValueManager):
- _set_numeric_value() -> WidgetValueManager.set_value_by_signal()
- _set_index_value() -> WidgetValueManager.set_value_by_signal()  
- _set_boolean_value() -> WidgetValueManager.set_value_by_signal()
- _set_check_state() -> WidgetValueManager.set_value_by_signal()
- Complex apply() method -> Simplified to use WidgetValueManager
- Signal-based getter dict -> WidgetValueManager.get_value_by_signal()

Benefits:
- Eliminated ~50 lines of duplicate code
- Improved error handling and type conversion
- Consistent behavior with other value management systems
- Single source of truth for widget value operations
"""
