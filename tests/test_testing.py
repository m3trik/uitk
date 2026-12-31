# !/usr/bin/python
# coding=utf-8
"""Tests for :mod:`uitk.testing`: :meth:`TestSandbox.activated`, the reversible form.

:meth:`TestSandbox.activate` redirects the ``QSettings`` class, its default
format and ini paths and the presets root for the rest of the process. That
suits a test process, not a host that goes on after the run: mayatk's
in-session harness runs a suite inside the user's own Maya, which would then
keep its settings in a temp file deleted when it exits. ``activated()`` takes
every one of those down again on the way out.

Each case runs in a fresh interpreter: this one is sandboxed by the conftest,
and a block entered under standing guards leaves them standing. The probes
only construct a ``QSettings`` and ask its file name and format, which reads
and writes no store.
"""

import json
import subprocess
import sys

from conftest import PACKAGE_ROOT, BaseTestCase

#: Run first in a child that uses the stores for real: a folder stands in for the
#: person's, and no store of theirs is opened.
PERSON = """
import os, sys, tempfile
from qtpy import QtCore

home = tempfile.mkdtemp()
os.environ["UITK_PRESETS_ROOT"] = os.path.join(home, "presets")


class Persons(QtCore.QSettings):
    def __init__(self, *args, **kwargs):
        if len(args) > 1 and all(isinstance(arg, str) for arg in args[:2]):
            path = os.path.join(home, "-".join(args[:2]) + ".ini")
            args = path, QtCore.QSettings.IniFormat
        super().__init__(*args, **kwargs)


QtCore.QSettings = Persons
"""

#: Run in the child first: everything the sandbox changes, captured to compare.
PRELUDE = """
import json, os, sys
sys.path[:0] = [{pythontk!r}, {uitk!r}]
from qtpy import QtCore
import pythontk as ptk
from uitk.testing import TestSandbox


def ini_path(scope):
    probe = QtCore.QSettings(QtCore.QSettings.IniFormat, scope, "uitk_probe", "x")
    return probe.fileName()


def snapshot():
    return [
        QtCore.QSettings,
        QtCore.QSettings.defaultFormat(),
        ini_path(QtCore.QSettings.UserScope),
        ini_path(QtCore.QSettings.SystemScope),
        os.environ.get(ptk.UserConfig.CONFIG_ROOT_ENV_VAR),
        ptk.TestSandbox.is_active(),
    ]


def under(path, root):
    return os.path.normcase(os.path.abspath(path)).startswith(
        os.path.normcase(os.path.abspath(root))
    )


before = snapshot()
report = {{}}
"""


class TestActivated(BaseTestCase):
    """Every guard ``activated()`` puts up comes down on the way out."""

    def _child(self, body):
        """Run *body* after :data:`PRELUDE` in a fresh interpreter; return the
        ``report`` dict it prints as its last line."""
        mono = PACKAGE_ROOT.parent
        code = PRELUDE.format(pythontk=str(mono / "pythontk"), uitk=str(PACKAGE_ROOT))
        proc = subprocess.run(
            [sys.executable, "-c", code + body],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.splitlines()[-1])

    def test_every_guard_comes_off_on_exit(self):
        report = self._child(
            """
with TestSandbox.activated() as (qsettings_dir, presets_dir):
    store = QtCore.QSettings("uitk", "shared")
    report["redirected"] = store.format() == QtCore.QSettings.IniFormat and under(
        store.fileName(), qsettings_dir
    )
    report["presets"] = under(str(ptk.UserConfig.user_config_root()), presets_dir)
    report["active"] = TestSandbox.is_active()
    bound = QtCore.QSettings  # a module that bound the class by name
report["restored"] = snapshot() == before
report["inactive"] = not TestSandbox.is_active()
report["bound_class_is_real_again"] = (
    bound("uitk", "shared").format() == QtCore.QSettings("uitk", "shared").format()
)
report["dirs_gone"] = not (os.path.exists(qsettings_dir) or os.path.exists(presets_dir))
print(json.dumps(report))
"""
        )
        self.assertEqual(
            report,
            dict.fromkeys(
                ("redirected", "presets", "active", "restored", "inactive")
                + ("bound_class_is_real_again", "dirs_gone"),
                True,
            ),
        )

    def test_every_guard_comes_off_when_the_block_raises(self):
        report = self._child(
            """
try:
    with TestSandbox.activated():
        store = QtCore.QSettings("uitk", "shared")
        report["redirected"] = store.format() == QtCore.QSettings.IniFormat
        raise ValueError("a failing run")
except ValueError:
    report["raised"] = True
report["restored"] = snapshot() == before
report["inactive"] = not TestSandbox.is_active()
print(json.dumps(report))
"""
        )
        self.assertEqual(
            report,
            dict.fromkeys(("redirected", "raised", "restored", "inactive"), True),
        )

    def test_guards_standing_on_entry_stay_standing(self):
        """A block inside an ``activate()``'d process (a runner's child that
        imports a conftest) neither re-redirects nor takes anything down."""
        report = self._child(
            """
dirs = TestSandbox.activate()
standing = snapshot()
with TestSandbox.activated() as inner:
    report["same_dirs"] = inner == dirs
report["kept"] = snapshot() == standing
report["active"] = TestSandbox.is_active()
report["dirs_kept"] = all(os.path.isdir(d) for d in dirs)
print(json.dumps(report))
"""
        )
        self.assertEqual(
            report, dict.fromkeys(("same_dirs", "kept", "active", "dirs_kept"), True)
        )

    def test_a_detached_app_gets_the_developers_presets_root(self):
        """``ptk.TestSandbox.host_environ`` -- what ``AppLauncher.launch``
        hands a detached app -- puts the presets root back too: an app that
        outlives the run must not keep a throwaway store as its own."""
        report = self._child(
            """
name = ptk.UserConfig.CONFIG_ROOT_ENV_VAR
host = os.environ.get(name)
with TestSandbox.activated() as (_qsettings_dir, presets_dir):
    report["redirected"] = os.environ.get(name) == presets_dir
    report["host_root"] = TestSandbox.host_environ().get(name) == host
    with TestSandbox.user_config():  # the same variable, redirected again
        pass
    report["nested_kept"] = (
        os.environ.get(name) == presets_dir
        and TestSandbox.host_environ().get(name) == host
    )
report["cleared"] = TestSandbox.host_environ() is None
print(json.dumps(report))
"""
        )
        self.assertEqual(
            report,
            dict.fromkeys(("redirected", "host_root", "nested_kept", "cleared"), True),
        )

    def test_a_module_that_named_the_class_before_the_block(self):
        """``from qtpy.QtCore import QSettings`` keeps the class itself: a module so
        imported went on reading the person's store."""
        report = self._child(
            """
import types

named = sys.modules["named"] = types.ModuleType("named")
exec("from qtpy.QtCore import QSettings", vars(named))
with TestSandbox.activated() as (qsettings_dir, _presets_dir):
    report["redirected"] = under(named.QSettings("uitk", "shared").fileName(), qsettings_dir)
    late = sys.modules["late"] = types.ModuleType("late")
    exec("from qtpy.QtCore import QSettings", vars(late))
report["restored"] = named.QSettings is late.QSettings is before[0]
print(json.dumps(report))
"""
        )
        self.assertEqual(report, {"redirected": True, "restored": True})

    def test_what_a_class_keeps_of_a_store(self):
        """The theme, the icons and the names are each kept by a class once read.
        One read before the block wrote its next change to the person's store, and
        one read inside it was still what the person's session wore afterward."""
        report = self._child(
            PERSON
            + """
import shutil
from uitk.managers.icon_manager import IconManager
from uitk.themes.style_sheet import StyleSheet


def change(color, drawing, affix):
    StyleSheet.set_variable("ICON_COLOR", color)
    IconManager.icon_map.set("menu", drawing)
    ptk.NamingConvention.set("mesh", affix)


def worn():
    return [
        StyleSheet.export_overrides().get("light", {}).get("ICON_COLOR"),
        IconManager.icon_map.own().get("menu"),
        ptk.NamingConvention.affix("mesh"),
    ]


def stored():
    kept = []
    for folder, _dirs, names in sorted(os.walk(home)):
        for name in sorted(names):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                kept.append(f.read())
    return kept


change("#111111", "more", "_PERSON")
for app in ("GlobalStyle", "IconMap"):
    QtCore.QSettings("uitk", app).sync()
person = worn(), stored()
with TestSandbox.activated():
    report["starts"] = worn()
    change("#222222", "check", "_TEST")
    report["inside"] = worn()
report["kept"] = (worn(), stored()) == person and person[0]
change("#333333", "save", "_NEXT")
report["next"] = worn()
shutil.rmtree(home)
print(json.dumps(report))
"""
        )
        self.assertEqual(
            report,
            {
                "starts": [None, None, "_GEO"],
                "inside": ["#222222", "check", "_TEST"],
                "kept": ["#111111", "more", "_PERSON"],
                "next": ["#333333", "save", "_NEXT"],
            },
        )

    def test_an_import_opens_no_store(self):
        """One a module makes as it is imported is made before any sandbox is."""
        report = self._child(
            PERSON
            + """
import gc, pkgutil, shutil
import uitk
from uitk.managers.settings_manager import SettingsManager

for found in pkgutil.walk_packages(uitk.__path__, "uitk."):
    if found.name != "uitk.designer.register_uitk_widgets":  # Qt Designer's to run
        try:
            __import__(found.name)
        except ImportError:  # an optional library's
            pass
report["imported"] = len([name for name in sys.modules if name[:5] == "uitk."]) > 100
stores = [o for o in gc.get_objects() if type(o) is SettingsManager]
report["stores"] = [os.path.basename(store.settings.fileName()) for store in stores]
report["files"] = os.listdir(home)
shutil.rmtree(home)
print(json.dumps(report))
"""
        )
        self.assertEqual(report, {"imported": True, "stores": [], "files": []})
