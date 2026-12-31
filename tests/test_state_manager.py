# !/usr/bin/python
# coding=utf-8
"""Regression coverage for ``StateManager`` combo persistence modes.

Locks down ``widget.restore_by`` (``"index"`` default / ``"text"`` / ``"data"``):
the fix for a combo whose item list is rebuilt at runtime (e.g. the scene
exporter's FBX-preset combo, populated from a directory scan each show). With
the default index-based persistence a selection saved one session lands on the
wrong item -- or, when the list is now shorter, falls out of range and resets
the combo to item 0 ("resets to None") -- the next session. Persisting by the
item *text* / *data* survives the list reordering, growing, and shrinking.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtWidgets

from uitk.widgets.comboBox import ComboBox
from uitk.managers.state_manager import StateManager

# Item dicts standing in for a directory scan of ``*.fbxexportpreset`` files.
LIST_ORIG = {
    "None": None,
    "presetA": "/a.fbxexportpreset",
    "presetB": "/b.fbxexportpreset",
}
LIST_REORDERED = {
    "None": None,
    "presetB": "/b.fbxexportpreset",
    "presetA": "/a.fbxexportpreset",
}
LIST_SHRUNK = {"None": None, "presetB": "/b.fbxexportpreset"}  # presetA deleted


class _ComboPersistBase(QtBaseTestCase):
    """A real ``ComboBox`` + ``StateManager`` over a throwaway ini store."""

    def setUp(self):
        super().setUp()
        self._dir = tempfile.TemporaryDirectory()
        ini = os.path.join(self._dir.name, "state.ini")
        self.store = QtCore.QSettings(ini, QtCore.QSettings.IniFormat)
        self.sm = StateManager(self.store)

    def tearDown(self):
        self._dir.cleanup()
        super().tearDown()

    def make_combo(self, items, restore_by=None):
        """Build a state-managed combo with the attrs register_widget sets."""
        c = self.track_widget(ComboBox())
        c.setObjectName("cmb000")
        c.restore_state = True
        c.derived_type = QtWidgets.QComboBox  # truthy -> StateManager signal path
        c.default_signals = lambda: "currentIndexChanged"
        if restore_by is not None:
            c.restore_by = restore_by
        c.add(items, clear=True)
        return c


class TestIndexModeIsTheDefault(_ComboPersistBase):
    """Default (no ``restore_by``) keeps the historical index-based behavior."""

    def test_same_list_restores(self):
        c1 = self.make_combo(LIST_ORIG)
        c1.setCurrentIndex(2)
        self.sm.save(c1)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), 2)

        c2 = self.make_combo(LIST_ORIG)
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")

    def test_shrunk_list_is_the_bug_index_mode_cannot_survive(self):
        # Documents *why* the feature exists: index mode resets to item 0 when
        # the saved index is out of range against a now-shorter list.
        c1 = self.make_combo(LIST_ORIG)
        c1.setCurrentIndex(2)
        self.sm.save(c1)

        c2 = self.make_combo(LIST_SHRUNK)
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "None")  # NOT presetB


class TestTextMode(_ComboPersistBase):
    """``restore_by='text'`` persists the selection by item text."""

    def test_stores_text_not_index(self):
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(2)
        self.sm.save(c1)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetB")

    def test_survives_reordered_list(self):
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(2)
        self.sm.save(c1)

        c2 = self.make_combo(LIST_REORDERED, restore_by="text")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")

    def test_survives_shrunk_list(self):
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(2)
        self.sm.save(c1)

        c2 = self.make_combo(LIST_SHRUNK, restore_by="text")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")

    def test_save_ignores_index_delivered_by_change_signal(self):
        # MainWindow's change wire calls ``state.save(widget, <index>)`` because
        # currentIndexChanged carries the index; text mode must re-derive.
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(1)
        self.sm.save(c1, value=1)  # the index the signal would pass
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetA")

    def test_missing_value_keeps_current_selection(self):
        # A saved preset that no longer exists must not force the combo to item 0.
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(1)  # presetA
        self.sm.save(c1)

        c2 = self.make_combo(LIST_SHRUNK, restore_by="text")  # presetA gone
        c2.setCurrentIndex(1)  # presetB currently
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")  # unchanged, not "None"

    def test_apply_none_does_not_select_the_None_item(self):
        # ``None`` is "no stored selection" -- it must NOT be coerced to
        # findText("None") and pick an item literally named "None".
        c = self.make_combo(LIST_ORIG, restore_by="text")
        c.setCurrentIndex(1)  # presetA
        self.sm.apply(c, None)
        self.assertEqual(c.currentText(), "presetA")  # unchanged, not "None"

    def test_transient_empty_does_not_overwrite_stored_value(self):
        # A repopulate that briefly empties the combo must not wipe the saved
        # preset (the identity-mode analog of the index -1 no-selection guard).
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(2)
        self.sm.save(c1)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetB")

        empty = self.make_combo(
            {}, restore_by="text"
        )  # no items -> currentText() == ""
        self.sm.save(empty)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetB")

    def test_numeric_looking_name_stays_a_string(self):
        items = {"None": None, "123": "/123.fbxexportpreset"}
        c1 = self.make_combo(items, restore_by="text")
        c1.setCurrentIndex(1)
        self.sm.save(c1)

        c2 = self.make_combo(items, restore_by="text")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "123")


class TestTextWidgetStringRoundTrip(_ComboPersistBase):
    """A text widget's JSON-parseable string must survive save -> load.

    ``load`` JSON-decodes stored strings (that is how bools / numbers come
    back from backends that stringify them), so a line edit holding
    ``"1.10"`` restored as ``"1.1"`` and ``"123"`` as ``"123"``-the-int the
    next session. The store side must quote such ambiguous strings so the
    decode restores them verbatim.
    """

    def make_lineedit(self, name="le000"):
        le = self.track_widget(QtWidgets.QLineEdit())
        le.setObjectName(name)
        le.restore_state = True
        le.derived_type = QtWidgets.QLineEdit
        le.default_signals = lambda: "textChanged"
        return le

    def test_numeric_looking_text_round_trips(self):
        for text in ("1.10", "123", "true", "None"):
            le1 = self.make_lineedit()
            le1.setText(text)
            self.sm.save(le1)

            le2 = self.make_lineedit()
            self.sm.load(le2)
            self.assertEqual(
                le2.text(),
                text,
                f"line-edit text {text!r} was mangled across save/load",
            )

    def test_plain_text_stored_unquoted(self):
        # Non-ambiguous strings keep their raw on-disk form (readability +
        # legacy-reader compatibility).
        le = self.make_lineedit()
        le.setText("C:/proj/sourceimages")
        self.sm.save(le)
        self.assertEqual(self.store.value("le000/textChanged"), "C:/proj/sourceimages")


class TestSettingsManagerBackedStore(QtBaseTestCase):
    """StateManager against a ``SettingsManager`` store — the MainWindow mode.

    ``clear()`` / ``clear_custom()`` call ``store.remove(key)``; because
    ``SettingsManager.__getattr__`` manufactures a ``SettingItem`` proxy for
    any unknown attribute, the missing ``remove`` surfaced as a ``TypeError``
    at clear time instead of an ``AttributeError`` at review time.
    """

    ORG = "test_uitk_state_clear"
    APP = "test_app"

    def setUp(self):
        super().setUp()
        from uitk.managers.settings_manager import SettingsManager

        self.settings = SettingsManager(org=self.ORG, app=self.APP)
        self.settings.settings.clear()
        self.settings.settings.sync()
        self.sm = StateManager(self.settings)

    def tearDown(self):
        self.settings.settings.clear()
        self.settings.settings.sync()
        super().tearDown()

    def make_lineedit(self, name="le000"):
        le = self.track_widget(QtWidgets.QLineEdit())
        le.setObjectName(name)
        le.restore_state = True
        le.derived_type = QtWidgets.QLineEdit
        le.default_signals = lambda: "textChanged"
        return le

    def test_clear_removes_stored_state(self):
        le = self.make_lineedit()
        le.setText("hello")
        self.sm.save(le)
        self.assertEqual(self.settings.value("le000/textChanged"), "hello")

        self.sm.clear(le)  # raised TypeError before SettingsManager.remove()
        self.assertIsNone(self.settings.value("le000/textChanged"))

    def test_custom_keys_round_trip_and_clear(self):
        self.sm.save_custom("splitter", [100, 250])
        self.assertEqual(self.sm.load_custom("splitter"), [100, 250])

        # Ambiguous string: must come back as the same string, not a float
        # (the double-decode through SettingsManager mangled it before).
        self.sm.save_custom("version", "1.10")
        self.assertEqual(self.sm.load_custom("version"), "1.10")

        self.sm.clear_custom("splitter")
        self.assertIsNone(self.sm.load_custom("splitter"))

        # The caller's default must come back verbatim, not JSON-decoded.
        self.assertEqual(self.sm.load_custom("missing", "1.10"), "1.10")

    def test_text_state_round_trips_via_settings_manager(self):
        le1 = self.make_lineedit()
        le1.setText("1.10")
        self.sm.save(le1)

        le2 = self.make_lineedit()
        self.sm.load(le2)
        self.assertEqual(le2.text(), "1.10")


class TestDataMode(_ComboPersistBase):
    """``restore_by='data'`` persists the selection by item data."""

    def test_survives_reorder_by_data(self):
        c1 = self.make_combo(LIST_ORIG, restore_by="data")
        c1.setCurrentIndex(2)
        self.sm.save(c1)
        self.assertEqual(
            self.store.value("cmb000/currentIndexChanged"), "/b.fbxexportpreset"
        )

        c2 = self.make_combo(LIST_REORDERED, restore_by="data")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")


class TestApplyReportsAValueThatDoesNotFit(_ComboPersistBase):
    """``apply`` answers False when it left the widget as it was because the
    value does not fit -- what ``PresetManager.load`` counts as a setting a
    preset can no longer give the panel -- and True when it applied the value,
    or had nothing to apply."""

    def make_spin(self):
        s = self.track_widget(QtWidgets.QSpinBox())
        s.setObjectName("spn000")
        s.restore_state = True
        s.derived_type = QtWidgets.QSpinBox
        s.default_signals = lambda: "valueChanged"
        s.setValue(5)
        return s

    def test_text_a_number_field_cannot_read(self):
        s = self.make_spin()
        self.assertFalse(self.sm.apply(s, "lots"))
        self.assertEqual(s.value(), 5)
        self.assertTrue(self.sm.apply(s, 7))
        self.assertEqual(s.value(), 7)

    def test_an_index_past_the_items(self):
        c = self.make_combo(LIST_ORIG)
        c.setCurrentIndex(1)
        self.assertFalse(self.sm.apply(c, 7))
        self.assertEqual(c.currentIndex(), 1)
        self.assertTrue(self.sm.apply(c, 2))
        self.assertEqual(c.currentIndex(), 2)

    def test_a_text_no_item_carries(self):
        c = self.make_combo(LIST_ORIG, restore_by="text")
        c.setCurrentIndex(1)
        self.assertFalse(self.sm.apply(c, "gone"))
        self.assertEqual(c.currentIndex(), 1)
        self.assertTrue(self.sm.apply(c, "presetB"))
        self.assertEqual(c.currentText(), "presetB")

    def test_nothing_to_apply_is_not_a_misfit(self):
        c = self.make_combo(LIST_ORIG)
        c.setCurrentIndex(1)
        self.assertTrue(self.sm.apply(c, -1))  # "no selection" is never applied
        self.assertEqual(c.currentIndex(), 1)
        self.assertTrue(self.sm.apply(self.make_combo(LIST_ORIG, "text"), None))
        le = self.track_widget(QtWidgets.QLineEdit("kept"))
        le.setObjectName("le000")
        le.restore_state = True
        le.derived_type = QtWidgets.QLineEdit
        le.default_signals = lambda: "textChanged"
        self.assertTrue(self.sm.apply(le, None))
        self.assertEqual(le.text(), "kept")


class TestDefaultSurvivesWrapperSwap(QtBaseTestCase):
    """A captured default must survive a Python-wrapper swap.

    An option-box wrap (``add_reset_buttons``) or a deferred-widget revive
    re-resolves the same C++ widget to a NEW Python wrapper. ``_defaults`` is
    keyed by wrapper, so the re-registered wrapper is absent from it — and by
    then the widget's state has been RESTORED. Without the C++-dynamic-property
    mirror, ``capture_default`` on the new wrapper would store the *restored*
    (persisted) value as the default, so a per-field reset would restore the
    session value instead of the true default (the Translate-X → 0.55 bug).
    """

    def setUp(self):
        super().setUp()
        self._dir = tempfile.TemporaryDirectory()
        ini = os.path.join(self._dir.name, "state.ini")
        self.store = QtCore.QSettings(ini, QtCore.QSettings.IniFormat)
        self.sm = StateManager(self.store)

    def tearDown(self):
        self._dir.cleanup()
        super().tearDown()

    def _spinbox(self, value):
        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        sb.setObjectName("s000")
        sb.setRange(-1e9, 1e9)
        sb.setDecimals(5)
        sb.restore_state = True
        sb.derived_type = QtWidgets.QDoubleSpinBox
        sb.default_signals = lambda: "valueChanged"
        sb.setValue(value)
        return sb

    def test_recapture_after_restore_keeps_ui_default(self):
        # 1) First (pre-restore) capture records the .ui default 0.0.
        sb = self._spinbox(0.0)
        self.sm.capture_default(sb)
        self.assertEqual(self.sm._defaults.get(sb), 0.0)

        # 2) State restore applies the persisted session value.
        sb.setValue(0.55)

        # 3) Simulate the wrapper swap: the re-resolved wrapper is absent from
        #    the wrapper-keyed _defaults (WeakKeyDictionary) even though the same
        #    C++ object — and its dynamic property — persist.
        self.sm._defaults.pop(sb, None)
        self.assertNotIn(sb, self.sm._defaults)

        # 4) Re-capture on the "new wrapper": must re-adopt the mirrored .ui
        #    default (0.0), NOT the current restored value (0.55).
        self.sm.capture_default(sb)
        self.assertEqual(
            self.sm._defaults.get(sb),
            0.0,
            "re-capture after restore must yield the .ui default, not the "
            "restored session value",
        )

        # 5) And reset restores the true default.
        self.sm.reset(sb)
        self.assertEqual(sb.value(), 0.0)

    def test_first_capture_still_uses_live_value(self):
        # A genuinely fresh widget (no mirrored property) captures its live value.
        sb = self._spinbox(3.25)
        self.sm.capture_default(sb)
        self.assertEqual(self.sm._defaults.get(sb), 3.25)

    def test_set_default_survives_wrapper_swap(self):
        sb = self._spinbox(0.0)
        self.sm.set_default(sb, 2.0)  # explicit default overrides the .ui value
        sb.setValue(9.0)  # user/restore change
        self.sm._defaults.pop(sb, None)  # wrapper swap
        self.sm.capture_default(sb)  # re-register
        self.assertEqual(
            self.sm._defaults.get(sb), 2.0, "explicit default must survive the swap"
        )


class TestLegacyIndexMigration(_ComboPersistBase):
    """A combo switched to ``text`` still honors an index saved under the old mode.

    Switching a registry-derived combo from index to text persistence is the
    right fix -- an index saved against one population selects the WRONG item
    once the upstream list grows -- but every value already on disk is an
    integer. Without a migration those users silently lose their saved choice
    the first time they open the panel, because ``findText("2")`` misses and
    the combo keeps its default.

    So a stored value that is not present as text, IS integral, and lands in
    range is read once as a legacy index, and the load that reads it stores the
    item's text in its place, so each stored value is migrated exactly once.
    """

    def test_an_int_saved_under_index_mode_still_selects_its_item(self):
        c1 = self.make_combo(LIST_ORIG)  # default: index mode
        c1.setCurrentIndex(2)  # presetB
        self.sm.save(c1)

        c2 = self.make_combo(LIST_ORIG, restore_by="text")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")

    def test_a_combo_whose_list_changed_with_its_mode_reads_its_old_index_by_its_old_list(self):
        """A combo that went to text mode in the same change its list did
        declares the list it saved its index against (``legacy_items``, None
        for an item with no successor): the old index names its old item, never
        the new list's item at that row."""
        old = {"bake_lighting": None, "import": None, "reimport": None, "render": None}
        c1 = self.make_combo(old)  # index mode
        new = {"bake_lighting": None, "bake_mesh_maps": None, "new_project": None, "update_mesh": None}
        for index, expected in ((1, "new_project"), (2, "update_mesh"), (0, "bake_lighting")):
            with self.subTest(index=index):
                c1.setCurrentIndex(index)
                self.sm.save(c1)
                c2 = self.make_combo(new, restore_by="text")
                c2.legacy_items = ("bake_lighting", "new_project", "update_mesh", None)
                c2.setCurrentIndex(3)
                self.sm.load(c2)
                self.assertEqual(c2.currentText(), expected)
        c1.setCurrentIndex(3)  # render: no successor, so nothing is restored
        self.sm.save(c1)
        c2 = self.make_combo(new, restore_by="text")
        c2.legacy_items = ("bake_lighting", "new_project", "update_mesh", None)
        c2.setCurrentIndex(3)
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "update_mesh", "kept its own selection")

    def test_an_out_of_range_legacy_index_is_ignored(self):
        """A shrunk list must not resolve to a neighbor by accident."""
        c1 = self.make_combo(LIST_ORIG)
        c1.setCurrentIndex(2)
        self.sm.save(c1)

        c2 = self.make_combo({"None": None}, restore_by="text")
        c2.setCurrentIndex(0)
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "None")

    def test_text_still_wins_over_the_legacy_reading(self):
        """A combo whose items ARE numbers must match by text, not by index.

        ``findText`` is tried first, so an item literally named "2" is selected
        as itself rather than being read as index 2.
        """
        numeric = {"1": None, "2": None, "3": None}
        c1 = self.make_combo(numeric, restore_by="text")
        c1.setCurrentIndex(1)  # the item named "2"
        self.sm.save(c1)

        c2 = self.make_combo({"9": None, "8": None, "2": None}, restore_by="text")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "2", "matched by index instead of text")

    def test_the_load_that_reads_a_legacy_index_stores_the_item_it_named(self):
        """Read once means written once. Left on disk, the integer was read
        again every session until the user happened to change the combo --
        against whatever the list had become by then, the very drift the
        identity modes exist to end."""
        c1 = self.make_combo(LIST_ORIG)  # default: index mode
        c1.setCurrentIndex(2)  # presetB
        self.sm.save(c1)

        c2 = self.make_combo(LIST_ORIG, restore_by="text")
        self.sm.load(c2)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetB")

        # The list changes before anyone touches the combo: still presetB.
        c3 = self.make_combo(LIST_REORDERED, restore_by="text")
        self.sm.load(c3)
        self.assertEqual(c3.currentText(), "presetB")

    def test_the_rewrite_lands_inside_a_window_restore_batch_too(self):
        """A window restores its widgets under ``suppress_save`` (the
        switchboard's ``_process_deferred_widgets``). The rewrite re-spells the
        value already stored -- the same selection, never a new one -- so it
        has to land there too, or in a real panel it never lands at all
        (measured: blendertk's Lightmap Baker kept its ``3``)."""
        c1 = self.make_combo(LIST_ORIG)
        c1.setCurrentIndex(2)  # presetB
        self.sm.save(c1)

        c2 = self.make_combo(LIST_ORIG, restore_by="text")
        with self.sm.suppress_save():
            self.sm.load(c2)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetB")

    def test_a_restore_that_does_not_land_on_the_legacy_row_stores_nothing(self):
        """The rewrite records what the index NAMED, once the combo shows it.
        A slot that moves the selection on the restore signal (or an apply
        that failed) must not have ITS row stored as the user's choice."""
        c1 = self.make_combo(LIST_ORIG)
        c1.setCurrentIndex(2)  # presetB
        self.sm.save(c1)

        c2 = self.make_combo(LIST_ORIG, restore_by="text")
        c2.currentIndexChanged.connect(lambda _index: c2.setCurrentIndex(0))
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "None")
        self.assertEqual(str(self.store.value("cmb000/currentIndexChanged")), "2")

    def test_applying_a_legacy_index_under_suppress_save_stores_nothing(self):
        """``apply`` also loads PRESETS, under ``suppress_save``: only ``load``,
        restoring the session's own key, may rewrite it."""
        c1 = self.make_combo(LIST_ORIG)
        c1.setCurrentIndex(1)  # presetA
        self.sm.save(c1)

        c2 = self.make_combo(LIST_ORIG, restore_by="text")
        with self.sm.suppress_save():
            self.sm.apply(c2, 2)
        self.assertEqual(c2.currentText(), "presetB")
        self.assertEqual(str(self.store.value("cmb000/currentIndexChanged")), "1")

    def test_a_legacy_row_whose_text_names_an_earlier_row_stores_nothing(self):
        """The rewrite may only store an identity that restores the SAME row.
        Two rows sharing a text cannot be told apart by it: stored, the next
        load lands on the first of them, not the row the index named -- the
        user's choice silently changed. Such a combo keeps its index."""
        c1 = self.make_combo(["A", "B", "A"])
        c1.setCurrentIndex(2)  # the SECOND "A"
        self.sm.save(c1)

        c2 = self.make_combo(["A", "B", "A"], restore_by="text")
        self.sm.load(c2)
        self.assertEqual(c2.currentIndex(), 2)
        self.assertEqual(str(self.store.value("cmb000/currentIndexChanged")), "2")

        c3 = self.make_combo(["A", "B", "A"], restore_by="text")
        self.sm.load(c3)
        self.assertEqual(c3.currentIndex(), 2, "the next load moved the choice")

    def test_a_legacy_row_whose_data_names_an_earlier_row_stores_nothing(self):
        """The same for ``restore_by = "data"``: two rows carrying one value."""
        items = {"None": None, "a": "/same", "b": "/same"}
        c1 = self.make_combo(items)
        c1.setCurrentIndex(2)  # "b"
        self.sm.save(c1)

        c2 = self.make_combo(items, restore_by="data")
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "b")
        self.assertEqual(str(self.store.value("cmb000/currentIndexChanged")), "2")

    def test_a_legacy_row_without_data_stores_nothing(self):
        """``restore_by = "data"`` on a row whose data is ``None``: there is no
        identity to store (``None`` reads back as "nothing saved")."""
        c1 = self.make_combo(LIST_ORIG)  # row 0 "None" carries no data
        c1.setCurrentIndex(0)
        self.sm.save(c1)

        c2 = self.make_combo(LIST_ORIG, restore_by="data")
        c2.setCurrentIndex(1)
        self.sm.load(c2)
        self.assertEqual(c2.currentIndex(), 0)
        self.assertEqual(str(self.store.value("cmb000/currentIndexChanged")), "0")

    def test_a_non_integral_missing_value_is_still_a_no_op(self):
        """The pre-existing contract: a deleted preset keeps the current item."""
        c1 = self.make_combo(LIST_ORIG, restore_by="text")
        c1.setCurrentIndex(1)  # presetA
        self.sm.save(c1)

        c2 = self.make_combo(LIST_SHRUNK, restore_by="text")
        c2.setCurrentIndex(1)  # presetB
        self.sm.load(c2)
        self.assertEqual(c2.currentText(), "presetB")


class TestRenamedItems(_ComboPersistBase):
    """A combo that retired an entry names its successor (``renamed_items``,
    ``{old: new}``): a selection stored under the old name restores as the
    new one, at session start and from a saved preset alike."""

    OLD = {"None": None, "alpha": "a.preset", "beta": "b.preset"}
    NEW = {"game_asset": "g.preset", "alpha": "a.preset", "beta": "b.preset"}

    def _saved(self, text):
        saved = self.make_combo(self.OLD, restore_by="text")
        saved.setCurrentText(text)
        self.sm.save(saved)

    def test_a_retired_text_restores_as_its_successor(self):
        self._saved("None")
        combo = self.make_combo(self.NEW, restore_by="text")
        combo.renamed_items = {"None": "game_asset"}
        combo.setCurrentIndex(2)  # so a no-op restore would show
        self.sm.load(combo)
        self.assertEqual(combo.currentText(), "game_asset")

    def test_an_applied_retired_text_selects_its_successor(self):
        """A saved preset's value goes through ``apply``."""
        combo = self.make_combo(self.NEW, restore_by="text")
        combo.renamed_items = {"None": "game_asset"}
        combo.setCurrentIndex(1)
        self.assertTrue(self.sm.apply(combo, "None"))
        self.assertEqual(combo.currentText(), "game_asset")

    def test_an_entry_still_listed_wins_over_its_rename(self):
        self._saved("alpha")
        combo = self.make_combo(self.NEW, restore_by="text")
        combo.renamed_items = {"alpha": "game_asset"}
        combo.setCurrentIndex(2)
        self.sm.load(combo)
        self.assertEqual(combo.currentText(), "alpha")

    def test_a_missing_text_with_no_successor_keeps_the_selection(self):
        self._saved("None")
        combo = self.make_combo(self.NEW, restore_by="text")
        combo.setCurrentIndex(2)
        self.sm.load(combo)
        self.assertEqual(combo.currentText(), "beta")

    def test_a_retired_data_restores_as_its_successor(self):
        saved = self.make_combo(self.OLD, restore_by="data")
        saved.setCurrentText("alpha")
        self.sm.save(saved)
        combo = self.make_combo(self.NEW, restore_by="data")
        combo.renamed_items = {"a.preset": "b.preset"}
        combo.removeItem(1)  # alpha is gone; its data names beta's now
        self.sm.load(combo)
        self.assertEqual(combo.currentText(), "beta")


class TestRestoreByIsSettableDeclaratively(_ComboPersistBase):
    """``set_attributes(widget, restore_by="text")`` must reach the widget.

    Downstream panels declare persistence in a spec dict rather than in code
    (mayatk's scene-exporter rows do), so the attribute travels through
    ``set_attributes``' custom-attribute fallback. If that fallback ever stops
    applying unknown keys, every such declaration becomes a silent no-op and
    the combos quietly revert to index persistence -- which is the defect they
    opted out of.
    """

    def test_set_attributes_applies_it_and_the_mode_takes_effect(self):
        c = self.make_combo(LIST_ORIG)
        self.assertEqual(StateManager._restore_mode(c), "index")

        c.set_attributes(restore_by="text")
        self.assertEqual(c.restore_by, "text")
        self.assertEqual(StateManager._restore_mode(c), "text")

        c.setCurrentIndex(2)
        self.sm.save(c)
        self.assertEqual(self.store.value("cmb000/currentIndexChanged"), "presetB")


class TestSavedDefaults(QtBaseTestCase):
    """Saved defaults layer over the factory ones: save, reset, forget."""

    def setUp(self):
        super().setUp()
        self._dir = tempfile.TemporaryDirectory()
        self.ini = os.path.join(self._dir.name, "state.ini")
        self.store = QtCore.QSettings(self.ini, QtCore.QSettings.IniFormat)
        self.sm = StateManager(self.store)

    def tearDown(self):
        self._dir.cleanup()
        super().tearDown()

    def spin(self, name="s000", sm=None):
        """A state-managed spin box: factory default 0.0, current value 5.0."""
        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        sb.setObjectName(name)
        sb.restore_state = True
        sb.derived_type = QtWidgets.QDoubleSpinBox
        sb.default_signals = lambda: "valueChanged"
        (sm or self.sm).capture_default(sb)
        sb.setValue(5.0)
        return sb

    def test_a_saved_default_wins_over_the_factory_default(self):
        sb = self.spin()
        self.assertEqual(self.sm.save_defaults([sb]), 1)
        sb.setValue(9.0)
        self.sm.reset(sb)
        self.assertEqual(sb.value(), 5.0)
        sb.setValue(9.0)
        self.sm.reset_all()
        self.assertEqual(sb.value(), 5.0)

    def test_the_number_the_field_shows_is_what_is_saved(self):
        """Typed and not entered: a field that reports whole numbers still holds 5."""
        sb = self.spin()
        sb.setKeyboardTracking(False)
        sb.lineEdit().setText("7")
        self.sm.save_defaults([sb])
        sb.setValue(9.0)
        self.sm.reset(sb)
        self.assertEqual(sb.value(), 7.0)

    def test_saved_defaults_persist_across_sessions(self):
        self.sm.save_defaults([self.spin()])
        next_session = StateManager(
            QtCore.QSettings(self.ini, QtCore.QSettings.IniFormat)
        )
        sb = self.spin(sm=next_session)
        next_session.reset(sb)
        self.assertEqual(sb.value(), 5.0)

    def test_factory_reset_forgets_the_saved_default(self):
        sb = self.spin()
        self.sm.save_defaults([sb])
        sb.setValue(9.0)
        self.sm.reset_all(factory=True)
        self.assertEqual(sb.value(), 0.0)
        self.assertFalse(self.sm.has_saved_defaults())
        sb.setValue(9.0)
        self.sm.reset(sb)
        self.assertEqual(sb.value(), 0.0, "later resets use the factory default")

    def test_scope_limits_what_is_saved_and_forgotten(self):
        a, b = self.spin("s000"), self.spin("s001")
        self.sm.save_defaults([a, b])
        self.assertEqual(self.sm.clear_saved_defaults([a]), 1)
        self.assertFalse(self.sm.has_saved_defaults([a]))
        self.assertTrue(self.sm.has_saved_defaults([b]))

    def test_excluded_widget_is_neither_saved_nor_forgotten(self):
        sb = self.spin()
        sb.exclude_from_reset = True
        self.assertEqual(self.sm.save_defaults(), 0)
        self.assertFalse(self.sm.has_saved_defaults())

    def test_suppress_save_blocks_saving_defaults(self):
        sb = self.spin()
        with self.sm.suppress_save():
            self.assertEqual(self.sm.save_defaults([sb]), 0)
        self.assertFalse(self.sm.has_saved_defaults([sb]))

    def test_saving_a_default_leaves_the_session_value_key_alone(self):
        sb = self.spin()
        self.sm.save_defaults([sb])
        self.assertIsNone(self.store.value("s000/valueChanged"))
        self.assertIsNotNone(self.store.value("defaults/s000/valueChanged"))

    def test_is_at_default_reads_the_value_a_reset_applies(self):
        sb = self.spin()
        self.assertFalse(self.sm.is_at_default(sb))
        self.sm.reset(sb)
        self.assertTrue(self.sm.is_at_default(sb))
        sb.setValue(5.0)
        self.sm.save_defaults([sb])
        self.assertTrue(self.sm.is_at_default(sb), "a saved default is the default")
        sb.setValue(0.0)
        self.assertFalse(self.sm.is_at_default(sb), "the factory one no longer is")

    def test_a_widget_with_no_default_is_never_at_it(self):
        plain = self.track_widget(QtWidgets.QDoubleSpinBox())
        self.assertFalse(self.sm.is_at_default(plain))

    def test_an_explicit_default_on_a_plain_widget_resets(self):
        """``set_default`` asks nothing of the widget, so neither may a reset."""
        plain = self.track_widget(QtWidgets.QLineEdit("typed"))
        self.sm.set_default(plain, "shipped")
        self.assertFalse(self.sm.is_at_default(plain))
        self.sm.reset(plain)
        self.assertEqual(plain.text(), "shipped")
        self.assertTrue(self.sm.is_at_default(plain))


class TestSavedDefaultsCoverAFieldsOptions(QtBaseTestCase):
    """A field is its value AND its switches.

    ``reset_all`` already restores a field's option state; these pin the other
    half of the grammar -- save-as-default and factory-reset reaching the same
    options -- so a panel-wide gesture can't answer "saved" for a control it
    silently skipped.
    """

    KEY = "test_state_manager_option_default"

    def setUp(self):
        super().setUp()
        from uitk.widgets.optionBox.option_box_manager import OptionBoxManager

        # `widget.option_box` is patched on by the Switchboard, which no test
        # here builds.
        OptionBoxManager.patch_common_widgets()
        self._dir = tempfile.TemporaryDirectory()
        self.ini = os.path.join(self._dir.name, "state.ini")
        self.sm = StateManager(QtCore.QSettings(self.ini, QtCore.QSettings.IniFormat))
        self.toggle = None

    def tearDown(self):
        # The toggle persists through its OWN SettingsManager, not the .ini.
        if self.toggle is not None and self.toggle._settings is not None:
            self.toggle._settings.clear()
            self.toggle._settings.sync()
        self._dir.cleanup()
        super().tearDown()

    def field(self):
        """A state-managed spin box wearing a toggle that starts on."""
        from uitk.widgets.optionBox.options.toggle import ToggleOption

        sb = self.track_widget(QtWidgets.QDoubleSpinBox())
        sb.setObjectName("s000")
        sb.restore_state = True
        sb.derived_type = QtWidgets.QDoubleSpinBox
        sb.default_signals = lambda: "valueChanged"
        self.sm.capture_default(sb)
        self.toggle = ToggleOption(
            wrapped_widget=sb, initial=True, settings_key=self.KEY
        )
        sb.option_box.add_option(self.toggle)
        return sb

    def test_a_saved_default_is_what_a_reset_returns_the_switch_to(self):
        sb = self.field()
        self.toggle.set_on(False)
        self.assertEqual(self.sm.save_defaults([sb]), 2, "the value and the switch")

        self.toggle.set_on(True)
        self.sm.reset_all()
        self.assertFalse(self.toggle.is_on, "the reset must land on the SAVED default")

    def test_without_a_save_a_reset_returns_to_the_shipped_state(self):
        sb = self.field()
        self.toggle.set_on(False)
        self.sm.reset_all(widgets=[sb])
        self.assertTrue(self.toggle.is_on)

    def test_a_factory_reset_forgets_the_switchs_saved_default(self):
        sb = self.field()
        self.toggle.set_on(False)
        self.sm.save_defaults([sb])
        self.sm.reset_all(widgets=[sb], factory=True)
        self.assertTrue(self.toggle.is_on, "factory reset lands on initial=True")

        self.toggle.set_on(False)
        self.sm.reset_all(widgets=[sb])
        self.assertTrue(self.toggle.is_on, "and the save is gone for later resets")

    def test_suppress_save_blocks_the_switch_too(self):
        sb = self.field()
        self.toggle.set_on(False)
        with self.sm.suppress_save():
            self.assertEqual(self.sm.save_defaults([sb]), 0)
        self.toggle.set_on(True)
        self.sm.reset_all(widgets=[sb])
        self.assertTrue(self.toggle.is_on)


if __name__ == "__main__":
    unittest.main()
