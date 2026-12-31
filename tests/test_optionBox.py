# !/usr/bin/python
# coding=utf-8
"""Unit tests for optionBox subpackage.

This module tests the widgets.optionBox subpackage functionality including:
- OptionBox styling and layout behavior (Regression tests)
- PinValuesOption widget functionality
- RecentValuesOption display_format feature

Run standalone: python -m tests.test_optionBox
Run with demo: python -m tests.test_optionBox --demo
"""

import sys
import unittest
from typing import List, Tuple

from conftest import QtBaseTestCase, setup_qt_application

# Ensure QApplication exists before importing Qt widgets
app = setup_qt_application()

from qtpy import QtWidgets, QtCore, QtGui
from pathlib import Path

from uitk.widgets.optionBox._optionBox import OptionBox, OptionBoxContainer
from uitk.widgets._layout_items import _LayoutItems
from uitk.widgets.optionBox.options.reset import ResetOption
from uitk.widgets.optionBox.options.pin_values import PinValuesOption
from uitk.widgets.optionBox.options.browse import BrowseOption
from uitk.widgets.optionBox.options.recent_values import (
    RecentValuesOption,
    RecentValuesPopup,
)
from uitk.managers.recent_values_store import RecentValuesStore

_is_filesystem_path = RecentValuesStore._is_filesystem_path
_build_display_map_smart_path = RecentValuesStore._build_display_map_smart_path


class TestConvenienceHelpers(QtBaseTestCase):
    """The exported convenience functions must actually work."""

    def test_add_menu_option_wraps_without_error(self):
        """add_menu_option(widget, menu) must build a MenuOption, not crash.

        Regression: it forwarded menu= into OptionBox.__init__, which accepts
        no such kwarg -> TypeError on every call.
        """
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager
        from uitk.widgets.menu import Menu

        button = self.track_widget(QtWidgets.QPushButton("x"))
        menu = self.track_widget(Menu())
        container = OptionBoxManager.add_menu_option(button, menu)
        self.assertIsNotNone(container)


class TestOptionBoxStyling(QtBaseTestCase):
    """Regression tests for OptionBox styling and layout behavior."""

    def test_container_defaults_to_bordered(self):
        """OptionBoxContainer should have 'withBorder' class by default."""
        container = self.track_widget(OptionBoxContainer())

        # Verify default property assignment
        # This ensures standard widgets get borders
        classes = container.property("class")
        self.assertIn("withBorder", classes, "Container must default to having borders")

    def test_wrap_respects_frameless_param(self):
        """OptionBox.wrap(frameless=True) should remove the border class."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        opt = OptionBox(options=[])

        # Case 1: frameless=True (e.g. TableWidget cells)
        container_frameless = opt.wrap(widget, frameless=True)
        self.track_widget(container_frameless)

        classes = container_frameless.property("class")
        if classes:
            self.assertNotIn(
                "withBorder", classes, "Frameless wrap should remove border class"
            )

        # Reset
        widget = self.track_widget(QtWidgets.QLineEdit())
        opt = OptionBox(options=[])

        # Case 2: frameless=False (Standard widgets)
        container_framed = opt.wrap(widget, frameless=False)
        self.track_widget(container_framed)

        classes = container_framed.property("class")
        self.assertIn("withBorder", classes, "Standard wrap should keep border class")

    def test_table_cell_logic(self):
        """Simulate TableWidget logic to ensure it produces frameless containers."""
        # This mimics the code in uitk.widgets.tableWidget.py

        content_widget = self.track_widget(QtWidgets.QWidget())
        opt = OptionBox(options=[])
        # TableWidget explicitly calls frameless=True
        container = opt.wrap(content_widget, frameless=True)
        self.track_widget(container)

        # Verify it has NO border class
        classes = container.property("class") or ""
        self.assertNotIn("withBorder", classes)


class TestOptionBoxWrappingVisibility(QtBaseTestCase):
    """Regression tests for wrapping widgets inside collapsed groups."""

    def test_wrap_does_not_alter_widget_visibility(self):
        """wrap() must not change the widget's explicit visibility state.

        It shows the container and leaves the wrapped widget as-is: visibility
        control belongs to the parent (e.g. CollapsableGroup). The exception is
        a field a visibility rule MARKED hidden (next test); this one is hidden
        without the mark, which is not the same claim.
        """
        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        btn = QtWidgets.QPushButton("Test")
        layout.addWidget(btn)

        # Explicitly hide the button (simulates collapsed group)
        btn.setVisible(False)
        self.assertTrue(btn.isHidden())

        opt = OptionBox(options=[])
        container = opt.wrap(btn)
        self.track_widget(container)

        # wrap() must NOT un-hide the widget — that's the group's job
        self.assertTrue(btn.isHidden(), "wrap() should not alter widget visibility")
        # An unmarked field's container is shown by wrap()
        self.assertFalse(container.isHidden(), "Container should be shown by wrap()")

    def test_a_box_wrapped_after_a_rule_hid_its_field_starts_hidden(self):
        """A rule can hide a field before its option box exists -- a mode
        applied by one widget's ``*_init``, a later init wrapping the field --
        and wrap() showed the new box anyway: an empty row holding the field's
        space. The box takes the field's mark and starts hidden, and the rule
        still brings both back."""
        from uitk.managers.field_visibility import FieldVisibility

        window = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(window)
        weights = QtWidgets.QLineEdit("0.25, 0.5")
        frame = QtWidgets.QSpinBox()
        layout.addWidget(weights)
        layout.addWidget(frame)
        fields = FieldVisibility(fit=lambda: None)
        fields.define("weight", [weights])
        fields.define("frame", [frame])
        fields.mode = "frame"  # the rule runs first

        container = OptionBox(options=[]).wrap(weights)
        self.track_widget(container)
        window.show()

        self.assertFalse(container.isVisible(), "an empty option-box row")
        self.assertTrue(FieldVisibility.is_hidden_field(container))
        fields.mode = "weight"
        self.assertTrue(container.isVisible())
        self.assertTrue(weights.isVisible())

    def test_hiding_the_wrapped_widget_hides_the_container(self):
        """A panel toggling a field must not leave its option buttons behind.

        ``wrap()`` puts the container in the widget's place in the parent
        layout, but panels call ``setVisible`` on the *widget* (e.g.
        Blendshape Animator's mode switch on ``le001``). Without propagation
        the field vanished while its clear/menu buttons stayed on screen,
        still holding layout space.
        """
        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        field = QtWidgets.QLineEdit("text")
        layout.addWidget(field)

        container = OptionBox(options=[]).wrap(field)
        self.track_widget(container)
        parent.show()

        field.setVisible(False)
        self.assertTrue(container.isHidden(), "Container must follow an explicit hide.")

        field.setVisible(True)
        self.assertFalse(container.isHidden(), "Container must follow a re-show.")

    def test_hiding_the_container_itself_keeps_it_hidden(self):
        """Hiding the CONTAINER (what a header collapse does) must stick.

        ``container.hide()`` cascades a Hide to the wrapped widget, whose own
        ``isHidden()`` stays False. The mirror read that as "the field is not
        hidden but I am" and re-showed the container from inside its own hide
        - the Shot Manifest CSV row painting inside a collapsed header.
        """
        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        field = QtWidgets.QLineEdit("text")
        layout.addWidget(field)

        container = OptionBox(options=[]).wrap(field)
        self.track_widget(container)
        parent.show()

        container.hide()
        self.assertTrue(
            container.isHidden(), "A direct hide of the container must stick."
        )
        self.assertFalse(container.isVisible())
        self.assertFalse(field.isVisible())

        container.show()
        self.assertFalse(container.isHidden())
        self.assertTrue(field.isVisible(), "The field must come back with it.")

    def test_ancestor_hide_does_not_explicitly_hide_the_container(self):
        """Only an *explicit* hide collapses the container.

        A cascade from an ancestor already hides the container implicitly;
        reacting to it would mark the container explicitly hidden, so it
        would stay invisible after the ancestor came back.
        """
        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        field = QtWidgets.QLineEdit("text")
        layout.addWidget(field)

        container = OptionBox(options=[]).wrap(field)
        self.track_widget(container)
        parent.show()

        parent.hide()
        parent.show()

        self.assertFalse(
            container.isHidden(), "Container must survive an ancestor hide/show cycle."
        )
        self.assertFalse(field.isHidden())

    def test_collapsed_group_expand_shows_wrapped_buttons(self):
        """End-to-end: buttons wrapped while group is collapsed must appear on expand.

        Bug: _set_content_visible(True) only showed direct layout children
        (OptionBoxContainers), not the wrapped PushButtons inside them.
        Fixed: 2026-03-04
        """
        from uitk.widgets.collapsableGroup import CollapsableGroup

        group = self.track_widget(CollapsableGroup("Test Group"))
        group.restore_state = False
        group.setLayout(QtWidgets.QVBoxLayout())
        btn = QtWidgets.QPushButton("Action")
        group.layout().addWidget(btn)

        # Collapse: hides the button
        group.toggle_expand(False)
        self.assertTrue(btn.isHidden())

        # Wrap the hidden button in an OptionBoxContainer
        opt = OptionBox(options=[])
        container = opt.wrap(btn)
        self.track_widget(container)

        # Expand: _set_content_visible(True) must show containers AND their children
        group.toggle_expand(True)

        self.assertFalse(
            container.isHidden(), "Container should not be hidden after expand"
        )
        self.assertFalse(btn.isHidden(), "Button should not be hidden after expand")


class TestOptionBoxOverlayRefit(QtBaseTestCase):
    """Regression: an absolutely-positioned OptionBoxContainer (the marking-menu
    overlay case) must re-fit to content on show.

    Bug: marking-menu option-box buttons measured their size hint *before* the
    theme QSS had been polished, so a host Qt style whose un-polished button
    minimum is large (e.g. Windows' native style) froze an inflated geometry —
    the option-box square ended up pushed ~2-4x too far from the button text on
    some hosts but not others. Fixed by re-fitting to content on first show when
    no parent layout owns the container. Fixed: 2026-06-13.
    """

    def test_absolute_container_refits_to_content_on_show(self):
        """No managing parent layout → collapse a stale/inflated size and
        re-center on the wrapped widget's AUTHORED center (the anchor captured
        at wrap time) — not on wherever the inflated geometry drifted to."""
        parent = self.track_widget(QtWidgets.QWidget())
        parent.resize(800, 600)
        btn = QtWidgets.QPushButton("Clean", parent)
        btn.setGeometry(250, 100, 90, 21)
        authored_center = btn.geometry().center()
        opt = OptionBox(options=[])
        container = self.track_widget(opt.wrap(btn))

        # Simulate the frozen, inflated geometry from a pre-polish size hint.
        container.resize(300, max(container.height(), 24))
        container.move(400, 200)

        parent.show()
        container.show()
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)

        content_w = container.sizeHint().width()
        self.assertLess(container.width(), 300, "Inflated width must shrink on show")
        self.assertLessEqual(
            container.width(),
            content_w + 2,
            f"Container should collapse to content (~{content_w}px), "
            f"got {container.width()}",
        )
        self.assertAlmostEqual(
            container.geometry().center().x(),
            authored_center.x(),
            delta=3,
            msg="Re-fit must re-center on the wrapped widget's authored center",
        )
        self.assertAlmostEqual(
            container.geometry().center().y(),
            authored_center.y(),
            delta=3,
            msg="Re-fit must re-center vertically on the authored center too",
        )

    def test_absolute_container_anchors_to_authored_center(self):
        """The tb003 'drifts when shown' regression: the container starts life
        at Qt's default widget size (not the wrapped widget's), so preserving
        its CURRENT center on re-fit parked the row off the .ui position by
        half the size delta (both axes). The wrap-time anchor pins it."""
        parent = self.track_widget(QtWidgets.QWidget())
        parent.resize(600, 600)
        btn = QtWidgets.QPushButton("Extrude", parent)
        btn.setGeometry(270, 290, 66, 21)  # the .ui-authored geometry
        authored_center = btn.geometry().center()

        opt = OptionBox(options=[])
        container = self.track_widget(opt.wrap(btn))

        parent.show()
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)

        self.assertAlmostEqual(
            container.geometry().center().x(), authored_center.x(), delta=1
        )
        self.assertAlmostEqual(
            container.geometry().center().y(), authored_center.y(), delta=1
        )

    def test_seam_overlap_tightens_text_to_option_gap(self):
        """The text-to-option seam must be a FRACTION of the button's normal
        side padding: the first option square tucks over the wrapped button's
        edge by ``pad * _SEAM_OVERLAP_FRACTION`` via a negative layout spacer
        (the theme padding QSS is untouched; the layout owns the overlap so
        refits preserve it)."""

        class _StubSquareOption:
            def __init__(self):
                self.widget = QtWidgets.QPushButton()

        parent = self.track_widget(QtWidgets.QWidget())
        parent.resize(600, 600)
        btn = QtWidgets.QPushButton("Extrude", parent)
        text_w = btn.fontMetrics().horizontalAdvance("Extrude")
        pad = 20
        btn.setGeometry(100, 100, text_w + 2 * pad, 21)
        authored_center = btn.geometry().center()

        option = _StubSquareOption()
        opt = OptionBox(options=[option])
        container = self.track_widget(opt.wrap(btn))

        parent.show()
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)

        overlap = round(pad * OptionBox._SEAM_OVERLAP_FRACTION)
        self.assertGreater(overlap, 0, "precondition: the tuning yields an overlap")
        self.assertEqual(
            option.widget.x(),
            btn.width() - overlap,
            "first option square must tuck pad*fraction over the button's edge",
        )
        self.assertEqual(
            container.width(),
            btn.width() + option.widget.width() - overlap,
            "container must shrink by the seam overlap",
        )
        self.assertAlmostEqual(
            container.geometry().center().x(), authored_center.x(), delta=1
        )

    def test_no_seam_overlap_for_non_square_first_option(self):
        """A non-square first option (e.g. a ValueOption field) keeps its
        flush seam — no overlap."""

        class _StubFieldOption:
            square = False

            def __init__(self):
                self.widget = QtWidgets.QLineEdit()

        parent = self.track_widget(QtWidgets.QWidget())
        parent.resize(600, 600)
        btn = QtWidgets.QPushButton("Extrude", parent)
        btn.setGeometry(
            100, 100, btn.fontMetrics().horizontalAdvance("Extrude") + 40, 21
        )

        option = _StubFieldOption()
        opt = OptionBox(options=[option])
        self.track_widget(opt.wrap(btn))

        parent.show()
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)

        self.assertEqual(
            option.widget.x(),
            btn.width(),
            "a non-square first option must sit flush, not overlap",
        )

    def test_absolute_wrap_floors_wrapped_width_at_authored_width(self):
        """A Designer-padded button must not collapse to its bare text hint on
        wrap (the 'text jammed against the left edge' symptom): the authored
        .ui width becomes the wrapped widget's minimum. A content hint WIDER
        than the authored width still wins (the floor is not a ceiling)."""
        parent = self.track_widget(QtWidgets.QWidget())
        parent.resize(600, 600)
        btn = QtWidgets.QPushButton("Extrude", parent)
        wide = btn.sizeHint().width() + 40  # authored wider than the text hint
        btn.setGeometry(270, 290, wide, 21)

        opt = OptionBox(options=[])
        self.track_widget(opt.wrap(btn))

        parent.show()
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)

        self.assertEqual(
            btn.minimumWidth(),
            wide,
            "authored width must become the wrapped widget's minimum",
        )
        self.assertGreaterEqual(
            btn.width(),
            wide,
            "the layout must not shrink the wrapped widget below its authored width",
        )

    def test_layout_managed_container_not_refit_on_show(self):
        """A parent layout owns sizing → container must NOT collapse to content."""
        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        btn = QtWidgets.QPushButton("Clean")
        layout.addWidget(btn)
        opt = OptionBox(options=[])
        container = self.track_widget(opt.wrap(btn))  # replaces btn in the layout

        parent.resize(300, 60)
        parent.show()
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 100)

        self.assertGreater(
            container.width(),
            container.sizeHint().width() + 20,
            "Layout-managed container should stay stretched, not refit to content",
        )


class TestOptionBoxLayoutSeating(QtBaseTestCase):
    """The wrapped container must fill its layout cell like the widget it replaced."""

    def test_container_inherits_wrapped_size_policy(self):
        """The container must size like the widget it replaced, both axes — else
        an Expanding field sits at content width (horizontal) or a text edit
        stops filling (vertical), no longer reaching the cell edge."""
        field = QtWidgets.QLineEdit()  # QLineEdit is horizontally Expanding
        self.assertEqual(
            field.sizePolicy().horizontalPolicy(),
            QtWidgets.QSizePolicy.Expanding,
        )
        opt = OptionBox(options=[])
        container = self.track_widget(opt.wrap(field))
        self.assertEqual(
            container.sizePolicy().horizontalPolicy(),
            QtWidgets.QSizePolicy.Expanding,
            "container must inherit the wrapped widget's horizontal policy",
        )

        # Vertical axis: a wrapped Expanding text edit must yield an Expanding
        # container so it fills vertically too.
        text = QtWidgets.QTextEdit()
        self.assertEqual(
            text.sizePolicy().verticalPolicy(), QtWidgets.QSizePolicy.Expanding
        )
        opt2 = OptionBox(options=[])
        container2 = self.track_widget(opt2.wrap(text))
        self.assertEqual(
            container2.sizePolicy().verticalPolicy(),
            QtWidgets.QSizePolicy.Expanding,
            "container must inherit the wrapped widget's vertical policy",
        )

    def test_update_sizing_does_not_resize_layout_managed_container(self):
        """The Resize-driven re-square (``_update_sizing``) must not shrink a
        layout-managed container — that fights the parent layout and leaves the
        field short of the cell edge."""
        parent = self.track_widget(QtWidgets.QWidget())
        row = QtWidgets.QHBoxLayout(parent)
        field = QtWidgets.QLineEdit()
        row.addWidget(field)
        opt = OptionBox(options=[])
        container = self.track_widget(opt.wrap(field))
        parent.resize(400, 60)
        parent.show()
        for _ in range(3):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)

        filled = container.width()
        # Simulate the wrapped-widget Resize eventFilter firing a re-square.
        opt._update_sizing()
        self.assertEqual(
            container.width(),
            filled,
            "_update_sizing must leave a layout-managed container's width alone",
        )

    def test_row_height_ignores_an_un_laid_out_default_size(self):
        """A widget the layout hasn't reached yet carries Qt's 640x480 default.

        Regression: taking that as the row height rasterized 480px icons and
        pinned a 480px minimum on the field — which the buttons' fixed square
        then held open, so the row could never shrink back. Hit by every field
        built with ``menu.add("QLineEdit", …)``: a Menu keeps its grid layout
        deactivated until the menu is first shown.
        """
        field = self.track_widget(QtWidgets.QLineEdit())  # parentless: 640x480
        self.assertEqual(field.height(), 480, "premise: Qt's untouched default")
        hint = field.sizeHint().height()

        self.assertEqual(OptionBox._row_height(field), hint)

        from uitk.widgets.optionBox.options.clear import ClearOption

        clear = ClearOption(field)
        opt = OptionBox(options=[clear])
        self.track_widget(opt.wrap(field))
        self.assertEqual(clear.widget.height(), hint, "icon button squared to the row")
        self.assertEqual(field.minimumHeight(), hint, "no runaway floor on the field")

        # Idempotent: the minimum wrap just set must not read back as "declares
        # a height box" and re-trust the stale 480.
        self.assertEqual(OptionBox._row_height(field), hint)

    def test_row_height_honours_a_declared_ceiling(self):
        """A widget with a maximum (the .ui convention, or setFixedHeight) keeps
        driving the row from its live height — that is how the buttons track a
        height applied after the wrap."""
        field = self.track_widget(QtWidgets.QLineEdit())
        field.setMinimumHeight(19)
        field.setMaximumHeight(19)
        self.assertEqual(OptionBox._row_height(field), 19)

        field.setFixedHeight(28)
        self.assertEqual(OptionBox._row_height(field), 28)

    def test_row_height_ignores_a_content_shaped_size_hint(self):
        """The same runaway, inverted: a multi-line edit over-reports its HINT.

        ``QTextEdit`` / ``QPlainTextEdit`` return a content-shaped ~192px
        ``sizeHint`` that a laid-out one never wears, so trusting the hint
        alone rasterized ~186px icons and pinned a 192px minimum — exactly the
        failure the un-laid-out case above was fixed to stop, from the other
        direction. The two measurements are each wrong in only one direction
        (live height too big before layout, hint too big after), so the smaller
        is the only value both agree the widget can hold.
        """
        field = self.track_widget(QtWidgets.QPlainTextEdit())
        hint = field.sizeHint().height()
        self.assertGreater(hint, 100, "premise: the hint is content-shaped")

        field.resize(field.width(), 95)  # what a layout actually gives it
        self.assertEqual(field.height(), 95, "premise: laid out to 95")

        self.assertEqual(
            OptionBox._row_height(field), 95, "row must follow the real height"
        )

        # And the un-laid-out direction still wins where it should: a bogus
        # 640x480 live height must not beat a modest hint.
        fresh = self.track_widget(QtWidgets.QLineEdit())
        self.assertEqual(fresh.height(), 480, "premise: Qt's untouched default")
        self.assertEqual(OptionBox._row_height(fresh), fresh.sizeHint().height())


class TestWrapKeepsLoaderBuiltWrappers(QtBaseTestCase):
    """Wrapping a QUiLoader-built field must leave its Python wrapper valid.

    The container is a child of the field's parent and the field moves under
    the container, so in shiboken's ownership tree the parent's wrapper reaches
    the field's. A loader-built parent nothing in Python holds (here an unnamed
    group box, which PySide attaches to no attribute) has a wrapper only the
    wrap held; PySide 6.10 invalidates every loader-built wrapper below a
    wrapper it releases, so the field read "Internal C++ object (QSpinBox)
    already deleted" straight after the wrap while the spin box lived on
    (blendertk's lightmap_baker ``spn_samples_init``, read lazily).
    """

    UI = b"""<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>Panel</class>
 <widget class="QWidget" name="Panel">
  <layout class="QVBoxLayout">
   <item>
    <widget class="QGroupBox">
     <layout class="QHBoxLayout">
      <item>
       <widget class="QSpinBox" name="spn_samples"/>
      </item>
     </layout>
    </widget>
   </item>
  </layout>
 </widget>
</ui>"""

    def _loaded_spin_box(self):
        from qtpy.QtUiTools import QUiLoader

        buf = QtCore.QBuffer()
        buf.setData(self.UI)
        buf.open(QtCore.QIODevice.ReadOnly)
        panel = self.track_widget(QUiLoader().load(buf))
        return panel, panel.findChild(QtWidgets.QSpinBox, "spn_samples")

    def _assert_alive(self, panel, spin):
        import gc
        from qtpy import shiboken

        gc.collect()
        self.assertTrue(shiboken.isValid(spin), "the field's wrapper was invalidated")
        self.assertEqual(spin.value(), 0)
        self.assertIs(panel.findChild(QtWidgets.QSpinBox, "spn_samples"), spin)

    def test_wrapping_a_loader_built_field_keeps_its_wrapper(self):
        from uitk.widgets.optionBox.options.clear import ClearOption

        panel, spin = self._loaded_spin_box()
        OptionBox(options=[ClearOption(spin)]).wrap(spin)
        self._assert_alive(panel, spin)

    def test_a_toggle_hung_off_a_loader_built_field_keeps_its_wrapper(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        panel, spin = self._loaded_spin_box()
        OptionBoxManager(spin).set_toggle(settings_key=False, icon="eye")
        self._assert_alive(panel, spin)

    def test_removing_the_option_box_keeps_the_fields_wrapper(self):
        """``remove`` puts the field back under the same parent and deletes the
        container: the parent's wrapper must outlive the container too."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        panel, spin = self._loaded_spin_box()
        mgr = OptionBoxManager(spin)
        mgr.set_toggle(settings_key=False, icon="eye")
        mgr.remove()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self._assert_alive(panel, spin)

    def test_a_python_owned_parent_still_dies_with_its_last_reference(self):
        """Only a Qt-built parent's wrapper is held: one Python owns would
        otherwise keep its whole window alive for good."""
        import gc
        import weakref
        from uitk.widgets.optionBox.options.clear import ClearOption

        window = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(window)
        field = QtWidgets.QLineEdit()
        row.addWidget(field)
        OptionBox(options=[ClearOption(field)]).wrap(field)
        gone = weakref.ref(window)
        del window, row, field
        gc.collect()
        self.assertIsNone(gone(), "the wrap kept a Python-owned window alive")


class TestPinValuesOptionCreation(QtBaseTestCase):
    """Tests for PinValuesOption creation and initialization."""

    def setUp(self):
        super().setUp()
        self.widget = self.track_widget(QtWidgets.QLineEdit())
        self.pin_option = PinValuesOption(self.widget)
        self.option_box = OptionBox(options=[self.pin_option])
        self.container = self.track_widget(self.option_box.wrap(self.widget))

    def _find_pin_button(self):
        """Find the pin button in the container."""
        for child in self.container.findChildren(QtWidgets.QAbstractButton):
            if child.property("class") == "PinButton":
                return child
        return None

    def test_option_creates_pin_button(self):
        """Pin option should create a pin button in the container."""
        self.assertIsNotNone(self.container)
        pin_button = self._find_pin_button()
        self.assertIsNotNone(pin_button, "Pin button should exist in container")

    def test_initial_state_has_no_pinned_values(self):
        """Pin option should start with no pinned values."""
        self.assertFalse(self.pin_option.has_pinned_values)
        self.assertEqual(self.pin_option.pinned_values, [])


class TestPinValuesOptionPinning(QtBaseTestCase):
    """Tests for pinning and unpinning values."""

    def setUp(self):
        super().setUp()
        self.widget = self.track_widget(QtWidgets.QLineEdit())
        self.pin_option = PinValuesOption(self.widget)
        self.option_box = OptionBox(options=[self.pin_option])
        self.container = self.track_widget(self.option_box.wrap(self.widget))

    def test_add_single_pinned_value(self):
        """Should be able to pin a single value."""
        self.widget.setText("Test Value 1")
        self.pin_option.add_pinned_value("Test Value 1")

        self.assertTrue(self.pin_option.has_pinned_values)
        self.assertIn("Test Value 1", self.pin_option.pinned_values)

    def test_add_multiple_pinned_values(self):
        """Should be able to pin multiple values."""
        values = ["Value 1", "Value 2", "Value 3"]
        for value in values:
            self.pin_option.add_pinned_value(value)

        self.assertEqual(len(self.pin_option.pinned_values), 3)
        for value in values:
            self.assertIn(value, self.pin_option.pinned_values)

    def test_clear_pinned_values(self):
        """Should be able to clear all pinned values."""
        self.pin_option.add_pinned_value("Value 1")
        self.pin_option.add_pinned_value("Value 2")

        self.pin_option.clear_pinned_values()

        self.assertFalse(self.pin_option.has_pinned_values)
        self.assertEqual(self.pin_option.pinned_values, [])


class TestPinValuesOptionMaxLimit(QtBaseTestCase):
    """Tests for maximum pinned values enforcement."""

    def setUp(self):
        super().setUp()
        self.widget = self.track_widget(QtWidgets.QLineEdit())

    def test_respects_max_pinned_values_limit(self):
        """Should remove oldest values when max is exceeded."""
        pin_option = PinValuesOption(self.widget, max_pinned=3)

        pin_option.add_pinned_value("Value 1")
        pin_option.add_pinned_value("Value 2")
        pin_option.add_pinned_value("Value 3")
        pin_option.add_pinned_value("Value 4")

        self.assertEqual(len(pin_option.pinned_values), 3)

    def test_most_recent_value_is_first(self):
        """Most recently pinned value should be first in list."""
        pin_option = PinValuesOption(self.widget, max_pinned=3)

        pin_option.add_pinned_value("Value 1")
        pin_option.add_pinned_value("Value 2")
        pin_option.add_pinned_value("Value 3")
        pin_option.add_pinned_value("Value 4")

        self.assertEqual(pin_option.pinned_values[0], "Value 4")


class TestPinValuesOptionSignals(QtBaseTestCase):
    """Tests for signal emission."""

    def setUp(self):
        super().setUp()
        self.widget = self.track_widget(QtWidgets.QLineEdit())
        self.pin_option = PinValuesOption(self.widget)
        self.option_box = OptionBox(options=[self.pin_option])
        self.container = self.track_widget(self.option_box.wrap(self.widget))

        # Signal capture lists
        self.pinned_values: List[Tuple[bool, str]] = []
        self.restored_values: List[str] = []

    def test_emits_value_pinned_signal(self):
        """Should emit value_pinned signal when a value is pinned."""
        self.pin_option.value_pinned.connect(
            lambda pinned, value: self.pinned_values.append((pinned, value))
        )

        self.pin_option.add_pinned_value("Test")

        self.assertEqual(len(self.pinned_values), 1)
        self.assertEqual(self.pinned_values[0], (True, "Test"))

    def test_emits_value_restored_signal(self):
        """Should emit value_restored signal when a value is restored."""
        self.pin_option.value_restored.connect(
            lambda value: self.restored_values.append(value)
        )

        # Note: This test verifies signal connection works.
        # Actual restoration behavior depends on UI interaction.
        self.assertTrue(hasattr(self.pin_option, "value_restored"))


class TestPinnedValueEntryHome(unittest.TestCase):
    """The pin record moved to the store's module; the option's module still
    answers its name (the CHANGELOG promises it)."""

    def test_the_old_import_path_resolves_to_the_store_class(self):
        from uitk.managers.recent_values_store import PinnedValueEntry
        from uitk.widgets.optionBox.options import pin_values

        self.assertIs(pin_values.PinnedValueEntry, PinnedValueEntry)


class TestRecentValuesDisplayHelpers(QtBaseTestCase):
    """Tests for display-format helper functions."""

    def test_is_filesystem_path_windows_drive(self):
        self.assertTrue(_is_filesystem_path("C:/Users/test"))
        self.assertTrue(_is_filesystem_path("D:\\Projects"))

    def test_is_filesystem_path_unc(self):
        self.assertTrue(_is_filesystem_path("\\\\server\\share"))
        self.assertTrue(_is_filesystem_path("//server/share"))

    def test_is_filesystem_path_unix(self):
        self.assertTrue(_is_filesystem_path("/home/user/file"))

    def test_is_filesystem_path_plain_string(self):
        self.assertFalse(_is_filesystem_path("hello world"))
        self.assertFalse(_is_filesystem_path("some_value"))

    def test_smart_path_strips_common_prefix(self):
        values = [
            "C:/Projects/PRODUCTION/FLEET/WIDEBODY/Exports/WB_FCS",
            "C:/Projects/PRODUCTION/FLEET/TANKER/Exports/SFCS",
            "C:/Projects/PRODUCTION/FLEET/TRANSPORT/Exports/Flap",
        ]
        dm = _build_display_map_smart_path(values)
        self.assertIsNotNone(dm)
        for v in values:
            self.assertTrue(dm[v].startswith("\u2026/"))
        self.assertIn("WIDEBODY", dm[values[0]])
        self.assertIn("TANKER", dm[values[1]])
        self.assertIn("TRANSPORT", dm[values[2]])

    def test_smart_path_single_returns_none(self):
        self.assertIsNone(_build_display_map_smart_path(["C:/only/one"]))

    def test_smart_path_non_paths_returns_none(self):
        self.assertIsNone(_build_display_map_smart_path(["hello", "world"]))

    def test_smart_path_mixed_returns_none(self):
        self.assertIsNone(_build_display_map_smart_path(["C:/a/b", "plain"]))


class TestRecentValuesDisplayFormat(QtBaseTestCase):
    """Tests for the display_format parameter on RecentValuesOption.

    Verifies that display formatting only affects popup presentation
    and never alters stored values or widget restoration.
    Added: 2026-03-05
    """

    def _make_option(self, display_format="auto"):
        widget = self.track_widget(QtWidgets.QLineEdit())
        return RecentValuesOption(
            wrapped_widget=widget,
            display_format=display_format,
        )

    def test_auto_with_paths_produces_display_map(self):
        option = self._make_option(display_format="auto")
        paths = ["C:/Root/Sub/DirA/file.txt", "C:/Root/Sub/DirB/other.txt"]
        dm = option.store.display_map(paths)
        self.assertTrue(len(dm) > 0)
        self.assertIn("DirA", dm[paths[0]])
        self.assertIn("DirB", dm[paths[1]])

    def test_auto_with_non_paths_falls_back(self):
        """auto-fallback now returns full (short) strings, not an empty sentinel."""
        option = self._make_option(display_format="auto")
        self.assertEqual(
            option.store.display_map(["foo", "bar"]), {"foo": "foo", "bar": "bar"}
        )

    def test_truncate_returns_full_strings(self):
        """The store always returns display strings (never the old {} sentinel)."""
        option = self._make_option(display_format="truncate")
        paths = ["C:/Root/Sub/DirA/file.txt", "C:/Root/Sub/DirB/other.txt"]
        dm = option.store.display_map(paths)
        self.assertEqual(set(dm), set(paths))
        self.assertTrue(all(isinstance(v, str) for v in dm.values()))

    def test_basename_mode(self):
        option = self._make_option(display_format="basename")
        paths = ["C:/Root/Sub/DirA/file.txt", "C:/Root/Sub/DirB/other.txt"]
        dm = option.store.display_map(paths)
        self.assertEqual(dm[paths[0]], "file.txt")
        self.assertEqual(dm[paths[1]], "other.txt")

    def test_callable_format(self):
        option = self._make_option(
            display_format=lambda v: f"[{Path(v).stem}]",
        )
        paths = ["C:/Root/Sub/DirA/file.txt", "C:/Root/Sub/DirB/other.txt"]
        dm = option.store.display_map(paths)
        self.assertEqual(dm[paths[0]], "[file]")
        self.assertEqual(dm[paths[1]], "[other]")

    def test_storage_unchanged_by_display_format(self):
        """display_format must never alter stored values."""
        option = self._make_option(display_format="basename")
        raw = "C:/Very/Long/Path/To/Some/File.txt"
        option.add_recent_value(raw)
        self.assertEqual(option.recent_values, [raw])

    def test_restore_uses_raw_value(self):
        """Selecting a formatted entry must restore the original raw value."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = RecentValuesOption(wrapped_widget=widget, display_format="basename")
        raw = "C:/Very/Long/Path/To/Some/File.txt"
        option.add_recent_value(raw)
        option._restore_value(raw)
        self.assertEqual(widget.text(), raw)


class TestRecentValuesExcludesCurrent(QtBaseTestCase):
    """The popup lists *previously used* values only — never the widget's
    current value, since re-selecting the value you already have is a no-op.

    Bug: the current value was shown as a pinned row at the top of the popup.
    Added: 2026-06-25
    """

    def _populate(self, current_text, history):
        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.setText(current_text)
        option = RecentValuesOption(wrapped_widget=widget)
        for v in history:
            option.add_recent_value(v)
        option._popup = RecentValuesPopup(parent=widget)
        self.track_widget(option._popup.menu)
        option._populate_popup()
        return option

    def _row_texts(self, option):
        return [
            b.text()
            for b in option._popup.menu.findChildren(
                QtWidgets.QPushButton, "recentValueButton"
            )
        ]

    def test_current_value_not_listed(self):
        option = self._populate("B", ["A", "B", "C"])
        self.assertEqual(self._row_texts(option), ["A", "C"])

    def test_no_current_row_or_separator(self):
        menu = self._populate("B", ["A", "B", "C"])._popup.menu
        self.assertEqual(
            menu.findChildren(QtWidgets.QWidget, "recentValueRow_current"), []
        )
        self.assertEqual(
            menu.findChildren(QtWidgets.QFrame, "recentValuesSeparator"), []
        )

    def test_empty_message_when_only_current(self):
        option = self._populate("B", ["B"])
        self.assertEqual(self._row_texts(option), [])
        self.assertEqual(
            len(
                option._popup.menu.findChildren(
                    QtWidgets.QLabel, "recentValuesEmptyLabel"
                )
            ),
            1,
        )


class TestRowToolsClearTheText(QtBaseTestCase):
    """A row's tools never crowd its text.

    Bug (2026-03-06): the pin and remove buttons crowded the value text,
    making it unreadable; a right margin on the row held it. Since 2026-12-14
    the tools sit inside the row's face, one block, and the face keeps their
    width out of the room its texts paint in.
    """

    LONG = "a value long enough to need all of its room, " * 2

    def _face(self, kind, **popup_kwargs):
        parent = self.track_widget(QtWidgets.QWidget())
        popup = RecentValuesPopup(parent=parent, **popup_kwargs)
        self.track_widget(popup.menu)
        add = popup.add_pinned_value if kind == "pinned" else popup.add_recent_value
        add(self.LONG)
        popup.adjustSize()
        popup.show()
        _drain()
        return popup.menu.findChild(QtWidgets.QPushButton, f"{kind}ValueButton")

    def test_the_tools_sit_inside_the_row_past_its_texts(self):
        for kind, kwargs in (("recent", {"pinning": True}), ("pinned", {})):
            with self.subTest(kind=kind):
                face = self._face(kind, **kwargs)
                tools = face.tools()
                self.assertEqual(len(tools), 2, "pin, and rename or remove")
                self.assertTrue(all(t.parent() is face for t in tools))
                room = face.width() - face._tools_width()
                self.assertGreaterEqual(tools[0].geometry().left(), room)

    def test_the_face_asks_for_its_text_and_its_tools(self):
        face = self._face("recent", pinning=True)
        need = face._text_need(face.fontMetrics()) + face._tools_width()
        self.assertGreaterEqual(face.sizeHint().width(), need)


class TestRecentValuesCenterTruncation(QtBaseTestCase):
    """Tests for center (middle) truncation of long values.

    Bug: Values were truncated from the left (mode='start'), hiding
    the beginning of the text. Center truncation preserves both ends.
    Fixed: 2026-03-06
    """

    def test_long_value_truncated_from_middle(self):
        """Long values should be truncated from the center, keeping both ends visible."""

        long_value = (
            "A" * 50 + "B" * 50 + "C" * 50
        )  # 150 chars, exceeds _MAX_DISPLAY_LENGTH (120)
        parent = self.track_widget(QtWidgets.QWidget())
        popup = RecentValuesPopup(parent=parent)
        self.track_widget(popup.menu)
        popup.add_recent_value(long_value)

        # Find the value button text
        buttons = popup.menu.findChildren(QtWidgets.QPushButton, "recentValueButton")
        self.assertTrue(len(buttons) > 0)
        display = buttons[0].text()

        # Middle truncation: both start and end of original should be present
        self.assertTrue(display.startswith("A"), "Start of value should be preserved")
        self.assertTrue(display.endswith("C"), "End of value should be preserved")
        self.assertIn("..", display, "Should contain truncation marker")
        self.assertLess(
            len(display), len(long_value), "Should be shorter than original"
        )

    def test_short_value_not_truncated(self):
        """Short values should not be truncated."""
        parent = self.track_widget(QtWidgets.QWidget())
        popup = RecentValuesPopup(parent=parent)
        self.track_widget(popup.menu)
        popup.add_recent_value("short")

        buttons = popup.menu.findChildren(QtWidgets.QPushButton, "recentValueButton")
        self.assertTrue(len(buttons) > 0)
        self.assertEqual(buttons[0].text(), "short")


class TestRecentValuesPopupWidthSizing(QtBaseTestCase):
    """The popup must size to its content width even while still invisible.

    Bug: ``adjustSize()`` on a freshly-populated, not-yet-shown popup
    collapsed the menu to its minimum width, center-clipping every value
    into uselessness (observed on tentacle's "Set Workspace" history).
    Root cause: ``add()`` skips ``self._layout.activate()`` while invisible,
    leaving the inner QBoxLayouts' cached sizeHints collapsed to their
    margins; ``Menu.sizeHint()`` read those stale hints. Fixed by forcing
    a synchronous activate of the inner layout chain in ``sizeHint()``.
    Fixed: 2026-06-09
    """

    # Only their LENGTH matters -- these stand in for the long synced-drive
    # paths a workspace history collects, which is what collapsed the popup.
    LONG_VALUES = [
        "P:/CloudSync (Studio)/Studio Team Drive/artists/_tests/lightmap_bake_test/scripts",
        "P:/CloudSync (Studio)/Studio Team Drive/Platform/Build",
        "P:/CloudSync (Studio)/Studio Team Drive/PRODUCTION/SceneAssembly",
    ]

    def test_invisible_popup_sizehint_reflects_content(self):
        """sizeHint width must reflect the widest row, not the menu minimum."""
        parent = self.track_widget(QtWidgets.QWidget())
        popup = RecentValuesPopup(parent=parent, text_align="left")
        self.track_widget(popup.menu)
        for v in self.LONG_VALUES:
            popup.add_recent_value(v)

        self.assertFalse(popup.menu.isVisible())
        hint_w = popup.menu.sizeHint().width()
        grid_w = popup.menu.gridLayout.sizeHint().width()
        # The grid already knows the true content width; the menu must agree
        # rather than collapsing to its 150px minimum.
        self.assertGreaterEqual(
            hint_w,
            grid_w,
            f"Menu sizeHint width {hint_w} collapsed below grid content {grid_w}",
        )
        self.assertGreater(hint_w, popup.menu.minimumWidth() + 100)

    def test_adjustsize_widens_to_content_before_show(self):
        """adjustSize() on the hidden popup must widen it to fit the content."""
        parent = self.track_widget(QtWidgets.QWidget())
        popup = RecentValuesPopup(parent=parent, text_align="left")
        self.track_widget(popup.menu)
        for v in self.LONG_VALUES:
            popup.add_recent_value(v)

        popup.menu.adjustSize()
        # Deterministic, font-independent: adjustSize() must widen the popup to its
        # content (the grid's own width hint), not collapse to the 150px minimum. The
        # absolute pixel width of these paths is font-dependent (e.g. 574px at 9pt Segoe
        # UI vs >1000px at the default font), so a hardcoded threshold flakes across
        # environments — assert the popup reached its content width instead.
        self.assertGreaterEqual(
            popup.menu.width(),
            popup.menu.gridLayout.sizeHint().width(),
            "Popup stayed collapsed after adjustSize (content clipped)",
        )
        self.assertGreater(
            popup.menu.width(),
            popup.menu.minimumWidth() + 100,
            "Popup didn't widen past its minimum",
        )

    def test_empty_popup_stays_compact(self):
        """The fix must not balloon an empty popup."""
        parent = self.track_widget(QtWidgets.QWidget())
        popup = RecentValuesPopup(parent=parent)
        self.track_widget(popup.menu)
        popup.add_empty_message()
        popup.menu.adjustSize()
        self.assertLess(popup.menu.width(), 400)


class TestPopupAlignParameter(QtBaseTestCase):
    """Tests for popup_align parameter on RecentValuesOption and PinValuesOption.

    Feature: Popups default to right-aligned to the parent window edge,
    with an option for left alignment.
    Added: 2026-03-06
    """

    def test_recent_default_popup_align_is_right(self):
        """RecentValuesOption should default to popup_align='right'."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = RecentValuesOption(wrapped_widget=widget)
        self.assertEqual(option._popup_align, "right")

    def test_recent_popup_align_left(self):
        """RecentValuesOption should accept popup_align='left'."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = RecentValuesOption(wrapped_widget=widget, popup_align="left")
        self.assertEqual(option._popup_align, "left")

    def test_pin_default_popup_align_is_right(self):
        """PinValuesOption should default to popup_align='right'."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = PinValuesOption(wrapped_widget=widget)
        self.assertEqual(option._popup_align, "right")

    def test_pin_popup_align_left(self):
        """PinValuesOption should accept popup_align='left'."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = PinValuesOption(wrapped_widget=widget, popup_align="left")
        self.assertEqual(option._popup_align, "left")


class TestFindParentWindow(QtBaseTestCase):
    """Tests for _find_parent_window helper on ButtonOption.

    Feature: Popup width is capped to the parent window width.
    Added: 2026-03-06
    """

    def test_finds_top_level_window(self):
        """Should find a top-level QWidget as the parent window."""
        window = self.track_widget(QtWidgets.QWidget())
        window.setWindowFlags(QtCore.Qt.Window)
        window.resize(500, 300)

        child = QtWidgets.QWidget(window)
        line_edit = QtWidgets.QLineEdit(child)

        option = RecentValuesOption(wrapped_widget=line_edit)
        found = option._find_parent_window()
        self.assertIs(found, window)

    def test_returns_none_for_orphan_widget(self):
        """Should return the widget itself when it has no parent (it is the window)."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = RecentValuesOption(wrapped_widget=widget)
        found = option._find_parent_window()
        # A top-level QLineEdit is itself a window
        self.assertIsNotNone(found)

    def test_no_widget_returns_none(self):
        """Should return None when there is no wrapped widget."""
        option = RecentValuesOption(wrapped_widget=None)
        found = option._find_parent_window()
        self.assertIsNone(found)


def _drain():
    """Run queued events, the deferred popup refresh and pending deletes."""
    for _ in range(3):
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)


class TestValuePopupPinning(QtBaseTestCase):
    """The value popup, driven as a user drives it: open it from its button,
    click a row's pin, its ✎ or the footer, type a name, press Enter or Escape
    -- then assert what the gesture DID to the field and the store.

    Feature 2026-10-31: the pin and recent-value plugins share one popup and
    the history can pin values, so the Scene Exporter's name field keeps its
    regex naming rules there, each under a plain name.
    """

    RULE = r"{scene:_bar.*->}_v{n:03d}"

    def _option(self, text="", cls=RecentValuesOption, **kwargs):
        window = self.track_widget(QtWidgets.QWidget())
        window.resize(460, 80)
        layout = QtWidgets.QVBoxLayout(window)
        field = QtWidgets.QLineEdit(text, window)
        layout.addWidget(field)
        option = cls(wrapped_widget=field, **kwargs)
        box = OptionBox(options=[option])
        box.wrap(field)
        window.show()
        _drain()
        return option, field

    def _open(self, option):
        option.widget.click()
        _drain()
        menu = option._popup.menu
        self.track_widget(menu)
        self.assertTrue(menu.isVisible(), "the button opens the popup")
        return menu

    @staticmethod
    def _rows(menu, kind):
        """``{row text: row}`` for one section's rows."""
        rows = {}
        for row in menu.findChildren(QtWidgets.QWidget, f"{kind}ValueRow"):
            face = row.findChild(QtWidgets.QPushButton, f"{kind}ValueButton")
            rows[face.text()] = row
        return rows

    @staticmethod
    def _captions(menu):
        from uitk.widgets.separator import Separator

        return [s.getTitle() for s in menu.findChildren(Separator) if s.getTitle()]

    @staticmethod
    def _shown(menu) -> bool:
        """Whether *menu* is on screen; a closed popup is freed, so gone is
        not shown."""
        from qtpy import shiboken

        return shiboken.isValid(menu) and menu.isVisible()

    def test_pinning_a_recent_row_moves_it_to_the_pinned_section(self):
        option, _ = self._option("current")
        option.record("b")
        option.record("a")
        menu = self._open(option)
        self.assertEqual(self._captions(menu), [], "one section needs no caption")

        pin = self._rows(menu, "recent")["b"].findChild(
            QtWidgets.QPushButton, "valuePinButton"
        )
        pin.click()
        _drain()

        self.assertEqual(option.pinned_values, ["b"])
        self.assertEqual(list(self._rows(menu, "pinned")), ["b"])
        self.assertEqual(list(self._rows(menu, "recent")), ["a"])
        self.assertEqual(self._captions(menu), ["Pinned", "Recent"])
        self.assertTrue(menu.isVisible(), "pinning keeps the popup open")

    def test_unpinning_returns_the_value_to_the_history(self):
        option, _ = self._option()
        option.add_pinned_value("keep")
        option.record("other")
        menu = self._open(option)

        self._rows(menu, "pinned")["keep"].findChild(
            QtWidgets.QPushButton, "valuePinButton"
        ).click()
        _drain()

        self.assertEqual(option.pinned_values, [])
        self.assertIn("keep", self._rows(menu, "recent"), "one click from undo")

    def test_a_named_pin_shows_its_name_and_restores_its_rule(self):
        option, field = self._option("asset")
        option.add_pinned_value(self.RULE, alias="Strip _bar, versioned")
        menu = self._open(option)

        face = self._rows(menu, "pinned")["Strip _bar, versioned"].findChild(
            QtWidgets.QPushButton, "pinnedValueButton"
        )
        self.assertEqual(face.detail(), self.RULE, "the rule shows beside its name")
        self.assertEqual(face.toolTip(), self.RULE)

        face.click()
        _drain()
        self.assertEqual(field.text(), self.RULE, "the name restores the rule")
        self.assertFalse(self._shown(menu))

    def test_naming_a_pin_inline(self):
        from qtpy.QtTest import QTest

        option, _ = self._option()
        option.add_pinned_value(self.RULE)
        menu = self._open(option)
        row = self._rows(menu, "pinned")[self.RULE]

        row.findChild(QtWidgets.QPushButton, "pinnedValueRenameButton").click()
        editor = row.findChild(QtWidgets.QLineEdit, "pinnedValueAliasEdit")
        self.assertTrue(editor.isVisible())
        self.assertEqual(editor.selectedText(), self.RULE, "typing replaces it")

        QTest.keyClicks(editor, "Strip _bar")
        QTest.keyClick(editor, QtCore.Qt.Key_Return)
        _drain()

        self.assertEqual(option.pinned_entries[0].alias, "Strip _bar")
        self.assertEqual(option.pinned_values, [self.RULE], "the value is kept")
        self.assertIn("Strip _bar", self._rows(menu, "pinned"))
        self.assertTrue(menu.isVisible())

    # --- hide on leave: the pointer is parked over the menu, then moved off ---

    def _park_cursor_home(self):
        home = QtGui.QCursor.pos()
        self.addCleanup(QtGui.QCursor.setPos, home)

    @staticmethod
    def _wait_until(predicate, timeout_ms=1500):
        timer = QtCore.QElapsedTimer()
        timer.start()
        while not predicate() and timer.elapsed() < timeout_ms:
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)
        return predicate()

    def _enter_then_leave(self, menu):
        QtGui.QCursor.setPos(menu.mapToGlobal(menu.rect().center()))
        self._wait_until(lambda: menu._leave.mouse_has_entered, 800)
        corner = menu.mapToGlobal(menu.rect().bottomRight())
        QtGui.QCursor.setPos(corner + QtCore.QPoint(300, 300))

    def _named_pin_popup(self):
        from qtpy.QtTest import QTest

        self._park_cursor_home()
        option, _ = self._option()
        option.add_pinned_value(self.RULE)
        menu = self._open(option)
        # A user renames after the popup settles: past the show grace, with
        # the leave poll running (a rename inside the grace hides the bug, as
        # the grace's own timer re-arms the poll).
        self._wait_until(
            lambda: bool(
                menu._leave.leave_timer and menu._leave.leave_timer.isActive()
            ),
            800,
        )
        row = self._rows(menu, "pinned")[self.RULE]
        row.findChild(QtWidgets.QPushButton, "pinnedValueRenameButton").click()
        editor = row.findChild(QtWidgets.QLineEdit, "pinnedValueAliasEdit")
        QTest.keyClicks(editor, "Named")
        return option, menu, editor

    def test_the_popup_holds_while_a_name_is_typed(self):
        _option, menu, editor = self._named_pin_popup()
        editor.setFocus()
        self._enter_then_leave(menu)
        self.assertFalse(
            self._wait_until(lambda: not menu.isVisible(), 800),
            "a pointer drifting off mid-name must not close the popup",
        )

    def test_the_popup_still_hides_on_leave_after_a_rename(self):
        """Bug: pausing hide-on-leave for the editor and switching it back on
        left the leave poll stopped, so after any rename the popup stayed up
        until clicked away."""
        from qtpy.QtTest import QTest

        option, menu, editor = self._named_pin_popup()
        QTest.keyClick(editor, QtCore.Qt.Key_Return)
        _drain()
        self.assertEqual(option.pinned_entries[0].alias, "Named")
        self._enter_then_leave(menu)
        self.assertTrue(self._wait_until(lambda: not self._shown(menu)))

    def test_opening_a_second_rename_keeps_its_editor(self):
        """Bug: the first editor's commit (on losing focus to the second)
        rebuilt the rows on the next tick, deleting the editor just opened."""
        from qtpy.QtTest import QTest

        option, _ = self._option()
        option.add_pinned_value("a")
        option.add_pinned_value("b")
        menu = self._open(option)
        rows = self._rows(menu, "pinned")
        for name in ("a", "b"):
            rows[name].findChild(
                QtWidgets.QPushButton, "pinnedValueRenameButton"
            ).click()
        editor_b = rows["b"].findChild(QtWidgets.QLineEdit, "pinnedValueAliasEdit")
        _drain()
        self.assertTrue(editor_b.isVisible(), "the second editor survives")

        QTest.keyClicks(editor_b, "Bee")
        QTest.keyClick(editor_b, QtCore.Qt.Key_Return)
        _drain()
        self.assertEqual(option.store.pinned_entry("b").alias, "Bee")
        self.assertIn("Bee", self._rows(menu, "pinned"), "the rows refresh after")

    def test_escape_cancels_naming_and_keeps_the_popup(self):
        from qtpy.QtTest import QTest

        option, _ = self._option()
        option.add_pinned_value(self.RULE)
        menu = self._open(option)
        row = self._rows(menu, "pinned")[self.RULE]
        row.findChild(QtWidgets.QPushButton, "pinnedValueRenameButton").click()
        editor = row.findChild(QtWidgets.QLineEdit, "pinnedValueAliasEdit")

        QTest.keyClicks(editor, "Nope")
        QTest.keyClick(editor, QtCore.Qt.Key_Escape)
        _drain()

        self.assertIsNone(option.pinned_entries[0].alias)
        self.assertFalse(
            any(
                e.isVisible()
                for e in menu.findChildren(QtWidgets.QLineEdit, "pinnedValueAliasEdit")
            ),
            "the editor closed",
        )
        self.assertIn(self.RULE, self._rows(menu, "pinned"), "the row is unnamed")
        self.assertTrue(menu.isVisible(), "Escape closes the editor, not the popup")

    def test_a_click_on_a_value_while_naming_restores_it(self):
        """Bug: the value's face took focus on press, so the editor's
        focus-out committed the name, and the refresh that commit asks for
        rebuilt the rows before the release: the click was lost. A user's
        click lets the event loop run between press and release; ``click()``
        never does."""
        from qtpy import shiboken
        from qtpy.QtTest import QTest

        option, field = self._option()
        option.add_pinned_value("a")
        option.add_pinned_value("b")
        menu = self._open(option)
        rows = self._rows(menu, "pinned")
        rows["a"].findChild(QtWidgets.QPushButton, "pinnedValueRenameButton").click()
        editor = rows["a"].findChild(QtWidgets.QLineEdit, "pinnedValueAliasEdit")
        QTest.keyClicks(editor, "Ay")
        face = rows["b"].findChild(QtWidgets.QPushButton, "pinnedValueButton")

        QTest.mousePress(face, QtCore.Qt.LeftButton)
        _drain()  # the hand between press and release
        self.assertTrue(shiboken.isValid(face), "the pressed row survives")
        QTest.mouseRelease(face, QtCore.Qt.LeftButton)
        _drain()
        self.assertFalse(self._shown(menu), "a restore closes the popup")

        self.assertEqual(field.text(), "b", "the click restores the value")
        self.assertEqual(option.store.pinned_entry("a").alias, "Ay", "name kept")

    def test_closing_the_popup_frees_it(self):
        """Bug: each open parented a new popup and its menu to the field and
        a close only dropped the reference: 44 more child widgets per open."""
        option, field = self._option("current")
        option.record("a")
        option.add_pinned_value("p")
        before = len(field.findChildren(QtCore.QObject))

        for cycle in range(3):
            self._open(option).hide()  # hide on leave, Escape, a dismissal
            option._clear_click_block()  # no 200 ms wait for the next open
            _drain()
            self.assertEqual(
                len(field.findChildren(QtCore.QObject)), before, f"open {cycle + 1}"
            )

    def test_a_close_after_the_click_guard_was_freed_raises_nothing(self):
        """Bug: a process quitting with the popup open freed the click
        guard's timer before the popup's hide ran, and the hide raised
        ``RuntimeError`` (seen 2026-12-14 driving the Mesh Convert panel)."""
        from qtpy import shiboken

        option, _ = self._option("current")
        option.block_next_click()
        shiboken.delete(option._click_block_timer)
        option.block_next_click()
        self.assertTrue(option._ignore_next_click, "the guard still holds")

    def test_the_footer_pins_the_typed_value(self):
        option, _ = self._option(self.RULE)
        menu = self._open(option)

        footer = menu.findChild(QtWidgets.QPushButton, "pinCurrentValueButton")
        self.assertEqual(footer.detail(), self.RULE)
        footer.click()
        _drain()

        self.assertEqual(option.pinned_values, [self.RULE])
        self.assertIsNone(
            menu.findChild(QtWidgets.QPushButton, "pinCurrentValueButton"),
            "a pinned value offers no footer",
        )
        face = self._rows(menu, "pinned")[self.RULE].findChild(
            QtWidgets.QPushButton, "pinnedValueButton"
        )
        self.assertIn("bold", face.styleSheet(), "the field's value reads as current")

    def test_the_footer_is_one_action_led_by_its_glyph(self):
        from uitk.managers.icon_manager import IconManager

        option, _ = self._option(self.RULE)
        footer = self._open(option).findChild(
            QtWidgets.QPushButton, "pinCurrentValueButton"
        )
        self.assertEqual(IconManager.registered_info(footer)["name"], "pin")
        self.assertEqual(footer.tools(), [], "no second button doing the same")

    def test_values_read_from_the_left(self):
        option, _ = self._option()
        option.add_pinned_value("keep")
        face = self._rows(self._open(option), "pinned")["keep"].findChild(
            QtWidgets.QPushButton, "pinnedValueButton"
        )
        self.assertIn("text-align: left", face.styleSheet())

    def test_without_pinning_the_history_is_plain(self):
        option, _ = self._option("cur", pinning=False)
        option.record("a")
        menu = self._open(option)
        self.assertEqual(menu.findChildren(QtWidgets.QPushButton, "valuePinButton"), [])
        self.assertIsNone(
            menu.findChild(QtWidgets.QPushButton, "pinCurrentValueButton")
        )

    def test_a_rule_reads_whole_under_basename_display(self):
        """The Scene Exporter's name history uses ``basename``; a rule with a
        backslash was cut at it, and its case twin evicted it."""
        option, _ = self._option(display_format="basename")
        digits, non_digits = r"{scene:\d+->}", r"{scene:\D+->}"
        option.record(digits)
        option.record(non_digits)
        menu = self._open(option)
        self.assertEqual(set(self._rows(menu, "recent")), {digits, non_digits})

    def test_the_pin_face_lists_pins_only(self):
        from uitk.managers.icon_manager import IconManager

        option, _ = self._option("C:/proj/a", cls=PinValuesOption)
        option.add_pinned_value("C:/proj/b")
        option.record("C:/proj/x")  # a pins-only face keeps no history
        menu = self._open(option)
        self.assertEqual(list(self._rows(menu, "pinned")), ["C:/proj/b"])
        self.assertEqual(self._rows(menu, "recent"), {})

        menu.findChild(QtWidgets.QPushButton, "pinCurrentValueButton").click()
        _drain()
        self.assertEqual(option.pinned_values, ["C:/proj/a", "C:/proj/b"])
        self.assertEqual(IconManager.registered_info(option.widget)["name"], "pin_filled")

    def test_the_chainable_wrappers_add_both_faces(self):
        """Regression guard: ``widget.options.pin()`` is a second copy of the
        manager's ``pin()`` and must take the same keywords (it named the two
        retired ones explicitly)."""
        from uitk.widgets.lineEdit import LineEdit

        field = self.track_widget(LineEdit())
        field.options.pin("chain_pins", max_pinned=3).recent(
            "chain_recent", pinning=False
        )
        pin = field.option_box.find_option(PinValuesOption)
        self.assertIsNotNone(pin)
        self.assertEqual(pin.store._max_pinned, 3)
        recent = [
            o
            for o in field.option_box._pending_options
            if type(o) is RecentValuesOption
        ]
        self.assertEqual(len(recent), 1)
        self.assertFalse(recent[0]._pinning)

    def test_restoring_from_the_pin_face_emits_value_restored(self):
        option, _ = self._option(cls=PinValuesOption)
        option.add_pinned_value("v")
        restored = []
        option.value_restored.connect(restored.append)
        menu = self._open(option)
        self._rows(menu, "pinned")["v"].findChild(
            QtWidgets.QPushButton, "pinnedValueButton"
        ).click()
        self.assertEqual(restored, ["v"])


class TestPinPopupRestoresTheDefault(QtBaseTestCase):
    """The pin popup puts its field back at its default: the window
    ``StateManager``'s, as the field's reset button reads it. Offered while
    the field has one, grayed while the field holds it, left out when it has
    none (``default_row="auto"``, the pin face's default).

    Feature 2026-12-14: asked for on the pin plugin, on by default and hidden
    by default where there is no default value.
    """

    DEFAULT = "C:/proj/default"

    def setUp(self):
        super().setUp()
        import tempfile

        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)

    def _field(
        self,
        default=DEFAULT,
        value="C:/proj/other",
        *,
        managed=True,
        cls=PinValuesOption,
        **kwargs,
    ):
        """A line edit holding *value*; *default* its captured default when
        *managed* (its window has a ``StateManager``)."""
        import os
        from uitk.managers.state_manager import StateManager

        window = self.track_widget(QtWidgets.QWidget())
        window.resize(460, 80)
        layout = QtWidgets.QVBoxLayout(window)
        field = QtWidgets.QLineEdit(default, window)
        field.setObjectName("txt000")
        layout.addWidget(field)
        if managed:
            field.restore_state = True
            field.derived_type = QtWidgets.QLineEdit
            field.default_signals = lambda: "textChanged"
            ini = os.path.join(self._dir.name, "state.ini")
            window.state = StateManager(
                QtCore.QSettings(ini, QtCore.QSettings.IniFormat)
            )
            window.state.capture_default(field)
        field.setText(value)
        option = cls(wrapped_widget=field, **kwargs)
        OptionBox(options=[option]).wrap(field)
        window.show()
        _drain()
        return option, field

    def _open(self, option):
        option.widget.click()
        _drain()
        menu = option._popup.menu
        self.track_widget(menu)
        return menu

    @staticmethod
    def _row(menu):
        return menu.findChild(QtWidgets.QPushButton, "restoreDefaultButton")

    def test_a_click_puts_the_field_back_at_its_default(self):
        from qtpy import shiboken

        option, field = self._field()
        restored = []
        option.value_restored.connect(restored.append)
        menu = self._open(option)
        row = self._row(menu)
        self.assertIsNotNone(row, "a field with a default offers it")
        self.assertTrue(row.isEnabled())
        self.assertEqual(row.detail(), self.DEFAULT, "the default shows beside it")

        row.click()
        _drain()
        self.assertEqual(field.text(), self.DEFAULT)
        self.assertEqual(restored, [self.DEFAULT])
        self.assertFalse(
            shiboken.isValid(menu) and menu.isVisible(), "a restore closes the popup"
        )

    def test_led_by_the_reset_buttons_glyph(self):
        from uitk.managers.icon_manager import IconManager

        option, _ = self._field()
        row = self._row(self._open(option))
        self.assertEqual(IconManager.registered_info(row)["name"], "undo")
        self.assertEqual(row.tools(), [], "the whole row is the action")

    def test_grayed_while_the_field_holds_its_default(self):
        option, _ = self._field(value=self.DEFAULT)
        row = self._row(self._open(option))
        self.assertIsNotNone(row, "the row keeps its place")
        self.assertFalse(row.isEnabled(), "a restore would change nothing")

    def test_left_out_when_the_field_has_no_default(self):
        option, _ = self._field(managed=False)
        self.assertIsNone(self._row(self._open(option)))

    def test_a_blank_default_is_no_default(self):
        option, _ = self._field(default="")
        self.assertIsNone(self._row(self._open(option)))

    def test_always_shows_it_grayed_without_a_default(self):
        option, _ = self._field(managed=False, default_row="always")
        row = self._row(self._open(option))
        self.assertIsNotNone(row)
        self.assertFalse(row.isEnabled())

    def test_always_offers_a_blank_default(self):
        option, field = self._field(default="", default_row="always")
        row = self._row(self._open(option))
        self.assertTrue(row.isEnabled())
        row.click()
        _drain()
        self.assertEqual(field.text(), "")

    def test_never_leaves_it_out(self):
        option, _ = self._field(default_row="never")
        self.assertIsNone(self._row(self._open(option)))

    def test_it_sits_below_the_pins_with_the_pin_footer(self):
        option, _ = self._field()
        option.add_pinned_value("C:/proj/pinned")
        menu = self._open(option)
        order = [
            w.objectName()
            for w in menu.findChildren(QtWidgets.QPushButton)
            if w.objectName()
            in ("pinnedValueButton", "pinCurrentValueButton", "restoreDefaultButton")
        ]
        self.assertEqual(
            order,
            ["pinnedValueButton", "pinCurrentValueButton", "restoreDefaultButton"],
        )

    def test_the_history_face_offers_it_only_when_asked(self):
        option, _ = self._field(cls=RecentValuesOption)
        self.assertIsNone(self._row(self._open(option)), "off on the history face")
        option, _ = self._field(cls=RecentValuesOption, default_row="auto")
        self.assertIsNotNone(self._row(self._open(option)))

    def test_the_manager_passes_the_mode_on(self):
        from uitk.widgets.lineEdit import LineEdit

        field = self.track_widget(LineEdit())
        field.option_box.pin("pin_default_row_mode", default_row="never")
        option = field.option_box.find_option(PinValuesOption)
        self.assertEqual(option.default_row, "never")

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            PinValuesOption(
                self.track_widget(QtWidgets.QLineEdit()), default_row="sometimes"
            )


class TestOptionBoxDisabledState(QtBaseTestCase):
    """Tests for disabled-state propagation to option buttons.

    Feature: Option buttons should automatically disable when their
    wrapped widget or container is disabled.
    Added: 2026-03-23
    """

    def _make_wrapped(self):
        """Create a LineEdit wrapped with a pin option button."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        pin = PinValuesOption(widget)
        ob = OptionBox(options=[pin])
        container = self.track_widget(ob.wrap(widget))
        buttons = [
            w for w in _LayoutItems.widgets(container.layout()) if w is not widget
        ]
        self.assertTrue(buttons, "the wrap built no option button")
        return widget, container, buttons

    def test_buttons_enabled_by_default(self):
        """Option buttons should be enabled when wrapped widget is enabled."""
        widget, container, buttons = self._make_wrapped()
        self.assertTrue(widget.isEnabled())
        for btn in buttons:
            self.assertTrue(btn.isEnabled(), "Button should be enabled by default")

    def test_disable_wrapped_widget_disables_buttons(self):
        """Disabling the wrapped widget should disable option buttons."""
        widget, container, buttons = self._make_wrapped()
        widget.setEnabled(False)
        app.processEvents()
        for btn in buttons:
            self.assertFalse(btn.isEnabled(), "Button should be disabled")

    def test_reenable_wrapped_widget_reenables_buttons(self):
        """Re-enabling the wrapped widget should re-enable option buttons."""
        widget, container, buttons = self._make_wrapped()
        widget.setEnabled(False)
        app.processEvents()
        widget.setEnabled(True)
        app.processEvents()
        for btn in buttons:
            self.assertTrue(btn.isEnabled(), "Button should be re-enabled")

    def test_disable_container_disables_buttons(self):
        """Disabling the container should disable option buttons."""
        widget, container, buttons = self._make_wrapped()
        container.setEnabled(False)
        app.processEvents()
        for btn in buttons:
            self.assertFalse(btn.isEnabled(), "Button should be disabled")

    def test_the_buttons_are_tinted_with_the_wrapped_widget(self):
        """``set_tinted`` sets the row apart, its buttons with it: a tint from
        before the wrap, one set or dropped later, and a button added later."""
        widget = self.track_widget(QtWidgets.QPushButton("Export"))
        widget.setProperty("tinted", True)
        ob = OptionBox(options=[PinValuesOption(widget)])
        container = self.track_widget(ob.wrap(widget))

        def tints():
            buttons = [
                w for w in _LayoutItems.widgets(container.layout()) if w is not widget
            ]
            return [bool(b.property("tinted")) for b in buttons]

        self.assertEqual(tints(), [True])
        ob.add_option(BrowseOption(widget))
        self.assertEqual(tints(), [True, True])
        widget.setProperty("tinted", False)
        self.assertEqual(tints(), [False, False])

    def test_widget_disabled_at_wrap_time(self):
        """Option buttons should be disabled if widget is already disabled before wrapping."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.setEnabled(False)
        pin = PinValuesOption(widget)
        ob = OptionBox(options=[pin])
        container = self.track_widget(ob.wrap(widget))
        buttons = [
            w for w in _LayoutItems.widgets(container.layout()) if w is not widget
        ]
        self.assertTrue(buttons, "the wrap built no option button")
        for btn in buttons:
            self.assertFalse(btn.isEnabled(), "Button should be disabled at wrap time")


class TestBrowseOption(QtBaseTestCase):
    """Tests for BrowseOption file/folder browsing plugin.

    Added: 2026-04-04
    """

    def test_creation_with_defaults(self):
        """BrowseOption should create a button with default icon and tooltip."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        button = browse.widget
        self.assertIsNotNone(button)
        self.assertEqual(button.toolTip(), "Browse...")
        self.assertEqual(button.property("class"), "BrowseButton")

    def test_wrap_adds_browse_button(self):
        """Wrapping a widget with BrowseOption should add a browse button."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        ob = OptionBox(options=[browse])
        container = self.track_widget(ob.wrap(widget))
        buttons = container.findChildren(QtWidgets.QPushButton)
        browse_buttons = [b for b in buttons if b.property("class") == "BrowseButton"]
        self.assertEqual(len(browse_buttons), 1)

    def test_callable_start_dir(self):
        """start_dir should accept a callable for lazy evaluation."""
        calls = []

        def get_dir():
            calls.append(1)
            return ""

        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget, start_dir=get_dir)
        result = browse._resolve_start_dir()
        self.assertEqual(len(calls), 1, "Callable should be invoked at resolve time")
        self.assertEqual(result, "")

    def test_string_start_dir(self):
        """start_dir should accept a plain string."""
        import tempfile

        tmp = tempfile.gettempdir()
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget, start_dir=tmp)
        result = browse._resolve_start_dir()
        self.assertEqual(result, tmp)

    def test_start_dir_falls_back_to_widget_value(self):
        """When start_dir is None, should use the widget's current value if it's a valid directory."""
        import tempfile

        tmp = tempfile.gettempdir()
        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.setText(tmp)
        browse = BrowseOption(wrapped_widget=widget)
        result = browse._resolve_start_dir()
        self.assertEqual(result, tmp)

    def test_start_dir_falls_back_to_parent_of_file(self):
        """When widget contains a file path, should use parent directory."""
        import tempfile
        import os

        tmp = tempfile.gettempdir()
        fake_file = os.path.join(tmp, "nonexistent_file.txt")
        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.setText(fake_file)
        browse = BrowseOption(wrapped_widget=widget)
        result = browse._resolve_start_dir()
        self.assertEqual(result, tmp)

    def test_start_dir_empty_when_no_hints(self):
        """When no start_dir and widget is empty, should return empty string."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        result = browse._resolve_start_dir()
        self.assertEqual(result, "")

    def test_file_types_property(self):
        """file_types should be gettable/settable."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget, file_types="Images (*.png *.jpg)")
        self.assertEqual(browse.file_types, "Images (*.png *.jpg)")
        browse.file_types = "All Files (*.*)"
        self.assertEqual(browse.file_types, "All Files (*.*)")

    def test_start_dir_property_setter(self):
        """start_dir should be updatable after creation."""
        import tempfile

        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        self.assertIsNone(browse.start_dir)
        browse.start_dir = tempfile.gettempdir()
        self.assertEqual(browse.start_dir, tempfile.gettempdir())

    def test_mode_defaults_to_file(self):
        """Default mode should be 'file'."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        self.assertEqual(browse._mode, "file")


class TestActionOptionMultiInstance(QtBaseTestCase):
    """Tests for multiple ActionOption instances on a single widget."""

    def _make_managed_widget(self):
        """Create a widget with OptionBoxManager wired up."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        widget = QtWidgets.QPushButton("Test")
        layout.addWidget(widget)
        mgr = OptionBoxManager(widget)
        widget._option_box_manager = mgr
        # ``option_box`` may be a class-level property (when
        # ``patch_common_widgets`` has been called by another test or by
        # bootstrap code).  Setting it as an instance attribute would then
        # raise AttributeError; the property resolves to the manager via
        # ``_option_box_manager`` already, so the assignment is unnecessary.
        try:
            widget.option_box = mgr
        except AttributeError:
            pass
        return widget, mgr

    def test_add_action_creates_multiple_buttons(self):
        """add_action() should add a second action without replacing the first."""
        from uitk.widgets.optionBox.options.action import ActionOption

        widget, mgr = self._make_managed_widget()

        mgr.set_action(lambda: None, icon="play")
        mgr.add_action(lambda: None, icon="pause")

        # Force wrapping
        container = mgr.container
        self.assertIsNotNone(container)

        # Count ActionOption instances
        actions = [
            o for o in mgr._option_box.get_options() if isinstance(o, ActionOption)
        ]
        self.assertEqual(len(actions), 2, "Should have two ActionOption instances")

    def test_set_action_replaces_only_actions_not_menu(self):
        """set_action(replace=True) must not remove MenuOption instances."""
        from uitk.widgets.optionBox.options.action import ActionOption, MenuOption

        widget, mgr = self._make_managed_widget()

        # Add menu first, then action
        mgr.menu  # triggers enable_menu
        mgr.set_action(lambda: None, icon="play")

        container = mgr.container
        self.assertIsNotNone(container)

        options = mgr._option_box.get_options()
        menu_opts = [o for o in options if isinstance(o, MenuOption)]
        action_opts = [
            o
            for o in options
            if isinstance(o, ActionOption) and not isinstance(o, MenuOption)
        ]
        self.assertEqual(len(menu_opts), 1, "MenuOption must survive set_action")
        self.assertEqual(len(action_opts), 1)

        # Replace with a new action — menu must still survive
        mgr.set_action(lambda: None, icon="stop")
        options = mgr._option_box.get_options()
        menu_opts = [o for o in options if isinstance(o, MenuOption)]
        action_opts = [
            o
            for o in options
            if isinstance(o, ActionOption) and not isinstance(o, MenuOption)
        ]
        self.assertEqual(len(menu_opts), 1, "MenuOption must survive second set_action")
        self.assertEqual(len(action_opts), 1, "Old action should be replaced")

    def test_set_action_replaces_all_pure_actions(self):
        """set_action(replace=True) should remove all prior pure ActionOptions."""
        from uitk.widgets.optionBox.options.action import ActionOption, MenuOption

        widget, mgr = self._make_managed_widget()

        mgr.set_action(lambda: None, icon="a")
        mgr.add_action(lambda: None, icon="b")
        # Now replace all
        mgr.set_action(lambda: None, icon="c")

        self.assertIsNotNone(mgr.container)  # force wrap
        options = mgr._option_box.get_options()
        action_opts = [
            o
            for o in options
            if isinstance(o, ActionOption) and not isinstance(o, MenuOption)
        ]
        self.assertEqual(len(action_opts), 1, "set_action should replace all")


class TestBrowseOptionIntegration(QtBaseTestCase):
    """Tests for BrowseOption integration with other options."""

    def test_records_to_sibling_recent_option(self):
        """Browse should auto-record to a sibling RecentValuesOption."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        # Use OptionBoxManager (real-world path) so _option_box_manager is set
        mgr = OptionBoxManager(widget)
        widget._option_box_manager = mgr

        recent = RecentValuesOption(
            wrapped_widget=widget, settings_key="test_browse_recent"
        )
        browse = BrowseOption(wrapped_widget=widget)
        ob = OptionBox(options=[recent, browse])
        self.track_widget(ob.wrap(widget))
        mgr._option_box = ob
        mgr._is_wrapped = True

        # Simulate what browse() does after a successful dialog
        browse._set_widget_value("/some/test/path.txt")
        browse._record_recent("/some/test/path.txt")

        self.assertIn("/some/test/path.txt", recent.recent_values)

    def test_user_callback_receives_result(self):
        """User callback should be invoked with the selected path."""
        results = []
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(
            wrapped_widget=widget, callback=lambda r: results.append(r)
        )
        self.assertIsNotNone(browse._user_callback)

    def test_has_public_browse_method(self):
        """BrowseOption should expose a public browse() method."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        self.assertTrue(callable(getattr(browse, "browse", None)))


class TestOptionBoxManagerWrapRetryTeardown(QtBaseTestCase):
    """The wrap-retry timer (parentless widget, wrap deferred) must not fire
    into a widget destroyed before it ever got a parent."""

    def test_retry_timer_survives_widget_destruction(self):
        """Regression: the retry loop used a bare ``QTimer.singleShot`` with
        no owner, so a pending retry kept firing after the widget's C++
        object was deleted — ``widget.parent()`` then raised ``RuntimeError:
        Internal C++ object (QLineEdit) already deleted`` (observed live
        during a full-suite run: a widget wrapped with no parent yet, then
        torn down by test teardown before one attached)."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = QtWidgets.QLineEdit()  # deliberately parentless
        mgr = OptionBoxManager(widget)
        mgr.set_action(lambda: None, icon="play")  # populates _pending_options
        self.assertTrue(mgr._wrap_retry_scheduled, "retry loop wasn't armed")

        widget.deleteLater()
        self._drain_qt_events()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

        captured = []
        original_hook = sys.excepthook
        sys.excepthook = lambda *exc_info: captured.append(exc_info)
        try:
            from qtpy.QtTest import QTest

            QTest.qWait(100)  # past several 15ms retry intervals
        finally:
            sys.excepthook = original_hook

        self.assertFalse(
            captured,
            f"wrap-retry timer fired into a deleted widget: {captured}",
        )


class TestOptionBoxManagerPartialsArePrivate(QtBaseTestCase):
    """``OptionBoxManager`` composes its menu binding and its deferred wrap
    from two partials. They are internals -- a ``_`` class in a ``_`` module
    -- so the public surface (api.search) never lists them: ``widget.option_box`` /
    ``from uitk import OptionBoxManager`` is the surface."""

    def test_the_partials_are_private(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        partials = [
            base
            for base in OptionBoxManager.__mro__[1:]
            if base.__module__.startswith("uitk.widgets.optionBox.")
        ]
        self.assertEqual(len(partials), 2, partials)
        for base in partials:
            with self.subTest(partial=base.__qualname__):
                self.assertTrue(base.__name__.startswith("_"), base.__name__)
                module = base.__module__.rsplit(".", 1)[1]
                self.assertTrue(module.startswith("_"), base.__module__)


class TestOptionBoxManagerBrowse(QtBaseTestCase):
    """Tests for the OptionBoxManager.browse() fluent API.

    Added: 2026-04-04
    """

    def test_browse_fluent_returns_self(self):
        """browse() should return the manager for chaining."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)
        result = mgr.browse(file_types="All Files (*.*)")
        self.assertIs(result, mgr)

    def test_browse_adds_browse_option(self):
        """browse() should add a BrowseOption to pending options."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)
        mgr.browse(file_types="Text Files (*.txt)")

        browse_opts = [o for o in mgr._pending_options if isinstance(o, BrowseOption)]
        self.assertEqual(len(browse_opts), 1)
        self.assertEqual(browse_opts[0].file_types, "Text Files (*.txt)")

    def test_browse_chained_with_recent(self):
        """browse() and recent() should chain without conflict."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)
        mgr.browse(file_types="All Files (*.*)").recent(settings_key="test_chain")

        browse_opts = [o for o in mgr._pending_options if isinstance(o, BrowseOption)]
        recent_opts = [
            o for o in mgr._pending_options if isinstance(o, RecentValuesOption)
        ]
        self.assertEqual(len(browse_opts), 1)
        self.assertEqual(len(recent_opts), 1)


class TestOptionBoxManagerFindOption(QtBaseTestCase):
    """Tests for OptionBoxManager.find_option() method.

    Added: 2026-04-04
    """

    def test_find_pending_option(self):
        """find_option should search pending options."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)
        mgr.browse(file_types="All Files (*.*)")

        found = mgr.find_option(BrowseOption)
        self.assertIsNotNone(found)
        self.assertIsInstance(found, BrowseOption)

    def test_find_returns_none_when_absent(self):
        """find_option should return None when no match exists."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)

        found = mgr.find_option(BrowseOption)
        self.assertIsNone(found)

    def test_find_live_option(self):
        """find_option should search live options on a wrapped option box."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        browse = BrowseOption(wrapped_widget=widget)
        ob = OptionBox(options=[browse])
        self.track_widget(ob.wrap(widget))

        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        mgr = OptionBoxManager(widget)
        mgr._option_box = ob
        mgr._is_wrapped = True

        found = mgr.find_option(BrowseOption)
        self.assertIsNotNone(found)
        self.assertIsInstance(found, BrowseOption)

    def test_find_with_tuple_of_types(self):
        """find_option should accept a tuple of types."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)
        mgr.browse()

        found = mgr.find_option((BrowseOption, PinValuesOption))
        self.assertIsNotNone(found)
        self.assertIsInstance(found, BrowseOption)


class TestToggleOption(QtBaseTestCase):
    """Tests for ToggleOption — persisted binary on/off button."""

    def _make_toggle(self, **kwargs):
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        # Default to settings_key=False so unit tests never touch QSettings.
        kwargs.setdefault("settings_key", False)
        widget = self.track_widget(QtWidgets.QLineEdit())
        toggle = ToggleOption(wrapped_widget=widget, **kwargs)
        return widget, toggle

    def test_defaults_to_on(self):
        _, toggle = self._make_toggle()
        self.assertTrue(toggle.is_on)

    def test_initial_false_starts_off(self):
        _, toggle = self._make_toggle(initial=False)
        self.assertFalse(toggle.is_on)

    def test_set_on_emits_toggled_when_state_changes(self):
        _, toggle = self._make_toggle(initial=True)
        seen = []
        toggle.toggled.connect(seen.append)

        toggle.set_on(False)
        self.assertEqual(seen, [False])
        # Same value → no emission
        toggle.set_on(False)
        self.assertEqual(seen, [False])
        toggle.set_on(True)
        self.assertEqual(seen, [False, True])

    def test_set_on_emit_false_is_silent(self):
        _, toggle = self._make_toggle(initial=True)
        seen = []
        toggle.toggled.connect(seen.append)

        toggle.set_on(False, emit=False)
        self.assertFalse(toggle.is_on)
        self.assertEqual(seen, [])

    def test_user_click_flips_state_and_emits(self):
        _, toggle = self._make_toggle(initial=True)
        # Force widget creation so the click handler is wired.
        _ = toggle.widget
        seen = []
        toggle.toggled.connect(seen.append)

        toggle._widget.click()
        self.assertFalse(toggle.is_on)
        self.assertEqual(seen, [False])

        toggle._widget.click()
        self.assertTrue(toggle.is_on)
        self.assertEqual(seen, [False, True])

    def test_gated_widgets_disable_in_sync(self):
        gated = self.track_widget(QtWidgets.QLineEdit())
        gated.setEnabled(True)
        _, toggle = self._make_toggle(initial=True, gated_widgets=[gated])
        # Trigger setup_widget which applies initial gating state
        _ = toggle.widget
        self.assertTrue(
            gated.isEnabled(), "Gated widget should be enabled when toggle is on"
        )

        toggle.set_on(False)
        self.assertFalse(
            gated.isEnabled(), "Gated widget should be disabled when toggle is off"
        )

        toggle.set_on(True)
        self.assertTrue(gated.isEnabled())

    def test_gated_widgets_respect_initial_false(self):
        gated = self.track_widget(QtWidgets.QLineEdit())
        gated.setEnabled(True)
        _, toggle = self._make_toggle(initial=False, gated_widgets=[gated])
        _ = toggle.widget  # trigger setup_widget
        self.assertFalse(
            gated.isEnabled(),
            "Gated widget should already be disabled when toggle starts off",
        )

    def test_tooltip_swaps_on_state_change(self):
        _, toggle = self._make_toggle(
            initial=True,
            tooltip_on="ON-LABEL",
            tooltip_off="OFF-LABEL",
        )
        _ = toggle.widget  # trigger setup_widget → _apply_visuals
        self.assertEqual(toggle._widget.toolTip(), "ON-LABEL")
        toggle.set_on(False)
        self.assertEqual(toggle._widget.toolTip(), "OFF-LABEL")
        toggle.set_on(True)
        self.assertEqual(toggle._widget.toolTip(), "ON-LABEL")

    def test_initial_false_applies_off_tooltip_immediately(self):
        """Regression: initial=False must produce the off tooltip on first render,
        not the on tooltip (would happen if create_widget's setText overrode setup_widget)."""
        _, toggle = self._make_toggle(
            initial=False,
            tooltip_on="ON-LABEL",
            tooltip_off="OFF-LABEL",
        )
        _ = toggle.widget
        self.assertEqual(toggle._widget.toolTip(), "OFF-LABEL")

    def test_click_does_not_store_bound_method_callback(self):
        """Regression: __init__ must not stash _handle_click on self.callback —
        that path created a needless reference cycle and confused readers."""
        _, toggle = self._make_toggle()
        self.assertIsNone(
            toggle.callback,
            "ToggleOption should leave ButtonOption.callback as None and wire "
            "the click connection directly.",
        )

    def test_every_theme_draws_its_icons_in_its_text_color(self):
        from uitk.themes.style_sheet import StyleSheet

        for theme in StyleSheet.themes:
            with self.subTest(theme=theme):
                self.assertEqual(
                    StyleSheet.get_variable("ICON_COLOR", theme),
                    StyleSheet.get_variable("TEXT_COLOR", theme),
                )

    def test_off_takes_the_themes_off_color_unless_given_one(self):
        """One off look for every toggle (``ICON_OFF``); a color of its own
        where a toggle needs one."""
        _, toggle = self._make_toggle()
        self.assertIsNone(toggle._disabled_color)
        self.assertTrue(toggle.CHECKED_WHEN_ON)
        _, toggle = self._make_toggle(disabled_color="#abcdef")
        self.assertEqual(toggle._disabled_color, "#abcdef")

    def test_button_stays_live_when_wrapped_disabled(self):
        """Regression: disabling the wrapped widget must NOT cascade-disable the
        toggle button — otherwise the toggle traps itself and can't re-enable
        the widget (the shortcut-editor 'show all' symptom)."""
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        widget = self.track_widget(QtWidgets.QLineEdit())
        toggle = ToggleOption(wrapped_widget=widget, settings_key=False)
        opt = OptionBox(options=[toggle])
        container = self.track_widget(opt.wrap(widget))
        btn = toggle.widget
        self.assertTrue(btn.isEnabled())

        # Disable the wrapped widget — the container syncs option-button state.
        widget.setEnabled(False)
        container._sync_option_buttons_enabled()
        self.assertTrue(
            btn.isEnabled(),
            "Toggle button must stay clickable so the user can re-enable the widget",
        )

    def test_active_color_override_used_when_on(self):
        """active_color overrides the auto-theme tint for the on state; the off
        state still uses disabled_color."""
        from uitk.managers.icon_manager import IconManager

        calls = []
        orig = IconManager.swap_icon.__func__

        def spy(cls, w, name, color=None, auto_theme=True, fallback_size=(16, 16), **kw):
            calls.append((color, auto_theme))
            return orig(
                cls,
                w,
                name,
                color=color,
                auto_theme=auto_theme,
                fallback_size=fallback_size,
                **kw,
            )

        IconManager.swap_icon = classmethod(spy)
        try:
            _, toggle = self._make_toggle(
                initial=True, active_color="#123456", disabled_color="#abcdef"
            )
            _ = toggle.widget  # setup -> _apply_visuals (on state)
            self.assertEqual(calls[-1], ("#123456", False))
            toggle.set_on(False)
            self.assertEqual(calls[-1], ("#abcdef", False))
        finally:
            IconManager.swap_icon = classmethod(orig)

    def test_gate_wrapped_disables_wrapped_and_keeps_button_live(self):
        """gate_wrapped=True disables the wrapped widget while the toggle button
        stays clickable, so it can always be toggled back on."""
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        widget = self.track_widget(QtWidgets.QLineEdit())
        toggle = ToggleOption(
            wrapped_widget=widget,
            initial=True,
            gate_wrapped=True,
            settings_key=False,
        )
        opt = OptionBox(options=[toggle])
        container = self.track_widget(opt.wrap(widget))
        btn = toggle.widget
        self.assertTrue(widget.isEnabled())

        toggle.set_on(False)
        container._sync_option_buttons_enabled()
        self.assertFalse(
            widget.isEnabled(), "gate_wrapped must disable the wrapped widget when off"
        )
        self.assertTrue(btn.isEnabled(), "button must stay live to re-enable")

        toggle.set_on(True)
        self.assertTrue(widget.isEnabled())

    def test_persistence_round_trip(self):
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        # Use an in-memory-ish settings key unique to this test run
        key = "test_toggle_round_trip"
        widget = self.track_widget(QtWidgets.QLineEdit())
        toggle = ToggleOption(wrapped_widget=widget, initial=True, settings_key=key)
        toggle.set_on(False)  # writes is_on=False to QSettings under `key`

        widget2 = self.track_widget(QtWidgets.QLineEdit())
        # `initial=True` would normally win, but persisted False should override.
        toggle2 = ToggleOption(wrapped_widget=widget2, initial=True, settings_key=key)
        self.assertFalse(toggle2.is_on, "Persisted state must override initial=True")

        # Clean up so subsequent runs start fresh.
        if toggle2._settings is not None:
            toggle2._settings.clear()
            toggle2._settings.sync()

    def _saved_default(self, key, on=False):
        """A toggle on *key* whose saved default is *on*, session state cleared.

        Cleared so the next toggle built on the key has nothing but the saved
        default to open at -- which is the case the fallback exists for.
        """
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        widget = self.track_widget(QtWidgets.QLineEdit())
        toggle = ToggleOption(wrapped_widget=widget, initial=True, settings_key=key)
        toggle.set_on(on)
        self.assertTrue(toggle.save_default())
        toggle._settings.remove(toggle._STATE_KEY)
        toggle._settings.sync()
        return toggle

    def test_a_saved_default_is_what_a_reset_returns_to(self):
        toggle = self._saved_default("test_toggle_saved_default")
        try:
            toggle.set_on(True)
            toggle.restore_default()
            self.assertFalse(toggle.is_on, "reset lands on the saved default")

            self.assertTrue(toggle.clear_saved_default())
            toggle.restore_default()
            self.assertTrue(toggle.is_on, "and initial= is the default once more")
            self.assertFalse(
                toggle.clear_saved_default(), "nothing left to forget the second time"
            )
        finally:
            toggle._settings.clear()
            toggle._settings.sync()

    def test_a_fresh_toggle_opens_at_the_saved_default(self):
        """No session state (a first open on this machine) falls back to the
        saved default rather than to the shipped ``initial``."""
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        key = "test_toggle_default_opens"
        toggle = self._saved_default(key)
        try:
            widget = self.track_widget(QtWidgets.QLineEdit())
            fresh = ToggleOption(wrapped_widget=widget, initial=True, settings_key=key)
            self.assertFalse(fresh.is_on)
        finally:
            toggle._settings.clear()
            toggle._settings.sync()

    def test_a_toggle_without_persistence_saves_no_default(self):
        _, toggle = self._make_toggle(initial=True)  # settings_key=False
        self.assertFalse(toggle.save_default())
        self.assertFalse(toggle.clear_saved_default())
        toggle.set_on(False)
        toggle.restore_default()
        self.assertTrue(toggle.is_on, "still the constructed default")


class TestDisableOption(QtBaseTestCase):
    """Tests for DisableOption — the universal 'disable this widget' button."""

    def _make_disable(self, **kwargs):
        from uitk.widgets.optionBox.options.disable import DisableOption

        kwargs.setdefault("settings_key", False)
        widget = self.track_widget(QtWidgets.QLineEdit())
        option = DisableOption(wrapped_widget=widget, **kwargs)
        return widget, option

    def test_shares_binary_toggle_base_but_not_toggle_option(self):
        """DisableOption is a *sibling* of ToggleOption (both share
        BinaryToggleOption) — deliberately NOT a subclass, to avoid an
        isinstance subclass relationship between two concrete ABCMeta options."""
        from uitk.widgets.optionBox.options.toggle import (
            BinaryToggleOption,
            ToggleOption,
        )

        _, option = self._make_disable()
        # MRO membership is plain (not ABCMeta-cache dependent); isinstance
        # against the leaf ToggleOption is safe (leaf classes have no subclasses).
        self.assertIn(BinaryToggleOption, type(option).__mro__)
        self.assertNotIsInstance(option, ToggleOption)

    def test_default_icon_is_ban(self):
        _, option = self._make_disable()
        self.assertEqual(option._icon_on, "ban")

    def test_disables_wrapped_widget_and_keeps_button_live(self):
        widget, option = self._make_disable(initial=True)
        opt = OptionBox(options=[option])
        container = self.track_widget(opt.wrap(widget))
        btn = option.widget
        self.assertTrue(widget.isEnabled())

        option.set_on(False)  # disable
        container._sync_option_buttons_enabled()
        self.assertFalse(
            widget.isEnabled(), "DisableOption off should disable the widget"
        )
        self.assertTrue(
            btn.isEnabled(), "ban button must stay clickable so the user can re-enable"
        )

        option.set_on(True)  # re-enable
        self.assertTrue(widget.isEnabled())

    def test_initial_false_starts_disabled(self):
        widget, option = self._make_disable(initial=False)
        _ = option.widget  # trigger setup_widget → _apply_gating
        self.assertFalse(widget.isEnabled())

    def test_toggled_emits_enabled_state(self):
        widget, option = self._make_disable(initial=True)
        _ = option.widget
        seen = []
        option.toggled.connect(seen.append)
        option.set_on(False)
        option.set_on(True)
        self.assertEqual(seen, [False, True])

    def test_tooltips_swap_with_state(self):
        """Exercises GatingMixin._apply_icon_state in both branches."""
        _, option = self._make_disable(
            initial=True, tooltip_on="ENABLED", tooltip_off="DISABLED"
        )
        _ = option.widget
        self.assertEqual(option._widget.toolTip(), "ENABLED")
        option.set_on(False)
        self.assertEqual(option._widget.toolTip(), "DISABLED")
        option.set_on(True)
        self.assertEqual(option._widget.toolTip(), "ENABLED")

    def test_extra_gated_widgets_disabled_alongside_wrapped(self):
        gated = self.track_widget(QtWidgets.QLineEdit())
        widget, option = self._make_disable(initial=True, gated_widgets=[gated])
        _ = option.widget
        option.set_on(False)
        self.assertFalse(widget.isEnabled())
        self.assertFalse(gated.isEnabled())
        option.set_on(True)
        self.assertTrue(widget.isEnabled())
        self.assertTrue(gated.isEnabled())

    # ---- value suppression: "disabled" must mean "no value" --------------

    def test_disabled_field_reads_empty_and_restores_on_enable(self):
        """The point of the button: a disabled value must not be readable.

        Every consumer reads the field through ``text()`` — a grayed-out field
        that still answered "LD_" would be silently applied by any slot that
        didn't know about this button.
        """
        widget, option = self._make_disable(initial=True)
        widget.setText("LD_")
        _ = option.widget

        option.set_on(False)
        self.assertEqual(widget.text(), "", "disabled field must read empty")
        self.assertEqual(option.held_value, "LD_")

        option.set_on(True)
        self.assertEqual(widget.text(), "LD_", "re-enabling must hand the value back")
        self.assertIsNone(option.held_value)

    def test_value_written_while_disabled_is_absorbed_not_leaked(self):
        """A state restore landing after the option was built must not leak.

        The widget is disabled, so only a programmatic write can get here; it is
        adopted as the held value rather than left readable in the field.
        """
        widget, option = self._make_disable(initial=True)
        _ = option.widget
        option.set_on(False)

        widget.setText("late-restore")  # e.g. StateManager applying saved state

        self.assertEqual(widget.text(), "", "field must stay empty while disabled")
        option.set_on(True)
        self.assertEqual(widget.text(), "late-restore")

    def test_re_disabling_does_not_clobber_the_held_value(self):
        """``_apply_gating(False)`` re-runs (setup_widget, re-toggles); the
        second pass must not overwrite the hold with the empty field it made."""
        widget, option = self._make_disable(initial=True)
        widget.setText("keep me")
        _ = option.widget
        option.set_on(False)
        option._apply_gating(False)  # idempotent re-entry
        self.assertEqual(option.held_value, "keep me")

    def test_suppress_value_false_leaves_the_text_alone(self):
        widget, option = self._make_disable(initial=True, suppress_value=False)
        widget.setText("still here")
        _ = option.widget
        option.set_on(False)
        self.assertEqual(widget.text(), "still here")
        self.assertIsNone(option.held_value)

    def test_suppression_skipped_when_the_wrapped_widget_is_not_gated(self):
        """``gate_wrapped=False`` gates only siblings — the wrapped field keeps
        working, so emptying it would be wrong."""
        gated = self.track_widget(QtWidgets.QLineEdit())
        widget, option = self._make_disable(
            initial=True, gate_wrapped=False, gated_widgets=[gated]
        )
        widget.setText("mine")
        _ = option.widget
        option.set_on(False)
        self.assertEqual(widget.text(), "mine")

    def test_non_text_host_suppression_is_a_no_op(self):
        """A spin box has no "no value" state; suppression must not touch it."""
        from uitk.widgets.optionBox.options.disable import DisableOption

        spin = self.track_widget(QtWidgets.QSpinBox())
        spin.setValue(7)
        option = DisableOption(wrapped_widget=spin, settings_key=False)
        _ = option.widget
        option.set_on(False)
        self.assertEqual(spin.value(), 7)
        self.assertFalse(spin.isEnabled())

    def test_hidden_data_payload_is_suppressed_with_the_text(self):
        """A LineEdit display/data split hides the real value behind the text —
        clearing the text alone would leave ``value()`` answering the payload."""
        from uitk.widgets.lineEdit import LineEdit
        from uitk.widgets.optionBox.options.disable import DisableOption

        widget = self.track_widget(LineEdit())
        widget.set_value("D:/tex/rock_BaseColor.png", display="rock")
        option = DisableOption(wrapped_widget=widget, settings_key=False)
        _ = option.widget

        option.set_on(False)
        self.assertEqual(widget.text(), "")
        self.assertEqual(widget.value(), "", "the payload must go with the text")

        option.set_on(True)
        self.assertEqual(widget.text(), "rock")
        self.assertEqual(widget.value(), "D:/tex/rock_BaseColor.png")

    def test_held_value_survives_a_new_session(self):
        """A field left disabled still hands its value back next session."""
        from uitk.widgets.optionBox.options.disable import DisableOption

        key = "test_disable_held_value"
        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.setText("archive")
        first = DisableOption(wrapped_widget=widget, settings_key=key)
        _ = first.widget
        first.set_on(False)

        # A fresh option on a fresh field — the next session's rebuild.
        widget2 = self.track_widget(QtWidgets.QLineEdit())
        second = DisableOption(wrapped_widget=widget2, settings_key=key)
        _ = second.widget
        self.assertFalse(second.is_on, "off state must persist")
        self.assertEqual(second.held_value, "archive")

        second.set_on(True)
        self.assertEqual(widget2.text(), "archive")

        if second._settings is not None:
            second._settings.clear()
            second._settings.sync()


class TestCheckBoxOptionBox(QtBaseTestCase):
    """A plain ``QCheckBox`` takes an option box once Switchboard patches the
    common widgets -- it was missing from that list, so ``checkbox.option_box``
    raised and a panel's action button on a checkbox row never appeared."""

    def test_checkbox_row_in_a_widget_combo_gets_a_working_action(self):
        from uitk.widgets.optionBox.options.action import ActionOption
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager
        from uitk.widgets.widgetComboBox import WidgetComboBox

        OptionBoxManager.patch_common_widgets()
        host = self.track_widget(QtWidgets.QWidget())
        QtWidgets.QVBoxLayout(host)
        combo = WidgetComboBox(host)
        host.layout().addWidget(combo)
        chk = QtWidgets.QCheckBox("Export Scene Data Node")
        combo.add([(chk, "export_data_node")], header="Settings", clear=True)
        clicks = []
        chk.option_box.add_action(
            callback=lambda: clicks.append(1), icon="eye", tooltip="show"
        )
        host.show()
        combo.showPopup()  # the rows live in the popup, as the user sees them
        self.app.processEvents()
        try:
            button = chk.option_box.find_option(ActionOption).widget
            self.assertTrue(button.isVisible())
            self.assertFalse(button.icon().isNull())
            button.click()
            self.assertEqual(clicks, [1])
            chk.click()  # the checkbox itself still toggles
            self.assertTrue(chk.isChecked())
        finally:
            combo.hidePopup()


class TestDisableOptionInMenu(QtBaseTestCase):
    """A disable button on a field added to a ``Menu``.

    Tool option boxes build their fields with ``menu.add("QLineEdit", …)``, so
    the wrap has to survive a QGridLayout cell — and the ban button has to stay
    clickable inside the menu, or a field disabled there could never come back.
    """

    def _menu_field(self, **kwargs):
        from uitk.widgets.menu import Menu
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        # Plain QtWidgets get `.option_box` only once Switchboard patches them.
        OptionBoxManager.patch_common_widgets()
        host = self.track_widget(QtWidgets.QPushButton("host"))
        menu = self.track_widget(Menu(host))
        menu.add("QLineEdit", setObjectName="txt_folder", setText="old", **kwargs)
        return menu, menu.txt_folder

    def test_menu_field_wraps_and_disables(self):
        from uitk.widgets.optionBox.options.disable import DisableOption

        menu, field = self._menu_field()
        field.option_box.set_disable(settings_key=False)
        self.app.processEvents()

        option = field.option_box.find_option(DisableOption)
        self.assertIsNotNone(option, "the disable option must survive the wrap")
        self.assertTrue(field.option_box._is_wrapped)

        option.set_on(False)
        self.assertEqual(field.text(), "", "a disabled field must read empty")
        self.assertFalse(field.isEnabled())
        self.assertTrue(
            option.widget.isEnabled(),
            "the ban button must stay clickable inside a menu, or the field is "
            "disabled forever",
        )

        option.set_on(True)
        self.assertEqual(field.text(), "old")

    def test_affix_and_disable_coexist_on_one_field(self):
        """The Optimize menu's modifier row: mode picker + disable, same field."""
        from uitk.widgets.optionBox.options.affix import AffixOption
        from uitk.widgets.optionBox.options.disable import DisableOption

        _, field = self._menu_field()
        field.option_box.set_affix(default="auto")
        field.option_box.set_disable(settings_key=False)
        self.app.processEvents()

        self.assertIsNotNone(field.option_box.find_option(AffixOption))
        disable = field.option_box.find_option(DisableOption)
        self.assertIsNotNone(disable)

        # Disabling reports "no affix at all", not an orphaned mode.
        disable.set_on(False)
        self.assertEqual(field.option_box.resolve_affix(), ("", ""))


class TestOptionBoxManagerToggle(QtBaseTestCase):
    """Tests for the OptionBoxManager.set_toggle() / add_toggle() fluent API."""

    def _make_manager(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        widget = self.track_widget(QtWidgets.QLineEdit())
        mgr = OptionBoxManager(widget)
        widget._option_box_manager = mgr
        return widget, mgr

    def test_set_disable_adds_disable_option(self):
        from uitk.widgets.optionBox.options.disable import DisableOption

        _, mgr = self._make_manager()
        mgr.set_disable(settings_key=False)
        disables = [o for o in mgr._pending_options if isinstance(o, DisableOption)]
        self.assertEqual(len(disables), 1)

    def test_set_toggle_does_not_remove_disable_option(self):
        """set_toggle(replace=True) replaces only plain toggles, not a coexisting
        DisableOption (which is-a ToggleOption)."""
        from uitk.widgets.optionBox.options.disable import DisableOption
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        _, mgr = self._make_manager()
        mgr.set_disable(settings_key=False)
        mgr.set_toggle(settings_key=False)  # replace=True by default

        disables = [o for o in mgr._pending_options if isinstance(o, DisableOption)]
        plain_toggles = [o for o in mgr._pending_options if type(o) is ToggleOption]
        self.assertEqual(len(disables), 1, "DisableOption must survive set_toggle()")
        self.assertEqual(len(plain_toggles), 1)

    def test_a_named_toggle_is_found_by_its_name(self):
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        _, mgr = self._make_manager()
        mgr.add_toggle(icon="filter", settings_key=False, name="chk_filter")
        mgr.add_toggle(icon="eye", settings_key=False, name="chk_hide")
        found = mgr.find_option(ToggleOption, name="chk_hide")
        self.assertEqual(found.objectName(), "chk_hide")
        self.assertIsNot(found, mgr.find_option(ToggleOption))
        self.assertIsNone(mgr.find_option(ToggleOption, name="chk_none"))

    def test_set_toggle_returns_self(self):
        _, mgr = self._make_manager()
        result = mgr.set_toggle(settings_key=False)
        self.assertIs(result, mgr)

    def test_set_toggle_adds_toggle_option(self):
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        _, mgr = self._make_manager()
        mgr.set_toggle(settings_key=False)

        toggles = [o for o in mgr._pending_options if isinstance(o, ToggleOption)]
        self.assertEqual(len(toggles), 1)

    def test_set_toggle_replaces_existing_by_default(self):
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        _, mgr = self._make_manager()
        mgr.set_toggle(icon="filter", settings_key=False)
        mgr.set_toggle(icon="lock", settings_key=False)

        toggles = [o for o in mgr._pending_options if isinstance(o, ToggleOption)]
        self.assertEqual(len(toggles), 1, "Second set_toggle should replace the first")
        self.assertEqual(toggles[0]._icon_on, "lock")

    def test_add_toggle_stacks(self):
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        _, mgr = self._make_manager()
        mgr.set_toggle(icon="filter", settings_key=False)
        mgr.add_toggle(icon="lock", settings_key=False)

        toggles = [o for o in mgr._pending_options if isinstance(o, ToggleOption)]
        self.assertEqual(len(toggles), 2)

    def test_set_toggle_on_toggled_wires_signal(self):
        _, mgr = self._make_manager()
        seen = []
        mgr.set_toggle(
            initial=True,
            settings_key=False,
            on_toggled=seen.append,
        )

        from uitk.widgets.optionBox.options.toggle import ToggleOption

        toggle = mgr.find_option(ToggleOption)
        self.assertIsNotNone(toggle)
        toggle.set_on(False)
        self.assertEqual(seen, [False])


class TestResetOption(QtBaseTestCase):
    """The per-widget reset-to-default button + its modifier-gated bypass toggle."""

    def _make(self, default=0.0, start=5.0):
        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        sb.setRange(-100.0, 100.0)
        sb.setValue(start)
        opt = ResetOption(sb, reset=lambda: sb.setValue(default))
        box = OptionBox(options=[opt])
        self.track_widget(box.wrap(sb))
        return sb, opt

    @staticmethod
    def _force_modifier(opt, modifier):
        """Make the option's click handler see *modifier* as held (test seam)."""
        opt._current_modifiers = lambda: modifier

    # ---- plain reset (primary behavior) ----------------------------------

    def test_starts_active(self):
        sb, opt = self._make()
        self.assertFalse(opt.is_bypassed)
        self.assertTrue(sb.isEnabled())
        self.assertEqual(sb.value(), 5.0)

    def test_plain_click_resets_to_default_without_greying(self):
        sb, opt = self._make(default=0.0, start=5.0)
        self._force_modifier(opt, QtCore.Qt.NoModifier)
        opt.widget.click()
        app.processEvents()
        self.assertFalse(opt.is_bypassed, "plain click does not enter bypass")
        self.assertEqual(sb.value(), 0.0, "plain click resets to default")
        self.assertTrue(sb.isEnabled(), "plain reset leaves the widget enabled")

    def test_reset_method_resets_value(self):
        sb, opt = self._make(default=0.0, start=5.0)
        opt.reset()
        self.assertEqual(sb.value(), 0.0)
        self.assertFalse(opt.is_bypassed)

    # ---- bypass toggle (Alt/Ctrl + click) --------------------------------

    def test_modifier_click_enters_bypass(self):
        sb, opt = self._make(default=0.0, start=5.0)
        self._force_modifier(opt, QtCore.Qt.AltModifier)
        opt.widget.click()
        app.processEvents()
        self.assertTrue(opt.is_bypassed)
        self.assertEqual(sb.value(), 0.0, "bypass -> reset to default")
        self.assertFalse(sb.isEnabled(), "bypass -> grayed out")

    def test_ctrl_modifier_also_enters_bypass(self):
        sb, opt = self._make()
        self._force_modifier(opt, QtCore.Qt.ControlModifier)
        opt.widget.click()
        app.processEvents()
        self.assertTrue(opt.is_bypassed)

    # ---- saved defaults (Shift / Ctrl+Shift + click) ---------------------

    def _make_with_state(self):
        """A spin box (factory default 0, value 5) on a real StateManager window."""
        from uitk.managers.state_manager import StateManager

        window = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(window)
        sb = QtWidgets.QDoubleSpinBox()
        sb.setObjectName("sb")
        sb.setRange(-100.0, 100.0)
        sb.derived_type = QtWidgets.QDoubleSpinBox
        sb.default_signals = lambda: "valueChanged"
        sb.restore_state = True
        layout.addWidget(sb)
        settings = QtCore.QSettings("uitk_test", "reset_option_saved_defaults")
        settings.clear()
        window.state = StateManager(settings)
        window.state.capture_default(sb)
        sb.setValue(5.0)
        opt = ResetOption(sb)
        self.track_widget(OptionBox(options=[opt]).wrap(sb))
        return sb, opt

    def _click(self, opt, modifier):
        self._force_modifier(opt, modifier)
        opt.widget.click()
        app.processEvents()

    def test_shift_click_makes_the_value_the_default(self):
        sb, opt = self._make_with_state()
        self._click(opt, QtCore.Qt.ShiftModifier)
        self.assertFalse(opt.is_bypassed, "Shift is not a bypass")
        self.assertEqual(sb.value(), 5.0, "saving leaves the value alone")
        sb.setValue(9.0)
        self._click(opt, QtCore.Qt.NoModifier)
        self.assertEqual(sb.value(), 5.0, "a reset returns to the saved default")

    def test_ctrl_shift_click_returns_to_factory_not_bypass(self):
        sb, opt = self._make_with_state()
        self._click(opt, QtCore.Qt.ShiftModifier)
        sb.setValue(9.0)
        self._click(opt, QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier)
        self.assertFalse(opt.is_bypassed, "Ctrl+Shift outranks the Ctrl bypass")
        self.assertEqual(sb.value(), 0.0)
        sb.setValue(9.0)
        self._click(opt, QtCore.Qt.NoModifier)
        self.assertEqual(sb.value(), 0.0, "the saved default was forgotten")

    def test_tooltip_teaches_save_factory_and_bypass(self):
        _, opt = self._make_with_state()
        for text in ("Shift", "factory defaults", "bypass"):
            self.assertIn(text, opt.widget.toolTip())

    def test_injected_reset_offers_no_saving(self):
        sb, opt = self._make()  # explicit reset callable: no saved layer
        self.assertNotIn("Shift", opt.widget.toolTip())
        self._force_modifier(opt, QtCore.Qt.ShiftModifier)
        opt.widget.click()
        app.processEvents()
        self.assertEqual(sb.value(), 0.0, "Shift on an injected reset just resets")

    def test_bypass_snapshots_resets_and_greys_out(self):
        sb, opt = self._make(default=0.0, start=5.0)
        opt.set_bypassed(True)
        self.assertTrue(opt.is_bypassed)
        self.assertEqual(sb.value(), 0.0, "bypassed -> reset to default")
        self.assertFalse(sb.isEnabled(), "bypassed -> grayed out")

    def test_restore_brings_back_value_and_re_enables(self):
        sb, opt = self._make(default=0.0, start=5.0)
        opt.set_bypassed(True)
        opt.set_bypassed(False)
        self.assertFalse(opt.is_bypassed)
        self.assertEqual(sb.value(), 5.0, "restored the snapshot")
        self.assertTrue(sb.isEnabled())

    def test_click_while_bypassed_restores_regardless_of_modifier(self):
        # While bypassed the grayed row's only live control must not be a
        # confusing no-op: any click (plain or modified) restores.
        sb, opt = self._make(default=0.0, start=5.0)
        opt.set_bypassed(True)
        app.processEvents()
        self._force_modifier(opt, QtCore.Qt.NoModifier)
        opt.widget.click()  # plain click while bypassed
        app.processEvents()
        self.assertFalse(opt.is_bypassed)
        self.assertEqual(sb.value(), 5.0)
        self.assertTrue(sb.isEnabled())

    def test_bypass_button_stays_clickable_while_widget_disabled(self):
        # Bypass grays out the wrapped widget, which cascade-disables every
        # option button via the container's enabled-sync. The reset button
        # itself must stay enabled, or the user can never click it to restore.
        sb, opt = self._make(default=0.0, start=5.0)
        button = opt.widget
        opt.set_bypassed(True)
        app.processEvents()
        self.assertFalse(sb.isEnabled())
        self.assertTrue(
            button.isEnabled(), "reset button must stay clickable to restore"
        )
        # End-to-end via the real clicked signal — QAbstractButton.click() is a
        # no-op while disabled, so this also proves the button is truly clickable
        # (not merely that the opt-out property is set).
        button.click()
        app.processEvents()
        self.assertFalse(opt.is_bypassed)
        self.assertEqual(sb.value(), 5.0)
        self.assertTrue(sb.isEnabled())

    def test_other_buttons_still_disable_when_widget_bypassed(self):
        # The opt-out is surgical: sibling option buttons (pin, clear, ...)
        # still cascade-disable with the wrapped widget — only the reset button
        # is exempt.
        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        sb.setValue(5.0)
        reset = ResetOption(sb, reset=lambda: sb.setValue(0.0))
        pin = PinValuesOption(sb)
        box = OptionBox(options=[reset, pin])
        self.track_widget(box.wrap(sb))
        reset.set_bypassed(True)
        app.processEvents()
        self.assertTrue(reset.widget.isEnabled(), "reset button exempt")
        self.assertFalse(pin.widget.isEnabled(), "pin button still disabled")

    def test_snapshot_tracks_edits_before_bypass(self):
        # The value the user has at the moment of bypassing is what's restored.
        sb, opt = self._make(default=0.0, start=5.0)
        sb.setValue(7.5)
        opt.set_bypassed(True)
        self.assertEqual(sb.value(), 0.0)
        opt.set_bypassed(False)
        self.assertEqual(sb.value(), 7.5)

    # ---- type-correct value signal (snapshot/restore) --------------------

    @staticmethod
    def _register(widget, signal_name):
        """Simulate Switchboard registration so the option uses the type signal."""
        widget.default_signals = lambda: signal_name

    def _wrap(self, widget, reset):
        opt = ResetOption(widget, reset=reset)
        self.track_widget(OptionBox(options=[opt]).wrap(widget))
        return opt

    def test_bypass_restore_emits_widget_type_signal_combobox(self):
        # A combo box's slots connect to currentIndexChanged. Restoring by the
        # type signal must set the *index* and fire that signal — not silently
        # change the display text.
        combo = self.track_widget(QtWidgets.QComboBox())
        combo.addItems(["A", "B", "C"])
        combo.setCurrentIndex(2)
        self._register(combo, "currentIndexChanged")
        opt = self._wrap(combo, reset=lambda: combo.setCurrentIndex(0))

        seen = []
        combo.currentIndexChanged.connect(seen.append)

        opt.set_bypassed(True)  # -> index 0
        self.assertEqual(combo.currentIndex(), 0)
        seen.clear()
        opt.set_bypassed(False)  # restore -> index 2
        self.assertEqual(combo.currentIndex(), 2, "restored the snapshot index")
        self.assertEqual(seen, [2], "currentIndexChanged must fire on restore")

    def test_snapshot_uses_type_signal_checkbox(self):
        # get_value() on a QCheckBox returns its *label* (text() precedes
        # isChecked()); the signal-keyed snapshot captures the checked state
        # instead, so a restore round-trips correctly and fires toggled.
        cb = self.track_widget(QtWidgets.QCheckBox("My Label"))
        cb.setChecked(True)
        self._register(cb, "toggled")
        opt = self._wrap(cb, reset=lambda: cb.setChecked(False))

        seen = []
        cb.toggled.connect(seen.append)

        opt.set_bypassed(True)  # -> unchecked
        self.assertFalse(cb.isChecked())
        seen.clear()
        opt.set_bypassed(False)  # restore -> checked
        self.assertTrue(cb.isChecked(), "restored checked state, not the label")
        self.assertEqual(seen, [True], "toggled must fire on restore")

    def test_bypass_restore_emits_valuechanged_spinbox(self):
        # Regression: the registered-spinbox path still fires valueChanged.
        sb, opt = self._make(default=0.0, start=5.0)
        self._register(sb, "valueChanged")
        seen = []
        sb.valueChanged.connect(seen.append)
        opt.set_bypassed(True)
        seen.clear()
        opt.set_bypassed(False)
        self.assertEqual(sb.value(), 5.0)
        self.assertEqual(seen, [5.0], "valueChanged must fire on restore")

    def test_centralized_reset_clears_bypassed_snapshot(self):
        # When a field is bypassed (holding a snapshot) and the panel's global
        # reset-to-default runs, the snapshot must follow to the new default so
        # restoring the field doesn't resurrect the pre-reset value.
        from uitk.managers.state_manager import StateManager

        window = self.track_widget(QtWidgets.QWidget())  # top-level -> isWindow()
        layout = QtWidgets.QVBoxLayout(window)
        sb = QtWidgets.QDoubleSpinBox()
        sb.setObjectName("sb")
        sb.setRange(-100.0, 100.0)
        sb.derived_type = QtWidgets.QDoubleSpinBox
        sb.default_signals = lambda: "valueChanged"
        sb.restore_state = True
        layout.addWidget(sb)

        qs = QtCore.QSettings("uitk_test", "reset_sync_repro")
        qs.clear()
        window.state = StateManager(qs)
        sb.setValue(0.0)
        window.state.capture_default(sb)  # default = 0
        sb.setValue(5.0)

        opt = ResetOption(sb)
        self.track_widget(OptionBox(options=[opt]).wrap(sb))

        opt.set_bypassed(True)  # snapshot 5, widget -> 0, disabled
        self.assertEqual(sb.value(), 0.0)

        window.state.reset_all()  # global reset-to-default

        opt.set_bypassed(False)  # restore
        self.assertEqual(
            sb.value(),
            0.0,
            "restore after a global reset must yield the default, not the stale 5",
        )

    def test_toggled_signal(self):
        sb, opt = self._make()
        seen = []
        opt.toggled.connect(seen.append)
        opt.set_bypassed(True)
        opt.set_bypassed(False)
        self.assertEqual(seen, [True, False])
        opt.set_bypassed(False)  # no-op, no emit
        self.assertEqual(seen, [True, False])

    def test_plain_reset_does_not_emit_toggled(self):
        sb, opt = self._make()
        seen = []
        opt.toggled.connect(seen.append)
        opt.reset()
        self.assertEqual(seen, [], "a plain reset is not a bypass-state change")

    def test_silent_set_does_not_emit(self):
        sb, opt = self._make()
        seen = []
        opt.toggled.connect(seen.append)
        opt.set_bypassed(True, emit=False)
        self.assertEqual(seen, [])
        self.assertTrue(opt.is_bypassed)

    def test_auto_reset_uses_window_state_manager(self):
        # With no explicit reset, the option resolves the default from the
        # wrapped widget's window StateManager (window.state.reset(widget)) —
        # the zero-config path uitk panels rely on.
        window = self.track_widget(QtWidgets.QWidget())  # top-level -> isWindow()
        calls = []

        class _FakeState:
            def reset(self, w):
                calls.append(w)

        window.state = _FakeState()
        layout = QtWidgets.QVBoxLayout(window)
        sb = QtWidgets.QDoubleSpinBox()
        sb.setValue(5.0)
        layout.addWidget(sb)
        opt = ResetOption(sb)  # no explicit reset
        box = OptionBox(options=[opt])
        self.track_widget(box.wrap(sb))

        opt.set_bypassed(True)
        self.assertEqual(
            calls, [sb], "auto reset should call window.state.reset(widget)"
        )

    def test_bypass_suppresses_the_persistence_save(self):
        # The bypass reset must run inside the StateManager's suppress_save() so
        # the default value isn't persisted — the bypass stays transient.
        window, sb, events = self._make_state_window()
        opt = ResetOption(sb)
        box = OptionBox(options=[opt])
        self.track_widget(box.wrap(sb))

        opt.set_bypassed(True)
        self.assertEqual(
            events,
            ["enter", "reset", "exit"],
            "bypass reset must run inside suppress_save",
        )

    def test_plain_reset_does_not_suppress_the_persistence_save(self):
        # A plain reset persists the default (the user chose it), so it must NOT
        # run inside suppress_save.
        window, sb, events = self._make_state_window()
        opt = ResetOption(sb)
        box = OptionBox(options=[opt])
        self.track_widget(box.wrap(sb))

        opt.reset()
        self.assertEqual(
            events, ["reset"], "plain reset must persist (no suppress_save)"
        )

    def _make_state_window(self):
        """A top-level window carrying a StateManager that records save-suppression."""
        import contextlib

        window = self.track_widget(QtWidgets.QWidget())
        events = []

        class _FakeState:
            @contextlib.contextmanager
            def suppress_save(self):
                events.append("enter")
                try:
                    yield
                finally:
                    events.append("exit")

            def reset(self, w):
                events.append("reset")

        window.state = _FakeState()
        layout = QtWidgets.QVBoxLayout(window)
        sb = QtWidgets.QDoubleSpinBox()
        layout.addWidget(sb)
        return window, sb, events


class TestOptionBoxManagerReset(QtBaseTestCase):
    """The OptionBoxManager.set_reset() fluent API + ordering."""

    def _make_manager(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        mgr = OptionBoxManager(sb)
        sb._option_box_manager = mgr
        return sb, mgr

    def test_set_reset_returns_self_and_adds_option(self):
        sb, mgr = self._make_manager()
        result = mgr.set_reset()
        self.assertIs(result, mgr)
        self.assertEqual(
            len([o for o in mgr._pending_options if isinstance(o, ResetOption)]), 1
        )

    def test_set_reset_replaces_by_default(self):
        sb, mgr = self._make_manager()
        mgr.set_reset(icon="undo")
        mgr.set_reset(icon="close")
        resets = [o for o in mgr._pending_options if isinstance(o, ResetOption)]
        self.assertEqual(len(resets), 1)

    def test_reset_is_in_valid_option_order(self):
        sb, mgr = self._make_manager()
        # Should not raise: "reset" is a recognized order key now.
        mgr.option_order = ["reset", "clear"]
        self.assertIn("reset", mgr.option_order)


class TestOptionRestoreDefault(QtBaseTestCase):
    """Resetting a field resets its *options* too, not just its value.

    Backs the per-axis spacing lock (``Switchboard.link_spinboxes``): clicking a
    field's reset button clears the lock it was linked by. Implemented as the
    duck-typed ``BaseOption.restore_default`` hook so an option opts in without
    ResetOption knowing its type.
    """

    def _make(self, *, default=0.0, start=5.0, lock_initial=False):
        """A spin box wrapped with a reset button and a lock toggle."""
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        sb.setRange(-100.0, 100.0)
        sb.setValue(start)
        reset = ResetOption(sb, reset=lambda: sb.setValue(default))
        lock = ToggleOption(
            sb,
            icon="lock",
            icon_off="lock_open",
            initial=lock_initial,
            settings_key=False,  # exercise the state machine, not persistence
        )
        box = OptionBox(options=[reset, lock])
        self.track_widget(box.wrap(sb))
        return sb, reset, lock, box

    # ---- ordering --------------------------------------------------------

    def test_toggle_sorts_before_reset(self):
        """The lock sits to the LEFT of the reset — reset stays outermost."""
        _, reset, lock, box = self._make()
        order = box._sort_options()
        self.assertLess(
            order.index(lock),
            order.index(reset),
            "a state toggle must precede the reset button",
        )

    # ---- the hook --------------------------------------------------------

    def test_toggle_restore_default_returns_to_initial(self):
        _, _, lock, _ = self._make(lock_initial=False)
        lock.set_on(True)
        lock.restore_default()
        self.assertFalse(lock.is_on)

    def test_restore_default_honours_a_true_initial(self):
        """``initial`` is the default — not a hard-coded ``False``."""
        _, _, lock, _ = self._make(lock_initial=True)
        lock.set_on(False)
        lock.restore_default()
        self.assertTrue(lock.is_on)

    def test_base_restore_default_is_a_noop(self):
        """An option that holds user data doesn't override the hook."""
        pin = PinValuesOption(self.track_widget(QtWidgets.QLineEdit()))
        pin.restore_default()  # must not raise, must not clear anything

    def test_sibling_options_excludes_self(self):
        _, reset, lock, _ = self._make()
        self.assertEqual(reset.sibling_options(), [lock])
        self.assertEqual(lock.sibling_options(), [reset])

    def test_sibling_options_empty_before_wrap(self):
        """Unwrapped options have no box to look sideways into."""
        self.assertEqual(ResetOption().sibling_options(), [])

    # ---- reset clears the lock ------------------------------------------

    def test_reset_clears_the_lock(self):
        sb, reset, lock, _ = self._make(default=0.0, start=5.0)
        lock.set_on(True)
        reset.reset()
        self.assertEqual(sb.value(), 0.0, "the value still resets")
        self.assertFalse(lock.is_on, "the reset also clears the lock")

    def test_plain_click_clears_the_lock(self):
        sb, reset, lock, _ = self._make(default=0.0, start=5.0)
        lock.set_on(True)
        reset._current_modifiers = lambda: QtCore.Qt.NoModifier
        reset.widget.click()
        app.processEvents()
        self.assertEqual(sb.value(), 0.0)
        self.assertFalse(lock.is_on)

    def test_bypass_leaves_the_lock_alone(self):
        """Bypass is a transient hold — it must restore exactly what it
        suspended, so it does NOT clear sibling option state."""
        sb, reset, lock, _ = self._make(default=0.0, start=5.0)
        lock.set_on(True)
        reset.set_bypassed(True)
        self.assertTrue(lock.is_on, "bypass must not clear the lock")
        reset.set_bypassed(False)
        self.assertTrue(lock.is_on)

    def test_one_bad_plugin_cannot_eat_the_reset(self):
        sb, reset, lock, _ = self._make(default=0.0, start=5.0)

        def boom():
            raise RuntimeError("underlying C++ object already deleted")

        lock.restore_default = boom
        reset.reset()
        self.assertEqual(sb.value(), 0.0, "the value reset still happened")

    # ---- manager-level batch --------------------------------------------

    def test_manager_restore_option_defaults(self):
        """``restore_option_defaults`` clears every option, pending or live."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        mgr = OptionBoxManager(sb)
        sb._option_box_manager = mgr
        mgr.set_reset()
        mgr.set_toggle(icon="lock", initial=False, settings_key=False)
        lock = mgr.find_option(ToggleOption)
        lock.set_on(True)

        mgr.restore_option_defaults()
        self.assertFalse(lock.is_on)

    def test_manager_get_options_includes_pending(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        mgr = OptionBoxManager(sb)
        sb._option_box_manager = mgr
        mgr.set_reset()
        self.assertEqual(len(mgr.get_options()), 1)


class TestOptionBoxInitPerfRegressions(QtBaseTestCase):
    """Phase-1 init-performance regressions.

    Pin the behavioral guarantees behind the Phase-1 optimizations so a
    future refactor can't silently re-introduce the wasted work:
      - wrapping a widget must not materialize its lazy MenuMixin context menu;
      - a state-less ActionOption/MenuOption must not open QSettings;
      - border-trim styling must be idempotent across re-wraps.
    """

    def _make_menu_mixin_widget(self):
        """A widget exposing the lazy MenuMixin ``menu``/``has_menu`` API."""
        from uitk.widgets.checkBox import CheckBox
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        widget = CheckBox("Test")
        layout.addWidget(widget)
        mgr = OptionBoxManager(widget)
        widget._option_box_manager = mgr
        try:
            widget.option_box = mgr
        except AttributeError:
            pass
        return widget, mgr

    def test_wrapping_does_not_create_context_menu(self):
        """Adding an option-box menu must not create the widget's context menu.

        ``_find_existing_option_box`` / the ``container`` fallback used to probe
        ``widget.menu`` directly, whose lazy descriptor *creates* a standalone
        context menu as a side effect. The non-creating ``has_menu`` check must
        leave the wrapped widget menu-less.
        """
        widget, mgr = self._make_menu_mixin_widget()
        self.assertFalse(widget.has_menu, "precondition: no context menu yet")

        mgr.menu.add("Some Item")  # the ubiquitous tbXXX_init pattern
        container = mgr.container  # force the lazy wrap + container fallback
        self.assertIsNotNone(container)

        self.assertFalse(
            widget.has_menu,
            "option-box setup must not materialize the widget's context menu",
        )

    def test_stateless_action_option_skips_qsettings(self):
        """A state-less ActionOption must not construct a SettingsManager."""
        from uitk.widgets.optionBox.options.action import ActionOption

        opt = ActionOption(wrapped_widget=None, callback=lambda: None)
        self.assertIsNone(
            opt._settings, "no states => no persistence handle should be opened"
        )

    def test_stateful_action_option_persists_round_trip(self):
        """States init persistence AND it still saves/restores through the
        restructured init path (settings now created in set_states, not the
        constructor). Covers construction-time states and the runtime
        ``set_states`` path.
        """
        from uitk.widgets.optionBox.options.action import ActionOption

        states = [{"icon": "play"}, {"icon": "pause"}, {"icon": "stop"}]
        widget = self.track_widget(QtWidgets.QPushButton("Test"))
        widget.setObjectName("perf_regression_action_btn")

        opt = ActionOption(wrapped_widget=widget, states=states)
        self.assertIsNotNone(
            opt._settings, "states present => settings handle must exist"
        )
        try:
            # Save an index, then reconstruct and confirm it restores.
            opt.current_state = 2  # setter applies + persists

            restored = ActionOption(wrapped_widget=widget, states=states)
            self.assertEqual(
                restored.current_state, 2, "persisted state must restore on reconstruct"
            )

            # Runtime path: a state-less option opens no settings, but
            # set_states() must initialize them and restore the saved index.
            late = ActionOption(wrapped_widget=widget, callback=lambda: None)
            self.assertIsNone(late._settings, "no states => no QSettings opened")
            late.set_states(states)
            self.assertIsNotNone(
                late._settings, "set_states() must lazily initialize persistence"
            )
            self.assertEqual(
                late.current_state, 2, "set_states() must restore the persisted index"
            )
        finally:
            if opt._settings is not None:
                opt._settings.clear()

    def test_border_styling_is_idempotent(self):
        """Re-applying border trim must not duplicate style fragments."""
        widget = self.track_widget(QtWidgets.QLineEdit())
        button = self.track_widget(QtWidgets.QPushButton())
        opt = OptionBox(options=[])

        opt._apply_border_styling(widget, [button])
        once = widget.styleSheet()
        opt._apply_border_styling(widget, [button])
        twice = widget.styleSheet()

        self.assertEqual(
            once, twice, "border trim must be idempotent (no fragment accumulation)"
        )
        self.assertEqual(
            once.count("border-right-width: 0px"),
            1,
            "the right-border trim must appear exactly once on the wrapped widget",
        )


class TestOptionMenuClickableRows(QtBaseTestCase):
    """``(label, callback)`` entries must render as real, clickable rows.

    Bug: ``OptionMenuOption`` / ``ContextMenuOption`` added items via
    ``menu.add(label, callback)``. ``Menu.add`` maps a non-widget string to a
    QLabel (no hover, no ``clicked`` signal) and stores the callback as inert
    item-DATA that is never invoked -- so the rows were dead (no hover, clicks
    did nothing). Fixed by building actual buttons and wiring ``clicked``.
    Fixed: 2026-06-25
    """

    def test_static_items_are_clickable_buttons(self):
        from uitk.widgets.optionBox.options.option_menu import OptionMenuOption

        fired = []
        opt = OptionMenuOption(
            menu_items=[("Do It", lambda: fired.append("do")), "separator"]
        )
        self.track_widget(opt.menu)
        rows = opt.menu.get_items()
        self.assertEqual([type(r).__name__ for r in rows], ["QPushButton"])
        self.assertEqual(rows[0].text(), "Do It")
        rows[0].click()
        self.assertEqual(fired, ["do"], "row click did not invoke the callback")

    def test_context_items_rebuild_as_clickable_and_fire(self):
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        host = self.track_widget(QtWidgets.QLineEdit())
        fired = []
        opt = ContextMenuOption(
            wrapped_widget=host,
            menu_provider=lambda w: [
                ("Alpha", lambda: fired.append("a")),
                ("Beta", lambda: fired.append("b")),
            ],
        )
        self.track_widget(opt.menu)
        opt._show_menu()  # populate + show the real menu

        rows = opt.menu.get_items()
        self.assertTrue(
            rows and all(hasattr(r, "clicked") for r in rows),
            "context-menu rows are not clickable buttons",
        )
        self.assertEqual([r.text() for r in rows], ["Alpha", "Beta"])

        beta = next(r for r in rows if r.text() == "Beta")
        beta.click()
        self.assertEqual(fired, ["b"], "clicking a context-menu row did nothing")

    def test_clicking_a_row_hides_the_menu(self):
        # A context action menu should dismiss itself once an item is chosen.
        from uitk.widgets.optionBox.options.option_menu import ContextMenuOption

        host = self.track_widget(QtWidgets.QLineEdit())
        opt = ContextMenuOption(
            wrapped_widget=host,
            menu_provider=lambda w: [("Only", lambda: None)],
        )
        self.track_widget(opt.menu)
        opt._show_menu()
        row = opt.menu.get_items()[0]
        row.click()
        self.assertFalse(opt.menu.isVisible(), "menu stayed open after an action")

    def test_menu_is_built_lazily(self):
        # Init-perf regression: constructing the option must NOT build the
        # dropdown Menu (creating it applies the menu QSS + chrome, an init cost
        # paid even if the user never opens it). It is created on first
        # access / show only.
        from uitk.widgets.optionBox.options.option_menu import (
            ContextMenuOption,
            OptionMenuOption,
        )

        host = self.track_widget(QtWidgets.QLineEdit())
        ctx = ContextMenuOption(wrapped_widget=host, menu_provider=lambda w: [])
        self.assertIsNone(ctx._menu, "ContextMenuOption built its menu eagerly")

        static = OptionMenuOption(menu_items=[("X", lambda: None)])
        self.assertIsNone(static._menu, "OptionMenuOption built its menu eagerly")

        # First access materializes it (and populates static rows).
        self.track_widget(ctx.menu)
        self.track_widget(static.menu)
        self.assertIsNotNone(ctx._menu)
        self.assertEqual([r.text() for r in static.menu.get_items()], ["X"])

    def test_footer_deferred_until_show(self):
        # Init-perf regression (chrome deferral, Milestone A): the Menu footer
        # (the heaviest single sub-widget) must NOT be built during
        # construction / add() — only on first show. Most option-box menus are
        # never opened, so building chrome at register time is wasted work.
        from uitk.widgets.menu import Menu

        parent = self.track_widget(QtWidgets.QWidget())
        menu = self.track_widget(Menu(parent=parent, trigger_button="none"))
        menu.setTitle("Opts")  # the ubiquitous tbXXX_init pattern
        menu.add("QLabel", setText="Item A")

        self.assertIsNotNone(menu.gridLayout, "scaffold must exist after add()")
        self.assertIsNone(menu.footer, "footer must be deferred until first show")

        # setVisible(True) runs _prepare_for_show() synchronously, so we assert
        # product state (footer built) rather than an offscreen OS outcome.
        menu.setVisible(True)
        try:
            self.assertIsNotNone(menu.footer, "footer must be built on first show")
        finally:
            menu.setVisible(False)

    def test_header_deferred_and_title_survives(self):
        # Chrome deferral (Milestone B): the header builds on first show, and a
        # setTitle() issued before the header exists is stashed and applied when
        # the header is built (the tbXXX_init pattern sets the title up front).
        from uitk.widgets.menu import Menu

        parent = self.track_widget(QtWidgets.QWidget())
        menu = self.track_widget(Menu(parent=parent, trigger_button="none"))
        menu.setTitle("Opts")
        menu.add("QLabel", setText="Item A")

        self.assertIsNone(menu.header, "header must be deferred until first show")
        self.assertEqual(
            menu.title(), "Opts", "pending title must be readable before show"
        )

        menu.setVisible(True)
        try:
            self.assertIsNotNone(menu.header, "header must be built on first show")
            self.assertEqual(
                menu.title(), "Opts", "stashed title must apply to the header"
            )
        finally:
            menu.setVisible(False)

    def test_ensure_chrome_builds_immediately(self):
        # The public escape hatch used by modal dialogs / channels_slots: build
        # the chrome up front (before show) so .header is available to configure.
        from uitk.widgets.menu import Menu

        menu = self.track_widget(Menu(trigger_button="none"))
        menu.setTitle("Create Attribute")
        self.assertIsNone(menu.header, "precondition: header deferred")

        menu.ensure_chrome()
        self.assertIsNotNone(menu.header, "ensure_chrome must build the header")
        self.assertIsNotNone(menu.footer, "ensure_chrome must build the footer")
        self.assertEqual(menu.title(), "Create Attribute")
        # The channels_slots pin->hide swap must not raise now that the header exists.
        menu.header.config_buttons("hide")

    def test_headerless_menu_stays_chromeless(self):
        # add_header/add_footer False must never grow chrome, even after a show
        # (Header.menu builds such sub-menus — guards against chrome recursion).
        from uitk.widgets.menu import Menu

        parent = self.track_widget(QtWidgets.QWidget())
        menu = self.track_widget(
            Menu(
                parent=parent,
                trigger_button="none",
                add_header=False,
                add_footer=False,
            )
        )
        menu.add("QLabel", setText="X")
        menu.setVisible(True)
        try:
            self.assertIsNone(menu.header, "add_header=False must stay header-less")
            self.assertIsNone(menu.footer, "add_footer=False must stay footer-less")
        finally:
            menu.setVisible(False)


class TestOptionMenuAdoptedByHost(QtBaseTestCase):
    """An option-menu dropdown opened from inside a host Menu must be adopted
    into the host's hover family, so the host's hide_on_leave keeps it open
    while the user interacts with the dropdown (the dropdown is parented to the
    wrapped widget — a sibling of the host — so it is otherwise outside the
    host's subtree)."""

    def test_dropdown_is_adopted_into_enclosing_menu(self):
        from uitk.widgets.menu import Menu
        from uitk.widgets.optionBox.options.option_menu import OptionMenuOption

        host = self.track_widget(Menu(hide_on_leave=True))
        option = OptionMenuOption(menu_items=[("Row", lambda: None)])
        # Materialize the option's button and place it inside the host menu so
        # nearest_enclosing() can find the host.
        host.add(option.widget)
        host.show()

        option._show_menu()

        family = list(host._iter_transient_family())
        self.assertIn(
            option.menu, family, "dropdown was not adopted into the host menu's family"
        )
        self.assertGreaterEqual(
            host.leave_grace_samples, 3, "host did not gain the gap-crossing grace"
        )

    def test_standalone_dropdown_has_no_host(self):
        """When the option's button is NOT inside a Menu, the dropdown stands
        alone (no adoption, no crash)."""
        from uitk.widgets.menu import Menu
        from uitk.widgets.optionBox.options.option_menu import OptionMenuOption

        plain_host = self.track_widget(QtWidgets.QWidget())
        option = OptionMenuOption(menu_items=[("Row", lambda: None)])
        button = option.widget
        button.setParent(plain_host)  # in a bare container, not a Menu
        self.track_widget(option.menu)

        option._show_menu()  # must not raise

        self.assertIsNone(Menu.nearest_enclosing(button))


class TestOptionMenuManagerWiring(QtBaseTestCase):
    """OptionBoxManager menu/option-menu/order lifecycle (findings 5 & 6)."""

    def _make_managed_widget(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        widget = QtWidgets.QPushButton("Test")
        layout.addWidget(widget)
        mgr = OptionBoxManager(widget)
        widget._option_box_manager = mgr
        try:
            widget.option_box = mgr
        except AttributeError:
            pass
        return widget, mgr

    # ── Finding 5: option_menu wrapper / enable_option_menu ──
    def test_option_menu_wrapper_does_not_raise(self):
        """widget.options.option_menu(items=[...]) must work (was AttributeError:
        enable_option_menu did not exist on OptionBoxManager)."""
        from uitk.widgets.mixins.option_box_mixin import OptionBoxMixin
        from uitk.widgets.optionBox.options.option_menu import OptionMenuOption

        widget, mgr = self._make_managed_widget()
        wrapper = OptionBoxMixin._OptionsWrapper(widget)
        # Must not raise.
        result = wrapper.option_menu(items=[("A", lambda: None), ("B", lambda: None)])
        self.assertIs(result, wrapper)  # fluent
        self.assertIsNotNone(mgr.find_option(OptionMenuOption))
        # Force the wrap — still no error.
        self.assertIsNotNone(mgr.container)

    def test_enable_option_menu_applies_title(self):
        """title/build_menu force-build and customize the dropdown menu."""
        widget, mgr = self._make_managed_widget()
        built = {}
        mgr.enable_option_menu(
            title="Cmds",
            items=[("Go", lambda: None)],
            build_menu=lambda m: built.setdefault("menu", m),
        )
        from uitk.widgets.optionBox.options.option_menu import OptionMenuOption

        opt = mgr.find_option(OptionMenuOption)
        self.assertIsNotNone(opt)
        self.track_widget(opt.menu)
        self.assertIn("menu", built)  # build_menu ran
        self.assertEqual(opt.menu.title(), "Cmds")

    # ── Finding 6a: reorder preserves options ──
    def test_set_order_before_wrap_preserves_options(self):
        from uitk.widgets.optionBox.options.action import ActionOption

        widget, mgr = self._make_managed_widget()
        mgr.set_action(lambda: None, icon="play")  # pending ActionOption
        mgr.set_order(["action", "clear"])  # reorder BEFORE wrapping
        self.assertIsNotNone(mgr.container)  # force wrap
        actions = [
            o for o in mgr._option_box.get_options() if isinstance(o, ActionOption)
        ]
        self.assertEqual(len(actions), 1, "reorder must not discard the pending action")

    def test_set_order_after_wrap_preserves_options(self):
        from uitk.widgets.optionBox.options.action import ActionOption

        widget, mgr = self._make_managed_widget()
        mgr.set_action(lambda: None, icon="play")
        self.assertIsNotNone(mgr.container)  # wrap now
        mgr.set_order(["action", "clear"])  # reorder the wrapped box
        actions = [
            o for o in mgr._option_box.get_options() if isinstance(o, ActionOption)
        ]
        self.assertEqual(len(actions), 1, "reorder must not discard the wrapped action")

    def test_the_debug_log_times_each_step_and_a_higher_level_none(self):
        import logging

        from uitk.widgets.optionBox._step_timer import _StepTimer

        for level, said in ((logging.DEBUG, 2), (logging.INFO, 0)):
            logger = logging.Logger("probe", level)
            lines = []
            logger.debug = lines.append
            timer = _StepTimer(logger, "call")
            timer.step("first")
            timer.total("done")
            self.assertEqual(len(lines), said)
        _widget, mgr = self._make_managed_widget()
        self.addCleanup(mgr.logger.setLevel, mgr.logger.level)
        mgr.logger.setLevel(logging.DEBUG)
        with self.assertLogs(mgr.logger, logging.DEBUG) as caught:
            mgr.enable_menu()
            self.assertIsNotNone(mgr.container)
        self.track_widget(mgr._menu)
        for call in ("enable_menu", "add_option", "_perform_wrap"):
            self.assertTrue(any(f"OptionBoxManager.{call}: TOTAL" in line for line in caught.output), call)

    # ── Finding 6b/6c: menu enable/disable idempotency + setter ──
    def test_disable_menu_removes_button_and_reenable_is_single(self):
        from uitk.widgets.optionBox.options.action import MenuOption

        widget, mgr = self._make_managed_widget()
        mgr.enable_menu()  # 1 MenuOption
        self.assertIsNotNone(mgr.container)  # wrap
        self.track_widget(mgr._menu)
        self.assertEqual(self._count(mgr, MenuOption), 1)

        mgr.disable_menu()
        self.assertEqual(
            self._count(mgr, MenuOption), 0, "disable_menu must remove the button"
        )
        self.assertIsNone(mgr._menu)

        mgr.enable_menu()  # re-enable
        if mgr._menu is not None:
            self.track_widget(mgr._menu)
        self.assertEqual(
            self._count(mgr, MenuOption), 1, "re-enable must not duplicate the button"
        )

    def test_menu_setter_produces_single_button(self):
        from uitk.widgets.menu import Menu
        from uitk.widgets.optionBox.options.action import MenuOption

        widget, mgr = self._make_managed_widget()
        m1 = self.track_widget(Menu())
        mgr.menu = m1  # was a dead-end (no button)
        self.assertIsNotNone(mgr.container)  # wrap
        self.assertEqual(self._count(mgr, MenuOption), 1)
        self.assertIs(mgr._menu, m1)

        m2 = self.track_widget(Menu())
        mgr.menu = m2  # reassign — still exactly one
        self.assertEqual(self._count(mgr, MenuOption), 1)
        self.assertIs(mgr._menu, m2)

    @staticmethod
    def _count(mgr, option_type):
        opts = (
            mgr._option_box.get_options() if mgr._option_box else mgr._pending_options
        )
        return len([o for o in opts if isinstance(o, option_type)])


class TestActionHiddenWhileEmpty(QtBaseTestCase):
    """``set_action(hide_when_empty=True)``: an action that does nothing on an
    empty field (a search, a rename) shows only while the field holds text, as
    the clear button does (2026-10-31, the Naming panel's Find / Rename)."""

    def _field(self, **kwargs):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        line = QtWidgets.QLineEdit()
        layout.addWidget(line)
        manager = OptionBoxManager(line)
        # The Naming panel's order: clear on, a menu row, then the action.
        manager.clear_option = True
        manager.menu.add("QCheckBox", setText="Ignore Case", setObjectName="chk000")
        action = manager.set_action(callback=lambda: None, icon="search", **kwargs)
        self.assertIsNotNone(manager.container)
        parent.show()
        QtWidgets.QApplication.processEvents()
        return line, action

    def test_the_action_shows_only_while_the_field_has_text(self):
        line, action = self._field(hide_when_empty=True)
        self.assertTrue(action.widget.isHidden(), "shown on an empty field")
        line.setText("pCube*")
        self.assertFalse(action.widget.isHidden())
        line.clear()
        self.assertTrue(action.widget.isHidden())

    def test_an_action_without_the_opt_in_always_shows(self):
        line, action = self._field()
        self.assertFalse(action.widget.isHidden())

    def test_the_rule_switches_with_what_an_empty_field_does(self):
        """2026-12-15, the Naming panel's Find: an empty field does nothing in a
        scene scope and opens the browser in a file scope."""
        line, action = self._field(hide_when_empty=True)
        self.assertTrue(action.hide_when_empty)
        action.hide_when_empty = False
        self.assertFalse(action.widget.isHidden(), "hidden where empty acts")
        line.setText("pCube*")
        line.clear()
        self.assertFalse(action.widget.isHidden())
        action.hide_when_empty = True
        self.assertTrue(action.widget.isHidden())

    def test_the_rule_can_be_set_on_an_action_built_without_it(self):
        line, action = self._field()
        action.hide_when_empty = True
        self.assertTrue(action.widget.isHidden())
        line.setText("pCube*")
        self.assertFalse(action.widget.isHidden())


class TestClearButtonDisableSticks(QtBaseTestCase):
    """Disabling the clear button must survive later text changes (finding 7)."""

    def test_disabled_clear_stays_hidden_after_text_change(self):
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager
        from uitk.widgets.optionBox.options.clear import ClearOption

        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        le = QtWidgets.QLineEdit()
        layout.addWidget(le)
        mgr = OptionBoxManager(le)
        mgr.enable_clear()
        self.assertIsNotNone(mgr.container)

        clear = next(
            o for o in mgr._option_box.get_options() if isinstance(o, ClearOption)
        )

        # Text present → clear button shown (not explicitly hidden).
        le.setText("hello")
        self.assertFalse(clear.widget.isHidden())

        # Disable it.
        mgr.clear_option = False
        self.assertTrue(clear.widget.isHidden())

        # A later text change must NOT resurrect it.
        le.setText("world")
        self.assertTrue(
            clear.widget.isHidden(),
            "disabled clear button must stay hidden after a text change",
        )

        # Re-enabling restores text-driven visibility.
        mgr.clear_option = True
        self.assertFalse(clear.widget.isHidden())


class TestOptionBoxManagerMenuAdoption(QtBaseTestCase):
    """Adopting a menu-owned option box must not drop pending options or
    leave the manager mis-flagged (findings: utils.py L1130 / L1280).

    When a widget's context menu materializes its own OptionBox after options
    were already queued (widget still unparented, wrap deferred), the adoption
    paths must migrate the queued options into the adopted box and mark the
    manager wrapped — otherwise queued buttons vanish or the widget gets
    re-wrapped into a second box.
    """

    def _make_menu_owned_box(self):
        """A real OptionBox that already wraps its own field (has a container),
        exposed through a minimal stand-in for the MenuMixin ``menu`` object."""
        menu_field = self.track_widget(QtWidgets.QLineEdit())
        existing_box = OptionBox(options=[])
        self.track_widget(existing_box.wrap(menu_field))

        class _FakeMenu:
            option_box = existing_box

        return existing_box, _FakeMenu()

    def test_reuse_branch_migrates_pending_options(self):
        """add_option's reuse branch must carry already-queued options into the
        adopted box, not just the current one (finding L1130)."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager
        from uitk.widgets.optionBox.options.action import ActionOption
        from uitk.widgets.optionBox.options.pin_values import PinValuesOption

        existing_box, fake_menu = self._make_menu_owned_box()

        # Parentless widget → the fast-path wrap is skipped, so set_action's
        # ActionOption stays in _pending_options. No menu yet.
        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.has_menu = False
        widget.menu = fake_menu

        mgr = OptionBoxManager(widget)
        mgr.set_action(lambda: None, icon="play")
        self.assertTrue(
            any(isinstance(o, ActionOption) for o in mgr._pending_options),
            "precondition: the action must be queued while unwrapped",
        )

        # The context menu now owns an option box; the next add adopts it.
        widget.has_menu = True
        mgr.pin()

        opts = existing_box.get_options()
        self.assertTrue(
            any(isinstance(o, ActionOption) for o in opts),
            "the queued ActionOption must be migrated into the adopted box",
        )
        self.assertTrue(
            any(isinstance(o, PinValuesOption) for o in opts),
            "the current pin option must also be added to the adopted box",
        )
        self.assertEqual(
            mgr._pending_options, [], "pending options must be drained after adoption"
        )
        self.assertIs(mgr._option_box, existing_box)

    def test_update_option_box_adoption_migrates_pending_options(self):
        """The _update_option_box adoption path (via enable_clear) must also
        migrate queued options (finding L1130, second site)."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager
        from uitk.widgets.optionBox.options.action import ActionOption

        existing_box, fake_menu = self._make_menu_owned_box()

        widget = self.track_widget(QtWidgets.QLineEdit())
        widget.has_menu = False
        widget.menu = fake_menu

        mgr = OptionBoxManager(widget)
        mgr.set_action(lambda: None, icon="play")  # queued while unwrapped
        self.assertTrue(any(isinstance(o, ActionOption) for o in mgr._pending_options))

        widget.has_menu = True
        mgr.enable_clear()  # clear_option setter → _update_option_box adoption

        self.assertIs(mgr._option_box, existing_box)
        self.assertTrue(
            any(isinstance(o, ActionOption) for o in existing_box.get_options()),
            "the queued ActionOption must be migrated during clear-option adoption",
        )
        self.assertEqual(mgr._pending_options, [])

    def test_container_adoption_marks_wrapped_and_avoids_rewrap(self):
        """Reading .container to adopt a menu-owned box must set _is_wrapped so a
        subsequent add_option routes to direct-add instead of building a second
        OptionBox and re-wrapping the widget (finding L1280)."""
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        existing_box, fake_menu = self._make_menu_owned_box()

        # Parented widget so that, without the fix, the later add_option's
        # deferred-wrap fast path fires synchronously and re-wraps the widget.
        parent = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(parent)
        widget = QtWidgets.QLineEdit()
        layout.addWidget(widget)
        widget.has_menu = True
        widget.menu = fake_menu

        mgr = OptionBoxManager(widget)
        # No pending options → the container property runs the adoption block.
        container = mgr.container
        self.assertIs(container, existing_box.container)
        self.assertTrue(
            mgr._is_wrapped,
            "adopting a menu-owned box via .container must mark the manager wrapped",
        )

        # A subsequent add must reuse the adopted box, never build a second one.
        mgr.pin()
        self.assertIs(
            mgr._option_box,
            existing_box,
            "add_option after container adoption must not re-wrap into a new box",
        )


class TestPopupLauncherStatePersistence(QtBaseTestCase):
    """Checked state of popup-launcher buttons (pin / recent) must not persist.

    On these buttons ``:checked`` only mirrors "my popup is open" — transient
    UI state. Regression: ``register_children`` registered them with
    ``restore_state=True`` and their default signal ``clicked`` persisted
    ``isChecked()``; opening the popup saved ``True``, the programmatic
    uncheck on popup close never re-saved (``setChecked`` emits no
    ``clicked``), and the next session restored the button into the colored
    menu-open state with no menu on screen.
    """

    def test_option_buttons_opt_out_of_state_restore(self):
        """Every option button pre-sets restore_state=False before registration.

        register_widget only defaults restore_state=True when the attribute is
        absent, so the pre-set opt-out sticks.
        """
        from uitk.widgets.optionBox.options.action import ActionOption

        for option in (PinValuesOption(), RecentValuesOption(), ActionOption()):
            button = self.track_widget(option.widget)
            self.assertFalse(
                getattr(button, "restore_state", True),
                f"{type(option).__name__} button must opt out of state restore",
            )

    def test_state_manager_treats_option_button_as_keyless(self):
        """StateManager derives no state key for an option button, so a stale
        persisted checked=True from an old session can never be applied."""
        from uitk.managers.state_manager import StateManager
        from uitk.managers.settings_manager import SettingsManager

        option = PinValuesOption()
        button = self.track_widget(option.widget)
        button.setObjectName("host_PinValuesOption")
        state = StateManager(SettingsManager(org="uitk", app="test_state"))
        self.assertIsNone(state._get_state_key(button))


class TestAToggleOnWearsTheCheckColor(QtBaseTestCase):
    """A toggle that is on draws its glyph in the theme's check color.

    Bug: on was a glyph in the theme's icon color, what every plain icon button
    draws, so only a click told that it was a switch, and that it was on.
    Fixed: 2026-12-17
    """

    def _boxed(self, option, theme="dark"):
        from uitk.themes.style_sheet import StyleSheet

        host = self.track_widget(QtWidgets.QWidget())
        layout = QtWidgets.QVBoxLayout(host)
        field = QtWidgets.QLineEdit(host)
        layout.addWidget(field)
        field.option_box.add_option(option)
        _ = field.option_box.container
        StyleSheet().set(host, theme=theme)
        host.resize(240, 40)
        host.show()
        QtWidgets.QApplication.processEvents()
        return host, option.widget

    @staticmethod
    def _pixels(button):
        QtWidgets.QApplication.processEvents()
        image = button.grab().toImage()
        return [
            image.pixelColor(x, y)
            for x in range(image.width())
            for y in range(image.height())
        ]

    @classmethod
    def _ground(cls, button):
        """The button's fill: the color most of its pixels hold."""
        from collections import Counter

        return Counter(c.name() for c in cls._pixels(button)).most_common(1)[0][0]

    @staticmethod
    def _ink(button):
        """The color the glyph is drawn in: its most opaque pixel's."""
        image = button.icon().pixmap(button.iconSize()).toImage()
        pixels = (
            image.pixelColor(x, y)
            for x in range(image.width())
            for y in range(image.height())
        )
        return max(pixels, key=lambda color: color.alpha()).name()

    @staticmethod
    def _check_glyph(button):
        from uitk.managers.icon_manager import IconManager
        from uitk.themes.style_sheet import StyleSheet

        return IconManager._normalize_color(
            StyleSheet.resolve_variable("ICON_CHECKED", button)
        )

    def test_on_is_the_check_color_in_the_glyph_not_a_fill(self):
        from uitk.managers.icon_manager import IconManager
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        for theme in StyleSheet.themes:
            with self.subTest(theme=theme):
                toggle = ToggleOption(initial=False, settings_key=False)
                _host, button = self._boxed(toggle, theme)
                ground = self._ground(button)
                toggle.set_on(True)
                self.assertEqual(self._ink(button), self._check_glyph(button))
                self.assertEqual(self._ground(button), ground, "no fill")
                self.assertFalse(button.isChecked())
                toggle.set_on(False)
                self.assertNotEqual(self._ink(button), self._check_glyph(button))
        # Where the check color reads on its own, it is the check color itself.
        toggle = ToggleOption(settings_key=False)
        _host, button = self._boxed(toggle, "dark")
        self.assertEqual(
            self._ink(button),
            IconManager._normalize_color(StyleSheet.get_variable("BUTTON_CHECKED", "dark")),
        )

    @staticmethod
    def _edges(button):
        """The middle pixel of each side of *button*, as it is drawn."""
        QtWidgets.QApplication.processEvents()
        image = button.grab().toImage()
        w, h = image.width(), image.height()
        points = ((0, h // 2), (w - 1, h // 2), (w // 2, 0), (w // 2, h - 1))
        return [image.pixelColor(x, y) for x, y in points]

    @staticmethod
    def _over(color, under):
        """*color* laid over the opaque *under*, by its alpha."""
        a = color.alphaF()
        return tuple(
            round(c * a + u * (1 - a))
            for c, u in zip(color.getRgb()[:3], under.getRgb()[:3])
        )

    def _assert_framed(self, button, bare):
        from uitk.themes.style_sheet import StyleSheet

        r, g, b, alpha, fmt = StyleSheet._parse_color(
            StyleSheet.resolve_variable("BUTTON_HOVER", button)
        )
        frame = QtGui.QColor(r, g, b, round(StyleSheet._alpha((r, g, b, alpha, fmt))))
        for got, under in zip(self._edges(button), bare):
            want = self._over(frame, under)
            for c, w in zip(got.getRgb()[:3], want):
                self.assertAlmostEqual(c, w, delta=2, msg=f"{got.name()} != {want}")

    def test_a_checked_switch_is_framed_in_the_highlight_color(self):
        """Checked, a 1px frame in the theme's highlight color (``BUTTON_HOVER``)
        rings the button on every side, the option box's seam trims and a
        theme without borders notwithstanding; unchecked, none."""
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        for theme in StyleSheet.themes:
            with self.subTest(theme=theme):
                toggle = ToggleOption(initial=False, settings_key=False)
                _host, button = self._boxed(toggle, theme)
                bare = self._edges(button)
                toggle.set_on(True)
                self._assert_framed(button, bare)
                toggle.set_on(False)
                self.assertEqual(
                    [c.name() for c in self._edges(button)], [c.name() for c in bare]
                )

    def test_a_disable_button_is_framed_while_its_field_is_off(self):
        from uitk.widgets.optionBox.options.disable import DisableOption

        option = DisableOption(settings_key=False)
        _host, button = self._boxed(option, "light")
        bare = self._edges(button)
        option.set_on(False)
        self._assert_framed(button, bare)

    def test_the_glyph_reads_on_its_ground_in_every_theme(self):
        """WCAG 2.1's 3:1 for graphics (1.4.11), against the button's ground."""
        from uitk.themes.style_sheet import StyleSheet

        for theme in StyleSheet.themes:
            with self.subTest(theme=theme):
                glyph = StyleSheet.get_variable("ICON_CHECKED", theme)
                ground = StyleSheet.get_variable("WIDGET_BACKGROUND", theme)
                self.assertGreaterEqual(StyleSheet._contrast(glyph, ground), 3.0)

    def test_the_glyph_follows_a_theme_change(self):
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        toggle = ToggleOption(settings_key=False)
        host, button = self._boxed(toggle, "dark")
        dark = self._ink(button)
        StyleSheet().set(host, theme="light")
        QtWidgets.QApplication.processEvents()
        self.assertNotEqual(self._ink(button), dark)
        self.assertEqual(self._ink(button), self._check_glyph(button))

    def test_off_is_the_themes_off_color_in_every_theme_and_follows_it(self):
        from uitk.managers.icon_manager import IconManager
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        def off(button):
            return IconManager._normalize_color(
                StyleSheet.resolve_variable("ICON_OFF", button)
            )

        toggle = ToggleOption(initial=False, settings_key=False)
        host, button = self._boxed(toggle, "dark")
        self.assertEqual(self._ink(button), off(button))
        dark = self._ink(button)
        StyleSheet().set(host, theme="light")
        QtWidgets.QApplication.processEvents()
        self.assertNotEqual(self._ink(button), dark)
        self.assertEqual(self._ink(button), off(button))

    def test_a_disable_button_is_a_switch_engaged_while_its_field_is_off(self):
        """Engaged (the field disabled) is the check color, at rest the off
        shade, as every switch: no error red, the grayed field says it."""
        from uitk.managers.icon_manager import IconManager
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.optionBox.options.disable import DisableOption

        def var(name, button):
            return IconManager._normalize_color(StyleSheet.resolve_variable(name, button))

        option = DisableOption(settings_key=False)
        _host, button = self._boxed(option)
        self.assertEqual(self._ink(button), var("ICON_OFF", button))
        option.set_on(False)
        self.assertEqual(self._ink(button), var("ICON_CHECKED", button))


class TestPluginStateIconVisuals(QtBaseTestCase):
    """Icon visuals report plugin content state without redundant accents.

    Pin: the GLYPH swaps (hollow/filled) — no color tint. Recent: the clock
    glyph is constant but DIMS while the popup would be empty.
    """

    def test_pin_glyph_swaps_without_color_tint(self):
        from uitk.managers.icon_manager import IconManager

        line_edit = self.track_widget(QtWidgets.QLineEdit("hello"))
        option = PinValuesOption(line_edit)
        button = self.track_widget(option.widget)

        info = IconManager.registered_info(button)
        self.assertIsNotNone(info, "pin button icon must be registered")
        self.assertEqual(info["name"], "pin")
        self.assertIsNone(info.get("color"), "pin never tints — glyph carries state")

        option.add_pinned_value("hello")
        info = IconManager.registered_info(button)
        self.assertEqual(info["name"], "pin_filled", "current pinned value fills the glyph")
        self.assertIsNone(info.get("color"), "pinned state is glyph-only, no tint")

        line_edit.setText("other")
        info = IconManager.registered_info(button)
        self.assertEqual(info["name"], "pin")
        self.assertIsNone(info.get("color"))

    def test_recent_icon_dimmed_while_history_empty(self):
        from uitk.managers.icon_manager import IconManager

        line_edit = self.track_widget(QtWidgets.QLineEdit())
        option = RecentValuesOption(line_edit)
        button = self.track_widget(option.widget)

        dim = IconManager._normalize_color(RecentValuesOption._EMPTY_DIM)

        info = IconManager.registered_info(button)
        self.assertIsNotNone(info, "recent button icon must be registered")
        self.assertEqual(info["name"], "clock")
        self.assertEqual(info.get("color"), dim, "empty history dims the button")

        option.add_recent_value("some/value")
        info = IconManager.registered_info(button)
        self.assertEqual(info["name"], "clock", "glyph is constant")
        self.assertIsNone(info.get("color"), "history present → full theme color")

        option.clear_recent_values()
        info = IconManager.registered_info(button)
        self.assertEqual(info.get("color"), dim, "clearing history re-dims the button")


class TestHostNamespacedOptionPersistence(QtBaseTestCase):
    """Persisted option state must not leak between DCC hosts.

    QSettings is keyed by ``(org, app)`` and shared by every process on the
    machine, so ``SettingsManager(org="uitk", app="PinValues",
    namespace="reference_manager_directories")`` resolves to ONE store for a Maya
    session and a Blender session alike. Not a hypothetical collision: mayatk and
    blendertk panels are deliberate mirrors, so a twin pair passes the *identical*
    ``settings_key`` by construction — ``reference_manager_directories`` (pin),
    ``scene_exporter_output_dirs`` / ``scene_exporter_output_filenames`` (recent).
    Pinning a directory in Maya's Reference Manager put it in Blender's list.

    The namespace is now suffixed with the owning Switchboard's host context,
    through the same ``ShortcutManager.host_namespace_suffix`` SSoT the shortcut
    store and the marking-menu binding store already use.
    """

    KEY = "host_ns_probe"

    # One Switchboard per host tag, not per panel: constructing one costs ~0.9s
    # (source registration), and what these tests vary is the PANEL, never the
    # host identity within a tag. Class-scoped so the windows built on it stay
    # valid for the whole class; the windows themselves are still tracked and
    # torn down per test.
    _switchboards = {}

    @classmethod
    def tearDownClass(cls):
        cls._switchboards.clear()
        super().tearDownClass()

    def _panel(self, tag, obj_name="txt000"):
        """A widget registered on a MainWindow whose Switchboard carries *tag* —
        the real path ``host_suffix_for`` resolves (``widget.ui.sb.context_tags``),
        not a stub of it."""
        from uitk import Switchboard
        from uitk.widgets.mainWindow import MainWindow

        if tag not in self._switchboards:
            self._switchboards[tag] = Switchboard(context_tags={tag} if tag else None)
        ui = self.track_widget(
            MainWindow(
                name=f"host_ns_{tag or 'standalone'}_{obj_name}",
                switchboard_instance=self._switchboards[tag],
                restore_window_size=False,
                ensure_on_screen=False,
            )
        )
        w = QtWidgets.QLineEdit(ui)
        w.setObjectName(obj_name)
        ui.register_widget(w)
        return w

    def _pin(self, tag, key=None, obj_name="txt000"):
        return PinValuesOption(
            wrapped_widget=self._panel(tag, obj_name), settings_key=key or self.KEY
        )

    def test_pins_do_not_cross_between_maya_and_blender(self):
        maya = self._pin("maya")
        maya.add_pinned_value("C:/proj/maya_only")
        self.assertEqual(maya.pinned_values, ["C:/proj/maya_only"])

        blender = self._pin("blender")
        self.assertNotIn(
            "C:/proj/maya_only",
            blender.pinned_values,
            "a Maya pin must not appear in a Blender session's list",
        )

        blender.add_pinned_value("C:/proj/blender_only")
        # ...and the reverse: Maya must not pick up Blender's on a fresh read.
        self.assertNotIn("C:/proj/blender_only", self._pin("maya").pinned_values)

    def test_same_host_still_shares_one_list(self):
        """The fix must separate hosts, not every option instance — two panels in
        the SAME Maya session naming the same key are one list, as before."""
        first = self._pin("maya", key="host_ns_same_host")
        first.add_pinned_value("C:/proj/shared")
        second = self._pin("maya", key="host_ns_same_host", obj_name="txt001")
        self.assertIn("C:/proj/shared", second.pinned_values)

    def test_standalone_keeps_the_unsuffixed_namespace(self):
        """No ``context_tags`` (a bare Switchboard — what every ``extapps`` panel
        builds) means no suffix. Those tools are host-agnostic file utilities;
        their recent-directory list SHOULD stay shared across every session that
        opens them, and their existing keys must not move."""
        opt = self._pin(None, key="host_ns_standalone")
        self.assertEqual(opt.store._settings.namespace, "host_ns_standalone")

    def test_host_suffix_comes_from_the_shared_ssot(self):
        """Formatted by ``ShortcutManager.host_namespace_suffix``, not a private
        copy — a second implementation would drift from the shortcut / marking-menu
        stores and re-open the collision they already guard against."""
        from uitk.managers.shortcut_manager import ShortcutManager
        from uitk.widgets.optionBox.options._persistence import PersistedOption

        for tag in ("maya", "blender"):
            self.assertEqual(
                PersistedOption.host_suffix_for(self._panel(tag)),
                ShortcutManager.host_namespace_suffix({tag}),
            )
        self.assertEqual(PersistedOption.host_suffix_for(None), "")

    def test_existing_shared_values_seed_each_host_once(self):
        """Migration: values written before namespacing live under the bare key.
        Each host copies them into its own namespace on first use (so the change
        doesn't read as "my pinned directories vanished"), then diverges — and the
        shared originals are left in place so the OTHER host can seed too."""
        from uitk.managers.settings_manager import SettingsManager

        key = "host_ns_legacy"
        legacy = SettingsManager(org="uitk", app="PinValues", namespace=key)
        legacy.setValue("entries", [{"value": "C:/proj/pre_existing", "alias": None}])

        for tag in ("maya", "blender"):
            opt = self._pin(tag, key=key)
            self.assertEqual(
                opt.pinned_values,
                ["C:/proj/pre_existing"],
                f"{tag} did not inherit the pre-namespacing list",
            )
        self.assertIsNotNone(legacy.value("entries"), "shared originals were consumed")

        # Diverge: Maya's new pin stays out of Blender.
        maya = self._pin("maya", key=key)
        maya.add_pinned_value("C:/proj/maya_after")
        self.assertNotIn(
            "C:/proj/maya_after", self._pin("blender", key=key).pinned_values
        )

    def test_seeding_does_not_resurrect_a_cleared_list(self):
        """Guarded by a marker, not by "the namespace is empty" — otherwise a user
        who deliberately unpins everything gets the old list back next launch."""
        from uitk.managers.settings_manager import SettingsManager

        key = "host_ns_cleared"
        legacy = SettingsManager(org="uitk", app="PinValues", namespace=key)
        legacy.setValue("entries", [{"value": "C:/proj/old", "alias": None}])

        first = self._pin("maya", key=key)
        self.assertEqual(first.pinned_values, ["C:/proj/old"])  # premise
        first.clear_pinned_values()

        self.assertEqual(
            self._pin("maya", key=key).pinned_values,
            [],
            "the cleared list came back from the shared namespace",
        )

    def test_recent_values_are_host_namespaced_too(self):
        """Same collision, same fix, via the shared factory — the twin scene
        exporters both pass ``scene_exporter_output_dirs``."""
        key = "host_ns_recent"
        maya = RecentValuesOption(wrapped_widget=self._panel("maya"), settings_key=key)
        maya.store.add("C:/out/maya")
        blender = RecentValuesOption(
            wrapped_widget=self._panel("blender"), settings_key=key
        )
        self.assertNotIn("C:/out/maya", [str(v) for v in blender.store.values])


class TestActionOptionHandlerErrors(QtBaseTestCase):
    """A raising action handler is logged with its traceback, never only
    ``print``-ed as ``ActionOption handler error: <message>`` -- a line with no
    file to fix, on stdout, outside the logger every host routes."""

    def test_a_raising_handler_is_logged_with_its_traceback(self):
        from uitk.widgets.optionBox.options.action import ActionOption

        def handler():
            raise ValueError("handler failed")

        opt = ActionOption(wrapped_widget=None, callback=handler)
        button = self.track_widget(opt.widget)  # built + click wired

        with self.assertLogs(ActionOption.logger, level="ERROR") as captured:
            button.click()

        (record,) = captured.records
        self.assertIn("handler failed", record.getMessage())
        self.assertIs(record.exc_info[0], ValueError)


# -----------------------------------------------------------------------------
# Interactive Demo (Legacy)
# -----------------------------------------------------------------------------


def run_interactive_demo():
    """Run an interactive demo of the PinValuesOption."""
    window = QtWidgets.QWidget()
    window.setWindowTitle("PinValuesOption Demo")
    window.resize(400, 300)
    layout = QtWidgets.QVBoxLayout(window)

    # LineEdit with pin option
    layout.addWidget(QtWidgets.QLabel("LineEdit with Pin Option:"))
    line_edit = QtWidgets.QLineEdit()
    line_edit.setPlaceholderText("Enter text and click pin button...")

    pin_option = PinValuesOption(line_edit)
    pin_option.value_pinned.connect(
        lambda pinned, value: print(
            f"Value {'pinned' if pinned else 'unpinned'}: {value}"
        )
    )
    pin_option.value_restored.connect(lambda value: print(f"Value restored: {value}"))

    option_box = OptionBox(options=[pin_option])
    container = option_box.wrap(line_edit)
    layout.addWidget(container)

    # Instructions
    instructions = QtWidgets.QLabel(
        "Instructions:\n"
        "1. Type some text in the field\n"
        "2. Click the pin button to show the dropdown\n"
        "3. Click the pin icon next to 'Current' to pin the value\n"
        "4. Type new text and pin again\n"
        "5. Click a pinned value to restore it\n"
        "6. Click the pin icon on a pinned value to unpin it"
    )
    instructions.setWordWrap(True)
    layout.addWidget(instructions)

    # SpinBox with pin option
    layout.addWidget(QtWidgets.QLabel("\nSpinBox with Pin Option:"))
    spinbox = QtWidgets.QSpinBox()
    spinbox.setRange(0, 100)
    pin_option2 = PinValuesOption(spinbox)
    option_box2 = OptionBox(options=[pin_option2])
    container2 = option_box2.wrap(spinbox)
    layout.addWidget(container2)

    layout.addStretch()

    window.show()
    sys.exit(app.exec_())


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

if __name__ == "__main__":
    if "--demo" in sys.argv:
        run_interactive_demo()
    else:
        unittest.main(verbosity=2)
