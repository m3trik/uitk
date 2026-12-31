# !/usr/bin/python
# coding=utf-8
"""Unit tests for TransformSpinBox: a number field that takes its label, its step and
its value from the transform channel it holds.

How a form loads the channel is ``test_designer_plugin.py``'s.

Run standalone: python -m pytest tests/test_transform_spin_box.py -v
"""

import unittest

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtWidgets  # noqa: E402

from uitk.widgets.transform_spin_box import TransformSpinBox  # noqa: E402


class TestTransformSpinBox(QtBaseTestCase):
    def _field(self, **kwargs):
        return self.track_widget(TransformSpinBox(**kwargs))

    def test_a_channel_starts_at_the_value_that_changes_nothing(self):
        for kind, step, value in (
            ("Translate", 1.0, 0.0),
            ("Rotate", 1.0, 0.0),
            ("Scale", 0.1, 1.0),
        ):
            for axis in "XYZ":
                with self.subTest(channel=f"{kind} {axis}"):
                    field = self._field(setChannel=f"{kind} {axis}")
                    self.assertEqual(field.property("channel"), f"{kind} {axis}")
                    self.assertEqual(field.prefix(), f"{kind} {axis}:\t")
                    self.assertEqual(field.singleStep(), step)
                    self.assertEqual(field.value(), value)

    def test_another_channel_takes_its_own_where_nothing_was_stated(self):
        field = self._field(setChannel="Scale X")
        field.setFixedWidth(60)  # the label is shown cut short
        field.show()
        field.setChannel("Rotate Y")
        self.assertEqual(field.prefix_label(), "Rotate Y:")
        self.assertEqual((field.singleStep(), field.value()), (1.0, 0.0))

    def test_what_was_stated_stays(self):
        """Whichever comes first: Qt Designer writes a class's own properties last."""
        stated = {"setValue": 2.5, "setSingleStep": 0.5, "setPrefix": "Grow:"}
        for order in (["setChannel", *stated], [*stated, "setChannel"]):
            with self.subTest(order=order):
                field = self._field()
                for setter in order:
                    getattr(field, setter)(stated.get(setter, "Scale X"))
                self.assertEqual(field.prefix(), "Grow:\t")
                self.assertEqual((field.singleStep(), field.value()), (0.5, 2.5))
                field.setChannel("Translate X")
                self.assertEqual(field.prefix(), "Grow:\t")
                self.assertEqual((field.singleStep(), field.value()), (0.5, 2.5))

    def test_a_label_composed_by_hand_stays(self):
        """One set past ``setPrefix``, as ``QUiLoader`` sets it."""
        field = self._field()
        QtWidgets.QDoubleSpinBox.setPrefix(field, "Grow   ")
        field.setChannel("Scale X")
        self.assertEqual(field.prefix(), "Grow   ")

    def test_a_form_saved_and_loaded_again_keeps_it(self):
        try:
            from qtpy.QtDesigner import QFormBuilder
            from qtpy.QtUiTools import QUiLoader
        except ImportError as error:
            self.skipTest(f"no form builder here: {error}")
        form = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(form)
        for name, kwargs in (
            ("stated", {"setValue": 2.5, "setSingleStep": 0.5, "setPrefix": "Grow:"}),
            ("plain", {}),
        ):
            field = TransformSpinBox(form, setChannel="Scale X", **kwargs)
            field.setObjectName(name)
            layout.addWidget(field)

        file = QtCore.QBuffer()
        file.open(QtCore.QIODevice.ReadWrite)
        QFormBuilder().save(file, form)
        file.seek(0)
        loader = QUiLoader()
        loader.registerCustomWidget(TransformSpinBox)
        again = self.track_widget(loader.load(file))
        for name, label, step, value in (
            ("stated", "Grow:", 0.5, 2.5),
            ("plain", "Scale X:", 0.1, 1.0),
        ):
            with self.subTest(field=name):
                field = again.findChild(TransformSpinBox, name)
                self.assertEqual(field.property("channel"), "Scale X")
                self.assertEqual(field.prefix_label(), label)
                self.assertEqual((field.singleStep(), field.value()), (step, value))

    def test_it_is_one_compact_row_open_to_any_amount(self):
        field = self._field()
        self.assertEqual((field.minimumHeight(), field.maximumHeight()), (19, 19))
        self.assertEqual(
            field.buttonSymbols(), QtWidgets.QAbstractSpinBox.NoButtons
        )
        self.assertEqual(field.decimals(), 5)
        self.assertEqual((field.minimum(), field.maximum()), (-999999999, 999999999))

    def test_what_is_not_a_channel_is_refused(self):
        field = self._field(setChannel="Rotate Y")
        for name in ("", "Rotate", "Shear X", "Rotate W", "rotateY"):
            with self.subTest(channel=name), self.assertRaisesRegex(ValueError, "channel"):
                field.setChannel(name)
        self.assertEqual(field.prefix(), "Rotate Y:\t")


if __name__ == "__main__":
    unittest.main()
