# Widgets

UITK ships enhanced versions of every common Qt widget. Each inherits from its Qt base plus a set of mixins that add lazy `.menu` / `.option_box`, rich text, state persistence, attribute bulk-setting, and icon theming.

**Nav**: [← README](README.md) · [User Guide](USER_GUIDE.md) · [Slots](SLOTS.md) · [Marking Menu](MARKING_MENU.md) · [Architecture](ARCHITECTURE.md) · [Cookbook](COOKBOOK.md) · [API](API_REFERENCE.md)

---

## Using the widgets in Qt Designer

Launch Designer through uitk and the widgets are in the widget box, under a **uitk** group, ready to drag onto a form:

```bash
python -m uitk.designer                 # empty Designer
python -m uitk.designer my_form.ui      # open a form
python -m uitk.designer --list          # print the catalog, don't launch
```

No promotion step. Designer instantiates the real class, so the form renders the actual widget — themed, with its own painting — and the property editor shows uitk's properties alongside the inherited Qt ones. Dropped widgets arrive with the ecosystem's naming convention already applied (`tb` for a `PushButton`, `cmb` for a `ComboBox`, `chk` for a `CheckBox`, …), containers accept child widgets, and rich-text fields open Designer's HTML editor.

Saving writes an ordinary `.ui` with the right `<header>`, so both load paths — `pyside6-uic` and the runtime `QUiLoader` — resolve the class with no extra wiring.

### If you launch Designer yourself

Point `PYSIDE_DESIGNER_PLUGINS` at the directory holding uitk's `register_uitk_widgets.py`, and make sure `uitk` is importable from Designer's interpreter:

```python
from uitk import DesignerPlugin
env = DesignerPlugin.environment()   # PYSIDE_DESIGNER_PLUGINS + PYTHONPATH + UITK_DESIGNER
```

Needs **PySide6** (the only supported binding; it ships the Designer Python bindings this relies on). Existing values in both variables are preserved, so several packages can publish widgets into one Designer session.

### Publishing a downstream package's widgets

`register()` takes a scan location, so any package registers its own the same way:

```python
# mypkg/designer/register_mypkg_widgets.py  — the name must match register*.py
from uitk import DesignerPlugin
DesignerPlugin.register("widgets", base_dir=MYPKG_DIR, group="mypkg")
```

Then `python -m uitk.designer --plugin-dir <that dir> --python-path <mypkg import root>`.

### What lands in the widget box

Membership is derived, so a new widget module needs no registration: classes directly under the scanned directory are catalog entries; leading-underscore names, classes in subpackages (`optionBox/`, `editors/`, `sequencer/`, …), and window/dialog/popup classes are excluded. Override per class with `designer_spec`:

```python
class Region(QtWidgets.QWidget, ...):
    designer_spec = {"container": True, "object_name": "region", "size": (45, 45)}

class AlignedComboBox(QtWidgets.QComboBox):
    designer_spec = {"visible": False}        # internal helper, not a catalog entry
```

Keys: `visible`, `container`, `object_name`, `size`, `icon`, `tooltip`, `group`, and `string_properties` (`{"text": "richtext"}` to upgrade a string field's editor). Read per class, never inherited — a subclass doesn't adopt its parent's entry.

`icon` is an `IconManager` name (`"select"`, `"table"`, …), so a directory registered with `IconManager.register_icon_dir()` resolves too; an absolute path to an image file also works. Designer's widget-box API ignores SVG, so the resolved icon is written out as a PNG at registration — that happens in `register()`, which is why `collect()` stays a pure metadata query needing no `QApplication`.

### Promotion still works

For a form authored without the plugin, right-click → **Promote to…** with the module path as the header (`uitk.widgets.pushButton.h`). uitk's widgets are registered with the Switchboard regardless — `Switchboard.__init__` calls `registry.widget_registry.extend("widgets", base_dir=<uitk package dir>, recursive=True)`, anchored on the `uitk/` package root so subpackages like `sequencer/` are picked up too. Promotion just means Designer shows you a stock Qt widget while you author.

### Design time vs run time

A few widgets adapt to their environment in ways that would break a form being authored — `Header` hides itself beside a native title bar, `CollapsableGroup` restores a saved collapsed state, `Region` hides the children it reveals on hover. Each checks `self.is_design_time()` (`AttributesMixin`, backed by the `UITK_DESIGNER` environment variable) and stays inert in Designer. `Header` also skips title elision there, so a round-trip can't bake an ellipsis into the saved title.

---

## Universal enhancements

### `.menu` — lazy popup menu
Available on widgets that inherit `MenuMixin` (`PushButton`, `CheckBox`, `ComboBox`, `LineEdit`, `TextEdit`, `Label`, the spin boxes, `TreeWidget`, `TableWidget`, …). Creates the `Menu` instance on first access, not at widget-creation time.

```python
widget.menu.add("QCheckBox", setText="Auto-save", setObjectName="chk_auto")
widget.menu.add(["Option A", "Option B"])        # batch
widget.menu.add("QSeparator")
widget.menu.trigger_button = "right"             # open on right-click
widget.menu.hide_on_leave = True                 # auto-close on mouse leave
```

### `.option_box` — action panel beside the widget
Provided by `OptionBoxMixin` on `PushButton`, `ComboBox`, `LineEdit`, `Label`, and `SpinBox`. A container is injected that holds the widget plus a column of action buttons.

See [Option Box System](#option-box-system) below.

### `.set_attributes()` / `.set_flags()`
Bulk-set Qt attributes, call setter methods, and connect signals from kwargs.

```python
widget.set_attributes(
    setText="Save",
    setToolTip="Write to disk",
    clicked=self.save,
    setEnabled=True,
)
widget.set_flags(FramelessWindowHint=True, WindowStaysOnTopHint=True)
```

### Rich text & icons
`RichText` mixin lets any text-carrying widget accept HTML. `IconManager` (`uitk/managers/icon_manager.py`) is a theme-aware SVG icon loader — the active theme sets a default icon color via `IconManager.set_default_color`. Code asks for an icon by what it is for and the icon map says which drawing that is: a menu button asks for `"menu"` and draws vertical dots. People change it in the [Icon Editor](#icon-editor), across the application or on one button.

```python
button.setText('<b>Bold</b> and <i style="color:red;">Red</i>')
icon = sb.get_icon("save")    # registered icon, colored by the theme default
```

### Cursors
Every cursor change goes through `CursorManager` (`uitk/managers/cursor_manager.py`); nothing calls `QApplication.setOverrideCursor` / `restoreOverrideCursor` directly. The raw pair pops the *top* of the override stack, not the caller's own entry, so a missed or misordered pop strands a cursor over the whole application.

- `CursorManager.busy()` — application busy cursor for a `with` block. The slot dispatcher wraps every slot in one; `sb.busy_cursor()` reaches it from slot code that runs outside dispatch. Removes its own entry on exit wherever it sits, and yields to a native modal dialog while held.
- `OverrideCursorGuard(shape, is_live)` — an interaction cursor with no bounded end (the marking menu's gesture cross); a watchdog removes it the moment `is_live()` turns false.
- `CursorManager.suspend()` / `.drain()` — what a modal dialog / a non-modal viewer opened under a busy cursor uses to show natural cursors.
- `CursorManager.push(target, shape)` / `.pop(target)` — a gesture cursor on a widget **or graphics item** (closed hand while dragging, horizontal arrow while scrubbing). `pop` restores exactly what was there, an explicit cursor or none; variations inside the gesture are plain `setCursor` calls between the two.
- `CursorManager.heal_hover(widget, global_pos)` — from a `HoverMove`, re-runs Qt's enter dispatch when the widget is provably under the pointer yet `underMouse()` is False: the stale state in which per-widget cursors silently stop applying. `Header` and the size grip call it.

```python
with CursorManager.busy():                           # hourglass for the block; own entry removed after
    do_heavy_work()

CursorManager.push(self, QtCore.Qt.ClosedHandCursor)  # press
...                                                   # drag
CursorManager.pop(self)                               # release / cancel
```

### Tooltips
Every registered widget shows its tooltip through `TooltipPresenter` ([`mixins/tooltip_mixin.py`](../uitk/widgets/mixins/tooltip_mixin.py)) instead of Qt's raw display. `MainWindow.register_widget` hands each widget to `TooltipPresenter.manage`, which also covers what a view draws: an item view's items and a combo box's popup list (`ToolTipRole`), and a graphics view's items. uitk's own composites (header, footer, menus, option boxes, panels, the sequencer) manage the parts they build in code, which are never registered, and a `WindowPanel` hands over its whole tree at each show (whatever a subclass builds into `body_layout`). The presenter changes two things:

- **Width.** Qt never wraps a *plain* tooltip until it is wider than the screen, so a three-sentence `.ui` tooltip shows as one line 1300+ px wide. It squeezes a short *rich* one to a narrow column. `TooltipFormat.wrap` breaks both at `WRAP_WIDTH` (60) characters. A line may run up to `WRAP_SLACK` (15) characters longer, but only to finish its sentence. Authored line breaks, paragraphs, list items and `<pre>` are kept. Plain text stays plain.
- **Display time.** Qt shows a tooltip for 10 s plus 40 ms per character past 100. `TooltipFormat.display_ms` gives 10 s plus 400 ms per visible word, and never less than Qt's time. Set `TooltipPresenter.DYNAMIC_DURATION = False` to go back to Qt's timer. A widget's own `setToolTipDuration()` always wins.

**Inactive windows.** Qt shows a tooltip only under the active window (or a window parented to it), so a tool panel beside the window last clicked shows none until it is clicked. A window uitk makes shows its tooltips either way: `MainWindow`, `WindowPanel` and every promoted popup (`Menu`, `ExpandableList` flyouts) set Qt's `WA_AlwaysShowToolTips` on themselves. Qt reads that attribute from the top-level window alone, so a top-level window built without those primitives sets it itself; never set it on a host application's window. One window opts out with `MainWindow(..., WA_AlwaysShowToolTips=False)` or `ui.set_attributes(WA_AlwaysShowToolTips=False)`. There is no switch to turn tooltips off: only a tooltip handed to the presenter could be withheld, and a widget a slot builds in code (a cell's label, a `QMenu`) shows its own.

Text that has to be computed at hover time is a **bound provider**, which the presenter calls first. Don't use a separate filter that rewrites the tooltip on `QEvent.ToolTip`: Qt runs filters newest-first, so the presenter shows the text and consumes the event before an older filter ever sees it.

```python
widget.tooltip.bind(lambda: f"Current value: {self._state}")   # or sb.tooltip.bind(w, fn)
self.sb.tooltip.manage(unregistered_widget)                     # a widget uitk never registers
TooltipPresenter.show_text(pos, text, widget)                   # instead of QToolTip.showText
```

### Overflow arrows on scroll views
`OverflowIndicator` (`uitk/widgets/overflow_indicator.py`) marks the vertical edges of a scroll view that have content past them: an arrow at the bottom while more rows lie below, one at the top while the first rows are scrolled out of view, neither once everything fits. It reads the vertical scrollbar's value and range, so hidden rows and filtered models come out right and a popup that hides its bar is served the same. `ComboBox` / `WidgetComboBox` popups, `TreeWidget` and `TableWidget` carry one by default; any other `QAbstractScrollArea` (a text log, a `QScrollArea`) opts in with one call:

```python
OverflowIndicator.attach(text_edit)          # idempotent; returns the one indicator
OverflowIndicator.of(view).shown_edges       # () / ("bottom",) / ("top", "bottom") / ("top",)
OverflowIndicator.of(view).detach()
```

It is a mouse-transparent sibling stacked above the viewport -- never a viewport child, which `viewport().scroll()` would drag along with the rows -- sized from the view's font and colored from its palette (band: `Base` fading over the content; arrow: `Text`).

### Window height follows content
`WindowHeight` ([managers/window_height.py](../uitk/managers/window_height.py)) is the one implementation of "my content changed -- follow it": `adjust_by(window, delta, baseline=)` applies a pixel delta and keeps height the user added by hand; `fit_to_content(window)` snaps to what the content needs. A caller holding a widget rather than a window uses `fit_host(widget)`, which fits the widget's window its own way (a `MainWindow`'s `fit_height_to_content`, else `adjustSize`). `fit_host_later(widget)` is the same a turn of the event loop later -- the form for a widget that has just shown or hidden parts of itself, since a container asked while still hiding children measures the layout it is leaving; calls for one window in one turn fit it once. `FieldVisibility` and the color editors use it.

A window not on screen is not fitted when asked. A `MainWindow` shown before is fitted once on its next show, since only its first show sizes it; one never shown yet is left to that first show, which fits or restores its size. Any other hidden window is left alone.

```python
self.advanced.setVisible(on)
WindowHeight.fit_host_later(self.advanced)
```

### Quitting inside a host
A host that owns the `QApplication` and quits without finalizing Python (Maya) runs PySide's teardown at DLL detach with the interpreter still up, and it faults on two shapes, filing a crash dump on quit: a C++-created object that a live wrapper keeps as a *referred object* (PySide's reference for `setModel`, `setScreen`, the return of `windowHandle()` and the like), and a static Qt object -- the pixmap cache -- that an application-wide event filter was handed, which PySide tagged when it wrapped it. `HostExitGuard` (`uitk/managers/host_exit_guard.py`) clears both on `aboutToQuit`. Every `Switchboard` arms it, and it arms only for an application Python did not create (a standalone process finalizes Python itself). Nothing is deleted, but a Python reference kept to one of those objects is dead after `aboutToQuit`: fetch it again from its getter. An application-wide event filter hands each object it sees to `note` -- uitk's three do:

```python
def eventFilter(self, obj, event):
    HostExitGuard.note(obj)  # first line; returns at once while disarmed
    ...

HostExitGuard.arm()      # idempotent; False for a Python-created application
HostExitGuard.release()  # what aboutToQuit runs; returns how many it cleared
```

---

## The widget catalog

| Widget | Key additions |
|:---|:---|
| [`PushButton`](#pushbutton) | `.menu`, `.option_box`, rich text |
| [`CheckBox`](#checkbox) | `.menu`, `.option_box`, tristate helpers |
| [`ComboBox`](#combobox) | `.add()` fluent API, header, custom popup, deletion signal |
| [`LineEdit`](#lineedit) | `.set_action_color()` (valid/invalid/warning/info), `.option_box` clear button |
| [`TextEdit`](#textedit) | Log-ready, HTML-aware |
| [`Label`](#label) | `clicked` / `released` signals, `.menu`, `.option_box` |
| [`SpinBox`, `DoubleSpinBox`](#spinboxes) | Unified int/float, custom display values, wheel-step; `.option_box` on `SpinBox` |
| [`Slider`](#slider) | `.menu`, `.option_box` |
| [`TreeWidget`](#treewidget) | `.add()` hierarchical, type icons, `set_action_color`, batch actions, column config |
| [`TableWidget`](#tablewidget) | `.add(data, headers=...)`, section rows, action colors |
| [`Menu`](#menu) | `.add()` accepts widget classes, lists, dicts; built-in presets/defaults buttons |
| [`Header`](#header) | Draggable, `config_buttons(...)`, `toggled` signal |
| [`Footer`](#footer) | Status text, default message, size grip, action buttons |
| [`CollapsableGroup`](#collapsablegroup) | Collapsible section, persisted expand state |
| [`ColorSwatch`](#colorswatch) | Color picker, `colorChanged` signal |
| [`ProgressBar`](#progressbar) | `started`, `progressChanged`, `finished`, `cancelled` |
| [`MessageBox`](#messagebox) | Styled, HTML content |
| [`Region`](#region) | Layout region (shown on mouse-over) |
| [`Separator`](#separator) | Visual divider |
| [`AttributeWindow`](#attributewindow) | Popup attribute editor (Menu-based) |
| [`ExpandableList`](#expandablelist) | Tree-in-a-combo with cascading sublists |
| [`WidgetComboBox`](#widgetcombobox) | ComboBox holding arbitrary widgets |
| [`ToolBox`](#toolbox) | Enhanced tabbed container |
| [`WindowPanel`](#windowpanel) | Header / body / Footer window shell |
| [`TextViewBox`](#textviewbox) | Read-only rich-text viewer window |
| [`TextEditLogHandler`](#texteditloghandler) | Python `logging.Handler` routing logs into a TextEdit |
| [`ScriptOutput`](#scriptoutput) | Host-agnostic syntax-highlighted console |
| [`ImageView`, `CompareView`](#imageview-and-compareview) | An image to inspect (zoom about the cursor, pan, overlays, a wipe); two images compared (split, side by side, blink, one alone) |
| [`MenuButton`](MARKING_MENU.md) | Marking-menu navigation button — covered in [MARKING_MENU.md](MARKING_MENU.md) |

Complex packages:

| Package | What it provides |
|:---|:---|
| [`sequencer/`](#sequencer-package) | Full video/animation timeline — `SequencerWidget`, `ClipData`, `TrackData`, `ScrubPlayer`, keyframes, markers, transport controls |
| [`editors/`](#editors-package) | `EditorPanel`, `StyleEditor`, `ColorMappingEditor`, `ShortcutEditor`, `SwitchboardBrowser`, `PresetEditor` — exposed via `sb.editors` |
| [`delegates/`](#delegates) | Item delegates — icon centering, in-cell choice/shortcut capture, row-selection border, a number as a bar |
| [`marking_menu/`](MARKING_MENU.md) | Radial gesture menu — see dedicated doc |
| [`optionBox/`](#option-box-system) | Pluggable option system — `ClearOption`, `BrowseOption`, `PinValuesOption`, `RecentValuesOption`, `OptionMenuOption`, `ContextMenuOption`, `ActionOption`, `MenuOption` |

---

## PushButton

`uitk/widgets/pushButton.py` — `QPushButton` + `MenuMixin`, `OptionBoxMixin`, `AttributesMixin`, `RichText`, `TextOverlay`.

```python
def btn_export_init(self, widget):
    widget.setText('<b>Export</b>')
    widget.menu.add("QCheckBox", setText="Include hidden", setObjectName="chk_hidden")
    widget.option_box.menu.add("QPushButton", setText="Export Settings...",
                               setObjectName="btn_settings")
```

## CheckBox

`QCheckBox` + mixins. Default signal `toggled(bool)`.

```python
def chk_wrap(self, checked):
    self.ui.txt_content.setLineWrapMode(
        QtWidgets.QTextEdit.WidgetWidth if checked
        else QtWidgets.QTextEdit.NoWrap
    )
```

## ComboBox

`QComboBox` with a fluent `.add()` API and extra signals.

```python
def cmb_preset_init(self, widget):
    widget.add(["Fast", "Balanced", "Quality"], header="Render preset")
    # Or with data:
    widget.add({"Fast": low_settings, "Balanced": mid_settings, "Quality": hi_settings})
```

**Signals**: `before_popup_shown`, `on_editing_finished(str)`, `on_item_deleted(str)`.

**Methods**: `add(x, data=None, header=None, header_alignment="left", clear=True, restore_index=False, ascending=False, …)`, `add_header(text)`, `add_single(item, data, ascending)`.

**Renaming the current item**: `setEditable(True, commit_on_enter=True)` opens a rename session, and so do `begin_rename()` and `rename_on_double_click`. Enter commits the typed text into the current item (`on_editing_finished`) and does nothing else; Up, Down, PageUp, PageDown and the wheel never step to another item. A plain `setEditable(True)`, or the `.ui` `editable` property, keeps Qt's Enter: the typed text is appended or selected, made current and `activated`.

## LineEdit

Adds semantic "action colors" that tint the field based on validation state.

```python
def txt_path(self, text, widget):
    if os.path.isfile(text):
        widget.set_action_color("valid")     # green tint
    elif text == "":
        widget.set_action_color("inactive")  # muted
    elif text.startswith("~"):
        widget.set_action_color("warning")   # amber
    else:
        widget.set_action_color("invalid")   # red tint
```

Available keys: `valid`, `invalid`, `warning`, `info`, `inactive`. Colors come from the active theme palette (`ACTION_VALID_FG/BG`, etc.).

`set_validator("file" | "dir" | "path" | "url" | "file_or_url" | callable)` wires a debounced `textChanged` → predicate → action-color pipeline and emits `validated(bool, str)`. The URL presets accept an `http(s)` address on shape and install the reachability probe below automatically (`ptk.RemoteFile.probe`, which also rewrites a Google Sheets share link and refuses a sign-in page); `invalid_tooltip` may be a callable `(message) -> str` to wrap the probe's reason in a rich tooltip. A check that needs a round trip (a URL probe) goes in `deferred=`: it runs on a worker thread after the predicate passes, the field shows `info` + `pending_tooltip` meanwhile, and the answer (`bool` or `(bool, message)`) sets the final color and emits `validated` again; a late answer for text since replaced is dropped. A commit handler that fetches or opens the value itself calls `validate_now(run_deferred=False)` so its own result stands.

Combine with `option_box.enable_clear()` for a clear-on-right button.

**Editing shortcuts are the field's own.** `Ctrl+A`, the copy/paste family and word-delete stay with the focused field even when the host binds the same sequence — `LineEdit` inherits `ShortcutGuardMixin`, and `MainWindow` registration installs the filter form on plain `.ui`-declared `QLineEdit`s (and on a combo/spin box's editor), so nothing needs promoting. A read-only field keeps Copy and Select All and releases the writes. Never claim a chord back with a `QApplication`-level event filter: that sits upstream of the protocol this relies on and outranks every focused field in the process — use an `ApplicationShortcut`-scoped `QShortcut` instead.

## TextEdit

Enhanced `QTextEdit`. Pair with `TextEditLogHandler` to make it a live log viewer:

```python
import logging
from uitk.widgets.textEditLogHandler import TextEditLogHandler

logger = logging.getLogger("my_app")
logger.addHandler(TextEditLogHandler(self.ui.txt_log))
logger.setLevel(logging.DEBUG)
```

## Label

Emits `clicked` and `released` signals (Qt's `QLabel` has neither). Default signal: `released`. Also carries `.menu` and `.option_box`.

## SpinBoxes

`SpinBox` (`uitk/widgets/spinBox.py`) is a unified int/float spin box with custom display values (`setCustomDisplayValues`) and `.option_box`. `DoubleSpinBox` adds modifier-driven wheel stepping without the option box.

Common pattern — coalesce rapid edits, disable mid-edit emissions:

```python
def spn_start_init(self, widget):
    widget.debounce = 400              # slot-level debounce — see SLOTS.md
    widget.setKeyboardTracking(False)
```

**Wheel stepping is position-gated.** A wheel moves the value only where it
lands on the drawn value — within `wheel_margin` px (32) of it, plus the box's
chrome where the step arrows sit. Anywhere else on a field the layout stretched
wide -- inside something that can scroll -- the event is left unaccepted so Qt
hands it to the parent and the panel scrolls, instead of a value changing under
a cursor that was only passing over it. With nothing above the box to scroll,
the box keeps the wheel wherever it lands. The rule is uniform: the modifier ladder (`Ctrl` ×10, `Ctrl+Shift` ×100,
`Alt` ÷10, `Ctrl+Alt` smallest) picks the step *size*, position decides whether
there is a step at all. The gate applies only to a box with 96 px of field
beside its value (on its emptier side) — a calibration that stays put when you
widen the margin: the
ecosystem's house 70 px panel field has no such room, so it keeps every wheel,
while a field stretched across a row gives up everything past the number.

```python
widget.wheel_margin = 64               # a small value in a large field
widget.wheel_margin = None             # no gate: any wheel on the box steps
```

Settable per instance, per subclass (a class default), or declaratively —
`SpinBox(wheel_margin=None)` / `set_attributes(wheel_margin=40)`.

## Slider

`uitk/widgets/slider.py` — `QSlider` + `MenuMixin`, `OptionBoxMixin`, `AttributesMixin`. No added API of its own — it exists so sliders get `.menu` and `.option_box` support like the other input widgets.

## TreeWidget

A `QTreeWidget` extended with a high-level `.add()`, hierarchical icons, and per-item action colors.

```python
def tree_nodes_init(self, widget):
    widget.setHeaderLabels(["Name", "Type", "Path"])
    root = widget.create_item(["Scene", "scene", "/"])
    widget.set_item_type_icon(root, "folder")
    for name in ("cube1", "sphere1"):
        widget.create_item([name, "mesh", f"/{name}"], parent=root)
    widget.expand_all_items()

def tree_nodes(self, item, column):
    self.ui.lbl_status.setText(item.text(0))
```

`create_item(text, data=None, parent=None)` returns the `QTreeWidgetItem` (a list of strings fills columns). `add(data, headers=None, clear=True, parent=None)` bulk-loads dicts/lists as hierarchy (dict keys become parents, values children).

Methods: `add`, `create_item`, `set_item_type_icon`, `set_item_data`, `set_action_color`, `expand_all_items`, `collapse_all_items`, `set_selection_mode`, `enable_column_config` / `restore_column_state` (see [column config](#column-config)), `enable_row_tags` (see [row tags](#row-tags)).

Row grounds are the tree's own, immune to a host's sheet: each cell is laid on the view's base, then `alternateRowColor` on every other row while `alternatingRowColors` is on (until a panel sets one, the theme's `ALTERNATE_BACKGROUND`, which it sets as `defaultAlternateRowColor`; a color a panel set survives a repolish), `set_column_tint(column, color)`, the row's `childRowColor` / `parentRowColor` and the item's own background. A row with a row color doesn't alternate, because that color is its ground. A row's ground also runs under its indentation, so a tinted row reads as one band.

```python
tree.setAlternatingRowColors(True)               # the top rows alternate
tree.setChildRowColor(QtGui.QColor(0, 0, 0, 56))  # each parent's children: one darker band
tree.set_column_tint(0, QtGui.QColor(0, 0, 0, 36))
```

The tree draws its own hierarchy. Each row hangs from its parent's expander by a guide line, so every level reads as one line down from its parent. The expander is an 11 px thin-walled box with a plus or a minus (`set_icon_style("arrows")`: a chevron; an unknown style raises `ValueError`). Both are drawn in the tree's text color, so they follow the theme, and the expander under the pointer lights up. `enable_hierarchy_icons(False)` hands the branches back to Qt's style (the theme styles no `::branch`, so the style draws its own expanders, as it does in every other tree). `set_row_height(px)` gives every row one height (16 by default); a tree whose cells hold widgets sets at least their height to keep its rows even.

A long name reads by its end with `set_cell_tail(item, column, start)`. The text before `start` (a path's parents) is faded and cut from its left when the column is narrow, and the rest (the leaf) shows whole, semi-bold. `None` makes it plain text again.

```python
tree.set_row_height(20)
path = "PUMP|HOUSING|ACCESS_PANEL"
item = tree.create_item([path])
tree.set_cell_tail(item, 0, path.rindex("|") + 1)  # "PUMP|HOUSING|" faded, "ACCESS_PANEL" whole
```

## TableWidget

```python
def tbl_rows_init(self, widget):
    widget.add(
        [[1, "Alice", 30], [2, "Bob", 25]],
        headers=["ID", "Name", "Age"],
    )
    widget.add_section_row(widget, "Totals")   # static — spans all columns by default
```

`set_action_color(item, key, row=-1, col=-1)` tints cells using the same action-color keys as `LineEdit`.

See `uitk/widgets/table_actions.py` for bulk action helpers.

Host hooks:

- `edit_cell_as(row, column, text, on_commit, select=None) -> bool` opens a cell's inline editor on *text* instead of the cell's own, the stem (everything before the last dot) pre-selected -- an edit of part of a cell, such as renaming a file by its name inside its path cell. Enter hands the new text to `on_commit` once the editor has closed, if it changed; the cell is never written and no `cellChanged` fires. Esc cancels. False when the cell can't be edited this way (no item, not editable, an editor already open, a delegate other than the table's own).
- `set_sorted_cell(row, column, text, key, editable=False)` makes a cell that sorts by *key*, not its text, so `"900 KB"` sorts before `"2 MB"` (a cell with no key sorts first). Read-only unless *editable*.
- `context_menu_about_to_show` is emitted just before the row menu opens, so a host can fit the items to the selection (relabel, hide, disable).

```python
widget.set_sorted_cell(row, 2, "900 KB", 900_000)
widget.context_menu_about_to_show.connect(self._fit_row_menu)
widget.edit_cell_as(row, 1, os.path.basename(path), lambda name: self._rename(path, name))
```

### Column config

`TreeWidget` and `TableWidget` share one header option, `enable_column_config(settings=None, settings_key=None, locked=(), reorderable=False, hidden_by_default=(), default_order=())` + `restore_column_state()`: right-click the header for a checkable row per column, in the order the view shows them (ticked while shown); the last visible column and any `locked` ones can't be hidden; sections drag to reorder; the layout is saved on every change (`hidden_columns`, `column_order` under the `settings_key` branch) and applied by `restore_column_state()` once the headers are set. The option is `ColumnConfig` ([column_config.py](../uitk/widgets/column_config.py)), which attaches the same way to any plain `QTableWidget` / `QTreeWidget` (labels come from the model's header data):

```python
ColumnConfig.attach(table, settings=settings, settings_key="columns", locked=[0]).restore()
ColumnConfig.of(table).set_hidden(3)        # refused (False) for a locked or last column
ColumnConfig.of(table).set_order([2, 0, 1, 3])  # logical columns, left to right
```

`hidden_by_default` names optional columns, hidden until the user's own layout is saved; from then on the saved layout alone decides. `default_order` lists the logical columns left to right while the user has saved no order (a column added last by index, drawn where it belongs); it is never saved as theirs, and their own drag outranks it. `ColumnConfig.visibility_changed(column, hidden)` fires when a column is shown or hidden (through `set_hidden` or the menu), so a host fills a costly column only once it shows:

```python
table.enable_column_config(settings_key="files", hidden_by_default=[4])
ColumnConfig.of(table).visibility_changed.connect(
    lambda column, hidden: column == 4 and not hidden and self._fill_hashes()
)
```

`movable=False` keeps the header's order fixed -- for a header whose click sorts, since Qt turns any press on a movable header into a potential drag. `reorderable=True` moves reordering into the menu instead: its rows are a list that stays up, where a click shows or hides a column and a drag moves it (the press-move-release is the list's own, no `QDrag`).

A column's width behavior stays with the column wherever it goes. One that takes the spare width (`QHeaderView.Stretch`) goes on taking it; a fixed or content-sized one moved last stays that size. A view that fills with `stretchLastSection` -- which stretches a *position* -- has that fill handed to the column holding it (it becomes `Stretch`) before its first move, hide or restore. While every `Stretch` column is hidden, the last one showing fills instead of a gap opening at the right edge, and gets its own width back when one returns. A view with no stretching column, or one sizing a column itself (`set_stretch_column`), is left as it is.

### Row tags

`TreeWidget` and `TableWidget` share a second option, `enable_row_tags(settings=None, settings_key=None, defaults=None)` (the tree adds `inherit=True`): a color tag per row, shown as a slim strip down the view's left edge, set from a row of quick-pick swatches in the context menu. The option is `RowTags` ([row_tags.py](../uitk/widgets/row_tags.py)), which attaches the same way to any plain `QTreeView` / `QTableView`:

```python
tags = tree.enable_row_tags(settings=settings, settings_key="row_tags")
tags.set_tag([item_a, item_b], "tag3")          # the user's layer; None clears
tags.set_tag(section_items, "tag1", auto=True)  # a host's automatic layer, shown under it
tags.add_to_menu(menu, rows=None)               # QMenu or uitk Menu; None = the selection at the pick
tags.assigned.connect(lambda rows, slot: self._save(rows, slot))  # user picks only
```

A tag is a palette *slot* (`tag1`..`tag8`, `ptk.Palette.tags()` unless `defaults` names others), never a color: a right-click on a swatch recolors that slot, so every row holding it follows, and the palette is saved under the `settings_key` branch (`colors`). A tree row with no tag of its own shows its nearest tagged ancestor's color, fainter. Tags are kept beside the model, never in it, keyed by persistent index: a tag follows its row through sorts and moves and is dropped with it, writing one fires no `dataChanged` / `itemChanged` (a host's edit handling never hears it), and no empty table cell gains an item. The host keeps tags across reloads (`assigned` fires only on the user's picks, never on `set_tag`). The strip is an overlay above the viewport rather than a delegate, so it survives a host swapping delegates.

## Menu

The workhorse — a full standalone widget, not just a `QMenu`. See [uitk/widgets/menu.py](../uitk/widgets/menu.py) for the facade (construction, the show / hide lifecycle, placement); the rest is one collaborator per concept in [`widgets/menu_parts/`](../uitk/widgets/menu_parts/__init__.py) — layout and chrome, items, the trigger hook and `hide_on_trigger`, `hide_on_leave` and the transient family, the popup window and input grab, the Menu Actions section, persistent mode, item registration — each owning its state and holding the menu, so `Menu.<member>` stays the one surface. A subclass overrides the menu's real methods (the public surface, the Qt virtuals and slots, `add` and the private hooks the class comment lists); a forwarded private name reads, writes and instance-patches its part's member. Its popup mechanics — the screen clamp, the promotion to a frameless popup window, and the dismiss-on-host-move watcher — come from the popup kit [`widgets/popup/`](../uitk/widgets/popup/__init__.py), shared with `ExpandableList` flyouts, `MainWindow` and the option-box value popups.

### A search field

`menu.add_filter()` adds a search field as the next item: typing shows only the items added after it whose
text or tooltip holds every word typed, each section heading over one shown, and Return clicks the first.
It hides and shows only its own rows (one hidden for another reason stays hidden), and its text is never
saved between sessions.

### `.add()` is the universal entry

```python
menu.add("QPushButton", setText="Apply", setObjectName="btn_apply")   # by class name
menu.add(my_existing_widget)                                          # by instance
menu.add(["A", "B", "C"])                                             # shorthand list
menu.add({"Save": save_data, "Load": load_data})                      # with data
menu.add("QSeparator")                                                # visual
```

Added widgets are accessible by `objectName` on the menu: `menu.btn_apply.clicked.connect(...)`.

### Built-in Apply / Defaults / Presets bars

```python
widget.menu.add_apply_button = True    # "Apply" bar at bottom
widget.menu.add_defaults_button = True # "Restore Defaults"
widget.menu.add_presets = True         # Preset combo + option-box toolbar (Refresh/Save/menu)
widget.menu.presets.preset_dir = "~/.myapp/presets"  # custom preset dir
```

**Restore Defaults** speaks the grammar every defaults control shares ([`ResetGesture`](../uitk/managers/reset_gesture.py)): **Click** resets the menu's fields to their defaults (saved, else factory); **Shift + Click** makes the current values the defaults (persisted by the window's `StateManager.save_defaults`); **Ctrl + Shift + Click** forgets them — back to factory. The tooltip teaches it, the button text previews the action while a modifier is held, and the result flashes on the button. A per-field `ResetOption` uses the same grammar plus its Alt/Ctrl bypass. To give any button it: `ResetGesture(button, state=window.state, widgets=fields)`.

### Layout & behavior flags

```python
menu.trigger_button = "right"       # "left"/"right"/"middle"/"any"/"none", Qt button, or tuple
menu.hide_on_leave = True
menu.hide_on_trigger = True         # dismiss after an item is triggered (off by default)
menu.set_hide_on_trigger(item, False)  # per-item include/exclude (None clears the override)
menu.position = "bottom"            # "bottom", "right", "cursorPos", a coord pair, or a widget
menu.add("QPushButton", row=0, col=1)  # grid placement via add(row=…, col=…, rowSpan=…, colSpan=…)
```

### Signals
`on_item_added(widget)`, `on_item_interacted(widget)`, `on_hidden()`.

## Header

Draggable header bar for frameless windows. Provides standard window controls. The open-hand cursor closes while the window is being dragged and reopens on release.

```python
from pythontk import TooltipFormat

fmt, kbd = TooltipFormat.fmt, TooltipFormat.kbd

def header_init(self, widget):
    widget.config_buttons("menu", "minimize", "maximize", "pin")
    widget.menu.add("QComboBox", setObjectName="cmb_theme", addItems=["Dark", "Light"])
    widget.set_help_text(fmt(
        title="My Tool",
        body="One-line summary.",
        steps=["Select objects.", "Press <b>Run</b>."],
        sections=[("Keyboard", [f"{kbd('Ctrl', 'Z')} — undo"])],
        notes=["Requires the Foo plugin."],
    ), url="https://github.com/me/my_tool/blob/main/docs/my_tool.md")
```

Button keys: `refresh`, `menu`, `help`, `collapse`, `minimize`, `maximize`, `fullscreen`, `pin`, `hide`.

**One dismissal button per header.** `pin` hides the window too, so `pin` and
`hide` are alternatives: a list naming both keeps the first named
(`Header.DISMISS_BUTTONS`).

`help` is auto-added on first call to `set_help_text(...)` (no need to list it
in `config_buttons`). Hovering or clicking the `?` shows the **help card**: the
text laid out as a tooltip lays it out (`TooltipFormat.wrap`), capped at
`Header.HELP_MAX_SCREEN_SHARE` (0.6) of the screen's height — longer help
scrolls — and ending in a clickable *Full documentation* link when `url` is
given. Keep the card to what a user needs at the panel and put the rest in that
document. The text and link persist across `config_buttons` rebuilds.

Rich-text help is built via `TooltipFormat.fmt(...)` -- pythontk's
Qt-free tooltip DSL (`from pythontk import TooltipFormat`; slots reach the same
methods as `self.sb.tooltip.fmt(...)`) — supports `title`, `body`, `bullets`, `steps`, `rows`, `sections`, and
`notes` (italic muted callouts). Companion helpers: `kbd(*keys)` for
keyboard chips, `hl(text, color)` for inline color highlights.

`UiHandler.DEFAULT_STYLE["header_buttons"]` = `("menu", "collapse", "pin")` — applied if no buttons configured manually.

**Pin vs hide is a handler decision, not a per-panel one.** Which dismissal
button a window carries is its *window persistence* mode, owned by `UiHandler`
and editable per window in the UI Browser (see
[API_REFERENCE.md § Window persistence](API_REFERENCE.md#window-persistence)).
A panel's own `config_buttons(...)` in `header_init` still sets its **default**
— the handler only swaps `pin`/`hide` on it when the user made an explicit
choice, leaving `refresh` and everything else intact.

### Pin button: click-to-hide vs classic toggle

`Header(pin_on_drag_only=...)` selects what a pin-button *click* does:

| Mode | Click | Pin how? | Hover |
|:---|:---|:---|:---|
| `False` (widget default) | pin / unpin (unpin hides) | click the button | standard |
| `True` | hides the window, in either pin state | drag the header | red background; close icon while unpinned |

The `True` mode turns the pin into a one-click dismiss and advertises it: the
button paints red on hover (QSS keys the `pinHides` dynamic property) and, while
unpinned, swaps to the close glyph — so it reads as the hide button it acts as.
Assignable on a live header (`header.pin_on_drag_only = True`, `None` to
re-follow the default); the visuals re-sync, including across `config_buttons`
rebuilds.

The constructor default is `None` = *follow the process-wide default*
(`Header.set_default_pin_on_drag_only`, initially `False`). That default is
owned by the **`UiHandler.pin_click_hides`** preference (default `True`,
persisted in the handler's config branch): seeded at handler init and updated
on flip, so it reaches every header built without an explicit mode — tool
windows, **Menu chrome (option-box menus, persistent mode)**, and .ui-embedded
headers alike. Because headers resolve the mode at click/hover/show time, a
flip applies to open windows immediately — no relaunch, no per-header push.
An explicitly assigned `pin_on_drag_only` is a deliberate per-tool override
and always wins over the preference. The user-facing switch is the **UI
Browser → Browser Options → "Pin button hides (1-click)"** checkbox.

### Tap to open, hold to peek

`Header(pin_on_tap=...)` decides what an **auto-hide request** means for a
window that just appeared. A transient window is dismissed when the marking
menu's activation key is released (`request_hide`), so the gap between the
window showing and the request arriving is exactly how long the key was held
*after* the window came up:

| `pin_on_tap` | Released within `Header.PIN_ON_TAP_MS` (500ms) | Held longer |
|:---|:---|:---|
| `True` (default) | window **stays open** as a standard window: the pin button becomes its hide button until it hides | window hides (peek) |
| `False` (a window's opt-out) | window hides | window hides |

One key, both intents: hold it to glance at a tool and let it go, or let go
right away to keep the tool up. The header can't read the key itself — the
menu's key state sits on the far side of `MainWindow.request_hide` — so the
decision is made from `MainWindow.visible_duration_ms()`, which
`request_hide` passes to `Header.claim_hide_as_tap`; a claimed request pins
instead of hiding and returns `False` (not hidden).

Like `pin_on_drag_only`, the constructor default is `None` = *follow the
process-wide default* (`Header.set_default_pin_on_tap`, initially `True`),
owned by the **`UiHandler.pin_on_tap`** preference (default `True`) and
resolved at hide-request time, so a flip reaches open windows immediately.
An explicit per-header assignment always wins: a window that must dismiss on
every release opts out with `header.pin_on_tap = False`. The user-facing switch is the
**UI Browser → Browser Options → "Tap opens, hold peeks"** checkbox. The two
pin preferences are orthogonal: `pin_on_drag_only` is what a *click* does,
`pin_on_tap` is what an *auto-hide request* means.

### Collapse auto-pins

`toggle_collapse` (the `collapse` button) pins the window on the way *down*
when a `pin` button is present and the window is unpinned — a collapsed window
is a header-only strip, so an unpinned one that dismisses itself on focus loss
takes the whole UI with it. Same reasoning as `minimize_window`, which has
always pinned. Expanding does not unpin (a deliberate pin survives the round
trip). With no `pin` button configured, the pin state is left untouched.

## Footer

Status bar with integrated size grip. Opt-in on `MainWindow`: pass `add_footer=True` (default `False`) to lazily construct one when no `Footer` is embedded in the `.ui` file.

```python
self.ui.footer.setDefaultStatusText("Select an item to view details")  # fallback text
self.ui.footer.setText("Loaded 42 items", level="success")  # level: info/success/warning/error
self.ui.footer.setText("Moved 2 keys", color="#E0A0A0")  # a host's own color outranks the level
self.ui.footer.add_action_button("Refresh", callback=self.refresh)
```

The status text edits in place: `footer.edit_status(text, on_commit, on_cancel=None)`
swaps the label for a frameless line edit holding *text*; Enter (or focus
loss) calls `on_commit(text)`, Escape `on_cancel()`, and the label shows again
first; a second call cancels the edit it replaces. `footer.status_double_clicked` fires on a double-click of the text --
the cue an inline rename listens for (`is_editing_status` says one is open).

`add_action_button(states=[...])` makes a state-cycling toggle (same state
dicts as `option_box.set_action(states=...)`: optional `icon`/`color`/
`tooltip`/`callback` per state). Visuals are applied from state 0 at
creation and cycle on click; sync to app-owned state via
`btn.icon_states.current_state = i`. State colors are *pinned* — theme
sweeps never repaint them (see
[`IconStates`](../uitk/widgets/mixins/icon_states.py)).

A dry run's Apply is `FooterApply(footer, on_apply, text="Apply", tooltip=..., note=None)`
(same module): `arm(commit, note=None)` holds the call that would commit what the
preview showed and shows the button (built at the first arm) with a warning note,
"Dry run — Apply to commit"; a click hands that call to `on_apply(commit)`, which
runs it the panel's way; `disarm(*_)` (connect a "stales the preview" signal
straight to it) drops it and clears only the note it wrote; `pending` reads it.
`FormPanel`'s preview and tentacle's Naming and Material Updater panels use it.

Progress rides the footer too. `with self.ui.footer.progress(total=N,
text="…") as update:` drives the slim bar along the bottom edge —
`update(i, "step text")` per step, `update(None, "text")` to narrate without
moving it, Esc-hold cancels and `update()` then returns `False` — and
`sb.progress_adapter(update)` adapts it to a downstream
`progress_callback(current, total, message)`, syncing the bar's total from
the callback's. `busy=True` adds the spinner beside the status text on a
determinate bar whose single steps are long (a file write, an external
conversion); it is on by default for indeterminate (`total=None`) work,
where the 3px marquee is the only other sign of life. The spinner advances
on a timer while the event loop is free and on every `update()` tick while
a synchronous slot holds it, so a frozen spinner means a frozen host, never
a decorative one.

## CollapsableGroup

Checkable `QGroupBox` that shows/hides its contents. Collapse state persists via `SettingsManager` (keyed `CollapsableGroup/<objectName>/checked`; disable with `restore_state = False`). State is settled before window geometry restore — see [CHANGELOG.md entry](../CHANGELOG.md) for the settling rationale.

```python
def output_group_init(self, widget):
    widget.setChecked(True)   # start expanded
```

In a code-built form, `FormRows.add_section(title, setObjectName=...)` embeds one flush (0 px margins) and returns the form inside it; the fields added there are exposed on the outer form too, and a field a mode's `FieldVisibility` hid stays hidden when the fold opens.

```python
settings = rows.add_section("Settings", setObjectName="grp_settings")
settings.add("QSpinBox", setObjectName="spn_frames")
rows.spn_frames  # the same widget
```

## ColorSwatch

```python
widget.colorChanged.connect(lambda color: print(color.name()))
```

## ProgressBar

Lifecycle signals beyond Qt's standard:
`started`, `progressChanged(current, total)`, `finished`, `cancelled`.

## MessageBox

Styled dialog matching the active theme.

```python
result = sb.message_box("Save changes?", "Yes", "No", "Cancel")
result = sb.message_box("Overwrite 3 files?", "Override All", "Cancel", default="Cancel")
```

A button name Qt has a standard button for (`"Yes"`, `"YesToAll"`, case-insensitive) is that button; any other name is a button wearing that label, and the box answers with the label. `MessageBox.set_default_button(name)` (`message_box(..., default=)`) picks the button Enter answers -- for a prompt that can waive a safety check, name the safe one. Without buttons the box is a passive toast that closes itself (`timeout="auto"` times it to its text, `MessageBox.reading_time`); a box with buttons waits for its answer.

## Region

A `QWidget` that becomes visible on mouse-over. Used by `MarkingMenu` to define invisible "reveal" zones.

## Separator

`QFrame` HLine divider with an optional inline `title` label. Mouse-transparent — purely visual.

## AttributeWindow

`uitk/widgets/attribute_window.py` — a `Menu`-based popup editor for inspecting and modifying an object's attributes. Pass the target `obj` plus optional `get_attribute_func` / `set_attribute_func` callables to adapt any backend; populate with `add_attributes(attributes)`. Editor widgets are chosen per value kind by the registry in [`bridge/spec.py`](../uitk/bridge/spec.py) (bool / int / float / str / choice / path / file_list). Labels can be checkable (`checkable=True`, `single_check=True`).

Signals: `labelToggled(str, bool)`, `valueChanged(str, object)`, `refreshRequested()`.

## ExpandableList

A cascade-style list where each item can have a `sublist` of further items. Used heavily in tentacle for hierarchical type browsers.

```python
def list000_init(self, widget):
    widget.fixed_item_height = 18
    widget.apply_preset("expand_up")
    root = widget.add("By Type")
    for category, types in categories.items():
        w = root.sublist.add(category)
        w.sublist.add(sorted(types))

@Signals("on_item_interacted")   # custom signal — override needed
def list000(self, item):
    selection = item.item_text()
    ...
```

**Signals**: `on_item_added(item)`, `on_item_interacted(item)`.

**Presets**: `"expand_right"`, `"expand_left"`, `"expand_up"`, `"expand_down"`, `"expand_overlay"`, `"expand_overlay_left"` control cascade direction/placement.

## WidgetComboBox

A combo whose items can be arbitrary widgets (checkboxes, spinboxes). Used when a dropdown needs rich, interactive content rather than a flat item list.

```python
widget.add([
    (QCheckBox("Show types"), "Types"),
    (QCheckBox("Auto-expand"), "Expand"),
], header="VIEW OPTIONS")
```

**Row captions.** A checkbox labels itself, but a `ComboBox` / `QLineEdit` row renders as a bare control — and a placeholder disappears the moment the field holds a value. `set_row_label` adds a persistent caption inside the row:

```python
ui.set_attributes(field, set_row_label="Max Size (MB)")   # then add `field` as a row
```

It only stamps a `rowLabel` dynamic property; the caption is drawn by `_wrap_widget` in the marginless container every row already has, so nothing is reparented and row height (taken from the widget's own `sizeHint`) is unchanged. Captions are width-aligned on each `showPopup` so the fields line up. Style via `QLabel#widgetComboBoxRowLabel`. The item's display text is never painted under an embedded-widget row (the delegate blanks it) — it exists for `get_item_text` and the closed combo's line, not for rendering beneath the widget.

The attribute is **inert in any other host** — deliberately. Adding an option box to a `Menu` item replaces the grid-cell occupant, which drops the item out of `Menu.get_items()` and breaks that menu's focus/defaults handling; captions avoid that class of bug by never wrapping anything.

## ToolBox

Enhanced `QToolBox`. `.add(widget, text, icon=None)`.

## ImageView and CompareView

`ImageView` ([image_view.py](../uitk/widgets/image_view.py)) is an image to inspect: the wheel zooms
about the cursor, the middle button (or Space and the left button) pans, a double-click fits.
`set_image` takes a `QImage`, a `QPixmap`, or a numpy array (`uint8`, or float 0..1). Shapes drawn
over it are plain values in image pixels -- `set_overlays([{"key", "points", "closed", "color",
"label", "selected"}])` -- and a click names the one it lands on (`overlay_clicked(key)`, `None` for
the image). `hovered(x, y)` reports the image pixel under the cursor; `set_wipe(image, position)`
shows a second image past a vertical line the user drags (`wipe_moved`). Two views lock together
through `view_state()` / `set_view_state()` and `view_changed` (user zoom or pan only).
`set_file_drops(True)` takes local files dropped on the view and hands their paths to
`files_dropped(list)`; it is off by default, so a view that opens no file shows no drop.
`set_tool("rect" | "ellipse" | "polygon" | "line")` turns the left button into drawing one shape
(the middle button still pans; Esc drops the tool; a polygon closes on a double-click or Enter):
it arrives as `shape_drawn(name, points)` in image pixels -- a box's corners, a line's ends, a
polygon's corners. A new tool subclasses `ImageTool` (`press` / `move` / `release` / `finish`
answering True when the shape is done, `preview`, `result`) and registers with
`ImageView.register_tool(name, tool)`.

`CompareView` ([compare_view.py](../uitk/widgets/compare_view.py)) compares image A with image B:
`set_images(a, b)`, `set_labels(...)`, `set_mode()` one of `split` (B wiped over A), `side` (zoomed
and panned together), `blink` (B while Space is held), `a`, `b`. A third picture -- a difference --
is the caller's to make and show as A.

## WindowPanel

Themed top-level window shell with a `Header` / body / `Footer` layout — the base for standalone uitk windows (the [`EditorPanel` family](#editors-package) extends it). Subclasses populate `body_layout`; the header buttons, status text, and size-gripped footer come standard. `persist_geometry(settings)` opts in to saving/restoring window geometry; `WindowPanel.icon_button(...)` is a static icon-button helper (disabled, only its glyph fades; `closes=True` hovers red, like the header's own close button). Rows are added the way a `Menu` adds items: `panel.add(...)` places one in the panel's form (`panel.form`, a `FormRows`) and exposes it as `panel.<objectName>`; `clear_rows()` drops them and their names.

See [uitk/widgets/windowPanel.py](../uitk/widgets/windowPanel.py) (`WindowPanel`).

### FormRows

`FormRows` ([form_rows.py](../uitk/widgets/form_rows.py)) is that form region as a widget any layout can hold -- a page of a stacked panel, a section of a Switchboard window. `add(x, label=None, hint=None, tooltip=None, companions=(), label_align=None, **setters)` takes a widget-class name, an instance or a class, applies setter-style kwargs and signal connections, and places a row: caption on the left (every caption in one column), the field on the right, *companions* sharing the field's cell and graying out with it. A named widget is exposed as `rows.<objectName>`; `clear_rows()` drops rows and names; `add_section(title)` adds a fold (see [CollapsableGroup](#collapsablegroup)).

```python
rows = FormRows(page)
page.layout().addWidget(rows)
rows.add("QSpinBox", label="Frames", hint="How many frames to bake.", setObjectName="spn_frames")
rows.add("QLineEdit", label="Output", setObjectName="txt_out", companions=[browse_button])
rows.spn_frames.value()
```

### ModelBinding

`ModelBinding(read, write, applying=None)` ([managers/model_binding.py](../uitk/managers/model_binding.py)) keeps widgets in step with a model uitk never sees -- a scene setting, a record a build reads -- reached only through two callables: `read()` returns the model's values as a mapping, `write(field, value)` stores one. `bind(field, widget, getter=None, setter=None, signal=None)` binds a widget (its edit signal comes from `signal`, the widget's own `state_signal`, or its type; `getter` / `setter` convert between widget and model terms). A bound widget opts out of state restore, since the model owns its value. An edit writes the model; `refresh()` fills every widget from it and writes nothing back. Hook `refresh` to the model's change events: a refresh the model announces while one of the binding's own writes is landing is skipped, and a model that cannot be read is logged and leaves the widgets as they are. With `applying` (a context manager, such as the window's `ui.state.suppress_save`), a refresh runs inside it with the widgets' signals flowing; without, each widget's signals are blocked while it is filled.

```python
binding = ModelBinding(read=lambda: store.recipe.to_dict(),
                       write=lambda field, value: store.update(**{field: value}),
                       applying=self.ui.state.suppress_save)
binding.bind("duty", spn_duty, getter=lambda: spn_duty.value() / 100.0,
             setter=lambda v: spn_duty.setValue(round(v * 100)))
store.on_change(binding.refresh)
binding.refresh()
```

## TextViewBox

Read-only rich-text viewer window (`WindowPanel` subclass) whose parameters mirror `MessageBox` where they overlap. `setText` / `append_text` fill the body, `setStandardButtons("Ok", "Cancel", …)` adds a `QDialogButtonBox` from MessageBox-style names, and `clicked_button` reports which one closed it. Supports monospace and no-wrap modes for log/tabular content.

See [uitk/widgets/textViewBox.py](../uitk/widgets/textViewBox.py) (`TextViewBox`).

## TextEditLogHandler

A `logging.Handler` subclass that writes to a UITK `TextEdit`. Colors log records by level using theme palette colors.

```python
import logging
from uitk.widgets.textEditLogHandler import TextEditLogHandler

logger = logging.getLogger(__name__)
logger.addHandler(TextEditLogHandler(self.ui.txt_output))
```

## ScriptOutput

`uitk/widgets/scriptOutput.py` — a read-only, monospace, syntax-highlighted console for mirroring a DCC's script/output log. Host concerns are injected rather than baked in: `set_clear_callback()`, `set_context_menu_hook()`, `set_rules()` (regex `ScriptHighlightRule`s — coloring matches words like `Error` / `Warning` in the text itself, so a Maya reporter mirror and a Blender stdout redirect color identically), and `append_text()` to feed it. Pairs with [`TextEditLogHandler`](#texteditloghandler) for `logging` routing.

---

## Option box system

`uitk/widgets/optionBox/` — a pluggable action system attached to input widgets via `.option_box`.

Each option is a class extending `BaseOption` or `ButtonOption`. Multiple options can be combined.

| Option | What it does |
|:---|:---|
| `ClearOption` | Clear button for text input |
| `BrowseOption` | Opens a file / dir dialog, sets result on widget |
| `RecentValuesOption` | The field's last-N values with pins on top; a pin can be named, so a rule reads as a plain name ([details](../uitk/widgets/optionBox/README.md#recentvaluesoption--pinvaluesoption)) |
| `PinValuesOption` | The same popup with pins only (no history) |
| `OptionMenuOption` | Static dropdown of (label, callback) pairs |
| `ContextMenuOption` | Dynamic menu — provider callable returns items based on widget state |
| `ActionOption` | Generic icon button triggering any callback |
| `MenuOption` | Button that opens a pre-built `Menu` instance |

Further options ship in [`optionBox/options/`](../uitk/widgets/optionBox/options/): `ValueOption` (inline editable value field), `AffixOption` (Auto/Suffix/Prefix picker; `noun="Material"` keeps the field's placeholder and tooltip on the mode, `"Material Prefix"`, each mode naming its own through `AffixMode.placeholder`), `ResetOption` (reset-to-default with bypass toggle), `DisableOption`, `FilterOption`, `ToggleOption`, `ChoiceOption` (a filter facet: an icon button picking one value from a popup, tinted while it narrows; `multi=True` picks several, `exclude=True` makes it a show list whose ticked rows are shown, and `ChoiceOption.Section(caption)` captions a group of rows).

Basic usage via the manager (auto-patched):

```python
def txt_path_init(self, widget):
    widget.option_box.enable_clear()                         # ClearOption shorthand
    widget.option_box.set_action(self.browse, icon="folder") # ActionOption shorthand
```

`set_action(...)`, `add_action(...)` (one more button, replacing none) and `ActionOption(...)` take `hide_when_empty=True` for an action that does nothing on an empty field (a search, a rename): the button shows only while the field holds a value, as the clear button does.

Plugin-style for custom combinations:

```python
from uitk import OptionBox, ClearOption, ActionOption

clear = ClearOption(line_edit)
action = ActionOption(callback=self.browse, icon="folder", tooltip="Browse...")
container = OptionBox(options=[clear, action]).wrap(line_edit)
layout.addWidget(container)
```

See [uitk/widgets/optionBox/README.md](../uitk/widgets/optionBox/README.md) for the full option catalog, custom-option authoring, and the backward-compat shim.

---

## Delegates

`uitk/widgets/delegates/` — reusable `QStyledItemDelegate`s for item views (the [Shortcut editor](#shortcut--command-registry) and `ColorMappingEditor` are built on them):

| Delegate | What it does |
|:---|:---|
| `RowSelectionBorderDelegate` | Paints a 1 px row-spanning selection border instead of the per-cell fill ([row_selection.py](../uitk/widgets/delegates/row_selection.py)) |
| `CenteredIconActionDelegate` | Centers an icon-only "action cell" while preserving the row-selection border — Qt's default decoration placement is left-aligned and offset by `::item` padding ([centered_icon.py](../uitk/widgets/delegates/centered_icon.py)) |
| `ChoiceCaptureDelegate` | Edits a cell via an in-cell dropdown; `ChoiceCaptureDelegate.install_choice_capture(table, column, choices, on_capture)` wires it in one call ([choice_capture.py](../uitk/widgets/delegates/choice_capture.py)) |
| `ShortcutCaptureDelegate` | Edits a cell via in-cell key-chord capture; `ShortcutCaptureDelegate.install_shortcut_capture(table, column, on_capture)` wires it ([shortcut_capture.py](../uitk/widgets/delegates/shortcut_capture.py)) |
| `ValueBarDelegate` | Draws a cell's number as a bar between `minimum` and `maximum` -- `scale="linear"` or `"log"` (equal ratios, equal lengths), a solid `color` or a `gradient` track the value marks, a `ghost_role` holding a second value drawn as a dashed marker (a proposed value beside the current); the view's own selection is drawn under it, and a double-click still types a value ([value_bar.py](../uitk/widgets/delegates/value_bar.py)) |

Both capture delegates emit `captured(int, int, str)` (row, column, value) and have `Bordered*` variants that mix in the row-selection border.

---

## Sequencer package

`uitk/widgets/sequencer/` (~21 modules) — an NLE-style timeline widget family, naming no domain; `SequencerWidget` is a facade over parts that own their state (`_rows`, `_selection`, `_shortcuts`, `_navigation`, and the registries beside the items they own): tentacle's Shot Sequencer adds its shots to it as a layer (below). `SequencerWidget` is a split-view `QSplitter`: track headers on the left, a `TimelineView` scene on the right.

Capabilities, with the key `SequencerWidget` API:

- **Tracks & clips** — `add_track`, `remove_track`, `add_clip`, `remove_clip`, `swap_clips`, `get_clip` / `get_track`, `tracks()` / `clips()`, `selected_clips()`; clip lock/rename via `set_clip_locked` / `set_clip_label`. A track label's right-click menu -- Hide / Delete (`track_hidden` / `track_deleted`), the host's rows (`track_menu_requested`), Show Hidden (`set_hidden_tracks`, `track_shown`) -- is built by `TrackHeaderWidget.add_track_actions(menu, names)`, which the graph editor's outline shares. Data records are the `ClipData` / `TrackData` / `MarkerData` dataclass-style types in [`_data.py`](../uitk/widgets/sequencer/_data.py).
- **Keyframes & expanded tracks** — `expand_track` / `collapse_track` / `toggle_track_expanded` show per-attribute sub-rows (`sub_row_provider` supplies them); key edits emit `keys_moved`, `keys_deleted`, `key_selection_changed`; a right-click emits `key_menu_requested(menu, groups)` (add actions before it opens; the widget adds none of its own -- Delete is the shortcut, so a consumer that adds nothing gets no menu) -- while any key is selected it opens anywhere over the tracks, not only on a dot (`show_key_menu(global_pos)`; the ruler and the lanes keep their own menus, and a right-click never disturbs the selection its menu acts on), and `selected_keys()` / `select_keys(wanted)` read and restore the key selection. A locked or read-only clip (`ClipItem.keys_editable`) takes no key edits at all -- no drag, no tangent handles, no Delete -- though its keys still select. A selected key shows its tangent handles, painted by its clip from the `curve_preview` control points; the grab points at their ends are draggable (the OUT handle stays after its key, the IN handle before it) and reshape the preview live. A drag carries the whole key SELECTION -- every selected key's handle on that side moves with it -- and the release emits `keys_tangent_dragged([(clip_id, [(time, dt, dv), ...]), ...], side, broken)`: one handle vector per key in curve units (frames, value) for the consumer to turn into a tangent, as ONE payload so the gesture is one undo step. An unbroken key's other side swings with the dragged one (reversed, keeping its own length -- or its time offset, when the preview's `weighted` key says the curve stores an angle alone) as the drag happens -- a preview of what the host writes, not a second edit; a broken key, or one the drag is breaking, keeps it put. The modifiers, read on every move rather than at release: `Ctrl` isolates the grabbed key, `Shift` gives every selected key that exact vector instead of the same nudge, `Alt` breaks the tangent (handle lines dotted while held; `Shift` means MATCH here, so it raises no key scale box). A key flagged in the preview's optional `broken` list (one bool per key) draws its handle lines dotted, the Graph Editor's mark for independent tangents. A curve's flat spans -- holding one value end to end within `CurveUtils.FLAT_TOLERANCE` (`segment_is_flat`; a step's hold too) -- draw dashed while `mark_flat_spans` is on (the default; Display > Mark Flat Spans in the tracks' and the graph's Options, one setting), on the clips' curves, the rows' background curves and the graph alike, so a span that only nearly holds -- solid -- reads apart from one that holds; `build_curve_path(flats=)` hands those spans back apart and `stroke_curve` draws both.
- **Row density** — `row_metrics` takes a `RowMetrics` (`RowMetrics.preset("standard")` / `"compact"`; frozen: `track_height`, `sub_row_height`, `padding`, `key_style`). The scene rows (`_iter_rows`) and the header labels (`TrackHeaderWidget.apply_metrics`) read the same instance, so they stay level; `sub_row_height` is a shortcut onto it. `key_style="flat"` puts every sub-row key on the row's center line with no curve, no background curve and no tangent handles, and an object row draws its clip data's `summary_times` as ticks (painted only -- never a snap or navigation target).
- **Editors** — the track area is a content layer, swappable without touching the rest: the widget is the kernel (time axis, ruler and its lanes, playhead, markers, transport, shortcut legend) and an editor ([`_editor.py`](../uitk/widgets/sequencer/_editor.py) `SequencerEditor`) owns what draws under the header, its header page, its key bindings and gestures, and the tracks-zone mouse, wheel and menu events it accepts (the kernel keeps the rest). `register_editor(name, factory)` (lazy; a factory is a `uitk.SequencerEditor` subclass or a callable building one), `set_editor(name)`, `editor(name)`, `editor_names()`, `active_editor`; `editor_changed(str)` on a switch, which never emits a key or clip selection change. `TrackEditor` (`"tracks"`) is the default -- the clips and keys above; `"graph"` is built in. `frame_time_range(t0, t1, fit_values=True)` frames time and asks the active editor to fit its own vertical axis; `content_rebuilt()` fires once at the outermost `bulk_updates` exit, so a host that rebuilds while another editor shows can follow. Host-facing replacements for reaching into internals: `viewport_state()` / `restore_viewport_state()`, `refresh()`, `shortcut_manager`, `context_entries(t)`. Each editor carries its own settings: `add_option(key, label, getter, setter, tooltip, section="")` / `options()`, listed by the header pane's **Options** band -- a pinned strip level with the ruler and its lanes (rows scroll under it), one `WidgetComboBox` the pane's full width whose rows are the active editor's checkboxes under their sections' titles (unsectioned first; read again each time it opens, and never picked, so it always reads "Options"), so a view's settings never cost the pane's room (a host adds its own: the shot sequencer's Show Internal Holds is a track-editor row). `key_times()` lets an editor feed next / previous key (the graph: its displayed curves' keys), and `time_bounds()` widen the timeline's scroll extent to its own content (the graph: its curves' keys, so A and a pan reach keys past every clip). A range bound dragged with Alt resizes about the range's center.
- **Graph editor** — `editor("graph")` ([`_graph_editor.py`](../uitk/widgets/sequencer/_graph_editor.py) `GraphEditor`) draws `pythontk.KeyCurve`s in value space under the kernel's ruler and lanes, with a curve outline (object > attribute) as its header page. Data in, plain values: `set_outline([{id, label, children: [{curve_id, label, color}]}])`, `set_curve_provider(callable(curve_ids) -> [KeyCurve])`, `set_tangent_types([(id, label)])`, `offers_weighting` (off drops the weighting rows: a host whose handles always carry their length); `refresh(curve_ids=None)` re-reads (a requested id the provider no longer returns is dropped), `invalidate(curve_ids)` re-reads the shown ones and forgets the cached rest, `focus_objects(ids)` shows those objects' curves (a host following its own selection while `auto_load` is on; a curve isolated within the same objects stays isolated); `focus_range` (the host's working span), veiled outside while `dim_outside`; `live` raises `curves_previewed([(curve_id, KeyCurve)])` mid-drag and `preview_cancelled()` when a live drag ends with no edit, so a host can show a drag in its scene before the release commits it. Edits out, one signal each, written by the host on release: `keys_edited([(curve_id, [(t, dt, dv)])])`, `tangents_edited`, `keys_deleted`, `keys_inserted`, `tangent_type_requested`, `tangents_broken`, `weighted_requested`, `infinity_requested`, `key_selection_changed`. Maya's Graph Editor grammar: click / box select (Shift toggles, Ctrl removes, Ctrl+Shift adds), a click on a curve between keys selecting all its keys (a drag from it still boxes); LMB-drag on a key or MMB-drag moves in time and value, Shift locks the axis (also mid-drag), time snaps to `snap_interval` (Ctrl: whole frames); with two or more keys selected a frame scales them (edge about the opposite edge, corner both axes, Alt about the center); tangent handles drag (Alt breaks, Shift matches the vector across the selection); Alt+MMB pans (Alt+Shift: one axis), Alt+RMB zooms per axis, Ctrl+Alt+drag zooms to a box (dragged right to left, out), the wheel zooms (Ctrl time only, Shift value only); A frames all, F the selected keys (none: the active range, `frame_range`, as on first show), Delete, I inserts at the playhead, double-click on a curve inserts there; a move or scale shows its frame / value / factor beside the cursor. The header page is a filter and the outline only -- the Options band holds Display (Normalize, Show Infinity, Dim Outside Range, Mark Flat Spans) and Behavior (Auto Load Selected, Live Update), also on the right-click menu beside Frame Range / Selection / All -- so the pane narrows freely. Keys draw as solid dots; a stepped span's vertical jump draws dotted in its curve's color, as Maya's does (`CurveUtils.build_curve_path(risers=)` hands the jumps back apart). Flat spans draw dashed, as on the track rows (`mark_flat_spans`). An outline row's right-click menu is a track label's: it selects the row as a label does, offers Select Keys (`select_curve_keys`), then an object row has the track menu itself (`TrackHeaderWidget.add_track_actions`, the object named by its outline `id`) and a curve row Hide Curve, the host's `track_menu_requested` rows for its object, and Show Hidden Curves; the empty pane brings hidden curves and tracks back. Painting covers only the spans on screen, so a long bake costs what is visible.
- **Playhead & navigation** — `set_playhead`, `step_forward` / `step_backward`, `go_to_next_key` / `go_to_prev_key`, `go_to_start` / `go_to_end`, `frame_range` (the range highlight, else the active range, else every clip; `False` with nothing to frame), `frame_time_range(t_min, t_max)`; `snap_interval` property. `frame_on_first_show` (default `True`) frames the active range once, the first time the widget is shown at a usable size.
- **Markers** — `add_marker`, `add_marker_at_playhead`, `remove_marker`, `markers()`; a right-click surfaces via `zone_context_menu_requested(zone, time, pos)` once `zone_menu_enabled` is set (`"ruler"`, `"tracks"`, or a lane's layer name).
- **Range overlays** — `set_range_highlight` (a drag of its bounds emits `range_highlight_changed`; `range_highlight_item` is its scene item, whose `zone_at` / `begin_edge_drag` let a lane offer the same grabs), `add_range_overlay`, `set_active_range`, plus `show_*` toggle properties.
- **Layers** — a host's vocabulary on the timeline ([`_layer.py`](../uitk/widgets/sequencer/_layer.py) `SequencerLayer`, a protocol: every hook optional, no subclassing): `add_layer(layer)` / `layer(name)`. A layer's lane (`lane_height`, `paint_lane`) stacks under the ruler and the content clears it (`content_span()`); the widget offers it every press after the active editor's, hovers, the legend group under the pointer, and the data it describes itself with to edit -- the legend rows (`legend`), the timeline menu's entries (`context_entries`, keyed), the zone a right-click reports (`menu_zone`) -- plus the range highlight's edge presses its items lie under (`claims_press`), the scroll extent (`time_bounds`, `refresh_extent()`), `relayout` and `clear`. Its scene items go under the track rows (`add_track_item` / `remove_track_item`), built from the widget's own parts, root exports so a slots layer reaches them as `self.sb.X`: `HeldGeometryMixin`, `DraggableItemMixin`, `FrameTooltip`, `MenuUtils`, `PatternRegistry`, `ClipItem`; `timeline` is the view (`time_to_x`, `hit_zone`). tentacle's Shot Sequencer is one: its shot lane, the gaps between shots and their caps, the shot gestures and Ctrl+Shift+Click to switch shots.
- **Undo/redo** — `undo()` / `redo()` restore internal snapshots; `undo_requested` / `redo_requested` let a host DCC own history instead.
- **Audio scrub** — `set_audio_source(path, fps)` routes playhead drags through `ScrubPlayer` ([`_scrub_player.py`](../uitk/widgets/sequencer/_scrub_player.py)), a seek-and-grain audio player.
- **Transport** — `TransportControls` ([`_transport_controls.py`](../uitk/widgets/sequencer/_transport_controls.py)) is a Maya-style 8-button row driving the playhead; pluggable `PlayController` protocol, `ScrubPlayerPlayController` default. Window-level shortcut keys toggle via the `window_shortcuts` property.

Interaction signals follow the pattern above: `clip_moved(int, float)`, `clips_batch_moved(list)`, `clip_resized`, `clip_selected`, `selection_changed`, `playhead_moved(float)`, `marker_*`, `track_*`, and a generic `app_event(str, object)` bridge — see the signal block at the top of [`_sequencer.py`](../uitk/widgets/sequencer/_sequencer.py) (`SequencerWidget`).

Entry point:
```python
from uitk import SequencerWidget, ClipData, TrackData
# or
from uitk.widgets.sequencer import SequencerWidget, ClipData, TrackData, ScrubPlayer
```

Real-world integration: [tentacle's Shot Sequencer panel](https://github.com/m3trik/tentacle/blob/main/tentacle/slots/tools/shot_sequencer.py) and its controller package (`slots/tools/_shot_sequencer/`).

---

## Editors package

`uitk/widgets/editors/` — the bundled editor windows.

| Class | Purpose |
|:---|:---|
| `EditorPanel` | Shared base ([editor_panel.py](../uitk/widgets/editors/editor_panel.py)): a `WindowPanel` with opt-in preset management — subclasses call `init_preset_row(dir_name)` and override `export_preset_data` / `import_preset_data`; save/load/rename/delete delegate to `PresetManager` |
| `StyleEditor` | Edits global stylesheet variables (color and length tokens) live, with presets ([style_editor.py](../uitk/widgets/editors/style_editor.py)) |
| `IconEditor` | Picks the drawing an icon shows, across the application or on one button — see [Icon Editor](#icon-editor) below ([icon_editor.py](../uitk/widgets/editors/icon_editor.py)) |
| `ColorMappingEditor` / `ColorMappingDialog` | Named color-mapping editor — `color_map()` / `apply_color_map()`, `colors_changed(dict)` signal; the dialog wrapper adds header/footer and presets ([color_mapping_editor.py](../uitk/widgets/editors/color_mapping_editor.py)) |
| `ShortcutEditor` | Edits shortcut and command bindings — see [Shortcut & command registry](#shortcut--command-registry) below ([shortcut_editor/registry_editor.py](../uitk/widgets/editors/shortcut_editor/registry_editor.py)) |
| `SwitchboardBrowser` | Searchable launcher over every UI registered with a Switchboard — filter by name/tags (the tag strip shows while the search row is hovered or a tag filter is on), launch, hide, open in Designer; right-click the header to show or hide columns (Description, each entry's one-sentence `HandlerEntry.description`, is off by default; `hidden_by_default=` sets another default, and `layout_key=` keeps a browser's columns and window size apart from the UI Browser's; the window reopens at the size it was closed at) ([switchboard_browser/](../uitk/widgets/editors/switchboard_browser/__init__.py)) |
| `PresetEditor` | Every tool's presets in one window — lock, rename, tag, group into collections, back up, import — see [Preset Editor](#preset-editor) below ([preset_editor.py](../uitk/widgets/editors/preset_editor.py)) |

They're exposed on the Switchboard via `sb.editors` ([uitk/switchboard/editors.py](../uitk/switchboard/editors.py)) — a lazy, auto-recovering singleton registry. Each editor is named for its window title: `style_editor`, `icon_editor`, `shortcut_editor`, `global_shortcuts` (the ShortcutEditor pinned to its Commands view), `ui_browser`, and `preset_editor`. An unknown name raises `KeyError`:

```python
sb.editors.show("style_editor")          # open / focus by name
sb.editors.browser                # property access (style / icons / shortcut / browser / presets)
sb.editors.add_post_build_hook("shortcut_editor", wire_dcc_collision_checker)
```

### Icon Editor

`sb.editors.show("icon_editor")`, the Style Editor's menu, or its row in the UI Browser. **Target UI** picks what the list holds:

- **Application**: every icon by name. A choice shows wherever that icon does, in every panel.
- **A UI**: its own buttons that show an icon, whether or not it has been opened. A choice is that button's alone and wins over the application's. The buttons uitk adds to every panel (the header's, the footer's, an option box's) are the application's, so they are not listed.

A UI with no icon button is left out until **Hide empty UIs** is turned off in the header menu. Which have one is read from their Slots classes (a call to `set_icon`), so a UI whose icons other code sets is listed once it has been opened.

Select a row and click an icon in the grid: it shows at once and is kept between sessions. The list and the grid each have their own filter. The arrow on a changed row takes it back. A preset holds the whole map.

The same map from code, `IconManager.icon_map` ([icon_map.py](../uitk/managers/icon_map.py)):

```python
from uitk import IconManager

IconManager.icon_map.set("menu", "more")                             # horizontal dots, everywhere
IconManager.icon_map.set("menu", None)                               # back to uitk's choice
IconManager.icon_map.set("undo", "refresh", button="my_panel/b000")  # one button alone
```

A button is listed when its panel's Slots class handles it (`b000` or `b000_init`) and its icon was set with `IconManager.set_icon`; its key is `"<panel>/<objectName>"`, the same in the panel's submenu. One built outside a panel joins with `IconManager.name_button(button, key)`. `IconManager.render(name)` draws the file of that name whatever the map says. `sb.get_icon` reads a registered file and is not mapped.

### Preset Editor

`PresetEditor` is the window over `pythontk.PresetLibrary`: every preset store under the presets root (`UITK_PRESETS_ROOT`, default `%LOCALAPPDATA%/uitk`), shown as a tree of App › Tool › Mode beside a filterable table. It never imports or builds a tool: a store announces itself with a `.domain` marker in its folder, and a preset's metadata sits in a sidecar `.<name>.preset` beside it (id, label as typed, lock, collection, tags, description, hidden); a hidden built-in, which has no sidecar, is listed in the store's `.hidden` file. The preset file itself is never modified, so tools and older installs read exactly what they always did.

- **Lock** a preset (row menu), a whole collection (the collections box's menu) or everything under a tree node (its menu) -- a mix of locked and unlocked offers both Lock and Unlock -- and its panel selector shows it italic with a lock tooltip, hides Rename/Delete, and seeds Save with `"<name> copy"`; `PresetManager.save` raises `pythontk.PresetReadOnlyError` for it. A lock guards against accidents; it is not security.
- **Hide** a preset (row menu, or a tree node's *Hide all*; built-ins too, the main declutter case): its panel's preset dropdown leaves it out -- except the one the panel is on, which stays until the panel moves off it -- while the file stays on disk and loads as before. Here it is dimmed; untick *Listed* under the Show list's *In panel lists* to see only the hidden ones, and the row menu's *Show* lists a preset again. A hide is the user's own view: a collection export never carries it.
- **Table** — a header click sorts by that column and a second reverses it (names naturally, Modified by time, the rest by their text ignoring case; the list is sorted, never the view, so every edit still lands on the row's preset; the sort survives filtering and rescans). *Description* is edited in place for your presets and shows a built-in's shipped `_meta.description` read-only; it is searched by the filter text and is the preset's tooltip in its panel dropdown. *Description* is the last column and takes the width the window has to spare; its tooltip shows the whole description wrapped (up to `DESCRIPTION_TIP_CHARS`, 1000, cut at a word past that). Right-click the header to show, hide or reorder columns (a click on a row toggles it, a drag moves it; Name stays; remembered with the window), via [column config](#column-config) with `reorderable=True`.
- **Tree** — right-click a node (App, Tool, Mode, or *All presets*) for *Hide all* / *Show all*, *Lock all* / *Unlock all* (each only when it would change something), *Open folder* and *Back up these presets* (to the backups folder, named for the node) -- everything under the node, whatever the filter row shows.
- **Filter row** — the text field (`FilterOption` grammar: comma terms, exact unless `*`, `!` excludes; the filter icon silences it; matches name, description, tool, collection and tags) carries one `ChoiceOption` show list (the eye): every kind of preset, ticked while shown, in sections (Kind: built-in / locked / editable; In panel lists: listed / hidden; Since export or install: edited / unchanged; Tags: untagged + each tag). Untick a kind to hide it; a row shows while one of its kinds is ticked in every section, and the popup stays open between flips. Beside it, the **collections box** is both the collection filter and where collections are managed.
- **Collections** — a named set of presets (at most one per preset). In the collections box: **＋** opens a New collection form (name, description, and "add the selected presets"); the **menu button** imports a collection (*Import…*, always there) and acts on the one the box shows — *Edit…*, *Lock* / *Unlock* (its presets), *Export…* (writes a bundle and bumps its version), *Delete* (presets kept, untagged) with *Delete with its presets* in its flyout (unedited members deleted, backup first); a double-click renames it in place. Rows show version and preset count, so an empty collection is as manageable as a full one. A preset's **Collection cell** (click it, or right-click) moves presets in, between and out of collections — it acts on the whole selection when the clicked row is part of it. Importing a later version of a collection updates unedited members in place, even locked ones.
- **Focus** — `PresetEditor(inc=..., exc=...)` or `set_entry_filter(inc, exc)` limits the window to some stores: shell-style patterns naming folders under the root, each taking its stores with it (`"mayatk"`, `"mayatk/scene_*"`; `pythontk.PresetLibrary.in_scope`). Collections stay root-wide (counts show the presets in view), and a backup still covers everything.
- **Backup / import** share one bundle format (a `.zip`): a collection is imported from the menu, a backup restored from the header menu (*Restore from backup…*, opening in the backups folder). Either opens a review page (per-preset status: new / identical / update / conflict / removed, with an editable action) and writes nothing until *Apply*, which takes a backup first; an installed collection is then what the box shows. Deleting from the editor also backs up first.
- Open panels learn about changes through `PresetManager.notify(keys)`; another process's selector re-lists its folder when its dropdown opens.

```python
sb.editors.show("preset_editor")
sb.editors.add_post_build_hook("preset_editor", lambda e: e.set_entry_filter(inc="mayatk"))
lib = ptk.PresetLibrary()
plan = lib.plan_import("Acme Standard.presets.zip")   # review, then:
lib.apply(plan)
```

### Shortcut & command registry

Shortcuts live in two layers; `ShortcutEditor` is the single UI over both.

**Widget-side primitives** — [`uitk/managers/shortcut_manager.py`](../uitk/managers/shortcut_manager.py), usable without a Switchboard:

- `GlobalShortcut` — wraps a `QShortcut` for press activation and adds an application-level event filter to reliably detect key **release** (which plain `QShortcut` can't) — for hold-and-release interactions like the marking menu, in hosts (Maya) that swallow key events. Signals: `pressed`, `released`.
- `ShortcutManager` — per-widget registry: `add_shortcut(key, action, description, context)`, `add_global_shortcut`, `add_shortcuts_batch`, `rebind_shortcut(old, new)`, `get_registry()`; `show_editor()` opens `ShortcutEditor` over a bare manager via `ManagerSwitchboardFacade` ([manager_facade.py](../uitk/widgets/editors/shortcut_editor/manager_facade.py)), which presents the manager as a one-UI Switchboard.
- `host_namespace_suffix(context_tags)` — the settings-key suffix (`"_maya"` / `"_blender"`, `""` standalone) that namespaces persisted bindings per host, shared by the marking-menu binding store and the Switchboard shortcut store so per-DCC overrides can't collide.

**Switchboard-side registry** — [`uitk/switchboard/shortcuts.py`](../uitk/switchboard/shortcuts.py) (`_Shortcuts`, behind the `Switchboard`'s shortcut methods):

- Slot shortcuts: decorate a slot with `@Shortcut("Ctrl+S")`; `register_slots_shortcuts(ui, slots_instance)` scans the Slots class, applies user overrides from `ui.settings`, and live-binds. `set_user_shortcut(ui, slot_name, sequence, scope)` persists an override and rebinds the active shortcut.
- Commands: `register_command(name, callback, sequence=..., scope=...)` registers a UI-less, shortcut-bindable command (listed under the editor's "⌘ Commands" pseudo-UI; may ship unbound, hidden, or non-editable). `set_command_shortcut(name, sequence, scope)` is the command twin of `set_user_shortcut`; an empty sequence unbinds.

**The editor** — `ShortcutEditor` lists both slot bindings (per registered UI) and commands in one table with in-cell key capture, a per-row window/application scope toggle, reset-to-default, view options in the header menu (reveal bindings registered `hidden`; drop UIs with no shortcuts from the target list), and pluggable collision checking (`add_collision_checker`; conflicts are `CollisionConflict` records that can offer a clear action). The `global_shortcuts` editor name opens the same class focused on commands only. Any *non*-Switchboard binding store renders in the same editor via `RegistrySwitchboardFacade` ([registry_facade.py](../uitk/widgets/editors/shortcut_editor/registry_facade.py)) — plain `groups`/`get_entries`/`apply_binding` callables, with optional re-branding (title, UI-column label/combo prefix, default show-all) and a preset row over the provider's own store (`preset_config`); the mayatk/blendertk Macro Manager (`Macros.show_editor()`) is the canonical consumer, and `ManagerSwitchboardFacade` is its thinnest (single-group) configuration.

---

## See also

- [Slots](SLOTS.md) — how widgets connect to methods
- [Marking Menu](MARKING_MENU.md) — radial menu built on top of these widgets
- [Architecture](ARCHITECTURE.md) — how widgets register, why mixins, lifecycle
- [Cookbook](COOKBOOK.md) — patterns: option_box with browse, preset menus, tree population
