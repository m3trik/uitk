# !/usr/bin/python
# coding=utf-8
import math
from typing import Dict, Union
from qtpy import QtCore, QtGui, QtWidgets
from uitk.widgets.mixins.attributes import AttributesMixin
from uitk.widgets.mixins.feedback import FeedbackMixin
from uitk.widgets.mixins.menu_mixin import MenuMixin
from uitk.widgets.mixins.option_box_mixin import OptionBoxMixin
from uitk.widgets.mixins.spin_box_display import CompactFieldMixin
from uitk.widgets.mixins.spin_box_display import PrefixColumnMixin
from uitk.widgets.mixins.spin_box_display import SpinBoxTextColorMixin
from uitk.widgets.mixins.wheel_step import SpinBoxAdjustingMixin
from uitk.widgets.mixins.wheel_step import WheelStepMixin


class SpinBox(
    WheelStepMixin,
    SpinBoxAdjustingMixin,
    FeedbackMixin,
    SpinBoxTextColorMixin,
    PrefixColumnMixin,
    CompactFieldMixin,
    QtWidgets.QDoubleSpinBox,
    MenuMixin,
    OptionBoxMixin,
    AttributesMixin,
):
    """Unified SpinBox that supports both integer and float behavior, plus custom display values.

    Features:
    - Custom value-to-text mapping (e.g. -1 -> "Auto")
    - Modifier-driven wheel stepping, gated to the drawn value so a
      stretched field does not eat a panel's scroll (see
      :class:`uitk.widgets.mixins.wheel_step.WheelStepMixin`)
    - ``adjusting`` for a debounced slot (``widget.debounce``): the slot
      waits while a mouse button is held on the box or a typed edit is
      uncommitted (see
      :class:`uitk.widgets.mixins.wheel_step.SpinBoxAdjustingMixin`)
    - Tab-aligned prefix label that collapses on a narrow field (see
      :class:`uitk.widgets.mixins.spin_box_display.PrefixColumnMixin`)
    - ``compact``, the look of a panel's row (see
      :class:`uitk.widgets.mixins.spin_box_display.CompactFieldMixin`)
    - Themed HUD feedback popup (see
      :class:`uitk.widgets.mixins.feedback.FeedbackMixin`)
    - Lazy float/int behavior (using decimals): ``value()`` and ``valueChanged``
      give an int at 0 decimals
    """

    #: Tells what :meth:`value` answers. Qt's own signal of this name, which it hides
    #: from Python, tells a float at 0 decimals too.
    valueChanged = QtCore.Signal(object)

    # Qt Designer widget-box entry. ``s`` matches the ecosystem's spin-box
    # naming (s000, s001 ...) so a dropped box needs no rename.
    designer_spec = {"icon": "font_size", "object_name": "s"}

    # Class-level menu defaults
    _menu_defaults = {"hide_on_leave": True}

    def __init__(self, parent=None, **kwargs):
        QtWidgets.QDoubleSpinBox.__init__(self, parent)

        self._custom_display_map: Dict[float, str] = {}
        self._custom_value_map: Dict[str, float] = {}

        # By its signature: ``super().valueChanged`` is this class's again.
        QtCore.QObject.connect(
            self, QtCore.SIGNAL("valueChanged(double)"), self._tell_value
        )

        # Default behavior: behave like QSpinBox (0 decimals) if no kwargs suggest otherwise
        if "decimals" not in kwargs:
            self.setDecimals(0)

        self.setProperty("class", self.__class__.__name__)
        self.set_attributes(**kwargs)

    def _tell_value(self, _value: float) -> None:
        """Hand Qt's word of a change on, with the number as this class gives it."""
        self.valueChanged.emit(self.value())

    def value(self) -> Union[float, int]:
        """Return integer if decimals is 0, else float."""
        val = super().value()
        if self.decimals() == 0:
            return int(val)
        return val

    def setCustomDisplayValues(self, *args):
        """Set a mapping of values to custom display strings.

        Examples:
            setCustomDisplayValues({-1: "Auto"})
            setCustomDisplayValues(-1, "Auto")
        """
        if len(args) == 1 and isinstance(args[0], dict):
            mapping = args[0]
        elif len(args) == 2:
            mapping = {args[0]: args[1]}
        else:
            raise ValueError("setCustomDisplayValues expects a dict or (value, label)")

        self._custom_display_map = {float(k): v for k, v in mapping.items()}
        self._custom_value_map = {v: float(k) for k, v in mapping.items()}
        self.update()

    def textFromValue(self, value: float) -> str:
        """Format the text displayed in the spin box."""
        # Check custom mapping first
        for custom_val, custom_text in self._custom_display_map.items():
            if abs(value - custom_val) < 1e-9:  # Float comparison
                return custom_text

        # Standard formatting (remove trailing zeros/decimal if integer-like)
        return self._number_text(value)

    def valueFromText(self, text: str) -> float:
        """Convert text back to value."""
        if text in self._custom_value_map:
            return self._custom_value_map[text]
        return super().valueFromText(text)

    def validate(self, text: str, pos: int) -> object:
        """Validate input, allowing custom display strings."""
        if text in self._custom_value_map:
            return (QtGui.QValidator.Acceptable, text, pos)

        # Allow partial matches for custom strings
        for custom_text in self._custom_value_map:
            if custom_text.startswith(text):
                return (QtGui.QValidator.Intermediate, text, pos)

        return super().validate(text, pos)

    def stepBy(self, steps: int) -> None:
        """Step by the given number of steps, snapping to the step-size grid.

        When the current value is off-grid (e.g. after being clamped to a
        min/max that isn't a multiple of the step size), the first step snaps
        to the nearest grid-aligned value in the stepping direction instead of
        blindly adding the step size to the off-grid value.
        """
        self._take_typed()
        step = self.singleStep()
        if step <= 0:
            return super().stepBy(steps)

        value = QtWidgets.QDoubleSpinBox.value(self)
        grid_pos = value / step
        rounded_grid_pos = round(grid_pos)
        on_grid = abs(grid_pos - rounded_grid_pos) < 1e-9

        if on_grid:
            new_value = (rounded_grid_pos + steps) * step
        elif steps > 0:
            new_value = (math.ceil(grid_pos) + steps - 1) * step
        else:
            new_value = (math.floor(grid_pos) + steps + 1) * step

        new_value = round(new_value, self.decimals())
        new_value = max(self.minimum(), min(self.maximum(), new_value))
        self.setValue(new_value)
