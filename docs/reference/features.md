# uitk features

Every feature uitk has: first by category, as the front page lists them, then each part in full.

**Nav**: [← README](../README.md) · [User guide](../USER_GUIDE.md) · [Slots](../SLOTS.md) · [Widgets](../WIDGETS.md) · [Marking menu](../MARKING_MENU.md) · [Bridge](../BRIDGE.md) · [Architecture](../ARCHITECTURE.md)

A feature's name links to the section that explains it, where one does. Signatures are read live: `api_describe`, or `help()`.

## Free, or one line away

### One switchboard

Panels, slots, widgets and icons found by name, and what the Switchboard does with them.

| Feature | What it does |
|:---|:---|
| [Wiring by name](../USER_GUIDE.md#3-the-naming-convention) | `editor.ui` finds `EditorSlots`; a widget named `btn_save` calls `def btn_save` on its type's default signal (26 widget types mapped) |
| [Init hooks](../SLOTS.md#2-method-resolution) | `btn_save_init(widget)` runs once, when the widget registers |
| [Argument injection](../SLOTS.md#4-parameter-injection) | A slot asks for `widget`, the signal's arguments, both or neither, by its signature |
| [Panels built in code](../USER_GUIDE.md#or-build-the-ui-in-code) | `sb.register_ui(name, builder)` wires a code-built panel the same way; a `.ui` file of that name wins |
| Errors that don't kill a panel | A failing `*_init` logs its traceback and the panel still opens |
| [Lifecycle signals](../ARCHITECTURE.md#responsibilities) | `on_show`, `on_first_show`, `on_hide`, `on_close`, focus, activation, child registered or changed, pin changed |
| [Slot history](../SLOTS.md#8-slot-history) | The last 200 slot calls; `sb.repeat_last()` replays one with its arguments |
| [Refresh on show](../SLOTS.md#widgetrefresh_on_show-bool) | `widget.refresh_on_show = True` reruns its `*_init` at every show |
| [Dialogs](../USER_GUIDE.md#9-dialogs-and-helpers) | `message_box`, `confirm`, `input_dialog` with a validator, `list_input_dialog`, `form_dialog` (returns a dict), `form_panel` (modeless, Run and Apply, a log), `data_view_dialog` (colored JSON), `preview_dialog`, `modal_menu`, file, folder and save dialogs |
| [Groups from names](../USER_GUIDE.md#9-dialogs-and-helpers) | `"chk000-2"`, `"b000,1"`: button groups, `toggle_multi`, `connect_multi`; `link_spinboxes` with lock toggles; `add_reset_buttons` |
| [Slot hotkeys](../WIDGETS.md#shortcut--command-registry) | `@Shortcut("Ctrl+S")`; `register_command` for commands with no widget; app-wide keys bound at cold start |
| Unwired map | `UITK_MARK_MISSING_SLOTS` grays every widget with no slot yet |

### Saved state

What comes back next session, what a user saves, and how to keep a value out of it.

| Feature | What it does |
|:---|:---|
| [Values remembered](../USER_GUIDE.md#5-state-persistence) | Every registered widget saves on change and restores on show; window size and position too (debounced 500 ms) |
| [Kept apart per host](../ARCHITECTURE.md#responsibilities) | A Maya and a Blender session's same-named panel never share saved values or shortcut overrides |
| [Shared values](../ARCHITECTURE.md#cross-ui-state-sync) | A widget of the same name in a parent or child panel (`menu#file.ui`) shares its value |
| [Presets](../WIDGETS.md#built-in-apply--defaults--presets-bars) | `widget.menu.add_presets = True`: a selector with save, rename, delete and open folder; built-ins read-only and shadowed by a user preset of the same name; `*` while values differ; a load sets only the keys it holds |
| [Restore by text](../USER_GUIDE.md#5-state-persistence) | `combo.restore_by = "text"` for lists rebuilt each session; a saved index migrates once |
| [Opt-outs](../SLOTS.md#widgetrestore_state-bool) | `widget.restore_state`, `ui.restore_widget_states`, `ui.restore_window_size`, `block_signals_on_restore` |
| [Fields bound to a document](../WIDGETS.md#modelbinding) | `ModelBinding(read, write)`: fields that are a scene's values, never a second copy in saved settings |
| [Preset root](../WIDGETS.md#preset-editor) | `UITK_PRESETS_ROOT` moves every preset at once, a network share included |
| Renamed panels | `PanelRenames.carry`, `carry_presets`: users keep their values and presets |
| [Restore Defaults](../WIDGETS.md#built-in-apply--defaults--presets-bars) | Click resets, Shift+Click saves the current values as defaults, Ctrl+Shift+Click forgets them, on every defaults control |
| [Named pins](../WIDGETS.md#option-box-system) | A recent-values pin shows a name ("Strip _bar, versioned") and restores the real value |

### Long work that stays responsive

Cancel, progress, debounce and work off the UI thread.

| Feature | What it does |
|:---|:---|
| [Busy cursor](../WIDGETS.md#cursors) | Around every slot, removed exactly, and lifted over a native file dialog |
| [Debounce](../SLOTS.md#widgetdebounce-int) | `widget.debounce = 400` collapses a slider drag into one call, and waits while a spin box is still being set |
| [Esc to cancel](../SLOTS.md#cancelabletimeoutn-recommended-and-widgetslot_timeout) | `@Cancelable(timeout)`: Esc stops at the next checkpoint, with a spinner and a warning after N seconds; `rollback=True` undoes where the host can; it says so when the work finished with no checkpoint |
| [Progress anywhere](../WIDGETS.md#footer) | `with sb.progress(total, text) as update:` reports to the panel's footer, holds Esc to cancel, and does nothing where there is no footer |
| [Window helpers](../WIDGETS.md#window-height-follows-content) | `WindowHeight.fit_host_later`, `WindowAutoHide` (hides once the cursor visits and leaves), `BackgroundTask` (result back on the UI thread) |

### Live preview

An operation rerun on each option change, committed as one undo step.

| Feature | What it does |
|:---|:---|
| Live preview | `PreviewController`: a check box runs a throwaway pass, each option change rolls it back and reruns, Commit keeps it as one undo step |

### Rules between widgets

Widgets that show, enable, fill or hide by a declared rule.

| Feature | What it does |
|:---|:---|
| [Rules between widgets](../USER_GUIDE.md#9-dialogs-and-helpers) | `enable_when`, `show_when`, `text_from`, `value_from`: a value, a set, a function or several triggers; any load order; a target that is its own source cannot loop; a rule that can never fire says so |
| Host-only widgets | A `requires` property set in Designer (`maya`, `blender`) hides a widget in every other host: one `.ui` for both |
| Gates | `sb.gate(widget, available, reason)` hides a widget, or disables it with the reason in its tooltip |
| Field modes | `FieldVisibility.define("create", keys)`: fields per mode, empty dividers and groups hidden, the window refit |

### A finished look

Themes, glass, shadows and placement every window gets.

| Feature | What it does |
|:---|:---|
| [The look, applied](../USER_GUIDE.md#8-theming) | Frameless translucent window, dark theme, bordered style; 120 icons recolored to the theme |
| Host style kept out | Each uitk window is pinned to one base style, never the application's: the same panel in Maya, Blender or alone, the host's own UI untouched |
| [Glass and shadow](../USER_GUIDE.md#8-theming) | Desktop blur behind windows (Windows, macOS, KDE); soft drop shadows under everything that floats (Windows; macOS draws its own) |
| [Placement](../ARCHITECTURE.md#built-in-handlers) | A window opens at the cursor with its title bar in reach, clamped to the screen |
| [Overflow arrows](../WIDGETS.md#overflow-arrows-on-scroll-views) | Combo popups, trees and tables show where content continues |

### Feedback that reads

Tooltips, toasts, status, logs and rich text.

| Feature | What it does |
|:---|:---|
| [Tooltips that read](../WIDGETS.md#tooltips) | Wrapped at 60 characters, shown 10 s plus 0.4 s a word, and shown over a panel not yet clicked |
| [One severity palette](../ARCHITECTURE.md#9-stylesheet--theming) | A field's valid, invalid, warning and info colors are the logs' and the footer's |
| [Quiet toasts](../WIDGETS.md#messagebox) | A message toast never takes focus; it stays 1 s plus a second per 20 characters, 1.5 to 4 s |
| [Footer status](../WIDGETS.md#footer) | Info, success, warning and error levels in the palette's colors; long rich text elides |
| [Rich text](../WIDGETS.md#rich-text--icons) | HTML in any text widget; `Error:` and `Warning:` prefixes colored, addresses made links |
| [Logs in a panel](../WIDGETS.md#texteditloghandler) | `TextEditLogHandler` routes Python `logging` into any text widget, thread-safe |
| [Log links](../BRIDGE.md#panel-services) | `register_log_link_handler` for `action://` links in a panel's log |

### Inputs that behave

Text fields, spin boxes and the options any input can wear.

| Feature | What it does |
|:---|:---|
| [Text fields keep their keys](../WIDGETS.md#lineedit) | Ctrl+A, C, X, V, Z, Y and word delete stay with the field being typed in, even where the host binds them |
| [Spin boxes that behave](../WIDGETS.md#spinboxes) | The wheel steps only over the value, else the panel scrolls; Ctrl steps 10 times, Ctrl+Shift 100, Alt a tenth, with a "Step" flash |
| [Option boxes on plain Qt](../WIDGETS.md#option_box--action-panel-beside-the-widget) | A stock `QLineEdit`, spin box, combo or button in a `.ui` gains `.option_box` with no promotion |
| [Lazy menus](../WIDGETS.md#menu--lazy-popup-menu) | `widget.menu` is built on first use, opened by right-click |
| [Option-box options](../WIDGETS.md#option-box-system) | Clear (only while there is text), browse (feeds recent values), recent values (10, with named pins), reset (with a held bypass), disable (sets the value aside), toggle (gates other widgets), filter (`,` terms, `!` excludes, `*` globs), affix (prefix or suffix, from a naming convention), choice, value readout, menus, actions |
| [Text validation](../WIDGETS.md#lineedit) | `set_validator("file" \| "dir" \| "path" \| "url" \| "file_or_url" \| "name")`, debounced 300 ms; URLs checked for reachability off-thread; `revert_on_commit`, `commit_refused` |

## Yours to change and build on

### The conventions

The defaults behind wiring by name, each one changeable.

| Feature | What it does |
|:---|:---|
| [Signals](../SLOTS.md#5-signals--overriding-the-default) | `@Signals("released")`, several signals or none; `@Signals.blockSignals` |
| [The conventions themselves](../USER_GUIDE.md#3-the-naming-convention) | `TAG_DELIMITER`, `SLOT_SUFFIX`, `INIT_SUFFIX`, `STATE_PREFIX` are class constants; `default_signals` is per Switchboard; an explicit slot class binds whatever its name |
| [Loaders](../ARCHITECTURE.md#the-loader-contract) | `loader="runtime"`, `"compiled"` or your own, its three methods checked at construction |

### Host behavior

Handlers, adapters and settings: what a host does differently.

| Feature | What it does |
|:---|:---|
| [Host behavior](../ARCHITECTURE.md#8-handler-ecosystem-in-detail) | `handlers={"ui": MyUiHandler}`: how windows show, style and persist; any handler a class with `DEFAULTS`, its settings saved under its name |
| [Host adapters](../MARKING_MENU.md#hosting-it-in-an-application-markingmenuhost) | `MarkingMenuHost`, `PreviewSession`, `CancelProvider`, shortcut collision checkers: a host overrides only what it answers differently |
| [Settings](../USER_GUIDE.md#10-persistent-configuration) | `sb.configurable.branch("x").key.get()`, `.set()`, `.changed` |

### Themes and icons

Themes, tokens and icons, changed in code or by the user.

| Feature | What it does |
|:---|:---|
| [Themes](../USER_GUIDE.md#8-theming) | Add a theme to `StyleSheet.themes` (42 tokens); override a token for every window (saved), one widget or one call; export and import overrides; `theme_changed` signal; style classes |
| [Icons](../ARCHITECTURE.md#9-stylesheet--theming) | `IconManager.register_icon_dir` adds a folder searched first; `IconMap` per application or per button |
| [Style Editor](../WIDGETS.md#editors-package) | Every token, live: colors as swatches, sizes with clamps, percents, switches; 18 basic or all 42; saved as named looks; a reset per row |
| [Icon Editor](../WIDGETS.md#icon-editor) | Which drawing an icon name shows, across the application or on one button; presets |

### Editors for your users

Windows where users change shortcuts, presets, bindings and layout without code.

| Feature | What it does |
|:---|:---|
| [Shortcut Editor](../WIDGETS.md#shortcut--command-registry) | Every slot hotkey and command in one table; keys captured in the cell; window or application scope; a clash offers to free the other binding, the host's included; import, export, presets |
| [Preset Editor](../WIDGETS.md#preset-editor) | Every tool's presets as App, Tool, Mode; lock, hide, duplicate; collections exported as bundles that install and update in place; each import reviewed per preset; a backup before any delete or import |
| [UI Browser](../WIDGETS.md#editors-package) | Every panel and app by name or tag; tags edited inline; hide; launch frameless, themed, pinned or sticky; copy the launch code |
| [Radial menu bindings](../MARKING_MENU.md#shortcut-editor-integration--route-targets) | Chords rebound while running; the activation key in the Shortcut Editor; separate themes for radial pages and windows |
| [Columns and row tags](../WIDGETS.md#column-config) | Show, hide and reorder a table's columns from its header, remembered; color tags per row |
| [Window chrome](../WIDGETS.md#header) | Pin or hide per window; tap to pin, hold to peek; minimize to a header strip |

### Components

The widgets and tool shells to build panels from.

| Feature | What it does |
|:---|:---|
| [Custom widgets join in](../ARCHITECTURE.md#7-state-management) | Declare `state_signal`, `state_value()`, `set_state_value()`: saved state, presets, rules and bindings follow |
| [Timeline seams](../WIDGETS.md#sequencer-package) | `register_editor(name, factory)`; a `SequencerLayer` adds lanes, legends and menu entries with no subclass; the host can own undo; `PlayController` |
| [Parameter kinds and languages](../BRIDGE.md#parameter-specs-and-kind-handlers) | `register_kind(name, KindHandler(...))`; a target language is one formatter method |
| [New option-box options](../WIDGETS.md#option-box-system) | A `BaseOption` subclass |
| Color editor sections | `register_section(name, factory)` |
| [Timeline display](../WIDGETS.md#sequencer-package) | Attribute colors per user; each editor's Options band; a shortcut legend shown while a modifier is held |
| [26 widgets in Designer's box](../WIDGETS.md#what-lands-in-the-widget-box) | Real classes, painted as they run; more in code: window and form panels, message box, text viewer, context menu, color editor |
| [Radial menu](../MARKING_MENU.md#what-it-is) | Chords of a key, three mouse buttons, four modifiers and a second key, with fallbacks; hover submenus; a gesture trail and a clickable path back; untagged panels open as windows; pages warmed while the host idles; any monitor |
| [Timeline](../WIDGETS.md#sequencer-package) | Tracks, clips, keys with tangent handles, a scale box, markers, ranges, snap guides, audio scrub, a transport row; compact dope-sheet density |
| [Graph editor](../WIDGETS.md#sequencer-package) | Curves in value space with Maya's gestures; tangent types, break and unify, weighted tangents, five infinity modes, normalize; edits handed to the host on release |
| [Parameter panels](../BRIDGE.md#why-it-exists) | 12 parameter kinds; templates that show only the rows they use; presets; a log with action links; an output folder with history; values written as Python, Lua, JavaScript or command-line text; rows declared in a script's header |
| [Tables](../WIDGETS.md#tablewidget) | Middle-drag and wheel scrubs; a drag down a column fills it (channel-box style); action columns fired over a drag; truncation at the start, middle, end or path; value bars; key and choice capture in a cell |
| [Trees](../WIDGETS.md#treewidget) | Hierarchy icons, Ctrl+click to deselect, header icon buttons, tooltips only where text is cut, middle-drag reparent reported as one batch |
| [Menus](../WIDGETS.md#menu) | A search field (Return picks the first match); Apply, Restore Defaults and Presets bars; hide on leave, never mid-edit; persistent mode; rows side by side |
| [Header and footer](../WIDGETS.md#header) | A draggable header with a help card, pin and minimize; a footer with status levels, inline rename, a progress bar Esc cancels, a dry-run Apply and a size grip |
| [Images](../WIDGETS.md#imageview-and-compareview) | Zoom about the cursor, pan, draw shapes; compare two by wipe, side by side, blink or one at a time |
| [Color](../WIDGETS.md#colorswatch) | A swatch that opens an editor; an embeddable editor on a float HSV model (hue kept at black), with ramps and an additive mode; sliders that show the color they set |
| [Combos](../WIDGETS.md#combobox) | Rows of several editable cells, decorated display text, rename by double-click; a combo of any widgets; cascading lists opened by click or hover |
| [Console](../WIDGETS.md#scriptoutput) | A highlighted script console that keeps the user's selection and only follows the end when already there |

### Shipping

Compiling, Designer, external apps, start-up and tests.

| Feature | What it does |
|:---|:---|
| [Clean quit inside a host](../WIDGETS.md#quitting-inside-a-host) | A host that quits without finalizing Python (Maya) files no crash dump |
| [Lazy package](../ARCHITECTURE.md#4-package-bootstrap--lazy-symbol-exposure) | 171 public names, each loaded on first use |
| Optional packages | `OptionalPackageManager.ensure(spec)` installs into the running interpreter after a prompt |
| [Designer publishing](../WIDGETS.md#publishing-a-downstream-packages-widgets) | `DesignerPlugin.register(...)` puts another package's widgets in Designer's box; `designer_spec` per class |
| [External app entry points](../ARCHITECTURE.md#built-in-handlers) | Entry-point groups (subprocess, in-process, providers, renamed); version ranges; a `hide_<host>` extra |
| [Compiled UIs](../ARCHITECTURE.md#12-ui-loading--compilation) | `python -m uitk.compile --check` fails CI on any stale `.ui`; modules stamped by content hash; parallel compile; a background precompile at startup |
| [Qt Designer plugin](../WIDGETS.md#using-the-widgets-in-qt-designer) | `python -m uitk.designer`: the real widgets in the box, named by the convention as they are dropped, inert while authored |
| [External apps](../ARCHITECTURE.md#built-in-handlers) | Installed through pip on first launch, within a version range (an update is offered, a source checkout refused); a DCC's own Python found for it; launched detached; desktop and Start-menu shortcuts |
| Standalone start | High-DPI scaling kept (1.25x, 1.5x); X11 on Wayland so menus can be placed; output captured to a log; one dialog per uncaught error; a Windows taskbar identity |
| Test isolation | `TestSandbox` points every saved-settings store and the preset root at temporary folders, in one line for any suite |
| [Reloads](../MARKING_MENU.md#what-it-is) | One live radial menu per process; `MarkingMenu.retire_all()` before reloading code |
| For agents | `api_search` and `api_describe` read the whole API over MCP, importing nothing |

## Each part in full

### The Switchboard, by area

Everything the Switchboard does, its public methods named by area.

| Feature | What it does |
|:---|:---|
| [Sources](../ARCHITECTURE.md#registries) | `Switchboard(ui_source, slot_source, widget_source, icon_source)` takes folders, modules or classes; `sb.register(...)` adds more at any time, with tags given to every UI in a folder without renaming a file |
| [Panels on first use](../ARCHITECTURE.md#11-resolution-order-for-sbloaded_uixxx) | `sb.loaded_ui.editor` loads `editor.ui` the first time it is named; widgets, icons and slot instances are reached by name the same way, held weakly so a destroyed window frees its memory; `load_ui`, `add_ui` and `get_icon` do it by hand |
| [Slot classes without a file](../ARCHITECTURE.md#11-resolution-order-for-sbloaded_uixxx) | A slot class with no `.ui` of its name gets an empty panel to live on |
| [Panel families](../ARCHITECTURE.md#10-ui-hierarchy-via-tag-depth) | Tags in a name (`menu#file#recent`) make parents and children; `get_ui_relatives` walks up, down or across; tags come from the file name, the folder's registration and the `.ui` itself, and `save_ui_tags` writes them back |
| [The UI registry](../ARCHITECTURE.md#registries) | `get_ui`, `current_ui`, `active_ui`, `visible_windows`, `ui_names`, `is_registered_ui`, `find_ui_filename`, `ui_name_resolves` |
| [Tags](../USER_GUIDE.md#7-tags-and-ui-hierarchy) | `has_tags`, `get_tags_from_name`, `get_base_name`, `edit_tags`, `filter_tags`, `get_unknown_tags` |
| [History](../SLOTS.md#8-slot-history) | `ui_history`, `prev_ui`, `show_prev_ui`; `slot_history`, `prev_slot`, `repeat_last` |
| [Handlers](../ARCHITECTURE.md#handler-ecosystem) | `sb.handlers.<name>`; `register_handler(name, instance, defaults)` adds one at any time, its defaults merged into saved settings; `iter_handler_entries` lists everything every handler can open |
| [Settings](../ARCHITECTURE.md#settings) | `sb.configurable`: a dot path to any setting, with `.get()`, `.set()` and a `changed` signal, persisted |
| [The uitk namespace](../ARCHITECTURE.md#3-switchboard--the-orchestrator) | `self.sb.X` reaches any uitk root name from a slot with no import; `sb.tooltip` formats rich tooltips, `sb.convert` converts Qt values, `sb.style` themes, `sb.editors` opens the editors |
| Signals | `on_ui_registered`, `on_ui_loaded`, `on_ui_tags_changed`, `on_handler_entries_changed`, `on_handler_entry_changed`: a launcher or browser stays current |
| Widget queries | `get_widget(name, ui)`, `get_widget_at(pos)`, `get_all_windows(name)`, `get_all_widgets`, `get_parent_widgets`, `is_widget`; `register_widget` and `resolve_widget_class` for widgets added by hand |
| [Placement](../MARKING_MENU.md#widget-centering) | `center_widget(widget, pos, padding)`, `get_cursor_offset_from_center` |
| [Names](../SLOTS.md#widget-objectname-with-illegal-characters) | `unpack_names("chk000-2")`, `get_widgets_by_string_pattern`, `get_methods_by_string_pattern`, `convert_to_legal_name` |
| [Control groups](../USER_GUIDE.md#9-dialogs-and-helpers) | Button groups from names (`create_button_groups`), `toggle_multi`, `connect_multi`, `link_spinboxes` with lock toggles, `add_reset_buttons`, axis check boxes (`set_axis_for_checkboxes`, `get_axis_from_checkboxes`), `hide_unmatched_groupboxes` |
| [Rules](../USER_GUIDE.md#9-dialogs-and-helpers) | `enable_when`, `show_when`, `text_from`, `value_from`; `refresh_dependencies` re-evaluates on demand |
| Gates and visibility | `gate(widget, available, reason)` presents a tool by `unmet_policy` (hide, disable with the reason in its tooltip, or show; the user's choice, saved); `recheck_gates()` after the user installs what was missing mid-session; `requires` tags and nav buttons that lead nowhere hide themselves (`apply_visibility_policy`, `menu_button_target_name`, `menu_button_target_resolves`) |
| [Dialogs](../USER_GUIDE.md#9-dialogs-and-helpers) | `message_box`, `confirm`, `input_dialog`, `list_input_dialog`, `form_dialog`, `form_panel`, `data_view_dialog`, `text_view_dialog`, `preview_dialog`, `save_data_dialog`, `modal_menu`, `file_dialog`, `dir_dialog`, `save_file_dialog` |
| [Progress and busy](../WIDGETS.md#footer) | `progress(total, text)`; `progress_adapter(update)` feeds a library's `progress_callback(current, total, message)` to the footer; `busy_cursor()` |
| [Shortcuts and commands](../WIDGETS.md#shortcut--command-registry) | `register_slots_shortcuts`, `set_user_shortcut`, `register_command`, `unregister_command`, `set_command_shortcut`, `set_binding_hidden`, `set_binding_editable`, `dispose_shortcuts`; `get_shortcut_registry`, `get_static_shortcut_registry`, `get_command_registry`, `widget_has_shortcut` |
| [Slots and signals](../ARCHITECTURE.md#6-slot-system--how-btn_save-actually-gets-called) | `default_signals` per widget type (`get_default_signals`), `get_available_signals(widget)`, `connect_slot`, `call_slot`, `init_slot`, `get_slots_instance`, `find_slots_class` (the class that handles a UI, none built), `slots_instantiated`; `get_slot`, `get_slot_from_widget`, `get_widget_from_slot`, `get_slot_class_names`, `get_slot_file_names`; `on_missing_slot(widget)` for a widget with no slot yet (`notify_missing_slot`, `mark_missing_slot`); each connection a `SlotWrapper` (arguments by signature, busy cursor, history, debounce) |
| Event helpers | `defer_with_timer(fn, ms)`, `simulate_key_press`, `invert_on_modifier` (Alt flips a value), `gc_protect` keeps a Python wrapper alive |
| Self-describing | `sb.help()`, `about`, `signature`, `source`, `where`: the API reads itself from a console; a log level per Switchboard |

### Handlers

How windows show and persist, and what the launcher lists.

| Feature | What it does |
|:---|:---|
| [UiHandler (`sb.handlers.ui`)](../ARCHITECTURE.md#built-in-handlers) | Shows, places and styles every standalone window: at the cursor, the screen center, the last place or a point; frameless, translucent, themed, with its header buttons (`apply_styles`); position and size remembered; `is_visible`, `can_resolve`, `hosting_handler`; each setting saved and a subclass's to change |
| [Window persistence](../ARCHITECTURE.md#built-in-handlers) | Tool panels stay up, other windows hide when done (`default_persistence`); the user picks per window in the UI Browser (`window_persistence`, `persistence_override`, `set_persistence_override`, `is_persistence_explicit`, `resolve_persistence`, `reapply_persistence`); "Pin button hides" and "Tap opens, hold peeks" (`pin_click_hides`, `pin_on_tap`) reach open windows at once |
| [Lifecycle wiring](../MARKING_MENU.md#integration-with-uihandler) | `setup_lifecycle(ui, hide_signal)`: a window hides when the radial key is released, unless pinned |
| [Launch code](../ARCHITECTURE.md#built-in-handlers) | `launch_code(name)`, `bootstrap_code`: Python that reopens any entry in a fresh session or on a DCC shelf (the UI Browser's Copy launch code) |
| Launcher rows | Every handler lists what it opens as `HandlerEntry` rows (name, tags, description), with `launch`, `close` and `focus`; tags edited in the UI Browser are written back (`save_tags`) |
| [EditorHandler (`sb.handlers.editor`)](../ARCHITECTURE.md#built-in-handlers) | Lists the bundled editors in the launcher, so the UI Browser finds itself; `handlers={"editor": None}` opts out |
| [ExternalAppHandler](../ARCHITECTURE.md#built-in-handlers) | Finds the apps other packages declare in entry points (`discover`, `add_provider`, `register`, `unregister`, `is_registered`); installs one on first launch within the version range asked; runs it detached or in the current process; still finds an app after a rename (`resolve_name`); makes desktop and Start-menu shortcuts (`can_create_shortcut`, `create_shortcut`, `hub_for`) |
| [ExternalAppHub](../ARCHITECTURE.md#built-in-handlers) | The same handler with no host: a package's `__main__` runs its apps as a program (`python -m pkg app`) |
| [BaseHandler](../ARCHITECTURE.md#8-handler-ecosystem-in-detail) | One instance per Switchboard and its `DEFAULTS` as live settings, for a handler of your own |
| [Your own handler](../ARCHITECTURE.md#custom-handler-example) | Any class with `DEFAULTS`: `Switchboard(handlers={"clipboard": ClipboardHandler})`, its settings saved under its name, reached as `sb.handlers.clipboard` from any slot |
| [The radial menu as a handler](../MARKING_MENU.md#integration-with-uihandler) | Registers as `sb.handlers.marking_menu`, so any slot opens a window or a radial page by name |

### The marking menu

The radial menu on a held key, in full.

| Feature | What it does |
|:---|:---|
| [Chord bindings](../MARKING_MENU.md#bindings--the-central-concept) | A dict of chords to pages: `"Key_F12\|LeftButton": "cameras#startmenu"`; a key, three mouse buttons, four modifiers and a second key, in any order |
| [Fallbacks](../MARKING_MENU.md#resolution-order) | The exact chord first, then the priority button (right, middle, left), then without modifiers, then the key alone |
| [Pages by tag](../MARKING_MENU.md#tags-drive-the-layout) | `#startmenu` pages are roots, `#submenu` pages open on hover over a nav button, untagged panels open as windows; nested menus are built entirely in Qt Designer (`target`, `filterTags`) |
| [Navigation that fits the host](../MARKING_MENU.md#navigation-buttons--menubutton) | A nav button whose page this host lacks hides; a shared submenu shows only the group boxes its button's tags name |
| [Trail and breadcrumbs](../MARKING_MENU.md#overlay) | The gesture path is drawn; the buttons passed stay on the new page, clickable; hovering the origin goes back to the start page |
| [Click or flick](../MARKING_MENU.md#lifecycle) | An item fires on the first release of a chord, exactly once; a release over empty space navigates; a 75 ms tolerance tells a two-button release from a switch |
| [Tap or hold](../WIDGETS.md#tap-to-open-hold-to-peek) | Tap the key and the window it opened stays; hold it and the window hides on release |
| [Dimming](../MARKING_MENU.md#lifecycle) | Other windows fade and ignore the mouse while the menu is up; anything opened during the hold stays bright |
| [Rebinding](../MARKING_MENU.md#shortcut-editor-integration--route-targets) | The `bindings` setter saves; `set_activation_key` rewrites every chord; `get_route_target`, `set_route_target` per mouse gesture; the key is edited in the Shortcut Editor and can never be cleared |
| [Per-host store](../MARKING_MENU.md#persistence) | Bindings saved per host; new default chords merged in, the user's own kept |
| [Warm-up](../MARKING_MENU.md#scoped-preloading-preloadtrue--preload_menus) | `preload=True` builds the binding targets and every submenu they reach while the host idles and the pointer rests, one page a tick; `PRELOAD_EXCLUDE` keeps some out; `defer=False` warms behind a splash screen |
| [Any host](../MARKING_MENU.md#hosting-it-in-an-application-markingmenuhost) | `MarkingMenu(host=...)`: a `PureMarkingMenuHost` subclass answers only what differs (main window, key events, mouse buttons, window ownership); `activate()`, `release()`, `armed` and `activation_key` for a host that owns the keyboard; `ui_handler` reads the window handler in use |
| [Launch hosts](../MARKING_MENU.md#hosting-it-in-an-application-markingmenuhost) | `MarkingMenuLaunchHost`: start Qt, wait for the host's UI, hand back a live menu instead of a second one, tear down before a reload, report where the user is looking |
| Two themes | One theme for radial pages, another for the windows they open |
| [Double-click signals](../MARKING_MENU.md#signals) | Left, middle and right, with Ctrl variants, for quick-tool gestures |
| [Open by name](../MARKING_MENU.md#showing-uis-programmatically) | `mm.show("cameras#startmenu")`, or a window at the cursor or the screen center |
| [Reload safety](../MARKING_MENU.md#what-it-is) | One input-owning menu per process; `retire()` one, `retire_all()` before reloading the code behind it |
| [Input diagnostics](../MARKING_MENU.md#diagnostics) | `enable_input_logging(path)` or `UITK_INPUT_LOG`: who holds the mouse, each press and release, written to a file |
| [Pure resolver](../MARKING_MENU.md#resolution-order) | `MenuResolver`: the chord-to-page rules with no Qt, testable alone |

### The widget set

What each widget adds over stock Qt.

| Feature | What it does |
|:---|:---|
| [MainWindow](../ARCHITECTURE.md#5-mainwindow--the-ui-wrapper) | Wraps every panel: lifecycle signals, saved values and geometry, pinning, a footer, `run_when_ready`, `sync_widget_values`, `fit_height_to_content` |
| [PushButton](../WIDGETS.md#pushbutton) | `.menu`, `.option_box`, HTML text, text drawn over it |
| [CheckBox](../WIDGETS.md#checkbox) | `.menu`, `.option_box`, tristate helpers |
| [ComboBox](../WIDGETS.md#combobox) | `.add()` from a list or dict with a header; rename in place; rows of several editable cells; `before_popup_shown`, `on_item_deleted`; restore by text |
| [WidgetComboBox](../WIDGETS.md#widgetcombobox) | Any widgets as rows, with captions inside the rows |
| [ExpandableList](../WIDGETS.md#expandablelist) | Cascading sublists opened by click or hover, with six placements (right, left, up, down, overlaid) |
| [LineEdit](../WIDGETS.md#lineedit) | Valid, invalid, warning and info colors; validators for file, folder, path, URL and legal name, with slow checks off the UI thread; the field keeps its editing keys |
| [TextEdit](../WIDGETS.md#textedit) | HTML-aware, ready to take a log |
| [Label](../WIDGETS.md#label) | `clicked` and `released`, `.menu`, `.option_box` |
| [SpinBox, DoubleSpinBox](../WIDGETS.md#spinboxes) | Integer and float in one, display values of your own, the wheel gate and the modifier steps |
| [Slider](../WIDGETS.md#slider) | `.menu`, `.option_box` |
| GradientSlider | Its groove is the live ramp of one color channel; a float value signal |
| [TreeWidget](../WIDGETS.md#treewidget) | `.add()` from nested dicts; hierarchy lines and expanders in the theme; row heights; a long path's leaf kept whole; column tints; column config; row tags; drag to reparent (`TreeDragReparentFilter`, for any tree) |
| [TableWidget](../WIDGETS.md#tablewidget) | `.add(data, headers)`; section rows; cells colored by state; sort by a key, not the text; edit part of a cell; drag-fill and scrubs; column config; row tags |
| [Menu](../WIDGETS.md#menu) | `.add()` takes a class name, an instance, a list or a dict; a search field; Apply, Restore Defaults and Presets bars; which button opens it and where; grid placement; hide on leave or on trigger |
| ContextMenu | `MenuRow` rows that expand into flyouts of sub-rows |
| [ColumnConfig, RowTags](../WIDGETS.md#column-config) | The header's column menu (show, hide, reorder, saved) and color tags per row, each attachable to any plain Qt tree or table |
| [AttributeWindow](../WIDGETS.md#attributewindow) | A popup editor over any object's attributes, through get and set callables; an editor per value kind; checkable labels |
| [Header](../WIDGETS.md#header) | Draggable; refresh, menu, help, collapse, minimize, maximize, fullscreen, pin and hide buttons; a help card with a link to the docs; tap to pin; collapsing pins |
| [Footer](../WIDGETS.md#footer) | Status levels and a default text; inline rename; state-cycling action buttons; a dry run's Apply (`FooterApply`); status kept in step with a function (`FooterStatusController`); a progress bar with a spinner and Esc; a size grip |
| [CollapsableGroup](../WIDGETS.md#collapsablegroup) | A group box that folds, its state saved |
| [ColorSwatch](../WIDGETS.md#colorswatch) | Opens the color editor; `colorChanged` |
| [ProgressBar](../WIDGETS.md#progressbar) | `started`, `progressChanged`, `finished`, `cancelled`; hold to cancel |
| [MessageBox](../WIDGETS.md#messagebox) | Themed; buttons named in plain words; a safe default for Enter; with no buttons, a toast timed to its text |
| [Region](../WIDGETS.md#region) | Invisible until the mouse is over it |
| [Separator](../WIDGETS.md#separator) | A divider with an optional title |
| [ToolBox](../WIDGETS.md#toolbox) | `.add(widget, text, icon)`; pages switch on hover |
| [WindowPanel](../WIDGETS.md#windowpanel) | A header, body and footer window; rows added as a menu adds them; geometry saved on request |
| [FormRows](../WIDGETS.md#formrows) | One column of captions, one of fields, companions beside a field, folds; each field reached by name |
| FormPanel | A themed form window over a list of field specs, with Run and Apply and a log |
| [TextViewBox](../WIDGETS.md#textviewbox) | A read-only rich-text window with buttons named as a message box names them |
| [ImageView](../WIDGETS.md#imageview-and-compareview) | Zoom about the cursor, pan, drawn overlays, shape tools (rectangle, ellipse, polygon, line; a new one subclasses `ImageTool`), a wipe, dropped files, two views locked together |
| [CompareView](../WIDGETS.md#imageview-and-compareview) | Two images by wipe, side by side, blink, or one alone |
| [ScriptOutput](../WIDGETS.md#scriptoutput) | A highlighted console whose clear, menu and coloring rules (`ScriptHighlightRule`, drawn by `ScriptHighlighter`) the host supplies |
| [TextEditLogHandler](../WIDGETS.md#texteditloghandler) | Python `logging` into a text widget, colored by level |
| ShortcutOverlay | A translucent legend in a corner of a widget that the mouse passes through |
| [OverflowIndicator](../WIDGETS.md#overflow-arrows-on-scroll-views) | Arrows at an edge with more content beyond it |
| EmbeddedMenuWidget | A menu embedded in a panel, sized to its content; `PersistentMenu` never hides |
| [MenuButton](../MARKING_MENU.md#navigation-buttons--menubutton) | Radial navigation by its `target` and `filterTags` properties |
| ColorEditor | A float HSV editor that keeps the hue at black; `ColorEditorPopup` hosts one; `ColorRampEditor` sets a ramp's named ends side by side; `RampPreview` animates a keyed channel as a `FadeWaveform` or `PulseWaveform` |
| [Timeline classes](../WIDGETS.md#sequencer-package) | `SequencerWidget`, its records `ClipData` and `TrackData`, editors on the `SequencerEditor` base (`TrackEditor`, `GraphEditor`), `AttributeColorDialog` (attribute colors per user), `TransportControls`, `ClipItem`, `KeyframeItem`, `ScrubPlayer`, `RowMetrics`, and the parts a layer builds with (`HeldGeometryMixin`, `DraggableItemMixin`, `FrameTooltip`, `MenuUtils`, `PatternRegistry`) |
| [Editor windows](../WIDGETS.md#editors-package) | `StyleEditor`, `IconEditor`, `ShortcutEditor` (its collision checks return `CollisionConflict` records that can free the other binding), `SwitchboardBrowser` (the UI Browser), `PresetEditor`, `ColorMappingEditor` (named colors; `ColorMappingDialog` adds a header, footer and presets), `NamingConventionEditor` (affix rows that edit a naming convention in place), on the `EditorPanel` base (a preset row for any editor) |
| [Item delegates](../WIDGETS.md#delegates) | `RowSelectionBorderDelegate` (one border around the selected row), `CenteredIconActionDelegate` (icon cells, dimmed by `ICON_OPACITY_ROLE`), `ChoiceCaptureDelegate` and `ShortcutCaptureDelegate` (a choice or a key typed in the cell; `BorderedChoiceCaptureDelegate` and `BorderedShortcutCaptureDelegate` add the row border), `ValueBarDelegate` (a number as a bar, linear or log, with a ghost marker) |
| [Option box](../WIDGETS.md#option-box-system) | `OptionBox` wraps any widget; `OptionBoxContainer` sizes the pair; `OptionBoxManager` is `.option_box` on any widget. 15 options ship: `ClearOption`, `BrowseOption`, `RecentValuesOption`, `PinValuesOption`, `ValueOption`, `ResetOption`, `DisableOption`, `ToggleOption`, `FilterOption`, `AffixOption`, `ChoiceOption`, `OptionMenuOption`, `ContextMenuOption`, `ActionOption`, `MenuOption`; new ones build on `BaseOption` or `ButtonOption`; `ClearButton` stays for older code |
| [Mixins any widget can take](../WIDGETS.md#universal-enhancements) | `.menu` (MenuMixin), `.option_box` (OptionBoxMixin), `set_attributes` and `set_flags` (AttributesMixin), HTML text (RichText, through `RichTextFormatter`), text drawn over a widget (`TextOverlay`), validation colors (TextValidationMixin), editing keys kept (ShortcutGuardMixin), wheel steps (WheelStepMixin), a HUD flash (FeedbackMixin), multi-state icon buttons that cycle (IconStates), a size grip (SizeGripMixin), Qt conversions (ConvertMixin) |

### Services underneath

The managers the panels are built on, each usable alone.

| Feature | What it does |
|:---|:---|
| [StateManager](../ARCHITECTURE.md#7-state-management) | Saves and restores a panel's widget values and its saved defaults |
| [SettingsManager](../ARCHITECTURE.md#settings) | Dot-path settings over QSettings, with `changed` signals and branches |
| ValueManager | Reads and writes the value of most Qt widgets by one call |
| [PresetManager](../COOKBOOK.md#presets--named-value-sets) | A preset folder per tool: save, load, rename, delete, read-only built-ins, change notices to open panels |
| [RecentValuesStore](../WIDGETS.md#option-box-system) | A field's recent values and named pins, saved |
| [ResetGesture](../WIDGETS.md#built-in-apply--defaults--presets-bars) | The click, Shift and Ctrl+Shift defaults grammar, on any button |
| [IconManager, IconMap](../WIDGETS.md#icon-editor) | Icons found by name, recolored to the theme; which drawing a name shows, per application or button |
| [StyleSheet](../ARCHITECTURE.md#9-stylesheet--theming) | Themes, token overrides and style classes for any widget |
| [CursorManager](../WIDGETS.md#cursors) | Busy and override cursors, always removed (`OverrideCursorGuard`) |
| CancelManager, CancelProvider | The active cancel provider for the process; a host supplies its own |
| ColorModel | One observable color in float HSVA, its hue kept |
| [ShortcutManager, GlobalShortcut](../WIDGETS.md#shortcut--command-registry) | Shortcuts for any widget without a Switchboard; key release detected where a host swallows it |
| EventFactoryFilter, MouseTracking | Events forwarded to methods named for them (`child_mousePressEvent`), resolved on first use; enter and leave events for child widgets |
| [HostExitGuard](../WIDGETS.md#quitting-inside-a-host) | Clears at quit what would crash a host that skips Python's shutdown |
| [RegistryManager, FileRegistry](../ARCHITECTURE.md#registries) | Typed registries of UI, slot, widget and icon files |
| WidgetSpec | Reads the value a row spec holds at rest |
| [UiCompiler, PrecompileJob](../ARCHITECTURE.md#fleet-warm-up--precompile_async) | `.ui` to hash-stamped modules, one file or a background job over many |
| [RuntimeLoader, CompiledLoader](../ARCHITECTURE.md#12-ui-loading--compilation) | The two shipped loaders |
| [DesignerPlugin, DesignerWidget](../WIDGETS.md#publishing-a-downstream-packages-widgets) | Puts widgets in Designer's box, with each class's metadata |
| Bootstrap | Setup before `QApplication`, and the console, log, error dialog and taskbar identity of a desktop program |
| [Parameter panels' parts](../BRIDGE.md#parameter-specs-and-kind-handlers) | `AttributeSpec` (one parameter as data), `ParamRegistry` and `Parameters` (a tool's parameters declared as data), `KindFactory` and `KindHandler` (a widget per kind), `ParamPanelSlots` (the panel), `Tooltip` (its rich tooltips) |
