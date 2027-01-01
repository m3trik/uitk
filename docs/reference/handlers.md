# Handlers

A handler is an object on `sb.handlers.<name>` that decides one thing the Switchboard does: how windows show and persist, which apps the launcher lists, how a radial menu opens a page. A host or an application changes that behavior by passing its own handler, never by subclassing the Switchboard.

## How one is added

`Switchboard(handlers={"ui": MyUiHandler, "clipboard": ClipboardHandler})` builds each class with `switchboard=sb` (through `instance(switchboard=sb)` where the class has one, as `BaseHandler` does) and attaches it at `sb.handlers.<name>`; `sb.register_handler(name, instance, defaults)` adds one later. A class's `DEFAULTS` dict seeds its branch of saved settings, `sb.configurable.branch(<name>)`, where each key is an attribute with `.get()`, `.set()` and `.changed.connect(callback)`. `iter_handler_entries()` lists everything every handler can open.

```python
class ClipboardHandler(ptk.LoggingMixin):
    DEFAULTS = {"history_size": 50}

    def __init__(self, switchboard, **kwargs):
        self.sb = switchboard
        self._history = []

    def push(self, value):
        size = self.sb.configurable.branch("clipboard").history_size.get()
        self._history = (self._history + [value])[-size:]

sb = Switchboard(handlers={"clipboard": ClipboardHandler})
sb.handlers.clipboard.push("foo")
sb.configurable.branch("clipboard").history_size.set(100)   # saved; the next push reads it
```

`BaseHandler` is the base for a handler of uitk's kind: one instance per Switchboard (`instance()`) and its branch of saved settings as `self.config`.

## The launcher's contract

The UI Browser (`sb.editors.show("ui_browser")`) lists the entries of every handler that offers them. Such a handler implements `entries()`, `launch(name, **options)`, `close(name)` and `is_visible(name)`, and may add any of these, each a control the browser shows only where the handler has it:

| Method | The browser's control |
|:---|:---|
| `focus(name)` | the row's Focus button |
| `save_tags(name, tags)` | tags edited in the row, written back |
| `launch_code(name, **options)` | the row menu's Copy launch code |
| `can_create_shortcut(name)`, `create_shortcut(name, location)` | Create desktop shortcut, Add to Start menu |

`entries()` yields a `HandlerEntry` per row: its name, tags and a one-sentence `description` for the Description column. A `.ui` entry's description is its root widget's `accessibleDescription`, read from the file without loading it; one built in code has the description it was registered with (`register_ui`, or its Slots class's `UI_DESCRIPTION`); an external app's is the one it was registered with, else the first paragraph of its module's docstring, read without importing it. A `close` that hides a window calls `BaseHandler._dismiss(widget)`, which dismisses it as its own hide button does: a pinned `MainWindow` refuses a bare `hide()`.

## UiHandler: standalone windows

`sb.handlers.ui` shows, places and styles every window that is not a radial page. Its `DEFAULTS` are the user's settings: where a window opens (`default_position`: the cursor, the screen center, its last place or a point), whether its place and size are remembered, its style (frameless, translucent, themed, and its header buttons), and the window persistence below. A host subclasses it to change how windows show (mayatk's `MayaUiHandler`, blendertk's `BlenderUiHandler`) and passes the subclass as `handlers={"ui": ...}`.

### Window persistence

Whether a window stays up or hides when its work is done is one setting with three values: `sticky` (a hide button; it stays until dismissed), `transient` (a pin button; it hides with the marking menu unless pinned) and `context`, which defers to the window. The handler is its only owner, for every way a window opens (the marking menu, the launcher, a window already open). A window's mode is its per-window override if the user set one in the UI Browser, else the global `window_persistence`, else the window's own default: `default_persistence(ui)` returns `sticky` for a tool panel (a UI registered under `UiHandler.PANEL_TAG`) and `transient` for anything else, and a subclass overrides it to declare other defaults. Overriding `apply_styles` to swap header buttons is the wrong place: a user's choice would then have nothing to override.

A header no panel configured takes the mode's whole set of buttons. A header a panel set up itself (`header_init` calling `config_buttons`) is left alone unless the user chose a mode explicitly, and then only its dismiss button changes, so a panel keeps its own buttons either way. A change applies to open windows at once (`reapply_persistence`).

### Launch code

`launch_code(name)` writes Python that opens the entry in a fresh session: a plain interpreter, or a DCC's shelf button. The snippet sets up what the window needs on its own. A handler class whose `switchboard` argument is optional (`MayaUiHandler`, `BlenderUiHandler`) is reached through `instance()`, which returns the live handler where there is one, so a shelf button run twice reuses its window; any other is hosted by a new `Switchboard` carrying this one's `context_tags`. The window's `.ui` file (none for a Slots class that brings its window) and Slots class are registered where that setup would not find them, spelled from their importable package, so the snippet survives a reinstall. It runs Qt's event loop only when it created the `QApplication`: inside a DCC the loop is the host's. `bootstrap_code()` is the setup every snippet shares.

## EditorHandler: the bundled editors

Every Switchboard registers one as `sb.handlers.editor`, listing the windows `sb.editors` opens (`style_editor`, `icon_editor`, `shortcut_editor`, `marking_menu_shortcuts`, `ui_browser`, `preset_editor`) as launcher rows, so the UI Browser finds itself. `Switchboard(handlers={"editor": None})` leaves it out.

## ExternalAppHandler: apps from other packages

Registered as `handlers={"external_app": ExternalAppHandler}`, it lists and opens apps that other installed packages declare, with no host code naming them. A package declares an app as an entry point in its `pyproject.toml`:

```toml
[project.entry-points."uitk.external_apps"]            # run in a process of its own
converter = "mypkg.apps.converter:ConverterUI [images]"

[project.entry-points."uitk.external_apps.in_process"] # run in the host's interpreter
my_panel = "mypkg.apps:MyPanel [materials,hide_maya]"
```

The name is the app's key; the bracketed extras are its tags in the browser, and a `hide_<context>` extra hides it in that host. An app that was renamed keeps its former name under `uitk.external_apps.renamed`, so a shortcut or a call by the old name still opens it (`resolve_name`). `register(name, module=..., ...)` adds one in code instead.

A host can list a package's apps before the package is installed: it names the package under `uitk.external_app_providers` (or calls `add_provider(install_spec)`), and the first launch of any of its apps installs it. A version range in the spec (`"mypkg>=0.8.0,<0.9"`) covers every app the package ships: one missing installs within it, and one installed outside it offers an update through the handler's `prompt` (`sb.message_box` by default) instead of launching.

## ExternalAppHub: the apps as a program

A provider package can run its apps with no host at all. It declares a hub in its `__main__`:

```python
# mypkg/__main__.py
from uitk import ExternalAppHub

HUB = ExternalAppHub("mypkg", title="My Tools", icon=ICON_PATH, app_id="me.mytools")

if __name__ == "__main__":
    raise SystemExit(HUB.run())
```

and, for a command with no console window, a gui-script: `[project.gui-scripts] mypkg = "mypkg.__main__:HUB.run"`. `python -m mypkg` opens the UI Browser over the package's apps; `python -m mypkg <app>` opens one; `--shortcut desktop` or `--shortcut start_menu` writes a launcher and exits. The process quits once none of its windows shows: uitk windows hide rather than close, so Qt's own last-window rule would never fire. Its log and rendered icon live in `<user config root>/mypkg` (`data_dir`, `log_file`).

A host's browser finds a provider's hub with `ExternalAppHub.of(package)`, and offers Create desktop shortcut on that package's rows, inside a DCC too. Before writing one, `create_shortcut` imports the package in the target interpreter with the environment a desktop launch gets: a package only a host's startup put on `sys.path` (`userSetup.py`, `Maya.env`) is refused with the import error, and nothing is written. The interpreter is `pythonw` where it exists, else the DCC's own Python. One app's shortcut is named after the app as well as the program, so it never replaces another program's.

### A desktop program's setup

`run` calls four `Bootstrap` helpers any standalone uitk program can use:

- `detach_console()` (Windows): closes the console a shortcut into `mayapy` or Blender's `python.exe` opens (neither has a `pythonw`), when this process is its only client.
- `capture_output(log_file)`: where there is no console, output, logging and native faults go to the log, the previous run's kept as `.1`. It runs before any Switchboard exists, because pythontk's log handlers capture `sys.stderr` when they are built.
- `report_uncaught(title, log_file)`: an uncaught error shows once in a message box, after the previous hook runs.
- `set_app_id(app_id)` (Windows): the taskbar shows the program's icon and groups its windows under the shortcut stamped with the same id.

`Bootstrap.configure_platform()` and `configure_high_dpi()` are the setup any standalone program runs before its `QApplication`.

## The marking menu

A `MarkingMenu` registers itself as `sb.handlers.marking_menu`, so any slot opens a window or a radial page by name, and installs the `"ui"` handler its host names: [the marking menu](marking_menu.md#integration-with-uihandler).

## Links

- [Architecture](../design/architecture.md#8-handler-ecosystem-in-detail): why behavior comes in as handlers
- [Features](features.md#handlers): each handler's features in a line
- Source: [`uitk/handlers/`](../../uitk/handlers/), [`external_app_hub.py`](../../uitk/widgets/editors/switchboard_browser/external_app_hub.py), [`_bootstrap.py`](../../uitk/_bootstrap.py)
