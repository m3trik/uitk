# User Guide

A walk-through for building an application with uitk.

**Fits:** fleets of small-to-medium tools, built in Qt Designer or in code (`sb.register_ui`), standalone or hosted in an application such as a DCC, where consistency and iteration speed beat a bespoke UI architecture. **Doesn't:** a single large application with its own UI layer, or a target that isn't Qt.

---

## Quick start

```bash
pip install uitk PySide6          # standalone; inside Maya, pip install uitk (Maya brings Qt)
python -m uitk.examples.example   # a tour of the whole feature set
```

```python
from uitk import Switchboard

class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor

    def btn_save_init(self, widget):   # runs once when btn_save registers
        widget.setText("Save")

    def btn_save(self):                # runs on clicked (QPushButton default signal)
        self.sb.message_box("Saved")

sb = Switchboard(ui_source="editor.ui", slot_source=EditorSlots)
sb.loaded_ui.editor.show(pos="screen", app_exec=True)
```

The button named `btn_save` in `editor.ui` calls `EditorSlots.btn_save` because the names match: no `connect`, no `findChild`.

---

## 1. Install and verify

```bash
pip install uitk
```

Sanity check:
```python
from uitk import Switchboard
print(Switchboard.__module__)   # 'uitk.switchboard._core'
```

uitk runs on PySide6 through `qtpy`: Maya 2025+ ships it; anywhere else, `pip install PySide6`.

---

## 2. Your first app

### Project layout

```
my_app/
├── ui/
│   └── editor.ui          # designed in Qt Designer
├── slots/
│   └── editor_slots.py    # class EditorSlots
└── main.py
```

### Design the UI

Create `editor.ui` in Qt Designer with:
- A `QMainWindow` base
- A `QLineEdit` named `txt_path`, promoted to uitk's `LineEdit` (promotion gives it `set_action_color`; see [widgets](reference/widgets.md))
- A `QPushButton` named `btn_open`
- A `QTextEdit` named `txt_content`
- A `QLabel` named `lbl_status`

Save to `my_app/ui/editor.ui`.

### Write the slots

```python
# slots/editor_slots.py
class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor

    def btn_open_init(self, widget):
        widget.setText("Open")

    def btn_open(self):
        # file_types is a list of glob patterns; allow_multiple=True (the
        # default) returns a list, so opt out for a single path.
        path = self.sb.file_dialog(
            file_types=["*.txt"], filter_description="Text", allow_multiple=False
        )
        if not path:
            return
        with open(path) as f:
            self.ui.txt_content.setText(f.read())
        self.ui.txt_path.setText(path)
        self.ui.lbl_status.setText(f"Loaded {path}")

    def txt_path(self, text, widget):
        # LineEdit default signal is textChanged; text comes first.
        import os
        widget.set_action_color("valid" if os.path.isfile(text) else "invalid")
```

### Bootstrap

```python
# main.py
from uitk import Switchboard

sb = Switchboard(ui_source="./ui", slot_source="./slots")
ui = sb.loaded_ui.editor
ui.style.set(theme="dark", style_class="translucentBgWithBorder")
ui.show(pos="screen", app_exec=True)
```

Run it:
```bash
python main.py
```

That is a complete application: a file dialog, rich text loading, live path validation, and a window that reopens where it was left.

### Or build the UI in code

Designer is one way to build the widget tree; code is another. Register a builder — a `QWidget` subclass or any function returning a widget — under the UI's name, and it resolves, wraps and binds exactly as a `.ui` file does: built on first ask, wrapped in a `MainWindow`, each widget bound by `objectName` to the slot class, its state saved and restored.

```python
from qtpy import QtWidgets
from uitk import Switchboard

class EditorWidget(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        save = QtWidgets.QPushButton("Save")
        save.setObjectName("btn_save")  # binds to EditorSlots.btn_save
        layout.addWidget(save)

sb = Switchboard(slot_source="./slots")
sb.register_ui("editor", EditorWidget)
sb.loaded_ui.editor.show(app_exec=True)
```

A Slots class can bring its window instead: one that states a `UI_NAME` and a classmethod `build_ui(switchboard)` needs no `register_ui` line ([parameter panels](reference/bridge.md#the-panels-window) work this way).

A `.ui` file of the same name wins. A name with neither a file nor a builder still resolves to its slot class, as an empty window the slot class fills in its constructor. For forms, `sb.form_panel(fields)` builds the rows from plain dicts.

---

## 3. The naming convention

| Filename / objectName | Matches | Example |
|:---|:---|:---|
| `editor.ui` | Slot class: `EditorSlots`, then `Editor`; or file: `editorSlots.py`, `editor_slots.py`, `editor.py`, `_editor.py` | `EditorSlots` |
| `editor#file.ui` | Same class resolution using base name `editor` | `EditorSlots` (shared) |
| `btn_save` objectName | Method `btn_save` (+ optional `btn_save_init`) | `def btn_save(self)` |
| `txt_path` objectName | Method `txt_path` — default signal is `textChanged(str)` | `def txt_path(self, text)` |

Complete details in [slots](reference/slots.md).

---

## 4. Widget conveniences

uitk's widget classes (used when a Designer widget is promoted, or when built directly) gain lazy capabilities; `.option_box` is also patched onto the common plain Qt input widgets (`QLineEdit`, `QTextEdit`, `QPlainTextEdit`, `QPushButton`, `QCheckBox`, `QComboBox`, spin boxes) once a Switchboard exists.

### `.menu`
```python
widget.menu.add("QCheckBox", setText="Auto-save", setObjectName="chk_auto")
widget.menu.add(["A", "B", "C"])              # batch
widget.menu.add("QSeparator")
widget.menu.trigger_button = "left"           # default is right-click
```

Added widgets are attributes by `objectName`:
```python
is_auto = widget.menu.chk_auto.isChecked()
```

### `.option_box`
For input widgets (LineEdit, SpinBox, ComboBox). A set of helper buttons beside the widget.

```python
widget.option_box.enable_clear()                         # clear button
widget.option_box.set_action(self.browse, icon="folder") # custom action
widget.option_box.menu.add("QPushButton", setText="More...")
```

### `.set_attributes()`
Bulk config from kwargs — attribute setters, method calls, or signal connections (framework auto-detects which):

```python
widget.set_attributes(
    setText="Save",
    setToolTip="Write to disk",
    clicked=self.save,
)
```

### `.set_action_color()` on uitk's LineEdit

```python
def txt_path(self, text, widget):
    widget.set_action_color("valid" if os.path.isfile(text) else "invalid")
```

Keys: `valid`, `invalid`, `warning`, `info`, `inactive`. Colors from the active theme palette (`ACTION_*` variables).

See [widgets](reference/widgets.md) for the full widget catalog.

---

## 5. State persistence

UITK auto-saves widget values on change and restores them on next show. No setup required.

They live under `QSettings("uitk", "shared")` (on Windows, the registry key `HKCU\Software\uitk\shared`), one branch per UI name and host. So two apps that each have a UI named `editor` share its saved values: give an app's UIs distinctive names.

```python
# User types in txt_path, closes app.
# Next launch: txt_path still has that text.
```

Per-widget opt-out:
```python
widget.restore_state = False              # in *_init
widget.block_signals_on_restore = True    # restore silently
```

Combo boxes persist their selection **by index** by default. For a combo whose
items are rebuilt each session (dynamic contents), the stored index can select
the wrong item — restore by the item's identity instead:
```python
combo.restore_by = "text"   # match the saved item by display text (or "data")
```

Such a combo that retires an entry names its successor, `combo.renamed_items = {old: new}` (in its `restore_by` terms): a saved choice no item holds is read as its successor, at a session's restore and from a saved preset alike, while an entry still listed is itself.

Switching an existing combo to `restore_by` keeps each user's saved choice: an
index stored under the old mode is read once, against the rows as they are on
that load, and stored back as the item's text or data. Where an earlier row
shares that text, the index stays. A release that switches a combo must not
also reorder its rows (renaming an item that sorts elsewhere included), or that
one read lands on the wrong item.

Per-UI opt-out:
```python
ui.restore_widget_states = False
ui.restore_window_size = False
```

Window geometry (size + position) also persists, debounced to 500ms.

For named preset save/load, see [Presets in the Cookbook](COOKBOOK.md#presets--named-value-sets).

---

## 6. Rapid-fire slots: debounce, timeout, refresh

Three mechanisms shape slot execution:

### `widget.debounce = ms`
Coalesce rapid signals into a single slot call. Essential for spinboxes and sliders:
```python
def spn_start_init(self, widget):
    widget.debounce = 400
    widget.setKeyboardTracking(False)   # don't fire valueChanged mid-edit
```

### `@Cancelable(timeout=seconds)` — enable Esc-cancel for heavy slots
```python
from uitk.switchboard import Cancelable

@Cancelable(300)
def btn_render(self, widget):
    with self.sb.progress(total=len(frames), text="Rendering") as update:
        for i, frame in enumerate(frames):
            if not update(i + 1):   # False once the user cancelled
                break
            render_frame(frame)
```

Cancellation is cooperative: Esc sets a flag and the slot stops at its next checkpoint. Reporting progress *is* a checkpoint; deep helpers can add one with `ptk.CancelScope.check()`. A slot with no checkpoints (one long host call) can't be stopped — the warning dialog says so. Add `rollback=True` to have the host undo partial work on cancel — honored only when the host's registered `CancelProvider` declares `supports_rollback` (Maya's does; the default Qt provider doesn't, and the dispatcher warns instead).

Equivalent runtime override: `widget.slot_timeout = 300.0` in the `*_init`. UI-wide opt-in: `ui.default_slot_timeout = N`. Plain slots skip the monitor wrapper — opt-in keeps the per-call overhead off normal UI clicks.

### `widget.refresh_on_show = True`
Re-run `*_init` on every subsequent show, not just the first. For UIs that reflect changing environment state (workspace folders, scene contents):
```python
def list000_init(self, widget):
    widget.refresh_on_show = True
    widget.clear()
    for item in scan_workspace():
        widget.add(item)
```

---

## 7. Tags and UI hierarchy

Tags in filenames encode metadata and hierarchy.

```
menu.ui               # base (depth 0)
menu#file.ui          # child  (depth 1, tag "file")
menu#file#recent.ui   # grandchild (depth 2)
panel#floating.ui     # base "panel" with tag "floating"
```

Access the tags set:
```python
ui.tags                          # {"file"}
ui.has_tags("file")              # True
ui.edit_tags(add="active")
```

Navigate the hierarchy:
```python
ancestors = sb.get_ui_relatives(ui, upstream=True)
children  = sb.get_ui_relatives(ui, downstream=True)
siblings  = sb.get_ui_relatives(ui, exact=True)
```

**Slot class resolution always uses the base name** — `menu.ui`, `menu#file.ui`, and `menu#file#recent.ui` all map to `MenuSlots`. This is why tags don't fragment your slot code.

---

## 8. Theming

Three built-in themes (`light`, `dark`, `high-contrast`), each a palette dict keyed by well-known variables (`WIDGET_BACKGROUND`, `BUTTON_HOVER`, `TEXT_COLOR`, `ACTION_VALID_FG`, …).

```python
ui.style.set(theme="dark", style_class="translucentBgWithBorder")
ui.style.set(theme="light")                    # just the theme
ui.style.set(style_class="bgWithBorder")       # just the style class
```

Every style apply emits `ui.style.theme_changed(widget, theme_name, theme_vars)` — hook for icon recoloring, custom overlay widgets, etc. (the signal is shared process-wide, so subscribers on any instance receive it).

Monochrome SVG icons in `uitk/icons/` are recolored to the theme's `ICON_COLOR` by `IconManager` — widget icons it applied are refreshed on every `style.set`:
```python
from uitk import IconManager
button.setIcon(IconManager.get("save"))   # theme-colored
icon = sb.get_icon("save")                # raw registered QIcon (no recoloring)
```

Which drawing a name shows is the user's to change, across the application or on one button: see [Icon Editor](reference/widgets.md#icon-editor).

`TINT_OFFSET` (a percent; `"10%"` by default) is how far a tinted label or button (`set_tinted=True`) moves from `WIDGET_BACKGROUND` toward `TEXT_COLOR`. There is no tint color to set: it follows whatever colors the theme has, lighter on a dark theme and darker where the text is dark, and `"0%"` turns it off. Hover, checked and disabled look as they do untinted. The Style Editor lists it with the basic settings; `StyleSheet.set_variable("TINT_OFFSET", "20%", theme="dark")` sets it in code.

`WINDOW_BLUR` (`"on"`/`"off"`; on by default, except in the opaque `high-contrast` theme) blurs the desktop seen through a translucent window background — frosted glass instead of see-through — for every window `style.set` styles and the popups they open (Windows 10+, macOS, and KDE Plasma on X11 while its blur effect is on; elsewhere the background stays translucent, and `Bootstrap.blurs()` says which). It is a theme token like any other: the Style Editor shows it as a check box under *Effects*, and `StyleSheet.set_variable("WINDOW_BLUR", "off", theme="dark")` sets the same persisted override.

`WINDOW_BLUR_OPACITY` (a percent; `"60%"` by default) is how much of `WINDOW_BACKGROUND`'s alpha a window keeps while it is blurred: lower shows more of the frosted desktop. The blur's own strength is the desktop's and cannot be set. Where nothing blurs (`WINDOW_BLUR` off, or a desktop without blur) the background keeps its full alpha, so an unblurred window never turns more see-through; context menus (`QMenu`, `ContextMenu`) are opaque, on `MENU_BACKGROUND`. It follows the theme, not each window: a window a caller keeps opaque, or a panel docked into a host, paints the thinner fill over its own ground. The Style Editor shows it as a `%` spin box under *Effects*, grayed out while `WINDOW_BLUR` is off or the desktop can't blur; `StyleSheet.set_variable("WINDOW_BLUR_OPACITY", "65%", theme="dark")` sets it in code.

`WINDOW_SHADOW` (`"on"`/`"off"`), `WINDOW_SHADOW_SIZE` (px: how far it reaches) and `WINDOW_SHADOW_OPACITY` (a percent: how dark) are the soft black drop shadow under everything that floats over another window: every window `style.set` styles, `Menu`s and `ExpandableList` flyouts, combo box dropdowns, context menus, the header help card. Size and opacity are independent: a fainter shadow keeps its reach. It is CSS-like -- half its opacity at the window edge, fading to nothing `WINDOW_SHADOW_SIZE` px out, dropped a quarter of that so the light reads as coming from above -- and never paints under the window, so a translucent or blurred window is not darkened. On by default (`18px`; 67% light, 82% dark), off in `high-contrast` (its white outlines do the separating). It is a companion window stacked directly beneath its window (`Bootstrap.set_shadow`), so it moves, hides, fades and restacks with it and changes no window's geometry. Framed windows (the OS shadows those) and windows that are maximized or cover their screen cast none; so do the surfaceless `translucentBgNoBorder` / `transparentBgNoBorder` classes, and a window styled with `WINDOW_SHADOW="off"` (as a message shown with `background=False` is). It draws on Windows; macOS's window server already shadows every frameless window, and Wayland/X11 have none from uitk (`Bootstrap.shadows()`). Anything else that floats joins with `StyleSheet.cast_shadow(window)`. The Style Editor lists the switch above its two settings under *Effects*, and grays the settings out while the shadow is off (the whole group where the desktop draws none).

`DIALOG_BORDER` (a color) and `DIALOG_RADIUS` (px) draw the [dialog cards](reference/widgets.md#messagebox): messages, prompts and input dialogs. Their ground is the menus' (`MENU_BACKGROUND`), their shadow follows the rounded corners, and they are never blurred (a blur is the window's rectangle). `LINK_COLOR` colors the links in messages, the text viewer and the log panes.

The style sheet, not the host, defines how a uitk window looks. Qt draws whatever a sheet leaves undefined -- an unstyled sub-control, a metric, a palette role -- with the widget's base style and the application palette, which belong to the host: Maya's own style in Maya, the OS's (`windows11`) in Blender and standalone apps. So `style.set` pins one base style (`StyleSheet.BASE_STYLE`, Fusion) on the widget it styles -- never the application's, so the host's own UI is untouched -- and its children and popups inherit it; the root `QWidget` rule sets every palette role a sheet can (text, selection, alternate rows). A widget that calls `setStyleSheet` on itself drops back to the host's style for what its sheets leave undefined, so call `StyleSheet.pin_base_style(self)` first (as `TreeWidget` does).

Live theme editing:
```python
from uitk.widgets.editors.style_editor import StyleEditor
editor = StyleEditor()
editor.show()
```

---

## 9. Dialogs and helpers

```python
sb.message_box("Operation complete!")                       # a toast: closes itself
sb.message_box("Proceed?", "Yes", "No", "Cancel")            # a prompt: "Yes", "No" or "Cancel"

name = sb.input_dialog("Rename", "New name:", "cube_01")     # None on cancel
names = sb.list_input_dialog(["red", "blue"], "Pick", "Materials:")  # [] on cancel
mode = sb.choice_dialog([("rig", "Transfer the rig", "Rebuilt there."), ("bake", "Bake to keys", "Every frame keyed.")],
                        "Send", current="rig", ok_text="Send")  # the value; None on cancel
if sb.confirm("Delete 3 items?", yes="Delete", no="Cancel"):  # True or False
    ...

ffmpeg = sb.tool_offer("FFmpeg").settle(ptk.VidUtils.resolve_ffmpeg)  # offers the download; None if not

files = sb.file_dialog(file_types=["*.png", "*.jpg"], filter_description="Images")
folder = sb.dir_dialog()
```

`file_types` is a list of glob patterns. `file_dialog` returns a list by default; pass `allow_multiple=False` for a single path (or `None` on cancel).

```python
sb.center_widget(widget, pos="cursor")     # or pos="screen", a QPoint, or None
sb.center_widget(widget, padding_x=40)     # resize to min-size-hint width + 40
```

Batch-operate on multiple widgets:
```python
sb.toggle_multi(ui, setDisabled="btn_a,btn_b,btn_c")
sb.connect_multi(ui, widgets, signals, slots)
sb.create_button_groups(ui, "chk001-3")    # exclusive group from a range
```

Declare a dependency once instead of hand-wiring both branches — the rule reads the
trigger's value (combos: `currentData`, else index; buttons: `isChecked`), applies at
wire time, and picks up targets that register later (WidgetComboBox rows, option-box items):
```python
sb.enable_when(ui, "cmb_glb_textures", "cmb_format", lambda fmt: fmt != "fbx")
sb.enable_when(ui, "s_max_size", "chk_optimize")              # truthiness
sb.enable_when(ui, "s001,chk002", "cmb_mode", {"x", "both"})  # membership
sb.enable_when(ui, "d000", "chk_master", invert=True)          # the other branch
sb.enable_when(ui, "cmb_out", ["chk_a", "cmb_b"], lambda a, b: a or bool(b))
```

Range shorthand (`"chk001-3"` → `chk001`–`chk003`) keeps only letters and digits — a `chk_001`-style underscore is dropped during expansion, so it only works for names without separators.

Two siblings share the same machinery (order-independence, idempotence, `refresh_dependencies`) and differ only in what they write — `text_from` sets a widget's **text**, `value_from` its **value**:

```python
# say what this will do
sb.text_from(menu, btn, "s003", "Crease {}".format)

# say WHICH preset you are on — Custom once a dial leaves the tier
sb.value_from(ui, "cmb_quality", ["cmb_resolution", "spn_samples"],
              self._preset_for_dials)
```

A `value_from` resolver returning `None` declines (the target is left alone), and the write is re-entrancy-fenced, so a target may be its own source.

A fourth, `check_fields`, marks the fields a set of rules refuses, each with its reason in the error color and tooltip, as the person edits. Fields that hold each other in check (a list with one value per level another field states) are checked together, so editing one marks the OTHER it put out of step. A callable stands for a value no widget holds; `refresh_dependencies` re-checks after it changes:

```python
rules = ptk.LodChain.typed_rules()  # a ptk.FieldRules
sb.check_fields(ui, {"targets": "txt000", "deviation": "txt003",
                     "part_deviation": "txt004"}, rules.problems)
```

A mark waits for the typing to pause (`debounce_ms`); a fix clears at once. The action reads the values through the same rules (`rules.read`), so the panel and the action never disagree.

---

## 10. Persistent configuration

Beyond widget state, the Switchboard exposes `sb.configurable` — a `SettingsManager` namespace backed by `QSettings`. Handlers register their `DEFAULTS` under their name (`register_handler` applies them via `configurable.branch(name).set_defaults(...)`); consumers read/write through a branch:

```python
ui_cfg = sb.configurable.branch("ui")
ui_cfg.default_position.get()       # "cursor", "screen", "last", (x, y) — or None
ui_cfg.default_position.set("screen")

ui_cfg.default_position.changed.connect(self._on_pos_changed)

sb.configurable.branch("my_feature").enabled.set(True)   # any namespace you want
```

Nesting goes through `.branch()` — `sb.configurable.ui` is a value proxy for the key `"ui"`, not a sub-namespace. `.changed` callbacks fire when the value is set through the same manager object; writes made via a different branch instance (or another process) don't trigger them.

---

## 11. Common patterns

### Slot class constructor — touch widgets up front

```python
class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor

        # Debounce all spinner inputs
        for name in ("spn_start", "spn_end", "spn_step"):
            w = getattr(self.ui, name, None)
            if w is not None:
                w.debounce = 400
                w.setKeyboardTracking(False)
```

Accessing `self.ui.<name>` triggers lazy widget registration — safe in `__init__`.

### @Signals for custom widgets
UITK widgets sometimes emit their own signals not in the default table:
```python
from uitk import Signals

@Signals("on_item_interacted")    # ExpandableList custom signal
def list000(self, item):
    print(item.item_text())
```

### Block signals during bulk updates
`@Signals.blockSignals` blocks signals on `self` for the method's duration (restoring the prior block state on exit) — so it belongs on **widget-class** methods, where `self` is the widget:

```python
class QuietSpinBox(QtWidgets.QSpinBox):
    @Signals.blockSignals
    def set_silently(self, value):
        self.setValue(value)   # won't emit valueChanged
```

From a slots class, block per widget instead: `widget.blockSignals(True)` … `widget.blockSignals(False)`.

### Cross-UI sync
When a widget's value changes, UITK persists it into — and mirrors it onto — same-named widgets in ancestor/descendant UIs (same base name, fewer or more `#` tag segments). Same-depth siblings are not synced.

```
scene.ui         has chk_lock
scene#submenu.ui has chk_lock       # kept in sync automatically
```

See `MainWindow.sync_widget_values` in [mainWindow.py](../uitk/widgets/mainWindow.py).

### Live preview

A panel whose operation changes a scene can preview it: a check box runs the operation on the selection as a throwaway pass, each option change rolls it back and runs it again (a typed number is one change, made when it is entered), unchecking rolls it back for good, and the commit button keeps the result as one undo step. With no preview running, the commit button runs the operation once, as one undo step too (`require_preview=True` keeps it dead until a preview runs); a failure is reported and switches the preview off.

```python
# in a Slots class's __init__; tk is the host library (mayatk or blendertk)
self.preview = tk.Preview(self, self.ui.chk000, self.ui.b000, undo_message="Bevel")
self.sb.connect_multi(self.ui, "s000-1", "valueChanged", self.preview.refresh)  # the options it reads
```

The operation is the Slots instance's `perform_operation(objects)`. `PreviewController` reaches the scene only through a `PreviewSession`, the host library's half (mayatk's `MayaPreviewSession`, blendertk's `BlenderPreviewSession`): the selection, a run, a rollback, a commit inside an undo step. There is no plain-Python session, because a session is a scene's rollback and undo; a test passes its own `session=`. Keep the controller on the panel: live previews are held weakly, so one nothing holds is collected and its preview discarded.

### Renaming or merging a panel

A panel's saved values live under its name, so a renamed panel, or one folded into another, would open on its defaults. `PanelRenames.carry(sb, renamed_from)`, run as the host registers its panels and before any loads, copies each former panel's saved values (under the widgets' new names), shortcut overrides and window-persistence choice to the panel that took its place. A value the new panel already holds wins, and each former panel is carried once, so a value the user clears afterwards stays cleared. `renamed_from` is `{panel: {former panel: {former widget name: its name now}}}`; a widget that kept its name needs no entry. `PresetManager.carry_presets(source, target)` copies the preset files the same way.

---

## 12. Debugging

Enable debug logging on construction:
```python
sb = Switchboard(ui_source="./ui", slot_source="./slots", log_level="debug")
```

Inspect registries and loaded state:
```python
list(sb.registry.ui_registry.get("filename"))
list(sb.registry.slot_registry.get("classname"))
list(sb.loaded_ui.keys())
list(sb.registered_widgets.keys())   # custom widget *classes*
ui.widgets                           # this UI's registered widget instances
```

Manually connect for troubleshooting:
```python
widget.clicked.connect(lambda: print("clicked!"))
```

Track slot history:
```python
print(sb.slot_history())     # all
print(sb.prev_slot)          # last one
```

---

## 13. Common issues

**Widget not connecting.**
Verify `objectName` in Designer matches the method name exactly. Check `ui.widgets` — if missing, the widget never registered (likely missing `objectName` or outside the UI's central widget tree).

**State not persisting.**
Widget must have a non-empty `objectName` and a recognized default signal (see [slots §3](reference/slots.md#3-default-signals)). Check `widget.restore_state` hasn't been set to `False`.

**UI file not found.**
Verify `ui_source` path. `find_ui_filename` does pattern-matching against the registry; if the name has unusual characters, it may not match. Try `sb.registry.ui_registry.get("filename")` to see what's registered.

**Slot class not loading.**
Check both class name and file name resolution rules in [slots §1](reference/slots.md#1-class-resolution). An exception during the slot class `__init__` doesn't propagate: it is logged as a warning with its traceback, and the window opens with no behavior.

**QCheckBox not firing `chk_xxx` on check change.**
Default signal is `toggled(bool)` — your method must accept `state: bool`. If you need `stateChanged(int)` (tristate), use `@Signals("stateChanged")`.

---

## Links

- [Slots Contract](reference/slots.md) — the full wiring spec
- [Widgets](reference/widgets.md) — every custom widget's API
- [Cookbook](COOKBOOK.md) — real patterns from mayatk and tentacle
- [Tutorial](EXAMPLES.md) — step-by-step building a larger example
- [Architecture](design/architecture.md) — how it all works internally
