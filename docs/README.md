[![License: LGPL v3](https://img.shields.io/badge/License-LGPL%20v3-blue.svg)](https://www.gnu.org/licenses/lgpl-3.0.en.html)
[![PyPI](https://img.shields.io/pypi/v/uitk.svg)](https://pypi.org/project/uitk/)
[![Python](https://img.shields.io/badge/Python-3.9+-blue.svg)](https://www.python.org/)
[![Qt](https://img.shields.io/badge/Qt-PySide6%20via%20qtpy-green.svg)](https://doc.qt.io/)
[![Tests](https://img.shields.io/badge/Tests-6416%20passed-brightgreen.svg)](../tests/)

# uitk

**A Qt framework that makes the well-behaved tool panel the cheapest one to build.**

A widget named `btn_save` calls the method `btn_save`, whether the panel comes from a Qt Designer file or from code, and that one convention makes a fleet of tools feel like one application. Every convention is only a default: a decorator connects another signal, a flag keeps a widget out of saved state, a handler replaces how windows show, and none of it means editing uitk. It runs standalone or inside Maya and Blender.

**Free, or one line away**

- **[One switchboard](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#one-switchboard)**: panels, slots, widgets and icons found by name; a history that repeats the last action; ready-made dialogs; the bundled editors opened by name.
- **[Saved state](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#saved-state)**: values, window size and place come back next session, kept apart per host; presets and recent values are one line away.
- **[Long work that stays responsive](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#long-work-that-stays-responsive)**: one decorator lets Esc cancel at the next checkpoint; progress shows in the footer; a dragged slider makes one call.
- **[Live preview](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#live-preview)**: each option change reruns the last result; Commit keeps it as one undo step.
- **[Rules between widgets](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#rules-between-widgets)**: a control shows, enables or fills by a rule declared once; a widget meant for one host hides in the others.
- **[A finished look](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#a-finished-look)**: themes, blur and drop shadows, icons recolored to match, the host's own style kept out.
- **[Feedback that reads](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#feedback-that-reads)**: tooltips wrapped and timed for reading, quiet toasts, status levels in the footer.
- **[Inputs that behave](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#inputs-that-behave)**: text fields keep their editing keys, the wheel steps only where it should, any input wears options such as browse, recent values and reset.

**Yours to change and build on**

- **[The conventions](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#the-conventions)**: which signal calls a slot, the suffixes and tags in a name, how `.ui` files load.
- **[Host behavior](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#host-behavior)**: handlers decide how windows show, style and persist; small adapters answer what a host does differently.
- **[Themes and icons](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#themes-and-icons)**: add a theme, override a token or repoint an icon, in code or live in the Style and Icon Editors.
- **[Editors for your users](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#editors-for-your-users)**: shortcuts, presets and marking-menu bindings changed without code, and a launcher over every panel.
- **[Components](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#components)**: widgets that do more than Qt's, a marking menu, a timeline with a graph editor, parameter panels, image compare.
- **[Shipping](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md#shipping)**: compiled `.ui` files checked in CI, a Qt Designer plugin, external apps installed on first use, tests kept off a person's settings.

## What's in it

<!-- map:uitk:switchboard,widgets,widgets/marking_menu,widgets/sequencer,widgets/editors,widgets/optionBox,managers,handlers,loaders,themes,bridge,designer,testing -->
<!-- Each package's docstring, written here by m3trik/scripts/sync_doc_blocks.py: edit it there, never here. -->
| Package | What it holds |
|:---|:---|
| `switchboard` | `Switchboard`: UIs and their [slots](https://github.com/m3trik/uitk/blob/main/docs/reference/slots.md) found by name and wired, dialogs, shortcuts, settings, rules between controls |
| `widgets` | The [widgets](https://github.com/m3trik/uitk/blob/main/docs/reference/widgets.md), `MainWindow` (the wrapper every UI gets), window shells, item delegates, a script console fed by `logging` |
| `widgets/marking_menu` | The [marking menu](https://github.com/m3trik/uitk/blob/main/docs/reference/marking_menu.md) (a radial menu on a held key), its chord bindings and the host adapter |
| `widgets/sequencer` | The timeline: tracks, clips, keys, markers, the graph editor, audio scrub, transport |
| `widgets/editors` | Style, Icon, Shortcut, Preset and UI Browser windows, opened by name from `sb.editors`; a color editor with ramps |
| `widgets/optionBox` | The [option box](https://github.com/m3trik/uitk/blob/main/docs/reference/option_box.md) an input wears beside it, and the base class for new options |
| `managers` | Saved state, presets and recent values, icons, cursors, shortcuts, live preview, fields bound to a document, background tasks, cancel |
| `handlers` | [Handlers](https://github.com/m3trik/uitk/blob/main/docs/reference/handlers.md): what a host does differently, injected; external apps and their install |
| `loaders` | `.ui` files parsed at run time or compiled ahead (`python -m uitk.compile`) |
| `themes` | The style-sheet template, the theme files, blur and drop shadows |
| `bridge` | [Parameter forms and panels](https://github.com/m3trik/uitk/blob/main/docs/reference/bridge.md): the specs, the rows built from them, the panel that runs a job |
| `designer` | `python -m uitk.designer`: Qt Designer with uitk's widgets, or another package's |
| `testing` | A sandbox off the user's settings, and a stage that opens a tool's real panel unseen, works it and takes its picture; for tests and agents, no product code imports it |
<!-- /map -->

## Install

<!-- embed:docs/USER_GUIDE.md#quick-start -->
<!-- Embedded from docs/USER_GUIDE.md#quick-start by m3trik/scripts/sync_doc_blocks.py: edit it there, never here. -->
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
<!-- /embed -->

## For scripts and agents

Every public class is at the package root (`uitk.Switchboard`, `uitk.SequencerWidget`) and loads on first use. Over MCP, an agent reads the API with nothing imported: `api_search` finds a class or function by its words, `api_describe` reads it.

```bash
pip install "pythontk[mcp]" uitk
claude mcp add ops -- python -m pythontk ops mcp
```

Other clients and the command line: the [agent setup](https://github.com/m3trik/m3trik/blob/main/docs/design/AGENT_INSTRUCTIONS.md#elsewhere).

## Examples

- **[Marking menu](https://github.com/m3trik/uitk/blob/main/docs/reference/marking_menu.md)**: any application hosts it by overriding only what it answers differently; pages warm while the host idles, so the first press never lags.
- **[Timeline](https://github.com/m3trik/uitk/blob/main/docs/reference/widgets.md#sequencer-package)**: Maya's Graph Editor gestures on the curves; a host adds its own lanes as a layer, never a subclass, and can own the undo.
- **[Preset Editor](https://github.com/m3trik/uitk/blob/main/docs/reference/widgets.md#preset-editor)**: lock a preset against overwrites, hide a built-in; a bundle installs and updates in place, after a backup and a per-preset review.
- **[Shortcut editor](https://github.com/m3trik/uitk/blob/main/docs/reference/widgets.md#shortcut--command-registry)**: slot hotkeys, app-wide shortcuts and named commands in one registry; a clash offers to free the other binding, the host's own included.
- **[Qt Designer plugin](https://github.com/m3trik/uitk/blob/main/docs/reference/widgets.md#using-the-widgets-in-qt-designer)**: no promotion step; each widget is painted as it runs and named by the convention as it is dropped.
- **[Parameter panels](https://github.com/m3trik/uitk/blob/main/docs/reference/bridge.md)**: a job's parameters declared as specs become rows, presets, a log and a Run button, the values written as Python, Lua, JavaScript or a command line.

## Links

- **[Every feature](https://github.com/m3trik/uitk/blob/main/docs/reference/features.md)**: the whole list, by category, then each part in full: the Switchboard, its handlers, the marking menu, every widget.
- **[User guide](https://github.com/m3trik/uitk/blob/main/docs/USER_GUIDE.md)**: the quick start, the conventions and their overrides, saved state, theming, dialogs.
- **[Tutorial](https://github.com/m3trik/uitk/blob/main/docs/EXAMPLES.md)** and **[cookbook](https://github.com/m3trik/uitk/blob/main/docs/COOKBOOK.md)**: a text editor built step by step; recipes for hosted and standalone launch, presets, panels kept in sync.
- **[Architecture](https://github.com/m3trik/uitk/blob/main/docs/design/architecture.md)**: the Switchboard and its collaborators, how a slot is called, the two load paths.
- **[Contributing](https://github.com/m3trik/uitk/blob/main/AGENTS.md)**, the **[changelog](https://github.com/m3trik/uitk/blob/main/CHANGELOG.md)** and the **[issues](https://github.com/m3trik/uitk/issues)**.

<!-- diagram:ecosystem/uitk -->
<!-- Generated by m3trik/scripts/generate_readme_diagrams.py from the workspace's declarations: change those and re-run it, never this block. -->
<p align="center">
<a href="https://github.com/m3trik/tentacle" title="Marking menus (pie menus) and tool panels for Maya and Blender: one hotkey-driven Qt interface for modeling, UV, animation and export."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r0-tentacle-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r0-tentacle-light.svg"><img alt="tentacle: Maya and Blender. Marking menus and tool panels: one toolset for Maya and Blender." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r0-tentacle-light.svg" width="55.028%" align="top"></picture></a><a href="https://github.com/m3trik/extapps" title="Standalone Qt tools for content pipelines: texture map compositing and conversion, photogrammetry, Substance Painter and Marmoset Toolbag automation, Unity and WebXR hand-off, and mesh conversion."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r0-extapps-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r0-extapps-light.svg"><img alt="extapps: Standalone apps. Texture maps, photogrammetry, Painter, Toolbag, Unity, WebXR." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r0-extapps-light.svg" width="44.872%" align="top"></picture></a><br>
<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band0-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band0-light.svg"><img alt="" src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band0-light.svg" width="99.9%" align="top"></picture><br>
<a href="https://github.com/m3trik/mayatk" title="Python toolkit for Autodesk Maya: modeling, UV, materials, animation, rigging, lighting and scene-export utilities."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r1-mayatk-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r1-mayatk-light.svg"><img alt="mayatk: Maya 2025+ library. Every tool&#x27;s Maya half, on maya.cmds and OpenMaya. No PyMEL." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r1-mayatk-light.svg" width="55.872%" align="top"></picture></a><a href="https://github.com/m3trik/blendertk" title="Python toolkit for Blender mirroring mayatk&#x27;s API: modeling, UV, materials, animation, rigging and export utilities."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r1-blendertk-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r1-blendertk-light.svg"><img alt="blendertk: Blender library. Mirrors mayatk&#x27;s API by name and behavior: one panel, both hosts." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r1-blendertk-light.svg" width="44.028%" align="top"></picture></a><br>
<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band1-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band1-light.svg"><img alt="" src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band1-light.svg" width="99.9%" align="top"></picture><br>
<a href="https://github.com/m3trik/uitk" title="Convention-driven Qt UI toolkit for Python (PySide6 via qtpy): Designer .ui files or code-built UIs, signal-slot wiring by widget name, state persistence, custom widgets and presets."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r2-uitk-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r2-uitk-light.svg"><img alt="uitk: Qt UI framework. Name a widget and it connects: a Designer file becomes a tool." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r2-uitk-light.svg" width="49.937%" align="top"></picture></a><a href="https://github.com/m3trik/unitytk" title="Unity import automation for DCC deliveries and a production toolset (the com.m3trik.unitytk package), with the Python beside it: an owned editor for agents, the test and demo project, a compile check."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r2-unitytk-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r2-unitytk-light.svg"><img alt="unitytk: Unity integration. The Unity package, and the Python that drives Unity from outside." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r2-unitytk-light.svg" width="49.963%" align="top"></picture></a><br>
<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band2-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band2-light.svg"><img alt="" src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-band2-light.svg" width="99.9%" align="top"></picture><br>
<a href="https://github.com/m3trik/pythontk" title="Python toolkit for DCC pipelines: files, math, geometry, images, video and audio, plus PBR texture, glTF/USD export and shot-timeline engines."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r3-pythontk-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r3-pythontk-light.svg"><img alt="pythontk: Pure-Python core. Engines both DCCs share, data contracts, operations and MCP." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-r3-pythontk-light.svg" width="99.9%" align="top"></picture></a><br>
<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-legend-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-legend-light.svg"><img alt="uitk (highlighted) in the ecosystem: uitk requires pythontk; unitytk requires pythontk; mayatk requires uitk; blendertk requires uitk; tentacle requires uitk; extapps requires uitk; tentacle installs mayatk as its [maya] extra; tentacle installs blendertk as its [blender] extra; tentacle opens extapps by name (its [apps] extra) and never imports it; mayatk and blendertk share a mirrored API. tentacle and extapps are products, which nothing imports." src="https://raw.githubusercontent.com/m3trik/m3trik/main/docs/diagrams/ecosystem-uitk-tile-legend-light.svg" width="99.9%" align="top"></picture>
</p>
<!-- /diagram:ecosystem/uitk -->

## License

LGPL-3.0-or-later: see [COPYING.LESSER](https://github.com/m3trik/uitk/blob/main/COPYING.LESSER) and [COPYING](https://github.com/m3trik/uitk/blob/main/COPYING).
