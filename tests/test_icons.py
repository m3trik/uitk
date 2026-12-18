# !/usr/bin/python
# coding=utf-8
"""Invariants for the shipped SVG icon set (uitk/icons).

The set is drawn in one grammar, and these tests hold it:

- a 16x16 grid, a 1.5 px stroke with round ends, one placeholder color
  (#888888) that IconManager's colorize pipeline retints;
- two tones from that one tint: what carries the meaning draws at full
  strength, context (a table's rules, a document's lines, an off state's
  glyph under its slash) at ``opacity="0.45"``, the only opacity used;
- a name says the thing, then its state, and the state words are ``_off``,
  ``_filled`` and ``_open``: never ``_empty``, never an ``un`` prefix;
- one glyph, one name: no two files draw the same thing, but for the pairs
  ``SAME_GLYPH`` declares.

A product's own domain icons live with the product, in a folder it registers
(``IconManager.register_icon_dir``): uitk's set names no domain.

Run standalone: python -m tests.test_icons
"""

import re
import unittest
from pathlib import Path

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtGui, QtSvg  # noqa: E402

from uitk.managers.icon_manager import IconManager  # noqa: E402

ICON_DIR = Path(__file__).resolve().parent.parent / "uitk" / "icons"


class TheNamesAskedForExist(unittest.TestCase):
    """A name a widget asks for is a file in the set, and a name that is not one says so (2026-11-29: 41 names
    left the set with no alias, and a blank button was the only sign)."""

    def test_uitk_asks_only_for_icons_it_ships(self):
        import inspect

        from uitk.switchboard.control_groups import _ControlGroups
        from uitk.widgets.header import Header
        from uitk.widgets.optionBox.options.pin_values import PinValuesOption
        from uitk.widgets.separator import Separator

        names = {file.split(".svg")[0] for file, _handler in Header.button_definitions.values()}
        names |= {PinValuesOption.ICON, Separator.designer_spec["icon"]}
        defaults = inspect.signature(_ControlGroups.link_spinboxes).parameters
        names |= {defaults[key].default for key in ("icon", "icon_off")}
        missing = sorted(name for name in names if not (ICON_DIR / f"{name}.svg").is_file())
        self.assertEqual(missing, [])

    def test_a_name_with_no_file_is_logged_once(self):
        IconManager._warned_names.discard("no_such_icon_name")
        with self.assertLogs("uitk.managers.icon_manager", "WARNING") as logged:
            IconManager.get("no_such_icon_name", size=(16, 16))
            IconManager.get("no_such_icon_name", size=(20, 20))
        self.assertEqual(len(logged.output), 1, logged.output)
        self.assertIn("no_such_icon_name", logged.output[0])


class AGlyphFitsAtEveryScale(unittest.TestCase):
    """An icon draws whole on a screen scaled above 100%, as at 100%."""

    def test_a_scaled_pixmap_holds_the_whole_glyph(self):
        """Bug (2026-12-14): the pixmap for a screen scaled above 100% drew the
        SVG at its physical size on a painter the pixel ratio already scales,
        so the glyph came out that much larger and cropped (Blender and the
        standalone apps scale with the monitor; Maya draws at 1)."""
        from unittest import mock

        svg = (ICON_DIR / "pin.svg").read_text(encoding="utf-8")

        def ink(ratio):
            """The glyph's ink box at *ratio*, in logical pixels."""
            with mock.patch.object(
                IconManager,
                "_get_device_pixel_ratio",
                new=classmethod(lambda cls: ratio),
            ):
                icon = IconManager._create_icon_from_svg(svg, (16, 16), False)
            image = icon.pixmap(QtCore.QSize(16, 16), ratio).toImage()
            points = [
                (x, y)
                for y in range(image.height())
                for x in range(image.width())
                if image.pixelColor(x, y).alpha() > 40
            ]
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            return [v / ratio for v in (min(xs), min(ys), max(xs) + 1, max(ys) + 1)]

        at_one = ink(1.0)
        for ratio in (1.5, 2.0):
            edges = zip("left top right bottom".split(), ink(ratio), at_one)
            for edge, scaled, plain in edges:
                self.assertAlmostEqual(
                    scaled, plain, delta=1, msg=f"{edge} at {ratio}x"
                )


PLACEHOLDER = "#888888"
#: The second tone: the one opacity an icon's context draws at.
SECOND_TONE = "0.45"
#: Names that draw one glyph on purpose: a family keeps its prefix whole.
SAME_GLYPH = [{"play", "transport_play_forward"}]


def _render(svg_text: str, scale: int = 4):
    """Rasterize SVG text at 16*scale px; return (QImage, ink_bbox|None)."""
    size = 16 * scale
    renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg_text.encode("utf-8")))
    if not renderer.isValid():
        return None, None
    img = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32)
    img.fill(0)
    painter = QtGui.QPainter(img)
    renderer.render(painter, QtCore.QRectF(0, 0, size, size))
    painter.end()
    xs, ys = [], []
    for y in range(size):
        for x in range(size):
            if (img.pixel(x, y) >> 24) & 0xFF > 8:
                xs.append(x)
                ys.append(y)
    if not xs:
        return img, None
    return img, (min(xs), min(ys), max(xs), max(ys))


class TestIconAssets(QtBaseTestCase):
    """Whole-set invariants; failures name the offending icon."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.svgs = {
            p.stem: p.read_text(encoding="utf-8")
            for p in sorted(ICON_DIR.glob("*.svg"))
        }

    def test_set_is_nonempty(self):
        self.assertGreater(len(self.svgs), 100)

    def test_all_icons_declare_16x16_viewbox(self):
        bad = [
            name
            for name, text in self.svgs.items()
            if 'viewBox="0 0 16 16"' not in text
        ]
        self.assertEqual(bad, [], f"icons without a 16x16 viewBox: {bad}")

    def test_all_icons_render_non_blank(self):
        blank = []
        for name, text in self.svgs.items():
            _, bbox = _render(text)
            if bbox is None:
                blank.append(name)
        self.assertEqual(blank, [], f"icons that render blank/invalid: {blank}")

    def test_icons_use_only_the_placeholder_color(self):
        """Colorize replaces fill/stroke wholesale; a stray literal color would
        survive some paths and break dark/light retinting."""
        bad = []
        for name, text in self.svgs.items():
            colors = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}", text)}
            if colors - {PLACEHOLDER}:
                bad.append((name, sorted(colors - {PLACEHOLDER})))
        self.assertEqual(bad, [], f"non-placeholder colors found: {bad}")

    def test_colorize_pipeline_retints_every_icon(self):
        target = "#12ab34"
        stubborn = []
        for name, text in self.svgs.items():
            recolored = IconManager._colorize_svg(text, target)
            if PLACEHOLDER in recolored or target not in recolored:
                stubborn.append(name)
        self.assertEqual(stubborn, [], f"icons the theme pipeline can't retint: {stubborn}")

    def test_ink_stays_inside_safe_margins(self):
        """Out-of-viewBox geometry clips silently (the old redo.svg bug)."""
        scale = 4
        bad = []
        for name, text in self.svgs.items():
            _, bbox = _render(text, scale)
            if bbox is None:
                continue  # covered by the non-blank test
            lo = min(bbox[0], bbox[1]) / scale
            hi = (max(bbox[2], bbox[3]) + 1) / scale
            if lo < 0.2 or hi > 15.8:
                bad.append(f"{name} [{lo:.2f}..{hi:.2f}]")
        self.assertEqual(bad, [], f"ink outside safe margins: {bad}")

    def test_the_second_tone_is_one_opacity(self):
        """Two tones, never three: every opacity an icon states is the one."""
        bad = []
        for name, text in self.svgs.items():
            values = set(re.findall(r'opacity="([^"]*)"', text))
            if values - {SECOND_TONE}:
                bad.append((name, sorted(values)))
        self.assertEqual(bad, [], f"opacities other than {SECOND_TONE}: {bad}")

    def test_the_second_tone_survives_the_colorize_pipeline(self):
        text = self.svgs["eye_off"]
        self.assertIn(f'opacity="{SECOND_TONE}"', text)
        self.assertIn(f'opacity="{SECOND_TONE}"', IconManager._colorize_svg(text, "#12ab34"))

    def test_a_state_is_named_off_filled_or_open(self):
        """``_empty`` and an ``un`` prefix said what ``_off`` and ``_open`` say; so would any other state word."""
        names = set(self.svgs)
        other_states = {"empty", "on", "closed", "full", "solid", "outline", "active", "inactive", "enabled", "disabled"}
        bad = sorted(
            n
            for n in names
            if n.rsplit("_", 1)[-1] in other_states and "_" in n or (n.startswith("un") and n[2:] in names)
        )
        self.assertEqual(bad, [], f"state names outside _off / _filled / _open: {bad}")

    def test_no_two_names_draw_one_glyph(self):
        by_drawing = {}
        for name, text in self.svgs.items():
            by_drawing.setdefault(re.sub(r"\s+", " ", text).strip(), set()).add(name)
        twice = [names for names in by_drawing.values() if len(names) > 1 and names not in SAME_GLYPH]
        self.assertEqual(twice, [], f"one glyph under two names: {twice}")

    def test_the_set_names_no_domain(self):
        """A product's domain icons live in the folder the product registers."""
        mesh = {"angle", "border", "edge_loop", "edge_ring", "shell", "uv_edge_loop"}
        self.assertEqual(sorted(mesh & set(self.svgs)), [])


if __name__ == "__main__":
    unittest.main()
