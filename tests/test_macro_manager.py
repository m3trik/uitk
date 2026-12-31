# !/usr/bin/python
# coding=utf-8
"""``uitk.managers.macro_manager``: commands bound to an application's own hotkeys.

The manager is one class for every application; a host adapter registers the hotkeys. The
tests drive it over the in-memory adapter and over one that records what it was asked.

Run standalone: python -m tests.test_macro_manager
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from conftest import PACKAGE_ROOT, BaseTestCase, QtBaseTestCase
from qtpy import QtWidgets

from uitk.managers.macro_manager import MacroHost, MacroManagerBase, PureMacroHost
from uitk.widgets.editors.shortcut_editor import MacroEditorHost, MacroEditorMixin


class DisplayMacros:
    """What the display commands share."""

    @staticmethod
    def m_grid():
        """Show the grid.

        In the viewport:
            every one.
        """

    @classmethod
    def m_frame(cls):
        """Frame the selection."""

    m_not_a_command = 3


class UiMacros:
    def m_toggle_UV_panels(self):
        pass

    def helper(self):
        """No macro: it lacks the prefix."""


class RecordingHost:
    """An application whose hotkeys add up: a key runs one macro, and a macro bound to a
    second key keeps the first. ``live`` tells one key of a macro, its oldest. The order of
    what it is asked to change is in ``calls``."""

    def __init__(self, **bound):
        self.bound = {key: name for name, (key, _cat) in bound.items() if key}
        self.cats = {name: cat for name, (_key, cat) in bound.items()}
        self.calls = []

    def live(self, names):
        keys = {name: key for key, name in reversed(self.bound.items())}
        return {n: {"key": keys.get(n), "cat": self.cats.get(n)} for n in names}

    def holds(self, name, key):
        return self.bound.get(key) == name

    def bind(self, owner, name, key, cat=None, ann=None):
        self.calls.append(("bind", name, key, cat))
        if key == "bad":
            raise RuntimeError("no such key")
        if not self.holds(name, key):
            self.bound.pop(key, None)  # a key taken over is the new macro's latest
            self.bound[key] = name
        self.cats[name] = cat

    def release(self, name, key=None):
        self.calls.append(("release", name, key))
        self.bound.pop(key or self.live([name])[name]["key"], None)

    def persist(self):
        self.calls.append(("persist",))

    def key_id(self, key):
        return key.lower()


class _MacroCase(BaseTestCase):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(prefix="uitk_macros_")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "user"
        store = mock.patch.dict(os.environ, UITK_PRESETS_ROOT=str(self.root))
        store.start()
        self.addCleanup(store.stop)
        self.shipped = Path(self._tmp.name) / "shipped"
        self.shipped.mkdir()
        (self.shipped / "default.json").write_text('{"_meta": {"version": 1}}')

    def macros(self, host=None, **bound):
        """A fresh ``Macros``, as a host library builds one, over *host*."""

        class Macros(MacroManagerBase, MacroEditorMixin, DisplayMacros, UiMacros):
            HOST = host or RecordingHost(**bound)
            PRESET_PACKAGE = "testpkg"
            PRESETS_DIR = str(self.shipped)

        return Macros


class TestWhatThereIs(_MacroCase):
    """The macros a class holds, read from the class alone."""

    def test_every_prefixed_callable_with_the_first_line_of_its_docs(self):
        self.assertEqual(
            self.macros().list_available_macros(),
            {
                "m_frame": "Frame the selection.",
                "m_grid": "Show the grid.",
                "m_toggle_UV_panels": "",
            },
        )

    def test_a_category_is_the_class_that_defines_the_macro(self):
        macros = self.macros()
        self.assertEqual(macros.macro_category("m_grid"), "Display")
        self.assertEqual(macros.macro_category("m_toggle_UV_panels"), "UI")
        self.assertEqual(macros.macro_category("m_nope"), "")
        self.assertEqual(macros.list_categories(), ["Display", "UI"])

    def test_the_label_keeps_an_acronym(self):
        self.assertEqual(
            self.macros().macro_label("m_toggle_UV_panels"), "Toggle UV Panels"
        )

    def test_the_help_is_the_whole_docstring(self):
        macros = self.macros()
        self.assertEqual(
            macros.macro_help("m_grid"),
            "Show the grid.\n\nIn the viewport:\n    every one.",
        )
        self.assertEqual(macros.macro_help("m_toggle_UV_panels"), "")
        self.assertEqual(macros.macro_help("m_nope"), "")

    def test_a_spec_string_becomes_a_call(self):
        got = self.macros().call_with_input(
            lambda *args, **kwargs: (args, kwargs), "m_grid, 1, key=ctl+g, cat = A b"
        )
        self.assertEqual(got, (("m_grid", "1"), {"key": "ctl+g", "cat": "A b"}))


class TestBindings(_MacroCase):
    """A binding set against what the application holds."""

    def test_a_macro_the_application_does_not_know_has_its_own_category(self):
        macros = self.macros(m_grid=("ctl+g", ""), m_frame=("", "Mine"))
        self.assertEqual(
            macros.get_current_bindings(),
            {
                "m_frame": {"key": "", "cat": "Mine"},
                "m_grid": {"key": "ctl+g", "cat": "Display"},
                "m_toggle_UV_panels": {"key": "", "cat": "UI"},
            },
        )

    def test_only_a_difference_is_applied_and_kept(self):
        macros = self.macros(m_grid=("ctl+g", "Display"))
        macros.apply_bindings(
            {
                "m_grid": {"key": "ctl+g", "cat": "Display"},
                "m_frame": {"key": "", "cat": ""},
                "_note": "not a binding",
            }
        )
        self.assertEqual(macros.HOST.calls, [])
        macros.apply_bindings({"m_grid": {"key": "ctl+g", "cat": "Other"}})
        self.assertEqual(
            macros.HOST.calls, [("bind", "m_grid", "ctl+g", "Other"), ("persist",)]
        )

    def test_a_rebind_releases_the_old_key_first(self):
        macros = self.macros(m_grid=("ctl+g", "Display"))
        macros.apply_bindings({"m_grid": {"key": "F2", "cat": "Display"}})
        self.assertEqual(
            macros.HOST.calls,
            [
                ("release", "m_grid", "ctl+g"),
                ("bind", "m_grid", "F2", "Display"),
                ("persist",),
            ],
        )
        self.assertEqual(macros.HOST.bound, {"F2": "m_grid"})

    def test_a_key_beside_the_one_shown_is_not_bound_again(self):
        """``live`` tells one key of a macro on several; ``holds`` is asked of the preset's."""
        macros = self.macros(m_grid=("F1", "Display"))
        macros.set_macro("m_grid", "F2", "Display")
        self.assertEqual(macros.get_current_bindings()["m_grid"]["key"], "F1")
        self.assertTrue(macros.HOST.holds("m_grid", "F2"))
        macros.HOST.calls.clear()
        macros.apply_bindings({"m_grid": {"key": "F2", "cat": "Display"}})
        self.assertEqual(macros.HOST.calls, [])
        self.assertEqual(macros.HOST.bound, {"F1": "m_grid", "F2": "m_grid"})

    def test_two_macros_trade_keys(self):
        macros = self.macros(m_grid=("F1", "Display"), m_frame=("F2", "Display"))
        macros.apply_bindings({"m_grid": {"key": "F2"}, "m_frame": {"key": "F1"}})
        self.assertNotIn("release", [call[0] for call in macros.HOST.calls])
        self.assertEqual(macros.HOST.bound, {"F2": "m_grid", "F1": "m_frame"})

    def test_an_empty_key_clears(self):
        macros = self.macros(m_grid=("ctl+g", "Display"))
        macros.apply_bindings({"m_grid": {"key": "", "cat": "Display"}})
        self.assertEqual(macros.HOST.calls, [("release", "m_grid", None), ("persist",)])

    def test_one_bad_key_does_not_stop_the_rest(self):
        macros = self.macros()
        macros.apply_bindings({"m_frame": {"key": "bad"}, "m_grid": {"key": "g"}})
        self.assertEqual(macros.get_current_bindings()["m_grid"]["key"], "g")

    def test_a_conflict_is_a_key_the_application_takes_for_the_same(self):
        class ExactHost(PureMacroHost):
            def key_id(self, key):
                return key

        bindings = {
            "m_grid": {"key": "sht+ctl+Up"},
            "m_frame": {"key": "ctl+sht+up"},
            "m_none": {"key": ""},
            "_note": None,
        }
        self.assertEqual(
            self.macros().find_conflicts(bindings),
            {"ctl+sht+up": ["m_grid", "m_frame"]},
        )
        self.assertEqual(self.macros(ExactHost()).find_conflicts(bindings), {})

    def test_the_hosts_own_options_reach_it(self):
        class Host(PureMacroHost):
            def bind(self, owner, name, key, cat=None, ann=None, keep=False):
                return owner, name, key, cat, ann, keep

        macros = self.macros(Host())
        self.assertEqual(
            macros.set_macro("m_grid", "g", "Display", "Text", keep=True),
            (macros, "m_grid", "g", "Display", "Text", True),
        )

    def test_the_adapters_meet_the_protocol(self):
        self.assertIsInstance(PureMacroHost(), MacroHost)
        self.assertIsInstance(MacroManagerBase.HOST, MacroHost)
        self.assertIsInstance(RecordingHost(), MacroHost)

    def test_with_no_application_the_hotkeys_are_kept_in_memory(self):
        macros = self.macros(PureMacroHost())
        macros.apply_bindings({"m_grid": {"key": "g"}, "m_frame": {"key": "f"}})
        macros.apply_bindings({"m_grid": {"key": "F2", "cat": "Mine"}})
        macros.clear_hotkey("m_frame")
        macros.set_macro("m_grid", "F2", "Mine", default=True)  # an application's own option
        self.assertEqual(
            macros.export_bindings(), {"m_grid": {"key": "F2", "cat": "Mine"}}
        )


class TestPresets(_MacroCase):
    """Saved binding sets: a published file format."""

    #: Byte for byte what the host libraries wrote before the manager was shared.
    SAVED = (
        '{\n    "_meta": {\n        "version": 1\n    },\n'
        '    "m_frame": {\n        "key": "",\n        "cat": "Mine"\n    },\n'
        '    "m_grid": {\n        "key": "ctl+g",\n        "cat": "Display"\n    }\n}'
    )
    BINDINGS = {
        "m_grid": {"key": "ctl+g", "cat": "Display"},
        "m_frame": {"key": "", "cat": "Mine"},
    }

    def test_a_preset_the_released_version_saved_loads_and_applies(self):
        folder = self.root / "testpkg" / "macro_manager"
        folder.mkdir(parents=True)
        (folder / "Mine.json").write_text(self.SAVED, encoding="utf-8")
        (folder / ".active").write_text('{"name": "Mine"}', encoding="utf-8")
        macros = self.macros()
        self.assertEqual(macros.list_presets(), ["Mine", "default"])
        self.assertEqual(macros.get_active_preset(), "Mine")
        self.assertEqual(macros.load_preset("Mine"), self.BINDINGS)
        macros.apply_saved_macros()
        self.assertEqual(
            macros.get_current_bindings()["m_grid"], self.BINDINGS["m_grid"]
        )

    def test_a_preset_is_saved_as_the_released_version_wrote_it(self):
        macros = self.macros(m_grid=("ctl+g", "Display"), m_frame=("", "Mine"))
        path = Path(macros.save_preset("Mine", macros.export_bindings()))
        self.assertEqual(path, self.root / "testpkg" / "macro_manager" / "Mine.json")
        self.assertEqual(path.read_text(encoding="utf-8"), self.SAVED)
        self.assertEqual(macros.get_active_preset(), "Mine")

    def test_with_none_given_every_macro_is_saved(self):
        macros = self.macros(m_grid=("ctl+g", ""))
        macros.save_preset("All")
        self.assertEqual(macros.load_preset("All"), macros.get_current_bindings())

    def test_which_preset_is_applied(self):
        (self.shipped / "default.json").write_text('{"m_frame": {"key": "f"}}')
        macros = self.macros()
        macros.save_preset("Mine", self.BINDINGS)
        broken = Path(macros.save_preset("Broken", self.BINDINGS))
        broken.write_text("{broken", encoding="utf-8")

        def applied(name=None, active=None):
            macros.HOST.bound.clear()
            macros.set_active_preset(active)
            macros.apply_saved_macros(name)
            return macros.HOST.bound

        shipped, mine = {"f": "m_frame"}, {"ctl+g": "m_grid"}
        self.assertEqual(applied(), shipped, "none was chosen")
        self.assertEqual(applied(active="Mine"), mine)
        self.assertEqual(applied("Mine"), mine)
        self.assertEqual(macros.get_active_preset(), "Mine")
        for name in ("nope", "Broken"):
            with self.subTest(name):
                self.assertEqual(applied(name), shipped)
                self.assertEqual(applied(active=name), shipped)

    def test_without_a_shipped_preset_nothing_is_applied(self):
        """Missing or broken on disk: a launch goes on, and the editor has no defaults."""
        default = self.shipped / "default.json"
        for spoil in (default.unlink, lambda: default.write_text("{broken")):
            spoil()
            macros = self.macros(m_grid=("ctl+g", "Display"))
            macros.apply_saved_macros()
            self.assertEqual(macros.HOST.calls, [])
            grid = macros.get_editor_registry("Display")[1]
            self.assertEqual((grid["current"], grid["default"]), ("Ctrl+G", ""))

    def test_a_shipped_preset_stays(self):
        macros = self.macros()
        macros.save_preset("Mine", self.BINDINGS)
        self.assertTrue(macros.delete_preset("Mine"))
        self.assertFalse(macros.delete_preset("default"))
        self.assertEqual(macros.list_presets(), ["default"])


class TestEditorEdits(_MacroCase):
    """What the shortcut editor asks of the manager, as plain data."""

    def test_a_group_lists_its_macros(self):
        (self.shipped / "default.json").write_text('{"m_grid": {"key": "sht+g"}}')
        macros = self.macros(m_grid=("ctl+g", ""), m_frame=("", "Mine"))
        self.assertEqual(macros.editor_categories(), ["Display", "Mine", "UI"])
        self.assertEqual(
            macros.get_editor_registry("Display"),
            [
                {
                    "method": "m_grid",
                    "name": "Grid",
                    "doc": "Show the grid.",
                    "current": "Ctrl+G",
                    "default": "Shift+G",
                    "current_scope": "application",
                    "default_scope": "application",
                    "scope_editable": False,
                }
            ],
        )

    def test_a_captured_key_replaces_the_old_one_and_keeps_the_category(self):
        macros = self.macros(m_grid=("ctl+g", "Mine"))
        macros.apply_editor_binding("m_grid", "Ctrl+J")
        macros.apply_editor_binding("m_grid", "Ctrl+J")  # the same again
        macros.apply_editor_binding("m_grid", "")
        self.assertEqual(
            macros.HOST.calls,
            [
                ("release", "m_grid", "ctl+g"),
                ("bind", "m_grid", "ctl+j", "Mine"),
                ("bind", "m_grid", "ctl+j", "Mine"),
                ("release", "m_grid", "ctl+j"),
            ],
        )

    def test_loading_a_set_lets_go_of_the_keys_it_leaves_out(self):
        macros = self.macros(m_grid=("ctl+g", ""), m_frame=("f", ""))
        self.assertEqual(macros.import_bindings({"m_frame": {"key": "f"}}), 1)
        self.assertEqual(macros.HOST.calls, [("release", "m_grid", "ctl+g")])
        self.assertEqual(macros.import_bindings(None), 0)
        self.assertEqual(macros.HOST.bound, {})


class TestNoQt(BaseTestCase):
    def test_the_module_loads_without_qt(self):
        """An application's background process, which has no Qt, builds its macros too."""
        code = (
            "import sys; sys.modules.update(qtpy=None, PySide6=None); "
            "from uitk.managers.macro_manager import MacroManagerBase as M; "
            "from uitk.widgets.editors.shortcut_editor import MacroEditorMixin as E; "
            "print(type('Macros', (M, E), {}).list_available_macros())"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(PACKAGE_ROOT), *sys.path])
        run = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, env=env
        )
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "{}"), run.stderr)


class TestEditorWindow(_MacroCase, QtBaseTestCase):
    """``show_editor``: the shortcut editor over the manager."""

    def open(self, macros):
        """The editor over *macros*, its settings apart, and the window it was given."""
        macros.EDITOR_NAMESPACE = "test_macro_editor"
        window = self.track_widget(QtWidgets.QWidget())
        return self.track_widget(macros.show_editor(parent=window)), window

    def test_the_hosts_window_and_collision_check_reach_the_editor(self):
        asked = []

        class Host(RecordingHost):
            def editor_options(self, owner, parent):
                asked.append((owner, parent))
                return {"parent": own, "collision_checker": lambda *args: []}

        own = self.track_widget(QtWidgets.QWidget())
        macros = self.macros(Host())
        self.assertIsInstance(macros.HOST, MacroEditorHost)
        editor, window = self.open(macros)
        self.assertEqual(asked, [(macros, window)])
        self.assertIs(editor.parent(), own)
        self.assertEqual(len(editor._collision_checkers), 2)

    def test_a_host_with_nothing_to_add_opens_it_too(self):
        macros = self.macros()
        self.assertNotIsInstance(macros.HOST, MacroEditorHost)
        editor, window = self.open(macros)
        self.assertIs(editor.parent(), window)
        self.assertEqual(len(editor._collision_checkers), 1)
        self.assertEqual(editor.windowTitle(), "Macro Manager")
        self.assertEqual(editor.sb.settings.namespace, "test_macro_editor")
        self.assertTrue(editor.table.isColumnHidden(editor.COL_SCOPE))
        self.assertIn(os.path.join("testpkg", "macro_manager"), str(editor.preset_dir))
        self.assertIs(macros.show_editor(parent=window), editor)

    def test_the_editor_works_on_the_macros(self):
        """What it lists, and an edit, a saved preset and a loaded one, reach the host."""
        macros = self.macros(m_grid=("ctl+g", "Display"))
        editor, _window = self.open(macros)
        combo = editor.cmb_ui
        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["Display", "UI"]
        )
        self.assertEqual(
            [entry["method"] for entry in editor.sb.get_shortcut_registry("Display")],
            ["m_frame", "m_grid"],
        )
        self.assertTrue(
            editor._set_binding("Display", "m_grid", "Ctrl+J", "application")
        )
        self.assertEqual(macros.HOST.bound, {"ctl+j": "m_grid"})
        self.assertEqual(
            editor.export_preset_data(), {"m_grid": {"key": "ctl+j", "cat": "Display"}}
        )
        editor.import_preset_data({"m_frame": {"key": "f", "cat": "Display"}})
        self.assertEqual(macros.HOST.bound, {"f": "m_frame"})


if __name__ == "__main__":
    unittest.main()
