# !/usr/bin/python
# coding=utf-8
"""``Switchboard.toggle_multi`` (trigger mode) and the rule family (``rules.py``).

Pins the 2026-08-17 refactor: everything shares one widget value / signal table,
``toggle_multi`` applies the trigger's CURRENT state at wire time, and
``enable_when`` is the declarative "keep X enabled while Y says so" rule —
order-independent (a target registered later is picked up), multi-trigger,
invertible, idempotent, and re-appliable in bulk via ``refresh_dependencies``.

``text_from`` ("say what this will do") and ``value_from`` ("say WHICH preset
you are on") are its siblings; all three run on the one ``_wire_rule``
machinery, so the order-independence / idempotence / bulk-refresh cases below
are as much a test of that shared core as of any one rule.

Run standalone: python -m tests.test_switchboard_toggle
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtWidgets  # noqa: E402
from uitk.switchboard import Switchboard  # noqa: E402
from uitk.widgets.mainWindow import MainWindow  # noqa: E402


class _Base(QtBaseTestCase):
    def setUp(self):
        super().setUp()
        self.sb = Switchboard(log_level="WARNING")
        self.central = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout(self.central)
        self.ui = MainWindow(
            "toggle_repro", self.sb, central_widget=self.central, log_level="WARNING"
        )
        self.track_widget(self.ui)

    def _add(self, cls, name, **kw):
        w = cls(self.central)
        w.setObjectName(name)
        for k, v in kw.items():
            getattr(w, k)(v)
        self.layout.addWidget(w)
        self.ui.register_widget(w)
        return w

    def _drain(self, pumps=5):
        for _ in range(pumps):
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 12)


class TestToggleMultiTrigger(_Base):
    def test_applies_current_state_at_wire_time(self):
        """A trigger already in its 'on' state when wired must put its
        dependants in the matching state — no user click required."""
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=True)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.assertTrue(spin.isEnabled())
        self.sb.toggle_multi(
            self.ui,
            trigger="chk_master",
            on_True={"setDisabled": "s_dep"},
            on_False={"setEnabled": "s_dep"},
        )
        self.assertFalse(spin.isEnabled(), "initial apply missing")
        chk.setChecked(False)
        self.assertTrue(spin.isEnabled())

    def test_apply_now_false_keeps_legacy_connect_only(self):
        self._add(QtWidgets.QCheckBox, "chk_master", setChecked=True)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.toggle_multi(
            self.ui,
            trigger="chk_master",
            apply_now=False,
            on_True={"setDisabled": "s_dep"},
        )
        self.assertTrue(spin.isEnabled())

    def test_default_signal_follows_widget_type(self):
        """A combo trigger with no ``signal`` wires ``currentIndexChanged``
        (the old default was 'toggled', which a combo lacks)."""
        cmb = self._add(QtWidgets.QComboBox, "cmb_mode")
        cmb.addItems(["a", "b"])
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.toggle_multi(
            self.ui,
            trigger="cmb_mode",
            on_0={"setEnabled": "s_dep"},
            on_1={"setDisabled": "s_dep"},
        )
        cmb.setCurrentIndex(1)
        self.assertFalse(spin.isEnabled())


class TestEnableWhen(_Base):
    def test_master_checkbox_truthiness_default(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.enable_when(self.ui, "s_dep", "chk_master")
        self.assertFalse(spin.isEnabled())
        chk.setChecked(True)
        self.assertTrue(spin.isEnabled())

    def test_combo_reads_current_data_and_callable_condition(self):
        cmb = self._add(QtWidgets.QComboBox, "cmb_fmt")
        cmb.addItem("FBX", "fbx")
        cmb.addItem("GLB", "glb")
        cmb.addItem("FBX + GLB", "fbx_glb")
        tex = self._add(QtWidgets.QComboBox, "cmb_tex")
        self.sb.enable_when(self.ui, "cmb_tex", "cmb_fmt", lambda fmt: fmt != "fbx")
        self.assertFalse(tex.isEnabled())
        cmb.setCurrentIndex(2)
        self.assertTrue(tex.isEnabled())
        cmb.setCurrentIndex(0)
        self.assertFalse(tex.isEnabled())

    def test_value_and_membership_conditions_and_invert(self):
        cmb = self._add(QtWidgets.QComboBox, "cmb_mode")
        cmb.addItems(["a", "b", "c"])  # no data -> index is the value
        one = self._add(QtWidgets.QSpinBox, "s_one")
        many = self._add(QtWidgets.QSpinBox, "s_many")
        other = self._add(QtWidgets.QSpinBox, "s_other")
        self.sb.enable_when(self.ui, "s_one", "cmb_mode", 1)
        self.sb.enable_when(self.ui, "s_many", "cmb_mode", {1, 2})
        self.sb.enable_when(self.ui, "s_other", "cmb_mode", {1, 2}, invert=True)
        self.assertEqual(
            (one.isEnabled(), many.isEnabled(), other.isEnabled()), (False, False, True)
        )
        cmb.setCurrentIndex(1)
        self.assertEqual(
            (one.isEnabled(), many.isEnabled(), other.isEnabled()), (True, True, False)
        )
        cmb.setCurrentIndex(2)
        self.assertEqual(
            (one.isEnabled(), many.isEnabled(), other.isEnabled()), (False, True, False)
        )

    def test_multiple_triggers_feed_the_condition_in_order(self):
        opt = self._add(QtWidgets.QCheckBox, "chk_opt", setChecked=False)
        tpl = self._add(QtWidgets.QComboBox, "cmb_tpl")
        tpl.addItem("As Authored", None)
        tpl.addItem("Unity", "unity")
        out = self._add(QtWidgets.QComboBox, "cmb_out")
        self.sb.enable_when(
            self.ui, "cmb_out", ["chk_opt", "cmb_tpl"], lambda o, t: bool(o) or bool(t)
        )
        self.assertFalse(out.isEnabled())
        opt.setChecked(True)
        self.assertTrue(out.isEnabled())
        opt.setChecked(False)
        self.assertFalse(out.isEnabled())
        tpl.setCurrentIndex(1)
        self.assertTrue(out.isEnabled())

    def test_membership_condition_tests_every_trigger(self):
        """A set/list condition over several triggers is ALL-of, not first-only.

        The membership branch was `lambda v, *rest: v in allowed`, so it read
        the first trigger and threw the rest away -- the target enabled on
        cmb_a alone while cmb_b said otherwise. All-of is the only reading that
        matches the `condition is True` branch (already all-of) and the
        docstring's "one value per trigger".
        """
        a = self._add(QtWidgets.QComboBox, "cmb_a")
        b = self._add(QtWidgets.QComboBox, "cmb_b")
        for cmb in (a, b):
            cmb.addItem("fbx", "fbx")
            cmb.addItem("glb", "glb")
        out = self._add(QtWidgets.QSpinBox, "s_out")
        self.sb.enable_when(self.ui, "s_out", ["cmb_a", "cmb_b"], {"fbx"})

        self.assertTrue(out.isEnabled(), "both triggers on fbx -> enabled")
        b.setCurrentIndex(1)  # cmb_b leaves the allowed set
        self.assertFalse(out.isEnabled(), "second trigger must be able to veto")
        b.setCurrentIndex(0)
        self.assertTrue(out.isEnabled())
        a.setCurrentIndex(1)  # first trigger leaves it
        self.assertFalse(out.isEnabled())

    def test_equality_condition_tests_every_trigger(self):
        """Same defect, the plain-value branch (`v == condition`)."""
        a = self._add(QtWidgets.QComboBox, "cmb_ea")
        b = self._add(QtWidgets.QComboBox, "cmb_eb")
        for cmb in (a, b):
            cmb.addItems(["zero", "one"])
        out = self._add(QtWidgets.QSpinBox, "s_eq")
        self.sb.enable_when(self.ui, "s_eq", ["cmb_ea", "cmb_eb"], 1)

        a.setCurrentIndex(1)
        b.setCurrentIndex(1)
        self.assertTrue(out.isEnabled(), "both == 1 -> enabled")
        b.setCurrentIndex(0)
        self.assertFalse(out.isEnabled(), "second trigger must be able to veto")

    def test_single_trigger_membership_is_unchanged(self):
        """The counterweight: all-of must not disturb the 1-trigger case,
        which is every existing caller."""
        cmb = self._add(QtWidgets.QComboBox, "cmb_solo")
        cmb.addItem("fbx", "fbx")
        cmb.addItem("glb", "glb")
        out = self._add(QtWidgets.QSpinBox, "s_solo")
        self.sb.enable_when(self.ui, "s_solo", "cmb_solo", {"fbx"})
        self.assertTrue(out.isEnabled())
        cmb.setCurrentIndex(1)
        self.assertFalse(out.isEnabled())

    def test_a_name_that_shadows_a_qwidget_method_still_resolves_to_the_widget(self):
        """``getattr(ui, 'size')`` is ``QWidget.size``: the MainWindow refuses
        to bind such a name (it warns), so the pattern resolver read the
        METHOD and handed it to a rule (2026-09-14). The registry knows the
        widget; the resolver reads it there."""
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        spin = self._add(QtWidgets.QSpinBox, "size")
        self.assertEqual(self.sb.get_widgets_by_string_pattern(self.ui, "size"), [spin])
        self.sb.enable_when(self.ui, "size", "chk_master")
        self.assertFalse(spin.isEnabled())
        chk.setChecked(True)
        self.assertTrue(spin.isEnabled())

    def test_a_conflicting_second_rule_is_reported_not_silently_dropped(self):
        """Re-wiring the same pair is a no-op by design (an `_init` that
        re-runs must not stack rules) -- but a rule with DIFFERENT semantics
        being dropped silently is a defect, not idempotency."""
        cmb = self._add(QtWidgets.QComboBox, "cmb_conf")
        cmb.addItems(["a", "b"])
        self._add(QtWidgets.QSpinBox, "s_conf")
        self.sb.enable_when(self.ui, "s_conf", "cmb_conf", 0)
        with self.assertLogs(self.sb.logger, level="WARNING") as caught:
            self.sb.enable_when(self.ui, "s_conf", "cmb_conf", 1)
        self.assertTrue(
            any("s_conf" in m for m in caught.output),
            f"the dropped rule must name the target: {caught.output}",
        )

    def test_the_same_rule_spelled_differently_is_not_reported(self):
        """The counterweight to the conflict report: `{1, 2}` and `[1, 2]` mean
        the same thing to the membership branch, so re-wiring one as the other
        is idempotency, not a conflict, and must stay silent."""
        cmb = self._add(QtWidgets.QComboBox, "cmb_same")
        cmb.addItems(["a", "b", "c"])
        self._add(QtWidgets.QSpinBox, "s_same")
        self.sb.enable_when(self.ui, "s_same", "cmb_same", {1, 2})
        with self.assertNoLogs(self.sb.logger, level="WARNING"):
            self.sb.enable_when(self.ui, "s_same", "cmb_same", [2, 1])

    def test_target_registered_later_is_picked_up(self):
        """Order-independence: the rule is declared before the target exists
        (a WidgetComboBox row / option-box item registers after the slot that
        declares the dependency); ``on_child_registered`` completes it."""
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        self.sb.enable_when(self.ui, "s_late", "chk_master")
        spin = self._add(QtWidgets.QSpinBox, "s_late")
        self._drain()
        self.assertFalse(spin.isEnabled())
        chk.setChecked(True)
        self.assertTrue(spin.isEnabled())

    def test_trigger_registered_later_is_picked_up(self):
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.enable_when(self.ui, "s_dep", "chk_late")
        chk = self._add(QtWidgets.QCheckBox, "chk_late", setChecked=False)
        self._drain()
        self.assertFalse(spin.isEnabled())
        chk.setChecked(True)
        self.assertTrue(spin.isEnabled())

    def test_same_rule_twice_is_a_noop_and_refresh_reapplies(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=True)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        first = self.sb.enable_when(self.ui, "s_dep", "chk_master")
        second = self.sb.enable_when(self.ui, "s_dep", "chk_master")
        self.assertIs(first, second)
        # A change made with signals blocked (a preset load) is not announced…
        chk.blockSignals(True)
        chk.setChecked(False)
        chk.blockSignals(False)
        self.assertTrue(spin.isEnabled())
        # …until the bulk re-apply.
        self.sb.refresh_dependencies(self.ui)
        self.assertFalse(spin.isEnabled())

    def test_pattern_targets(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        spins = [self._add(QtWidgets.QSpinBox, f"s00{i}") for i in range(3)]
        self.sb.enable_when(self.ui, "s000-2", "chk_master")
        self.assertEqual([s.isEnabled() for s in spins], [False] * 3)
        chk.setChecked(True)
        self.assertEqual([s.isEnabled() for s in spins], [True] * 3)


class TestShowWhen(_Base):
    """``show_when`` is ``enable_when``'s visibility twin (2026-09-14): a
    setting the current choices make irrelevant is HIDDEN rather than grayed.
    A plain widget hides itself; an option-menu row goes through its
    ``WidgetComboBox``'s FieldVisibility, so a section whose every row is
    hidden takes its titled separator down with it."""

    def test_a_plain_widget_hides_and_shows_with_its_trigger(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.show_when(self.ui, "s_dep", "chk_master")
        self.assertTrue(spin.isHidden())
        chk.setChecked(True)
        self.assertFalse(spin.isHidden())
        self.assertTrue(spin.isEnabled(), "visibility, not enablement")

    def test_an_option_menu_row_hides_with_its_section_divider(self):
        from uitk.widgets.separator import Separator
        from uitk.widgets.widgetComboBox import WidgetComboBox

        fmt = self._add(QtWidgets.QComboBox, "cmb_fmt")
        fmt.addItem("FBX", "fbx")
        fmt.addItem("GLB", "glb")
        cmb = self._add(WidgetComboBox, "cmb_tasks")
        sep = Separator(title="GLB")
        rdo = QtWidgets.QCheckBox("rdo")
        rdo.setObjectName("rdo")
        size = QtWidgets.QCheckBox("ceiling")
        size.setObjectName("ceiling")
        keep = QtWidgets.QCheckBox("keep")
        keep.setObjectName("keep")
        other = Separator(title="Other")
        cmb.add(
            [
                (sep, "GLB"),
                (rdo, "rdo"),
                (size, "size"),
                (other, "Other"),
                (keep, "keep"),
            ]
        )
        for w in (rdo, size, keep):
            self.ui.register_widget(w)
        self.sb.show_when(self.ui, "rdo,ceiling", "cmb_fmt", "glb")
        self.assertFalse(cmb.is_row_visible(rdo))
        self.assertFalse(cmb.is_row_visible(size))
        self.assertFalse(cmb.is_row_visible(sep), "the section is empty")
        self.assertTrue(cmb.is_row_visible(keep), "an unruled row is untouched")
        self.assertTrue(cmb.is_row_visible(other), "its section still shows")
        fmt.setCurrentIndex(1)
        self.assertTrue(cmb.is_row_visible(rdo))
        self.assertTrue(cmb.is_row_visible(sep))

    def test_refresh_dependencies_reaches_show_when_rules(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=True)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.show_when(self.ui, "s_dep", "chk_master")
        self.assertFalse(spin.isHidden())
        chk.blockSignals(True)
        chk.setChecked(False)
        chk.blockSignals(False)
        self.sb.refresh_dependencies(self.ui)
        self.assertTrue(spin.isHidden())

    def test_a_hidden_target_stays_hidden_through_its_groups_collapse(self):
        """Expanding a CollapsableGroup re-shows its contents; a target the
        rule hid must not come back with them."""
        from uitk.widgets.collapsableGroup import CollapsableGroup

        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        group = CollapsableGroup("Options", self.central)
        group.restore_state = False
        QtWidgets.QVBoxLayout(group)
        self.layout.addWidget(group)
        spin = QtWidgets.QSpinBox(group)
        spin.setObjectName("s_dep")
        group.layout().addWidget(spin)
        self.ui.register_widget(spin)
        self.sb.show_when(self.ui, "s_dep", "chk_master")
        group.setChecked(False)
        group.setChecked(True)
        self.assertTrue(spin.isHidden())
        chk.setChecked(True)
        self.assertFalse(spin.isHidden(), "and the rule can still bring it back")

    def test_a_menu_closes_over_the_rows_a_rule_hides(self):
        """An option box kept its height when a format hid its settings: the rows left
        a hole above the buttons, and a menu opened without them cut them off when they
        came back."""
        from uitk.widgets.menu import Menu

        anchor = self._add(QtWidgets.QPushButton, "tb000")
        self.ui.show()
        menu = self.track_widget(Menu(parent=anchor))
        master = menu.add("QCheckBox", setObjectName="chk_master", setChecked=True)
        for i in range(6):
            menu.add("QCheckBox", setObjectName=f"chk00{i}", setText=f"Row {i}")
        self.sb.show_when(menu, "chk000-5", master)
        menu.show_as_popup(anchor_widget=anchor, position="bottom")
        self._drain()
        full = menu.height()
        master.setChecked(False)
        self._drain()
        closed = menu.height()
        self.assertLess(closed, full)
        menu.hide()
        menu.show_as_popup(anchor_widget=anchor, position="bottom")
        self.assertEqual(menu.height(), closed, "as tall as one opened without them")
        master.setChecked(True)
        self._drain()
        self.assertEqual(menu.height(), full)

    def test_a_panel_window_keeps_the_height_its_user_gave_it(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=True)
        self._add(QtWidgets.QTextEdit, "txt_log")
        self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.show_when(self.ui, "s_dep", "chk_master")
        self.ui.show()
        self.ui.resize(self.ui.width(), 700)
        self._drain()
        height = self.ui.height()
        chk.setChecked(False)
        self._drain()
        self.assertEqual(self.ui.height(), height)

    def test_a_plain_target_does_not_search_the_ui_for_a_host(self):
        """Asking each ancestor for ``fields`` reached the MainWindow, whose
        ``__getattr__`` answers an unknown name with a whole-UI ``findChild``
        -- once per target, per firing of the rule."""
        from unittest import mock

        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=False)
        self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.show_when(self.ui, "s_dep", "chk_master")
        searched = []
        search = self.sb._get_widget_from_ui
        with mock.patch.object(
            self.sb,
            "_get_widget_from_ui",
            side_effect=lambda ui, name: searched.append(name) or search(ui, name),
        ):
            chk.setChecked(True)
        self.assertNotIn("fields", searched)


class TestTextFrom(_Base):
    """``text_from`` — enable_when's text counterpart: a widget that names its own
    outcome instead of hiding it behind an option box."""

    def test_applies_at_wire_time_not_just_on_change(self):
        """The step hand-wiring forgets: a connection alone leaves the .ui's text
        standing until the user touches something, which is already wrong whenever a
        source starts non-default or was restored from session state."""
        spin = self._add(QtWidgets.QSpinBox, "s003")
        spin.setValue(30)
        btn = self._add(QtWidgets.QPushButton, "tb000")
        btn.setText("Crease")
        self.sb.text_from(self.ui, "tb000", "s003", "Crease {}".format)
        self.assertEqual(btn.text(), "Crease 30")
        spin.setValue(45)
        self.assertEqual(btn.text(), "Crease 45")

    def test_a_pattern_source_unpacks_and_feeds_one_value_per_widget(self):
        """Unlike enable_when's trigger, which resolves one ref to one widget."""
        boxes = [
            self._add(QtWidgets.QCheckBox, f"chk02{i}", setChecked=False)
            for i in (4, 5, 6)
        ]
        btn = self._add(QtWidgets.QPushButton, "tb003")
        self.sb.text_from(
            self.ui,
            "tb003",
            "chk024-26",
            lambda *on: "Constrain: ON" if any(on) else "Constrain: OFF",
        )
        self.assertEqual(btn.text(), "Constrain: OFF")
        boxes[1].setChecked(True)
        self.assertEqual(btn.text(), "Constrain: ON")
        boxes[1].setChecked(False)
        self.assertEqual(btn.text(), "Constrain: OFF")

    def test_several_sources_feed_the_formatter_in_declared_order(self):
        scope = self._add(QtWidgets.QComboBox, "cmb_scope")
        scope.addItem("Selected Only", "selected")
        scope.addItem("Entire Scene", "all")
        save = self._add(QtWidgets.QComboBox, "cmb_save")
        save.addItem("Alongside Scene File", "scene_dir")
        save.addItem("Prompt for File", "prompt")
        btn = self._add(QtWidgets.QPushButton, "tb003")
        self.sb.text_from(
            self.ui,
            "tb003",
            ["cmb_scope", "cmb_save"],
            lambda scope_, save_: f"{scope_}/{save_}",
        )
        self.assertEqual(btn.text(), "selected/scene_dir")
        scope.setCurrentIndex(1)
        self.assertEqual(btn.text(), "all/scene_dir")
        save.setCurrentIndex(1)
        self.assertEqual(btn.text(), "all/prompt")

    def test_a_per_source_reader_overrides_only_the_named_widget(self):
        """A combo whose items carry data reads as DATA by default; the label is
        what a self-describing button wants to say, so one source opts out."""
        scope = self._add(QtWidgets.QComboBox, "cmb_scope")
        scope.addItem("Selected Only", "selected")
        fmt = self._add(QtWidgets.QComboBox, "cmb_format")
        fmt.addItem("FBX", "fbx")
        fmt.addItem("GLB", "glb")
        btn = self._add(QtWidgets.QPushButton, "tb003")
        self.sb.text_from(
            self.ui,
            "tb003",
            ["cmb_scope", "cmb_format"],
            lambda scope_, fmt_: f"{scope_} {fmt_}",
            value={"cmb_format": lambda w: w.currentText()},
        )
        self.assertEqual(btn.text(), "selected FBX")
        fmt.setCurrentIndex(1)
        self.assertEqual(btn.text(), "selected GLB")

    def test_a_single_callable_reader_applies_to_every_source(self):
        one = self._add(QtWidgets.QComboBox, "cmb_a")
        one.addItem("Alpha", "a")
        two = self._add(QtWidgets.QComboBox, "cmb_b")
        two.addItem("Beta", "b")
        btn = self._add(QtWidgets.QPushButton, "tb000")
        self.sb.text_from(
            self.ui,
            "tb000",
            ["cmb_a", "cmb_b"],
            lambda a, b: f"{a}+{b}",
            value=lambda w: w.currentText(),
        )
        self.assertEqual(btn.text(), "Alpha+Beta")

    def test_a_source_registered_later_is_picked_up(self):
        btn = self._add(QtWidgets.QPushButton, "tb000")
        btn.setText("untouched")
        self.sb.text_from(self.ui, "tb000", "s_late", "Value {}".format)
        # An exact name that does not resolve yet holds the whole rule rather than
        # formatting a partial reading.
        self.assertEqual(btn.text(), "untouched")
        spin = self._add(QtWidgets.QSpinBox, "s_late")
        spin.setValue(7)
        self._drain()
        self.assertEqual(btn.text(), "Value 7")

    def test_a_target_registered_later_is_picked_up(self):
        spin = self._add(QtWidgets.QSpinBox, "s003")
        spin.setValue(3)
        self.sb.text_from(self.ui, "tb_late", "s003", "Crease {}".format)
        btn = self._add(QtWidgets.QPushButton, "tb_late")
        self._drain()
        self.assertEqual(btn.text(), "Crease 3")

    def test_same_rule_twice_is_a_noop_and_refresh_reapplies(self):
        spin = self._add(QtWidgets.QSpinBox, "s003")
        spin.setValue(1)
        btn = self._add(QtWidgets.QPushButton, "tb000")
        first = self.sb.text_from(self.ui, "tb000", "s003", "Crease {}".format)
        second = self.sb.text_from(self.ui, "tb000", "s003", "Crease {}".format)
        self.assertIs(first, second, "an _init that re-runs must not stack rules")
        # A change made with signals blocked (a preset load) is not announced…
        spin.blockSignals(True)
        spin.setValue(9)
        spin.blockSignals(False)
        self.assertEqual(btn.text(), "Crease 1")
        # …until the bulk re-apply, which must reach text rules too, not only
        # enable_when's (they live in separate registries).
        self.sb.refresh_dependencies(self.ui)
        self.assertEqual(btn.text(), "Crease 9")

    def test_refresh_dependencies_still_reaches_enable_when_rules(self):
        """The registry widening must not cost the original its bulk refresh."""
        chk = self._add(QtWidgets.QCheckBox, "chk_master", setChecked=True)
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.enable_when(self.ui, "s_dep", "chk_master")
        self.sb.text_from(self.ui, "chk_master", "s_dep", "Master {}".format)
        chk.blockSignals(True)
        chk.setChecked(False)
        chk.blockSignals(False)
        self.sb.refresh_dependencies(self.ui)
        self.assertFalse(spin.isEnabled())

    def test_a_raising_formatter_leaves_the_text_alone(self):
        """A half-built source must not blank the label or take the panel down."""
        spin = self._add(QtWidgets.QSpinBox, "s003")
        btn = self._add(QtWidgets.QPushButton, "tb000")
        btn.setText("held")

        def boom(_value):
            raise ValueError("not ready")

        self.sb.text_from(self.ui, "tb000", "s003", boom)
        self.assertEqual(btn.text(), "held")
        spin.setValue(5)
        self.assertEqual(btn.text(), "held")

    def test_a_target_that_is_also_a_source_does_not_recurse(self):
        """``setText`` on a line edit emits ``textChanged``, which would re-enter
        apply forever. A hang is the one failure mode a UI helper must not have, so
        the write is fenced."""
        field = self._add(QtWidgets.QLineEdit, "txt000")
        field.setText("a")
        seen = []

        def shout(value):
            seen.append(value)
            return value.upper()

        self.sb.text_from(self.ui, "txt000", "txt000", shout)
        self.assertEqual(field.text(), "A")
        self.assertEqual(seen, ["a"], "the write-back must not re-enter the rule")

    def test_several_targets_share_one_derived_text(self):
        spin = self._add(QtWidgets.QSpinBox, "s003")
        spin.setValue(2)
        buttons = [self._add(QtWidgets.QPushButton, f"b00{i}") for i in range(3)]
        self.sb.text_from(self.ui, "b000-2", "s003", "Crease {}".format)
        self.assertEqual([b.text() for b in buttons], ["Crease 2"] * 3)


class TestTextFromOnAnOptionBoxMenu(_Base):
    """The shape every real caller uses: the ``ui`` is an option box's ``menu``.

    Worth its own case because a Menu is not a MainWindow — it exposes its items as
    attributes (so the names resolve) but has no ``on_child_registered``, so the
    late-registration hook is skipped. That is correct here: an ``_init`` slot adds
    every option before it wires the rule, so there is nothing left to arrive.
    """

    def _button(self, name="tb003"):
        from uitk.widgets.pushButton import PushButton

        btn = PushButton()
        btn.setObjectName(name)
        btn.setText("placeholder")
        self.track_widget(btn)
        return btn

    def test_the_export_button_shape_reads_data_and_label_from_one_menu(self):
        btn = self._button()
        menu = btn.option_box.menu
        scope = menu.add("QComboBox", setObjectName="cmb_scope")
        scope.addItem("Selected Only", "selected")
        scope.addItem("Entire Scene", "all")
        fmt = menu.add("QComboBox", setObjectName="cmb_format")
        fmt.addItem("FBX", "fbx")
        fmt.addItem("GLB", "glb")

        self.sb.text_from(
            menu,
            btn,
            ["cmb_scope", "cmb_format"],
            lambda scope_, fmt_: f"Export {scope_} {fmt_}",
            value={"cmb_format": lambda w: w.currentText()},
        )
        # Scope by DATA (the default reader), format by LABEL (the override).
        self.assertEqual(btn.text(), "Export selected FBX")
        scope.setCurrentIndex(1)
        self.assertEqual(btn.text(), "Export all FBX")
        fmt.setCurrentIndex(1)
        self.assertEqual(btn.text(), "Export all GLB")

    def test_the_constrain_button_shape_unpacks_a_checkbox_pattern(self):
        btn = self._button("tb003")
        menu = btn.option_box.menu
        for name in ("chk024", "chk025", "chk026"):
            menu.add("QCheckBox", setObjectName=name, setText=name)

        self.sb.text_from(
            menu,
            btn,
            "chk024-26",
            lambda *on: "Constrain: ON" if any(on) else "Constrain: OFF",
        )
        self.assertEqual(btn.text(), "Constrain: OFF")
        menu.chk025.setChecked(True)
        self.assertEqual(btn.text(), "Constrain: ON")
        menu.chk025.setChecked(False)
        self.assertEqual(btn.text(), "Constrain: OFF")

    def test_a_rule_that_can_never_fire_says_so(self):
        """The whole reason this class of bug survived: nothing announced it.

        Against a Menu there is no ``on_child_registered``, so resolving nothing at
        wire time is not "waiting" — the names are on another container and the rule
        is dead. Both rules report it, at WARNING, which is the level the suites and
        the app actually run at.
        """
        btn = self._button()
        btn.option_box.menu.add("QCheckBox", setObjectName="chk024", setText="A")

        for wire in (
            lambda: self.sb.text_from(btn.menu, btn, "chk024-26", str),
            lambda: self.sb.text_from(btn.menu, btn, "chk024", str),
            lambda: self.sb.enable_when(btn.menu, "chk024", "chk025"),
        ):
            with self.subTest(wire=wire):
                with self.assertLogs(self.sb.logger, level="WARNING") as caught:
                    wire()
                self.assertTrue(
                    any("can never fire" in line for line in caught.output),
                    caught.output,
                )

    def test_a_rule_wired_to_the_right_menu_stays_quiet(self):
        btn = self._button()
        menu = btn.option_box.menu
        for name in ("chk024", "chk025", "chk026"):
            menu.add("QCheckBox", setObjectName=name, setText=name)
        with self.assertNoLogs(self.sb.logger, level="WARNING"):
            self.sb.text_from(menu, btn, "chk024-26", lambda *on: str(any(on)))
            self.sb.enable_when(menu, "chk025", "chk024")

    def test_holding_for_a_late_registration_is_not_reported_as_dead(self):
        """A MainWindow CAN deliver later, so an unresolved name there is patience,
        not a mistake — the warning must not fire on the order-independent path."""
        with self.assertNoLogs(self.sb.logger, level="WARNING"):
            self.sb.text_from(self.ui, "tb_late", "s_late", "Value {}".format)
            self.sb.enable_when(self.ui, "s_dep_late", "chk_late")
        btn = self._add(QtWidgets.QPushButton, "tb_late")
        spin = self._add(QtWidgets.QSpinBox, "s_late")
        spin.setValue(4)
        self._drain()
        self.assertEqual(btn.text(), "Value 4")

    def test_the_option_box_menu_is_not_the_widgets_context_menu(self):
        """The trap the rule's explicit ``ui`` argument closes: uitk's option box
        deliberately does not reuse ``MenuMixin``'s context menu, so a name pattern
        aimed at ``widget.menu`` resolves to nothing — and iterating nothing connects
        nothing, with no exception and no warning."""
        btn = self._button()
        btn.option_box.menu.add("QCheckBox", setObjectName="chk024", setText="A")
        self.assertIsNot(btn.menu, btn.option_box.menu)
        self.assertIsNotNone(getattr(btn.option_box.menu, "chk024", None))
        self.assertIsNone(getattr(btn.menu, "chk024", None))
        self.assertEqual(
            self.sb.get_widgets_by_string_pattern(btn.menu, "chk024-26"), []
        )


class TestValueFrom(_Base):
    """``value_from`` — the family's third rule: derive a widget's VALUE.

    The shape it exists for is the lightmap baker's Quality combo: it fills
    Resolution / Samples, the user may then move either dial, and the combo has
    to stop claiming a tier the bake is no longer using.
    """

    def _quality_panel(self, samples=4):
        """A Quality combo over two dials — the lightmap baker's Quality group."""
        cmb = self._add(QtWidgets.QComboBox, "cmb000")
        cmb.addItems(["preview", "quest", "desktop", "Custom"])
        res = self._add(QtWidgets.QComboBox, "cmb_resolution")
        for value in (256, 1024, 2048):
            res.addItem(f"Resolution:\t{value}", value)
        res.setCurrentIndex(1)  # 1024
        spn = self._add(QtWidgets.QSpinBox, "spn_samples", setMaximum=4096)
        spn.setValue(samples)
        return cmb, res, spn

    @staticmethod
    def _preset_for_dials(resolution, samples):
        return {(256, 2): "preview", (1024, 4): "quest", (2048, 8): "desktop"}.get(
            (int(resolution), int(samples)), "Custom"
        )

    def test_names_the_matching_preset_at_wire_time_and_custom_once_a_dial_moves(self):
        cmb, res, spn = self._quality_panel()
        cmb.setCurrentIndex(0)  # "preview" — deliberately wrong for 1024/4
        self.sb.value_from(
            self.ui, "cmb000", ["cmb_resolution", "spn_samples"], self._preset_for_dials
        )
        # Applied at WIRE TIME: a rule that is only connected would leave the
        # stale "preview" standing until the user touched a dial.
        self.assertEqual(cmb.currentText(), "quest")
        spn.setValue(9)
        self.assertEqual(cmb.currentText(), "Custom")
        spn.setValue(8)
        res.setCurrentIndex(2)  # 2048
        self.assertEqual(cmb.currentText(), "desktop")

    def test_the_write_reaches_the_targets_own_slot(self):
        """Not signal-blocked by design: a derived value is a real change, and a
        preset combo's own handler is what re-applies the rest of that preset."""
        cmb, _res, spn = self._quality_panel()
        seen = []
        cmb.currentIndexChanged.connect(lambda i: seen.append(cmb.itemText(i)))
        self.sb.value_from(
            self.ui, "cmb000", ["cmb_resolution", "spn_samples"], self._preset_for_dials
        )
        self.assertEqual(seen, ["quest"])
        spn.setValue(9)
        self.assertEqual(seen, ["quest", "Custom"])

    def test_a_uitk_combo_is_written_by_index_not_setCurrentText(self):
        """uitk's ``ComboBox.setCurrentText`` is ``@Signals.blockSignals``-
        decorated, so writing through it would move the display without telling
        anything downstream — the bug that made *Restore Defaults* silent."""
        from uitk.widgets.comboBox import ComboBox

        cmb = self._add(ComboBox, "cmb000")
        cmb.addItems(["preview", "quest", "Custom"])
        chk = self._add(QtWidgets.QCheckBox, "chk_hq", setChecked=False)
        seen = []
        cmb.currentIndexChanged.connect(seen.append)
        self.sb.value_from(
            self.ui, "cmb000", "chk_hq", lambda on: "quest" if on else "preview"
        )
        self.assertEqual(cmb.currentText(), "preview")
        chk.setChecked(True)
        self.assertEqual(cmb.currentText(), "quest")
        self.assertTrue(seen, "the write must fire the combo's change signal")

    def test_a_resolver_returning_none_declines(self):
        """ "No opinion about this combination" needs no sentinel value."""
        cmb, _res, spn = self._quality_panel()
        cmb.setCurrentIndex(2)  # "desktop"
        self.sb.value_from(
            self.ui,
            "cmb000",
            "spn_samples",
            lambda s: "quest" if s == 4 else None,
        )
        self.assertEqual(cmb.currentText(), "quest")
        spn.setValue(99)
        self.assertEqual(cmb.currentText(), "quest", "None must leave the target be")

    def test_a_value_no_target_can_hold_is_reported_not_coerced(self):
        """Never fall back to row 0 the way ``setAsCurrent`` does — a derived rule
        rewriting the user's selection to something nobody asked for is worse
        than doing nothing."""
        cmb, _res, spn = self._quality_panel()
        cmb.setCurrentIndex(1)  # "quest"
        with self.assertLogs(self.sb.logger, level="WARNING") as caught:
            self.sb.value_from(self.ui, "cmb000", "spn_samples", lambda s: "nonesuch")
        self.assertTrue(
            any("no item for" in line for line in caught.output), caught.output
        )
        self.assertEqual(cmb.currentText(), "quest")
        self.assertEqual(spn.value(), 4, "the sources must be untouched too")

    def test_writes_are_the_readers_inverse_across_widget_types(self):
        """Spin box, checkable button, line edit and a DATA-backed combo — each
        written the way ``_WIDGET_VALUE_READERS`` would read it back.

        Everything but the combo is delegated to ``ValueManager.set_value``, so
        this also pins that the delegation never reaches a button's LABEL."""
        master = self._add(QtWidgets.QSpinBox, "s_master", setMaximum=100)
        spin = self._add(QtWidgets.QSpinBox, "s_out", setMaximum=100)
        check = self._add(QtWidgets.QCheckBox, "chk_out", setText="label")
        field = self._add(QtWidgets.QLineEdit, "txt_out")
        combo = self._add(QtWidgets.QComboBox, "cmb_out")
        combo.addItem("Low", 1)
        combo.addItem("High", 9)

        self.sb.value_from(self.ui, "s_out", "s_master", lambda v: v * 2)
        self.sb.value_from(self.ui, "chk_out", "s_master", lambda v: v > 5)
        self.sb.value_from(self.ui, "txt_out", "s_master", lambda v: f"n={v}")
        self.sb.value_from(self.ui, "cmb_out", "s_master", lambda v: 9 if v > 5 else 1)

        master.setValue(7)
        self.assertEqual(spin.value(), 14)
        self.assertTrue(check.isChecked())
        self.assertEqual(
            check.text(), "label", "a button's LABEL must never take the value"
        )
        self.assertEqual(field.text(), "n=7")
        # Written by item DATA, which is also how the reader reports it.
        self.assertEqual(combo.currentText(), "High")
        self.assertEqual(self.sb._combo_value(combo), 9)

    def test_a_bool_never_lands_on_a_combo_row(self):
        """``isinstance(True, int)`` is True, so an unguarded row-index fallback
        would silently select row 0 for a resolver that returns False."""
        chk = self._add(QtWidgets.QCheckBox, "chk_src", setChecked=True)
        cmb = self._add(QtWidgets.QComboBox, "cmb_out")
        cmb.addItems(["alpha", "beta"])
        cmb.setCurrentIndex(1)

        with self.assertLogs(self.sb.logger, level="WARNING"):
            self.sb.value_from(self.ui, "cmb_out", "chk_src", lambda on: on)
        self.assertEqual(cmb.currentText(), "beta", "row 0 must not be guessed")
        chk.setChecked(False)
        self.assertEqual(cmb.currentText(), "beta")

    def test_a_target_outside_the_writable_set_is_reported(self):
        """A QLabel holds no *value* the readers know — say so, do not guess."""
        spin = self._add(QtWidgets.QSpinBox, "s_master", setMaximum=100)
        label = self._add(QtWidgets.QLabel, "lbl_out")
        label.setText("untouched")

        with self.assertLogs(self.sb.logger, level="WARNING") as caught:
            self.sb.value_from(self.ui, "lbl_out", "s_master", lambda v: f"n={v}")
        self.assertTrue(
            any("no value setter" in line for line in caught.output), caught.output
        )
        self.assertEqual(label.text(), "untouched")
        spin.setValue(3)
        self.assertEqual(label.text(), "untouched")

    def test_the_delegation_coerces_where_that_is_unambiguous(self):
        """``ValueManager.set_value`` parses a numeric string into a spin box —
        pinned because ``value_from`` now advertises that behavior."""
        master = self._add(QtWidgets.QSpinBox, "s_master", setMaximum=100)
        out = self._add(QtWidgets.QSpinBox, "s_out", setMaximum=100)
        self.sb.value_from(self.ui, "s_out", "s_master", lambda v: str(v * 2))
        master.setValue(6)
        self.assertEqual(out.value(), 12)

    def test_several_targets_share_one_derived_value(self):
        master = self._add(QtWidgets.QSpinBox, "s_master", setMaximum=100)
        spins = [
            self._add(QtWidgets.QSpinBox, f"s00{i}", setMaximum=100) for i in range(3)
        ]
        self.sb.value_from(self.ui, "s000-2", "s_master", lambda v: v + 1)
        master.setValue(5)
        self.assertEqual([s.value() for s in spins], [6, 6, 6])

    def test_a_target_that_is_also_a_source_does_not_recurse(self):
        """``setValue`` emits ``valueChanged``, which would re-enter apply forever.
        A hang is the one failure mode a UI helper must not have."""
        spin = self._add(QtWidgets.QSpinBox, "s000", setMaximum=100)
        spin.setValue(3)
        seen = []

        def snap(value):
            seen.append(value)
            return value - (value % 5)

        self.sb.value_from(self.ui, "s000", "s000", snap)
        self.assertEqual(spin.value(), 0)
        self.assertEqual(seen, [3], "the write-back must not re-enter the rule")

    def test_a_raising_resolver_leaves_the_value_alone(self):
        spin = self._add(QtWidgets.QSpinBox, "s_master", setMaximum=100)
        out = self._add(QtWidgets.QSpinBox, "s_out", setMaximum=100)
        out.setValue(42)

        def boom(_value):
            raise ValueError("not ready")

        self.sb.value_from(self.ui, "s_out", "s_master", boom)
        self.assertEqual(out.value(), 42)
        spin.setValue(5)
        self.assertEqual(out.value(), 42)

    def test_a_source_registered_later_is_picked_up(self):
        out = self._add(QtWidgets.QSpinBox, "s_out", setMaximum=100)
        out.setValue(1)
        self.sb.value_from(self.ui, "s_out", "s_late", lambda v: v * 3)
        self.assertEqual(out.value(), 1, "an unresolved exact name holds the rule")
        late = self._add(QtWidgets.QSpinBox, "s_late", setMaximum=100)
        late.setValue(4)
        self._drain()
        self.assertEqual(out.value(), 12)

    def test_same_rule_twice_is_a_noop_and_refresh_reapplies(self):
        master = self._add(QtWidgets.QSpinBox, "s_master", setMaximum=100)
        master.setValue(2)
        out = self._add(QtWidgets.QSpinBox, "s_out", setMaximum=100)
        first = self.sb.value_from(self.ui, "s_out", "s_master", lambda v: v * 10)
        second = self.sb.value_from(self.ui, "s_out", "s_master", lambda v: v * 10)
        self.assertIs(first, second, "an _init that re-runs must not stack rules")
        self.assertEqual(out.value(), 20)
        # A change made with signals blocked (a preset load) is not announced…
        master.blockSignals(True)
        master.setValue(5)
        master.blockSignals(False)
        self.assertEqual(out.value(), 20)
        # …until the bulk re-apply, which must reach value rules too.
        self.sb.refresh_dependencies(self.ui)
        self.assertEqual(out.value(), 50)

    def test_a_rule_that_can_never_fire_says_so(self):
        from uitk.widgets.pushButton import PushButton

        btn = PushButton()
        btn.setObjectName("tb003")
        self.track_widget(btn)
        btn.option_box.menu.add("QCheckBox", setObjectName="chk024", setText="A")
        with self.assertLogs(self.sb.logger, level="WARNING") as caught:
            self.sb.value_from(btn.menu, "chk024", "chk025", str)
        self.assertTrue(
            any("can never fire" in line for line in caught.output), caught.output
        )


class TestAWidgetThatNamesItsOwnValue(_Base):
    """A widget may name its own change signal and value (``state_signal`` /
    ``state_value`` / ``set_state_value``) -- a check list, whose value is its
    checked SET. The rules read, watch and write it by those, as persistence
    does. They went by its Qt base class: a ``QListWidget`` has no value
    reader or writer, and its default signal, ``itemClicked``, never fires for
    a check made in code.
    Fixed: 2026-10-04
    """

    def _check_list(self, name):
        from uitk.bridge.spec import AttributeSpec, KindFactory

        widget = KindFactory.make_widget(
            AttributeSpec(
                key=name,
                kind="check_list",
                choices=[("A", "a"), ("B", "b")],
                default=[],
            ),
            self.central,
        )
        widget.setObjectName(name)
        self.layout.addWidget(widget)
        self.ui.register_widget(widget)
        return widget

    def test_a_rule_reads_and_watches_it_by_its_own_value_and_signal(self):
        scripts = self._check_list("lst_scripts")
        spin = self._add(QtWidgets.QSpinBox, "s_dep")
        self.sb.enable_when(
            self.ui, "s_dep", "lst_scripts", lambda checked: "b" in checked
        )
        self.assertFalse(spin.isEnabled())
        scripts.item(1).setCheckState(QtCore.Qt.Checked)  # a check made in code
        self.assertTrue(spin.isEnabled())

    def test_a_rule_writes_it_by_its_own_value(self):
        chk = self._add(QtWidgets.QCheckBox, "chk_all", setChecked=False)
        scripts = self._check_list("lst_scripts")
        self.sb.value_from(
            self.ui, "lst_scripts", "chk_all", lambda on: ["a", "b"] if on else []
        )
        chk.setChecked(True)
        self.assertEqual(scripts.state_value(), ["a", "b"])


class TestCheckFields(_Base):
    """``check_fields`` -- the family's fourth rule: mark the fields a set of
    rules refuses, each with its reason, while the person edits.

    The shape it exists for is LOD Groups' Create page: a list of limits holds
    one value per level another field states, so editing either can put the
    other out of step, and the one out of step is the one to mark.
    """

    LIMITS_TIP = "Max deviation per level."

    def _form(self, count="3", limits="1, 2, 3"):
        count_field = self._add(QtWidgets.QLineEdit, "txt_count")
        count_field.setText(count)
        limits_field = self._add(QtWidgets.QLineEdit, "txt_limits")
        limits_field.setText(limits)
        limits_field.setToolTip(self.LIMITS_TIP)
        return count_field, limits_field

    @staticmethod
    def _rules():
        import pythontk as ptk

        def numbers(text):
            try:
                return [float(part) for part in str(text or "").split(",") if part.strip()]
            except ValueError:
                raise ValueError(f"Not a number list: {text!r}.")

        def in_step(count, limits):
            if len(limits) not in (1, int(count)):
                raise ValueError(f"{len(limits)} limits for {int(count)} levels.")

        return (
            ptk.FieldRules()
            .field("count", int)
            .field("limits", numbers)
            .rule(("count", "limits"), in_step, blames="limits")
        )

    def _wire(self, debounce_ms=0, **fields):
        fields = fields or {"count": "txt_count", "limits": "txt_limits"}
        return self.sb.check_fields(
            self.ui, fields, self._rules().problems, debounce_ms=debounce_ms
        )

    def test_values_in_step_mark_nothing_at_wire_time(self):
        count, limits = self._form()
        self._wire()
        self.assertIsNone(limits.property("actionState"))
        self.assertIsNone(count.property("actionState"))
        self.assertEqual(limits.toolTip(), self.LIMITS_TIP)

    def test_editing_one_field_marks_the_other_it_puts_out_of_step(self):
        count, limits = self._form()
        self._wire()
        count.setText("4")
        self.assertEqual(limits.property("actionState"), "invalid")
        self.assertIsNone(count.property("actionState"), "only the blamed field")
        self.assertIn("3 limits for 4 levels.", limits.toolTip())
        self.assertIn(self.LIMITS_TIP, limits.toolTip(), "its own help stays")

    def test_the_mark_clears_and_the_own_tooltip_returns_once_in_step(self):
        count, limits = self._form()
        self._wire()
        count.setText("4")
        limits.setText("1, 2, 3, 4")
        self.assertIsNone(limits.property("actionState"))
        self.assertEqual(limits.toolTip(), self.LIMITS_TIP)

    def test_a_field_refused_alone_is_marked_with_its_own_reason(self):
        count, limits = self._form()
        self._wire()
        limits.setText("1, x")
        self.assertEqual(limits.property("actionState"), "invalid")
        self.assertIn("Not a number list", limits.toolTip())

    def test_values_out_of_step_at_wire_time_are_marked_at_once(self):
        _count, limits = self._form(limits="1, 2")
        self._wire()
        self.assertEqual(limits.property("actionState"), "invalid")

    def test_a_mark_waits_for_the_typing_to_pause_and_a_clear_does_not(self):
        count, limits = self._form()
        self._wire(debounce_ms=40)
        count.setText("4")
        self.assertIsNone(
            limits.property("actionState"), "no red flash mid-typing"
        )
        QtCore.QThread.msleep(60)
        self._drain()
        self.assertEqual(limits.property("actionState"), "invalid")
        count.setText("3")
        self.assertIsNone(limits.property("actionState"), "a fix shows at once")

    def test_an_expectation_passed_in_is_read_at_check_time(self):
        """A value no widget holds (the levels a group already has) is passed as
        a callable; a change to it is announced by ``refresh_dependencies``."""
        _count, limits = self._form()
        levels = {"count": 3}
        self._wire(count=lambda: levels["count"], limits="txt_limits")
        self.assertIsNone(limits.property("actionState"))
        levels["count"] = 5
        self.sb.refresh_dependencies(self.ui)
        self.assertEqual(limits.property("actionState"), "invalid")

    def test_wiring_the_same_fields_twice_is_one_rule(self):
        self._form()
        first = self._wire()
        second = self._wire()
        self.assertIs(first, second)

    def test_a_field_registered_later_is_checked_when_it_arrives(self):
        limits = self._add(QtWidgets.QLineEdit, "txt_limits")
        limits.setText("1, 2")
        self._wire()
        self.assertIsNone(limits.property("actionState"), "holds while one is missing")
        count = self._add(QtWidgets.QLineEdit, "txt_count")
        count.setText("3")
        self._drain()
        self.assertEqual(limits.property("actionState"), "invalid")

    def test_a_check_that_breaks_leaves_the_marks_as_they_are(self):
        _count, limits = self._form(limits="1, 2")
        calls = []

        def problems(values):
            calls.append(values)
            if len(calls) > 1:
                raise RuntimeError("a bug in the rules")
            return {"limits": "Out of step."}

        self.sb.check_fields(
            self.ui, {"count": "txt_count", "limits": "txt_limits"}, problems,
            debounce_ms=0,
        )
        self.assertEqual(limits.property("actionState"), "invalid")
        limits.setText("1, 2, 3")
        self.assertEqual(limits.property("actionState"), "invalid")


class TestConnectMulti(_Base):
    def test_a_widget_that_fails_is_reported_with_its_traceback_not_raised(self):
        # Regression: the report named the slot loop's variable, unbound when
        # the failure came before that loop -- so the report itself raised
        # NameError out of connect_multi instead of logging the real error.
        class Failing:
            def __getattr__(self, name):
                raise RuntimeError(f"cannot read {name!r}")

        with self.assertLogs(self.sb.logger, level="ERROR") as captured:
            self.sb.connect_multi(self.ui, [Failing()], "toggled", lambda: None)

        (record,) = captured.records
        self.assertIn("cannot read 'toggled'", record.getMessage())
        self.assertIs(record.exc_info[0], RuntimeError)


if __name__ == "__main__":
    unittest.main(verbosity=2)
