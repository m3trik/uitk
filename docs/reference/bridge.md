# Parameter Forms and Panels

Two layers under [`uitk/bridge/`](../../uitk/bridge/). **Parameter forms** — `AttributeSpec`, the `KindFactory` registry, `Formatters`, `ParamRegistry` — describe a set of parameters once and build, read and write their widgets; they stand alone (`AttributeWindow` uses them). **Parameter panels** — `ParamPanelSlots` — assemble them into a tool panel: a template picker, the parameter rows, presets, a log and a Run button, for any job that renders a template's parameters and hands them to a process. A DCC bridge (Marmoset, Substance, RizomUV) is one such job; so are the photogrammetry, Unity and WebXR apps.

## Why it exists

Every "run a parameterized job from a panel" tool is the same tool wearing a different logo: pick a template, tweak its parameters, press send. This package holds that machinery once (parameter widgets, presets, logging, template plumbing), so it cannot drift between copies: a panel subclass contributes only its own bits (its parameter module, its transport, its template directory, and the send action), and inherits everything else — including every widget *kind* the shared registry knows about.

## Anatomy of a parameter panel

The subsystem is six public modules under [`uitk/bridge/`](../../uitk/bridge/), all re-exported (lazily) from [`__init__.py`](../../uitk/bridge/__init__.py) so consumers write `from uitk.bridge import AttributeSpec, KindFactory, Formatters, Parameters, ParamRegistry, Tooltip, ParamPanelSlots`:

| Module | Owns |
|:---|:---|
| [`attribute_spec.py`](../../uitk/bridge/attribute_spec.py) | `AttributeSpec` — the Qt-free parameter description (a registry is declared without a Qt binding) |
| [`spec.py`](../../uitk/bridge/spec.py) | `KindFactory` — the `KindHandler` registry (widget build/read/write/change-signal per kind) |
| [`formatters.py`](../../uitk/bridge/formatters.py) | `Formatters` — per-target-language value renderers (`python_literal`, `lua_literal`, `js_literal`, `cli_raw`) |
| [`parameters.py`](../../uitk/bridge/parameters.py) | `Parameters` — helpers over a per-bridge `PARAMS` dict (`referenced_keys`, `defaults`, `render_context`) plus the shared specs (`scope_spec`, `carrier_spec`, `rig_mode_spec`); `ParamRegistry` — the base a bridge's registry subclasses so it declares only its `PARAMS` |
| [`tooltip.py`](../../uitk/bridge/tooltip.py) | `Tooltip` — rich-text parameter tooltips + per-template description extraction |
| [`slots.py`](../../uitk/bridge/slots.py) | `ParamPanelSlots` — the slot base class that assembles it all into a panel. The module is the facade (the contract, the init flow, bridge access, scope); the machinery lives in one private part per concept: [`_output_dir.py`](../../uitk/bridge/_output_dir.py), [`_param_rows.py`](../../uitk/bridge/_param_rows.py), [`_label_row.py`](../../uitk/bridge/_label_row.py), [`_presets.py`](../../uitk/bridge/_presets.py), [`_job_follow.py`](../../uitk/bridge/_job_follow.py), [`_template_combo.py`](../../uitk/bridge/_template_combo.py), [`_log_panel.py`](../../uitk/bridge/_log_panel.py), [`_header_menu.py`](../../uitk/bridge/_header_menu.py). Every hook below is overridable exactly as on one class |

**The surface is class-only.** Each module exposes one class namespace; there are no flat function re-exports (`KindFactory.make_widget`, `Formatters.python_literal`, `Parameters.referenced_keys`, `Tooltip.format_param_tooltip`).

### The panel's window

The window comes with the class: registering the Slots class with a Switchboard registers its `UI_NAME`, and `ParamPanelSlots.build_ui` makes the window from the one layout every panel shares ([`param_panel.ui`](../../uitk/bridge/param_panel.ui)). A panel ships no `.ui`; it states what is its own as class attributes:

| Attribute | Default | What it sets |
|:---|:---|:---|
| `UI_TITLE` | `UI_NAME` in capitals | The header's title |
| `UI_DESCRIPTION` | none | What the panel does, for a list of panels (the UI Browser) |
| `UI_WIDTH` | 320 | The narrowest the window gets; its height comes from its rows |
| `RUN_LABEL`, `RUN_TOOLTIP` | "Run" | The Run button |
| `TEMPLATE_TOOLTIP`, `LOG_TOOLTIP` | generic | The template picker's and the log's tooltips |
| `LOG_MIN_HEIGHT` | 100 | The least height of the open log |

`ParamPanelSlots.__init__` resolves the window via `self.sb.loaded_ui.<UI_NAME>` and injects rows into five widgets of it. A panel that needs a layout of its own ships `<UI_NAME>.ui`, which wins, with the same five names (this base's convention, not a uitk-wide rule):

- `grp_process` — the group box whose layout receives the injected Output Dir row, "Parameters" group, and preset controls.
- `cmb000` — the template combo (populated by the `cmb000_init` Switchboard hook).
- `b000` — the send button; injected widgets are inserted above it, and the subclass implements the `b000` slot.
- `txt000` — the log text browser (`anchorClicked` powers the `action://` links), in a [LogPane](widgets.md#logpane).
- `header` — a uitk `Header`; the default `header_init` builds its Utilities menu.

### Subclass contract

A subclass **must** set or implement:

- `UI_NAME` — the loaded-ui attribute name (e.g. `"marmoset_bridge"`). Empty raises `ValueError` at init.
- `PRESETS_ROOT` — per-bridge preset storage root (required unless `make_preset_store` returns a store; then presets are semantic and `PRESETS_ROOT` is unused).
- `params_module` (class attr or property) — the bridge's registry: a `ParamRegistry` subclass (or any namespace exposing `PARAMS` and `referenced_keys`, optionally `SUPERSESSIONS`; see [Value formatters](#value-formatters-and-the-params-module)).
- `template_dir` (class attr or property) — the per-bridge template directory.
- `make_bridge()` — factory returning the transport instance; called once, lazily, via the `bridge` property. The instance must expose `.logger` and `.send(...)`, optionally `.STARTUP_INFO`. In practice this is a `pythontk.ScriptLaunchBridge` subclass (from `pythontk.core_utils.handoff.script_launch`), whose `send()` runs the shared resolve → preflight → produce → deliver skeleton and inherits `.logger` from `LoggingMixin`. It may return `None` when the engine lives in an optional package the user hasn't installed — the panel still opens (so its own controls can offer the install); the `bridge` property then raises `RuntimeError`, and `peek_bridge()` / `panel_log()` are the never-raising accessors.
- `list_template_modes()` — `[(stem, mode), ...]` pairs for the combo.
- `b000()` — the Run action: gather the inputs and hand them to the engine.

Optional overrides:

- `select_initial_template_index(pairs)` — bias the starting combo entry (default: index 0).
- `default_output_dir()` — the job's fallback for a blank Output Dir (default `""`, which tentacle's `HostBridge` keeps; a bridge with a natural output root overrides it).
- `REQUIRE_OUTPUT_DIR` — set `False` for bridges with no user-visible output; the row is never built and `require_output_dir()` returns `""`.
- `TEMP_OUTPUT_FALLBACK` — set `True` for file-staging bridges whose output is transient export artifacts; `require_output_dir()` then falls back to a per-tag temp dir (`ensure_bridge_temp_dir`: a detached `ptk.TempArtifacts` store that outlives the host -- a launched app's project may still read it -- and is swept 7 days after its last write) instead of erroring, so an unsaved scene can still hand off.
- `resolve_scope_objects(scope)` — turn a `SCOPE` value into host objects; implemented once on a host-flavored base (tentacle's `HostBridge` asks the host library's `BridgeHost.resolve_scope`), which hands its scene reads (selection, whole scene, visible) to `pythontk.HandoffScope.resolve` — the words and their fallbacks (unknown → selected; a widening read that cannot answer → the selection) are pythontk's (default: empty list = no scope support). Slot code consumes it via `scoped_objects(params)`, which logs a scope-aware message when the set is empty.
- `TRANSIENT_OUTPUT_MODES` — modes whose Output Dir holds only intermediates the run consumes (a bake whose maps go to the project's texture folder): a blank field gets a scratch folder the bridge removes after the run; a folder the user typed is kept.
- `live_param_tooltips()` — `{key: provider}` for rows whose tooltip follows live state (a set the user defines from a selection); each provider returns the whole tooltip, fold the static text back in with `format_param_tooltip(spec)`, and runs on every hover.
- `add_script_rows()` — the rows a user's own script declares in its header (`# Row: __KEY__ int 4 "Label"`, `pythontk.ScriptTemplate.declared_rows`) join the panel as built-in rows do, under `SCRIPT_ROWS_SECTION` unless the line names a section; a key the registry has stays the built-in row. Returns the keys added.
- `rpc_plugin()` — the app plugin the bridge class declares (its `RPC_PLUGIN`, a `pythontk.RpcPluginSpec`): the header menu offers to install it in the app, or uninstall it.
- `TEMPLATE_EXTENSION` — `.py` (default) or `.lua` etc.; locates the placeholder source for row visibility and dispatches the description extractor.
- `make_preset_store()` — return a `pythontk.PresetStore` to switch presets to semantic mode (see [Panel services](#panel-services)).
- `_relevant_param_keys()` — which parameter rows are visible for the current selection (default: the `__KEY__` tokens referenced by the active template file). Run-mode panels override this to gate on a mode instead of a template file. A panel may re-run `_refresh_param_visibility()` off a live edit: a set already on screen is not re-applied, so the window is not re-fitted per keystroke.
- `add_param_rows()` — for a registry that grows after the panel is built (a host hands the built panel an engine whose rows `params_module` then declares, as the Unity Scripts app's Current Scene source does): builds a row for each key that has none, where the registry puts it, joined to the visibility, the folds, the presets and Reset like the rest; returns the keys added.
- `TEMPLATE_MENU` — set `False` when `cmb000` picks a mode rather than a template file: no Refresh / Open Folder rows, and with one entry or none the combo hides (it returns when a repopulate brings a second).
- `FOLDABLE_SECTIONS` — `True` (default): each section's titled divider is a disclosure that folds its rows, the folded set kept per panel (`StateManager.save_custom`) and the window re-fitted; a row the panel hides stays hidden when its section opens. `False` keeps plain captions.
- `LABEL_MIN_WIDTH` — the label column's floor (90). The built panel widens it to its widest row label and keeps that as the instance's value, so every row -- the Output Dir row and a subclass's own rows built from it afterwards included -- starts its value at one x.
- `_configure_output_dir_options(edit)` — the option-box buttons on the Output Dir field (default: persisted recent-values history + directory browse).
- `OUTPUT_DIR_LABEL` / `OUTPUT_DIR_PLACEHOLDER` / `OUTPUT_DIR_TOOLTIP` — the Output Dir row's words, in the job's terms. The defaults (`"Output Dir:"`, `"(blank: the panel's default)"`, a tooltip naming no artifact) suit any panel; tentacle's `HostBridge` names a hand-off's export artifacts, the photogrammetry apps an output root, the Unity Scripts app its project.
- `template_description(path)` / `format_param_tooltip(spec)` — per-bridge rendering hooks; defaults delegate to [`tooltip.py`](../../uitk/bridge/tooltip.py).
- `HEADER_MENU_TITLE` / `HEADER_MENU_ITEMS` / `HELP_SPEC` (or the `header_menu_items()` / `help_spec()` hooks) — header-menu data (see [Panel services](#panel-services)).
- `DOCS_URL` / `DOCS_LABEL` (or the `docs_url()` hook) — the panel's documentation link, logged once at open as a clickable anchor in the log pane (see [Panel services](#panel-services)); empty (the default) logs nothing.

### End to end

Init order in `__init__(switchboard)`: Output Dir row (if `REQUIRE_OUTPUT_DIR`) → parameter widgets → `action`-button wiring → preset controls → enablement-refresh wiring → log redirect + `anchorClicked` wiring → `STARTUP_INFO` → docs link (`DOCS_URL`). `cmb000_init` then populates the template combo (and builds its context menu) and fires the first `_on_template_changed`, which shows only the rows the template references, re-applies row enablement, re-points the preset dir (widget-state mode only), and logs the template's description.

A concrete walk-through, from tentacle's DCC Bridge (`slots/tools/dcc_bridge.py`, the hand-off to the other DCC: the Blender Bridge in Maya, the Maya Bridge in Blender): `DccBridgeSlots` subclasses tentacle's `HostBridge` (a thin `ParamPanelSlots` subclass that reaches the host toolkit for the engine, the `SCOPE` resolution and the presets folder), sets `UI_NAME` / `LOG_TAG` / `REQUIRE_OUTPUT_DIR = False`, computes its help (`help_spec()`, naming the target app), names its engine (the host's bridge to the other app, `ForeignSceneBridge` at the toolkit's root: in Maya `mayatk.BlenderBridge`, whose `params_registry()` and `TEMPLATE_DIR` the base serves as `params_module` and `template_dir`), and implements `b000` — which collects the parameter values, resolves the export set from the shared `SCOPE` parameter via `scoped_objects()`, reads the active `(template, mode)` pair via `_selected_template_mode()`, asks how a rig travels when rig logic moves what is sent (`_with_rig_mode()`: the parameters with `RIG_MODE`, or `None` when the user cancels), and calls:

```python
# tentacle/slots/tools/dcc_bridge.py — b000 (abridged)
params = self.collect_param_values()
selection = self.scoped_objects(params)   # SCOPE → Maya objects; logs when empty
template, mode = self._selected_template_mode()
params = self._with_rig_mode(selection, params)   # asks only where rig logic is found
if params is None:
    return                                # Cancel sends nothing
with self.sb.progress(text=f"Working: Send to {self.target_app} ({template})"):
    self.bridge.send(
        objects=selection, template=template, mode=mode, params=params
    )
```

`collect_param_values()` snapshots every parameter widget (visible or not) through the kind registry — except `action` rows, which carry no value; the transport renders the chosen template with those values substituted and launches a fresh Blender on the result.

## Parameter specs and kind handlers

[`spec.py`](../../uitk/bridge/spec.py) is the single registry powering both the DCC bridges and `AttributeWindow`; the `AttributeSpec` dataclass itself sits apart in the Qt-free [`attribute_spec.py`](../../uitk/bridge/attribute_spec.py).

### `AttributeSpec`

A frozen dataclass describing one editable parameter: `key` (required, non-empty — becomes the widget's `objectName`), `label` (display falls back to `key` via `display_label`), `kind`, `default`, `minimum` / `maximum` / `step`, `decimals` (float precision), `choices` (values or `(label, value)` pairs), `tooltip`, `section` — an optional category label; `ParamPanelSlots` inserts a titled `Separator` before the first spec of each new section (sections are expected contiguous in iteration order) — and `inline`.

`inline=True` renders the spec to the **right of the preceding one** instead of on a row of its own: a compact cell (label with no minimum width, no stretch) appended to the previous row, for a modifier of the value beside it — an "Auto" toggle next to the number it overrides. It stays a separately addressable row, so `set_param_enabled` and the visibility pass work per key (and `set_param_enabled` deliberately skips another parameter's inline cell — graying a value must never gray the toggle that grays it). It rides the host row's visibility, so an inline spec must be referenced by the same templates as the spec it follows. Ignored on the first spec of a registry and on the first spec of a section, both of which keep their own row.

`kind` is one of the registered kinds, or `"auto"` (the default) to derive it from `type(default)` via `infer_kind`: `bool` → `"bool"` (checked before `int`, since `bool` subclasses it), `int`, `float`, `str` — and anything else, including lists, deliberately falls through to `"str"`; set `kind="file_list"` explicitly when you want a file picker. The bridges always set `kind` explicitly; `AttributeWindow` builds specs with `AttributeSpec.from_value(key, value)` and lets inference decide.

### `KindHandler` and the registry

A `KindHandler` bundles four callables per kind: `build(spec, parent)`, `read(widget)`, `write(widget, value)`, and either `signal` (the name of a Qt signal on the built widget) or `connect` (a custom `(widget, callback)` wirer for composite widgets whose change signal lives on an inner child). One of the two is required — the constructor raises `ValueError` otherwise — and `connect` wins when both are set. Two optional callables follow: `set_choices(widget, choices)` backs `KindFactory.set_choices` for the choice-driven kinds, and `literal(value)` names the scalar a template substitutes for a composite value (`affix`'s text).

`KindFactory`'s staticmethods are the whole consumer API:

- `KindFactory.register_kind(name, handler)` — register a new kind or override an existing one.
- `KindFactory.get_handler(kind)` — look up a handler (`KeyError` listing known kinds if unregistered).
- `KindFactory.make_widget(spec, parent)` — resolve `"auto"`, build the widget, set its `objectName` to `spec.key`, apply the plain tooltip, and stamp the resolved kind on the widget.
- `KindFactory.read_value(widget)` / `.set_value(widget, value)` / `.connect_changed(widget, callback)` — operate on any widget produced by `make_widget`, using the stamped kind to find the handler (`ValueError` on an unstamped widget).
- `KindFactory.kind_of(widget)` — the non-raising probe: the stamped kind, or `None` if this factory didn't build the widget. For consumers handling a *mixed* set (`PresetManager` snapshots kind-built rows alongside plain `.ui` widgets). The stamp is a Qt **dynamic property**, not a Python attribute, so a hand-written `getattr(widget, "_attr_kind", None)` silently answers `None` for everything — always go through `kind_of`.

Registering a custom kind is one call — exactly how the built-ins register themselves at the bottom of `spec.py`, e.g. `KindFactory.register_kind("path", KindHandler(_build_path, _read_path, _write_path, connect=_connect_path))`. New bridges inherit every registered kind automatically; `_build_param_widgets` builds each row through `make_widget`, so a custom kind needs no slot-side changes.

### Built-in kinds

| Kind | Widget | Value | Change wiring |
|:---|:---|:---|:---|
| `bool` | uitk `CheckBox` with a flipping "On"/"Off" text label | `bool` | `stateChanged` |
| `int` | uitk `SpinBox` (`decimals=0` → `value()` returns `int`), no step buttons | `int` | `valueChanged` |
| `float` | uitk `DoubleSpinBox`, `spec.decimals` (4 when it states none) | `float` | `valueChanged` |
| `str` | `QLineEdit` | `str` | `textChanged` |
| `choice` | `QComboBox` from `spec.choices` | the entry's *value* (`currentData` when present, else text) | `currentIndexChanged` |
| `check_list` | checkable `QListWidget` from `spec.choices` (right-click → Check All / Uncheck All) | `list` of the checked entries' *values* | `checkedChanged` |
| `path` | composite: uitk `LineEdit` with option-box clear and directory-browse buttons | `str` | custom `connect` on the inner edit's `textChanged` |
| `file` | the `path` row browsing for one file, filtered by the glob patterns in `spec.choices` | `str` | custom `connect` on the inner edit's `textChanged` |
| `files` | the `file` row browsing for several, joined by `; ` | `list[str]` | custom `connect` on the inner edit's `textChanged` |
| `file_list` | composite: `QListWidget` + Add… / Remove buttons | `list[str]` | custom `connect` on the model's `rowsInserted` / `rowsRemoved` |
| `action` | composite: one `QPushButton` per `choices` entry (`(label, action_id[, tooltip])`; the first takes the row's stretch) | none — `read` returns `None`, excluded from `collect_param_values` | deliberate no-op (clicks never dirty presets) |
| `affix` | composite: `QLineEdit` wearing the option box's affix picker (prefix, suffix or auto) | `{"text", "mode"}`; a template substitutes the text | custom `connect` on the text and the mode |

An `action` row's "value" is a set of commands, not data: `ParamPanelSlots._wire_action_params` connects each `action_id` to the same-named method on the slot class, so a registry declares panel actions as data with zero per-panel wiring; an id with no matching method is disabled with an explanatory tooltip.

Unset `minimum` / `maximum` default to the full 32-bit int range (`int`) or ±1e100 (`float`). `choice` writing matches by `itemData` first, then by text. The path-like and `file_list` containers expose their inner widget as `_line_edit` / `_list_widget`; `ParamPanelSlots.TALL_KINDS` lists the composite kinds (`path`, `file`, `files`, `file_list`, `check_list`) that escape the 19 px height clamp applied to single-line input widgets.

The choice-driven kinds (`choice`, `check_list`) take `choices` as bare values, `(label, value)` pairs, or `(label, value, tooltip)` triples. When the real entry set is only knowable in the live session (installed app versions, deployable scripts, scene contents), declare the spec with empty `choices` and fill it at runtime: `KindFactory.set_choices(widget, choices)`, or slot-side `ParamPanelSlots._set_param_choices(key, choices)` from the panel's `__init__`. Values still selected/checked survive the refill when they reappear. A kind with no entry set (`str`, `int`, …) raises `TypeError` rather than silently no-op'ing.

## Value formatters and the PARAMS module

### Formatters

Each formatter is a `Formatters` staticmethod in [`formatters.py`](../../uitk/bridge/formatters.py) with the signature `formatter(spec, value) -> str`, rendering a value as a literal in one target language. Decoupling formatters from the spec lets one `AttributeSpec` serve any number of target languages — the bridge author picks a formatter at render time. All four share one float renderer that formats to `spec.decimals` and strips trailing zeros (plain `repr` when `decimals` is unset).

| Formatter | Booleans | Strings | Used by |
|:---|:---|:---|:---|
| `Formatters.python_literal` | `True` / `False` | `repr()` | Marmoset Toolbag `.py` templates, and any `.py` substitution target |
| `Formatters.lua_literal` | `true` / `false` | passed through bare (Rizom templates quote in the body) | RizomUV `.lua` preset scripts |
| `Formatters.js_literal` | `true` / `false` | double-quoted, `\` and `"` escaped | Substance Painter RPC payloads |
| `Formatters.cli_raw` | `true` / `false` | raw token, no quoting; lists join with `os.pathsep` | Substance Painter `--mesh ...` argv flags |

### The per-bridge `parameters` module

[`parameters.py`](../../uitk/bridge/parameters.py) defines the `Parameters` staticmethods that operate over a per-bridge `PARAMS` dict (`{key: AttributeSpec}`, display order = iteration order):

- `Parameters.referenced_keys(script_text, params)` — the registry keys whose `__KEY__` token appears in the text (placeholder pattern: `__` + upper-case letter + upper-case letters/digits/underscores + `__`). Unregistered tokens are silently ignored — substitution leaves them intact for the target app to complain about. This drives per-template row visibility.
- `Parameters.defaults(params)` — `{key: default}` for every spec.
- `Parameters.render_context(values, params, formatter=Formatters.python_literal)` — formats registered keys through the formatter; unknown keys (bridge-injected tokens like `FBX_PATH`) fall through to `str(value)`. The result feeds `pythontk.StrUtils.replace_delimited` (via `pythontk.ScriptTemplate.render_template` in the `ScriptLaunchBridge` transports).

It also owns the specs uitk holds **on behalf of** several bridges, so they cannot drift apart on the same knob: `Parameters.scope_spec()` (the words of `pythontk.HandoffScope`: selected / all / visible), `carrier_spec()` and `rig_mode_spec()` (pythontk's handoff vocabularies). Each call returns a fresh object. Only `SCOPE`'s scene *reads* are DCC-specific — each package's bridge-slots base implements `resolve_scope_objects(scope)` once over `HandoffScope.resolve`, consumed slot-side via `scoped_objects(params)`.

Each bridge binds these to its own `PARAMS` once, by subclassing `ParamRegistry`: the subclass inherits `referenced_keys(text)` / `defaults()` / `render_context(values, formatter=None)` / `affix_parts(value)` as classmethods over `PARAMS`, renders through its `FORMATTER` (default `Formatters.python_literal`), and carries `SUPERSESSIONS` (default `None`). It is both the slot's `params_module` and the namespace a headless engine calls (`Parameters.defaults()`). Condensed from the Unity Scripts app's registry (`extapps.unity_scripts.parameters`):

```python
from uitk.bridge import AttributeSpec, ParamRegistry

PARAMS = {
    "ASSETS_SUBDIR": AttributeSpec(
        key="ASSETS_SUBDIR", label="Assets Subfolder", kind="str", default="Imported",
    ),
    # ... one entry per __KEY__ token the templates may reference
}

class Parameters(ParamRegistry):
    PARAMS = PARAMS
    # FORMATTER = Formatters.lua_literal   # a .lua target (rizom)
    # SUPERSESSIONS = SUPERSESSIONS        # rows a toggle takes over (marmoset)
```

A registry whose rule differs overrides the method and reaches the default through `super()`: rizom expands its include tokens before `referenced_keys` and folds derived gutter tokens into `render_context`; the photogrammetry panels answer `referenced_keys(mode)` from a run mode instead of a template.

## Templates: discovery, modes, description

`list_template_modes()` is a subclass hook returning `[(stem, mode), ...]`; the combo shows each pair as `"<template> (<mode>)"`, with the parens elided when `mode` is `""` (single-mode bridges like rizom). `select_initial_template_index` picks the starting entry. Template management lives on the combo itself: its context menu (built in `cmb000_init`) carries **Refresh Templates** / **Open Templates Folder**, backed by `refresh_templates()` / `open_templates_folder()`.

**Built-in and your own scripts.** `template_dirs` is the ordered folders a template name resolves in, first match winning; the default is `(template_dir,)`. A panel whose engine keeps a user tier returns the engine's own `template_dirs()`: the person's folder (`ptk.ScriptTemplate.user_dir(app)`, under `UserConfig`) first, then the shipped one (`ScriptTemplate.search_dirs`), so the panel reads the very file the engine runs. With more than one folder, `user_scripts_dir` is the first; the combo shows a script found there in italics, its file in the tooltip (a Refresh keeps the selected script selected), the menu's folder entry becomes **Open My Scripts Folder** (created on first use), and **Copy to My Scripts** (`copy_to_my_scripts()`) copies the selected script there to edit, never over an existing copy. A user script named like a built-in runs in its place. `template_path(template)` and `template_tier(template)` (`"user"` / `"builtin"`) say which file that is.

The typical implementation delegates to the transport: `pythontk.ScriptLaunchBridge.list_template_modes()` lists `*.ext` files in the spec's one template dir (skipping `_`-prefixed stems) and reads each script's `# Mode:` header line (`pythontk.ScriptTemplate.declared`; a script that states the older `BRIDGE_MODES = (...)` tuple reads the same) as text — without importing, since pre-substitution templates carry raw `__KEY__` tokens — falling back to `("send_to",)` when absent. An engine with a user tier makes the same call, `ScriptTemplate.list_template_modes(template_dirs, ...)`, over all its folders, a stem listed once.

On every combo change, `ParamPanelSlots`:

1. **Refreshes row visibility** — the default `_relevant_param_keys()` reads the file `template_path(template)` resolves to and shows only rows whose keys `params_module.referenced_keys` finds in it. Section separators hide when their whole section is hidden; the Parameters group hides when nothing is relevant.
2. **Re-points the preset dir** (widget-state preset mode only) to `PRESETS_ROOT / <template stem>`.
3. **Logs the template's description** — `template_description(path)` — the slot hook, delegating to `Tooltip.template_description` (from [`tooltip.py`](../../uitk/bridge/tooltip.py)) dispatches on extension: `.py` returns the module docstring via `ast.get_docstring` (parsing works pre-substitution because `__KEY__` tokens are valid Python names); `.lua` returns the contiguous leading `--` comment block, and `.cs` the leading `//` block (Unity Scripts' C# scripts); anything else returns `None` (nothing logged).

## Panel services

What every subclass gets for free from [`slots.py`](../../uitk/bridge/slots.py):

**Output Dir row** (`REQUIRE_OUTPUT_DIR`, default `True`) — a line edit inserted above the parameters, carrying uitk option-box buttons: a persisted recent-values history plus a directory-browse button by default (`_configure_output_dir_options` hook to swap them). `require_output_dir()` resolves in order: the typed value → `default_output_dir()` → (when `TEMP_OUTPUT_FALLBACK` is set) an age-swept temp dir from `ensure_bridge_temp_dir` — each fallback written back into the field and announced in the log with a clickable link — → log an error, focus the field, return `None` so the caller aborts. With `REQUIRE_OUTPUT_DIR = False` the row is never built and both `resolved_output_dir()` and `require_output_dir()` return `""`, so callers need no guard.

**Presets** — a preset combo plus a "Reset to Defaults" button, driven by `PresetManager` ([`preset_manager.py`](../../uitk/managers/preset_manager.py)), in one of two modes chosen by `make_preset_store()`:

- *Widget-state mode* (default, `make_preset_store()` → `None`): raw widget snapshots keyed by `objectName`, stored per-template under `PRESETS_ROOT`. Used by the DCC bridges.
- *Semantic mode* (return a `pythontk.PresetStore`): presets are `{param_key: value}` run-templates keyed by spec name, shared with a headless CLI through the same store (built-in + user tiers), template-agnostic. Captured via `collect_param_values`; applied with overlay semantics — unknown keys ignored, absent keys keep current widget values.

Every parameter widget's change signal (via `KindFactory.connect_changed`) re-evaluates the combo's "modified" marker. The Reset button speaks uitk's shared reset grammar through [`ResetGesture`](../../uitk/managers/reset_gesture.py) over `_BridgeDefaults`: Click writes each widget's spec `default` (or the value saved over it) and abandons the active preset, Shift+Click saves the current values as the panel's defaults, Ctrl+Shift+Click forgets them. A live switch (`preset=False`) is outside all three.

**A row of the panel's own** — `label_row(text)` builds a row as the parameter rows are built, its label in their column, for a field the registry does not hold (a Model File, a Project Name). The panel fills it (`add_line`, `add_button`, `add`) and inserts its `widget`.

**A job in an open application** — for a panel whose Run queues a script in an application that stays open. The panel names the application (`JOB_APP = "Painter"`), starts `b000` with `if self._job_in_flight(): return None`, passes the engine `background=self._in_background` and an `on_queued` calling `self._queued(result, label)`, and returns `self._queued(result, label)`. The job is then followed off the UI thread, the footer saying it runs and how it ended; the engine supplies `follow(result)`, `conclude(task, job=)` and `cancel(result)`. `cancel_script` is the header menu's handler, `_on_job_ended()` the hook that runs after. An engine that answers another way calls `_follow_job(job, label, wait, conclude)` with a wait and an end of its own (extapps' Unity Scripts).

**Log panel** — the bridge's logger is piped into `txt000` through the registered `TextEditLogHandler` widget (no-op when unavailable). `action://open?path=...` links in log output open the path in the OS file manager cross-platform — handled inside uitk so panels work as standalone apps. Node-based actions (select / reveal in the Outliner) go through dependency inversion: DCC packages register a handler via `ParamPanelSlots.register_log_link_handler` (mayatk and blendertk each register their `UiUtils.dispatch_log_link` from their `UiHandler.__init__`), so uitk never imports a DCC package; handlers are tried in registration order, and with none registered (standalone app) non-`open` links no-op. `STARTUP_INFO` on the bridge class, if declared, is logged once at panel load; so is the slot's `DOCS_URL` (as `"<DOCS_LABEL>: <url>"`), via `panel_log` so it still shows when the optional engine is missing. Plain `http(s)` anchors (that docs link, or any URL a bridge logs) open in the default browser through `TextEditLogHandler.route_links`, leaving `action://` to the dispatch above.

**Header menu** — the default `header_init` builds a titled separator (`HEADER_MENU_TITLE`, default "Utilities"), one button per `HEADER_MENU_ITEMS` entry — `(label, objectName, tooltip, handler_method_name)` tuples, each handler resolved on the slot via `getattr` — and the rich-text help from `HELP_SPEC` (a keyword dict for the tooltip-mixin `fmt()`: `title` / `body` / `bullets` / `steps` / `rows` / `sections` / `notes`). The stock item set is Clear Log (backed by `clear_log`) — template actions live on the template combo's context menu, not the header. `open_templates_folder` / `refresh_templates` and the shared `reveal_folder` helper are provided for subclass menus to name. Subclasses customize by setting data (or the `header_menu_items()` / `help_spec()` hooks), not code; overriding `header_init` wholesale remains possible.

**Row enablement (supersessions)** — visibility answers "does this template use the knob?"; enablement answers "is it in effect right now?", and grays rather than hides so the user still sees the value that *would* apply and why it doesn't (`set_param_enabled(key, enabled, reason)` — the reason goes on the ROW, because Qt sends no tooltip event to a disabled widget). Two sources feed it. Declarative: `(trigger, governed, reason)` triples read from `params_module.SUPERSESSIONS` when the registry declares them, else the panel's `PARAM_SUPERSESSIONS` — "while this toggle is on, those rows are inactive", applied by the default `_refresh_param_enablement`. Declaring them **on the registry** is what lets two panels sharing one `parameters.py` (a bridge's Maya and Blender halves) gray the same rows without either restating the rule. Imperative: a subclass overrides `_refresh_param_enablement` for anything keyed off live session state — calling `super()` first, or the declared triples stop being applied — and must not touch `self.bridge` there (it runs during construction, where an optional engine may be absent). It re-runs on every template change, on every panel show (session state changes while a panel is closed), and on every edit of a supersession trigger.

**Parameter tooltips** — each row's label and widget get `format_param_tooltip(spec)`: rich-text HTML with the spec's title and body plus Type / Range / Step / Default rows and, for the choice-driven kinds (`choice` / `check_list`), a bullet list of options (`\n` in registry tooltips becomes `<br>` so hand-wrapped text keeps its line breaks).

**Optional packages** — an engine in a package the user may not have installed still gets its panel: `make_bridge()` returns `None` (the `bridge` property then raises), `optional_package_available(spec)` asks without a dialog, and `ensure_optional_package(spec, feature=...)`, for an explicit user action only, offers to install it into the host's own interpreter (`optional_packages` is the panel's `OptionalPackageManager`).

## Writing a new parameter panel

1. **Transport** — subclass `pythontk.ScriptLaunchBridge` (declare a `ScriptLaunchSpec`: app discovery, template dir, launch argv), or any class exposing `.logger` and `.send(...)`.
2. **Parameters module** — a `PARAMS` dict of `AttributeSpec`s and `class Parameters(ParamRegistry): PARAMS = PARAMS` (snippet above), setting `FORMATTER` when the template language is not Python.
3. **Templates directory** — one script per template, `__KEY__` tokens for every exposed knob, header lines that say what it is (`# Mode:`, `# Output:`, `# Extension:`, `# Timeout:`, and `# Tool:` where it needs a tool of the transport's `TOOLS` table: `pythontk.ScriptDeclaration`), and a leading docstring / `--` comment block as its description.
4. **Slots class** — subclass `ParamPanelSlots` (or a host-flavored base like tentacle's `HostBridge`), fill in the contract, and word [its window](#the-panels-window):

```python
# Modeled on tentacle's slots/tools/dcc_bridge.py
class MyBridgeSlots(ParamPanelSlots):
    UI_NAME = "my_bridge"
    PRESETS_ROOT = Path("mytool/my_bridge")
    LOG_TAG = "my_bridge"
    RUN_LABEL = "Send to MyApp"

    @property
    def params_module(self):
        return parameters.Parameters   # the registry from step 2

    @property
    def template_dir(self) -> Path:
        return TEMPLATE_DIR        # the directory from step 3

    def make_bridge(self):
        return MyBridge()          # the transport from step 1

    def list_template_modes(self):
        return list_template_modes()

    def b000(self):
        template, mode = self._selected_template_mode()
        self.bridge.send(template=template, mode=mode,
                         params=self.collect_param_values())
```

5. **Custom widget kinds** (only if needed) — `KindFactory.register_kind("my_kind", KindHandler(...))` once at import time; every spec with `kind="my_kind"` then renders through it, in this bridge and every other registry consumer.

## Links

- [Widgets](widgets.md) and the [option box](option_box.md): what the parameter forms are built from
- [Slots](slots.md): the naming conventions (`cmb000_init`, `b000`) the panel hooks rely on
- [Architecture](../design/architecture.md): where slot classes and handlers fit overall
