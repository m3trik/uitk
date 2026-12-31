# !/usr/bin/python
# coding=utf-8
"""Mixins: behavior widget classes inherit; services they use (settings, state, icons, presets) are
``uitk.managers``.

- ``AttributesMixin``, ``ConvertMixin``: set any property, method or signal by keyword, and convert common Qt
  values.
- ``MenuMixin``, ``OptionBoxMixin``: a widget's own menu, and its option box.
- ``TooltipMixin``, ``FeedbackMixin``, ``TextValidationMixin``: tooltips, a passing HUD message, and a refused
  field's red state.
- ``RichText``, ``TextOverlay``: rich text and text drawn over a widget.
- ``IconStates``, ``SwitchLook``, ``ItemFormatMixin``: a button's icon per state, an icon switch's checked
  and unchecked look, and the format item views share.
- ``WheelStepMixin``, ``SpinBoxTextColorMixin``, ``PrefixColumnMixin``, ``CompactFieldMixin``: the spin
  boxes' wheel steps and display.
- ``DialogCardMixin``: the rounded card a message box and an input dialog are.
- ``ShortcutGuardMixin``, ``SizeGripMixin``: an editing chord kept with the field being typed in, and a size
  grip on any widget.
"""
