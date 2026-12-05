# !/usr/bin/python
# coding=utf-8
"""Unit tests for ``Tooltip.template_description``.

What a bridge panel logs when the user switches template. The Lua branch
serves two audiences out of ONE comment block -- the artist picking a preset
and whoever maintains the script -- so the split between them has to be
mechanical: the first paragraph is the artist's, everything after the first
empty ``--`` line is the maintainer's, and lines carrying a ``__TOKEN__``
placeholder are machine directives that belong to neither.

Pins the live report behind that: a rizom preset switch used to dump its
whole header -- measured-behavior notes, host-version constraints, the
``scope=__SCOPE__`` marker -- into the log panel.

The SHIPPED presets are guarded downstream, in mayatk's
``test_uv_rizom_bridge`` -- uitk is upstream of the DCC packages and must
not reach into them (it is also where the mayatk/blendertk twin check
already lives).
"""

import tempfile
import unittest
from pathlib import Path

from uitk.bridge.tooltip import Tooltip


class LuaTemplateDescriptionTest(unittest.TestCase):
    """The ``.lua`` branch: leading summary paragraph only."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)

    def _write(self, text: str) -> Path:
        path = self.root / "preset.lua"
        path.write_text(text, encoding="utf-8")
        return path

    def test_stops_at_the_first_paragraph_break(self):
        """Maintainer rationale below an empty ``--`` line is not user-facing."""
        path = self._write(
            "-- Repack existing UV islands into the target tile.\n"
            "-- Use when seams are already cut and unfolded.\n"
            "--\n"
            "-- Measured 2026-08-17 on 2020.1: the old inline pack was a NO-OP,\n"
            "-- so LayoutScalingMode 0/1/2 all saved byte-identical output.\n"
            "\n"
            "ZomPack({})\n"
        )
        self.assertEqual(
            Tooltip.template_description(path),
            "Repack existing UV islands into the target tile.\n"
            "Use when seams are already cut and unfolded.",
        )

    def test_skips_a_leading_separator(self):
        """A header that opens with ``--`` still yields its summary."""
        path = self._write("--\n-- The summary.\n--\n-- The rationale.\n")
        self.assertEqual(Tooltip.template_description(path), "The summary.")

    def test_drops_placeholder_directives(self):
        """``scope=__SCOPE__`` is aimed at referenced_keys, not at the artist."""
        path = self._write(
            "-- Send to RizomUV (one-way).\n"
            "-- Host-side export scope (echoed so the panel exposes the\n"
            "-- Scope combo): scope=__SCOPE__\n"
        )
        self.assertEqual(
            Tooltip.template_description(path),
            "Send to RizomUV (one-way).\n"
            "Host-side export scope (echoed so the panel exposes the",
        )

    def test_blank_line_and_code_still_end_the_block(self):
        path = self._write("-- Summary.\n\n-- Not part of it.\n")
        self.assertEqual(Tooltip.template_description(path), "Summary.")

        path = self._write("-- Summary.\nZomPack({})\n-- Not part of it.\n")
        self.assertEqual(Tooltip.template_description(path), "Summary.")

    def test_no_comment_block_is_none(self):
        self.assertIsNone(Tooltip.template_description(self._write("ZomPack({})\n")))
        self.assertIsNone(Tooltip.template_description(self.root / "missing.lua"))

    def test_a_template_saved_with_a_bom_keeps_its_description(self):
        """A UTF-8 BOM (Windows PowerShell 5.1 writes one) is not content: the
        ``.lua`` first line must still read as a comment, and the ``.py`` one
        must still parse."""
        lua = self.root / "bom.lua"
        lua.write_text("-- Pack the islands.\nZomPack({})\n", encoding="utf-8-sig")
        self.assertEqual(Tooltip.template_description(lua), "Pack the islands.")
        py = self.root / "bom.py"
        py.write_text('"""Bake the maps."""\n', encoding="utf-8-sig")
        self.assertEqual(Tooltip.template_description(py), "Bake the maps.")

    def test_a_template_saved_in_another_encoding_keeps_its_description(self):
        """One cp1252 letter never breaks the template switch: the letter
        alone reads as the replacement character."""
        lua = self.root / "cp1252.lua"
        lua.write_bytes(b"-- Pack the caf\xe9 islands.\nZomPack({})\n")
        self.assertEqual(Tooltip.template_description(lua), "Pack the caf� islands.")
        py = self.root / "cp1252.py"
        py.write_bytes(b'"""Bake the caf\xe9 maps."""\n')
        self.assertEqual(Tooltip.template_description(py), "Bake the caf� maps.")

    def test_a_template_saved_as_utf16_has_no_description(self):
        """A UTF-16 file reads as text full of null bytes, which ``ast.parse``
        raises on as ``ValueError`` before Python 3.12 (the hosts' Python): no
        description, never an error out of the template switch."""
        py = self.root / "u16.py"
        py.write_bytes('"""Bake the maps."""\n'.encode("utf-16"))
        self.assertIsNone(Tooltip.template_description(py))

    def test_unknown_extension_is_none(self):
        path = self.root / "preset.txt"
        path.write_text("-- Summary.\n", encoding="utf-8")
        self.assertIsNone(Tooltip.template_description(path))


class CSharpTemplateDescriptionTest(unittest.TestCase):
    """The ``.cs`` branch (Unity Scripts): the leading ``//`` summary, its
    declaration lines and row tokens dropped."""

    def test_the_summary_reads_without_its_directives(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SendToUnity.cs"
            path.write_text(
                "// Send to Unity: import the delivered model and place it in the open scene.\n"
                '// BRIDGE_MODES = ("send_to",)\n'
                '// SOURCES = ("scene", "file")\n'
                "// Rows: __ASSETS_SUBDIR__ __PLACE_IN_SCENE__\n"
                "//\n"
                "// Maintainer note: instances update themselves on reimport.\n"
                "using UnityEditor;\n",
                encoding="utf-8",
            )
            self.assertEqual(
                Tooltip.template_description(path),
                "Send to Unity: import the delivered model and place it in the open scene.",
            )


if __name__ == "__main__":
    unittest.main()
