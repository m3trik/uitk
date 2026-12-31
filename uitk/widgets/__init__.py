# !/usr/bin/python
# coding=utf-8
"""The widgets, ``MainWindow`` (the wrapper every UI gets), window shells, item delegates, a script console fed
by ``logging``.

- **Inputs**: ``CheckBox``, ``ComboBox``, ``LineEdit``, ``SpinBox``, ``DoubleSpinBox``, ``Slider``, ``GradientSlider``,
  ``TextEdit``, ``ColorSwatch``, ``PushButton``, ``MenuButton``; :mod:`.optionBox` puts action buttons beside any of them.
- **Windows and panels**: ``MainWindow``, ``WindowPanel``, ``FormPanel``, ``FormRows``, ``Header``, ``Footer``,
  ``Region``, ``CollapsableGroup``, ``LogPane``, ``ToolBox``, ``MessageBox``, ``InputDialog``,
  ``TextViewBox``.
- **Menus**: ``Menu``, ``ContextMenu``, ``EmbeddedMenuWidget``, ``AttributeWindow``; :mod:`.marking_menu`.
- **Views**: ``TreeWidget``, ``TableWidget`` (``TableActions``, ``ColumnConfig``, ``RowTags``,
  ``OverflowIndicator``), ``ExpandableList``, ``WidgetComboBox``, ``ImageView``, ``CompareView``; :mod:`.sequencer`.
- **Output**: ``ScriptOutput``, ``TextEditLogHandler``, ``ProgressBar``, ``ShortcutOverlay``.
- **Their parts**: :mod:`.editors` (the bundled editors), :mod:`.mixins`, :mod:`.delegates`, :mod:`.popup`, and each
  composite's collaborators (:mod:`.menu_parts`, :mod:`.table_widget_parts`, :mod:`.widget_combo_box_parts`).

Every class is reached from the root: ``from uitk import ComboBox``.
"""

# Lazy-loaded via parent package - no explicit imports needed
