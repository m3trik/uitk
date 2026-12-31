# !/usr/bin/python
# coding=utf-8
from qtpy import QtCore
from uitk.widgets.doubleSpinBox import DoubleSpinBox


class TransformSpinBox(DoubleSpinBox):
    """A panel's compact field for one channel of a transform, such as ``Translate X``.

    The channel gives the field its label, its step and the value that changes
    nothing. A form lists the channels it offers, each a field under a name of its
    own, and states only what differs (``decimals``, a range, a tooltip, a value)::

        <widget class="TransformSpinBox" name="s006">
         <property name="channel"><string notr="true">Scale X</string></property>
        </widget>

    What a form states stays, before the channel or after it. Before it, Qt's own
    value (0) and step (1) read as not stated: a Scale that is to start at 0 names its
    channel first. ``notr`` keeps the channel there, as a compiled form sets its
    translated strings last, and out of the translator's hands: it is a name.
    """

    designer_spec = {"icon": "font_size", "object_name": "s"}

    #: What a channel does -> its step, and the value that changes nothing.
    _KINDS = {"Translate": (1.0, 0.0), "Rotate": (1.0, 0.0), "Scale": (0.1, 1.0)}
    #: The same of a field with no channel yet: Qt's own.
    _NO_CHANNEL = (1.0, 0.0)

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent)
        self._channel = ""
        self.setCompact(True)
        self.setDecimals(5)
        self.setRange(-999999999, 999999999)
        self.set_attributes(**kwargs)

    def getChannel(self) -> str:
        """The channel's name, blank until one is set."""
        return self._channel

    def setChannel(self, name: str) -> None:
        """Make this the field of the channel *name*, at the value that changes nothing.

        A label, a step or a value that is neither Qt's own nor the last channel's was
        stated, and stays.

        Raises:
            ValueError: *name* is not Translate, Rotate or Scale with X, Y or Z.
        """
        kind, _, axis = name.partition(" ")
        if kind not in self._KINDS or axis not in ("X", "Y", "Z"):
            raise ValueError(f"no transform channel {name!r}: one is 'Translate X'")
        last = self._channel
        last_step, last_value = self._KINDS.get(last.partition(" ")[0], self._NO_CHANNEL)
        self._channel = name
        step, value = self._KINDS[kind]
        # The label alone: the prefix shown is cut short in a narrow field. One composed
        # by hand has no label of ours.
        if (self.prefix_label() or self.prefix()) == (f"{last}:" if last else ""):
            self.setPrefix(f"{name}:\t")
        if self.singleStep() == last_step:
            self.setSingleStep(step)
        if self.value() == last_value:
            self.setValue(value)

    channel = QtCore.Property(str, fget=getChannel, fset=setChannel)
