# !/usr/bin/python
# coding=utf-8
import unittest
import os
import shutil
import sys
import tempfile
from types import ModuleType
from unittest.mock import MagicMock

from conftest import QtBaseTestCase
from qtpy import QtWidgets
from uitk.switchboard import Switchboard


class TestSwitchboardSources(QtBaseTestCase):
    """Tests for Switchboard source input handling."""

    def setUp(self):
        super().setUp()
        self.mock_app = MagicMock()
        self.mock_app.instance.return_value = self.mock_app

        # Create dummy file structure for testing
        self.base_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base_dir, ignore_errors=True)
        self.test_dir = os.path.join(self.base_dir, "temp_source_tests")
        os.makedirs(self.test_dir)

        # Create dummy UI file
        with open(os.path.join(self.test_dir, "test.ui"), "w") as f:
            f.write("<?xml version='1.0'?><ui version='4.0'></ui>")

        # Create dummy Python file
        with open(os.path.join(self.test_dir, "test_slots.py"), "w") as f:
            f.write("class TestSlots: pass")

    def test_single_string_path(self):
        """Test sources as single string paths."""
        sb = Switchboard(
            ui_source=self.test_dir,
            slot_source=self.test_dir,
            base_dir=None,  # Absolute paths used
        )

        self.assertTrue(len(sb.registry.containers) > 0)
        # Check if UI registry found the test.ui
        ui_files = [f.filename for f in sb.registry.ui_registry]
        self.assertIn("test", ui_files)

        # Check if Slots registry found test_slots.py class
        slot_classes = [c.classname for c in sb.registry.slot_registry]
        self.assertIn("TestSlots", slot_classes)

    def test_list_of_paths(self):
        """Test sources as list of paths."""
        sb = Switchboard(
            ui_source=[self.test_dir, self.test_dir],  # Duplicate just to test list
            base_dir=None,
        )
        self.assertTrue(len(sb.registry.ui_registry) >= 1)

    def test_a_relative_source_resolves_beside_the_calling_file(self):
        """Regression: the deprecation wrapper on ``Switchboard.__init__``
        (``ptk.Deprecation.parameter``) added pythontk's ``deprecation.py`` to
        the frame chain the default ``base_dir`` counts, so a relative
        ``ui_source`` -- every quickstart's ``"editor.ui"`` -- resolved under
        ``pythontk/core_utils`` and the app found no UI. Fixed: 2026-10-31."""
        import importlib.util

        caller = os.path.join(self.test_dir, "caller_app.py")
        with open(caller, "w") as f:
            f.write(
                "from uitk.switchboard import Switchboard\n\n"
                "def build():\n"
                "    return Switchboard(ui_source='test.ui')\n"
            )
        spec = importlib.util.spec_from_file_location("caller_app", caller)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        sb = module.build()

        paths = [os.path.normcase(e.filepath) for e in sb.registry.ui_registry]
        self.assertIn(
            os.path.normcase(os.path.join(self.test_dir, "test.ui")), paths
        )

    def test_a_slots_class_passed_in_is_registered_without_importing_its_file(self):
        """Regression: a class handed to ``slot_source`` was found again by
        scanning its file, which imported that file a second time (a loose one
        as ``<stem>_ptk_loader_<id>``): the registry held a copy that was not the
        class given, and the README quickstart (no ``__main__`` guard) re-ran
        itself, nested, until it crashed. Fixed: 2026-10-31."""
        import importlib.util

        runs = os.path.join(self.test_dir, "runs.txt")
        app = os.path.join(self.test_dir, "loose_app.py")
        with open(app, "w") as f:
            f.write(
                f"with open({runs!r}, 'a') as log:\n"
                "    log.write('run\\n')\n\n"
                "class LooseSlots:\n"
                "    def __init__(self, switchboard):\n"
                "        self.sb = switchboard\n"
            )
        spec = importlib.util.spec_from_file_location("loose_app", app)
        module = importlib.util.module_from_spec(spec)
        sys.modules["loose_app"] = module  # imported, as a script's __main__ is
        self.addCleanup(sys.modules.pop, "loose_app", None)
        spec.loader.exec_module(module)

        sb = Switchboard(slot_source=module.LooseSlots, base_dir=None)

        registered = sb.registry.slot_registry.get(
            classname="LooseSlots", return_field="classobj"
        )
        self.assertIs(registered, module.LooseSlots)
        with open(runs) as log:
            self.assertEqual(log.read().count("run"), 1, "the file was imported again")

    def test_tuple_of_paths(self):
        """Test sources as tuple of paths."""
        sb = Switchboard(ui_source=(self.test_dir,), base_dir=None)
        # Should contain 'test'
        self.assertEqual(sb.registry.ui_registry[0].filename, "test")

    def test_module_object(self):
        """Test sources as module objects."""
        # Create a dummy module
        mod = ModuleType("dummy_module")
        mod.__file__ = os.path.join(self.test_dir, "__init__.py")
        sys.modules["dummy_module"] = mod

        try:
            sb = Switchboard(ui_source=mod, base_dir=None)
            # Since mod.__file__ points to test_dir, it should scan test_dir
            self.assertEqual(sb.registry.ui_registry[0].filename, "test")
        finally:
            del sys.modules["dummy_module"]

    def test_list_of_mixed_types(self):
        """Test sources as list of mixed types (str and module)."""
        mod = ModuleType("dummy_module")
        mod.__file__ = os.path.join(self.test_dir, "__init__.py")

        sb = Switchboard(ui_source=[self.test_dir, mod], base_dir=None)
        # It should process both. Since they point to same dir, we might get dupes
        # FileRegistry logic might handle duplicates if configured,
        # but here we just check it doesn't crash
        self.assertTrue(len(sb.registry.ui_registry) >= 1)

    def test_none_sources(self):
        """Test None for sources."""
        sb = Switchboard(ui_source=None)
        self.assertEqual(len(sb.registry.ui_registry), 0)

    def test_base_dir_resolution(self):
        """Test relative path resolution using base_dir."""
        # Relative path
        rel_path = "temp_source_tests"
        sb = Switchboard(ui_source=rel_path, base_dir=self.base_dir)
        self.assertEqual(sb.registry.ui_registry[0].filename, "test")

    def test_modify_registry_post_init(self):
        """Test modifying sources after initialization."""
        sb = Switchboard(ui_source=None)

        # Verify empty
        self.assertEqual(len(sb.registry.ui_registry), 0)

        # Test the register method
        sb.register(ui_location=self.test_dir)

        # Verify updated
        self.assertTrue(
            len(sb.registry.ui_registry) > 0, "UI registry should not be empty"
        )
        self.assertIn("test", [f.filename for f in sb.registry.ui_registry])

    def test_register_leaves_out_the_excluded_files(self):
        """``exclude`` drops a file from every location the call registers: the
        .ui from ui_location, the module from slot_location."""
        for name in ("kept", "dropped"):
            with open(os.path.join(self.test_dir, f"{name}.ui"), "w") as f:
                f.write("<?xml version='1.0'?><ui version='4.0'></ui>")
            with open(os.path.join(self.test_dir, f"{name}.py"), "w") as f:
                f.write(f"class {name.title()}Slots: pass")
        sb = Switchboard(ui_source=None)

        sb.register(
            ui_location=self.test_dir, slot_location=self.test_dir, exclude=["dropped.*"]
        )

        uis = [f.filename for f in sb.registry.ui_registry]
        self.assertIn("kept", uis)
        self.assertNotIn("dropped", uis)
        classes = [row.classname for row in sb.registry.slot_registry]
        self.assertIn("KeptSlots", classes)
        self.assertNotIn("DroppedSlots", classes)

    def test_register_exclude_keeps_the_registrys_own_exclusions(self):
        """A slot scan still skips a compiled ``*_ui.py`` when ``exclude`` is given."""
        with open(os.path.join(self.test_dir, "panel_ui.py"), "w") as f:
            f.write("class Ui_Panel: pass")
        sb = Switchboard(ui_source=None)

        sb.register(slot_location=self.test_dir, exclude="nothing.*")

        classes = [row.classname for row in sb.registry.slot_registry]
        self.assertIn("TestSlots", classes)
        self.assertNotIn("Ui_Panel", classes)

    def test_register_icons(self):
        """Test registering icon locations."""
        sb = Switchboard(ui_source=None)

        # Create dummy icon
        with open(os.path.join(self.test_dir, "test_icon.png"), "w") as f:
            f.write("dummy")

        sb.register(icon_location=self.test_dir)

        # Verify
        self.assertTrue(len(sb.registry.icon_registry) > 0)
        filenames = [icon.filename for icon in sb.registry.icon_registry]
        self.assertIn("test_icon", filenames)


class TestCodeBuiltUi(QtBaseTestCase):
    """``Switchboard.register_ui``: a UI built in code resolves, wraps and binds
    as a ``.ui`` file does (2026-10-31)."""

    def setUp(self):
        super().setUp()
        import tempfile

        self.test_dir = tempfile.mkdtemp(prefix="uitk_code_built_")
        with open(os.path.join(self.test_dir, "tool_slots.py"), "w") as f:
            f.write(
                "class ToolSlots:\n"
                "    def __init__(self, switchboard):\n"
                "        self.sb = switchboard\n"
                "        self.calls = []\n\n"
                "    def b000(self, *args):\n"
                "        self.calls.append('b000')\n"
            )
        self.built = []

    def tearDown(self):
        import shutil

        shutil.rmtree(self.test_dir, ignore_errors=True)
        super().tearDown()

    def _build(self):
        from qtpy import QtWidgets

        widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(widget)
        button = QtWidgets.QPushButton("Go")
        button.setObjectName("b000")
        layout.addWidget(button)
        self.built.append(widget)
        return widget

    def test_a_registered_ui_builds_once_on_first_ask_and_binds_by_object_name(self):
        from qtpy import QtWidgets

        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        sb.register_ui("tool", self._build)
        self.assertTrue(sb.is_registered_ui("tool"))
        self.assertTrue(sb.ui_name_resolves("tool"))
        self.assertEqual(self.built, [], "built before anything asked for it")

        ui = sb.loaded_ui.tool
        self.assertIsInstance(ui, sb.registered_widgets.MainWindow)
        self.assertIs(sb.get_ui("tool"), ui)
        self.assertEqual(len(self.built), 1)

        ui.show()
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        ui.findChild(QtWidgets.QPushButton, "b000").click()
        self.assertEqual(sb.get_slots_instance(ui).calls, ["b000"])
        ui.close()

    def test_a_builder_that_returns_no_widget_is_named(self):
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        sb.register_ui("broken", lambda: "not a widget")
        with self.assertRaises(Exception) as raised:
            sb.get_ui("broken")
        self.assertIn("broken", str(raised.exception))

    def test_register_ui_refuses_a_non_callable(self):
        sb = Switchboard(base_dir=None)
        with self.assertRaises(TypeError):
            sb.register_ui("tool", "tool.ui")

    def test_a_ui_file_of_the_same_name_wins(self):
        with open(os.path.join(self.test_dir, "tool.ui"), "w") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n'
                ' <class>tool</class>\n <widget class="QWidget" name="tool"/>\n'
                " <resources/>\n <connections/>\n</ui>\n"
            )
        sb = Switchboard(ui_source=self.test_dir, slot_source=self.test_dir, base_dir=None)
        sb.register_ui("tool", self._build)
        self.assertEqual(sb.loaded_ui.tool.path and os.path.normcase(sb.loaded_ui.tool.path),
                         os.path.normcase(self.test_dir))
        self.assertEqual(self.built, [])
        self.assertEqual(sb.ui_names(), ["tool"], "a name in both is listed once")

    # Every name enumeration reads one list, files and builders alike (2026-11-01):
    # each used to read the file registry alone, so a UI built in code had no
    # relatives, no legal-name lookup, no browser row and no shortcut-editor entry.

    def _write_ui(self, name):
        with open(os.path.join(self.test_dir, f"{name}.ui"), "w") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n'
                f' <class>{name}</class>\n <widget class="QWidget" name="{name}"/>\n'
                " <resources/>\n <connections/>\n</ui>\n"
            )

    def test_ui_names_lists_the_files_then_the_uis_built_in_code(self):
        self._write_ui("alpha")
        sb = Switchboard(ui_source=self.test_dir, base_dir=None)
        sb.register_ui("beta#submenu", self._build)
        self.assertEqual(sb.ui_names(), ["alpha", "beta#submenu"])
        self.assertEqual(self.built, [], "listing never builds")

    def test_find_ui_filename_matches_a_ui_built_in_code(self):
        sb = Switchboard(base_dir=None)
        sb.register_ui("editor#submenu", self._build)
        self.assertEqual(
            sb.find_ui_filename("editor_submenu", unique_match=True), "editor#submenu"
        )
        self.assertEqual(sb.find_ui_filename("editor_submenu"), ["editor#submenu"])

    def test_a_ui_built_in_code_has_relatives(self):
        self._write_ui("main#startmenu")
        sb = Switchboard(ui_source=self.test_dir, base_dir=None)
        sb.register_ui("main#submenu", self._build)
        sb.register_ui("main#submenu#deep", self._build)
        self.assertEqual(
            sb.get_ui_relatives("main#submenu", upstream=True, exact=True, downstream=True),
            ["main#startmenu", "main#submenu#deep"],
        )
        self.assertEqual(self.built, [], "a name answer never builds")


class TestSlotsClassBringsItsWindow(QtBaseTestCase):
    """A Slots class that builds its own window (``UI_NAME`` + ``build_ui``) is
    registered with its source: no ``.ui`` file, no ``register_ui`` call. It is
    listed as a file's UI is: with the source's tags, its description and the
    widget names its layout declares, never built to find them (2026-12-23)."""

    LAYOUT = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n'
        ' <class>QtUi</class>\n <widget class="QMainWindow" name="QtUi">\n'
        '  <widget class="QWidget" name="central_widget">\n'
        '   <widget class="QPushButton" name="b000"/>\n'
        "  </widget>\n </widget>\n <resources/>\n <connections/>\n</ui>\n"
    )
    SLOTS = (
        "import os\n\n"
        "class ToolSlots:\n"
        "    UI_NAME = 'tool'\n"
        "    UI_DESCRIPTION = 'Does the thing.'\n"
        "    UI_LAYOUT = os.path.join(os.path.dirname(__file__), 'layouts', 'shared.ui')\n"
        "    built = []\n\n"
        "    def __init__(self, switchboard):\n"
        "        self.sb = switchboard\n\n"
        "    @classmethod\n"
        "    def build_ui(cls, sb):\n"
        "        cls.built.append(sb)\n"
        "        return sb.load_ui(cls.UI_LAYOUT)\n\n"
        "    def b000(self):\n"
        '        """Run it."""\n\n'
        "class ToolBase:\n"
        "    UI_NAME = ''\n\n"
        "    @classmethod\n"
        "    def build_ui(cls, sb):\n"
        "        raise AssertionError('a base class names no window')\n"
    )

    def setUp(self):
        super().setUp()
        import shutil
        import tempfile

        self.test_dir = tempfile.mkdtemp(prefix="uitk_slots_window_")
        self.addCleanup(shutil.rmtree, self.test_dir, ignore_errors=True)
        self._write("layouts/shared.ui", self.LAYOUT)
        self._write("tool.py", self.SLOTS)

    def _write(self, name, text):
        path = os.path.join(self.test_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def _slots(self, sb):
        return sb.find_slots_class("tool")

    def test_the_constructors_source_registers_it(self):
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        self.assertEqual(sb.ui_names(), ["tool"])
        self.assertEqual(self._slots(sb).built, [], "built before anything asked")

        ui = sb.loaded_ui.tool
        self.assertEqual(ui.objectName(), "tool")
        self.assertIs(sb.loaded_ui.tool, ui)
        self.assertEqual(self._slots(sb).built, [sb])
        self.assertIsInstance(sb.get_slots_instance(ui), self._slots(sb))

    def test_register_gives_it_the_locations_tags(self):
        """What keeps a tool panel open is its folder's tag, so a panel with no
        file in that folder takes the tag from the same call."""
        sb = Switchboard(base_dir=None)
        seen = []
        sb.on_ui_registered.connect(seen.append)
        sb.register(slot_location=self.test_dir, tags={"panel"})
        self.assertEqual(seen, ["tool"])
        self.assertIn("panel", sb.loaded_ui.tool.tags)

    def test_an_excluded_module_registers_nothing(self):
        sb = Switchboard(base_dir=None)
        sb.register(slot_location=self.test_dir, exclude=["tool.*"])
        self.assertEqual(sb.ui_names(), [])

    def test_a_second_registration_changes_nothing(self):
        sb = Switchboard(base_dir=None)
        sb.register(slot_location=self.test_dir, tags={"panel"})
        sb.register(slot_location=self.test_dir)
        self.assertEqual(sb.ui_names(), ["tool"])
        self.assertIn("panel", sb.loaded_ui.tool.tags)

    def test_tags_given_later_reach_it_too(self):
        """As they do a file's: a host may register the folder it was handed again,
        with the tags its panels need. Another folder's tags are not its own."""
        elsewhere = os.path.join(self.test_dir, "layouts")
        self._write("layouts/other.py", "class OtherSlots:\n    pass\n")
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        changed = []
        sb.on_handler_entries_changed.connect(changed.append)
        sb.register(slot_location=elsewhere, tags={"overlay"})
        self.assertEqual(changed, [])
        sb.register(slot_location=self.test_dir, tags={"panel"})
        self.assertEqual(changed, ["ui"], "a list of UIs shows its tags")
        (entry,) = [e for e in sb.handlers.ui.entries() if e.name == "tool"]
        self.assertEqual(entry.inherited_tags, frozenset({"panel"}))
        self.assertEqual(sb.loaded_ui.tool.tags, {"panel"})

    def test_a_handlers_source_tags_reach_it(self):
        from uitk import UiHandler

        for registered in (False, True):
            with self.subTest(registered_before=registered):
                source = self.test_dir if registered else None
                sb = Switchboard(slot_source=source, base_dir=None)
                # Its own instance, not the one this switchboard has already.
                key = (self.id(), registered)
                self.addCleanup(UiHandler.reset_instance, key)
                UiHandler(
                    singleton_key=key,
                    switchboard=sb,
                    ui_root=self.test_dir,
                    discover_slots=True,
                    source_tags={"panel"},
                )
                self.assertIn("panel", sb.loaded_ui.tool.tags)

    def test_a_module_that_cannot_be_imported_says_why(self):
        """No class, so no window: the name that finds neither must not read as a
        typing error."""
        self._write("tool.py", "import no_such_module_uitk\n\n" + self.SLOTS)
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        self.assertEqual(sb.ui_names(), [])
        for ask in (lambda: sb.loaded_ui.tool, lambda: sb.handlers.ui.get("tool")):
            with self.assertRaises(AttributeError) as caught:
                ask()
            said = str(caught.exception)
            self.assertIn("Slot class 'tool' not found", said)
            self.assertIn("tool.py", said)
            self.assertIn("ModuleNotFoundError: No module named 'no_such_module_uitk'", said)
        with self.assertRaises(AttributeError) as caught:
            sb.loaded_ui.typo
        self.assertNotIn("no_such_module_uitk", str(caught.exception))

        # Mended, and registered again: it opens.
        self._write("tool.py", self.SLOTS)
        sb.register(slot_location=self.test_dir)
        self.assertEqual(sb.loaded_ui.tool.objectName(), "tool")

    def test_a_ui_file_of_its_name_wins(self):
        self._write("tool.ui", self.LAYOUT)
        sb = Switchboard(
            ui_source=self.test_dir, slot_source=self.test_dir, base_dir=None
        )
        self.assertEqual(sb.ui_names(), ["tool"])
        sb.loaded_ui.tool
        self.assertEqual(self._slots(sb).built, [])

    def test_its_entry_reads_as_a_files_does(self):
        sb = Switchboard(base_dir=None)
        sb.register(slot_location=self.test_dir, tags={"panel"})
        (entry,) = [e for e in sb.handlers.ui.entries() if e.name == "tool"]
        self.assertEqual(entry.kind, "ui_built")
        self.assertEqual(entry.description, "Does the thing.")
        self.assertEqual(entry.inherited_tags, frozenset({"panel"}))
        self.assertIsNone(entry.file_tags, "no file of its own to write tags to")
        self.assertEqual(self._slots(sb).built, [], "listing never builds")

    def test_the_shortcut_editor_reads_its_layouts_widgets(self):
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        rows = {row["method"] for row in sb.get_static_shortcut_registry("tool")}
        self.assertEqual(rows, {"b000"})
        self.assertEqual(self._slots(sb).built, [], "reading never builds")

    def test_a_switchboard_of_one_panel_opens_it_as_the_current_ui(self):
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        self.assertEqual(sb.current_ui.objectName(), "tool")

    def test_the_one_ui_file_is_the_current_ui_beside_a_built_one(self):
        self._write("app/app.ui", self.LAYOUT)
        app = os.path.join(self.test_dir, "app")
        for source in (self.test_dir, None):
            with self.subTest(built_by="its Slots class" if source else "register_ui"):
                sb = Switchboard(ui_source=app, slot_source=source, base_dir=None)
                if not source:
                    sb.register_ui("tool", QtWidgets.QWidget)
                self.assertEqual(sb.ui_names(), ["app", "tool"])
                self.assertEqual(sb.current_ui.objectName(), "app")

    def test_its_layout_is_compiled_ahead_with_the_files(self):
        """Once, however many panels share it."""
        self._write("other.ui", self.LAYOUT)
        second = self.SLOTS.replace("ToolSlots", "TwinSlots").replace("'tool'", "'twin'")
        self._write("twin.py", second)
        sb = Switchboard(
            ui_source=self.test_dir, slot_source=self.test_dir, base_dir=None
        )
        self.assertEqual(sb.ui_names(), ["other", "tool", "twin"])
        self.assertEqual(
            [os.path.basename(path) for path in sb._ui_files()],
            ["other.ui", "shared.ui"],
        )

    def test_its_launch_code_registers_the_slots_class_alone(self):
        sb = Switchboard(slot_source=self.test_dir, base_dir=None)
        code = sb.handlers.ui.launch_code("tool")
        self.assertIn("slot_location=", code)
        self.assertNotIn("ui_location=", code)
        compile(code, "<launch_code>", "exec")
        sb.register_ui("loose", lambda: None)
        self.assertIsNone(
            sb.handlers.ui.launch_code("loose"), "a fresh session has no builder"
        )


if __name__ == "__main__":
    unittest.main()
