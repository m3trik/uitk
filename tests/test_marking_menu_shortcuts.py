# !/usr/bin/python
# coding=utf-8
"""MarkingMenu ↔ unified shortcut-editor register.

Covers the "hotkey register" integration: the marking menu surfaces its
activation key (visible, editable, protected) and its five chord rows (visible;
each picks the menu its chord opens) in the Switchboard command registry, and
centralizes the cross-cutting activation-key rewrite in
:meth:`MarkingMenu.set_activation_key`.

Uses a lightweight ``MarkingMenu`` subclass that keeps the real binding /
register method bodies (and the real host-namespaced persistence via a real
Switchboard) but skips the QWidget / overlay / GlobalShortcut boot — so the
logic is exercised offscreen without a DCC host.

Run standalone: python -m tests.test_marking_menu_shortcuts
"""
import logging

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtWidgets, QtCore

from uitk.switchboard import Switchboard
from uitk.examples.example import ExampleSlots
from uitk.widgets.marking_menu._marking_menu import MarkingMenu


BINDINGS = {
    "Key_F12": "hud#startmenu",
    "Key_F12|LeftButton": "cameras#startmenu",
    "Key_F12|MiddleButton": "editors#startmenu",
    "Key_F12|RightButton": "main#startmenu",
    "Key_F12|LeftButton|RightButton": "maya#startmenu",
}


class _LiteMarkingMenu(MarkingMenu):
    """Real binding/register logic, no QWidget/overlay boot.

    With ``parent=None`` the activation ``GlobalShortcut`` install is skipped
    (binding/register logic only). Pass a real parent widget to exercise the
    activation-shortcut install + re-install (see TestActivationShortcut).
    """

    def __init__(
        self, sb, bindings, parent=None, protect="refuse", keep_reachable=()
    ):
        self.logger = logging.getLogger("lite_marking_menu")
        self.sb = sb
        self._bindings = {}
        self._activation_key = None
        self._activation_key_str = None
        self._initial_bindings = bindings
        self._default_bindings = bindings
        self._protect = protect
        self._keep_reachable = self._reachable_menus(keep_reachable)
        self._activation_parent = parent  # real GlobalShortcut host when provided
        self._shortcut_instance = None
        self.key_show = None
        # Seed the (host-namespaced) store the way MarkingMenu.__init__ does --
        # the user's chosen key applied to the shipped table -- then build:
        # parses the activation key and registers the editor bindings.
        self._seed_bindings()
        self._bindings_store.changed.connect(self._build_bindings)
        self._build_bindings()
        if parent is not None:
            self._install_activation_shortcut()


class _MarkingMenuRegisterFixture(QtBaseTestCase):
    def setUp(self):
        super().setUp()
        from uitk import examples

        self.sb = Switchboard(ui_source=examples, slot_source=ExampleSlots)
        self.sb._command_settings().clear()
        # Every test starts from "the user never chose a key" and the shipped
        # chord table: the stores persist in the sandboxed QSettings.
        self.sb.configurable.clear(
            MarkingMenu._user_key_store_key(self.sb.context_tags)
        )
        self.sb.configurable.clear(MarkingMenu._binding_store_key(self.sb.context_tags))
        self.mm = _LiteMarkingMenu(self.sb, BINDINGS)

    def _reg(self):
        return {e["method"]: e for e in self.sb.get_command_registry()}


class TestRegisterEntries(_MarkingMenuRegisterFixture):
    def test_activation_entry_visible_editable_with_live_value(self):
        entry = self._reg()["marking_menu_show"]
        self.assertFalse(entry["hidden"])
        self.assertTrue(entry["editable"])
        self.assertEqual(entry["current"], "F12")  # from value_getter

    def test_activation_entry_is_protected(self):
        # The key that opens every menu is never cleared, never shared.
        self.assertEqual(self._reg()["marking_menu_show"]["protect"], "refuse")

    def test_chord_rows_are_visible_choices_of_the_start_menus(self):
        reg = self._reg()
        for gesture in ("default", "left", "middle", "right", "left_right"):
            entry = reg[f"marking_menu_route_{gesture}"]
            self.assertFalse(entry["hidden"], gesture)
            self.assertTrue(entry["editable"], gesture)
            self.assertIn(
                ("cameras#startmenu", "Cameras Menu"), entry["choices"], gesture
            )

    def test_chord_row_value_is_its_menu_and_trigger_its_chord(self):
        # The row's value (what the editor picks and resets) is the menu; the
        # chord is the fixed trigger shown in the Shortcut column.
        left = self._reg()["marking_menu_route_left"]
        self.assertEqual(left["current"], "cameras#startmenu")
        self.assertEqual(left["default"], "cameras#startmenu")
        self.assertEqual(left["trigger"], "F12 + Left")
        self.assertEqual(left["name"], "Cameras Menu")
        both = self._reg()["marking_menu_route_left_right"]
        self.assertEqual(both["trigger"], "F12 + Left + Right")

    def test_key_alone_has_a_chord_row(self):
        # The key alone opens a menu too: its row is the fifth chord.
        entry = self._reg()["marking_menu_route_default"]
        self.assertEqual(entry["current"], "hud#startmenu")
        self.assertEqual(entry["trigger"], "F12")

    def test_picking_a_menu_rebinds_the_chord(self):
        self.sb.set_command_shortcut("marking_menu_route_left", "main#startmenu")
        self.assertEqual(self.mm.get_route_target(("LeftButton",)), "main#startmenu")
        entry = self._reg()["marking_menu_route_left"]
        self.assertEqual(entry["current"], "main#startmenu")
        self.assertEqual(entry["default"], "cameras#startmenu")  # still the shipped one


class TestActivationKey(_MarkingMenuRegisterFixture):
    def test_set_activation_key_rewrites_all_chords_preserving_targets(self):
        self.mm.set_activation_key("F11")
        keys = set(self.mm.bindings)
        self.assertTrue(all("Key_F11" in k for k in keys))
        self.assertFalse(any("Key_F12" in k for k in keys))
        self.assertEqual(self.mm._activation_key_str, "Key_F11")
        # Targets are untouched.
        self.assertEqual(self.mm.bindings["Key_F11|LeftButton"], "cameras#startmenu")
        self.assertEqual(self._reg()["marking_menu_show"]["current"], "F11")

    def test_set_activation_key_noop_on_invalid(self):
        before = dict(self.mm.bindings)
        self.mm.set_activation_key("NotARealKey")
        self.assertEqual(self.mm.bindings, before)
        self.assertEqual(self.mm._activation_key_str, "Key_F12")

    def test_set_activation_key_accepts_prefixed_and_bare(self):
        self.mm.set_activation_key("Key_F11")  # prefixed form also accepted
        self.assertEqual(self.mm._activation_key_str, "Key_F11")

    def test_editing_activation_entry_calls_set_activation_key(self):
        # The editor edits marking_menu_show via set_command_shortcut → on_rebind.
        self.sb.set_command_shortcut("marking_menu_show", "F11", "application")
        self.assertEqual(self.mm._activation_key_str, "Key_F11")
        self.assertIn("Key_F11|RightButton", self.mm.bindings)


class TestUserKeyProvenance(_MarkingMenuRegisterFixture):
    """Only a real rebind records a USER-chosen key; construction seeding never does.

    ``stored_activation_key`` is what a host reads at launch to decide whether the user's
    choice outranks its shipped ``key_show`` default — so seeding must not masquerade as
    a choice (that would freeze the shipped default forever), and every rebind route must
    record one (or the choice dies at the next restart).
    """

    def setUp(self):
        super().setUp()
        # The sidecar persists in the (sandboxed) QSettings across tests — clear it so
        # each test starts from "the user never chose".
        self.sb.configurable.clear(
            MarkingMenu._user_key_store_key(self.sb.context_tags)
        )

    def _stored(self):
        return MarkingMenu.stored_activation_key(self.sb.context_tags)

    def test_construction_seeding_records_no_user_key(self):
        # The fixture seeded the chord store (mirroring MarkingMenu.__init__) — that
        # alone must not read as a choice.
        self.assertIsNone(self._stored())

    def test_set_activation_key_records_the_user_choice(self):
        self.mm.set_activation_key("F11")
        self.assertEqual(self._stored(), "Key_F11")

    def test_editor_route_records_the_user_choice(self):
        # The shortcut editor's route: set_command_shortcut → on_rebind → set_activation_key.
        self.sb.set_command_shortcut("marking_menu_show", "F11", "application")
        self.assertEqual(self._stored(), "Key_F11")

    def test_invalid_rebind_records_nothing(self):
        self.mm.set_activation_key("NotARealKey")
        self.assertIsNone(self._stored())


class TestActivationShortcut(_MarkingMenuRegisterFixture):
    """The activation GlobalShortcut installs and *re-installs* on the new key.

    Regression: set_activation_key must move the live shortcut, not just the
    persisted bindings — a stale ``key_show`` left the shortcut on F12 after the
    user picked F11 (caught only with a real parent, so the install actually
    runs; the no-parent fixtures skip it)."""

    def _mm_with_host(self):
        parent = QtWidgets.QWidget()
        self.track_widget(parent)
        return _LiteMarkingMenu(self.sb, BINDINGS, parent=parent)

    def test_installs_on_activation_key(self):
        mm = self._mm_with_host()
        self.assertIsNotNone(mm._shortcut_instance)
        self.assertEqual(int(mm.key_show), int(QtCore.Qt.Key_F12))

    def test_reinstalls_on_new_key(self):
        mm = self._mm_with_host()
        first = mm._shortcut_instance
        mm.set_activation_key("F11")
        self.assertEqual(int(mm.key_show), int(QtCore.Qt.Key_F11))
        self.assertIsNot(mm._shortcut_instance, first)  # a fresh shortcut on F11


class TestShippedDefaultKey(_MarkingMenuRegisterFixture):
    """The activation key's default is the SHIPPED key, never the user's own.

    Regression: a host built the menu's bindings on the key it resolved (the
    user's choice first), so ``default_bindings`` carried the user's key: the
    editor showed it as the default and its reset was inert. The menu now
    applies the user's recorded key itself, over the shipped table it is
    given."""

    def test_a_rebind_survives_a_menu_built_on_the_shipped_table(self):
        self.mm.set_activation_key("F11")  # the user's choice, recorded
        mm = _LiteMarkingMenu(self.sb, BINDINGS)  # next launch: shipped F12 table
        self.assertEqual(mm._activation_key_str, "Key_F11")
        self.assertEqual(mm.get_route_target(("LeftButton",)), "cameras#startmenu")
        entry = self._reg()["marking_menu_show"]
        self.assertEqual(entry["current"], "F11")
        self.assertEqual(entry["default"], "F12")

    def test_resetting_to_the_shipped_key_forgets_the_choice(self):
        # A reset is no choice: a later shipped default must reach this install.
        self.mm.set_activation_key("F11")
        self.sb.set_command_shortcut("marking_menu_show", "F12", "application")
        self.assertEqual(self.mm._activation_key_str, "Key_F12")
        self.assertIsNone(MarkingMenu.stored_activation_key(self.sb.context_tags))


class TestKeepReachable(_MarkingMenuRegisterFixture):
    """``keep_reachable`` menus always keep a chord: the host's way back to the
    panel where shortcuts are edited, when only that menu opens it."""

    def setUp(self):
        super().setUp()
        self.mm = _LiteMarkingMenu(
            self.sb, BINDINGS, keep_reachable={"main#startmenu": "Settings opens from it."}
        )

    def test_moving_the_last_chord_off_a_kept_menu_is_refused(self):
        verdict = self.sb.command_change_blocker(
            "marking_menu_route_right", "cameras#startmenu"
        )
        self.assertIsNotNone(verdict)
        mode, reason = verdict
        self.assertEqual(mode, "refuse")
        self.assertIn("Main", reason)
        self.assertIn("Settings opens from it.", reason)
        applied = self.sb.set_command_shortcut(
            "marking_menu_route_right", "cameras#startmenu"
        )
        self.assertFalse(applied)
        self.assertEqual(self.mm.get_route_target(("RightButton",)), "main#startmenu")

    def test_a_second_chord_frees_the_first(self):
        self.sb.set_command_shortcut("marking_menu_route_left_right", "main#startmenu")
        self.assertIsNone(
            self.sb.command_change_blocker(
                "marking_menu_route_right", "cameras#startmenu"
            )
        )
        self.assertTrue(
            self.sb.set_command_shortcut("marking_menu_route_right", "cameras#startmenu")
        )

    def test_other_chords_are_free(self):
        self.assertIsNone(
            self.sb.command_change_blocker("marking_menu_route_left", "main#startmenu")
        )

    def test_without_keep_reachable_nothing_is_guarded(self):
        mm = _LiteMarkingMenu(self.sb, BINDINGS)
        self.assertIsNone(
            self.sb.command_change_blocker(
                "marking_menu_route_right", "cameras#startmenu"
            )
        )
        self.assertIs(mm, mm)

    def test_the_activation_key_cannot_be_cleared(self):
        mode, _reason = self.sb.command_change_blocker("marking_menu_show", "")
        self.assertEqual(mode, "refuse")


class TestRouteApi(_MarkingMenuRegisterFixture):
    def test_get_route_target(self):
        self.assertEqual(self.mm.get_route_target(("LeftButton",)), "cameras#startmenu")
        self.assertEqual(self.mm.get_route_target(()), "hud#startmenu")

    def test_set_route_target(self):
        self.mm.set_route_target(("MiddleButton",), "main#startmenu")
        self.assertEqual(self.mm.get_route_target(("MiddleButton",)), "main#startmenu")

    def test_route_lookup_is_key_agnostic_after_activation_change(self):
        self.mm.set_activation_key("F11")
        # The gesture still resolves — lookup is by button combo, not a fixed key.
        self.assertEqual(self.mm.get_route_target(("LeftButton",)), "cameras#startmenu")
        self.mm.set_route_target(("RightButton",), "editors#startmenu")
        self.assertEqual(self.mm.bindings["Key_F11|RightButton"], "editors#startmenu")


if __name__ == "__main__":
    import unittest

    unittest.main()
