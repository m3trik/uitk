# !/usr/bin/python
# coding=utf-8
from qtpy import QtWidgets, QtCore


class ValueManager:
    """Flexible value getting/setting for most Qt widgets.

    This class provides a unified interface for getting and setting values
    across different widget types, handling their specific APIs automatically.

    Examples:
        # Get value from any widget
        current_value = ValueManager.get_value(widget)

        # Set value on any widget
        ValueManager.set_value(widget, value)

        # Get readable description
        info = ValueManager.get_widget_type_info(widget)
    """

    #: The readings :meth:`combo_value` knows. A combo's value means different
    #: things to different readers -- what persistence stores, what a rule
    #: conditions on, what a form reports -- so the reading is a parameter of
    #: the one reader rather than a third private copy of it.
    COMBO_READINGS = ("text", "index", "data")

    @staticmethod
    def combo_value(combo, by: str = "text", fallback: str = None):
        """A combo box's current value, read *by* one of :attr:`COMBO_READINGS`.

        Parameters:
            combo: A ``QComboBox`` (or subclass: uitk's rich-text ``ComboBox``
                answers through its own ``currentText`` / ``currentData``).
            by: ``"text"`` -- the visible label; ``"index"`` -- the row;
                ``"data"`` -- the current item's data.
            fallback: For ``by="data"`` only: the reading (``"text"`` or
                ``"index"``) used when the current item carries no data.
                ``None`` returns ``None`` for such an item.

        Returns:
            The value as read.

        Raises:
            ValueError: For an unknown reading, or a fallback that is not
                ``"text"`` / ``"index"``.
        """
        if by not in ValueManager.COMBO_READINGS:
            raise ValueError(
                f"combo_value: by={by!r}; expected one of {ValueManager.COMBO_READINGS}"
            )
        if fallback not in (None, "text", "index"):
            raise ValueError(
                f"combo_value: fallback={fallback!r}; expected 'text', 'index' or None"
            )
        if by == "text":
            return combo.currentText()
        if by == "index":
            return combo.currentIndex()
        data = combo.currentData()
        if data is None and fallback is not None:
            return ValueManager.combo_value(combo, fallback)
        return data

    @staticmethod
    def take_typed(widget) -> None:
        """Have a number field hold what is typed in it, entered or not: for an action
        that reads it and took no focus from it (a save, a linked field moving)."""
        if isinstance(widget, QtWidgets.QAbstractSpinBox):
            widget.interpretText()

    @staticmethod
    def get_value(widget):
        """Get the current value from a widget.

        Parameters:
            widget: Qt widget to get value from

        Returns:
            The current value of the widget, or None if unsupported
        """
        # A widget whose value no Qt accessor below can express (a check
        # list's checked set) answers for itself. Distinct names because
        # ``value`` / ``setValue`` read as numeric to the branches below.
        if callable(getattr(widget, "state_value", None)):
            return widget.state_value()
        if hasattr(widget, "value") and callable(widget.value):
            return widget.value()
        elif isinstance(widget, QtWidgets.QAbstractButton):
            # A button is an action/toggle, not a text field: persist only a
            # checkable button's checked state. A plain action button's label is
            # static .ui content — saving it would replay a stale label over a
            # renamed button (e.g. a launcher whose .ui text changed). Must
            # precede the text branch (buttons inherit text()).
            return widget.isChecked() if widget.isCheckable() else None
        elif hasattr(widget, "text") and callable(widget.text):
            return widget.text()
        elif isinstance(widget, QtWidgets.QComboBox):
            return ValueManager.combo_value(widget, "text")
        elif hasattr(widget, "currentText") and callable(widget.currentText):
            return widget.currentText()
        elif hasattr(widget, "currentIndex") and callable(widget.currentIndex):
            return widget.currentIndex()
        elif hasattr(widget, "isChecked") and callable(widget.isChecked):
            return widget.isChecked()
        elif hasattr(widget, "checkState") and callable(widget.checkState):
            return widget.checkState()
        elif hasattr(widget, "toPlainText") and callable(widget.toPlainText):
            return widget.toPlainText()
        else:
            return None

    @staticmethod
    def set_value(widget, value, block_signals=False) -> bool:
        """Set a value on a widget.

        Parameters:
            widget: Qt widget to set value on
            value: Value to set
            block_signals: Whether to block signals during value setting

        Returns:
            False when the widget refused *value* and kept its own (text a
            number field can't read, an index past its items, a widget with
            no setter for it); True otherwise -- including a plain push
            button, which by design never takes a stored label.
        """
        if block_signals:
            widget.blockSignals(True)

        try:
            # The get_value protocol's write half.
            if callable(getattr(widget, "set_state_value", None)):
                return widget.set_state_value(value) is not False
            # Handle different widget types with proper value conversion
            if hasattr(widget, "setValue") and callable(widget.setValue):
                # Numeric widgets (QSpinBox, QDoubleSpinBox, QSlider, etc.).
                # _set_numeric_value leaves the widget unchanged on an
                # unparseable value — never reset to minimum().
                return ValueManager._set_numeric_value(widget, value)

            elif isinstance(widget, QtWidgets.QAbstractButton):
                # A button is an action/toggle, not a text field (symmetric with
                # get_value): apply a checkable button's checked state, but never
                # write a stored label over a plain action button — its text is
                # static .ui content, so restoring a stale value would undo a .ui
                # rename (and it keeps icon-only option buttons icon-only). Must
                # precede the setText branch (buttons inherit setText).
                if widget.isCheckable():
                    return ValueManager._set_boolean_value(widget, value)
                return True  # no-op by design — preserve the .ui-defined label

            elif hasattr(widget, "setPlainText") and callable(widget.setPlainText):
                # QTextEdit, QPlainTextEdit — must precede setText: QTextEdit
                # has both, and setText interprets rich text (a literal
                # "<b>x</b>" would lose its tags on the next toPlainText read).
                widget.setPlainText(str(value))

            elif hasattr(widget, "setText") and callable(widget.setText):
                # Text-capable non-button widgets (QLineEdit, QLabel, ...).
                widget.setText(str(value))

            elif hasattr(widget, "setCurrentText") and callable(widget.setCurrentText):
                # QComboBox with text setting
                widget.setCurrentText(str(value))

            elif hasattr(widget, "setCurrentIndex") and callable(
                widget.setCurrentIndex
            ):
                # QComboBox with index setting, QTabWidget, etc.
                if not (
                    isinstance(value, int)
                    and 0 <= value < getattr(widget, "count", lambda: float("inf"))()
                ):
                    return False
                widget.setCurrentIndex(value)

            elif hasattr(widget, "setChecked") and callable(widget.setChecked):
                # Checkable non-button widgets (e.g. checkable QGroupBox).
                # Checkable QAbstractButtons are handled by the earlier branch
                # (before setText); this catches setChecked holders that aren't
                # QAbstractButtons and so have no setText to shadow them.
                return ValueManager._set_boolean_value(widget, value)

            elif hasattr(widget, "setCheckState") and callable(widget.setCheckState):
                # QCheckBox with tri-state
                if isinstance(value, int):
                    widget.setCheckState(QtCore.Qt.CheckState(value))
                else:
                    widget.setCheckState(
                        QtCore.Qt.CheckState.Checked
                        if bool(value)
                        else QtCore.Qt.CheckState.Unchecked
                    )

            else:
                return False
            return True

        finally:
            if block_signals:
                widget.blockSignals(False)

    @staticmethod
    def get_widget_type_info(widget):
        """Get information about widget type for display purposes.

        Parameters:
            widget: Qt widget to analyze

        Returns:
            str: Human-readable description of the widget and its value
        """
        widget_type = widget.__class__.__name__
        value = ValueManager.get_value(widget)

        # Create a readable description
        if isinstance(
            widget, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)
        ):
            return f"Text: {str(value)[:50]}{'...' if len(str(value)) > 50 else ''}"
        elif isinstance(widget, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
            return f"Number: {value}"
        elif isinstance(widget, QtWidgets.QComboBox):
            return f"Selection: {value}"
        elif isinstance(widget, (QtWidgets.QCheckBox, QtWidgets.QPushButton)):
            if hasattr(widget, "isChecked"):
                return f"Checked: {value}"
            return f"Button: {widget.text()}"
        else:
            return f"{widget_type}: {value}"

    @staticmethod
    def is_supported_widget(widget):
        """Check if a widget type is supported for value operations.

        Answers for :meth:`get_value` / :meth:`set_value` as they actually
        behave. It used to name four leaf types where those two dispatch on a
        BASE — so it denied a checkable ``QGroupBox`` (which
        ``test_checkable_qgroupbox`` proves round-trips), a ``QDial`` /
        ``QScrollBar``, and a ``QToolButton``, and a caller gating on it would
        have refused writes that work.

        Parameters:
            widget: Qt widget to check

        Returns:
            bool: True if widget is supported, False otherwise
        """
        supported_types = (
            QtWidgets.QLineEdit,
            QtWidgets.QTextEdit,
            QtWidgets.QPlainTextEdit,
            QtWidgets.QSpinBox,
            QtWidgets.QDoubleSpinBox,
            QtWidgets.QComboBox,
            QtWidgets.QAbstractButton,  # check / radio / push / tool
            QtWidgets.QAbstractSlider,  # slider / dial / scroll bar
            QtWidgets.QGroupBox,  # checkable groups
        )
        return isinstance(widget, supported_types) or callable(
            getattr(widget, "state_value", None)
        )

    @staticmethod
    def get_value_by_signal(widget, signal_name):
        """Get widget value based on its primary signal type.

        This method provides compatibility with signal-based systems like StateManager.

        Parameters:
            widget: Qt widget to get value from
            signal_name: Signal name that indicates the value type

        Returns:
            The current value based on signal type, or None if unsupported
        """
        signal_getters = {
            # QTextEdit/QPlainTextEdit map to textChanged but have no text();
            # fall back to toPlainText() so their state is readable at all.
            "textChanged": lambda w: (
                w.text()
                if hasattr(w, "text")
                else w.toPlainText()
                if hasattr(w, "toPlainText")
                else None
            ),
            "valueChanged": lambda w: w.value() if hasattr(w, "value") else None,
            "currentIndexChanged": lambda w: (
                ValueManager.combo_value(w, "index")
                if hasattr(w, "currentIndex")
                else None
            ),
            "toggled": lambda w: w.isChecked() if hasattr(w, "isChecked") else None,
            "stateChanged": lambda w: (
                w.checkState() if hasattr(w, "checkState") else None
            ),
        }

        getter = signal_getters.get(signal_name)
        return getter(widget) if getter else ValueManager.get_value(widget)

    @staticmethod
    def set_value_by_signal(widget, value, signal_name, block_signals=False) -> bool:
        """Set widget value based on its primary signal type.

        This method provides compatibility with signal-based systems like StateManager.

        Parameters:
            widget: Qt widget to set value on
            value: Value to set
            signal_name: Signal name that indicates the value type
            block_signals: Whether to block signals during value setting

        Returns:
            False when the widget refused *value* and kept its own (see
            :meth:`set_value`); True when it was written.
        """
        if block_signals:
            widget.blockSignals(True)

        try:
            # Each answers False for a value it refused; Qt's own setters
            # answer None, which is a write.
            signal_setters = {
                # setPlainText is preferred where it exists (QTextEdit has
                # BOTH, but its setText interprets rich text — "<b>x</b>"
                # would restore with the tags stripped).
                "textChanged": lambda w, v: (
                    w.setPlainText(str(v))
                    if hasattr(w, "setPlainText")
                    else w.setText(str(v))
                    if hasattr(w, "setText")
                    else False
                ),
                "valueChanged": lambda w, v: (
                    ValueManager._set_numeric_value(w, v)
                    if hasattr(w, "setValue")
                    else False
                ),
                "currentIndexChanged": lambda w, v: (
                    ValueManager._set_index_value(w, v)
                    if hasattr(w, "setCurrentIndex")
                    else False
                ),
                "toggled": lambda w, v: (
                    ValueManager._set_boolean_value(w, v)
                    if hasattr(w, "setChecked")
                    else False
                ),
                "stateChanged": lambda w, v: (
                    ValueManager._set_check_state(w, v)
                    if hasattr(w, "setCheckState")
                    else False
                ),
            }

            setter = signal_setters.get(signal_name)
            if setter:
                # Special handling for QComboBox to prevent out-of-range errors
                if (
                    isinstance(widget, QtWidgets.QComboBox)
                    and signal_name == "currentIndexChanged"
                    and (not isinstance(value, int) or value >= widget.count())
                ):
                    return False
                return setter(widget, value) is not False
            # Fallback to direct value setting
            return ValueManager.set_value(
                widget, value, block_signals=False
            )  # Already blocking

        finally:
            if block_signals:
                widget.blockSignals(False)

    @staticmethod
    def _set_numeric_value(widget, value) -> bool:
        """Set a numeric value (string numbers too); False when *value* isn't one.

        The widget keeps its current value on a refusal.
        """
        try:
            if isinstance(widget, QtWidgets.QDoubleSpinBox):
                widget.setValue(float(value))
            else:
                widget.setValue(int(float(value)))  # Handle string numbers
        except (ValueError, TypeError):
            return False  # the widget keeps its current value
        return True

    @staticmethod
    def _set_index_value(widget, value) -> bool:
        """Select row *value*; False when it isn't an index of the widget's items."""
        try:
            index = int(value)
            if not (hasattr(widget, "count") and 0 <= index < widget.count()):
                return False
            widget.setCurrentIndex(index)
        except (ValueError, TypeError):
            return False
        return True

    @staticmethod
    def _set_boolean_value(widget, value) -> bool:
        """Set a checked state (``"true"``/``"1"``/``"yes"``/``"on"`` read as
        checked); False when the widget refused it."""
        try:
            if isinstance(value, str):
                widget.setChecked(value.lower() in ["true", "1", "yes", "on"])
            else:
                widget.setChecked(bool(value))
        except Exception:
            return False
        return True

    @staticmethod
    def _set_check_state(widget, value) -> bool:
        """Set a check state (an int is a ``Qt.CheckState``); False when refused."""
        try:
            if isinstance(value, int):
                widget.setCheckState(QtCore.Qt.CheckState(value))
            else:
                state = (
                    QtCore.Qt.CheckState.Checked
                    if bool(value)
                    else QtCore.Qt.CheckState.Unchecked
                )
                widget.setCheckState(state)
        except (ValueError, TypeError):
            return False
        return True


# -----------------------------------------------------------------------------

if __name__ == "__main__":
    """Test the WidgetValueManager functionality."""
    import sys

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    # Test different widget types
    widgets = [
        QtWidgets.QLineEdit("Hello"),
        QtWidgets.QSpinBox(),
        QtWidgets.QComboBox(),
        QtWidgets.QCheckBox("Check me"),
    ]

    # Set some test values
    widgets[1].setValue(42)
    widgets[2].addItems(["A", "B", "C"])
    widgets[2].setCurrentText("B")
    widgets[3].setChecked(True)

    # Test getting values and info
    for widget in widgets:
        value = ValueManager.get_value(widget)
        info = ValueManager.get_widget_type_info(widget)
        supported = ValueManager.is_supported_widget(widget)
        print(f"{widget.__class__.__name__}: {value} | {info} | Supported: {supported}")

    print("WidgetValueManager test complete!")


# -----------------------------------------------------------------------------
# Notes
# -----------------------------------------------------------------------------

"""
This utility class provides a consistent interface for working with widget values
across the uitk package. It consolidates value management logic that was previously
duplicated across multiple classes.

Used by:
- StateManager: For widget state persistence
- OptionBox pin values: For saving/restoring widget values  
- Settings persistence: For form value management
- Value validation: For input handling
- Widget testing frameworks: For automated testing

Features:
- Direct widget value getting/setting
- Signal-based value operations (for compatibility with existing systems)
- Automatic type conversion and bounds checking
- Signal blocking support for programmatic changes
- Comprehensive error handling

The class is designed to be extended easily by adding new widget type
support in the get_value and set_value methods.

Consolidation Notes:
- Replaces duplicate value logic from StateManager
- Provides both direct and signal-based APIs for maximum compatibility
- Centralizes widget value operations for consistency across the codebase
"""
