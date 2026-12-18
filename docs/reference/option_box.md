# Option box

The buttons an input wears beside it (clear, browse, recent values, reset, a lock) are options in one row, the option box, added in a line each and laid out in one fixed order.

## The parts

- **`OptionBox`** wraps a widget and holds its options: `OptionBox(options=[...]).wrap(widget)` returns the container to put in a layout. `OptionBox(show_clear=True)` adds a clear button without building one.
- **`OptionBoxContainer`** is that container: it sizes and styles the widget and its buttons as one control.
- **`OptionBoxManager`** is `widget.option_box`: on uitk's widgets, and on the common Qt ones (`QLineEdit`, `QComboBox`, the spin boxes and the rest) once a `Switchboard` exists, so an unpromoted widget in a `.ui` file has it too. `OptionBoxManager.patch_common_widgets()` adds it without a Switchboard, `patch_widget_class` to any other class. Its calls add an option and return it or the manager, and `widget.option_box.container` is the container to place. uitk's widgets also take the short form `widget.options` (`.clear()`, `.recent()`, `.disable()`).

```python
def txt_path_init(self, widget):
    widget.option_box.enable_clear()                          # a ClearOption
    widget.option_box.set_action(self.browse, icon="folder")  # an ActionOption
```

The same row from the classes, for a widget built in code:

```python
from uitk import OptionBox, ClearOption, ActionOption

clear = ClearOption(line_edit)
action = ActionOption(callback=self.browse, icon="folder", tooltip="Browse...")
layout.addWidget(OptionBox(options=[clear, action]).wrap(line_edit))
```

`OptionBoxManager.add_option_box`, `add_clear_option` and `add_menu_option` do the wrapping in one call for a widget that has no `option_box`.

## The options

| Option | What it does | On the manager |
|:---|:---|:---|
| `ClearOption` | Empties a text field; shown while it holds text | `enable_clear()` |
| `BrowseOption` | A file or folder dialog whose pick is written into the field, and recorded in its recent values when it has them | `browse(...)` |
| `RecentValuesOption` | The field's history with its pins on top | `recent(key)` |
| `PinValuesOption` | Pins only, no history, and the field's default | `pin(key)` |
| `ValueOption` | An editable value field inline, flush against the widget | `add_value(...)` |
| `AffixOption` | Auto, Suffix or Prefix; `noun="Material"` keeps the field's placeholder and tooltip on the mode ("Material Prefix") | `set_affix(...)` |
| `ResetOption` | Back to the default; Alt or Ctrl+click holds the field at its default for now | `set_reset()` |
| `DisableOption` | Grays the field, and any others named, while the button stays live | `set_disable()` |
| `ToggleOption` | A saved on/off for something the field drives | `set_toggle(...)` |
| `FilterOption` | The on/off of a filter field | `set_filter(...)` |
| `ChoiceOption` | A filter facet: one value, or several, picked from a popup | `add_choice(...)` |
| `ActionOption` | An icon button that runs a callback | `set_action(...)`, `add_action(...)` |
| `MenuOption` | A button that opens a built `Menu` | `add_menu_option(...)` |
| `OptionMenuOption` | A dropdown of fixed `(label, callback)` rows | `widget.options.option_menu(...)` |
| `ContextMenuOption` | A dropdown whose rows a callable builds from the widget's state each time it opens | `ContextMenuOption(menu_provider=fn)`; `fn(widget)` returns the rows |

`set_action` replaces the field's action button, `add_action` adds one more; with `hide_when_empty=True` either shows only while the field holds a value, as the clear button does. Use it only where the action does nothing on an empty field; where that depends on a mode, set `hide_when_empty` on the option they return as the mode changes. `find_option(OptionClass)` returns an option already on the field.

The menus are uitk's `Menu`, so they hide when the pointer leaves, place themselves on screen and take the keyboard as every other menu does.

### Toggles that disable

`ToggleOption` and `DisableOption` share one base (`BinaryToggleOption`) and emit `toggled(bool)`. Every switch has one look (`SwitchLook`): on, its icon is drawn in the theme's check color (`ICON_CHECKED`, the fill of a checked check box made readable on the button's ground) and a 1px frame in the highlight color (`BUTTON_HOVER`) rings the button; off, its icon is in its off color (`ICON_OFF`, the ground lifted toward the icon color), unframed. A switch that needs a color of its own passes `active_color` / `disabled_color`. `gated_widgets=[...]` disables other widgets while it is off; it leaves its own field enabled, where typed input would be lost, unless `gate_wrapped=True`.

`DisableOption` is the button for graying a field out: on means enabled, the ordinary state, so its icon is in the off color, as a switch at rest; a click disables the field, the button takes the checked look, and its `gated_widgets`, and the button keeps working (it sets the `keepEnabledWhenWrappedDisabled` property the container honors), so the field can always be turned back on. A separate toggle that disabled its own row would lock itself out. `set_on(value, emit=False)` flips either one silently, for a preset restore or a test.

### Toggles in presets

A toggle is kept in its own settings, and no preset holds it until it has a name: `name="chk_hide_suffix"` puts it in every preset that covers its field, stored under that name. A checkbox moved into a field's option box keeps the presets saved with it by keeping its name. Where a field has several toggles, `find_option(ToggleOption, name="chk_hide_suffix")` returns the one.

```python
line_edit.option_box.add_toggle(
    name="chk_hide_suffix", icon="eye_off", icon_off="eye", initial=False,
    settings_key="my_panel_hide_suffix", on_toggled=lambda _on: refresh(),
)
```

### Filter facets

A list that narrows by several things puts one `ChoiceOption` per thing on its filter field, after the filter's toggle, in place of a combo box beside it. Its popup is rebuilt from `choices` each time it opens (a list, or a callable), and marks the value in effect; the icon is tinted while the value differs from `default`, and the tooltip reads "Status: Locked".

```python
status = line_edit.option_box.add_choice(
    icon="lock",
    label="Status",
    choices=[("Any status", "any"), None, ("Locked", "locked")],  # None: a separator
    default="any",
    on_changed=lambda _value: apply_filter(),
    settings=settings, settings_key="filter.status",               # optional, saved
)
```

An entry is a bare value, `(label, value)` or `(label, value, tooltip)`; `ChoiceOption.Section(caption)` captions the rows below it. `multi=True` makes the rows toggles in a popup that stays open, `value` the tuple picked (`()` when nothing narrows it), and the `default` row clears them; `exclude=True` makes it a list whose ticked rows are shown. A value no longer offered falls back to the default on `refresh()`. `set_value(v, notify=False)` sets it silently.

### Reset and bypass

A click on `ResetOption` puts the field back at its default and saves that. The default comes from the window's `StateManager` unless `reset=` names a callable. Alt or Ctrl+click instead holds the field at its default for now: the button turns the error color and the field grays, and the next click restores the value it held. The hold is not saved, so closing a panel with a field held keeps the user's value. A reset resets the whole field: every other option on it returns to its own default too (a lock or a disable clears with the value it guarded); a hold leaves them as they are.

### An option's own default

An option with state of its own joins the panel's defaults through three hooks on `BaseOption`, each a no-op until overridden:

| Hook | Called by | Means |
|:---|:---|:---|
| `restore_default()` | a reset on the same field, `StateManager.reset_all()` | back to my default |
| `save_default()` | `StateManager.save_defaults()` (Shift+Click on Restore Defaults) | my current state is the default now |
| `clear_saved_default()` | `StateManager.clear_saved_defaults()` | forget it; the built-in default applies again |

The toggles and `AffixOption` implement all three, keeping the saved default beside their state; the filter's toggle, whose state its caller saves, does not. Pinned and recent values are the user's data and are never reset. `widget.option_box.restore_option_defaults()`, `save_option_defaults()` and `clear_option_defaults()` run a hook on every option of a field.

### Recent values and pins

`RecentValuesOption` and `PinValuesOption` are one popup over one store (`RecentValuesStore`), saved under the key given.

```python
line_edit.option_box.recent("my_history")                 # history and pins
line_edit.option_box.recent("my_history", pinning=False)  # history only
line_edit.option_box.pin("my_pins")                       # pins only

recent = line_edit.option_box.find_option(RecentValuesOption)
recent.record()                                            # after the field commits
recent.add_pinned_value("{scene}_v{n:03d}", alias="Versioned")
```

The popup lists the **Pinned** values by name, then the **Recent** ones, newest first (less the pins and the field's own value), then **Pin current value** while the field holds a value not pinned. A click restores a row; its pin pins or unpins it, ✕ forgets a recent value, ✎ names a pin. A name is a label: the row shows it with the value dimmed beside it, and a click restores the value, so a field holding a rule (`{scene:_bar.*->}_v{n:03d}`) can offer it by a plain name. A pin takes no slot of the history and never ages out; unpinned, it returns to the history. The pin glyph fills while the field's value is pinned.

Below it, **Restore default** puts the field back at its default: the one its reset button reads, from the window's `StateManager`. The default shows dimmed beside it, and the row is grayed while the field holds it. `default_row` sets when the row shows: `"auto"` while the field has a default that is not blank (the pin face's), `"always"` (grayed when there is none), `"never"` (the history face's).

```python
line_edit.option_box.pin("my_pins", default_row="never")   # pins without the default
line_edit.option_box.recent("my_history", default_row="auto")
```

## Order

The buttons are laid out by `DEFAULT_OPTION_ORDER` (`_optionBox.py`), whatever order they were added in: the value field flush against the widget, then clear, affix, recent, pin, the toggles, the choices, reset, action, browse and menu. Clear leads because it applies to every field; reset is the outermost of a field's own buttons. `order=<int>` on an option places it elsewhere; a custom `option_order` on the manager is checked against the defaults.

## Writing an option

Subclass `ButtonOption` for a button, or `BaseOption` for any other widget. The option builds and owns its widget and reaches the field through `self.wrapped_widget`.

```python
from qtpy import QtWidgets
from uitk import ButtonOption

class CopyOption(ButtonOption):
    def __init__(self, wrapped_widget=None):
        super().__init__(
            wrapped_widget=wrapped_widget,
            icon="copy",
            tooltip="Copy the value",
            callback=self.copy,
        )

    def copy(self):
        QtWidgets.QApplication.clipboard().setText(self.wrapped_widget.text())

line_edit.option_box.add_option(CopyOption(line_edit))
```

A `BaseOption` subclass overrides `create_widget()` to build its widget, `setup_widget()` to wire it, and `on_wrap(option_box, container)` to act once it is placed. One with state of its own implements the default hooks above.

## Links

- [Widgets](widgets.md): the widgets the options sit on, and `.menu`, the other thing every widget wears
- [Features](features.md#inputs-that-behave): what the option box gives a panel, in a line each
- Source: [`uitk/widgets/optionBox/`](../../uitk/widgets/optionBox/)
