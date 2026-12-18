# !/usr/bin/python
# coding=utf-8
"""Saved state, presets and recent values, icons, cursors, shortcuts, live preview, fields bound to a document,
background tasks, cancel.

- ``SettingsManager``, ``StateManager``, ``ValueManager``: settings in QSettings, each widget's saved value,
  and one way to read and write any widget's value.
- ``PresetManager``: named presets of a panel's widgets, kept as JSON files, with their picker and migrations.
- ``RecentValuesStore``, ``PanelRenames``: a field's recent and pinned values, and a renamed panel's saved
  values carried over.
- ``IconManager``, ``IconMap``, ``CursorManager``: themed SVG icons, which drawing an icon name shows, and
  every cursor change.
- ``ShortcutManager``, ``GlobalShortcut``: keyboard shortcuts for any widget.
- ``ModelBinding``, ``ColorModel``, ``WidgetSpec``, ``FieldVisibility``: widgets kept in step with a model, a
  shared color, a row declared as data, and which fields each mode shows.
- ``BackgroundTask``, ``CancelManager``, ``PreviewController``: work off the UI thread, canceling a long slot,
  and a live preview bound to a panel.
- ``WindowAutoHide``, ``WindowHeight``, ``ResetGesture``: a floating window that hides once left, a window
  that follows its content's height, and the click grammar of Restore Defaults.
- ``RegistryManager``, ``OptionalPackageManager``, ``ToolOffer``, ``HostExitGuard``: the file registries the
  Switchboard discovers from, optional packages and programs provisioned on demand, and a host's clean exit.
"""
