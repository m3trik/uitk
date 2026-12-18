# !/usr/bin/python
# coding=utf-8
"""The unified shortcut editor: every binding in a Switchboard's registry.

:class:`ShortcutEditor` lists, filters and edits the bindings (UI slots and
UI-less commands) with presets and import/export. A binding registered
``protect=`` / ``guard=`` is vetted on every change (an edit, a reset, Reset to
Defaults, a preset): refused with the reason, or warned and confirmed. A
binding registered with ``choices`` (the menu a marking-menu chord opens) is
picked from a dropdown on its action. Two parts of the class live beside it:
``_action_cells`` (the Scope / Reset icon cells and the scope vocabulary) and
``_collision_checks`` (the checker registry and the conflict prompt).
"""

import html
from typing import Callable, List, Optional

import pythontk as ptk
from qtpy import QtCore, QtGui, QtWidgets

from uitk.managers.shortcut_manager import ShortcutManager
from uitk.themes.style_sheet import StyleSheet
from uitk.widgets.comboBox import ComboBox
from uitk.widgets.delegates.centered_icon import CenteredIconActionDelegate
from uitk.widgets.delegates.choice_capture import BorderedChoiceCaptureDelegate
from uitk.widgets.delegates.row_selection import RowSelectionBorderDelegate
from uitk.widgets.delegates.shortcut_capture import ShortcutCaptureDelegate
from uitk.widgets.editors.editor_panel import EditorPanel
from uitk.widgets.messageBox import MessageBox
from uitk.widgets.optionBox.options.filter import FilterOption, NEGATE_PREFIX
from uitk.widgets.optionBox.options.toggle import ToggleOption
from uitk.widgets.pushButton import PushButton
from uitk.widgets.separator import Separator
from ._action_cells import _ActionCellsMixin
from ._collision_checks import _CollisionChecksMixin

# The end-user scope vocabulary lives with the scope cell that shows it; it is
# re-exported here, where it has always been read from.
from ._action_cells import SCOPE_ICONS as SCOPE_ICONS
from ._action_cells import SCOPE_LABELS as SCOPE_LABELS
from ._action_cells import SCOPE_TOOLTIPS as SCOPE_TOOLTIPS
from ._action_cells import USER_SCOPES as USER_SCOPES

# Qt-free since it moved to its own module; the old path keeps resolving.
from uitk.widgets.editors.shortcut_editor.collision_conflict import (
    CollisionConflict as CollisionConflict,
)


# Palette for the per-row rich-text hover card (see _binding_tooltip).
_TT_MUTED = "#9E9E9E"  # description + the "Shortcut" label
_TT_KEY = "#8FD0FF"  # the bound key itself — an accent that reads at a glance


class ShortcutEditor(_ActionCellsMixin, _CollisionChecksMixin, EditorPanel):
    """UI for editing global shortcuts with preset support.

    Presets capture all user-customized shortcut bindings across every
    loaded UI in a single JSON file so a named snapshot can be saved,
    restored, renamed, or deleted.
    """

    # UI-less commands (Switchboard.register_command) are listed under a
    # pseudo-UI: ``_COMMANDS_LABEL`` is its combobox item; ``_COMMAND_UI`` is
    # the sentinel stored on a command row's Action item (in place of a real UI
    # name) so the edit/reset/scope/collision handlers route through
    # ``set_command_shortcut`` instead of a UI. The color-coded tag marks
    # command rows where the UI is normally shown.
    _COMMANDS_LABEL = "⌘ Commands"
    _COMMAND_UI = "\x00command"
    _COMMAND_TAG = "⌘ global"
    _COMMAND_TAG_COLOR = "#42A5F5"

    # A second special combobox entry (not a real UI): a cross-cutting view of
    # every action that currently has a shortcut assigned, across all UIs +
    # commands — the quick "what have I bound?" filter. Special entries sort to
    # the top of the combo and are accent-colored to set them apart from the
    # plain UI names beneath them.
    _ASSIGNED_LABEL = "★ Assigned"

    # Table columns. Named so the layout (and per-launch column customization
    # via :meth:`set_columns_hidden`) reads by intent, not magic index. The UI
    # column is shown only in 'show all'; any column may be hidden by a caller
    # launching a focused editor (e.g. a manager view hides Description).
    COL_ACTION = 0
    COL_SHORTCUT = 1
    COL_SCOPE = 2
    COL_RESET = 3
    COL_DESCRIPTION = 4
    COL_UI = 5
    COLUMN_COUNT = 6

    # Custom item-data roles for the icon action cells (Scope / Reset). The Scope
    # cell stores its current scope so an edit reads it back; both store a
    # click-action descriptor (a dict) — or ``None`` when the cell is a fixed /
    # disabled badge — consumed by :meth:`_on_action_cell_clicked`. Reading state
    # off the item (rather than a cell-widget button) lets the cells render as
    # centered, color-coded icons via :class:`CenteredIconActionDelegate`.
    _SCOPE_ROLE = QtCore.Qt.UserRole + 1
    _ACTION_ROLE = QtCore.Qt.UserRole + 2
    # A choice row's ``[(value, label), ...]``, on its Action item.
    _CHOICES_ROLE = QtCore.Qt.UserRole + 3
    # The row's method name, on its Action item (its tooltip is for people).
    _METHOD_ROLE = QtCore.Qt.UserRole + 4
    # A choice row's current value, on its Action item: the list writes a pick
    # into the cell's text before the editor applies it, so the text is no
    # record of what the binding holds.
    _VALUE_ROLE = QtCore.Qt.UserRole + 5
    # Behind a cell a double-click edits: a slightly darker well, as an input
    # field is drawn, on any theme; a fixed cell keeps the table's color, and
    # both keep full-contrast text (grayed text read as disabled).
    _EDITABLE_SHADE = QtGui.QColor(0, 0, 0, 45)

    # Single source for the table row height. The icon-only Scope/Reset columns
    # are sized to this same value and their icons are painted centered, so the
    # cell stays a tidy square — change this one value and the row, the two
    # columns, and the icons all scale together.
    ROW_HEIGHT = 22
    # Icon edge for the Scope/Reset action cells (and the table's decoration
    # size). Leaves a few px of breathing room inside the square row.
    ACTION_ICON_SIZE = 14
    # Shared fixed height for the editor's header widgets — the UI combo, the
    # filter field, and the header menu controls (show-hidden checkbox, preset
    # combo). Matches the height the other editors' headers use and the header
    # menu's own item height, so everything in the header band lines up.
    HEADER_WIDGET_HEIGHT = 20
    # Scope + Reset are icon-only columns (a square toggle / undo button), so
    # their headers are left blank — the icons and per-control tooltips carry
    # the meaning, and a text title would only crowd the narrow fixed columns.
    _COLUMN_LABELS = ("Action", "Shortcut", "", "", "Description", "UI")
    #: A focused launch's window title, by ``focus`` -- the name the launcher
    #: lists it under (``sb.editors``' ``"marking_menu_shortcuts"``): the
    #: commands view holds the marking menu's key and chords and the
    #: navigation commands.
    _TITLES = {"commands": "Marking Menu Shortcuts"}
    #: Columns a focused launch hides while showing its focus: the commands
    #: are application-scoped, their description rides the hover card, and
    #: none has a UI.
    _FOCUS_HIDDEN_COLUMNS = {"commands": (COL_SCOPE, COL_DESCRIPTION, COL_UI)}
    #: What Reset to Defaults covers: the rows shown (the filter applies) or
    #: the whole view.
    RESET_SCOPES = ("shown", "view")

    def __init__(self, switchboard, parent=None, focus=None, show_all_toggle=True):
        # A facade launch may re-brand the window (e.g. the Macro Manager) via
        # plain attributes; a real Switchboard carries neither, so the defaults
        # keep that path byte-for-byte unchanged.
        facade_title = getattr(switchboard, "editor_title", None)
        super().__init__(
            title=facade_title or self._TITLES.get(focus, "Shortcut Editor"),
            status_text=getattr(switchboard, "editor_status_text", None)
            or "Customize keyboard shortcuts.",
            parent=parent,
        )
        if facade_title:
            # The header label elides; carry the full name on the OS window /
            # taskbar too (mirrors ShortcutManager.show_editor's setWindowTitle).
            self.setWindowTitle(facade_title)
        self.sb = switchboard
        self.resize(600, 600)
        # Focused launch (e.g. ``focus="commands"`` → the marking-menu
        # shortcuts): pin a view + hide the UI selector, applied in
        # ``refresh_ui_list`` / the column config below. Its show-all toggle
        # (``show_all_toggle``, on by default) lists every shortcut instead.
        self._focus = focus
        # Manager mode: the editor is rendering a standalone
        # ``ShortcutManager`` (via :class:`ManagerSwitchboardFacade`) rather than
        # a real Switchboard — there are no UIs, commands or presets, and each
        # binding's scope is fixed by its owner widget. The single unified editor
        # serves both; the facade flag drives the few mode-specific skips
        # (preset row, special combo views) so the real-Switchboard path stays
        # byte-for-byte unchanged.
        self._manager_mode = bool(getattr(switchboard, "_is_manager_facade", False))
        # Columns hidden for this launch (see :meth:`set_columns_hidden`). The UI
        # column is managed separately by the show-all toggle and is not tracked
        # here.
        self._hidden_columns: set = set()
        # What the last preset import left unchanged, and why ("" for nothing).
        self._import_kept = ""

        # Session settings for the filter row (text / enabled). Branch so keys
        # don't collide with other editors sharing the store.
        self._settings = self.sb.settings.branch("shortcut_editor")
        self._migrate_legacy_settings_branch()
        # Remember a user-adjusted window size / position across sessions.
        # Keyed by launch variant so the full editor and the focused
        # "commands" panel — which share this settings branch — don't clobber
        # each other's size. (The constructor's resize(600, 600) above stays
        # the first-run default; a saved size overrides it on show.)
        self.persist_geometry(
            self._settings, key=f"window_geometry.{self._focus or 'main'}"
        )
        # A facade may prefer opening on the flat all-groups view (e.g. macro
        # categories); a persisted user choice still wins over that default.
        self._show_all = bool(
            self._settings.value(
                "show_all", getattr(switchboard, "default_show_all", False)
            )
        )
        if self._focus:
            # A focused launch opens on its focus every time: its show-all toggle
            # is a look around, never the full editor's saved preference.
            self._show_all = False
        # Hidden bindings (registered ``hidden=True`` or hidden post-hoc via
        # ``set_binding_hidden``) are omitted from every view unless this is on.
        # They remain in the registry — collision detection always sees them.
        self._show_hidden = bool(self._settings.value("show_hidden", False))
        # Drop UIs with nothing to show from the target combobox — the ones that
        # would only render the "No shortcuts defined for this UI." placeholder.
        # A view filter only: the hidden names stay in ``_registered_ui_names``,
        # so the show-all / assigned gathers, the preset export and the collision
        # scan are untouched.
        self._hide_empty_uis = bool(self._settings.value("hide_empty_uis", False))
        if self._focus:
            # The checkbox is skipped in a focused launch (single locked combo
            # entry), so a persisted True would be a filter with no way back.
            self._hide_empty_uis = False

        # UI selection. A uitk ComboBox carries the "Target UI:" label as a
        # display-only prefix on the current item, so there's no separate
        # QLabel and the prefix never appears in the dropdown (item text/data
        # stay clean — selection logic still reads currentText()).
        self.cmb_ui = ComboBox()
        self.cmb_ui.setObjectName("cmb_target_ui")
        self.cmb_ui.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
        # A facade whose groups aren't UIs may re-label the selector (e.g.
        # "Category:"); ``None`` keeps the Switchboard default.
        combo_prefix = getattr(switchboard, "ui_combo_prefix", None)
        if combo_prefix is None:
            combo_prefix = "Target UI:  "
        self.cmb_ui.current_text_prefix = "" if self._focus else combo_prefix
        self.cmb_ui.currentTextChanged.connect(self.populate)
        # Option-box toggle: switch between filtering by the selected UI (or a
        # focused launch's focus) and listing every shortcut at once (see
        # _add_show_all_toggle). A caller may leave it out.
        self._show_all_toggle = None
        if show_all_toggle:
            self._add_show_all_toggle()
        self.cmb_ui.setEnabled(not self._show_all)
        self.body_layout.addWidget(self.cmb_ui)

        # Filter row — a shared filter LineEdit whose option-box carries a
        # filter on/off toggle (silence the query without clearing the text),
        # mirroring the UI browser. Matches hide non-matching rows in place
        # (cheap) rather than rebuilding the table.
        self.le_filter = self.sb.registered_widgets.LineEdit()
        self.le_filter.setObjectName("le_shortcut_filter")
        self.le_filter.setPlaceholderText(
            "Filter actions (exact; * for substring; ! excludes)"
        )
        self.le_filter.setToolTip(
            "Filter the shortcut list by action name / description.\n"
            "\n"
            "• Multi-term: separate terms with commas; any matching term\n"
            "  keeps the row.\n"
            "• Matching is exact unless you add wildcards:\n"
            "    *  any sequence (*move* = contains)   ?  any single char\n"
            "    [seq]  any character in the set.\n"
            "• Prefix a term with ! to exclude it, e.g.  *move*, !*mirror*\n"
            "  keeps rows containing 'move' but drops any containing 'mirror'.\n"
            "• Click the filter icon to toggle filtering on/off without\n"
            "  clearing the text."
        )
        self.le_filter.option_box.set_filter(
            settings=self._settings,
            text_key="filter.text",
            on_changed=self._apply_filter,
            enabled_key="filter.enabled",
            on_toggled=lambda _on: self._apply_filter(),
        )
        self._filter = self.le_filter.option_box.find_option(FilterOption)
        self.le_filter.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
        self.body_layout.addWidget(self.le_filter)

        # Collision checkers — registered by host (tentacle/mayatk) to detect
        # external conflicts (Maya hotkey sets, etc.). Built-in internal
        # checker is registered below.
        self._collision_checkers: List[Callable] = []
        self.add_collision_checker(self._builtin_internal_collision_checker)

        # Table
        self.table = QtWidgets.QTableWidget()
        # The UI column is shown only in 'show all' mode (see _set_show_all).
        self.table.setColumnCount(self.COLUMN_COUNT)
        column_labels = list(self._COLUMN_LABELS)
        # A facade whose groups aren't UIs re-labels the UI column to match
        # (e.g. "Category"); ``None`` keeps the Switchboard default.
        ui_column_label = getattr(switchboard, "ui_column_label", None)
        if ui_column_label:
            column_labels[self.COL_UI] = ui_column_label
        self.table.setHorizontalHeaderLabels(column_labels)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        # The themed ``QHeaderView::section { padding: 4px }`` pushes the default
        # minimum section size up (~30px), which would clamp the icon columns'
        # ``setColumnWidth(ROW_HEIGHT)``. Lower the floor so their fixed widths
        # are honored exactly (mirrors ``TableActions._apply_sizing``).
        header.setMinimumSectionSize(self.ROW_HEIGHT)
        header.setSectionResizeMode(
            self.COL_ACTION, QtWidgets.QHeaderView.ResizeToContents
        )
        # Shortcut column is fixed at a width sized to the longest sequence
        # users realistically bind (full modifier chord + a long key name) so
        # it stops eating the slack a Stretch column would — the Description
        # column (also Stretch, below) absorbs that space instead. The actual
        # sequence text is short and centered; the full binding + description
        # are surfaced on hover via the per-row tooltips in ``_build_row``.
        header.setSectionResizeMode(self.COL_SHORTCUT, QtWidgets.QHeaderView.Fixed)
        self._size_shortcut_column()
        # Scope and Reset are fixed-width square cells (== ROW_HEIGHT) holding a
        # centered icon; Reset sits between Scope and Description, which (Stretch)
        # absorbs the remaining horizontal space.
        header.setSectionResizeMode(self.COL_SCOPE, QtWidgets.QHeaderView.Fixed)
        self.table.setColumnWidth(self.COL_SCOPE, self.ROW_HEIGHT)
        header.setSectionResizeMode(self.COL_RESET, QtWidgets.QHeaderView.Fixed)
        self.table.setColumnWidth(self.COL_RESET, self.ROW_HEIGHT)
        header.setSectionResizeMode(self.COL_DESCRIPTION, QtWidgets.QHeaderView.Stretch)
        # UI column — sized to its content, revealed only in 'show all' mode.
        header.setSectionResizeMode(self.COL_UI, QtWidgets.QHeaderView.ResizeToContents)
        self.table.setColumnHidden(self.COL_UI, not self._show_all)
        self.table.verticalHeader().setVisible(False)
        # Match the UI Browser table's row height for a consistent look. The
        # Scope/Reset columns are sized to this same value (square icon cells).
        self.table.verticalHeader().setDefaultSectionSize(self.ROW_HEIGHT)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        # Explicit double-click only: the default triggers include
        # AnyKeyPressed/EditKeyPressed, so a stray keystroke on a selected
        # row would open the capture editor and silently rebind the
        # shortcut. install_shortcut_capture opens the editor on double-click
        # regardless of triggers.
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        # SelectRows + the global QSS per-cell ``:selected`` border would
        # draw inner seams between adjacent cells of a selected row; the
        # row-spanning delegate paints one continuous outline instead.
        # Decoration size for the Scope/Reset icon cells (the delegate reads
        # ``option.decorationSize`` to size the centered pixmap).
        self.table.setIconSize(
            QtCore.QSize(self.ACTION_ICON_SIZE, self.ACTION_ICON_SIZE)
        )
        self.table.setItemDelegate(RowSelectionBorderDelegate(self.table))
        # Scope and Reset render as centered, color-coded item icons (not cell-
        # widget buttons) via CenteredIconActionDelegate — the icon is painted
        # centered in the cell, so the themed ``::item`` horizontal padding can't
        # offset/clip it and no per-view padding override is needed (which would
        # have stripped the text columns' breathing room). Clicks dispatch through
        # the table's cellClicked signal (see _on_action_cell_clicked).
        self._icon_action_delegate = CenteredIconActionDelegate(self.table)
        self.table.setItemDelegateForColumn(self.COL_SCOPE, self._icon_action_delegate)
        self.table.setItemDelegateForColumn(self.COL_RESET, self._icon_action_delegate)
        self.table.cellClicked.connect(self._on_action_cell_clicked)
        # The Shortcut column (1) is edited in-cell: double-click opens a
        # key-capture editor instead of a modal dialog. ``bordered`` keeps
        # the row-spanning selection outline on that column.
        ShortcutCaptureDelegate.install_shortcut_capture(
            self.table,
            self.COL_SHORTCUT,
            lambda row, _col, seq: self._apply_shortcut(row, seq),
            bordered=True,
        )
        # A choice row (the menu a chord opens) is edited on its action: a
        # double-click anywhere on it opens a dropdown of its choices there.
        self._choice_delegate = BorderedChoiceCaptureDelegate(
            self.table, editable=False
        )
        self.table.setItemDelegateForColumn(self.COL_ACTION, self._choice_delegate)
        self._choice_delegate.captured.connect(
            lambda row, _col, label: self._apply_choice(row, label)
        )
        self.table.cellDoubleClicked.connect(self._open_choice)
        self.body_layout.addWidget(self.table, 1)
        # A focused launch drops the columns that don't apply to its focus while
        # it shows it (_FOCUS_HIDDEN_COLUMNS); per-launch customization (e.g. a
        # focused manager view hides Description) rides on top.
        self._apply_hidden_columns()

        # Header menu: titled View / Presets sections (presets at the bottom).
        # Built after the table so the preset row's dirty-check has everything it
        # needs, and once so section order is explicit.
        self._build_header_menu()

        # Body layout spacing (2px) is set by EditorPanel; tighten every
        # nested control row (preset row, ui_layout) to 1px for density.
        self.tighten_sublayouts(1)

        self.refresh_ui_list()

    def _migrate_legacy_settings_branch(self) -> None:
        """Carry this editor's persisted UI prefs (filter text/toggle, show-all)
        from the pre-rename ``hotkey_editor`` settings branch into the current
        ``shortcut_editor`` branch, once.

        No-op once the new branch holds any key (so a later edit is never
        clobbered) or when there's nothing legacy to copy. Part of the
        hotkey->shortcut rename; safe to drop once no user carries the old
        branch.
        """
        new = self._settings
        if new.keys():
            return
        old = self.sb.settings.branch("hotkey_editor")
        for key in old.keys():
            new.setValue(key, old.value(key))

    # ------------------------------------------------------------------
    # Preset hooks
    # ------------------------------------------------------------------

    def _facade_preset_config(self) -> Optional[dict]:
        """A facade's opt-in preset config, or ``None`` (real Switchboard /
        preset-less facade). See :class:`RegistrySwitchboardFacade`."""
        return getattr(self.sb, "preset_config", None) if self._manager_mode else None

    def export_preset_data(self):
        cfg = self._facade_preset_config()
        if cfg:
            return cfg["value_provider"]()
        return self.export_shortcuts()

    def import_preset_data(self, data):
        cfg = self._facade_preset_config()
        if cfg:
            cfg["value_applier"](data)
            self.populate()
            return
        self.import_shortcuts(data)
        self.populate()
        # Said after populate(), which resets the footer to the row count.
        if self._import_kept:
            self.footer.setStatusText(
                f"Preset applied. {self._import_kept}", level="warning"
            )

    # ------------------------------------------------------------------
    # Shortcut export / import
    # ------------------------------------------------------------------

    def export_shortcuts(self, loaded_only: bool = False) -> dict:
        """Export all user-customized shortcuts across loaded UIs.

        Each binding exports as ``{"seq": str, "scope": str}``. The legacy
        string-only shape (``method_name: sequence``) remains supported on
        import for back-compat with older presets.

        Parameters:
            loaded_only: When True, read only UIs already instantiated this
                session (``peek``, never ``get_ui``) — an unbuilt UI has no
                live edits to capture. Used for the cheap dirty-check
                (:attr:`PresetManager.modified_value_provider`); save passes
                False so the preset is a complete snapshot of every UI.

        Returns:
            ``{ui_name: {method_name: {"seq": str, "scope": str}, ...}, ...}``
        """
        data: dict = {}
        for ui_name in self._registered_ui_names():
            target_ui = (
                self.sb.loaded_ui.peek(ui_name)
                if loaded_only
                else self.sb.get_ui(ui_name)
            )
            if not target_ui:
                continue
            registry = self.sb.get_shortcut_registry(target_ui)
            if not registry:
                continue
            ui_data: dict = {}
            for entry in registry:
                current = entry.get("current") or ""
                scope = entry.get("current_scope", "window")
                ui_data[entry["method"]] = {"seq": current, "scope": scope}
            if ui_data:
                data[ui_name] = ui_data

        # UI-less commands are always available (no build needed), so they're
        # captured regardless of loaded_only — under the _COMMAND_UI key so
        # import_shortcuts routes them back through set_command_shortcut.
        cmd_data = {
            e["method"]: {
                "seq": e.get("current") or "",
                "scope": e.get("current_scope", "application"),
            }
            for e in self._command_entries()
        }
        if cmd_data:
            data[self._COMMAND_UI] = cmd_data
        return data

    def import_shortcuts(self, data: dict) -> int:
        """Bulk-apply shortcut bindings from a preset dict.

        Accepts both the new ``{"seq": ..., "scope": ...}`` shape and the
        legacy string shape where the value is the sequence directly.

        Args:
            data: ``{ui_name: {method_name: binding, ...}, ...}``
                where ``binding`` is either a string (legacy) or
                ``{"seq": str, "scope": str}`` (current).

        A binding a protection blocks is skipped (it may be retried after the
        others, whose values it can depend on); a ``warn`` one is asked about
        once. What was skipped, and why, is left on ``_import_kept``.

        Returns:
            Number of shortcuts updated.
        """
        changes = []
        for ui_name, bindings in data.items():
            if not isinstance(bindings, dict):
                continue
            is_command = ui_name == self._COMMAND_UI
            if not is_command and not self.sb.get_ui(ui_name):
                continue
            for method_name, binding in bindings.items():
                if isinstance(binding, dict):
                    sequence = binding.get("seq", "")
                    scope = binding.get("scope")
                else:
                    sequence = binding or ""
                    scope = None  # legacy: preserve decorator default scope
                changes.append(
                    (
                        ui_name,
                        method_name,
                        sequence,
                        scope,
                        self._binding_label(ui_name, method_name),
                    )
                )
        kept, self._import_kept = self._settle_blocked(
            self._apply_in_passes(changes)
        )
        return len(changes) - kept

    # ------------------------------------------------------------------
    # Show / refresh
    # ------------------------------------------------------------------

    def showEvent(self, event):
        """Refresh data each time the editor is shown; a focused launch reopens
        on its focus (restoring a minimized window keeps the view)."""
        if (
            self._focus
            and self._show_all
            and not event.spontaneous()
            and self._show_all_toggle is not None
        ):
            self._show_all_toggle.set_on(True, emit=False)
            self._set_show_all(False, refresh=False)
        super().showEvent(event)
        # Re-measure the Shortcut column against the now-themed font.
        self._size_shortcut_column()
        self._refresh_ui_list_preserving_selection()

    def _refresh_ui_list_preserving_selection(self) -> None:
        """Rebuild the UI combobox, keeping the current selection when it survives.

        Shared by ``showEvent`` and the view toggles that can change *which* UIs
        the combo lists (see :meth:`_set_hide_empty_uis`): a dropped selection
        falls back to whatever ``refresh_ui_list`` defaults to.
        """
        # Preserve current selection if possible
        current_ui = self.cmb_ui.currentText()
        self.refresh_ui_list()
        # Restore selection
        idx = self.cmb_ui.findText(current_ui)
        if idx >= 0:
            self.cmb_ui.setCurrentIndex(idx)
        # Always repopulate table with fresh shortcut data
        self.populate()

    def refresh_ui_list(self):
        """Populate the UI combobox: special views first, then the listed UIs.

        Lists the registered UI names (``sb.ui_names()``) without
        instantiating any widgets — the actual UI is built only when the user
        selects it (see ``populate``). The cross-cutting special views (Assigned,
        Commands) sort to the top and are accent-colored; the initial *selection*
        still lands on the first real UI so the editor opens on a concrete UI,
        not a filtered view. Which real UIs are listed is
        :meth:`_combo_ui_names`' call (the 'Hide empty UIs' option).
        """
        self.cmb_ui.clear()

        if self._focus == "commands":
            # Focused launch: the combo is a single, locked entry (⌘ Commands) —
            # not a UI switcher. Populate just that (no other UIs, no show-all
            # option), so there's nothing to switch and no orphaned option-box
            # overlay: the combo stays visible, stripped to the one view at hand.
            specials = [
                (self._COMMANDS_LABEL, "The global (UI-less) command triggers.")
            ]
            self.cmb_ui.addItem(self._COMMANDS_LABEL)
            self._style_special_items(specials)
            self.cmb_ui.blockSignals(True)
            self.cmb_ui.setCurrentIndex(0)
            self.cmb_ui.blockSignals(False)
            self.populate()
            return

        real_names = self._combo_ui_names()
        specials = self._special_entries(real_names)
        labels = [label for label, _tip in specials] + real_names
        self.cmb_ui.addItems(labels)
        self._style_special_items(specials)

        if not labels:
            # Let populate() paint the reason (it owns the table's empty
            # states); clearing an already-empty combo emits nothing, so it
            # would not otherwise run.
            self.populate()
            return
        # Open on the first real UI (after the specials), falling back to item 0
        # when there are no real UIs (a commands-only host). Block signals across
        # the index move so populate() runs exactly once below (and setting the
        # index to its current value would emit nothing at all).
        default_idx = len(specials) if real_names else 0
        self.cmb_ui.blockSignals(True)
        self.cmb_ui.setCurrentIndex(default_idx)
        self.cmb_ui.blockSignals(False)
        self.populate()

    def _command_entries(self) -> list:
        """Command registry entries, or [] when the switchboard has none."""
        get = getattr(self.sb, "get_command_registry", None)
        return get() if callable(get) else []

    def _entry_visible(self, entry) -> bool:
        """Whether ``entry`` shows in the current view: always when 'Show hidden'
        is on, otherwise only non-hidden entries. The one visibility predicate,
        shared by :meth:`_visible_entries` and :meth:`_gather_all_pairs`."""
        return self._show_hidden or not entry.get("hidden")

    def _visible_entries(self, entries) -> list:
        """Drop ``hidden`` entries unless the 'Show hidden' toggle is on.

        The single visibility chokepoint for the *display* paths (single-UI,
        Commands, show-all, assigned). Deliberately NOT applied in
        :meth:`_registry_for`, which the collision checker shares — a hidden
        binding must still block a colliding assignment even while invisible.
        """
        return [e for e in entries if self._entry_visible(e)]

    def _registered_ui_names(self) -> list:
        """Sorted, de-duplicated legal names of every registered UI.

        Read from ``sb.ui_names()`` (``.ui`` files and UIs built in code) — no
        widget is instantiated. Single source for the show-all/assigned gather,
        the preset export, the internal collision scan, and (through the
        emptiness filter in :meth:`_combo_ui_names`) the combobox list.
        """
        filenames = self.sb.ui_names()
        if self._manager_mode:
            # Facade groups are plain names (e.g. macro categories), not .ui
            # filenames — a group may legitimately contain a dot (Maya's
            # hierarchical runTimeCommand categories), so no extension strip.
            return sorted(set(filenames))
        return sorted(
            set(
                self.sb.convert_to_legal_name(name.rsplit(".", 1)[0])
                for name in filenames
            )
        )

    def _combo_ui_names(self) -> list:
        """The UI names the target combobox lists.

        Every registered UI, minus the ones with nothing to show when the
        'Hide empty UIs' view option is on — a UI whose visible registry is
        empty renders only the "No shortcuts defined for this UI." placeholder,
        so listing it is pure noise for a host with many shortcut-less UIs.

        Emptiness is measured through :meth:`_registry_for` (peek the loaded
        registry, else the static one) so the filter never force-builds a UI.
        That carries the static registry's fidelity caveat: a slot bound to a
        widget created in code at runtime (not declared in the ``.ui``) is
        invisible until that UI is loaded, so such a UI can be filtered out
        while unloaded. Hence the option is opt-in and off by default.
        """
        names = self._registered_ui_names()
        if not self._hide_empty_uis:
            return names
        # ``or []`` mirrors the gather: a provider may answer None for a name
        # it cannot resolve.
        return [n for n in names if self._visible_entries(self._registry_for(n) or [])]

    def _special_entries(self, real_names: list) -> list:
        """The non-UI 'pseudo-UI' combobox entries, shown at the top.

        Returns ``[(label, tooltip), ...]``:
          - 'Assigned' — every action with a shortcut, across all UIs + commands.
          - 'Commands' — the UI-less global commands, when any are registered.

        Empty when the host has neither UIs nor commands (nothing to view).
        """
        if self._manager_mode:
            # A standalone manager has a single binding set — no cross-cutting
            # 'Assigned' / 'Commands' pseudo-UIs to switch between.
            return []
        has_commands = bool(self._command_entries())
        entries = []
        if real_names or has_commands:
            entries.append(
                (
                    self._ASSIGNED_LABEL,
                    "Show only actions that have a shortcut assigned: "
                    "across every UI and command.",
                )
            )
        if has_commands:
            entries.append(
                (
                    self._COMMANDS_LABEL,
                    "Show the global commands (not tied to any UI).",
                )
            )
        return entries

    def _style_special_items(self, specials: list) -> None:
        """Accent-color the leading special combo entries + attach their tooltips.

        Sets them apart from the plain UI names beneath them: the icon prefix
        (★ / ⌘) already differentiates, and the color reinforces it in the
        dropdown. Tints the text via ``ForegroundRole`` (keeps the themed font,
        unlike a full ``FontRole`` override).
        """
        brush = QtGui.QBrush(QtGui.QColor(self._COMMAND_TAG_COLOR))
        for i, (_label, tooltip) in enumerate(specials):
            self.cmb_ui.setItemData(i, brush, QtCore.Qt.ForegroundRole)
            if tooltip:
                self.cmb_ui.setItemData(i, tooltip, QtCore.Qt.ToolTipRole)

    def populate(self):
        """Populate the table with shortcuts for the selected UI.

        Loads the UI on demand if it hasn't been instantiated yet —
        ``peek`` first to skip work when already loaded, otherwise
        ``get_ui`` to build it. Loading a single UI on explicit user
        selection is safe; the host-shutdown crash only manifests when
        force-instantiating every registered UI at once (which is why
        ``refresh_ui_list`` does not).
        """
        self._refresh_reset_label()
        if self._show_all:
            self._populate_all()
            return

        ui_name = self.cmb_ui.currentText()
        if ui_name == self._ASSIGNED_LABEL:
            self._populate_assigned()
            return
        if ui_name == self._COMMANDS_LABEL:
            self._populate_commands()
            return

        self.table.setRowCount(0)
        # The UI column is hidden in the single-UI view; re-assert it in case
        # the Commands view (which reveals it) was shown just before.
        self.table.setColumnHidden(self.COL_UI, not self._show_all)
        if not ui_name:
            # Nothing selectable: the host registered no UIs, or 'Hide empty
            # UIs' dropped them all. Name the cause — a silent blank table
            # reads as a broken editor, and the filter is undone in the menu.
            self._show_message_row(
                "No UIs with shortcuts: turn off 'Hide empty UIs' to list them all."
                if self._hide_empty_uis
                else "No UIs registered.",
                status="0 UIs",
            )
            return

        target_ui = self.sb.loaded_ui.peek(ui_name) or self.sb.get_ui(ui_name)
        if target_ui is None:
            self._show_message_row(
                f"Could not load UI '{ui_name}'.",
                status=f"Could not load '{ui_name}'.",
            )
            return

        registry = self._visible_entries(self.sb.get_shortcut_registry(target_ui))

        # Clear any previous span
        self.table.setSpan(0, 0, 1, 1)

        if not registry:
            self._show_message_row(
                "No shortcuts defined for this UI.", status="0 shortcuts"
            )
            return

        self.table.setRowCount(len(registry))
        modified = self._modified_count(registry)
        status = f"{len(registry)} shortcuts"
        if modified:
            status += f" ({modified} customized)"
        self._set_status(status)

        for i, entry in enumerate(registry):
            self._build_row(i, ui_name, entry)

        # Re-apply the active text filter to the freshly built rows so a UI
        # switch keeps the user's filter in effect.
        self._apply_filter()

    def _registry_for(self, ui_name: str) -> list:
        """Shortcut-registry entries for ``ui_name`` without ever building it:
        the authoritative live registry when the UI is loaded, else the
        no-build static registry (``.ui`` XML + persisted settings).

        Single source for the loaded-vs-static decision, shared by the
        'show all' / 'assigned' gather and the internal collision checker —
        both must stay force-build-free (building every registered UI was the
        host-shutdown crash / native-menu MEL re-run).
        """
        loaded = self.sb.loaded_ui.peek(ui_name)
        if loaded is not None:
            return self.sb.get_shortcut_registry(loaded)
        return self.sb.get_static_shortcut_registry(ui_name)

    def _gather_all_pairs(self) -> list:
        """``(ui_name, entry)`` for every registered UI's slots + UI-less commands.

        A row's UI is instantiated only when its binding is edited — the gather
        itself never force-builds (see :meth:`_registry_for`). Shared by the
        'show all' and 'assigned' views.
        """
        pairs = []  # (ui_name, entry)
        for name in self._registered_ui_names():
            pairs.extend((name, e) for e in (self._registry_for(name) or []))
        # UI-less commands round out the list, tagged via _build_row.
        pairs.extend((self._COMMAND_UI, e) for e in self._command_entries())
        # Honor the 'Show hidden' toggle for these cross-cutting views too.
        return [(n, e) for (n, e) in pairs if self._entry_visible(e)]

    def _populate_all(self):
        """List slots for *every* registered UI at once (plus commands)."""
        self._populate_pairs(
            self._gather_all_pairs(),
            empty_message="No shortcuts found.",
            status_noun="shortcuts",
        )

    def _populate_assigned(self):
        """List only actions that currently have a shortcut, across all UIs +
        commands — the 'Assigned' cross-cutting view."""
        assigned = [
            (name, entry)
            for name, entry in self._gather_all_pairs()
            if entry.get("current")
        ]
        self._populate_pairs(
            assigned,
            empty_message="No shortcuts assigned yet.",
            status_noun="assigned shortcuts",
        )

    def _populate_pairs(self, pairs, *, empty_message: str, status_noun: str) -> None:
        """Render a flat ``(ui_name, entry)`` list spanning many UIs.

        Shared by the 'show all' and 'assigned' views: reveals the UI column (so
        each row's origin is visible), handles the empty state, and footers a
        count.
        """
        self.table.setRowCount(0)
        self.table.setSpan(0, 0, 1, 1)
        # These views span many UIs, so the per-row UI column is meaningful here
        # even outside 'show all' (the single-UI / Commands views manage it too).
        self.table.setColumnHidden(self.COL_UI, False)

        if not pairs:
            self._show_message_row(empty_message, status=f"0 {status_noun}")
            return

        self.table.setRowCount(len(pairs))
        ui_count = len({n for n, _e in pairs if n != self._COMMAND_UI})
        modified = self._modified_count(e for _n, e in pairs)
        status = f"{len(pairs)} {status_noun}"
        if ui_count:
            status += f" across {ui_count} UIs"
        if modified:
            status += f" ({modified} customized)"
        self._set_status(status)

        for i, (name, entry) in enumerate(pairs):
            self._build_row(i, name, entry)

        self._apply_filter()

    def _populate_commands(self):
        """List only the UI-less commands (the 'Commands' pseudo-UI view)."""
        self.table.setRowCount(0)
        self.table.setSpan(0, 0, 1, 1)
        # Reveal the UI column so the color-coded command tag shows even in the
        # single-UI view (normally hidden outside 'show all') — but keep it hidden
        # in a focused launch, which drops the UI column entirely.
        if not self._focus:
            self.table.setColumnHidden(self.COL_UI, False)

        registry = self._visible_entries(self._command_entries())
        if not registry:
            self._show_message_row("No commands registered.", status="0 commands")
            return

        self.table.setRowCount(len(registry))
        modified = self._modified_count(registry)
        status = f"{len(registry)} commands"
        if modified:
            status += f" ({modified} customized)"
        self._set_status(status)

        for i, entry in enumerate(registry):
            self._build_row(i, self._COMMAND_UI, entry)

        self._apply_filter()

    def _build_row(self, i: int, ui_name: str, entry: dict) -> None:
        """Build table row ``i`` for ``entry`` belonging to ``ui_name``.

        The row carries its UI name (on the Action item's ``UserRole``) so the
        edit / scope / reset handlers act on the right UI in 'show all' mode and
        lazily instantiate it via ``get_ui`` only when actually edited.
        """
        method_name = entry["method"]
        current_seq = entry["current"] or ""
        default_seq = entry["default"] or ""
        # Composed tooltip: action name + description + the bound sequence.
        # Surfaced on the Shortcut and Description cells (both can elide/narrow)
        # so the full context is reachable on hover. The Action cell keeps its
        # "Method: …" tooltip (handlers read the method off _METHOD_ROLE), but an
        # editable choice row's says how to edit it.
        # A choice row's shortcut is its trigger; its value is no key.
        trigger = entry.get("trigger", "") if entry.get("choices") else current_seq
        row_tooltip = self._binding_tooltip(entry["name"], entry["doc"], trigger)
        current_scope = entry.get("current_scope", "window")
        default_scope = entry.get("default_scope", "window")
        # A command entry carries no UI; its rows store the _COMMAND_UI sentinel
        # so the edit handlers route through set_command_shortcut.
        is_command = bool(entry.get("command"))
        row_ui = self._COMMAND_UI if is_command else ui_name
        # A non-editable binding (registered/​set ``editable=False``) is a fixed,
        # semantic key: shown for discoverability + collision-checking but not
        # rebindable. Drop the in-cell edit flag and disable the scope/reset
        # controls so the row is read-only.
        editable = bool(entry.get("editable", True))

        # A choice row's value is picked on its action (the menu a chord
        # opens); its Shortcut cell shows the fixed trigger.
        choices = entry.get("choices")
        modified = current_seq != default_seq

        # Action name — carries the row's UI (or command sentinel) for handlers.
        # A choice row names the choice it holds, read from its value (its
        # registered name is only as fresh as its last registration).
        name = dict(map(tuple, choices)).get(current_seq) if choices else None
        item_name = QtWidgets.QTableWidgetItem(name or entry["name"])
        item_name.setToolTip(f"Method: {method_name}")
        item_name.setData(QtCore.Qt.UserRole, row_ui)
        item_name.setData(self._METHOD_ROLE, method_name)
        name_flags = QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        if choices:
            item_name.setData(self._CHOICES_ROLE, [tuple(c) for c in choices])
            item_name.setData(self._VALUE_ROLE, current_seq)
            if editable:
                name_flags |= QtCore.Qt.ItemIsEditable
                # A double-click on the action or the trigger opens the list.
                choice_tooltip = self._binding_tooltip(
                    entry["name"],
                    entry["doc"],
                    trigger,
                    hint="Double-click to choose another.",
                )
                item_name.setToolTip(choice_tooltip)
                item_name.setBackground(self._EDITABLE_SHADE)
            if modified:
                item_name.setForeground(QtGui.QBrush(QtGui.QColor("#4CAF50")))
        item_name.setFlags(name_flags)
        self.table.setItem(i, self.COL_ACTION, item_name)

        # Shortcut (edited in-cell via the capture delegate)
        item_seq = QtWidgets.QTableWidgetItem(
            entry.get("trigger", "") if choices else current_seq
        )
        item_seq.setTextAlignment(QtCore.Qt.AlignCenter)
        seq_flags = QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        if choices:
            item_seq.setToolTip(choice_tooltip if editable else row_tooltip)
        elif editable:
            seq_flags |= QtCore.Qt.ItemIsEditable
            item_seq.setToolTip(row_tooltip)
        else:
            item_seq.setToolTip("Fixed key: not user-rebindable.")
        item_seq.setFlags(seq_flags)
        if seq_flags & QtCore.Qt.ItemIsEditable:
            item_seq.setBackground(self._EDITABLE_SHADE)
        if modified and not choices:
            item_seq.setForeground(QtGui.QBrush(QtGui.QColor("#4CAF50")))  # modified
        self.table.setItem(i, self.COL_SHORTCUT, item_seq)

        # Scope (Window / Application) — a centered, color-coded icon cell.
        # Decorator-only scopes (widget, widget_children) and not-yet-bound /
        # fixed rows render as a muted, non-interactive icon so users see what's
        # set without being able to override unsafely. Scope only means something
        # once a sequence exists to fire, and it gates whether reusing the key is
        # a collision.
        self._set_scope_cell(
            i,
            current_scope,
            default_scope,
            has_sequence=bool(current_seq),
            editable=editable,
            scope_editable=bool(entry.get("scope_editable", True)) and not choices,
            is_command=is_command,
        )

        # Reset (sits between Scope and Description) — centered undo icon, muted
        # and inert when the binding is already at its default or not editable.
        at_default = current_seq == default_seq and current_scope == default_scope
        self._set_reset_cell(
            i,
            default_seq,
            default_scope,
            enabled=editable and not at_default,
            default_label=dict(choices).get(default_seq) if choices else None,
        )

        # Description
        item_doc = QtWidgets.QTableWidgetItem(entry["doc"])
        item_doc.setToolTip(row_tooltip)
        item_doc.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        self.table.setItem(i, self.COL_DESCRIPTION, item_doc)

        # UI column (revealed in 'show all' and the Commands view). Command
        # rows show a color-coded "no UI" tag in place of a UI name.
        if is_command:
            item_ui = QtWidgets.QTableWidgetItem(self._COMMAND_TAG)
            item_ui.setForeground(QtGui.QBrush(QtGui.QColor(self._COMMAND_TAG_COLOR)))
            item_ui.setToolTip("Global command: not tied to any UI.")
        else:
            item_ui = QtWidgets.QTableWidgetItem(ui_name)
        item_ui.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        self.table.setItem(i, self.COL_UI, item_ui)

    def _size_shortcut_column(self) -> None:
        """Width the Shortcut column to the longest chord users realistically bind.

        Recomputed on show (not just at construction) so the *themed* table font
        — applied via QSS after ``__init__`` — is measured, not the default app
        font (the repo's "measure before polish" gotcha).
        """
        fm = self.table.fontMetrics()
        advance = getattr(fm, "horizontalAdvance", None) or fm.width
        self.table.setColumnWidth(
            self.COL_SHORTCUT, advance("Ctrl+Shift+Alt+Backspace") + 24
        )

    @classmethod
    def open_over_facade(
        cls,
        facade_factory,
        *,
        existing=None,
        parent=None,
        hide_columns=(),
        window_title=None,
        collision_checker=None,
    ) -> "ShortcutEditor":
        """Open — or re-show — the one editor over a Switchboard-shaped facade.

        Every non-Switchboard owner of this editor (the sequencer's
        ``ShortcutManager``, and the DCC macro managers in mayatk / blendertk)
        wants the same five steps: re-show a cached editor if its C++ side is
        still alive, else build one over a facade, tailor which columns make
        sense for that facade, optionally add a host collision checker, and
        present it. They each re-derived that, and all three drifted from
        ``sb.editors.show`` by omitting the popup re-raise a menu-triggered
        editor needs — which is how every one of them is actually opened. This
        is that path, once.

        Parameters:
            facade_factory: Zero-arg callable returning the facade to build
                over — a callable, not a facade, so re-showing a cached editor
                doesn't construct one (facades own settings + logger state).
            existing: The editor this owner cached from a previous call, if
                any. Re-shown when its C++ side is alive; a destroyed one is
                rebuilt transparently.
            parent: Parent window for a newly built editor.
            hide_columns: Column index (or indices) to hide — the per-facade
                tailoring, e.g. a fixed scope renders as all-inert toggles.
            window_title: Title for a newly built editor, when the facade
                doesn't carry one.
            collision_checker: Optional host-side checker (see
                :meth:`add_collision_checker`) — e.g. Maya's native hotkey map.

        Returns:
            The live editor. **Assign it back to the owner's cache**, e.g.
            ``self._editor = ShortcutEditor.open_over_facade(..., existing=self._editor)``.
        """
        if existing is not None:
            try:
                return existing.present()
            except RuntimeError:
                pass  # underlying C++ editor was destroyed — rebuild below

        editor = cls(facade_factory(), parent=parent)
        editor.set_columns_hidden(hide_columns)  # a no-op for the default ()
        if window_title:
            editor.setWindowTitle(window_title)
        if collision_checker is not None:
            editor.add_collision_checker(collision_checker)
        return editor.present()

    @staticmethod
    def _binding_tooltip(name: str, doc: str, seq: str, hint: str = "") -> str:
        """Rich-text hover card for a row: bold action name, muted description,
        then the bound key set off on its own line — color-coded, monospaced
        and spaced so it reads at a glance — and *hint* (how to edit the cell)
        last, in italics.

        Keeps the full description reachable when the Description cell elides and
        the assigned sequence reachable beside the narrow Shortcut cell. Returned
        as HTML (Qt renders a tooltip as rich text when it contains markup);
        inputs are escaped so a stray ``<`` / ``&`` can't break the layout.
        """
        head = [f"<b>{html.escape(name)}</b>"]
        if doc:
            head.append(f"<span style='color:{_TT_MUTED};'>{html.escape(doc)}</span>")

        if seq:
            key = (
                f"<span style='color:{_TT_KEY}; font-family:monospace; "
                f"font-weight:bold;'>{html.escape(seq)}</span>"
            )
        else:
            key = f"<i style='color:{_TT_MUTED};'>Unassigned</i>"

        tail = (
            f"<div style='margin-top:5px; color:{_TT_MUTED};'>"
            f"<i>{html.escape(hint)}</i></div>"
            if hint
            else ""
        )
        return (
            f"<div>{'<br>'.join(head)}"
            f"<div style='margin-top:5px; color:{_TT_MUTED};'>"
            f"Shortcut&nbsp;&nbsp;{key}</div>{tail}</div>"
        )

    def _show_message_row(self, message: str, status: str) -> None:
        """Show a single spanning info row (empty / load-failure states)."""
        self.table.setRowCount(1)
        item = QtWidgets.QTableWidgetItem(message)
        item.setFlags(QtCore.Qt.ItemIsEnabled)
        self.table.setItem(0, 0, item)
        self.table.setSpan(0, 0, 1, self.table.columnCount())
        self._set_status(status)

    @staticmethod
    def _modified_count(entries) -> int:
        """Number of entries whose sequence or scope differs from its default."""
        return sum(
            1
            for e in entries
            if (e.get("current") or "") != (e.get("default") or "")
            or (e.get("current_scope") or "") != (e.get("default_scope") or "")
        )

    def _row_ui_name(self, row: int) -> str:
        """The UI a row belongs to (stored on its Action item).

        Falls back to the combobox selection for safety; real rows always carry
        it, a message row would not.
        """
        item = self.table.item(row, self.COL_ACTION)
        name = item.data(QtCore.Qt.UserRole) if item is not None else None
        return name or self.cmb_ui.currentText()

    def _add_show_all_toggle(self) -> None:
        """Add the 'show all' toggle to the Target-UI combobox's option box.

        When on, the table lists every registered UI's slots at once and the
        combobox is disabled — there's nothing to filter by. The combo being
        disabled would normally cascade-disable its option buttons too (see
        ``OptionBoxContainer._sync_option_buttons_enabled``); the toggle opts out
        via ``keep_enabled_when_wrapped_disabled`` so it stays clickable and the
        user can re-enable the combo. In a focused launch it un-focuses: every
        shortcut, every column.

        The toggle's ``is_on`` means *"filtering by the selected UI"* (the combo
        is enabled) — the inverse of ``show_all`` — so the icon is in the off
        color in the show-all state, beside the disabled combo.
        """
        if self._focus:
            title = self._TITLES.get(self._focus, "focused shortcuts").lower()
            tips = (
                f"Showing the {title}. Click to show every shortcut.",
                f"Showing every shortcut. Click to show only the {title}.",
            )
        else:
            tips = (
                "Filtering by the selected UI. Click to show all UIs.",
                "Showing all UIs (combo disabled). Click to filter by the selected UI.",
            )
        toggle = ToggleOption(
            wrapped_widget=self.cmb_ui,
            icon="asterisk",
            tooltip_on=tips[0],
            tooltip_off=tips[1],
            initial=not self._show_all,
            keep_enabled_when_wrapped_disabled=True,
            settings_key=False,
        )
        toggle.toggled.connect(lambda filtering: self._set_show_all(not filtering))
        self.cmb_ui.option_box.add_option(toggle)
        self._show_all_toggle = toggle

    def _set_show_all(self, show_all: bool, refresh: bool = True) -> None:
        """Switch between the single-UI (or focused) and every-shortcut views.

        A focused launch's switch is a look around, so only the full editor
        persists it."""
        self._show_all = bool(show_all)
        if not self._focus:
            self._settings.setValue("show_all", self._show_all)
        self.cmb_ui.setEnabled(not self._show_all)
        self.table.setColumnHidden(self.COL_UI, not self._show_all)
        self._apply_hidden_columns()
        if refresh:
            self.populate()

    def _build_header_menu(self) -> None:
        """Populate the header menu with titled sections.

        Order top→bottom: a **View** section (the 'Show hidden bindings' and
        'Hide empty UIs' toggles) and, for a real Switchboard, a **Presets**
        section pinned to the bottom (the preset combo + its toolbar). Titled :class:`Separator`\\ s label each
        section. The preset row is added last so it sits at the bottom regardless
        of the other items. Ensures the header's menu button exists first — in
        manager mode the preset row (which normally creates it) is skipped.
        """
        if "menu" not in self.header.buttons:
            self.header.config_buttons("menu", *self.header.buttons.keys())
        menu = self.header.menu

        # View section.
        menu.add(Separator(title="View"))
        cb = QtWidgets.QCheckBox("Show hidden bindings")
        cb.setToolTip("Reveal bindings registered hidden (functional / semantic keys).")
        cb.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
        cb.setChecked(self._show_hidden)  # set before connect so it doesn't fire
        cb.toggled.connect(self._set_show_hidden)
        menu.add(cb)
        self._show_hidden_checkbox = cb

        cb = QtWidgets.QCheckBox("Hide menu items with shortcuts")
        cb.setToolTip(
            "Once an action has a key, omit its row from uitk menus.\n"
            "A global preference: it applies to every menu, not just here."
        )
        cb.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
        cb.setChecked(ShortcutManager.hide_bound_menu_items())
        cb.toggled.connect(self._set_hide_bound_menu_items)
        menu.add(cb)
        self._hide_bound_items_checkbox = cb

        # Combo-list filter — pointless in a focused launch, where the combo is
        # a single locked entry (mirrors the skipped show-all toggle).
        if not self._focus:
            cb = QtWidgets.QCheckBox("Hide empty UIs")
            cb.setToolTip(
                "Drop UIs with no shortcuts from the target list.\n"
                "Unloaded UIs are measured from their .ui file, so a shortcut "
                "bound to a widget created in code is only seen once that UI "
                "has been loaded."
            )
            cb.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
            cb.setChecked(self._hide_empty_uis)  # set before connect
            cb.toggled.connect(self._set_hide_empty_uis)
            menu.add(cb)
            self._hide_empty_uis_checkbox = cb

        # Defaults section: one button resetting the rows in its scope.
        menu.add(Separator(title="Defaults"))
        self._build_reset_all_button(menu)

        # Presets section, pinned to the bottom of the menu. For a real
        # Switchboard the presets are the editor's own shortcut snapshots (the
        # dirty-check reads only already-loaded UIs — peek, no build; save still
        # captures every UI). A facade has no Switchboard presets, but may opt
        # into a preset row over its provider's OWN store via ``preset_config``
        # (e.g. the macro presets a DCC applies headlessly at startup) — same
        # combo row, same JSON both front-ends read.
        if not self._manager_mode:
            menu.add(Separator(title="Presets"))
            self.init_preset_row(
                "shortcut_presets",
                modified_value_provider=lambda: self.export_shortcuts(loaded_only=True),
                in_header_menu=True,
            )
            self._cmb_preset.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
        else:
            cfg = self._facade_preset_config()
            if cfg:
                menu.add(Separator(title="Presets"))
                self.init_preset_row(
                    cfg["dir_name"],
                    package=cfg.get("package", "uitk"),
                    builtin_dir=cfg.get("builtin_dir"),
                    in_header_menu=True,
                )
                self._cmb_preset.setFixedHeight(self.HEADER_WIDGET_HEIGHT)

    def _set_show_hidden(self, show_hidden: bool) -> None:
        """Reveal/omit ``hidden=True`` bindings across every view."""
        self._show_hidden = bool(show_hidden)
        self._settings.setValue("show_hidden", self._show_hidden)
        if self._hide_empty_uis:
            # Visibility decides emptiness, so the combo list can change too.
            self._refresh_ui_list_preserving_selection()
        else:
            self.populate()

    def _set_hide_bound_menu_items(self, hide: bool) -> None:
        """Omit/restore menu items whose action already has a shortcut.

        A GLOBAL preference (``ShortcutManager``), not this editor's view
        state: it changes what every uitk menu shows. Menus read it as they
        open, so nothing here needs repopulating and no open menu needs a
        re-apply.
        """
        ShortcutManager.set_hide_bound_menu_items(bool(hide))

    def _set_hide_empty_uis(self, hide_empty: bool) -> None:
        """Omit/restore the UIs with no shortcuts in the target combobox."""
        self._hide_empty_uis = bool(hide_empty)
        self._settings.setValue("hide_empty_uis", self._hide_empty_uis)
        self._refresh_ui_list_preserving_selection()

    def _refresh_preset_state(self) -> None:
        """Refresh the preset row's dirty indicator, if there is one.

        Manager mode skips the preset row (a standalone manager has no presets),
        so ``_preset_mgr`` is None then — guard rather than special-case each
        edit handler."""
        if getattr(self, "_preset_mgr", None) is not None:
            self._preset_mgr.refresh_modified_state()

    # ------------------------------------------------------------------
    # Column customization (focused launches)
    # ------------------------------------------------------------------

    def set_columns_hidden(self, columns, hidden: bool = True) -> None:
        """Show/hide table columns for a focused editor launch.

        Pass one or more ``COL_*`` constants (e.g. ``COL_DESCRIPTION``) to tailor
        the editor to a caller's needs — e.g. a standalone ``ShortcutManager``
        view hides the Description column. The choice persists across repopulates
        (it's column state, not row state). The UI column stays under the
        show-all toggle's control and should not be set here.
        """
        if isinstance(columns, int):
            columns = (columns,)
        for col in columns:
            if col == self.COL_UI:
                continue  # owned by the show-all toggle, not per-launch config
            if hidden:
                self._hidden_columns.add(col)
            else:
                self._hidden_columns.discard(col)
        self._apply_hidden_columns()

    def _apply_hidden_columns(self) -> None:
        """Apply the configured hidden columns to the table.

        A focused launch showing its focus also hides its focus columns
        (:attr:`_FOCUS_HIDDEN_COLUMNS`); showing every shortcut, it shows them.
        """
        focus_columns = (
            set(self._FOCUS_HIDDEN_COLUMNS.get(self._focus, ()))
            if self._focus and not self._show_all
            else set()
        )
        for col in range(self.COLUMN_COUNT):
            # The UI column is owned by the view (show-all / populate), except
            # where a focused launch's focus hides it.
            if col == self.COL_UI and col not in focus_columns:
                continue
            self.table.setColumnHidden(
                col, col in self._hidden_columns or col in focus_columns
            )

    # ------------------------------------------------------------------
    # Filtering
    # ------------------------------------------------------------------

    def _filter_patterns(self):
        """Active include patterns, or ``None`` when filtering is inert.

        Delegates to the :class:`FilterOption` — ``None`` means "show
        everything" (filter disabled or text empty); otherwise the field text as
        glob patterns. The on/off state + persistence live in the option.
        """
        return self._filter.patterns()

    def _row_haystack(self, row: int) -> str:
        """Text searched for a row: action name + description (+ UI when shown)."""
        cols = (
            (self.COL_ACTION, self.COL_DESCRIPTION, self.COL_UI)
            if self._show_all
            else (self.COL_ACTION, self.COL_DESCRIPTION)
        )
        parts = []
        for col in cols:
            item = self.table.item(row, col)
            if item is not None:
                parts.append(item.text())
        return " ".join(parts)

    def _apply_filter(self) -> None:
        """Hide table rows that don't match the active filter, in place.

        A no-op while the table shows a message row (empty / load-failure
        states span column 0, which real rows clear) so the message is never
        filtered away. Updates the footer with the visible count.
        """
        if self.table.columnSpan(0, 0) > 1:
            return  # message row, not real content
        patterns = self._filter_patterns()
        total = self.table.rowCount()
        visible = 0
        for row in range(total):
            hide = patterns is not None and not ptk.filter_list(
                [self._row_haystack(row)],
                inc=patterns,
                ignore_case=True,
                negate_prefix=NEGATE_PREFIX,
            )
            self.table.setRowHidden(row, hide)
            if not hide:
                visible += 1
        self._update_status(visible if patterns is not None else None, total)

    def _set_status(self, text: str) -> None:
        """Set the footer status and remember it as the filter's base text.

        Used by ``populate`` (incl. its empty / load-failure branches) so a
        stale ``showing X of N`` count never lingers after switching to a UI
        with no matching rows.
        """
        self._base_status = text
        self.footer.setStatusText(text)

    def _compose_status(self, visible, total) -> str:
        """Footer text: base population status + an optional visible count.

        ``visible is None`` (filter inert) returns the base status alone; a
        partial count is appended only when some rows are hidden.
        """
        status = getattr(self, "_base_status", "")
        if visible is not None and visible != total:
            tail = f"showing {visible} of {total}"
            status = f"{status}: {tail}" if status else tail.capitalize()
        return status

    def _update_status(self, visible, total) -> None:
        """Push the composed status to the footer."""
        self.footer.setStatusText(self._compose_status(visible, total))

    def _apply_shortcut(self, row: int, new_seq: str) -> None:
        """Apply a captured sequence to the binding on ``row``.

        Shared commit path for the in-cell capture editor: reads the
        method/scope from the row, runs collision resolution, persists
        the binding, and repopulates. No-ops when the row is gone or the
        sequence is unchanged.
        """
        item_name = self.table.item(row, self.COL_ACTION)
        if item_name is None:
            return  # row rebuilt out from under us
        method_name = self._row_method(row)
        seq_item = self.table.item(row, self.COL_SHORTCUT)
        current_seq = seq_item.text() if seq_item is not None else ""
        if new_seq == current_seq:
            # Re-capturing the key the row already holds is a no-op; say so
            # (info-level) rather than silently doing nothing — otherwise an
            # attempted "assign the same key again" reads as a broken editor.
            if new_seq:
                self.footer.setStatusText(
                    f"'{new_seq}' is already assigned to {item_name.text()}.",
                    level="info",
                )
            return

        # Read the UI from the row (not the combobox) so edits land on the
        # right UI in 'show all' mode; get_ui builds it on demand if unloaded.
        ui_name = self._row_ui_name(row)
        current_scope = self.scope_at(row) or "window"

        force = self._clearance(ui_name, method_name, new_seq, current_scope)
        if force is None:
            return  # a protection refused it, or the person declined the warning

        if not self._resolve_collisions(ui_name, method_name, new_seq, current_scope):
            # The user declined the conflict prompt (or it was otherwise
            # blocked). Make the cancel visible: an eye-catching colored footer
            # plus a console line, so a refused duplicate isn't a silent no-op.
            conflicts = self._collect_conflicts(
                ui_name, method_name, new_seq, current_scope
            )
            targets = ", ".join(dict.fromkeys(c.description for c in conflicts))
            msg = (
                f"'{new_seq}' is already assigned"
                + (f" to {targets}" if targets else "")
                + ", left unchanged."
            )
            self.footer.setStatusText(msg, level="warning")
            self.sb.logger.warning(f"[shortcut_editor] {msg}")
            return

        if not self._set_binding(ui_name, method_name, new_seq, current_scope, force):
            return

        # Capture the label before populate() — it rebuilds the table and
        # deletes this row's items, leaving item_name a dangling C++ object.
        label = item_name.text()
        self._refresh_preset_state()
        self.populate()
        # Footer the confirmation AFTER populate(): populate() sets the row-count
        # status, so a pre-populate message would be overwritten before it ever
        # painted. The green 'success' color is the eye-catching cue.
        self.footer.setStatusText(
            f"Assigned {new_seq or 'None'} to {label}", level="success"
        )

    def reset_shortcut(self, ui, method_name, default_seq, default_scope="window"):
        """Reset sequence and scope to decorator/registration defaults.

        ``ui`` may be a UI object/name (resolved + instantiated on demand via
        ``get_ui``, so a 'show all' row whose UI isn't loaded is built only when
        reset) or the ``_COMMAND_UI`` sentinel for a UI-less command. A reset is
        vetted like an edit: a protection may refuse it, or warn.
        """
        ui_name = ui if isinstance(ui, str) else ui.objectName()
        force = self._clearance(ui_name, method_name, default_seq, default_scope)
        if force is None:
            return
        self._set_binding(ui_name, method_name, default_seq, default_scope, force)
        self._refresh_preset_state()
        self.populate()

    def _binding_label(self, ui_name, method_name) -> str:
        """A binding's display name: a command's label, else its method name."""
        if ui_name == self._COMMAND_UI:
            for entry in self._command_entries():
                if entry["method"] == method_name:
                    return entry["name"]
        return method_name

    def _set_binding(self, ui_name, method_name, value, scope, force=False) -> bool:
        """Write one binding (a command or a UI slot): the one write path an
        edit, a reset, Reset to Defaults and a preset share. ``False`` when it
        was not written (its UI failed to build, or a protection blocked it)."""
        if ui_name == self._COMMAND_UI:
            return bool(
                self.sb.set_command_shortcut(method_name, value, scope, force=force)
            )
        target_ui = self.sb.get_ui(ui_name)
        if target_ui is None:  # statically-listed UI that fails to build
            self.footer.setStatusText(f"Could not load '{ui_name}'.", level="error")
            return False
        self.sb.set_user_shortcut(target_ui, method_name, value, scope)
        return True

    # ------------------------------------------------------------------
    # Protection: refuse or warn, on every change path
    # ------------------------------------------------------------------

    def _verdicts(self, ui_name, method_name, value, scope) -> List[tuple]:
        """``[(mode, reason), ...]``: why setting the binding to *value* would
        break a protection. Its own (a protected command cleared, its guard),
        and any protected command whose key *value* would take. Empty: free."""
        verdicts = []
        if ui_name == self._COMMAND_UI:
            blocker = getattr(self.sb, "command_change_blocker", None)
            verdict = blocker(method_name, value) if callable(blocker) else None
            if verdict:
                verdicts.append(tuple(verdict))
            if any(
                e["method"] == method_name and e.get("choices")
                for e in self._command_entries()
            ):
                return verdicts  # its value is a menu, not a key
        if not value:
            return verdicts
        for entry in self._command_entries():
            mode = entry.get("protect")
            if not mode or entry.get("choices") or entry.get("current") != value:
                continue
            if ui_name == self._COMMAND_UI and entry["method"] == method_name:
                continue  # the binding itself
            if not self._scopes_overlap(
                scope,
                entry.get("current_scope", "application"),
                same_context=ui_name == self._COMMAND_UI,
            ):
                continue
            verdicts.append(
                (
                    mode,
                    f"{value} is the key of {entry['name']}, which must stay "
                    "working: pick another key.",
                )
            )
        return verdicts

    @staticmethod
    def _reasons(verdicts) -> str:
        """The verdicts' reasons as one line, each once."""
        return " ".join(dict.fromkeys(reason for _mode, reason in verdicts))

    def _clearance(self, ui_name, method_name, value, scope) -> Optional[bool]:
        """Vet one change. ``None``: blocked (a refusal, or a declined warning;
        the footer says why). Otherwise whether to force it past a warning the
        person accepted."""
        verdicts = self._verdicts(ui_name, method_name, value, scope)
        if not verdicts:
            return False
        reasons = self._reasons(verdicts)
        if any(mode == "refuse" for mode, _reason in verdicts):
            self._report_blocked(reasons)
            return None
        if not self._confirm("Protected Shortcut", f"{reasons}\n\nChange it anyway?"):
            self._report_blocked(reasons)
            return None
        return True

    def _report_blocked(self, reasons: str) -> None:
        """Say in the footer (and the log) why a change was not made."""
        self.footer.setStatusText(f"Left unchanged. {reasons}", level="warning")
        self.sb.logger.warning(f"[shortcut_editor] left unchanged: {reasons}")

    def _confirm(self, title: str, text: str) -> bool:
        """Ask a yes/no question in plain text (No is the default); ``True``
        for Yes. The editor's own box, as its collision prompt's: an editor on a
        registry facade has no Switchboard to ask through."""
        menu = getattr(self.header, "menu", None)
        if menu is not None and menu.isVisible():
            menu.hide()  # a header-menu action asks over the editor, not the popup
        box = MessageBox(self, theme=StyleSheet.theme_of(self))
        box.setStandardButtons("Yes", "No")
        box.set_default_button("No")
        box.setText(f"<b>{html.escape(title)}</b><br>{html.escape(text)}")
        answer = box.exec_()
        box.deleteLater()  # parented to the editor: a hidden child per question otherwise
        return answer == "Yes"

    def _apply_in_passes(self, changes) -> List[tuple]:
        """Write *changes* ``[(ui_name, method, value, scope, label), ...]``,
        each only when its protections allow it. One blocked while others were
        still pending is tried again after them (a guard may depend on them: a
        chord is freed once another holds the menu it guards).

        Returns:
            What was not written: ``[(change, verdicts), ...]``, the blocked
            ones and any whose write failed (its UI would not build).
        """
        pending, failed = list(changes), []
        while pending:
            blocked = []
            for change in pending:
                verdicts = self._verdicts(*change[:4])
                if verdicts:
                    blocked.append((change, verdicts))
                elif not self._set_binding(*change[:4]):
                    # A command row names no UI: what is missing is the command.
                    missing = f"{change[4]} is not here" if change[0] == self._COMMAND_UI else f"Could not load {change[0]}"
                    failed.append((change, [("refuse", f"{missing}.")]))
            if len(blocked) == len(pending):
                return blocked + failed
            pending = [change for change, _verdicts in blocked]
        return failed

    def _settle_blocked(self, blocked) -> tuple:
        """Ask once to force the changes in *blocked* that only warned.

        Returns:
            ``(count, message)``: how many changes were not made (refused, or
            the warning declined), and which and why, for the footer (``""``
            when every change was made).
        """
        warned = [b for b in blocked if all(m == "warn" for m, _r in b[1])]
        kept = [b for b in blocked if not all(m == "warn" for m, _r in b[1])]
        if warned:
            reasons = self._reasons(v for _c, verdicts in warned for v in verdicts)
            if self._confirm("Protected Shortcut", f"{reasons}\n\nChange anyway?"):
                for change, verdicts in warned:
                    if not self._set_binding(*change[:4], force=True):
                        kept.append((change, verdicts))
            else:
                kept += warned
        if not kept:
            return 0, ""
        names = ", ".join(dict.fromkeys(change[4] for change, _v in kept))
        reasons = self._reasons(v for _c, verdicts in kept for v in verdicts)
        return len(kept), f"Kept: {names}. {reasons}"

    # ------------------------------------------------------------------
    # Choice rows: the value is picked from a list, on the action
    # ------------------------------------------------------------------

    def _open_choice(self, row: int, col: int) -> None:
        """Double-click on a choice row: its dropdown opens on the action cell."""
        if col not in (self.COL_ACTION, self.COL_SHORTCUT):
            return
        item = self.table.item(row, self.COL_ACTION)
        choices = item.data(self._CHOICES_ROLE) if item is not None else None
        if not choices or not item.flags() & QtCore.Qt.ItemIsEditable:
            return
        self._choice_delegate.set_choices(label for _value, label in choices)
        self.table.editItem(item)

    def _apply_choice(self, row: int, label: str) -> None:
        """Apply the choice labeled *label* to the binding on ``row``, vetted
        like any change.

        The list has already written *label* into the cell, so the row's value
        (``_VALUE_ROLE``) says what the binding holds, and a pick not applied
        puts the row back."""
        item = self.table.item(row, self.COL_ACTION)
        choices = item.data(self._CHOICES_ROLE) if item is not None else None
        if not choices:
            return
        value = {lbl: val for val, lbl in choices}.get(label)
        if value is None or value == item.data(self._VALUE_ROLE):
            self.populate()  # nothing to apply: the row shows what it holds
            return
        ui_name = self._row_ui_name(row)
        method_name = self._row_method(row)
        trigger_item = self.table.item(row, self.COL_SHORTCUT)
        trigger = trigger_item.text() if trigger_item is not None else ""
        scope = self.scope_at(row) or "application"
        self.footer.setStatusText("")  # what follows says why, if anything does
        force = self._clearance(ui_name, method_name, value, scope)
        written = force is not None and self._set_binding(
            ui_name, method_name, value, scope, force
        )
        if not written:
            why = self.footer.statusText()  # what said why; populate resets it
            self.populate()  # put the row back as it is
            self.footer.setStatusText(why or "Left unchanged.", level="warning")
            return
        self._refresh_preset_state()
        self.populate()
        self.footer.setStatusText(f"{trigger} opens the {label}.", level="success")

    # ------------------------------------------------------------------
    # Reset to Defaults: the rows in scope
    # ------------------------------------------------------------------

    def _build_reset_all_button(self, menu) -> None:
        """The header menu's Reset to Defaults button and its scope toggle.

        Not a ``ResetGesture``: a shortcut has no saved defaults to make or
        forget (a preset is that), and this reset asks first, so the gesture's
        modifier rows and its "Defaults Restored" flash would both mislead. The
        footer reports what was reset.
        """
        scope = self._settings.value("reset_scope", "shown")
        self._reset_scope = scope if scope in self.RESET_SCOPES else "shown"
        button = PushButton()
        button.setObjectName("btn_reset_all")
        button.setFixedHeight(self.HEADER_WIDGET_HEIGHT)
        button.setToolTip(
            "Reset the customized shortcuts in scope to their defaults (asks "
            "first). Protected shortcuts stay working."
        )
        button.clicked.connect(lambda *_: self.reset_all_to_defaults())
        toggle = ToggleOption(
            wrapped_widget=button,
            icon="filter",
            icon_off="list",
            tooltip_on="Scope: the rows shown (the filter applies). "
            "Click for the whole view.",
            tooltip_off="Scope: the whole view (the filter is ignored). "
            "Click for the rows shown.",
            initial=self._reset_scope == "shown",
            settings_key=False,
        )
        toggle.toggled.connect(
            lambda shown: self._set_reset_scope("shown" if shown else "view")
        )
        button.option_box.add_option(toggle)
        menu.add(button)
        self._btn_reset_all = button
        self._reset_scope_toggle = toggle
        self._refresh_reset_label()

    def _set_reset_scope(self, scope: str) -> None:
        """Reset to Defaults covers *scope*: ``"shown"`` or ``"view"``."""
        if scope not in self.RESET_SCOPES:
            raise ValueError(f"reset scope {scope!r}: expected {self.RESET_SCOPES}")
        self._reset_scope = scope
        self._settings.setValue("reset_scope", scope)
        self._reset_scope_toggle.set_on(scope == "shown", emit=False)
        self._refresh_reset_label()

    def _view_label(self) -> str:
        """What the table lists, as the reset button names it."""
        if self._show_all:
            return "All Shortcuts"
        return self.cmb_ui.currentText() or "This View"

    def _refresh_reset_label(self) -> None:
        """Name the reset button's scope in its text."""
        button = getattr(self, "_btn_reset_all", None)
        if button is None:
            return
        button.setText(
            "Reset Shown Rows to Defaults"
            if self._reset_scope == "shown"
            else f"Reset {self._view_label()} to Defaults"
        )

    def _rows_to_reset(self) -> List[tuple]:
        """``(ui_name, method, default, default_scope, label)`` for each row in
        the reset scope whose Reset cell is live (editable, not at default)."""
        if self.table.columnSpan(0, 0) > 1:
            return []  # a message row: nothing listed
        rows = []
        for row in range(self.table.rowCount()):
            if self._reset_scope == "shown" and self.table.isRowHidden(row):
                continue
            item = self.table.item(row, self.COL_RESET)
            action = item.data(self._ACTION_ROLE) if item is not None else None
            if not action or action.get("kind") != "reset":
                continue
            rows.append(
                (
                    self._row_ui_name(row),
                    self._row_method(row),
                    action["default_seq"],
                    action["default_scope"],
                    self.table.item(row, self.COL_ACTION).text(),
                )
            )
        return rows

    def reset_all_to_defaults(self) -> int:
        """Reset every customized binding in the reset scope, after asking.

        The scope is the button's (:meth:`_set_reset_scope`): the rows shown,
        or the whole view. Each reset is vetted like an edit; one a guard
        refuses until another is reset is tried again after it.

        Returns:
            How many bindings were reset.
        """
        rows = self._rows_to_reset()
        where = "the rows shown" if self._reset_scope == "shown" else self._view_label()
        if not rows:
            self.footer.setStatusText(
                f"Nothing to reset in {where}: all at their defaults.", level="info"
            )
            return 0
        noun = "shortcut" if len(rows) == 1 else "shortcuts"
        if not self._confirm(
            "Reset Shortcuts",
            f"Reset {len(rows)} customized {noun} in {where} to their defaults?",
        ):
            return 0
        kept, why = self._settle_blocked(self._apply_in_passes(rows))
        self._refresh_preset_state()
        self.populate()
        done = len(rows) - kept
        message = f"Reset {done} of {len(rows)} {noun} in {where}."
        if why:
            message += f" {why}"
        self.footer.setStatusText(message, level="warning" if why else "success")
        return done
