# !/usr/bin/python
# coding=utf-8
"""Tests for UI-less, shortcut-bindable commands.

Covers:
- Switchboard.register_command / get_command_registry / set_command_shortcut /
  unregister_command, default-unbound listing, override persistence, and live
  binding once a host window exists.
- ShortcutEditor: the appended "Commands" pseudo-UI, the color-coded command
  rows, edit/reset routing through set_command_shortcut, show-all inclusion,
  preset export/import round-trip, and collision detection against commands.

Run standalone: python -m tests.test_shortcut_commands
"""

import unittest

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtWidgets, QtCore, QtGui
from uitk.switchboard import Switchboard
from uitk.examples.example import ExampleSlots
from uitk.widgets.editors.shortcut_editor.registry_editor import ShortcutEditor


class _SwitchboardFixture(QtBaseTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from uitk import examples

        cls.example_module = examples

    def setUp(self):
        super().setUp()
        self.sb = Switchboard(ui_source=self.example_module, slot_source=ExampleSlots)
        # Hermetic: the QSettings sandbox is shared across the run, so a command
        # override persisted by an earlier test (or test file, e.g. the shortcut
        # editor's) would otherwise leak in and break default-state assertions.
        # Reset the command-override store so each test starts from the
        # registered command defaults regardless of collection order.
        self.sb._command_settings().clear()


# ---------------------------------------------------------------------------
# Switchboard command registry
# ---------------------------------------------------------------------------
class TestCommandRegistry(_SwitchboardFixture):
    def test_builtin_nav_commands_registered(self):
        reg = {e["method"]: e for e in self.sb.get_command_registry()}
        self.assertIn("reopen_last_ui", reg)
        self.assertIn("repeat_last_command", reg)
        # All carry the command marker + app-scope default.
        for e in reg.values():
            self.assertTrue(e["command"])
            self.assertEqual(e["default_scope"], "application")
        # Both nav commands ship UNBOUND — no surprise default key; the user
        # assigns one in the editor. (The Maya repeat-last regression was fixed
        # by consolidating onto the single command binding path, NOT by shipping
        # a default — see test_repeat_last_binds_single_shortcut_when_assigned.)
        self.assertEqual(reg["reopen_last_ui"]["current"], "")
        self.assertEqual(reg["reopen_last_ui"]["default"], "")
        self.assertEqual(reg["repeat_last_command"]["default"], "")
        self.assertEqual(reg["repeat_last_command"]["current"], "")

    def test_register_appears_with_label_and_doc(self):
        self.sb.register_command(
            "do_thing", lambda: None, label="Do Thing", doc="does a thing"
        )
        entry = {e["method"]: e for e in self.sb.get_command_registry()}["do_thing"]
        self.assertEqual(entry["name"], "Do Thing")
        self.assertEqual(entry["doc"], "does a thing")

    def test_register_default_label_titlecases_name(self):
        self.sb.register_command("my_cmd", lambda: None)
        entry = {e["method"]: e for e in self.sb.get_command_registry()}["my_cmd"]
        self.assertEqual(entry["name"], "My Cmd")

    def test_set_command_shortcut_persists_override(self):
        self.sb.set_command_shortcut("reopen_last_ui", "Ctrl+Alt+R", "application")
        entry = {e["method"]: e for e in self.sb.get_command_registry()}[
            "reopen_last_ui"
        ]
        self.assertEqual(entry["current"], "Ctrl+Alt+R")
        self.assertEqual(entry["current_scope"], "application")

    def test_clear_unbinds_but_keeps_listed(self):
        self.sb.set_command_shortcut("reopen_last_ui", "F8")
        self.sb.set_command_shortcut("reopen_last_ui", "")
        entry = {e["method"]: e for e in self.sb.get_command_registry()}[
            "reopen_last_ui"
        ]
        self.assertEqual(entry["current"], "")  # cleared
        self.assertIn(  # still listed
            "reopen_last_ui", {e["method"] for e in self.sb.get_command_registry()}
        )

    def test_set_unknown_command_is_noop(self):
        self.sb.set_command_shortcut("nope", "Ctrl+X")  # must not raise/create
        self.assertNotIn("nope", {e["method"] for e in self.sb.get_command_registry()})

    def test_unregister_removes_and_disposes(self):
        self.sb.register_command("temp", lambda: None, sequence="Ctrl+8")
        self.sb.unregister_command("temp")
        self.assertNotIn("temp", {e["method"] for e in self.sb.get_command_registry()})
        self.assertNotIn("temp", self.sb._command_shortcuts)


class TestExternalBinding(_SwitchboardFixture):
    """register_command(bind=False, on_rebind=…, value_getter=…) — an
    editor-visible binding whose real key is owned externally (e.g. the marking
    menu's activation GlobalShortcut). Lists + edits in the register without a
    second, colliding QShortcut."""

    def test_lists_with_live_value_from_getter(self):
        holder = {"seq": "F12"}
        self.sb.register_command(
            "ext_show",
            label="Ext Show",
            bind=False,
            value_getter=lambda: holder["seq"],
            on_rebind=lambda seq, scope: holder.__setitem__("seq", seq),
        )
        reg = {e["method"]: e for e in self.sb.get_command_registry()}
        self.assertIn("ext_show", reg)
        self.assertEqual(reg["ext_show"]["current"], "F12")
        # The getter is live — reflects the owner's state, not command settings.
        holder["seq"] = "F11"
        reg = {e["method"]: e for e in self.sb.get_command_registry()}
        self.assertEqual(reg["ext_show"]["current"], "F11")

    def test_creates_no_register_owned_shortcut(self):
        self.sb.register_command(
            "ext_noshort",
            bind=False,
            value_getter=lambda: "F12",
            on_rebind=lambda *_: None,
        )
        self.assertNotIn("ext_noshort", self.sb._command_shortcuts)

    def test_edit_routes_to_on_rebind_not_settings(self):
        got = []
        self.sb.register_command(
            "ext_edit",
            bind=False,
            value_getter=lambda: "F12",
            on_rebind=lambda seq, scope: got.append((seq, scope)),
        )
        self.sb.set_command_shortcut("ext_edit", "F11", "application")
        self.assertEqual(got, [("F11", "application")])
        # Command settings stay untouched — the owner is the source of truth.
        self.assertIsNone(
            self.sb._command_settings().value(self.sb._command_key("ext_edit"))
        )

    def test_reset_also_routes_to_on_rebind(self):
        # The editor's per-row reset flows through set_command_shortcut too.
        got = []
        self.sb.register_command(
            "ext_reset",
            bind=False,
            value_getter=lambda: "F11",
            on_rebind=lambda seq, scope: got.append(seq),
        )
        self.sb.set_command_shortcut("ext_reset", "F12", "application")
        self.assertEqual(got, ["F12"])

    def test_hidden_readonly_flags_honoured(self):
        self.sb.register_command(
            "ext_hidden",
            bind=False,
            hidden=True,
            editable=False,
            value_getter=lambda: "F12 + Left",
        )
        entry = {e["method"]: e for e in self.sb.get_command_registry()}["ext_hidden"]
        self.assertTrue(entry["hidden"])
        self.assertFalse(entry["editable"])

    def test_pending_bind_skips_external(self):
        # _bind_pending_commands (self-heal) must not try to bind a bind=False cmd.
        self.sb.register_command(
            "ext_pending",
            bind=False,
            value_getter=lambda: "F12",
            on_rebind=lambda *_: None,
        )
        self.sb._bind_pending_commands()  # must not raise or create a shortcut
        self.assertNotIn("ext_pending", self.sb._command_shortcuts)


class TestCommandBinding(_SwitchboardFixture):
    def setUp(self):
        super().setUp()
        self._shown = []
        # The host declares its main window (mayatk's MayaMarkingMenuHost does this);
        # uitk itself names no host.
        from uitk.managers.shortcut_manager import ShortcutManager

        ShortcutManager.register_host_window("MayaWindow")
        self.addCleanup(ShortcutManager.unregister_host_window, "MayaWindow")

    def tearDown(self):
        # Close any window we showed — a leaked visible top-level pollutes the
        # shared QApplication (active-window / focus / geometry) and flakes
        # later tests.
        for w in self._shown:
            try:
                w.close()
            except RuntimeError:
                pass
        super().tearDown()

    def _show_host(self):
        ui = self.sb.loaded_ui.example
        ui.show()
        QtWidgets.QApplication.processEvents()
        self._shown.append(ui)
        return ui

    def test_binds_live_shortcut_when_host_available(self):
        ui = self._show_host()
        self.assertIsNotNone(self.sb._command_host())
        self.sb.set_command_shortcut("reopen_last_ui", "F8", "application")
        self.assertIn("reopen_last_ui", self.sb._command_shortcuts)
        ui.close()

    def test_repeat_last_binds_single_shortcut_when_assigned(self):
        """repeat-last ships UNBOUND; once assigned it binds exactly ONE live
        shortcut and re-binding never stacks a duplicate.

        Regression for the proven Maya failure: tentacle's old base ``Slots``
        created an application-scoped Ctrl+Shift+R QShortcut in *every* slot
        instance's ``__init__`` (one per loaded UI), so with several UIs open Qt
        saw a stack of identical enabled app shortcuts, declared the activation
        ambiguous, and fired none. Routing repeat-last through the single
        ``repeat_last_command`` guarantees one binding regardless of how many
        UIs/slots are loaded — the fix is the consolidation, not a default key.
        """
        self._show_host()
        self.sb._bind_pending_commands()  # what on_ui_loaded triggers
        # Ships unbound: nothing binds until the user assigns a key.
        self.assertNotIn("repeat_last_command", self.sb._command_shortcuts)
        # Assigning binds exactly one application-scoped shortcut.
        self.sb.set_command_shortcut(
            "repeat_last_command", "Ctrl+Shift+R", "application"
        )
        self.assertIn("repeat_last_command", self.sb._command_shortcuts)
        sc = self.sb._command_shortcuts["repeat_last_command"]
        self.assertEqual(sc.key().toString(), "Ctrl+Shift+R")
        self.assertEqual(sc.context(), QtCore.Qt.ApplicationShortcut)
        # Re-running the bind pass must not stack a second shortcut on the key.
        self.sb._bind_pending_commands()
        self.assertIs(self.sb._command_shortcuts["repeat_last_command"], sc)

    def test_clear_disposes_live_shortcut(self):
        self._show_host()
        self.sb.set_command_shortcut("reopen_last_ui", "F8", "application")
        self.assertIn("reopen_last_ui", self.sb._command_shortcuts)
        self.sb.set_command_shortcut("reopen_last_ui", "")
        self.assertNotIn("reopen_last_ui", self.sb._command_shortcuts)

    def test_command_uses_plain_qshortcut_not_latching_global_shortcut(self):
        """Regression: 'the global commands stop working / don't persist.'

        Commands were bound with a GlobalShortcut, whose ``pressed`` is gated on
        an ``_is_down`` latch that only its app-level event filter clears, on
        seeing a matching KeyRelease. Verified live in Maya: when that release is
        missed (native viewport focus, focus shifting mid-action) the latch stuck
        and every press after the first was silently swallowed — the command
        fired once, then was dead for the session. ``GlobalShortcut._on_press``
        now self-heals a stale latch (see
        ``test_shortcuts.py::TestGlobalShortcutMissedRelease``), so that deadness
        is gone — but a fire-on-press command still has no use for press/release
        pairing and must own a plain QShortcut: no app-wide event filter, no
        latch, no synthetic ``released`` to ignore. Exactly like the ordinary
        slot shortcuts that already persist reliably.
        """
        from uitk.managers.shortcut_manager import GlobalShortcut

        self._show_host()
        fired = []
        self.sb.register_command("probe_repeat", lambda: fired.append(1), sequence="F8")
        sc = self.sb._command_shortcuts["probe_repeat"]
        self.assertIsInstance(sc, QtWidgets.QShortcut)
        self.assertNotIsInstance(sc, GlobalShortcut)  # no _is_down latch
        # Application scope owned by a visible host, and fires on activation.
        self.assertEqual(sc.context(), QtCore.Qt.ApplicationShortcut)
        sc.activated.emit()
        self.assertEqual(fired, [1])
        self.sb.unregister_command("probe_repeat")

    def test_command_owner_is_persistent_ui_not_active_window(self):
        """Regression: 'the global commands never work'.

        A command is bound the moment the user assigns a key in the shortcut
        editor, at which point ``app.activeWindow()`` IS that editor — an
        ephemeral tool window. Owning the application-scoped shortcut by it made
        the command go inert the instant the editor closed. The owner must be a
        persistent, visible UI instead, surviving the editor's close.
        """
        host_ui = self._show_host()  # a persistent, visible loaded UI

        fired = []
        self.sb.register_command("probe_fire", lambda: fired.append(1))

        # A transient window stands in for the shortcut editor and grabs focus.
        transient = QtWidgets.QWidget()
        transient.setObjectName("TransientEditor")
        transient.show()
        QtWidgets.QApplication.processEvents()
        QtWidgets.QApplication.setActiveWindow(transient)
        QtWidgets.QApplication.processEvents()
        self._shown.append(transient)
        self.assertIs(QtWidgets.QApplication.activeWindow(), transient)

        self.sb.set_command_shortcut("probe_fire", "F8", "application")
        sc = self.sb._command_shortcuts["probe_fire"]  # a plain QShortcut
        owner = sc.parent()
        self.assertIsNot(
            owner, transient, "command owned by the transient editor window"
        )
        self.assertTrue(owner.isVisible(), "command owner must be visible")

        # Closing the transient (user closes the editor) must not orphan it.
        transient.close()
        QtWidgets.QApplication.processEvents()
        self.assertTrue(owner.isVisible(), "owner must outlive the editor")

        # Wiring still fires the callback through the surviving owner.
        sc.activated.emit()
        QtWidgets.QApplication.processEvents()
        self.assertEqual(fired, [1])
        self.sb.unregister_command("probe_fire")
        host_ui.close()

    def test_command_host_skips_transient_marking_menu_surface(self):
        """A visible marking-menu surface (startmenu/submenu) must not be chosen
        to own a command — it vanishes on gesture-release, which would make the
        application shortcut inert again (the very bug this whole path fixes)."""
        surface = self.sb.add_ui("probe_startmenu", tags={"startmenu"})
        surface.show()
        QtWidgets.QApplication.processEvents()
        self._shown.append(surface)

        host = self._show_host()  # a real, persistent UI
        chosen = self.sb._command_host()
        self.assertIsNot(chosen, surface, "owned a command by a transient surface")
        self.assertIs(chosen, host)
        surface.close()

    def test_pending_command_binds_on_ui_loaded(self):
        from unittest import mock

        # Force the no-host state at registration (a shared-process Qt app may
        # otherwise have a leftover active window), so the command defers.
        with mock.patch.object(self.sb, "_command_host", return_value=None):
            self.sb.register_command("later", lambda: None, sequence="F9")
        self.assertNotIn("later", self.sb._command_shortcuts)  # deferred, no host
        self._show_host()  # a host now exists
        self.sb._bind_pending_commands()  # what on_ui_loaded triggers
        self.assertIn("later", self.sb._command_shortcuts)

    def test_command_host_falls_back_to_visible_dcc_window(self):
        """With no Switchboard UI visible, the host is an always-visible DCC main
        window — not app.activeWindow() (which is None at startup). This is what
        lets a persisted command bind at next-session startup before any tool is
        opened. The host names its main window (uitk names no host)."""
        from uitk.managers.shortcut_manager import ShortcutManager

        ShortcutManager.register_host_window("HostAppWindow")
        self.addCleanup(ShortcutManager.unregister_host_window, "HostAppWindow")
        main = self.track_widget(QtWidgets.QWidget())
        main.setObjectName("HostAppWindow")
        main.show()
        QtWidgets.QApplication.processEvents()
        self._shown.append(main)
        self.assertIs(self.sb._command_host(), main)

    def test_persisted_command_binds_at_startup_via_dcc_host(self):
        """Regression: the global commands didn't persist across sessions. The
        value persisted fine, but at startup `on_ui_loaded` fires while the UI
        is still hidden and nothing is the active window, so the old
        activeWindow()-only host fallback returned None and the command never
        bound. With a DCC host up it must bind even though no uitk UI is shown."""
        # Persist the binding, then drop the live shortcut to mimic a fresh
        # session's deferred state.
        self.sb.set_command_shortcut("reopen_last_ui", "F8", "application")
        old = self.sb._command_shortcuts.pop("reopen_last_ui", None)
        if old is not None:
            self.sb._dispose_shortcut(old)
        self.assertNotIn("reopen_last_ui", self.sb._command_shortcuts)

        # Only a DCC host is up — no Switchboard UI visible, and crucially
        # nothing is the active window (the old activeWindow()-only fallback
        # returned None here, so the command never bound).
        maya = self.track_widget(QtWidgets.QWidget())
        maya.setObjectName("MayaWindow")
        maya.show()
        QtWidgets.QApplication.processEvents()
        QtWidgets.QApplication.setActiveWindow(None)
        QtWidgets.QApplication.processEvents()
        self._shown.append(maya)
        self.assertIsNone(QtWidgets.QApplication.activeWindow())

        self.sb._bind_pending_commands()  # what on_ui_loaded triggers at startup
        self.assertIn("reopen_last_ui", self.sb._command_shortcuts)
        self.sb.set_command_shortcut("reopen_last_ui", "")  # cleanup persisted

    def test_deferred_command_binds_when_a_ui_becomes_current(self):
        """A window becoming current (shown + focused) retries deferred binds —
        covers a standalone host that shows its main window only after the
        on_ui_loaded that would otherwise be the command's one bind chance."""
        from unittest import mock

        with mock.patch.object(self.sb, "_command_host", return_value=None):
            self.sb.register_command("probe_curr", lambda: None, sequence="F7")
        self.assertNotIn("probe_curr", self.sb._command_shortcuts)  # deferred

        ui = self._show_host()
        self.sb._current_ui = None  # ensure the setter body runs (not a no-op)
        self.sb.current_ui = ui  # becoming current must retry the bind
        self.assertIn("probe_curr", self.sb._command_shortcuts)
        self.sb.unregister_command("probe_curr")


# ---------------------------------------------------------------------------
# Command binding self-heals a stale host namespace
# ---------------------------------------------------------------------------
class TestCommandNamespaceSelfHeal(_SwitchboardFixture):
    """Regression: 'repeat-last command does not persist across sessions.'

    A command is eagerly bound during ``register_command`` (which runs in
    ``Switchboard.__init__``). If the host's ``context_tags`` are assigned only
    *after* construction, that eager bind resolved the persisted sequence under
    the wrong, un-suffixed settings namespace and latched a stale legacy value.
    The old ``_bind_pending_commands`` bound only *missing* commands, so the
    stale binding was never corrected and the user's real key never bound — a
    dead ``Ctrl+Shift+R`` stayed live while the assigned ``M`` (sitting in the
    host-namespaced key) was ignored. The bind pass must re-resolve and rebind a
    command whose live key drifted from its persisted sequence.
    """

    def setUp(self):
        super().setUp()
        self._shown = []
        # The host declares its main window (mayatk's MayaMarkingMenuHost does this);
        # uitk itself names no host.
        from uitk.managers.shortcut_manager import ShortcutManager

        ShortcutManager.register_host_window("MayaWindow")
        self.addCleanup(ShortcutManager.unregister_host_window, "MayaWindow")

    def tearDown(self):
        self.sb._command_settings().clear()  # don't leak seeded keys
        for w in self._shown:
            try:
                w.close()
            except RuntimeError:
                pass
        super().tearDown()

    def _maya_host(self):
        maya = QtWidgets.QWidget()
        maya.setObjectName("MayaWindow")
        maya.show()
        QtWidgets.QApplication.processEvents()
        self._shown.append(maya)
        return maya

    def _seed_user_split(self):
        """The exact persisted split observed in the field: the host-namespaced
        value the user assigned, plus a stale un-suffixed legacy default left
        over from a pre-namespacing session."""
        cs = self.sb._command_settings()
        cs.setValue("shortcuts_maya.Commands.repeat_last_command", "M")
        cs.setValue("shortcuts_maya.Commands.repeat_last_command.scope", "application")
        cs.setValue("shortcuts.Commands.repeat_last_command", "Ctrl+Shift+R")
        cs.setValue("shortcuts.Commands.repeat_last_command.scope", "application")

    def test_stale_binding_rebinds_when_namespace_settles(self):
        self._seed_user_split()
        self._maya_host()

        # Eager bind under EMPTY tags (the __init__-before-tags window): resolves
        # the legacy un-suffixed key and latches the stale 'Ctrl+Shift+R'.
        self.assertEqual(self.sb.context_tags, set())
        self.sb._bind_command("repeat_last_command")
        stale = self.sb._command_shortcuts["repeat_last_command"]
        self.assertEqual(stale.key().toString(), "Ctrl+Shift+R")

        # Host assigns its context_tags after construction; the next
        # on_ui_loaded pass must re-resolve under the host namespace and bind
        # the user's actual 'M' (NOT keep the stale legacy key).
        self.sb.context_tags = {"maya"}
        self.sb._bind_pending_commands()
        healed = self.sb._command_shortcuts["repeat_last_command"]
        self.assertEqual(healed.key().toString(), "M")
        self.assertEqual(healed.context(), QtCore.Qt.ApplicationShortcut)

    def test_unchanged_binding_is_not_rebound(self):
        """The self-heal must not churn a correct binding: a command whose live
        key already matches its persisted sequence keeps the SAME QShortcut
        object across bind passes (no needless dispose/recreate)."""
        self._maya_host()
        self.sb.set_command_shortcut("reopen_last_ui", "F8", "application")
        sc = self.sb._command_shortcuts["reopen_last_ui"]
        self.sb._bind_pending_commands()  # no drift -> must be a no-op
        self.assertIs(self.sb._command_shortcuts["reopen_last_ui"], sc)

    def test_scope_only_drift_rebinds(self):
        """A binding can drift in SCOPE alone (same key): the legacy namespace
        had it window-scoped, the host namespace application-scoped. The live
        ``WindowShortcut`` would be inert exactly when the app-scoped binding
        should fire, so the heal must re-resolve scope too — a key-only check
        leaves it mis-scoped."""
        cs = self.sb._command_settings()
        cs.setValue("shortcuts.Commands.repeat_last_command", "M")
        cs.setValue("shortcuts.Commands.repeat_last_command.scope", "window")
        cs.setValue("shortcuts_maya.Commands.repeat_last_command", "M")
        cs.setValue("shortcuts_maya.Commands.repeat_last_command.scope", "application")
        self._maya_host()

        # Eager bind under empty tags -> window-scoped 'M' from the legacy key.
        self.sb._bind_command("repeat_last_command")
        stale = self.sb._command_shortcuts["repeat_last_command"]
        self.assertEqual(stale.key().toString(), "M")
        self.assertEqual(stale.context(), QtCore.Qt.WindowShortcut)

        # Tags settle: same key, but scope must flip to application.
        self.sb.context_tags = {"maya"}
        self.sb._bind_pending_commands()
        healed = self.sb._command_shortcuts["repeat_last_command"]
        self.assertEqual(healed.key().toString(), "M")
        self.assertEqual(healed.context(), QtCore.Qt.ApplicationShortcut)


# ---------------------------------------------------------------------------
# ShortcutEditor integration
# ---------------------------------------------------------------------------
class TestEditorCommands(_SwitchboardFixture):
    def setUp(self):
        super().setUp()
        self.editor = ShortcutEditor(self.sb)
        self.editor.refresh_ui_list()

    def tearDown(self):
        if getattr(self, "editor", None):
            # Don't let a 'show all' toggle leak into other tests via the
            # process-wide sandboxed QSettings.
            self.editor._settings.setValue("show_all", False)
            self.editor.close()
        super().tearDown()

    def _select(self, label):
        idx = self.editor.cmb_ui.findText(label)
        self.editor.cmb_ui.setCurrentIndex(idx)
        self.editor.populate()

    def _select_commands(self):
        self._select(self.editor._COMMANDS_LABEL)

    def _visible_rows(self):
        """(name, seq) for each non-message table row currently shown."""
        rows = []
        for r in range(self.editor.table.rowCount()):
            if self.editor.table.columnSpan(r, 0) > 1:
                continue  # spanning message row
            rows.append(
                (
                    self.editor.table.item(r, 0).text(),
                    self.editor.table.item(r, 1).text(),
                )
            )
        return rows

    def _command_row(self, method):
        for r in range(self.editor.table.rowCount()):
            it = self.editor.table.item(r, 0)
            if it and it.toolTip().endswith(method):
                return r
        self.fail(f"{method} row not found")

    def test_action_cell_click_dispatch(self):
        """A click on a Scope/Reset icon cell routes through cellClicked ->
        _on_action_cell_clicked: Reset restores the default; an inert (command)
        Scope badge is a no-op."""
        self.sb.set_command_shortcut("reopen_last_ui", "Ctrl+Alt+8", "application")
        self._select_commands()
        row = self._command_row("reopen_last_ui")
        self.assertEqual(self.editor.table.item(row, 1).text(), "Ctrl+Alt+8")

        # Reset cell carries an action — clicking it clears the override.
        # Emit cellClicked to exercise the wiring, not just the handler.
        self.editor.table.cellClicked.emit(row, self.editor.COL_RESET)
        reg = {e["method"]: e for e in self.sb.get_command_registry()}
        self.assertEqual(reg["reopen_last_ui"]["current"], "")

        # An inert command Scope badge dispatches to nothing (no crash/change).
        self._select_commands()
        row = self._command_row("reopen_last_ui")
        self.assertFalse(self.editor.scope_interactive(row))
        self.editor.table.cellClicked.emit(row, self.editor.COL_SCOPE)
        reg = {e["method"]: e for e in self.sb.get_command_registry()}
        self.assertEqual(reg["reopen_last_ui"]["current_scope"], "application")

    def test_commands_pseudo_ui_listed_at_top(self):
        items = [
            self.editor.cmb_ui.itemText(i) for i in range(self.editor.cmb_ui.count())
        ]
        # Special views sort to the top (Assigned, then Commands)...
        self.assertEqual(items[0], self.editor._ASSIGNED_LABEL)
        self.assertEqual(items[1], self.editor._COMMANDS_LABEL)
        # ...but the editor opens on a real UI, not a filtered/command view.
        self.assertNotIn(
            self.editor.cmb_ui.currentText(),
            (self.editor._ASSIGNED_LABEL, self.editor._COMMANDS_LABEL),
        )

    def test_assigned_special_entry_is_first_and_accent_colored(self):
        items = [
            self.editor.cmb_ui.itemText(i) for i in range(self.editor.cmb_ui.count())
        ]
        self.assertEqual(items[0], self.editor._ASSIGNED_LABEL)
        # Special entries are accent-colored to set them apart from UI names.
        brush = self.editor.cmb_ui.itemData(0, QtCore.Qt.ForegroundRole)
        self.assertIsNotNone(brush)
        self.assertEqual(
            brush.color().name().lower(), self.editor._COMMAND_TAG_COLOR.lower()
        )
        # A plain UI entry (last item) carries no such accent.
        last = self.editor.cmb_ui.count() - 1
        self.assertIsNone(self.editor.cmb_ui.itemData(last, QtCore.Qt.ForegroundRole))

    def test_assigned_view_lists_only_bound_actions(self):
        # Bind one command; explicitly clear another so it's unassigned.
        self.sb.set_command_shortcut("repeat_last_command", "Ctrl+Alt+9", "application")
        self.sb.set_command_shortcut("reopen_last_ui", "", "application")
        self._select(self.editor._ASSIGNED_LABEL)

        rows = self._visible_rows()
        names = [n for n, _s in rows]
        self.assertTrue(rows, "expected at least the just-bound command")
        # Every listed row has a non-empty shortcut...
        self.assertTrue(
            all(seq for _n, seq in rows),
            "the Assigned view must list only rows with a bound shortcut",
        )
        # ...the bound command is present, the cleared one is absent.
        self.assertIn("Repeat Last Command", names)
        self.assertNotIn("Reopen Last UI", names)

    def test_assigned_view_empty_state_message(self):
        # The empty path (nothing bound) shows a spanning message, not rows.
        self.editor._populate_pairs(
            [],
            empty_message="No shortcuts assigned yet.",
            status_noun="assigned shortcuts",
        )
        self.assertEqual(self.editor.table.rowCount(), 1)
        self.assertIn("assigned", self.editor.table.item(0, 0).text().lower())
        self.assertEqual(
            self.editor.table.columnSpan(0, 0), self.editor.table.columnCount()
        )

    def test_command_rows_carry_sentinel_and_tag(self):
        self._select_commands()
        self.assertGreater(self.editor.table.rowCount(), 0)
        for r in range(self.editor.table.rowCount()):
            action = self.editor.table.item(r, 0)
            tag = self.editor.table.item(r, 5)
            self.assertEqual(action.data(0x0100), self.editor._COMMAND_UI)
            self.assertEqual(tag.text(), self.editor._COMMAND_TAG)

    def test_header_menu_has_titled_sections_with_presets_last(self):
        from uitk.widgets.separator import Separator

        titles = [
            s.title for s in self.editor.header.menu.findChildren(Separator) if s.title
        ]
        self.assertEqual(titles, ["View", "Defaults", "Presets"])  # Presets pinned last

    def test_header_widgets_share_fixed_height(self):
        h = self.editor.HEADER_WIDGET_HEIGHT
        self.assertEqual(self.editor.cmb_ui.maximumHeight(), h)
        self.assertEqual(self.editor.le_filter.maximumHeight(), h)
        self.assertEqual(self.editor._show_hidden_checkbox.maximumHeight(), h)
        self.assertEqual(self.editor._cmb_preset.maximumHeight(), h)

    def test_filter_haystack_includes_description(self):
        # Regression: moving the Reset column before Description left the filter's
        # _row_haystack reading the old (now Reset) column index, so filtering by
        # description text silently matched nothing.
        self.sb.register_command("findme_cmd", lambda: None, doc="zzdistinctivedoc")
        self._select_commands()
        for r in range(self.editor.table.rowCount()):
            item = self.editor.table.item(r, self.editor.COL_ACTION)
            if item and item.toolTip().endswith("findme_cmd"):
                self.assertIn("zzdistinctivedoc", self.editor._row_haystack(r))
                break
        else:
            self.fail("findme_cmd row not found")

    def test_apply_routes_to_set_command_shortcut(self):
        self._select_commands()
        self.editor._apply_shortcut(0, "Ctrl+Alt+P")
        method = self.editor.table.item(0, 0).toolTip().replace("Method: ", "")
        entry = {e["method"]: e for e in self.sb.get_command_registry()}[method]
        self.assertEqual(entry["current"], "Ctrl+Alt+P")

    def test_reset_routes_to_set_command_shortcut(self):
        self.sb.set_command_shortcut("reopen_last_ui", "F8", "application")
        self._select_commands()
        self.editor.reset_shortcut(
            self.editor._COMMAND_UI, "reopen_last_ui", "", "application"
        )
        entry = {e["method"]: e for e in self.sb.get_command_registry()}[
            "reopen_last_ui"
        ]
        self.assertEqual(entry["current"], "")

    def test_show_all_includes_command_rows(self):
        self.editor._set_show_all(True)
        tags = [
            self.editor.table.item(r, 5).text()
            for r in range(self.editor.table.rowCount())
            if self.editor.table.item(r, 5)
        ]
        self.assertIn(self.editor._COMMAND_TAG, tags)

    def test_export_import_round_trips_commands(self):
        self.sb.set_command_shortcut("reopen_last_ui", "F6", "application")
        data = self.editor.export_shortcuts()
        self.assertIn(self.editor._COMMAND_UI, data)
        self.assertEqual(data[self.editor._COMMAND_UI]["reopen_last_ui"]["seq"], "F6")
        # Import a different binding back through the command path.
        self.editor.import_shortcuts(
            {
                self.editor._COMMAND_UI: {
                    "reopen_last_ui": {"seq": "F7", "scope": "application"}
                }
            }
        )
        entry = {e["method"]: e for e in self.sb.get_command_registry()}[
            "reopen_last_ui"
        ]
        self.assertEqual(entry["current"], "F7")

    def test_command_scope_toggle_locked_to_application(self):
        # Even bound, a command's scope toggle is disabled — commands have no
        # window of their own, so window scope is meaningless/fragile.
        self.sb.set_command_shortcut("reopen_last_ui", "F5", "application")
        self._select_commands()
        for r in range(self.editor.table.rowCount()):
            if self.editor.table.item(r, 0).toolTip().endswith("reopen_last_ui"):
                self.assertFalse(self.editor.scope_interactive(r))
                self.assertIn(
                    "application-scoped", self.editor.table.item(r, 2).toolTip()
                )
                self.assertEqual(self.editor.scope_at(r), "application")
                return
        self.fail("reopen_last_ui row not found")

    def test_command_collision_against_command(self):
        self.sb.set_command_shortcut("reopen_last_ui", "Ctrl+9", "application")
        # Assigning the same key to another command (app scope) collides.
        conflicts = self.editor._builtin_internal_collision_checker(
            "Ctrl+9", "application", self.editor._COMMAND_UI, "repeat_last_command"
        )
        self.assertTrue(conflicts)
        self.assertTrue(any("command:" in c.description for c in conflicts))

    def test_protected_command_is_not_offered_to_the_conflict_prompt(self):
        """A protected command's key is vetted before the conflict prompt (the
        edit is refused or warned there), so the prompt never lists it as a
        binding to clear or to fire alongside."""
        self.sb.register_command(
            "fixed_activation",
            label="fixed_activation",
            bind=False,
            protect="refuse",
            value_getter=lambda: "Ctrl+9",
            on_rebind=lambda seq, scope: None,
        )
        try:
            conflicts = self.editor._builtin_internal_collision_checker(
                "Ctrl+9", "application", self.editor._COMMAND_UI, "repeat_last_command"
            )
            self.assertFalse([c for c in conflicts if "fixed_activation" in c.description])
        finally:
            self.sb.unregister_command("fixed_activation")


# ---------------------------------------------------------------------------
# Host-namespaced persistence (Maya / Blender share one QSettings backend)
# ---------------------------------------------------------------------------
class TestHostNamespacedPersistence(_SwitchboardFixture):
    """Slot/command overrides are namespaced by host ``context_tags`` so Maya
    and Blender (same OS user, one shared QSettings ``(org, app)``) don't
    read/write each other's bindings — mirroring the marking-menu binding store.
    """

    def _clear_state(self):
        # The QSettings sandbox is process-wide (see conftest) and NOT reset
        # between tests, so wipe every shortcut key + migration marker up front
        # for a hermetic start regardless of test order.
        base = self.sb.settings
        for k in list(base.keys()):
            if "shortcuts" in k:
                base.clear(k)

    def setUp(self):
        super().setUp()
        self._clear_state()

    def tearDown(self):
        self._clear_state()
        super().tearDown()

    def _make_sb(self, tags):
        return Switchboard(
            ui_source=self.example_module,
            slot_source=ExampleSlots,
            context_tags=tags,
        )

    def test_shortcut_ns_reflects_host(self):
        self.assertEqual(self._make_sb({"maya"})._shortcut_ns(), "shortcuts_maya.")
        self.assertEqual(
            self._make_sb({"blender"})._shortcut_ns(), "shortcuts_blender."
        )
        self.assertEqual(self._make_sb(None)._shortcut_ns(), "shortcuts.")

    def test_command_key_is_host_namespaced(self):
        self.assertEqual(
            self._make_sb({"maya"})._command_key("reopen_last_ui"),
            "shortcuts_maya.Commands.reopen_last_ui",
        )

    def test_command_overrides_isolated_across_hosts(self):
        sb_m = self._make_sb({"maya"})
        sb_m.set_command_shortcut("reopen_last_ui", "F8", "application")
        sb_b = self._make_sb({"blender"})
        self.assertEqual(  # blender does not see maya's binding
            {e["method"]: e for e in sb_b.get_command_registry()}["reopen_last_ui"][
                "current"
            ],
            "",
        )
        self.assertEqual(
            {e["method"]: e for e in sb_m.get_command_registry()}["reopen_last_ui"][
                "current"
            ],
            "F8",
        )

    def test_slot_override_is_host_namespaced(self):
        sb = self._make_sb({"maya"})
        ui = sb.loaded_ui.example
        sb.set_user_shortcut(ui, "txt_input", "Ctrl+J", "window")
        self.assertEqual(
            ui.settings.value("shortcuts_maya.ExampleSlots.txt_input"), "Ctrl+J"
        )
        self.assertIsNone(ui.settings.value("shortcuts.ExampleSlots.txt_input"))

    def test_legacy_override_migrated_into_host_namespace(self):
        std = self._make_sb(None)  # standalone writes the legacy un-suffixed key
        std.set_command_shortcut("reopen_last_ui", "F9", "application")
        sb_m = self._make_sb({"maya"})  # migrates the shared set on construction
        self.assertEqual(
            {e["method"]: e for e in sb_m.get_command_registry()}["reopen_last_ui"][
                "current"
            ],
            "F9",
        )

    def test_legacy_slot_override_migrated_into_host_namespace(self):
        std = self._make_sb(None)  # standalone writes the legacy un-suffixed key
        ui = std.loaded_ui.example
        std.set_user_shortcut(ui, "txt_input", "Ctrl+J", "window")
        sb_m = self._make_sb({"maya"})  # migrates the shared set on construction
        reg = {
            e["method"]: e for e in sb_m.get_shortcut_registry(sb_m.loaded_ui.example)
        }
        self.assertEqual(reg["txt_input"]["current"], "Ctrl+J")

    def test_migration_does_not_clobber_post_migration_edit(self):
        std = self._make_sb(None)
        std.set_command_shortcut("reopen_last_ui", "F9", "application")
        self._make_sb({"maya"}).set_command_shortcut(
            "reopen_last_ui", "F10", "application"
        )  # migrate F9, then the user re-binds to F10
        sb_m2 = self._make_sb({"maya"})  # marker present -> no re-migration
        self.assertEqual(
            {e["method"]: e for e in sb_m2.get_command_registry()}["reopen_last_ui"][
                "current"
            ],
            "F10",
        )


# ---------------------------------------------------------------------------
# Defensive invariant: no ambiguous application-scoped duplicates
# ---------------------------------------------------------------------------
class TestDuplicateShortcutGuard(QtBaseTestCase):
    """``find_duplicate_application_shortcuts`` detects the exact failure mode
    that killed repeat-last in Maya — two enabled app-scoped QShortcuts on one
    key (Qt fires neither)."""

    def _host(self):
        # A never-shown host is fine: allWidgets() includes hidden widgets, and
        # the helper keys off enabled+context, not visibility. Avoids leaking a
        # visible top-level into the shared QApplication.
        return self.track_widget(QtWidgets.QWidget())

    def _app_shortcut(self, host, seq):
        sc = QtWidgets.QShortcut(QtGui.QKeySequence(seq), host)
        sc.setContext(QtCore.Qt.ApplicationShortcut)
        return sc

    def test_flags_two_enabled_app_shortcuts_on_one_key(self):
        from uitk.managers.shortcut_manager import ShortcutManager

        host = self._host()
        seq = "Ctrl+Alt+Shift+F9"  # unique — won't collide with other tests
        self._app_shortcut(host, seq)
        self._app_shortcut(host, seq)
        self.assertEqual(
            ShortcutManager.find_duplicate_application_shortcuts().get(seq), 2
        )

    def test_a_stale_non_widget_wrapper_is_skipped(self):
        """A stale ``QWidgetItem`` wrapper from ``allWidgets()`` (see
        test_switchboard's twin) has no ``children``; the scan skips it."""
        from unittest.mock import patch

        from uitk.managers.shortcut_manager import ShortcutManager

        host = self._host()
        seq = "Ctrl+Alt+Shift+F8"
        self._app_shortcut(host, seq)
        self._app_shortcut(host, seq)
        stale = QtWidgets.QWidgetItem(self.track_widget(QtWidgets.QWidget()))
        with patch.object(
            QtWidgets.QApplication, "allWidgets", return_value=[stale, host]
        ):
            self.assertEqual(
                ShortcutManager.find_duplicate_application_shortcuts().get(seq), 2
            )

    def test_disabled_duplicate_not_flagged(self):
        from uitk.managers.shortcut_manager import ShortcutManager

        host = self._host()
        seq = "Ctrl+Alt+Shift+F11"
        self._app_shortcut(host, seq)
        second = self._app_shortcut(host, seq)
        second.setEnabled(False)  # only one enabled -> not ambiguous
        self.assertNotIn(seq, ShortcutManager.find_duplicate_application_shortcuts())

    def test_window_scoped_duplicates_not_flagged(self):
        from uitk.managers.shortcut_manager import ShortcutManager

        host = self._host()
        seq = "Ctrl+Alt+Shift+F12"
        for _ in range(2):  # window scope is disambiguated by focus -> reusable
            sc = QtWidgets.QShortcut(QtGui.QKeySequence(seq), host)
            sc.setContext(QtCore.Qt.WindowShortcut)
        self.assertNotIn(seq, ShortcutManager.find_duplicate_application_shortcuts())


# ---------------------------------------------------------------------------
# hidden / editable binding flags (registration + post-hoc) and editor visibility
# ---------------------------------------------------------------------------
class TestBindingVisibilityRegistry(_SwitchboardFixture):
    """The registry layer: hidden/editable defaults, kwargs, post-hoc mutators."""

    def _entry(self, method):
        return {e["method"]: e for e in self.sb.get_command_registry()}[method]

    def test_defaults_visible_and_editable(self):
        self.sb.register_command("plain_cmd", lambda: None)
        e = self._entry("plain_cmd")
        self.assertFalse(e["hidden"])
        self.assertTrue(e["editable"])

    def test_register_hidden_and_non_editable_kwargs(self):
        self.sb.register_command("fixed_cmd", lambda: None, hidden=True, editable=False)
        e = self._entry("fixed_cmd")
        self.assertTrue(e["hidden"])
        self.assertFalse(e["editable"])

    def test_set_binding_hidden_post_hoc_and_persists(self):
        self.sb.register_command("toggle_cmd", lambda: None)
        self.assertFalse(self._entry("toggle_cmd")["hidden"])
        self.sb.set_binding_hidden("toggle_cmd", True)
        self.assertTrue(self._entry("toggle_cmd")["hidden"])
        # Persisted under the .hidden twin → a fresh Switchboard re-reading the
        # same sandboxed store resolves the override even though the new spec
        # ships visible by default. (Re-register on the new sb, don't clear.)
        sb2 = Switchboard(ui_source=self.example_module, slot_source=ExampleSlots)
        sb2.register_command("toggle_cmd", lambda: None)
        e2 = {e["method"]: e for e in sb2.get_command_registry()}["toggle_cmd"]
        self.assertTrue(e2["hidden"])

    def test_set_binding_editable_post_hoc(self):
        self.sb.register_command("lockable_cmd", lambda: None)
        self.assertTrue(self._entry("lockable_cmd")["editable"])
        self.sb.set_binding_editable("lockable_cmd", False)
        self.assertFalse(self._entry("lockable_cmd")["editable"])

    def test_mutators_noop_for_unknown_command(self):
        # Must not raise for an unregistered name.
        self.sb.set_binding_hidden("nope", True)
        self.sb.set_binding_editable("nope", False)

    def test_decorator_carries_flags(self):
        from uitk.switchboard import Shortcut

        @Shortcut("Ctrl+K", hidden=True, editable=False)
        def some_slot():
            """doc."""

        meta = some_slot._shortcut_meta
        self.assertTrue(meta["hidden"])
        self.assertFalse(meta["editable"])


class TestEditorHiddenVisibility(_SwitchboardFixture):
    """The editor layer: hidden bindings omitted by default, revealed on toggle;
    non-editable rows render read-only."""

    def setUp(self):
        super().setUp()
        self.editor = ShortcutEditor(self.sb)
        self.editor.refresh_ui_list()

    def tearDown(self):
        if getattr(self, "editor", None):
            self.editor._settings.setValue("show_all", False)
            self.editor._settings.setValue("show_hidden", False)
            self.editor.close()
        super().tearDown()

    def _command_view_methods(self):
        idx = self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        self.editor.cmb_ui.setCurrentIndex(idx)
        self.editor.populate()
        methods = []
        for r in range(self.editor.table.rowCount()):
            if self.editor.table.columnSpan(r, 0) > 1:
                continue  # message row
            tip = self.editor.table.item(r, 0).toolTip()
            methods.append(tip.replace("Method: ", ""))
        return methods

    def test_hidden_command_absent_by_default_revealed_on_toggle(self):
        self.sb.register_command(
            "ghost_cmd", lambda: None, sequence="Ctrl+Alt+G", hidden=True
        )
        self.assertNotIn("ghost_cmd", self._command_view_methods())
        # Reveal hidden → it shows.
        self.editor._set_show_hidden(True)
        self.assertIn("ghost_cmd", self._command_view_methods())

    def test_hidden_command_excluded_from_show_all_by_default(self):
        self.sb.register_command(
            "ghost2_cmd", lambda: None, sequence="Ctrl+Alt+H", hidden=True
        )
        self.editor._set_show_all(True)
        methods = []
        for r in range(self.editor.table.rowCount()):
            item = self.editor.table.item(r, 0)
            if item and self.editor.table.columnSpan(r, 0) == 1:
                methods.append(item.toolTip().replace("Method: ", ""))
        self.assertNotIn("ghost2_cmd", methods)

    def test_non_editable_row_is_not_editable_in_cell(self):
        self.sb.register_command(
            "fixed2_cmd", lambda: None, sequence="Ctrl+Alt+J", editable=False
        )
        idx = self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        self.editor.cmb_ui.setCurrentIndex(idx)
        self.editor.populate()
        for r in range(self.editor.table.rowCount()):
            item = self.editor.table.item(r, 0)
            if not item or self.editor.table.columnSpan(r, 0) > 1:
                continue
            if item.toolTip().replace("Method: ", "") == "fixed2_cmd":
                seq_item = self.editor.table.item(r, 1)
                self.assertFalse(
                    bool(seq_item.flags() & QtCore.Qt.ItemIsEditable),
                    "a non-editable binding's Shortcut cell must not be editable",
                )
                break
        else:
            self.fail("fixed2_cmd row not found in the Commands view")

    def test_non_editable_with_sequence_scope_locked_not_unassigned(self):
        # Regression: a bound key must NOT show the misleading "Assign a shortcut
        # before choosing its scope" (unassigned-only) message. A command's scope
        # cell is the consistent, non-interactive application-scoped command badge
        # — commands are always app-scoped, so the badge wins over editable/bound
        # state (kept uniform across the Commands view; see _set_scope_cell).
        self.sb.register_command(
            "fixed3_cmd", lambda: None, sequence="Ctrl+Alt+K", editable=False
        )
        idx = self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        self.editor.cmb_ui.setCurrentIndex(idx)
        self.editor.populate()
        for r in range(self.editor.table.rowCount()):
            item = self.editor.table.item(r, 0)
            if not item or self.editor.table.columnSpan(r, 0) > 1:
                continue
            if item.toolTip().replace("Method: ", "") == "fixed3_cmd":
                self.assertFalse(self.editor.scope_interactive(r))  # locked
                tip = self.editor.table.item(r, 2).toolTip().lower()
                self.assertNotIn("assign a shortcut", tip)
                self.assertIn("application-scoped", tip)
                break
        else:
            self.fail("fixed3_cmd row not found in the Commands view")

    def test_unbound_command_scope_is_app_badge_not_unassigned(self):
        # A command's scope cell is the consistent, non-interactive
        # application-scoped badge even when UNBOUND — not the gray "assign a
        # shortcut first" icon (which read inconsistently against a bound
        # command's badge in the Commands view).
        self.sb.register_command("unbound_cmd", lambda: None)  # no sequence → unbound
        idx = self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        self.editor.cmb_ui.setCurrentIndex(idx)
        self.editor.populate()
        for r in range(self.editor.table.rowCount()):
            item = self.editor.table.item(r, 0)
            if not item or self.editor.table.columnSpan(r, 0) > 1:
                continue
            if item.toolTip().replace("Method: ", "") == "unbound_cmd":
                self.assertFalse(self.editor.scope_interactive(r))
                tip = self.editor.table.item(r, 2).toolTip().lower()
                self.assertIn("application-scoped", tip)
                self.assertNotIn("assign a shortcut", tip)
                break
        else:
            self.fail("unbound_cmd row not found in the Commands view")


class SwitchboardShortcutDisposal(_SwitchboardFixture):
    """A Switchboard must be able to destroy every shortcut it registered.

    Application-scoped shortcuts are parented to the HOST window (a DCC main
    window) on purpose, so they keep firing while the tool is hidden. That also
    means Qt owns them: when the Switchboard and its slots are replaced — the
    dev-reload rebuild in tentacle — the old ones stay armed on that same host.
    Qt treats duplicates of one sequence on one parent as AMBIGUOUS and fires
    neither, so the binding silently dies until the host is restarted. Measured
    in a live Maya: one reload took two user hotkeys from one armed shortcut
    each to three each.
    """

    def _host(self):
        host = QtWidgets.QWidget()
        host.show()
        self.track_widget(host)
        return host

    def _armed(self, host, sequence):
        want = QtGui.QKeySequence(sequence)
        found = 0
        for sc in host.findChildren(QtGui.QShortcut):
            try:
                if sc.key() == want and sc.isEnabled():
                    found += 1
            except RuntimeError:  # C++ side already gone
                continue
        return found

    def _bind(self, name, sequence):
        """Register a command and return the host its shortcut landed on."""
        self.sb.register_command(name, lambda: None, sequence=sequence)
        return self.sb._command_host()

    def test_dispose_shortcuts_disarms_command_bindings(self):
        self._host()  # an always-visible window for the application scope
        host = self._bind("probe_cmd", "Ctrl+Alt+7")
        self.assertIsNotNone(host, "no host window resolved — fixture is unsound")
        self.assertEqual(self._armed(host, "Ctrl+Alt+7"), 1)

        self.sb.dispose_shortcuts()
        self.assertEqual(
            self._armed(host, "Ctrl+Alt+7"),
            0,
            "a disposed Switchboard must leave no armed shortcut on the host",
        )

    def test_a_rebuild_after_disposal_leaves_one_armed_shortcut(self):
        """The invariant that actually matters: rebuild without stacking."""
        self._host()
        host = self._bind("probe_cmd", "Ctrl+Alt+8")
        self.sb.dispose_shortcuts()

        rebuilt = Switchboard(ui_source=self.example_module, slot_source=ExampleSlots)
        rebuilt.register_command("probe_cmd", lambda: None, sequence="Ctrl+Alt+8")
        self.assertEqual(
            self._armed(host, "Ctrl+Alt+8"),
            1,
            "two armed shortcuts on one sequence are ambiguous — neither fires",
        )

    def test_dispose_shortcuts_also_clears_slot_bindings(self):
        host = self._host()
        slots = type("_Slots", (), {})()
        slots._connected_shortcuts = {
            "do_thing": self.sb._make_host_shortcut(
                "Ctrl+Alt+9", host, lambda: None, QtCore.Qt.ApplicationShortcut
            )
        }
        self.sb.slot_instances["probe_ui"] = slots
        self.assertEqual(self._armed(host, "Ctrl+Alt+9"), 1)

        self.sb.dispose_shortcuts()
        self.assertEqual(self._armed(host, "Ctrl+Alt+9"), 0)
        self.assertFalse(slots._connected_shortcuts)

    def test_dispose_shortcuts_is_idempotent(self):
        self._host()
        self._bind("probe_cmd", "Ctrl+Alt+6")
        self.assertEqual(self.sb.dispose_shortcuts(), 1)
        self.assertEqual(self.sb.dispose_shortcuts(), 0)


# ---------------------------------------------------------------------------
# Protected bindings: refuse or warn, on every path
# ---------------------------------------------------------------------------
class TestProtectedCommands(_SwitchboardFixture):
    """``protect`` keeps a binding working; ``guard`` vets each new value."""

    def setUp(self):
        super().setUp()
        self.value = {"v": "F9"}
        self.sb.register_command(
            "launch",
            label="Launch",
            bind=False,
            sequence="F9",
            protect="refuse",
            value_getter=lambda: self.value["v"],
            on_rebind=lambda seq, _scope: self.value.update(v=seq),
            guard=lambda seq: "F1 opens help." if seq == "F1" else None,
        )

    def tearDown(self):
        self.sb.unregister_command("launch")
        super().tearDown()

    def test_clearing_a_protected_command_is_refused(self):
        mode, reason = self.sb.command_change_blocker("launch", "")
        self.assertEqual(mode, "refuse")
        self.assertIn("Launch", reason)
        self.assertFalse(self.sb.set_command_shortcut("launch", ""))
        self.assertEqual(self.value["v"], "F9")

    def test_a_guard_refusal_carries_its_reason(self):
        self.assertEqual(
            self.sb.command_change_blocker("launch", "F1"), ("refuse", "F1 opens help.")
        )
        self.assertFalse(self.sb.set_command_shortcut("launch", "F1"))
        self.assertEqual(self.value["v"], "F9")

    def test_an_allowed_change_applies(self):
        self.assertIsNone(self.sb.command_change_blocker("launch", "F10"))
        self.assertTrue(self.sb.set_command_shortcut("launch", "F10"))
        self.assertEqual(self.value["v"], "F10")

    def test_warn_mode_is_refused_unless_forced(self):
        self.sb.register_command(
            "soft",
            label="Soft",
            sequence="F8",
            protect="warn",
            bind=False,
        )
        try:
            self.assertEqual(self.sb.command_change_blocker("soft", "")[0], "warn")
            self.assertFalse(self.sb.set_command_shortcut("soft", ""))
            self.assertTrue(self.sb.set_command_shortcut("soft", "", force=True))
        finally:
            self.sb.unregister_command("soft")

    def test_an_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            self.sb.register_command("bad", protect="maybe")

    def test_the_entry_carries_its_protection(self):
        entry = {e["method"]: e for e in self.sb.get_command_registry()}["launch"]
        self.assertEqual(entry["protect"], "refuse")


class TestEditorProtection(_SwitchboardFixture):
    """The editor vets every change through the protection, and says why."""

    def setUp(self):
        super().setUp()
        self.value = {"v": "F9"}
        self.sb.register_command(
            "launch",
            label="Launch",
            bind=False,
            sequence="F9",
            protect="refuse",
            value_getter=lambda: self.value["v"],
            on_rebind=lambda seq, _scope: self.value.update(v=seq),
        )
        self.editor = ShortcutEditor(self.sb)
        self.editor.refresh_ui_list()
        self.editor.cmb_ui.setCurrentIndex(
            self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        )
        self.editor.populate()

    def tearDown(self):
        self.editor.close()
        self.sb.unregister_command("launch")
        super().tearDown()

    def _row(self, method):
        for r in range(self.editor.table.rowCount()):
            if self.editor._row_method(r) == method:
                return r
        self.fail(f"{method} row not found")

    def _current(self, method):
        return {e["method"]: e for e in self.sb.get_command_registry()}[method][
            "current"
        ]

    def test_taking_a_protected_key_is_refused_with_its_reason(self):
        self.editor._apply_shortcut(self._row("reopen_last_ui"), "F9")
        self.assertEqual(self._current("reopen_last_ui"), "")
        self.assertIn("Launch", self.editor.footer.statusText())

    def test_clearing_a_protected_key_is_refused(self):
        self.editor._apply_shortcut(self._row("launch"), "")
        self.assertEqual(self.value["v"], "F9")
        self.assertIn("Launch", self.editor.footer.statusText())

    def test_warn_mode_asks_and_honors_the_answer(self):
        self.sb.register_command(
            "launch",
            label="Launch",
            bind=False,
            sequence="F9",
            protect="warn",
            value_getter=lambda: self.value["v"],
            on_rebind=lambda seq, _scope: self.value.update(v=seq),
        )
        self.editor.populate()
        from unittest import mock

        with mock.patch.object(self.editor, "_confirm", return_value=False) as ask:
            self.editor._apply_shortcut(self._row("launch"), "")
        self.assertTrue(ask.called)
        self.assertEqual(self.value["v"], "F9")
        with mock.patch.object(self.editor, "_confirm", return_value=True):
            self.editor._apply_shortcut(self._row("launch"), "")
        self.assertEqual(self.value["v"], "")

    def test_a_preset_cannot_take_a_protected_key(self):
        self.editor.import_preset_data(
            {self.editor._COMMAND_UI: {"reopen_last_ui": {"seq": "F9"}}}
        )
        self.assertEqual(self._current("reopen_last_ui"), "")
        self.assertIn("Launch", self.editor.footer.statusText())


class TestEditorChoiceRows(_SwitchboardFixture):
    """A binding whose value is picked from a list (a marking-menu chord's menu)."""

    CHOICES = [("a#menu", "Alpha Menu"), ("b#menu", "Beta Menu"), ("c#menu", "Gamma Menu")]

    def setUp(self):
        super().setUp()
        self.routes = {"one": "a#menu", "two": "b#menu"}
        for gesture, default in (("one", "a#menu"), ("two", "b#menu")):
            self._register(gesture, default)
        self.editor = ShortcutEditor(self.sb)
        self.editor.refresh_ui_list()
        self.editor.cmb_ui.setCurrentIndex(
            self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        )
        self.editor.populate()

    def _register(self, gesture, default):
        labels = dict(self.CHOICES)

        def guard(value, gesture=gesture):
            # Keep "a#menu" on some chord.
            others = [v for g, v in self.routes.items() if g != gesture]
            if self.routes[gesture] == "a#menu" and value != "a#menu" and "a#menu" not in others:
                return "Alpha needs a chord."
            return None

        self.sb.register_command(
            f"route_{gesture}",
            label=labels[self.routes[gesture]],
            sequence=default,
            bind=False,
            choices=self.CHOICES,
            trigger=f"K + {gesture}",
            protect="refuse",
            guard=guard,
            value_getter=lambda g=gesture: self.routes[g],
            on_rebind=lambda v, _s, g=gesture: self.routes.update({g: v}),
        )

    def tearDown(self):
        self.editor.close()
        for gesture in ("one", "two"):
            self.sb.unregister_command(f"route_{gesture}")
        super().tearDown()

    def _row(self, method):
        for r in range(self.editor.table.rowCount()):
            if self.editor._row_method(r) == method:
                return r
        self.fail(f"{method} row not found")

    def _shaded(self, row, col):
        return self.editor.table.item(row, col).background().style() != QtCore.Qt.NoBrush

    def test_a_cell_a_double_click_edits_is_a_darker_well(self):
        """Drawn as an input field is, never by graying text: the darker cells are
        the ones a double-click edits, a fixed cell keeps the table's color."""
        e = self.editor
        choice, command = self._row("route_one"), self._row("repeat_last_command")
        self.assertTrue(self._shaded(choice, e.COL_ACTION), "the choice is editable")
        self.assertFalse(self._shaded(choice, e.COL_SHORTCUT), "the trigger is fixed")
        self.assertTrue(self._shaded(command, e.COL_SHORTCUT), "its key is editable")
        self.assertFalse(self._shaded(command, e.COL_ACTION), "a command's action is fixed")

    def test_an_editable_choice_says_double_click_edits_it(self):
        r = self._row("route_one")
        tip = self.editor.table.item(r, self.editor.COL_ACTION).toolTip()
        self.assertIn("Double-click", tip)
        self.assertIn("K + one", tip, "the hover card names the trigger")
        self.assertNotIn("a#menu", tip, "the stored value is no shortcut")

    def test_the_row_shows_its_choice_and_its_trigger(self):
        r = self._row("route_one")
        self.assertEqual(self.editor.table.item(r, self.editor.COL_ACTION).text(), "Alpha Menu")
        self.assertEqual(self.editor.table.item(r, self.editor.COL_SHORTCUT).text(), "K + one")
        # The trigger is fixed; the choice is what a double-click edits.
        self.assertFalse(
            self.editor.table.item(r, self.editor.COL_SHORTCUT).flags() & QtCore.Qt.ItemIsEditable
        )
        self.assertTrue(
            self.editor.table.item(r, self.editor.COL_ACTION).flags() & QtCore.Qt.ItemIsEditable
        )

    def test_picking_a_choice_applies_it_and_offers_the_reset(self):
        self.editor._apply_choice(self._row("route_two"), "Gamma Menu")
        self.assertEqual(self.routes["two"], "c#menu")
        r = self._row("route_two")
        self.assertTrue(self.editor.table.item(r, self.editor.COL_RESET).data(self.editor._ACTION_ROLE))
        self.editor._on_action_cell_clicked(r, self.editor.COL_RESET)
        self.assertEqual(self.routes["two"], "b#menu")

    def test_a_guarded_choice_is_refused_with_its_reason(self):
        self.editor._apply_choice(self._row("route_one"), "Beta Menu")
        self.assertEqual(self.routes["one"], "a#menu")
        self.assertIn("Alpha needs a chord.", self.editor.footer.statusText())

    def _pick_in_the_list(self, method, label):
        """Pick *label* as a person does: the double-click's list, its own commit
        (which writes the pick into the cell before the editor hears of it)."""
        e = self.editor
        e.show()
        QtWidgets.QApplication.processEvents()
        e._open_choice(self._row(method), e.COL_ACTION)
        combo = e.table.findChild(QtWidgets.QComboBox)
        self.assertIsNotNone(combo, "the double-click opened the list")
        index = combo.findText(label)
        self.assertGreaterEqual(index, 0, f"{label} is in the list")
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        for _ in range(3):  # the delegate hands the pick over a tick later
            QtWidgets.QApplication.processEvents()

    def test_a_pick_in_the_list_applies_it(self):
        """The list writes the pick into the cell first: the editor still applies it."""
        self._pick_in_the_list("route_two", "Gamma Menu")
        self.assertEqual(self.routes["two"], "c#menu")
        r = self._row("route_two")
        self.assertEqual(self.editor.table.item(r, self.editor.COL_ACTION).text(), "Gamma Menu")

    def test_a_refused_pick_in_the_list_puts_the_row_back(self):
        self._pick_in_the_list("route_one", "Beta Menu")
        self.assertEqual(self.routes["one"], "a#menu")
        r = self._row("route_one")
        self.assertEqual(self.editor.table.item(r, self.editor.COL_ACTION).text(), "Alpha Menu")
        self.assertIn("Alpha needs a chord.", self.editor.footer.statusText())

    def test_repicking_the_current_choice_writes_nothing(self):
        from unittest import mock

        writes = []
        real = self.editor._set_binding
        with mock.patch.object(
            self.editor,
            "_set_binding",
            new=lambda *a, **k: writes.append(a) or real(*a, **k),
        ):
            self._pick_in_the_list("route_two", "Beta Menu")
        self.assertEqual(writes, [])
        self.assertEqual(self.routes["two"], "b#menu")

    def test_choice_rows_never_collide_with_keys(self):
        conflicts = self.editor._builtin_internal_collision_checker(
            "a#menu", "application", self.editor._COMMAND_UI, "repeat_last_command"
        )
        self.assertFalse(conflicts)

    def test_reset_all_orders_around_a_guard(self):
        # Swapped: Alpha only on "two"; resetting "two" first alone is refused,
        # so the reset retries it once "one" holds Alpha again.
        self.routes.update(one="b#menu", two="a#menu")
        self.editor.populate()
        from unittest import mock

        with mock.patch.object(self.editor, "_confirm", return_value=True):
            self.editor.reset_all_to_defaults()
        self.assertEqual(self.routes, {"one": "a#menu", "two": "b#menu"})


class TestEditorResetAll(_SwitchboardFixture):
    """Reset to Defaults in the header menu, scoped by its option-box toggle."""

    def setUp(self):
        super().setUp()
        self.sb.set_command_shortcut("reopen_last_ui", "F6", "application")
        self.sb.set_command_shortcut("repeat_last_command", "F7", "application")
        self.editor = ShortcutEditor(self.sb)
        self.editor.refresh_ui_list()
        self.editor.cmb_ui.setCurrentIndex(
            self.editor.cmb_ui.findText(self.editor._COMMANDS_LABEL)
        )
        self.editor.populate()

    def tearDown(self):
        self.editor._settings.remove("reset_scope")
        self.editor.le_filter.setText("")
        self.editor.close()
        super().tearDown()

    def _current(self, method):
        return {e["method"]: e for e in self.sb.get_command_registry()}[method][
            "current"
        ]

    def _reset(self):
        from unittest import mock

        with mock.patch.object(self.editor, "_confirm", return_value=True):
            self.editor.reset_all_to_defaults()

    def test_the_button_names_its_scope(self):
        self.editor._set_reset_scope("view")
        self.assertEqual(
            self.editor._btn_reset_all.text(),
            f"Reset {self.editor._COMMANDS_LABEL} to Defaults",
        )
        self.editor._set_reset_scope("shown")
        self.assertEqual(self.editor._btn_reset_all.text(), "Reset Shown Rows to Defaults")

    def test_shown_scope_resets_only_the_filtered_rows(self):
        self.editor._set_reset_scope("shown")
        self.editor.le_filter.setText("*Reopen*")
        self.editor._apply_filter()
        self._reset()
        self.assertEqual(self._current("reopen_last_ui"), "")
        self.assertEqual(self._current("repeat_last_command"), "F7")

    def test_view_scope_ignores_the_filter(self):
        self.editor._set_reset_scope("view")
        self.editor.le_filter.setText("*Reopen*")
        self.editor._apply_filter()
        self._reset()
        self.assertEqual(self._current("reopen_last_ui"), "")
        self.assertEqual(self._current("repeat_last_command"), "")

    def test_the_question_needs_no_switchboard(self):
        """An editor on a registry facade (a ShortcutManager's, the macro
        manager's) asks too: the facade has no ``confirm``."""
        import types
        from unittest import mock

        sb, self.editor.sb = self.editor.sb, types.SimpleNamespace(logger=self.editor.sb.logger)
        box = "uitk.widgets.editors.shortcut_editor.registry_editor.MessageBox"
        try:
            for answer, expected in (("Yes", True), ("No", False), (None, False)):
                with mock.patch(box) as made:
                    made.return_value.exec_.return_value = answer
                    self.assertIs(self.editor._confirm("Reset", "Reset every row?"), expected)
                    made.return_value.set_default_button.assert_called_once_with("No")
        finally:
            self.editor.sb = sb

    def test_declining_the_confirmation_changes_nothing(self):
        from unittest import mock

        self.editor._set_reset_scope("view")
        with mock.patch.object(self.editor, "_confirm", return_value=False):
            self.editor.reset_all_to_defaults()
        self.assertEqual(self._current("reopen_last_ui"), "F6")

    def test_a_binding_not_written_is_reported_not_counted(self):
        """A write that fails (its UI would not build) is named in the footer
        and left out of the count, never reported as reset."""
        from unittest import mock

        real = self.editor._set_binding

        def failing(ui_name, method, value, scope, force=False):
            if method == "repeat_last_command":
                return False
            return real(ui_name, method, value, scope, force)

        self.editor._set_reset_scope("view")
        with mock.patch.object(self.editor, "_set_binding", new=failing), mock.patch.object(
            self.editor, "_confirm", return_value=True
        ):
            done = self.editor.reset_all_to_defaults()
        self.assertEqual(done, 1)
        footer = self.editor.footer.statusText()
        self.assertIn("Reset 1 of 2", footer)
        self.assertIn("Repeat Last Command", footer)

    def test_the_scope_persists(self):
        self.editor._set_reset_scope("view")
        other = ShortcutEditor(self.sb)
        try:
            self.assertEqual(other._reset_scope, "view")
        finally:
            other.close()


if __name__ == "__main__":
    unittest.main()
