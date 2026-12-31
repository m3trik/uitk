# Architecture

How uitk is built and why: the Switchboard and its collaborators, how a slot is called, how state and handlers work, the two load paths. The [user guide](../USER_GUIDE.md) and [slots](../reference/slots.md) say what to do; this says how it works.

---

## 1. Design principles

1. **Convention over configuration.** Names carry meaning. UI filenames map to slot classes; `objectName`s map to methods; `#`-tags map to UI hierarchy. Every convention is overridable.
2. **Composition over inheritance.** Widgets gain capabilities through narrow mixins (`MenuMixin`, `OptionBoxMixin`, `AttributesMixin`, `RichText`), not deep class trees. The Switchboard itself is a facade (`_core.py`) over private collaborators in [uitk/switchboard/](../../uitk/switchboard/), each owning one subsystem's state; every public method stays on `Switchboard`.
3. **Lazy everything.** Widgets register on first access. UIs load on first attribute access (`sb.loaded_ui.editor`). Menus and option boxes create themselves only when touched. Slot signatures are introspected once, then cached.
4. **Dependency injection, not global state.** Slot classes receive the `Switchboard` via constructor kwargs. Handlers are registered with the Switchboard. No singletons in the hot paths (`SingletonMixin` appears only where one-per-host *is* the semantics: `MarkingMenu`, and `BaseHandler` for handler instances).
5. **Extend via registries and handlers.** New widgets, slots, icons, and UIs get added to typed registries. New behaviors (window positioning, styling, DCC integration) get added as handlers on `sb.handlers.*`.

---

## 2. System overview

```
                     ┌─────────────────────────────────────┐
                     │           Switchboard                │
                     │ (loader delegate + collaborators +   │
                     │  RegistryManager)                    │
                     └─────────────────────────────────────┘
                                       │
          ┌────────────────┬───────────┼─────────────┬──────────────────┐
          │                │           │             │                  │
          ▼                ▼           ▼             ▼                  ▼
    RegistryManager loaded_ui   registered_    slot_instances      sb.handlers
    ui_registry    (WeakValue)  widgets        (per-UI)            .ui  (UiHandler)
    slot_registry               registered_                         .marking_menu
    widget_registry             icons                               .<custom>
    icon_registry
          │
          │ MainWindow(QMainWindow + AttributesMixin + TooltipMixin + LoggingMixin)
          ▼
    ┌──────────────────────────────────────────────────────┐
    │ tags · state · settings · style · widgets set · slots │
    │ lifecycle signals · pin state · footer · size grip    │
    └──────────────────────────────────────────────────────┘
          │
          ▼  child widgets registered via QEvent.ChildPolished filter
    Widget (base Qt class + MenuMixin + OptionBoxMixin + mixins)
    widget.ui · widget.base_name() · widget.type · widget.derived_type
    widget.default_signals() · widget.get_slot() · widget.init_slot()
    widget.restore_state · widget.debounce · widget.slot_timeout
```

---

## 3. Switchboard — the orchestrator

[uitk/switchboard/_core.py](../../uitk/switchboard/_core.py). The Switchboard
is a facade: each public method delegates in one line to a private
collaborator co-located in the [uitk/switchboard/](../../uitk/switchboard/)
package, which owns that subsystem's behavior and state:

```python
class Switchboard(QtCore.QObject, ptk.HelpMixin, ptk.LoggingMixin):
    # collaborators, built in __init__:
    _slots       # _Slots:         slot resolution, deferred init, connect_slot, repeat_last
    _shortcuts   # _Shortcuts:     slot shortcuts, commands, cold-start standins
    _widgets     # _Widgets:       widget resolution + registration, visibility policy
    _gates       # _Gates:         gate / recheck_gates / unmet_policy
    _rules       # _Rules:         enable_when / show_when / text_from / value_from / check_fields
    _values      # _WidgetValues:  what a control's value means (read / write / change signal)
    _groups      # _ControlGroups: button groups, toggle_multi, linked spin boxes, reset buttons
    _dialogs     # _Dialogs:       message/input/file/form dialogs, progress, busy cursor
    _event_loop  # _EventLoop:     defer_with_timer, simulate_key_press, gc_protect
    _names       # _Names:         tag/base name parsing, legal names, name patterns
    # plus _Placement (center_widget), _UitkNamespace (the __getattr__ fallback to
    # uitk symbols) and the sb.editors registry (_EditorRegistry); sb.style is the
    # facade's own lazy StyleSheet accessor.
```

Each collaborator lives in `uitk/switchboard/<name>.py`, one concept each
(`slots.py`, `shortcuts.py`, `widgets.py`, `widget_values.py`, `rules.py`,
`control_groups.py`, `dialogs.py`, `placement.py`, `event_loop.py`,
`names.py`, `editors.py`, `namespace.py`). Each is handed what it needs: the
Switchboard where it reads state a host changes after construction
(`context_tags`, settings, the name vocabulary), else getters for the
Switchboard's logger and tables plus the other collaborators it uses -- never
a captured value. One holding the Switchboard calls the public methods through
it, so an override or patch of `sb.<method>` reaches every caller. They are implementation pieces, never
imported outside the package — the `switchboard` subpackage is the
encapsulation boundary.

The companion module [uitk/managers/shortcut_manager.py](../../uitk/managers/shortcut_manager.py)
holds the *generic* shortcut primitives (``GlobalShortcut``,
``ShortcutManager``) that any Qt widget can adopt
without involving Switchboard.

### Registries

Built by `RegistryManager` in [uitk/managers/registry_manager.py](../../uitk/managers/registry_manager.py). Four typed registries:

| Registry | Inclusion pattern | Fields |
|:---|:---|:---|
| `ui_registry` | `*.ui` | filename, filepath |
| `slot_registry` | `*.py` (excluding `*_ui.py`) | classname, classobj, filename, filepath |
| `widget_registry` | `*.py` (excluding `*_ui.py`) | classname, classobj, filename, filepath |
| `icon_registry` | `*.svg, *.png, *.jpg, *.jpeg, *.bmp, *.ico` | filename, filepath |

Each accepts paths, module objects, directories (recursive or not), or class objects. The `FileRegistry` abstraction extends `ptk.NamedTupleContainer` for query / filter operations.

### Namespace handlers

Four `ptk.NamespaceHandler` instances give dot-notation access with lazy resolution:

```python
sb.loaded_ui.editor            # calls _resolve_ui("editor") → returns MainWindow
sb.registered_widgets.PushButton
sb.registered_icons.save
sb.slot_instances.editor       # returns EditorSlots instance (weak-ref caches removed here)
```

Three use `WeakValueDictionary` under the hood (`loaded_ui`, `registered_widgets`, `registered_icons`) so destroyed widgets don't pin memory.

### Settings

`sb.settings = SettingsManager(namespace="switchboard")` — a QSettings wrapper whose attributes are `SettingItem` proxies, one key each: `.get()`, `.set()`, `.changed.connect(cb)`. A proxy has no sub-keys (`branch(name)` nests a namespace), and assigning (`sb.settings.key = 1`) raises `AttributeError`, so a value never replaces its proxy by accident.

`sb.configurable = sb.settings.branch("configurable")` — nested namespace for handler DEFAULTS and app-wide config.

```python
sb.configurable.branch("ui").default_position.set("cursor")
sb.configurable.branch("my_feature").enabled.changed.connect(self._on_toggle)
```

### Handler ecosystem

`sb.handlers` is a plain namespace. Handlers registered at construction or via `register_handler(name, instance, defaults)`:

```python
sb = Switchboard(handlers={"ui": UiHandler, "my_svc": MyService})
sb.handlers.ui                    # instance
sb.handlers.my_svc.do_something()
```

A handler class's `DEFAULTS = {...}` seeds `sb.configurable.branch("<handler_name>")`, so its config is saved and live. See [handlers/ui_handler.py](../../uitk/handlers/ui_handler.py) for the `UiHandler.DEFAULTS` example.

---

## 4. Package bootstrap — lazy symbol exposure

`uitk/__init__.py` uses `pythontk.bootstrap_package` to expose every public symbol via a module-level `__getattr__`. The `DEFAULT_INCLUDE` dict maps `module.path` to symbol name(s):

```python
DEFAULT_INCLUDE = {
    "switchboard._core": "Switchboard",
    "switchboard.slots": ["Signals", "SlotWrapper", "Cancelable"],
    "widgets.pushButton": "PushButton",
    # ...
}
```

Result: `from uitk import Signals, PushButton, Switchboard` works without any of those modules actually importing at package load time. First access triggers the import and caches the class on the package.

This matters because UITK is used inside DCCs (Maya, Blender) where import-time cost is visible to the user and import-time side effects are banned (a `PushButton` import that accidentally built a `QApplication` would crash a Maya startup).

---

## 5. MainWindow — the UI wrapper

[uitk/widgets/mainWindow.py](../../uitk/widgets/mainWindow.py). Every loaded `.ui` file is wrapped in a `MainWindow` (not the `QMainWindow` from the `.ui` — UITK wraps it).

### Responsibilities

- Store **tags**, **path**, **settings branch** — `Switchboard.add_ui` passes `sb.ui_settings(name)`, the branch `"<name><host-suffix>"`, host-namespaced (`mirror` → `mirror_maya`) so DCC hosts sharing the QSettings backend don't collide; a directly-constructed `MainWindow` defaults to its own `SettingsManager(app=<name>)`.
- Hold the **StateManager** for widget persistence.
- Hold the **StyleSheet** manager for theming.
- Track registered widgets in `self.widgets` (set).
- Emit **lifecycle signals**: `on_show`, `on_first_show`, `on_hide`, `on_close`, `on_focus_in/out`, `on_child_registered(widget)`, `on_child_changed(widget, value)`, `on_pinned_changed(bool)`.
- Adopt a **footer**: an embedded child named `"footer"` is always adopted; otherwise one with a size grip is constructed only when `add_footer=True` (default `False`).
- Debounced **geometry save** (500ms timer) on resize/move.
- **Pin state** via `_pinned` + `request_hide()` — pinned windows, and windows whose header has no pin button, refuse `request_hide`.

### Child widget registration

When a widget is added to the central widget tree, Qt fires a `QEvent.ChildPolished` on the `MainWindow`. The `MainWindow.eventFilter` catches it and calls `register_widget(child)`. No manual registration, no timing issues.

```python
def eventFilter(self, watched, event):
    if watched is self and event.type() == QtCore.QEvent.ChildPolished:
        child = event.child()
        if isinstance(child, QtWidgets.QWidget):
            if child.objectName() and child not in self.widgets:
                self.register_widget(child)
    return super().eventFilter(watched, event)
```

`register_widget` injects these attributes onto the widget:

| Attribute | Role |
|:---|:---|
| `widget.ui` | Back-reference to `MainWindow` |
| `widget.base_name()` | Name with tags and trailing digits stripped |
| `widget.legal_name()` | Illegal chars replaced with `_` |
| `widget.type` | `type(widget)` |
| `widget.derived_type` | Nearest `QtWidgets` base class |
| `widget.default_signals()` | Default signal name: the widget's own `state_signal`, else its type's ([Slots §3](../reference/slots.md#3-default-signals)) |
| `widget.get_slot()` | Connected slot method or None |
| `widget.init_slot()` | Manually invoke `*_init` (args ignored) |
| `widget.call_slot(*a, **kw)` | Manually invoke the handler |
| `widget.connect_slot(s=None)` | Connect widget signal → slot |
| `widget.is_initialized` | Flag for first-show setup |
| `widget.refresh_on_show` | Re-run `*_init` on each show |
| `widget.restore_state` | Opt out of state persistence |
| `widget.block_signals_on_restore` | Restore its value without emitting |
| `widget.debounce` | Milliseconds to coalesce its signal (also a `.ui` dynamic property); held while `widget.adjusting` is true |
| `widget.slot_timeout` | Seconds before a cancelable slot warns; else `ui.default_slot_timeout` |
| `widget.tooltip` | The rich-tooltip proxy (`pythontk.TooltipFormat`), shown by `TooltipPresenter` |

(plus `perform_restore_state()` and `register_children()`). The mixins add `widget.menu` (`MenuMixin`), `widget.option_box` (`OptionBoxMixin`) and `set_attributes` / `set_flags` (`AttributesMixin`).

The widget is then added to `self.widgets`, `on_child_registered` is emitted, and `widget.init_slot()` is called (which runs the slot class's `<name>_init` method if one exists).

### Lifecycle sequence on first show

```
1. showEvent()
2. CollapsableGroup._enforce_state(suppress_resize=True)  # settle groups
3. restore_window_geometry()                              # restore size/pos
4. register_children()                                    # catch widgets not caught by ChildPolished
5. trigger_deferred()                                     # run deferred setup
6. on_first_show signal                                   # slot classes hook here (run_when_ready)
7. fit_height_to_content()                                # after step 6, so a page its wiring hid takes its height
                                                          # with it; trims vertical dead space ONLY when step 3
                                                          # restored nothing and fit_to_content_on_show=True; a
                                                          # restored geometry instead gets a min/max re-sync so stale
                                                          # dead space snaps off while a hand-expanded height survives
8. _ensure_on_screen()                                    # clamp to monitor (after fit, so it sees the final height)
9. on_show signal
10. is_initialized = True
```

Steps 2-8 run before the native window maps. Subsequent shows skip steps 2-4 and 6-8.

### Cross-UI state sync

When a widget's default signal fires, `MainWindow._add_child_changed_signal` forwards the value to `on_child_changed(widget, value)`, which calls `sync_widget_values` → iterates `get_ui_relatives(upstream=True, downstream=True)` and writes the value into **every** related surface's settings store — loaded or not (unloaded siblings get a cached `StateManager` on the same host-namespaced branch a load would use). Same-named widgets in live relatives are also updated visually with their own saves suppressed, so the mirror can't ping-pong; finally the current widget's own state is saved.

---

## 6. Slot system — how `btn_save()` actually gets called

Implementation: [switchboard/slots.py](../../uitk/switchboard/slots.py).

### Resolution

1. Widget registers on `MainWindow`.
2. `init_slot(widget)` runs → looks up `slots.<objectName>_init` → calls it if found. (If the slots instance doesn't exist yet, the widget is parked on a placeholder and both phases below run in a deferred batch once it does.)
3. `connect_slot(widget)` runs:
   - Find `slots.<objectName>` method.
   - Determine signals: from `@Signals` decorator (wrapper attribute), or `widget.default_signals()`.
   - Connect each signal to its own `SlotWrapper(slot, widget, sb)`.
4. State init: capture the widget's default value, then restore its persisted state (§7). The immediate path runs steps 2–4 with the widget's signals blocked; the deferred batch instead suppresses state saves across both phases — either way an init-time value change can't overwrite the stored state.

### SlotWrapper

The wrapper handles four concerns:

1. **Parameter injection.** Caches `inspect.signature(slot)` per slot function, checks if `widget` is in the param names. If yes and caller didn't pass it, injects `widget=self.widget`; kwargs not in the signature are dropped.
2. **Debounce.** If `widget.debounce > 0`, stores args in `_debounce_args`, starts/restarts a single-shot `QTimer`, defers `_invoke` until the timer fires.
3. **Cancellation (opt-in).** When the slot is decorated `@Cancelable(timeout=N)`, or the widget/UI set `slot_timeout` / `default_slot_timeout`, `_invoke_cancelable` runs the call inside an *activated* `ptk.CancelScope` (so `sb.progress` and `ptk.CancelScope.check()` reach it without being passed anything), brackets it in the host's transaction via the registered `CancelProvider`, and wraps it in `ptk.ExecutionMonitor.execution_monitor(..., cancel_scope=scope)` for the warning dialog and spinner. Cancel requests — dialog button, host Esc peek, key-hold probe — only *flag the scope*; the slot stops at its next checkpoint. Nothing injects an exception into the main thread (that lands at an arbitrary bytecode boundary and can't be revoked); the async-interrupt path survives only behind the dialog's explicit *Force Stop*. Undecorated slots skip all of this — no per-call thread spawn.
   Plus, regardless of the above: every slot dispatch runs inside `CursorManager.busy()` (`uitk/managers/cursor_manager.py`): `Qt.WaitCursor` as the application override cursor for the slot's duration, the dispatcher's own stack entry removed on exit wherever it sits (opt-out via `no_busy_indicator` on the widget or UI; auto-suspended while a native modal dialog blocks the app). The cursor is OS-driven so it animates even when DCC commands hold the Qt event loop.
4. **History.** Pushes slot onto `sb.slot_history` before execution.

### `@Signals` — the decorator

```python
class Signals:
    def __init__(self, *signals):      # @Signals("clicked", "pressed")
        self.signals = signals
    def __call__(self, func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        wrapper.signals = self.signals  # The mixin reads this attribute
        return wrapper
```

The wrapper annotation (`wrapper.signals`) is the override signal. `Signals()` with no args attaches an empty tuple, which means "don't auto-connect"; a named signal the widget lacks is skipped.

`@Signals.blockSignals` is a separate classmethod decorator that calls `self.blockSignals(True)` around execution and restores the *prior* block state on exit (not an unconditional unblock).

---

## 7. State management

Layered — each layer speaks to one concern.

```
    Widget value                 (int, str, bool, QColor, …)
         │
         ▼
    ValueManager                 get_value_by_signal / set_value_by_signal
         │ (per widget type: uses text(), value(), isChecked(), currentIndex())
         ▼
    StateManager                 save / load / apply / capture_default
         │ (per-widget state key: "<objectName>/<signal_name>")
         │ (protections: no None to text widgets, primitives + JSON containers only)
         ▼
    SettingsManager              QSettings-backed key/value store
         │ (SettingItem proxies: .get(), .set(), .changed.connect())
         │ (namespaces via .branch(name))
         ▼
    QSettings                    Platform-native persistent storage
```

`MainWindow.state = StateManager(self.settings)`. `ui.settings = sb.ui_settings(name)`, the branch `"<name><host-suffix>"` — each UI gets its own host-namespaced settings branch (see §5), keyed by `objectName`; another panel reads it by the same call, loaded or not.

Protections in `StateManager`:
- Skips applying `None` to text widgets (would clear valid text).
- Serializes primitives (`int`, `float`, `str`, `bool`) directly and containers (`list`/`dict`/`tuple`) as JSON; Qt enums are coerced to their int value; anything else is dropped.
- Handles non-stateful signals (e.g. `clicked`) by not writing state, and skips the transient `-1` "no selection" index a repopulating combo box reports.

---

## 8. Handler ecosystem in detail

Handlers extend UITK without subclassing `Switchboard`. Three touchpoints:

1. **Instantiation.** Pass `handlers={"name": HandlerClass}` to `Switchboard`. Each class is instantiated with `switchboard=self` (or `HandlerClass.instance(switchboard=self)` if it has an `instance` classmethod, as `SingletonMixin` does).
2. **Defaults.** `HandlerClass.DEFAULTS = {...}` seeds `sb.configurable.branch(<name>)`. The handler reads its config through that branch (`BaseHandler.config`), so it is saved and live.
3. **Registration.** The handler instance is attached at `sb.handlers.<name>`. Slot classes and other handlers access it directly: `self.sb.handlers.ui.apply_styles(ui)`.

The built-in handlers (`UiHandler`, `EditorHandler`, `ExternalAppHandler`, the marking menu), the launcher's contract, window persistence, launch code and a handler of your own: [Handlers](../reference/handlers.md).

---

## 9. StyleSheet & theming

[themes/style_sheet.py](../../uitk/themes/style_sheet.py). Palette-driven theming rather than free-form CSS.

Themes are Python dicts:
```python
themes = {
    "dark": {
        "WIDGET_BACKGROUND": "rgb(60,60,60)",
        "BUTTON_HOVER":      "rgb(100,130,150)",
        "TEXT_COLOR":        "rgb(220,220,220)",
        "ACTION_VALID_FG":   "#9CC69B",  # ptk.Palette.status("dark")["success"]
        # ...
    },
    "light": { ... }
}
```

Three themes ship built in: `dark`, `light`, and `high-contrast` (opaque, WCAG-minded).

`ui.style.set(theme=..., style_class=...)` substitutes `{TOKEN}` placeholders in the theme's QSS template (`themes/style.qss`) and applies it to the window. Emits `theme_changed(widget, name, vars)` for downstream consumers (icon recoloring, custom overlays).

Validation feedback on `LineEdit` is palette-driven: the widget stamps an `actionState` dynamic property, and `style.qss` property selectors map each state to the `ACTION_VALID_FG/BG`, `ACTION_INVALID_FG/BG`, `ACTION_WARNING_FG/BG`, `ACTION_INFO_FG/BG`, `ACTION_INACTIVE_FG` tokens.

Monochrome SVG icons are auto-colored by the `IconManager` service — `StyleSheet.set` pushes the resolved `ICON_COLOR` into it on every apply. The set (`uitk/icons/`) is drawn in one grammar, held by `tests/test_icons.py`: a 16 px grid, a 1.5 px round stroke, one placeholder color; context at a second tone (`opacity="0.45"`), an off state as its glyph dimmed under a full slash; a name that says the thing and then its state (`_off`, `_filled`, `_open`), a family sharing its first word; one glyph per name. It names no domain: a product registers its own folder (`IconManager.register_icon_dir`). A name is drawn through `IconManager.icon_map` (`IconMap`): the button's own choice, else the application's, else uitk's, else the file of that name. The switchboard names the buttons that can have their own (`IconManager.name_button`): those a panel's Slots class handles.

---

## 10. UI hierarchy via tag depth

`get_ui_relatives(ui, upstream=False, exact=False, downstream=False, reverse=False)` in [_core.py](../../uitk/switchboard/_core.py).

1. Resolve target to base name (`get_base_name("menu#file") == "menu"`).
2. Find all UIs in `ui_registry` sharing that base name.
3. Filter by tag depth (`name.count("#")`) vs. target's depth:
   - `upstream` → depth < target
   - `downstream` → depth > target
   - `exact` → depth == target

Returns names or loaded widgets depending on input type. Enables:
- Nested menus (`menu#file#recent` is descendant of `menu#file` is descendant of `menu`).
- Sibling navigation (all `cameras#*` submenus).
- Ancestor traversal for state sync.

---

## 11. Resolution order for `sb.loaded_ui.xxx`

From `_resolve_ui` in [_core.py](../../uitk/switchboard/_core.py):

```
sb.loaded_ui.editor
       │
       ▼
_resolve_ui("editor")
       │
       ├── find_ui_filename("editor", unique_match=True)
       │   ├── regex-match against ui_registry filenames
       │   └── returns "editor" or "editor#something" if unique
       │
       ├── if no filename match:
       │   └── _resolve_ui_using_slots("editor")
       │         ├── find slot class by name
       │         ├── if found: create empty UI + attach slot instance
       │         └── (enables "headless" slot classes without a .ui)
       │
       └── if filename match:
           ├── load_ui(filepath) → _loader.load(filepath)
           │    # the configured loader delegate builds the widget tree and
           │    # registers custom widgets from the .ui's <customwidgets>
           │    # block against widget_registry (§12)
           ├── add_ui(name, widget, path)
           │    ├── wrap in MainWindow
           │    ├── merge tags: filename + source tags + .ui uitk_tags
           │    │   (read via _loader.read_ui_tags, cached per name)
           │    ├── attach settings branch (host-namespaced)
           │    └── store in loaded_ui
           ├── emit on_ui_loaded(name)
           └── return MainWindow
```

Source tags come from `sb.register(ui_location=..., tags={"menu"})` — tag all UIs in a directory without renaming them. Given with a `slot_location`, they reach the UIs its classes build themselves.

---

## 12. UI loading & compilation

How a `.ui` file becomes a live widget tree. Two interchangeable delegates implement one contract; everything else in this doc is loader-agnostic.

### The loader contract

`Switchboard(loader=...)` resolves the kwarg via `_build_loader` in [_core.py](../../uitk/switchboard/_core.py):

| `loader` | Delegate | Mechanism |
|:---|:---|:---|
| `"runtime"` (default) | `RuntimeLoader` — [loaders/runtime.py](../../uitk/loaders/runtime.py) | `QtUiTools.QUiLoader` parses the .ui XML per load. No subprocess, no on-disk artifact. |
| `"compiled"` | `CompiledLoader` — [loaders/compiled.py](../../uitk/loaders/compiled.py) | Imports a generated, hash-stamped `_ui.py`; auto-recompiles when missing or stale. |
| class or instance | custom delegate | Instantiated with the Switchboard (classes); validated against the contract. |

The contract is three methods — `load(file)`, `read_ui_tags(path)`, `on_tags_written(path)` — checked up front in `_build_loader`, so a typo'd custom delegate fails at `Switchboard()` construction, not at first UI load. `sb.load_ui(file)` is a one-line dispatch to `self._loader.load(file)`; `_get_ui_tags` and `save_ui_tags` dispatch the other two.

### RuntimeLoader — parse per load

`QUiLoader` constructs the widget tree in C++ from the .ui XML on every load. Custom widgets named in the `<customwidgets>` block are resolved against `widget_registry`, passed to `registerCustomWidget` on a per-loader `QUiLoader` instance (registration doesn't leak into other loaders in the same application), and registered with the Switchboard so slot wiring sees them. An unresolvable class degrades to QUiLoader's plain-`QWidget` fallback with a debug log rather than aborting the load. A per-file metadata cache (keyed on mtime) collapses repeated tag/customwidget reads of an unchanged file to a single XML parse — mtime granularity is the documented trade-off vs. the CompiledLoader's content hash (see `runtime.py`'s module docstring for the full list).

### CompiledLoader — import a hash-stamped `_ui.py`

`CompiledLoader.load` calls `ensure_compiled` ([compile.py](../../uitk/compile.py)) — regenerate `<stem>_ui.py` next to the .ui if missing or stale — then imports the artifact under a unique path-keyed module name, instantiates its `__base_class__`, and runs `Ui_*().setupUi(form)`. The .ui stays the canonical source of truth; the artifact is disposable. What the compiled path buys:

- **Embedded metadata.** The generated header carries `__source_hash__`, `__uitk_tags__`, `__base_class__`, `__form_class__`, `__customwidgets__`, `__binding__` — readable via `read_embedded_hash/tags/base_class/form_class` without an XML parse or uic run.
- **Amortized load cost.** uic runs once per .ui edit, not once per load; repeat loads of an unchanged .ui in a session reuse the already-imported module (`_load_cache`, keyed on .ui mtime) and only re-run `setupUi` to build a fresh tree.
- **Header repair.** `CompiledLoader._resolve_header` feeds `compile_ui` a `header_resolver` that rewrites malformed C++-style `<header>` paths in legacy .ui files to the registered class's real `__module__` — fixing the import without touching the .ui. If an existing `_ui.py` (e.g. raw pyside6-uic output) fails to import, the loader force-regenerates through the resolver and retries once.

### Freshness — content hash, not mtimes

`is_compiled_fresh` accepts a `_ui.py` only if its embedded `__source_hash__` matches the SHA-256 of the current .ui bytes (`hash_ui_source`). An artifact without the uitk header (raw uic output, hand-written) is treated as stale and regenerated — uitk owns the `_ui.py` format end-to-end. There is an mtime fast path — header present *and* artifact newer than source is accepted without rehashing (the dominant cost when scanning dozens of UIs) — but whenever mtime is inconclusive the hash compare is canonical, so coarse-mtime filesystems and `touch`-style edits stay correct.

`compile_ui` writes atomically (unique temp name + `ptk.FileUtils.replace_file`), so a background precompile racing the lazy `ensure_compiled` path converges: both produce identical content for the same source, and whichever replace lands second wins.

### Compile toolchain — the runtime's own uic

`_detect_uic_command` prefers the raw `uic` binary bundled inside the *active* binding's package (`_find_bundled_uic`, binding from qtpy's `API_NAME`), falling back to the `pyside6-uic`/`pyuic5`/`pyuic6` wrappers on PATH (PyQt doesn't bundle uic in that layout). This matters when multiple PySide installs coexist — e.g. Maya 2025 ships PySide6 6.5.3 while a venv may run 6.10+: uic from a newer version emits enum-class syntax (`QSizePolicy.Policy.Ignored`) that older runtimes reject, so the compiled output must come from the runtime's own uic to be loadable. The generated body's binding imports are then rewritten to `qtpy`, keeping the artifact binding-agnostic.

### Fleet warm-up — `precompile_async`

`precompile_async(*paths, jobs=None, force=False)` compiles every stale .ui under *paths* in a daemon-thread pool and returns a `PrecompileJob` handle — truthy iff work started, `.stale` = queued count, `.reason` distinguishes `"none-stale"` from `"running"` (one job in flight at a time). Threads, not processes: uic is a subprocess that releases the GIL, and Windows `spawn` would re-import the caller's main module. Consumers: `MarkingMenu(precompile=True)` (off by default, and skipped unless the active loader is a `CompiledLoader` — otherwise nothing reads the artifacts) and the Switchboard browser's compile-all action (`force` toggle via its option box). Lazy `ensure_compiled` remains the fallback if a UI is needed before the job finishes.

### CLI

```
python -m uitk.compile <paths...> [--check] [--force] [-j N]
```

Scans directories recursively for .ui files; fresh ones are skipped by default. `--check` regenerates nothing — it prints `STALE:` per out-of-date file and exits non-zero, making it a CI gate. `--force` recompiles regardless of freshness.

### Tag round-trip

Both delegates read `uitk_tags` from the .ui XML directly (`extract_metadata`), never from a `_ui.py` header — registering a UI must not spawn a uic subprocess just to enumerate tags. `save_ui_tags` writes the tag property into the .ui atomically, then calls `_loader.on_tags_written(path)`: the CompiledLoader recompiles the artifact and drops its module cache; the RuntimeLoader just invalidates its metadata cache (QUiLoader re-reads the file on every load anyway).

---

## 13. Extension points — where to hook, where not to

| Task | How | Don't |
|:---|:---|:---|
| Add a custom widget | Subclass Qt widget + UITK mixins, let Qt Designer promote, ensure it's in `widget_source` or `DEFAULT_INCLUDE` | Don't edit `DEFAULT_INCLUDE` in your app — use `widget_source` |
| Add a DCC-specific window handler | Subclass `UiHandler`, pass via `handlers={"ui": MyUiHandler}` | Don't subclass `Switchboard` |
| Swap the UI loading strategy | `Switchboard(loader="compiled")`, or pass a class/instance implementing `load` / `read_ui_tags` / `on_tags_written` | Don't monkeypatch `load_ui` |
| Add cross-cutting behavior | New handler with `DEFAULTS` dict, register via `handlers={...}` | Don't monkeypatch `Switchboard` |
| Add a widget capability | New mixin in your own package, declare on your widgets | Don't edit UITK's mixins in-place |
| Run slots in background | Wrap slot body in `QThread` / `QtConcurrent.run`; surface progress via `sb.progress(...)` → `Footer.progress` | Don't offload inside the SlotWrapper |
| Persist custom config | `sb.configurable.branch("<namespace>").<key>` with `.get()`, `.set()`, `.changed.connect()` | Don't bypass with raw `QSettings` |
| React to theme change | Connect to `ui.style.theme_changed(widget, name, vars)` | Don't poll styles |
| React to widget lifecycle | Connect to `ui.on_show`, `on_first_show`, `on_child_registered`, etc. | Don't override `showEvent` without super |

---

## Links

- [uitk's AGENTS.md](../../AGENTS.md#architecture): where code goes, and the rules it keeps
- [Handlers](../reference/handlers.md), [slots](../reference/slots.md), [widgets](../reference/widgets.md), [the marking menu](../reference/marking_menu.md): each part in use
- [CODE_STANDARD](https://github.com/m3trik/m3trik/blob/main/docs/design/CODE_STANDARD.md): the ecosystem's shape, which this follows
