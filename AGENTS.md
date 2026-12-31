# uitk

<!-- packs (generated: edit the packs, then sync) -->
Shared rules (packs; Claude Code loads them, other agents read them first): [docs](.claude/rules/docs.md) · [principles](.agents/packs/principles.md) · [python](.agents/packs/python.md)
<!-- /packs -->

**Role**: generic Qt UI library — reusable widgets, themes; DCC- *and* app-agnostic.

**Nav**: [← root](../AGENTS.md) · [docs](docs/README.md) · **Deps**: [pythontk](../pythontk/AGENTS.md) · **Used by**: [mayatk](../mayatk/AGENTS.md) · [blendertk](../blendertk/AGENTS.md) · [tentacle](../tentacle/AGENTS.md) · [extapps](../extapps/AGENTS.md)

## Hard rules

- **PySide6 through `qtpy` only.** `from qtpy import QtWidgets, QtCore, QtGui` — never import `PySide6` (or `PySide2`) directly in widget code; binding names appear only in the `.ui` compile / Designer helpers that must spell them.
- **snake_case** for Python wrappers. Only use camelCase when overriding Qt methods (e.g. `showEvent`).
- **No application logic.** uitk names no DCC, product or domain: no Maya attribute names, no shot-system models (stores, manifests) or exporters. (The sequencer is generic NLE widgetry -- tracks, clips, keys, ranges; a domain's marks on the timeline, like the Shot Sequencer's shot lane and gaps, live with the tool's panel in tentacle and plug in as a layer (`SequencerWidget.add_layer`). `bridge/` is the generic UI half of pythontk's handoff kit and speaks only its scope/carrier vocabulary, never a product's.) A widget takes the host's vocabulary as data (the sequencer's channel colors arrive from `ptk.Palette.channels()`); DCC-free Qt that carries domain logic splits — model to a pythontk engine, generic widgetry here, the tool's panel glue in tentacle, its host halves in mayatk / blendertk ([CODE_STANDARD §14](../m3trik/docs/design/CODE_STANDARD.md)).
- **One build idiom.** A window or panel primitive builds its body as `Menu` does: `add("<WidgetClass>", setObjectName=..., label=..., hint=...)`, setters and signals through `set_attributes`, the widget exposed as `panel.<objectName>`. A declarative layer (`FormPanel`'s `fields=`) is sugar over `add()`, never a new dialect. Name a primitive for its effect in uitk's vocabulary: *state* is a persisted value (`StateManager`), `add()` adds a widget.
- **No side-effects on import; lazy by default.** Widget classes registered via root `DEFAULT_INCLUDE`; a subpackage `__init__` publishes through `lazy_exports`, never an eager import.

## API surface

Searched live (`api.search`; MCP `api_search`), never a committed file — rules in [root](../AGENTS.md). Upstream: [pythontk](../pythontk/AGENTS.md).

## Docs

Docs follow the workspace's docs standard (`m3trik/docs/design/DOCS_STANDARD.md`); after any docs change, `python m3trik/scripts/check_docs.py --workspace .` from the workspace root must exit 0.

## Test

```powershell
& python uitk\tests\run_tests.py --modules menu -k popup   # pointed: modules, -k
& python uitk\tests\run_tests.py                           # full suite: review / release
```

What a change reaches: `python m3trik/scripts/affected_tests.py <files> --run` (root Testing).

**`offscreen` is the default** (runner and conftest set it unless `QT_QPA_PLATFORM` is given). The suite is written against it: under the native style and palette (`windows11`, dark) the pixel-rendering tests fail. `--native` opts out to see the real look; it never stamps the badge.

**Never patch a QObject subclass's attribute with a bare `MagicMock`** (`mock.patch.object(BrowseOption, "browse")`): the next bound-method `connect` on an instance makes PySide build that class's dynamic meta-object from its class dict, and it faults natively on the mock -- no Python frame, no traceback (PySide 6.10.1). Use `autospec=True` or `new=<function>`.

**Drop a connection by its handle**: keep what `connect` returned and pass it to `QtCore.QObject.disconnect` (`Signals.rewire` does). Maya's Qt (PySide 6.5) often refuses `signal.disconnect(self.method)`; a lambda or other function is disconnected by itself too, or that Qt keeps it and what it closes over. The `.venv`'s newer Qt never shows either; `mayapy -m pytest tests/<module>.py` runs this suite on Maya's.

**`QTest.mouseDClick` ends on a press** (PySide 6.10.1): Qt then believes the button is held and skips every later Enter / hover dispatch in the process, so a LATER test fails. Follow it with `QTest.mouseRelease`.

## Architecture

- `uitk/widgets/` — reusable widgets. **Placeable widgets' module filenames are frozen public API**: `.ui` files across the ecosystem reference them as custom-widget headers (`uitk.widgets.pushButton`) — never rename or move one (the grandfathered exception to root's `my_class.py` naming rule; windows/popups Designer never places (`designer_spec`) and new modules elsewhere follow it).
- `uitk/widgets/mixins/` — capabilities several widgets share: the mixins and the small collaborators they compose (`TooltipPresenter`, `RichTextFormatter`, `CornerSizeGrip`, `IconStates`). A large widget is a facade over collaborators, never a stack of single-use mixins ([CODE_STANDARD §14](../m3trik/docs/design/CODE_STANDARD.md)). Standalone services live in `uitk/managers/`.
- `uitk/managers/` — service objects (settings, state, values, presets, icons, shortcuts, cursors) consumed compositionally by widgets, handlers, bridge, and Switchboard.
- `uitk/themes/` — QSS theming: `StyleSheet` engine + `style.qss`.
- `uitk/switchboard/` — dynamic UI loader; `slots.py`: `Signals` decorator, `SlotWrapper` dispatch.
- `uitk/handlers/` — Switchboard launchable-entry handlers (UI, external apps).
- `uitk/bridge/` — kind-driven parameter-panel contract: the DCC bridges' parameter declarations (mayatk / blendertk) and tentacle's bridge panels share it.
- `uitk/loaders/` + `uitk/compile.py` — runtime/compiled `.ui` loading.

See [CHANGELOG.md](CHANGELOG.md) for history.
