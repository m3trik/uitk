# Cookbook

Patterns extracted from real UITK apps — among them [mayatk](https://github.com/m3trik/mayatk) (Maya utilities) and [tentacle](https://github.com/m3trik/tentacle) (a DCC launcher). Each recipe shows the setup, the code, and when to use it; the host apps named are examples, and the patterns work in any Qt app.

**Nav**: [← README](README.md) · [User Guide](USER_GUIDE.md) · [Slots](SLOTS.md) · [Widgets](WIDGETS.md) · [Marking Menu](MARKING_MENU.md) · [Architecture](ARCHITECTURE.md) · [API](API_REFERENCE.md)

---

## Hosted vs. standalone launch

**Problem**: your tool should run inside a host app's shell when one is running (tentacle's marking menu, here), but also work standalone for `__main__` testing or when that shell isn't installed.

**Solution**: an optional `sb` parameter on a static `launch` method of the slots class. If present, use the caller's Switchboard via the marking menu handler. If absent, build a private one.

A sketch of the pattern, host-agnostic. tentacle's shared Channels tool (`tentacle/slots/tools/channels.py`) keeps only the hosted half: its tools always open through tentacle's marking menu.

```python
class ChannelsSlots(...):
    @staticmethod
    def launch(sb=None, targets=None, filter=None, search=None):
        """Open the Channels UI, optionally pre-targeted."""
        if sb is None:
            # Standalone: private Switchboard
            from uitk import Switchboard

            sb = Switchboard(ui_source="channels.ui", slot_source=ChannelsSlots)
            ui = sb.loaded_ui.channels
            ui.show(pos="screen")
        else:
            # Hosted: delegate to tentacle's marking menu
            ui = sb.handlers.marking_menu.show("channels")

        slots = sb.get_slots_instance(ui)
        if slots is not None:
            slots.apply_launch_config(targets=targets, filter=filter, search=search)
        return ui
```

Callers use `ChannelsSlots.launch(sb=self.sb, targets=...)`.

**Why this works**: `marking_menu.show()` knows how to reparent, style, and lifecycle-manage a standalone window inside the radial shell. `Switchboard(...)` does the same for a standalone app. The slot class sees the same `self.sb` in both paths.

---

## Per-domain slot splitting

**Problem**: a 5000-line slot class file is unmaintainable, but all slots need access to shared DCC helpers.

**Solution**: one slot class per UI, all inheriting a shared base.

```
tentacle/slots/
├── _slots.py             # class Slots
├── cameras.py            # class CamerasSlots(Slots)
├── editors.py            # class EditorsSlots(Slots)
├── selection.py          # class SelectionSlots(Slots)
├── scene.py              # class SceneSlots(Slots)
├── main.py               # class MainSlots(Slots)
└── preferences.py        # class PreferencesSlots(Slots)
```

```python
# _slots.py — shared base
class Slots:
    def __init__(self, switchboard):
        self.sb = switchboard
        # Common setup, shared helpers
```

```python
# selection.py — one class per UI
from uitk import Signals, WidgetComboBox, ToolBox
from tentacle import Slots

class SelectionSlots(Slots):
    def __init__(self, switchboard):
        super().__init__(switchboard)
        self.ui = self.sb.loaded_ui.selection

    def list000_init(self, widget): ...

    @Signals("on_item_interacted")
    def list000(self, item): ...
```

UITK's [class resolution](SLOTS.md#1-class-resolution) finds `SelectionSlots` for `selection.ui` by its standard `<Base>Slots` name. Prefer that spelling over a bare `Selection` (which binds too): the class name also keys the users' shortcut overrides, so it is persistent state.

---

## Debounced input with clean value commits

**Problem**: a spinbox that triggers a recalculation — you don't want the slot firing on every arrow-click, and you definitely don't want it firing mid-keystroke with a half-typed value.

**Solution**: combine `widget.debounce` with `setKeyboardTracking(False)`.

```python
class ShotsController:
    def __init__(self, slots_instance):
        self.ui = slots_instance.ui

        for name in ("spn_shot_start", "spn_shot_end"):
            w = getattr(self.ui, name, None)
            if w is not None:
                w.debounce = 400                 # coalesce rapid clicks
                w.setKeyboardTracking(False)     # no mid-edit valueChanged
```

`setKeyboardTracking(False)` makes the spinbox only emit `valueChanged` on commit (Enter / focus loss / arrow click), not on every keystroke. Without it, clearing "100" to retype "200" emits `valueChanged(0)` mid-edit. See the keyboard-tracking block of tentacle's Shots panel ([`slots/tools/_shots/controller.py`](https://github.com/m3trik/tentacle/blob/main/tentacle/slots/tools/_shots/controller.py)) for the real scenario this guards against.

The uitk spin boxes go one step further: they report `adjusting` while a mouse button is held on the box or a typed edit is uncommitted, and the debounced dispatch waits for that to clear — so a slot that re-renders on every value (the Shadow Rig's Softness) runs once, when the user lets go. Both settings can live in the `.ui`: `keyboardTracking` is a Qt property, `debounce` a dynamic one (`stdset="0"`).

---

## Cross-UI widget sync

**Problem**: `main.ui` and `main#submenu.ui` both have a `chk_hidden` checkbox. Toggling one should update the other.

**Solution**: nothing. UITK does it automatically via [MainWindow.sync_widget_values](../uitk/widgets/mainWindow.py) — when a widget's default signal fires, the value is propagated to same-named widgets in all tag-related UIs (via `get_ui_relatives(upstream=True, downstream=True)`).

The only requirements:
- Same `objectName` across UIs.
- UIs share a base name (e.g. `main` / `main#submenu`).
- `widget.restore_state` remains `True` (default).

---

## Refresh-on-show for environment-sensitive UIs

**Problem**: a workspace browser list should reflect the current working folder, not a snapshot from app launch.

**Solution**: `widget.refresh_on_show = True` in `*_init` — re-runs the init on every show.

*Maya-flavored example* — swap `mtk.get_env_info(...)` for any environment probe; the `refresh_on_show` mechanism itself is host-agnostic.

```python
def list000_init(self, widget):
    if not widget.is_initialized:
        widget.refresh_on_show = True

    widget.clear()
    workspace = mtk.get_env_info("workspace_dir")
    if not workspace or not os.path.isdir(workspace):
        widget.setVisible(False)
        return

    w = widget.add(workspace)
    self._populate_dir_sublist(w.sublist, workspace, max_depth=2)
    widget.setVisible(True)
```

Modeled on the Workspace tab in [tentacle main.py](https://github.com/m3trik/tentacle/blob/main/tentacle/slots/main.py) (`MainSlots.list000_init`).

---

## Esc-cancel for heavy slots

**Problem**: a "Render All" button might take 5 minutes. The user should be able to abort.

**Solution**: decorate the slot with `@Cancelable(timeout=N)` **and give the work checkpoints**. The decorator runs the slot inside a `ptk.CancelScope`, shows a "still running…" dialog (Keep Waiting / Cancel) after the threshold, and wires the host's Esc source into the scope. Cancellation is *cooperative*: Esc sets a flag, and the slot stops at its next checkpoint.

The easiest checkpoint is progress reporting — `update()` returns `False` once canceled, so a loop that reports progress is already cancellable:

```python
from uitk.switchboard import Cancelable

class MyTool(SlotsBase):
    @Cancelable(300)
    def btn_render(self, widget):
        with self.sb.progress(total=240, text="Rendering") as update:
            for frame in range(1, 241):
                if not update(frame):
                    break            # user cancelled
                render_frame(frame)

    # Rollback (Maya only): undo the partial work on cancel.
    @Cancelable(60, message="Texture optimization", rollback=True)
    def btn_optimize(self, widget):
        ...
```

Helpers nested arbitrarily deep can add a checkpoint without taking a scope parameter, and stay plain functions when nothing is monitoring them:

```python
import pythontk as ptk

def process_all(items):
    for item in items:
        ptk.CancelScope.check()      # raises OperationCancelled if cancelled
        process(item)
```

**A slot with no checkpoints cannot be canceled.** If the whole slot is one long host call (`cmds.bakeResults`, an export), nothing can interrupt it from inside the process — the dialog says so rather than implying Esc will work. For those, either break the work into chunks that report progress, or run it in a subprocess where cancel means killing the child.

Plain (undecorated) slots run without monitor overhead — the dispatcher's universal wait cursor is the only feedback. The decorator is opt-in for genuinely heavy operations so the per-invocation thread-spawn cost isn't paid for every UI click.

Runtime override: `widget.slot_timeout = N` (set in a `*_init` method) takes precedence over the decorator. `ui.default_slot_timeout = N` still works as a UI-wide fallback when a host explicitly opts in.

Implementation in [SlotWrapper._invoke_cancelable](../uitk/switchboard/slots.py); host strategy in [managers/cancel_manager.py](../uitk/managers/cancel_manager.py).

---

## Presets — named value sets

**Problem**: let users save/load the current combination of N widgets' values by name.

**Solution**: `widget.menu.add_presets = True` on any widget's menu enables the preset template — a `ComboBox` whose `option_box` carries a compact toolbar: **Refresh**, **Save**, and a **menu button** (Rename / Open folder / Delete). Save and Rename name presets *inline* (type into the combo + Enter — no pop-up dialog). Or use `PresetManager` directly.

### Menu-embedded (zero ceremony)

```python
def btn_options_init(self, widget):
    widget.menu.add_presets = True                        # default dir (auto)
    widget.menu.presets.preset_dir = "~/.myapp/presets"   # optional custom dir
```

`add_presets` is a bool; the directory is set separately via the menu's `PresetManager` (`widget.menu.presets`). The combo itself is created lazily on the menu's first show.

### Programmatic

```python
# Standalone, with explicit widget list
from uitk.managers.preset_manager import PresetManager

mgr = PresetManager.from_widgets(
    preset_dir="~/.myapp/presets",
    widgets=[self.ui.chk_a, self.ui.spn_b, self.ui.cmb_c],
)
mgr.save("my_preset")
mgr.load("my_preset")
```

### MainWindow-scoped

```python
ui.presets.save("default")
ui.presets.load("default")
ui.presets.list()
```

Files are flat JSON — human-editable.

---

## Custom handler

**Problem**: you want a DCC-specific window behavior (e.g. docking into Maya's workspace) without forking UITK.

**Solution**: subclass `UiHandler`, register it at construction.

```python
from uitk import UiHandler

class MayaUiHandler(UiHandler):
    DEFAULT_STYLE = {
        **UiHandler.DEFAULT_STYLE,
        "flags": {"FramelessWindowHint": True, "WindowStaysOnTopHint": True},
    }

    def show(self, ui, pos=None, force=False, **kwargs):
        # Maya-specific: register as workspace control
        import maya.cmds as cmds
        if not cmds.workspaceControl(ui.objectName(), q=True, exists=True):
            cmds.workspaceControl(ui.objectName(), ...)
        return super().show(ui, pos=pos, force=force, **kwargs)


# Wire in:
sb = Switchboard(
    ui_source="./ui",
    slot_source="./slots",
    handlers={"ui": MayaUiHandler},
)
```

Access from slots: `self.sb.handlers.ui.show(...)`. Persistent config lives on the handler's `config` property (`sb.handlers.ui.config`, a `sb.configurable.branch("ui")` namespace).

---

## Debounced search field

**Problem**: live search as the user types. You want to filter as they type but not hammer the filter function on every keystroke.

**Solution**: default signal for `QLineEdit` is `textChanged` — combine with `debounce`.

```python
def txt_search_init(self, widget):
    widget.debounce = 250
    widget.setPlaceholderText("Search...")

def txt_search(self, text, widget):
    self._run_filter(text)   # only fires 250ms after last keystroke
```

For Enter-to-submit (ignoring `textChanged`):
```python
@Signals("returnPressed")
def txt_search(self, widget):
    self._run_filter(widget.text())
```

---

## Option box with BrowseOption

**Problem**: a path input that should have a "..." button opening a file dialog.

**Solution**: `BrowseOption` plugin.

```python
from uitk import OptionBox, BrowseOption

def txt_file_path_init(self, widget):
    browse = BrowseOption(
        callback=lambda: self.sb.file_dialog(file_types="Audio (*.wav *.mp3)"),
        icon="folder",
    )
    container = OptionBox(options=[browse]).wrap(widget)
    # container goes into your layout in the .ui file, or add it dynamically
```

Shorthand via the auto-patched manager:
```python
def txt_file_path_init(self, widget):
    widget.option_box.set_action(
        lambda: self.sb.file_dialog(file_types="Audio (*)"),
        icon="folder",
    )
```

---

## Dynamic submenu populated from state

**Problem**: a right-click menu on a tree item with options that depend on what's selected.

**Solution**: `ContextMenuOption` or use `widget.menu` with late-bound callbacks.

```python
def tree_nodes_init(self, widget):
    widget.menu.trigger_button = "right"
    widget.menu.add("QPushButton", setText="Rename", setObjectName="btn_rename")
    widget.menu.add("QPushButton", setText="Delete", setObjectName="btn_delete")
    widget.menu.btn_rename.clicked.connect(self._rename_selected)
    widget.menu.btn_delete.clicked.connect(self._delete_selected)

    # Keep item state in step with the selection, so the menu is
    # already correct whenever it opens:
    widget.itemSelectionChanged.connect(self._sync_menu_state)

def _sync_menu_state(self):
    item = self.ui.tree_nodes.currentItem()
    self.ui.tree_nodes.menu.btn_delete.setEnabled(
        item is not None and item.parent() is not None   # can't delete root
    )
```

(`menu.on_item_added` exists, but it fires when an item is *added* to the menu — it is not a before-open hook.)

---

## Log viewer inside the UI

**Problem**: route Python `logging` into a `TextEdit` in the running UI, color-coded by level.

**Solution**: `TextEditLogHandler`.

```python
import logging
from uitk.widgets.textEditLogHandler import TextEditLogHandler

class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor
        self._setup_logger()

    def _setup_logger(self):
        self.logger = logging.getLogger("my_app")
        self.logger.handlers.clear()
        self.logger.setLevel(logging.DEBUG)
        self.logger.addHandler(TextEditLogHandler(self.ui.txt_log))
```

The handler writes HTML with palette colors matching the active theme.

---

## Persistent config with live reaction

**Problem**: a setting that multiple UIs read, and all UIs should update when it changes.

**Solution**: `sb.configurable` key proxies with `.changed.connect()`.

```python
class EditorSlots:
    def __init__(self, **kwargs):
        self.sb = kwargs["switchboard"]
        self.ui = self.sb.loaded_ui.editor

        # React to theme changes
        self.sb.configurable.theme.changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, theme):
        self.ui.style.set(theme=theme)

    def btn_dark_mode(self):
        self.sb.configurable.theme.set("dark")   # fires .changed in every listener
```

Values are persisted to QSettings automatically. No explicit save / load calls.

Attribute access is a *single-level* key proxy — `configurable.theme`, not `configurable.app.theme` (a proxy has no sub-attributes). Namespacing goes through `sb.configurable.branch("app")`, but change callbacks live on the manager instance that registered them: connect and set through the **same** object (`sb.configurable` itself, or one stored branch), not two separate `branch(...)` calls.

---

## Marking menu recipes

*DCC-only*: these run inside a host with a main window to hook (the examples use Maya via `mayatk`). Verified against [\_marking_menu.py](../uitk/widgets/marking_menu/_marking_menu.py) and the tentacle/mayatk consumers.

### Starting a bare marking menu (Maya)

```python
from uitk import MarkingMenu
import mayatk as mtk

mm = MarkingMenu(
    host=mtk.MayaMarkingMenuHost(),
    ui_source="./ui",
    slot_source="./slots",
    bindings={"Key_F12": "main#startmenu"},
)
```

The host brings Maya's main window as the parent (which installs the activation shortcut at construction — the first `Key_*` in `bindings` becomes the activation key), `MayaUiHandler` for the standalone windows, `"MayaWindow"` as the shortcut window and the native-loop preload guard ([Hosting it in an application](MARKING_MENU.md#hosting-it-in-an-application-markingmenuhost)). `mm.show()` would open the default menu immediately; normally you just wait for the key.

### Adding a standalone launcher button

In the startmenu UI, add a `MenuButton` ([menuButton.py](../uitk/widgets/menuButton.py)) with its `target` property set to the UI name to open (e.g. `texture_editor` for a standalone window, `polygons#submenu` for a radial child). Optional `filterTags` reveals only matching groupboxes of a shared submenu.

Hover → navigates to a `#submenu` target. Click on a standalone target → launches the window and dismisses the marking menu. (The old convention — `QPushButton` named `i…` with the target smuggled into `accessibleName` — is retired.)

### Launching a standalone UI from a regular slot

```python
class CamerasSlots(Slots):
    def btn_texture_editor(self, widget):
        self.sb.handlers.marking_menu.show("texture_editor")
```

Dismisses the radial overlay, shows the standalone window with `UiHandler` styling applied.

### Customizing bindings at runtime

```python
# Persisted to a host-namespaced sb.configurable key
# ("marking_menu_bindings" + host suffix — see MARKING_MENU.md)
mm.bindings = {
    "Key_F11":                "mytools#startmenu",
    "Key_F11|LeftButton":     "render#startmenu",
}
# MarkingMenu.bindings.setter persists + triggers _build_bindings via the changed signal
```

---

## Packaging tips

- If you ship UIs + slots from a Python package (not filesystem paths), pass the module directly:
  ```python
  import my_app.ui
  import my_app.slots
  sb = Switchboard(ui_source=my_app.ui, slot_source=my_app.slots)
  ```
  UITK resolves module paths via `inspect.getfile` / `__file__`.

- `MANIFEST.in` must include `recursive-include my_app *.ui` for UIs to ship.

- Setuptools `package-data` in `pyproject.toml`:
  ```toml
  [tool.setuptools.package-data]
  "my_app" = ["*.ui", "*.json"]
  ```

---

## See also

- [User Guide](USER_GUIDE.md) — concepts used in every recipe
- [Slots](SLOTS.md) — the contract these recipes build on
- [Widgets](WIDGETS.md) — full widget reference
- [Marking Menu](MARKING_MENU.md) — the radial menu subsystem
