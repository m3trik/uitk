# !/usr/bin/python
# coding=utf-8
"""Icon Editor: pick the drawing an icon shows, everywhere or on one button.

The window over :class:`~uitk.managers.icon_map.IconMap`. Reached via
``sb.editors.show("icon_editor")`` and from the Style Editor's menu.
"""

import inspect
import re
from types import CodeType, SimpleNamespace
from typing import Callable, List, Optional, Tuple

import pythontk as ptk
from qtpy import QtCore, QtGui, QtWidgets

from uitk.managers.icon_manager import IconManager
from uitk.managers.reset_gesture import ResetGesture
from uitk.managers.settings_manager import SettingsManager
from uitk.widgets.comboBox import ComboBox
from uitk.widgets.delegates.row_selection import RowSelectionBorderDelegate
from uitk.widgets.editors.editor_panel import EditorPanel
from uitk.widgets.lineEdit import LineEdit
from uitk.widgets.optionBox.options.filter import NEGATE_PREFIX, FilterOption
from uitk.widgets.separator import Separator
from uitk.widgets.tableWidget import TableWidget


class IconEditor(EditorPanel):
    """Maps icon names to drawings, across the application or on one button.

    **Target UI** picks what the list holds: the application's icons, by the
    name code asks for, or one UI's own buttons that show one
    (:meth:`IconManager.buttons`). The grid beside it holds every drawing: click
    one and the selected row shows it at once. Each side has its own filter. A
    preset is the whole map, the buttons' part included.

    Parameters:
        switchboard: Whose registered UIs are listed.
        parent: As :class:`EditorPanel`'s.
    """

    COL_NAME, COL_DRAWING, COL_RESET = range(3)
    GLYPH = 16
    GRID_CELL = 24
    ROW_HEIGHT = 22

    APPLICATION = "Application"
    #: Sets the one entry that is no UI apart, as the Shortcut Editor's are.
    APPLICATION_COLOR = "#42A5F5"
    HINT = "Select a row, then click the icon it should show."
    HINT_EMPTY = "This UI has no icon button."

    def __init__(self, switchboard, parent=None):
        super().__init__(title="Icon Editor", status_text=self.HINT, parent=parent)
        self.sb = switchboard
        self.resize(600, 560)
        self._settings = SettingsManager(namespace="icon_editor")
        self.persist_geometry(self._settings)

        self.cmb_ui = ComboBox()
        self.cmb_ui.setObjectName("cmb_target_ui")
        self.cmb_ui.current_text_prefix = "Target UI:  "
        self.cmb_ui.setToolTip(
            "Application: every icon of a name, in every UI.\n"
            "A UI: its own buttons, each changed by itself."
        )
        self.cmb_ui.currentIndexChanged.connect(self._on_ui_picked)
        self.body_layout.addWidget(self.cmb_ui)

        self.table = self._build_table()
        self.le_filter = self._build_filter(
            "filter", "list", "by name, or by the icon a row shows", self._filter_rows
        )
        self.grid = self._build_grid()
        self.le_icons = self._build_filter(
            "icons", "icons", "to pick from, by name", self._filter_drawings
        )
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        for field, view in ((self.le_filter, self.table), (self.le_icons, self.grid)):
            side = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(side)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(self.body_layout.spacing())
            layout.addWidget(field)
            layout.addWidget(view, 1)
            splitter.addWidget(side)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([340, 250])
        self.body_layout.addWidget(splitter, 1)

        self._settled = QtCore.QTimer(self)
        self._settled.setSingleShot(True)
        self._settled.timeout.connect(self.populate)

        self._build_menu()
        self.tighten_sublayouts(1)
        reset = self.footer.add_action_button(icon_name="undo")
        reset.setObjectName("btn_reset")
        # A click takes the list's changes back; they have no default of their
        # own to save, so the gesture offers no Shift row.
        changes = SimpleNamespace(reset_all=lambda **_: self.reset_list())
        self._reset_gesture = ResetGesture(
            reset, state=changes, title="Reset every row of this list"
        )
        self.style.theme_changed.connect(self._on_theme_changed)
        self.refresh()

    # ----------------------------------------------------------------- build
    def _build_table(self) -> TableWidget:
        table = TableWidget()
        table.setObjectName("tbl_icons")
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["Icon", "Drawn As", ""])
        table.setSortingEnabled(False)  # one order: by name
        table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        table.setItemDelegate(RowSelectionBorderDelegate(table))
        table.setIconSize(QtCore.QSize(self.GLYPH, self.GLYPH))
        table.verticalHeader().setDefaultSectionSize(self.ROW_HEIGHT)
        header = table.horizontalHeader()
        header.setSectionsClickable(False)
        header.setSectionResizeMode(self.COL_NAME, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(
            self.COL_DRAWING, QtWidgets.QHeaderView.ResizeToContents
        )
        table.actions.add(
            self.COL_RESET,
            states={
                "own": {
                    "icon": "undo",
                    "tooltip": "Reset this row",
                    "action": lambda row, _col: self.reset_row(row),
                }
            },
        )
        table.itemSelectionChanged.connect(self._mark_current_drawing)
        return table

    def _build_grid(self) -> QtWidgets.QListWidget:
        grid = QtWidgets.QListWidget()
        grid.setObjectName("lst_drawings")
        # A wrapping row, not IconMode: that one keeps room for a caption under
        # each glyph, which puts it off the center of its highlight.
        grid.setFlow(QtWidgets.QListView.LeftToRight)
        grid.setWrapping(True)
        grid.setResizeMode(QtWidgets.QListView.Adjust)
        grid.setUniformItemSizes(True)
        grid.setIconSize(QtCore.QSize(self.GLYPH, self.GLYPH))
        grid.setSpacing(2)
        # Clicks and Enter only: the arrow keys look around without mapping.
        grid.itemClicked.connect(self._on_drawing_picked)
        grid.itemActivated.connect(self._on_drawing_picked)
        return grid

    def _build_filter(
        self, key: str, what: str, how: str, apply: Callable[[], None]
    ) -> LineEdit:
        field = LineEdit()
        field.setObjectName(f"le_{key}")
        field.setPlaceholderText(f"Filter {what} (* for substring; ! excludes)")
        field.setToolTip(
            f"Filter the {what} {how}.\n"
            "\n"
            "• Separate terms with commas: any matching term is kept.\n"
            "• Matching is exact unless you add wildcards:\n"
            "    *  any run of characters (*play* = contains)   ?  one character\n"
            "• Prefix a term with ! to exclude it."
        )
        field.option_box.set_filter(
            settings=self._settings,
            text_key=f"{key}.text",
            on_changed=apply,
            enabled_key=f"{key}.enabled",
            on_toggled=lambda _on: apply(),
        )
        return field

    def _build_menu(self) -> None:
        self.header.config_buttons("menu", *self.header.buttons)
        self.chk_hide_empty = QtWidgets.QCheckBox("Hide empty UIs")
        self.chk_hide_empty.setToolTip(
            "Leave out the UIs with no icon button.\n"
            "One whose icons are set by other code than its own is listed\n"
            "once it has been opened."
        )
        self.chk_hide_empty.setChecked(bool(self._settings.value("hide_empty_uis", True)))
        self.chk_hide_empty.toggled.connect(self._on_hide_empty)
        self.header.menu.add(Separator(title="View"))
        self.header.menu.add(self.chk_hide_empty)
        self.header.menu.add(Separator(title="Presets"))
        self.init_preset_row("icon_maps", in_header_menu=True)

    # ------------------------------------------------------------------- UIs
    @property
    def ui_name(self) -> Optional[str]:
        """The UI whose buttons are listed; None for the application's icons."""
        return self.cmb_ui.currentData() or None

    def show_ui(self, name: Optional[str] = None) -> bool:
        """List UI *name*'s buttons, or the application's icons; False when the
        UI is not one of :meth:`ui_names`."""
        index = self.cmb_ui.findData(name or "")
        if index < 0:
            return False
        self.cmb_ui.setCurrentIndex(index)
        return True

    def ui_names(self) -> List[str]:
        """The UIs to pick from: the registered ones, less the empty while those
        are hidden, and any other with a live or a changed icon button.

        By base name, as a panel and its submenu share their buttons. No UI is
        built to find out.
        """
        names = {self.sb.get_base_name(name) for name in self.sb.ui_names()}
        if self.chk_hide_empty.isChecked():
            names = {name for name in names if self._sets_icons(name)}
        names.update(map(self._ui_of, IconManager.buttons()))
        names.update(map(self._ui_of, IconManager.icon_map.buttons()))
        return sorted(names, key=str.lower)

    @staticmethod
    def _ui_of(key: str) -> str:
        return key.rpartition("/")[0]

    #: The calls that give a panel's button its icon.
    _ICON_CALLS = frozenset(("set_icon", "add_slot_buttons"))

    def _sets_icons(self, ui_name: str) -> bool:
        """Whether the UI's Slots class sets an icon, read off its compiled code:
        what a button shows is said there, not in the ``.ui`` file."""

        def sets(code: CodeType) -> bool:
            return not self._ICON_CALLS.isdisjoint(code.co_names) or any(
                sets(const) for const in code.co_consts if isinstance(const, CodeType)
            )

        slots = self.sb.find_slots_class(ui_name, allow_sole_fallback=True)
        methods = inspect.getmembers(slots, inspect.isroutine) if slots else ()
        codes = (getattr(inspect.unwrap(m), "__code__", None) for _, m in methods)
        return any(sets(code) for code in codes if code is not None)

    def _load_ui(self, ui_name: str) -> None:
        """Build what is registered under *ui_name*, unshown: its buttons get
        their icons as their slots are set up, or a turn of the loop later."""
        for name in self.sb.ui_names():
            if self.sb.get_base_name(name) == ui_name:
                ui = self.sb.loaded_ui.peek(name) or self.sb.get_ui(name)
                if ui is not None and not ui.is_initialized:
                    ui.register_children()
                    self._settled.start()

    def _list_uis(self) -> None:
        """List :meth:`ui_names`, keeping the one shown while it is among them."""
        combo, names = self.cmb_ui, ["", *self.ui_names()]
        if names == [combo.itemData(i) for i in range(combo.count())]:
            return
        shown = self.ui_name
        blocked = combo.blockSignals(True)
        try:
            combo.clear()
            for name in names:
                combo.addItem(name or self.APPLICATION, name)
            color = QtGui.QBrush(QtGui.QColor(self.APPLICATION_COLOR))
            combo.setItemData(0, color, QtCore.Qt.ForegroundRole)
            combo.setCurrentIndex(max(combo.findData(shown or ""), 0))
        finally:
            combo.blockSignals(blocked)

    def _on_ui_picked(self, _index: int) -> None:
        if self.ui_name:
            self._load_ui(self.ui_name)
        self.footer.setStatusText("")
        self.populate()

    def _on_hide_empty(self, on: bool) -> None:
        self._settings.setValue("hide_empty_uis", on)
        shown = self.ui_name
        self._list_uis()
        if self.ui_name != shown:
            self.populate()

    # ------------------------------------------------------------------ rows
    def target_at(self, row: int) -> Tuple[str, Optional[str]]:
        """What table row *row* maps: ``(icon name, button key or None)``."""
        return tuple(self.table.item(row, self.COL_NAME).data(QtCore.Qt.UserRole))

    def row_of(self, name: str, button: Optional[str] = None) -> Optional[int]:
        """The table row that maps icon *name* (on *button*), or None."""
        rows = range(self.table.rowCount())
        return next((r for r in rows if self.target_at(r) == (name, button)), None)

    def select(self, name: str, button: Optional[str] = None) -> bool:
        """Select the row that maps icon *name* (on *button*); False with none."""
        row = self.row_of(name, button)
        if row is None:
            return False
        self.table.selectRow(row)
        return True

    def selected(self) -> Optional[Tuple[str, Optional[str]]]:
        """What the selected row maps, as :meth:`target_at`; None with none."""
        rows = self.table.selectionModel().selectedRows()
        return self.target_at(rows[0].row()) if rows else None

    # ------------------------------------------------------------------ edit
    def map_icon(
        self, name: str, drawing: Optional[str], button: Optional[str] = None
    ) -> None:
        """Show *drawing* for icon *name*, or on *button* alone (None: reset it)."""
        row = self.row_of(name, button)
        label = name if row is None else self.table.item(row, self.COL_NAME).text()
        IconManager.icon_map.set(name, drawing, button)
        self._after_edit(f"{label} → {IconManager.resolve(name, button)}")

    def reset_row(self, row: int) -> None:
        """Take back what table row *row* maps."""
        name, button = self.target_at(row)
        self.map_icon(name, None, button)

    def reset_list(self) -> None:
        """Take back every change of the list shown, and no other's."""
        ui_name = self.ui_name
        IconManager.icon_map.clear(
            ui_name and [k for k in IconManager.icon_map.buttons() if self._ui_of(k) == ui_name]
        )
        self._after_edit("Every row reset")

    def _after_edit(self, status: str) -> None:
        self._preset_mgr.refresh_modified_state()
        self.populate()
        self.footer.setStatusText(status)

    def _on_drawing_picked(self, item: QtWidgets.QListWidgetItem) -> None:
        target = self.selected()
        if target is None:
            self.footer.setStatusText(self.HINT)
            return
        name, button = target
        self.map_icon(name, item.data(QtCore.Qt.UserRole), button)

    # --------------------------------------------------------------- presets
    def export_preset_data(self) -> dict:
        return IconManager.icon_map.export()

    def import_preset_data(self, data: dict) -> None:
        IconManager.icon_map.replace(data)
        self.refresh()

    # ------------------------------------------------------------------ show
    def event(self, event):
        # A panel may have been opened since this window was last in front.
        if event.type() == QtCore.QEvent.WindowActivate:
            shown = self.ui_name
            self._list_uis()
            if shown:
                self.populate()
        return super().event(event)

    def showEvent(self, event):
        self.refresh()  # icon folders may have been registered since
        super().showEvent(event)

    def _fit_to_content(self) -> None:
        """Keep the size it was built at: fitted to its list, the window would
        be a sliver for a UI's one button and the screen's height for the rest."""

    def _on_theme_changed(self, widget, *_theme) -> None:
        if widget is self:
            self.refresh()  # an item's icon is drawn once, in the color of then

    def refresh(self) -> None:
        """List the drawings, the UIs and the rows again, keeping what is picked."""
        self.grid.clear()
        for name in IconManager.names():
            item = QtWidgets.QListWidgetItem(self._glyph(name), "")
            item.setData(QtCore.Qt.UserRole, name)
            item.setToolTip(name)
            item.setSizeHint(QtCore.QSize(self.GRID_CELL, self.GRID_CELL))
            self.grid.addItem(item)
        self._filter_drawings()
        self._list_uis()
        self.populate()

    def populate(self) -> None:
        """Fill the table with each icon or button, as it is drawn now."""
        selected = self.selected()
        ui_name = self.ui_name
        rows = self._button_rows(ui_name) if ui_name else [(n, n, None) for n in IconManager.names()]
        blocked = self.table.blockSignals(True)
        try:
            self.table.horizontalHeaderItem(self.COL_NAME).setText("Button" if ui_name else "Icon")
            self.table.setRowCount(0)
            self.table.setRowCount(len(rows))
            for row, (label, name, button) in enumerate(rows):
                drawing = IconManager.resolve(name, button)
                item = QtWidgets.QTableWidgetItem(self._glyph(drawing), label)
                item.setData(QtCore.Qt.UserRole, (name, button))
                item.setToolTip(label)  # a button's may be wider than the column
                self.table.setItem(row, self.COL_NAME, item)
                cell = QtWidgets.QTableWidgetItem(drawing)
                if name in IconManager.icon_map.own(button):
                    self.table.actions.set(row, self.COL_RESET, "own")
                elif drawing == name and not ui_name:
                    cell.setText("")  # an icon drawn as itself: nothing to read
                else:
                    cell.setToolTip("Not changed in this list.")
                self.table.setItem(row, self.COL_DRAWING, cell)
        finally:
            self.table.blockSignals(blocked)
        self.footer.setDefaultStatusText(self.HINT if rows else self.HINT_EMPTY)
        self._filter_rows()
        if not (selected and self.select(*selected)):
            self._mark_current_drawing()

    def _button_rows(self, ui_name: str) -> List[Tuple[str, str, str]]:
        """``(label, icon name, key)`` of each of the UI's buttons that shows an
        icon now, and of each changed one that is not alive."""
        live = {k: w for k, w in IconManager.buttons().items() if self._ui_of(k) == ui_name}
        targets = {(IconManager.registered_info(w)["name"], key) for key, w in live.items()}
        for key in IconManager.icon_map.buttons():
            if self._ui_of(key) == ui_name:
                targets.update((name, key) for name in IconManager.icon_map.own(key))
        rows = [(self._button_label(key, live.get(key)), name, key) for name, key in targets]
        return sorted(rows, key=lambda row: (row[0].lower(), row[1:]))

    @staticmethod
    def _button_label(key: str, button: Optional[QtWidgets.QAbstractButton]) -> str:
        """What the button says: its text, else its tooltip's first line, else
        its object name."""
        for text in (button.text(), button.toolTip()) if button is not None else ():
            if QtGui.Qt.mightBeRichText(text):
                text = QtGui.QTextDocumentFragment.fromHtml(text).toPlainText()
            elif text == button.text():  # "&Save" reads Save, "A && B" reads A & B
                text = re.sub("&(.)", r"\1", text)
            if text.strip():
                return text.strip().splitlines()[0].rstrip(".")
        return key.rpartition("/")[2]

    def _glyph(self, drawing: str) -> QtGui.QIcon:
        color = self.style.get_icon_color(self)
        return IconManager.render(drawing, (self.GLYPH, self.GLYPH), color)

    def _mark_current_drawing(self) -> None:
        """Select, in the grid, the drawing the selected row shows."""
        target = self.selected()
        drawing = IconManager.resolve(*target) if target else None
        self.grid.clearSelection()
        for index in range(self.grid.count()):
            item = self.grid.item(index)
            if item.data(QtCore.Qt.UserRole) == drawing:
                self.grid.setCurrentItem(item)
                return

    def _filter_rows(self) -> None:
        """Hide the rows whose name and drawing both miss the list's filter."""
        passes = self._filter_of(self.le_filter)
        columns = (self.COL_NAME, self.COL_DRAWING)
        for row in range(self.table.rowCount()):
            words = [self.table.item(row, col).text() for col in columns]
            self.table.setRowHidden(row, not passes(*words))

    def _filter_drawings(self) -> None:
        """Hide the drawings whose name misses the icons' filter."""
        passes = self._filter_of(self.le_icons)
        for index in range(self.grid.count()):
            item = self.grid.item(index)
            item.setHidden(not passes(item.data(QtCore.Qt.UserRole)))

    @staticmethod
    def _filter_of(field: LineEdit) -> Callable[..., bool]:
        """Whether any of some words pass what *field* holds now, as a function."""
        patterns = field.option_box.find_option(FilterOption).patterns()
        return lambda *words: patterns is None or bool(
            ptk.filter_list(
                [words],
                inc=patterns,
                nested_as_unit=True,
                ignore_case=True,
                negate_prefix=NEGATE_PREFIX,
            )
        )
