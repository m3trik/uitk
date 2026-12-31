# Slots

The contract between a UI — a Qt Designer `.ui` file, or a widget tree built in code and registered with `sb.register_ui` — and a Python class. Most of UITK reduces to this single idea: **widget `objectName` ↔ method name in Python**.

---

## 1. Class resolution

Given `editor.ui`, the Switchboard looks for a slot class in this order:

1. Class name match: `EditorSlots`, then `Editor` (CamelCase-from-snake_case + `Slots` suffix).
2. Filename match: `editorSlots.py`, `editor_slots.py`, `editor.py`, `_editor.py` — first class found in the file is used.
3. Sole-class fallback: when neither matches and exactly one slot class is registered (e.g. an explicit `slot_source=SomeSlots`), that class is bound regardless of name.

Name candidates come from [switchboard/names.py](../../uitk/switchboard/names.py) (`get_slot_class_names`, `get_slot_file_names`); the lookup order is `find_slots_class` in [switchboard/slots.py](../../uitk/switchboard/slots.py), and `sb.find_slots_class(name)` answers which class handles a UI without building it.

The bound class's **name** is persistent state: it namespaces its users' shortcut overrides (`shortcuts[_<host>].<Class>.<method>` in the UI's settings branch, `_slot_shortcut_key` in [switchboard/shortcuts.py](../../uitk/switchboard/shortcuts.py)). Renaming a bare `Editor` to `EditorSlots` keeps them: an override saved under `<Base>.<method>` is copied to `<Base>Slots.<method>` the first time it is read. Any other rename orphans them.

```python
# editor.ui  →  EditorSlots class
class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor
```

The `__init__` always receives `switchboard=` as a kwarg. Accept `**kwargs` to stay forward-compatible.

---

## 2. Method resolution

Widget `objectName` in Designer maps to two methods in the slot class:

| Method | When called | Signature |
|:---|:---|:---|
| `btn_save_init(self, widget)` | Once, when the widget registers (first `show()`, or first `self.ui.<name>` access) | `widget` positional |
| `btn_save(self, ...)` | Every time the widget's default signal fires | Varies — see §4 |

Init methods run before the widget's state is restored. Use them to build menus, set defaults, add children.

```python
def btn_save_init(self, widget):
    widget.setToolTip("Write document to disk")
    widget.menu.add("QPushButton", setText="Save As...", setObjectName="btn_save_as")
    widget.menu.btn_save_as.clicked.connect(self.save_as)
```

### Widget objectName with illegal characters

`menu#file.ui` has `objectName` `menu#file` (the `#` is an illegal attribute character). UITK resolves it through a legal alias — `sb.loaded_ui.menu_file` — matched back to the raw filename by `find_ui_filename`, the inverse of `convert_to_legal_name` (both in [switchboard/names.py](../../uitk/switchboard/names.py)). The raw name stays on `objectName()`; `legal_name()` returns the alias, and `base_name()` returns the pre-tag base (`menu`).

---

## 3. Default signals

UITK auto-connects the slot method to the widget's default signal, chosen by base Qt type — see `default_signals` in [switchboard/slots.py](../../uitk/switchboard/slots.py):

| Base type | Default signal | Callback args |
|:---|:---|:---|
| QAction | `triggered` | — |
| QCheckBox | `toggled` | `checked: bool` |
| QComboBox | `currentIndexChanged` | `index: int` |
| QDateEdit | `dateChanged` | `QDate` |
| QDateTimeEdit | `dateTimeChanged` | `QDateTime` |
| QDial | `valueChanged` | `int` |
| QDoubleSpinBox | `valueChanged` | `float` |
| QLabel | `released` | — |
| QLineEdit | `textChanged` | `text: str` |
| QListWidget | `itemClicked` | `QListWidgetItem` |
| QMenu / QMenuBar | `triggered` | `QAction` |
| QProgressBar | `valueChanged` | `int` |
| QPushButton | `clicked` | — |
| QRadioButton | `toggled` | `checked: bool` |
| QScrollBar | `valueChanged` | `int` |
| QSlider | `valueChanged` | `int` |
| QSpinBox | `valueChanged` | `int` |
| uitk SpinBox | `valueChanged` | `int` at 0 decimals, else `float` |
| QStackedWidget | `currentChanged` | `int` |
| QTabBar / QTabWidget | `currentChanged` | `int` (a uitk `TabBar` passes its tab's key instead, through its `state_signal`, `key_changed`) |
| QTableWidget | `cellChanged` | `row, column` |
| QTextEdit | `textChanged` | — |
| QTimeEdit | `timeChanged` | `QTime` |
| QToolBox | `currentChanged` | `int` |
| QTreeWidget | `itemClicked` | `item, column` |

Custom UITK widgets inherit these by base type (a `uitk.PushButton` is a `QPushButton`), and add their own signals — e.g. `ExpandableList.on_item_interacted`.

A widget whose value is not its base type's names its own: a `state_signal` class attribute (the name of its change signal) and `state_value()` / `set_state_value(value)` (named apart from `value` / `setValue`, which read as numeric). Its slot is wired to `state_signal`, and window state, presets, the rules (`enable_when`, `text_from`, `value_from`) and `ModelBinding` read, watch and write it by these. The bridge's `check_list` row is one: a `QListWidget` whose value is its checked entries, announced once per change of that set by `checkedChanged(list)` — `itemClicked` carries the clicked row and never fires for a check made in code.

```python
class TagList(QtWidgets.QListWidget):
    tagsChanged = QtCore.Signal(list)
    state_signal = "tagsChanged"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.itemSelectionChanged.connect(lambda: self.tagsChanged.emit(self.state_value()))

    def state_value(self):
        return [item.text() for item in self.selectedItems()]

    def set_state_value(self, value):
        for i in range(self.count()):
            self.item(i).setSelected(self.item(i).text() in value)
```

---

## 4. Parameter injection

UITK introspects your slot's signature (in [switchboard/slots.py](../../uitk/switchboard/slots.py)) and injects `widget` as a kwarg if the name is present. The signal's own args are passed positionally as usual.

```python
def btn_save(self): ...                       # no params
def btn_save(self, widget): ...               # widget injected

def cmb_font(self, index): ...                # signal arg: index
def cmb_font(self, index, widget): ...        # signal arg + widget

def chk_wrap(self, state): ...                # QCheckBox.toggled's checked arg
def chk_wrap(self, state, widget): ...        # + widget

def tbl_cells(self, row, column): ...         # QTableWidget.cellChanged
def tbl_cells(self, row, column, widget): ... # + widget
```

---

## 5. `@Signals` — overriding the default

```python
from uitk import Signals

# Connect to a different signal on a standard widget
@Signals("released")
def btn_save(self, widget): ...

# Connect to multiple signals (e.g. click OR Enter key)
@Signals("clicked", "returnPressed")
def btn_submit(self): ...

# Connect to a custom signal on a custom widget
@Signals("on_item_interacted")
def list000(self, item): ...

# Empty - no automatic connection (you wire manually)
@Signals()
def custom_widget(self, widget):
    widget.some_custom_signal.connect(self._handler)
```

### `@Signals.blockSignals` — suppress emissions during a method

```python
@Signals.blockSignals
def update_spinbox(self):
    self.ui.spn_value.setValue(10)   # Won't fire valueChanged
    self.ui.spn_value.setValue(20)   # Also won't fire
```

Blocks with `self.blockSignals(True)` for the call, then restores the *prior* block state on exit — so a decorated method called from a caller that already blocked signals doesn't silently re-enable them.

### `Signals.rewire` — wire by hand, once

```python
def tbl000_init(self, widget):
    Signals.rewire(widget, itemChanged=self._edited, itemSelectionChanged=self._picked)
```

A widget outlives the slots instance that wired it (a reload builds a new instance on the same widget), so an `*_init` that connects by hand would leave the old instance connected beside the new one. `rewire` connects each handler in place of the one its last call connected to that signal, and leaves the widget's own connections alone.

---

## 6. Slot-level controls

These are **widget attributes**, not method decorators. Set them in `*_init` (or at the top of the slot class `__init__`).

### `widget.debounce: int`

Milliseconds to wait before firing the slot. Each new signal resets the timer. Useful for spinboxes, sliders, search fields.

```python
def spn_start_init(self, widget):
    widget.debounce = 400   # coalesce rapid clicks into one call
```

A `.ui` can declare it instead, as a dynamic property on the widget (the Python attribute wins when both are set; an explicit `0` switches it off):

```xml
<property name="debounce" stdset="0"><number>400</number></property>
```

**Waiting for the user to finish.** A widget that exposes `adjusting` holds the call while it is `True`: the timer is re-armed each time it fires until the widget is at rest, so the slot runs once the user is done, not merely after a pause. The uitk spin boxes (`SpinBox`, `DoubleSpinBox`) report `adjusting` while a mouse button is held on the box (an arrow auto-repeating) or a typed edit is not yet committed (Enter / focus-out). Pair it with `setKeyboardTracking(False)` when a half-typed value must never reach the slot at all.

Implementation: [switchboard/slots.py](../../uitk/switchboard/slots.py), [widgets/mixins/wheel_step.py](../../uitk/widgets/mixins/wheel_step.py).

### `@Cancelable(timeout=N)` (recommended) and `widget.slot_timeout`

Two equivalent ways to opt a slot into cooperative cancellation: a `ptk.CancelScope` for the call, the host's Esc source, and a warning dialog and spinner near the cursor after `timeout` seconds. Other slots run without the wrapper.

```python
from uitk.switchboard import Cancelable

class MyTool(SlotsBase):
    # Static declaration at the slot site — visible to readers.
    @Cancelable(30)
    def btn_long_job(self, widget):
        ...

    # Ask the host to undo partial work if cancelled (Maya: undo chunk).
    @Cancelable(300, rollback=True)
    def btn_bake(self, widget):
        ...

    # Runtime override (wins over the decorator):
    def btn_other_init(self, widget):
        widget.slot_timeout = 60.0
```

Fallback: `ui.default_slot_timeout` applies to slots without either of the above, only on a UI that sets it.

**Cancellation is cooperative — the slot must have checkpoints.** Requesting a cancel sets a flag; the slot stops when it next reaches a checkpoint. Two ways to have one, both feeding the same scope:

| Style | Call | Stops by |
|:---|:---|:---|
| bool | `if not update(i): break` (via `sb.progress`) | returning normally |
| exception | `ptk.CancelScope.check()` | raising `OperationCancelled`, caught by the dispatcher |

A slot whose body is a single long host call has no checkpoint and therefore cannot be stopped; the warning dialog reports that instead of implying otherwise. Nothing in-process can preempt a native call.

**Host differences** are supplied by a `CancelProvider` registered at startup (`mtk.MayaCancelProvider`, `btk.BlenderCancelProvider`). The provider decides what Esc means, whether progress mirrors into host-native UI, whether `rollback=True` can be honored (`supports_rollback` — Maya yes, Blender/standalone no), and whether the progress pump excludes queued user input. See [managers/cancel_manager.py](../../uitk/managers/cancel_manager.py).

### `widget.refresh_on_show: bool`

Re-run the `*_init` method on every subsequent show (not just the first). Useful for UIs that reflect environment state — workspace folders, active scene, recent files.

```python
def list000_init(self, widget):
    widget.refresh_on_show = True
    widget.clear()
    # populate from current workspace state
```

### `widget.restore_state: bool`

Opt out of QSettings-backed value persistence for this widget. Default `True`. Disable when the value is driven by an external store.

```python
def txt_shot_name_init(self, widget):
    widget.restore_state = False   # backed by ShotStore instead
```

### `widget.block_signals_on_restore: bool`

When state is restored from QSettings, block signals during the write so the slot doesn't fire as a side effect. Default `False`.

```python
def chk_mode_init(self, widget):
    widget.block_signals_on_restore = True
```

### `widget.perform_restore_state(force=False)`

Re-applies the persisted state to the widget.

---

## 7. The slot class constructor

A canonical slot class:

```python
class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor

        # Per-widget tweaks that apply regardless of init order:
        for name in ("spn_start", "spn_end"):
            w = getattr(self.ui, name, None)
            if w is not None:
                w.debounce = 400
                w.setKeyboardTracking(False)
```

Accessing `self.ui.<widget_name>` triggers lazy widget registration (see `MainWindow.__getattr__` in [mainWindow.py](../../uitk/widgets/mainWindow.py)) — safe to touch during `__init__`.

### Per-domain slot splitting

Large apps split slot logic by domain. Each slot class handles one UI; a shared base holds cross-cutting concerns:

```
slots/
├── _slots.py          # class Slots: shared base
├── cameras.py         # class CamerasSlots(Slots)
├── editors.py         # class EditorsSlots(Slots)
├── selection.py       # class SelectionSlots(Slots)
└── scene.py           # class SceneSlots(Slots)
```

Each slot class wires a single UI (`cameras.ui`, `editors.ui`, …). The shared `_slots` base carries `self.sb` setup, logging, common helpers.

See `tentacle/tentacle/slots/` for a full example (one class per category serves every host, reaching it through an injected toolkit).

---

## 8. Slot history

The Switchboard tracks recently-called slots in `sb.slot_history()`. Useful for undo / redo bars, debug UIs, re-run-last-action buttons.

```python
last = self.sb.prev_slot          # last called slot method
history = self.sb.slot_history()  # full list, most recent last
```

---

## 9. What UITK does *not* do for slots

- **No validation.** The dispatcher puts no `try/except` around your slot: an exception propagates through Qt's signal dispatch (traceback on the console; the app keeps running) and the widget stays connected. Add your own `try/except` + user feedback (`sb.message_box`) for risky operations. (`*_init` methods are the exception — errors there are caught and logged so one widget can't abort the panel open.)
- **No automatic thread offload.** Long-running slots block the UI thread unless you wrap them yourself (`QThread` / `QtConcurrent.run`); `@Cancelable` adds cancellation and a warning dialog, not offload. Surface progress via `sb.progress(...)` (routes to the active UI's `Footer.progress`).
- **No input-argument coercion.** Signal args are passed through as Qt delivers them. A `QSpinBox.valueChanged(int)` slot gets an `int`; a `QTreeWidget.itemClicked(item, column)` slot gets both.

---

## Links

- [User Guide](../USER_GUIDE.md) — tutorial-style introduction
- [Widgets](widgets.md) — what custom signals each UITK widget adds
- [Cookbook](../COOKBOOK.md) — patterns: hosted/standalone launch, cross-UI sync, debounced search, custom handlers
- [Architecture](../design/architecture.md) — how the connection actually happens internally
