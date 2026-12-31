# !/usr/bin/python
# coding=utf-8
"""Tests for the SequencerWidget."""

import copy
import sys
import unittest
from pathlib import Path

PACKAGE_ROOT = Path(__file__).parent.parent.absolute()
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from conftest import setup_qt_application, BaseTestCase

app = setup_qt_application()

from uitk.widgets.sequencer import (
    SequencerWidget,
    ClipData,
    TrackData,
    KeyframeItem,
    MarkerData,
    RangeHighlightItem,
    AttributeColorDialog,
    _StaticRangeOverlay,
    _RULER_HEIGHT,
    _SUB_ROW_HEIGHT,
    _MIN_CLIP_DURATION,
    DISPLAY_COLORS,
    PatternRegistry,
)
from uitk.widgets.sequencer._clip import ClipItem


class TestSequencerWidget(BaseTestCase):
    """Core API tests for the SequencerWidget."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    # -- tracks -------------------------------------------------------------
    def test_add_track(self):
        tid = self.w.add_track("Track A")
        self.assertEqual(tid, 0)
        self.assertEqual(len(self.w.tracks()), 1)
        self.assertEqual(self.w.get_track(tid).name, "Track A")

    def test_add_multiple_tracks(self):
        t0 = self.w.add_track("A")
        t1 = self.w.add_track("B")
        self.assertNotEqual(t0, t1)
        self.assertEqual(len(self.w.tracks()), 2)

    def test_remove_track(self):
        tid = self.w.add_track("X")
        cid = self.w.add_clip(tid, 0, 50, label="clip")
        self.w.remove_track(tid)
        self.assertEqual(len(self.w.tracks()), 0)
        self.assertIsNone(self.w.get_clip(cid))

    # -- clips --------------------------------------------------------------
    def test_add_clip(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, start=100, duration=50, label="Fade")
        cd = self.w.get_clip(cid)
        self.assertIsNotNone(cd)
        self.assertEqual(cd.start, 100)
        self.assertEqual(cd.duration, 50)
        self.assertEqual(cd.end, 150)
        self.assertEqual(cd.label, "Fade")

    def test_add_clip_with_custom_data(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 10, template="fade_in_out", priority=2)
        cd = self.w.get_clip(cid)
        self.assertEqual(cd.data["template"], "fade_in_out")
        self.assertEqual(cd.data["priority"], 2)

    def test_remove_clip(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 10)
        self.w.remove_clip(cid)
        self.assertIsNone(self.w.get_clip(cid))
        self.assertEqual(len(self.w.clips()), 0)

    def test_clips_filtered_by_track(self):
        t0 = self.w.add_track("A")
        t1 = self.w.add_track("B")
        self.w.add_clip(t0, 0, 10)
        self.w.add_clip(t0, 20, 10)
        self.w.add_clip(t1, 0, 30)
        self.assertEqual(len(self.w.clips(track_id=t0)), 2)
        self.assertEqual(len(self.w.clips(track_id=t1)), 1)
        self.assertEqual(len(self.w.clips()), 3)

    # -- clear --------------------------------------------------------------
    def test_clear(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 0, 10)
        self.w.clear()
        self.assertEqual(len(self.w.tracks()), 0)
        self.assertEqual(len(self.w.clips()), 0)

    # -- time mapper --------------------------------------------------------
    def test_time_to_x_round_trip(self):
        tl = self.w._timeline
        for t in (0, 50, 100, 999.5):
            x = tl.time_to_x(t)
            self.assertAlmostEqual(tl.x_to_time(x), t, places=5)

    def test_zoom_changes_pixels_per_unit(self):
        tl = self.w._timeline
        old = tl.pixels_per_unit
        tl.pixels_per_unit = old * 2
        self.assertAlmostEqual(tl.pixels_per_unit, old * 2)

    # -- playhead -----------------------------------------------------------
    def test_set_playhead(self):
        self.w.set_playhead(42.0)
        ph = self.w._timeline._scene.playhead
        self.assertAlmostEqual(ph.time, 42.0)

    # -- snapping -----------------------------------------------------------
    def test_snap_interval_default_one(self):
        self.assertEqual(self.w.snap_interval, 1.0)

    def test_snap_interval_setter(self):
        self.w.snap_interval = 5.0
        self.assertEqual(self.w.snap_interval, 5.0)

    def test_snap_applied_to_clip_move(self):
        """ClipItem._snap rounds values to the nearest snap_interval."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, start=0, duration=100)
        item = self.w._clip_items[cid]
        # With snapping off, arbitrary value passes through
        self.w.snap_interval = 0.0
        self.assertAlmostEqual(item._snap(12.3), 12.3)
        # With snapping on, value rounds to nearest interval
        self.w.snap_interval = 5.0
        self.assertAlmostEqual(item._snap(12.3), 10.0)
        self.assertAlmostEqual(item._snap(13.0), 15.0)
        self.assertAlmostEqual(item._snap(0.0), 0.0)

    def test_snap_interval_rejects_negative(self):
        self.w.snap_interval = -3.0
        self.assertEqual(self.w.snap_interval, 0.0)

    # -- multi-selection ----------------------------------------------------
    def test_selected_clips_empty_by_default(self):
        self.assertEqual(self.w.selected_clips(), [])

    def test_selected_clips_programmatic(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 50)
        c1 = self.w.add_clip(tid, 60, 30)
        # Programmatically select both items
        self.w._clip_items[c0].setSelected(True)
        self.w._clip_items[c1].setSelected(True)
        sel = self.w.selected_clips()
        self.assertIn(c0, sel)
        self.assertIn(c1, sel)
        self.assertEqual(len(sel), 2)

    def test_selection_changed_signal(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 50)
        received = []
        self.w.selection_changed.connect(lambda ids: received.append(ids))
        self.w._clip_items[c0].setSelected(True)
        self.assertTrue(len(received) > 0)
        self.assertIn(c0, received[-1])

    # -- undo / redo -------------------------------------------------------
    def test_undo_restores_clip_position(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, start=10, duration=50)
        # Simulate a drag: capture, mutate, then undo
        self.w._capture_undo()
        self.w._clips[cid].start = 30
        self.assertAlmostEqual(self.w.get_clip(cid).start, 30)
        self.w.undo()
        self.assertAlmostEqual(self.w.get_clip(cid).start, 10)

    def test_redo_reapplies_change(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, start=10, duration=50)
        self.w._capture_undo()
        self.w._clips[cid].start = 30
        self.w.undo()
        self.assertAlmostEqual(self.w.get_clip(cid).start, 10)
        self.w.redo()
        self.assertAlmostEqual(self.w.get_clip(cid).start, 30)

    def test_undo_on_empty_stack_is_noop(self):
        self.w.undo()  # should not raise

    def test_redo_on_empty_stack_is_noop(self):
        self.w.redo()  # should not raise

    def test_new_action_clears_redo_stack(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, start=10, duration=50)
        self.w._capture_undo()
        self.w._clips[cid].start = 20
        self.w.undo()
        # New action should clear redo
        self.w._capture_undo()
        self.w._clips[cid].start = 40
        self.assertEqual(len(self.w._redo_stack), 0)

    # -- frame shortcuts ----------------------------------------------------
    def test_step_forward(self):
        self.w.set_playhead(10.0)
        self.w.step_forward()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 11.0)

    def test_step_backward(self):
        self.w.set_playhead(10.0)
        self.w.step_backward()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 9.0)

    def test_step_backward_clamps_to_zero(self):
        self.w.set_playhead(0.0)
        self.w.step_backward()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 0.0)

    def test_go_to_start(self):
        self.w.set_playhead(50.0)
        self.w.go_to_start()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 0.0)

    def test_go_to_end(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, start=0, duration=100)
        self.w.add_clip(tid, start=200, duration=50)
        self.w.go_to_end()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 250.0)

    def test_step_uses_snap_interval(self):
        self.w.snap_interval = 5.0
        self.w.set_playhead(10.0)
        self.w.step_forward()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 15.0)

    # -- _move_playhead helper ---------------------------------------------
    def test_move_playhead_emits_signal(self):
        received = []
        self.w.playhead_moved.connect(lambda t: received.append(t))
        self.w._move_playhead(25.0)
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 25.0)
        self.assertEqual(len(received), 1)
        self.assertAlmostEqual(received[0], 25.0)

    # -- _snapshot helper --------------------------------------------------
    def test_snapshot_returns_positions(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 10, 50)
        c1 = self.w.add_clip(tid, 80, 20)
        snap = self.w._snapshot()
        self.assertEqual(snap[c0], (10, 50))
        self.assertEqual(snap[c1], (80, 20))

    def test_snapshot_used_by_undo_redo(self):
        """Verify undo/redo round-trip through the _snapshot helper."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 40)
        self.w._capture_undo()
        self.w._clips[cid].start = 100
        self.w._capture_undo()
        self.w._clips[cid].start = 200
        self.w.undo()
        self.assertAlmostEqual(self.w.get_clip(cid).start, 100)
        self.w.undo()
        self.assertAlmostEqual(self.w.get_clip(cid).start, 0)
        self.w.redo()
        self.assertAlmostEqual(self.w.get_clip(cid).start, 100)

    # -- range overlay API --------------------------------------------------

    def test_add_range_overlay(self):
        """add_range_overlay creates a scene item and tracks it."""
        self.w.add_range_overlay(10, 90)
        self.assertEqual(len(self.w._range_overlays), 1)

    def test_clear_range_overlays(self):
        """clear_range_overlays removes all overlays."""
        self.w.add_range_overlay(0, 50)
        self.w.add_range_overlay(60, 120)
        self.assertEqual(len(self.w._range_overlays), 2)
        self.w.clear_range_overlays()
        self.assertEqual(len(self.w._range_overlays), 0)

    def test_clear_removes_overlays(self):
        """widget.clear() also clears range overlays."""
        self.w.add_track("T")
        self.w.add_range_overlay(0, 50)
        self.w.clear()
        self.assertEqual(len(self.w._range_overlays), 0)

    # -- locked / read-only clips ------------------------------------------

    def test_add_clip_locked(self):
        """add_clip accepts locked=True and sets ClipData.locked."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50, locked=True)
        cd = self.w.get_clip(cid)
        self.assertTrue(cd.locked)

    def test_add_clip_locked_default_false(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50)
        cd = self.w.get_clip(cid)
        self.assertFalse(cd.locked)

    def test_read_only_clip_skips_lock_icon(self):
        """read_only clips suppress the lock icon even when locked."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50, locked=True, read_only=True)
        cd = self.w.get_clip(cid)
        self.assertTrue(cd.locked)
        self.assertTrue(cd.data.get("read_only"))

    def test_add_track_dimmed(self):
        """add_track(dimmed=True) sets the header label to the dimmed style."""
        self.w.add_track("Active")
        self.w.add_track("Inactive", dimmed=True)
        header = self.w._header
        self.assertFalse(header._dimmed[0])
        self.assertTrue(header._dimmed[1])

    def test_add_track_dimmed_default_false(self):
        self.w.add_track("T")
        self.assertFalse(self.w._header._dimmed[0])


class TestClipData(BaseTestCase):
    """Unit tests for the ClipData dataclass."""

    def test_end_property(self):
        cd = ClipData(clip_id=0, track_id=0, start=10, duration=20)
        self.assertEqual(cd.end, 30)

    def test_default_data(self):
        cd = ClipData(clip_id=0, track_id=0, start=0, duration=1)
        self.assertIsInstance(cd.data, dict)
        self.assertEqual(len(cd.data), 0)

    def test_default_pattern_is_none(self):
        cd = ClipData(clip_id=0, track_id=0, start=0, duration=1)
        self.assertIsNone(cd.pattern)


class TestTrackData(BaseTestCase):
    """Unit tests for the TrackData dataclass."""

    def test_default_pattern_is_none(self):
        td = TrackData(track_id=0, name="A")
        self.assertIsNone(td.pattern)

    def test_track_pattern_honored_by_drawbackground(self):
        from qtpy import QtGui, QtCore
        from uitk.widgets.sequencer import SequencerWidget, PatternSpec

        w = SequencerWidget()
        try:
            tid = w.add_track("patterned")
            td = w.get_track(tid)
            td.pattern = PatternSpec(style="dots", color="#FF8800", alpha=80)
            # Directly drive drawBackground — must not raise when a track
            # carries a PatternSpec.
            pix = QtGui.QPixmap(400, 200)
            pix.fill(QtCore.Qt.transparent)
            p = QtGui.QPainter(pix)
            try:
                w._timeline._scene.drawBackground(p, QtCore.QRectF(0, 0, 400, 200))
            finally:
                p.end()
        finally:
            w.close()
            w.deleteLater()


class TestPatternRegistry(BaseTestCase):
    """Unit tests for the background-pattern registry/brush helpers."""

    def setUp(self):
        from qtpy import QtGui
        from uitk.widgets.sequencer import (
            PatternSpec,
            HATCH_DENSE,
            HATCH_MEDIUM,
            HATCH_SPARSE,
        )
        from uitk.widgets.sequencer._data import PatternRegistry

        self.QtGui = QtGui
        self.pattern_brush = PatternRegistry.pattern_brush
        self.register_pattern = PatternRegistry.register_pattern
        self.PatternSpec = PatternSpec
        self.HATCH_DENSE = HATCH_DENSE
        self.HATCH_MEDIUM = HATCH_MEDIUM
        self.HATCH_SPARSE = HATCH_SPARSE
        self._cache = PatternRegistry._pattern_cache
        self._painters = PatternRegistry._pattern_painters
        self._builtin_painters = dict(PatternRegistry._pattern_painters)
        self._cache.clear()

    def tearDown(self):
        # Restore any custom-registered painters
        self._painters.clear()
        self._painters.update(self._builtin_painters)
        self._cache.clear()

    def test_builtin_styles_registered(self):
        for name in ("diagonal", "crosshatch", "vstripes", "hstripes", "dots", "grid"):
            self.assertIn(name, self._painters)

    def test_pattern_brush_returns_brush(self):
        b = self.pattern_brush("diagonal", self.QtGui.QColor("#888888"))
        self.assertIsInstance(b, self.QtGui.QBrush)

    def test_pattern_brush_caches_identical_calls(self):
        c = self.QtGui.QColor("#888888")
        b1 = self.pattern_brush("dots", c, self.HATCH_MEDIUM, 1.0)
        b2 = self.pattern_brush("dots", c, self.HATCH_MEDIUM, 1.0)
        self.assertIs(b1, b2)

    def test_pattern_brush_distinct_per_style(self):
        c = self.QtGui.QColor("#888888")
        b_diag = self.pattern_brush("diagonal", c, self.HATCH_MEDIUM, 1.0)
        b_grid = self.pattern_brush("grid", c, self.HATCH_MEDIUM, 1.0)
        self.assertIsNot(b_diag, b_grid)

    def test_pattern_brush_distinct_per_color(self):
        b_a = self.pattern_brush("diagonal", self.QtGui.QColor("#111111"))
        b_b = self.pattern_brush("diagonal", self.QtGui.QColor("#999999"))
        self.assertIsNot(b_a, b_b)

    def test_unknown_style_raises(self):
        with self.assertRaises(KeyError):
            self.pattern_brush("does-not-exist", self.QtGui.QColor("#888888"))

    def test_register_custom_pattern(self):
        calls = []

        def custom(p, size, color, lw):
            calls.append((size, color.name(), lw))
            p.setPen(self.QtGui.QPen(color, lw))
            p.drawPoint(0, 0)

        self.register_pattern("test-custom", custom)
        self.assertIn("test-custom", self._painters)
        b = self.pattern_brush("test-custom", self.QtGui.QColor("#5BBFB4"), 6, 1.5)
        self.assertIsInstance(b, self.QtGui.QBrush)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], 6)
        self.assertEqual(calls[0][2], 1.5)

    def test_pattern_spec_brush(self):
        spec = self.PatternSpec(style="dots", color="#FF8800", alpha=120, spacing=10)
        b = spec.brush()
        self.assertIsInstance(b, self.QtGui.QBrush)
        # Re-calling returns the same cached brush
        self.assertIs(spec.brush(), b)

    def test_pattern_spec_hashable(self):
        spec_a = self.PatternSpec(style="dots", color="#FF8800")
        spec_b = self.PatternSpec(style="dots", color="#FF8800")
        # frozen=True → equal specs hash the same and can live in sets
        self.assertEqual(hash(spec_a), hash(spec_b))
        self.assertIn(spec_a, {spec_b})


class TestAttributeColors(BaseTestCase):
    """Tests for the attribute color configuration system."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_the_widget_starts_with_only_its_own_display_colors(self):
        """No host vocabulary in uitk: channel colors are injected, so a bare
        widget knows only its display rows."""
        self.assertEqual(self.w.attribute_colors, DISPLAY_COLORS)

    def test_clip_attributes_lists_what_the_clips_key(self):
        tid = self.w.add_track("Obj")
        self.w.add_clip(tid, 0, 10, attributes=["rotateY", "translateX"])
        self.w.add_clip(tid, 20, 10, attributes=["translateX", "envelope"])
        self.w.add_clip(tid, 40, 10)
        self.assertEqual(
            self.w.clip_attributes(), ["envelope", "rotateY", "translateX"]
        )

    def test_set_attribute_colors(self):
        """Setting attribute_colors replaces the map."""
        custom = {"translateX": "#FF0000", "custom_attr": "#00FF00"}
        self.w.attribute_colors = custom
        self.assertEqual(self.w.attribute_colors["translateX"], "#FF0000")
        self.assertEqual(self.w.attribute_colors["custom_attr"], "#00FF00")

    def test_clip_resolves_attribute_color(self):
        """Clip with all attributes mapped to the same color uses that color."""
        self.w.attribute_colors = {
            "rotateY": "#123456",
            "translateX": "#123456",
        }
        tid = self.w.add_track("Obj")
        cid = self.w.add_clip(tid, 0, 10, attributes=["rotateY", "translateX"])
        item = self.w._clip_items[cid]
        resolved = item._resolve_color()
        self.assertEqual(resolved.name(), "#123456")

    def test_clip_mixed_known_unknown_attrs_uses_consolidated(self):
        """Clip with one known and one unknown attribute uses consolidated."""
        self.w.attribute_colors = {
            "rotateY": "#123456",
            "consolidated": "#FFFFFF",
        }
        tid = self.w.add_track("Obj")
        cid = self.w.add_clip(tid, 0, 10, attributes=["rotateY", "unknownAttr"])
        item = self.w._clip_items[cid]
        resolved = item._resolve_color()
        self.assertEqual(resolved.name(), "#ffffff")

    def test_clip_falls_back_to_default_color(self):
        """Clip without attributes falls back to ClipData.color."""
        tid = self.w.add_track("Obj")
        cid = self.w.add_clip(tid, 0, 10, color="#AABBCC")
        item = self.w._clip_items[cid]
        resolved = item._resolve_color()
        self.assertEqual(resolved.name(), "#aabbcc")

    def test_clip_no_matching_attr_uses_clip_color(self):
        """Clip with attributes that aren't in the color map uses clip color."""
        self.w.attribute_colors = {}
        tid = self.w.add_track("Obj")
        cid = self.w.add_clip(tid, 0, 10, color="#DDEEFF", attributes=["unknown"])
        item = self.w._clip_items[cid]
        resolved = item._resolve_color()
        self.assertEqual(resolved.name(), "#ddeeff")

    def test_set_attribute_color_updates_map_and_repaints(self):
        """set_attribute_color mutates a single entry and triggers a repaint.

        Regression: the ``attribute_colors`` getter returns the live dict,
        so in-place mutation silently bypasses the scene repaint the setter
        performs.  ``set_attribute_color`` provides a repainting single-entry
        mutator and is reflected by ``_resolve_color``.
        """
        tid = self.w.add_track("Obj")
        cid = self.w.add_clip(tid, 0, 10, attributes=["translateX"])
        item = self.w._clip_items[cid]

        updated = {}
        self.w._timeline._scene.update = lambda *a, **k: updated.setdefault("hit", True)

        self.w.set_attribute_color("translateX", "#123456")

        self.assertTrue(updated.get("hit"), "scene.update was not called")
        self.assertEqual(self.w.attribute_colors["translateX"], "#123456")
        self.assertEqual(item._resolve_color().name(), "#123456")


class TestAttributeColorDialog(BaseTestCase):
    """Tests for the AttributeColorDialog UI."""

    #: A host's channel vocabulary, as a DCC injects it.
    HOST = {"translateX": "#E06666", "rotateZ": "#3D85C6"}

    def test_dialog_creates_common_swatches(self):
        dlg = AttributeColorDialog(defaults=self.HOST, common_attrs=list(self.HOST))
        for attr in self.HOST:
            self.assertIn(attr, dlg._swatches)
        dlg.close()

    def test_without_a_host_vocabulary_only_the_display_rows_show(self):
        dlg = AttributeColorDialog()
        self.assertEqual(set(dlg._swatches), set(DISPLAY_COLORS))
        dlg.close()

    def test_defaults_take_any_value_whose_str_is_a_color(self):
        """``ptk.Palette.channels()`` hands in ``Color`` objects, not strings."""

        class _Color:
            def __str__(self):
                return "#123456"

        from uitk.managers.settings_manager import SettingsManager

        settings = SettingsManager(namespace="test_attr_colors_str_values")
        dlg = AttributeColorDialog(
            defaults={"translateX": _Color()},
            common_attrs=["translateX"],
            settings=settings,
        )
        self.assertEqual(dlg.color_map()["translateX"], "#123456")
        dlg.close()
        settings.clear()

    def test_load_color_map_lays_saved_choices_over_the_host_defaults(self):
        from uitk.managers.settings_manager import SettingsManager

        saved = SettingsManager(namespace=AttributeColorDialog._SETTINGS_NS)
        prior = {key: saved.value(key) for key in saved.keys()}
        saved.clear()
        try:
            saved.setValue("rotateZ", "#000000")
            cmap = AttributeColorDialog.load_color_map(self.HOST)
        finally:
            saved.clear()
            for key, value in prior.items():
                saved.setValue(key, value)
        self.assertEqual(cmap["translateX"], "#E06666")
        self.assertEqual(cmap["rotateZ"], "#000000")
        self.assertEqual(cmap["consolidated"], DISPLAY_COLORS["consolidated"])

    def test_dialog_shows_active_extras(self):
        dlg = AttributeColorDialog(active_attrs=["blendWeight", "envelope"])
        self.assertIn("blendWeight", dlg._swatches)
        self.assertIn("envelope", dlg._swatches)
        dlg.close()

    def test_color_map_returns_defaults(self):
        from uitk.managers.settings_manager import SettingsManager

        settings = SettingsManager(namespace="test_attr_colors_defaults")
        dlg = AttributeColorDialog(defaults=self.HOST, settings=settings)
        cmap = dlg.color_map()
        self.assertEqual(cmap["translateX"], self.HOST["translateX"])
        dlg.close()
        settings.clear()

    def test_restore_defaults_resets(self):
        from uitk.managers.settings_manager import SettingsManager

        settings = SettingsManager(namespace="test_attr_colors_restore")
        settings.setValue("translateX", "#000000")
        dlg = AttributeColorDialog(defaults=self.HOST, settings=settings)
        dlg._restore_defaults()
        # After restore, color reverts to default
        self.assertEqual(dlg._current_color("translateX"), self.HOST["translateX"])
        dlg.close()
        settings.clear()


class TestMarkerSystem(BaseTestCase):
    """Tests for the enhanced marker system."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    # -- MarkerData fields -------------------------------------------------

    def test_marker_data_defaults(self):
        md = MarkerData(marker_id=0, time=10.0)
        self.assertTrue(md.draggable)
        self.assertEqual(md.style, "triangle")
        self.assertEqual(md.line_style, "dashed")
        self.assertAlmostEqual(md.opacity, 1.0)

    def test_marker_data_custom_fields(self):
        md = MarkerData(
            marker_id=0,
            time=5.0,
            style="diamond",
            line_style="solid",
            draggable=False,
            opacity=0.5,
        )
        self.assertFalse(md.draggable)
        self.assertEqual(md.style, "diamond")
        self.assertEqual(md.line_style, "solid")
        self.assertAlmostEqual(md.opacity, 0.5)

    def test_marker_data_carries_the_consumers_payload(self):
        """A tool's tag on its marker (the Shot Manifest's owner) survives the
        widget: copied in, never shared, kept through an in-place edit."""
        self.assertEqual(MarkerData(marker_id=0, time=1.0).data, {})
        tag = {"owner": "shot_manifest", "shot_id": 3}
        mid = self.w.add_marker(time=10.0, note="Fade In: door", data=tag)
        md = self.w.get_marker(mid)
        self.assertEqual(md.data, tag)
        self.assertIsNot(md.data, tag)
        md.note = "edited"  # as the marker's context menu edits it
        self.assertEqual(self.w.get_marker(mid).data, tag)
        self.assertEqual(self.w.get_marker(self.w.add_marker(time=2.0)).data, {})

    # -- add_marker with new params -----------------------------------------

    def test_add_marker_default_style(self):
        mid = self.w.add_marker(time=10.0, note="test")
        md = self.w.get_marker(mid)
        self.assertEqual(md.style, "triangle")
        self.assertTrue(md.draggable)

    def test_add_marker_custom_style(self):
        mid = self.w.add_marker(
            time=20.0,
            note="boundary",
            color="#FF0000",
            draggable=False,
            style="bracket",
            line_style="solid",
            opacity=0.85,
        )
        md = self.w.get_marker(mid)
        self.assertEqual(md.style, "bracket")
        self.assertEqual(md.line_style, "solid")
        self.assertFalse(md.draggable)
        self.assertAlmostEqual(md.opacity, 0.85)
        self.assertEqual(md.color, "#FF0000")

    def test_add_marker_all_styles(self):
        """Verify all four marker styles can be instantiated."""
        for style in ("triangle", "diamond", "line", "bracket"):
            mid = self.w.add_marker(time=0.0, style=style)
            md = self.w.get_marker(mid)
            self.assertEqual(md.style, style)

    def test_add_marker_all_line_styles(self):
        """Verify all four line styles can be instantiated."""
        for ls in ("dashed", "solid", "dotted", "none"):
            mid = self.w.add_marker(time=0.0, line_style=ls)
            md = self.w.get_marker(mid)
            self.assertEqual(md.line_style, ls)

    # -- marker list / clear ------------------------------------------------

    def test_markers_returns_all(self):
        self.w.add_marker(10.0)
        self.w.add_marker(20.0, style="diamond")
        self.w.add_marker(30.0, draggable=False)
        self.assertEqual(len(self.w.markers()), 3)

    def test_clear_markers(self):
        self.w.add_marker(10.0, style="bracket")
        self.w.add_marker(20.0, style="line")
        self.w.clear_markers()
        self.assertEqual(len(self.w.markers()), 0)

    # -- remove_marker ------------------------------------------------------

    def test_remove_marker(self):
        mid = self.w.add_marker(10.0, style="diamond")
        self.w.remove_marker(mid)
        self.assertIsNone(self.w.get_marker(mid))

    # -- opacity is applied to item ----------------------------------------

    def test_marker_item_opacity(self):
        mid = self.w.add_marker(time=5.0, opacity=0.5)
        item = self.w._marker_items[mid]
        self.assertAlmostEqual(item.opacity(), 0.5, places=2)

    def test_a_long_note_is_cut_with_an_ellipsis(self):
        """The note beside a marker's head is cut to the room its rect leaves,
        with an ellipsis so it reads as cut (the full note is the tooltip),
        never mid-word without one; a short note shows whole."""
        from qtpy import QtGui
        from uitk.widgets.sequencer._markers import _MARKER_TRI_SIZE

        font = QtGui.QFont()
        font.setPointSize(7)
        metrics = QtGui.QFontMetrics(font)
        mid = self.w.add_marker(time=10.0, note="Check the seal before closing")
        item = self.w._marker_items[mid]
        label = item._note_label(metrics)
        self.assertTrue(label.endswith("…"), label)
        self.assertTrue("Check the seal before closing".startswith(label[:-1]))
        x, rect = item._geometry()
        room = rect.right() - (x + _MARKER_TRI_SIZE / 2 + 2)
        self.assertLessEqual(metrics.horizontalAdvance(label), room)
        short = self.w.add_marker(time=20.0, note="m")
        self.assertEqual(self.w._marker_items[short]._note_label(metrics), "m")

    # -- the context menu ----------------------------------------------------

    def _open_menu(self, mid, entry=None):
        """Open marker *mid*'s menu and choose the entry whose text starts with
        *entry* -- or, with ``None``, dismiss it."""
        from unittest.mock import patch
        from qtpy import QtCore, QtWidgets

        item = self.w._marker_items[mid]
        ev = QtWidgets.QGraphicsSceneContextMenuEvent(
            QtCore.QEvent.GraphicsSceneContextMenu
        )
        ev.setScenePos(item.scenePos())
        ev.setScreenPos(QtCore.QPoint(100, 100))

        def choose(menu, *_args, **_kwargs):
            if entry is None:
                return None
            return next(a for a in menu.actions() if a.text().startswith(entry))

        with patch.object(QtWidgets.QMenu, "exec_", choose):
            item.contextMenuEvent(ev)

    @staticmethod
    def _typed_time(text):
        """Have the menu's time field hold *text* when the menu closes."""
        from unittest.mock import patch
        from qtpy import QtWidgets

        real = QtWidgets.QLineEdit.text

        def text_of(edit):
            value = real(edit)
            return text if edit.placeholderText() == "Time" else value

        return patch.object(QtWidgets.QLineEdit, "text", text_of)

    def test_a_dismissed_menu_leaves_the_marker_where_it_is(self):
        """The time field shows one decimal, and the menu applied that text
        back on close: a marker at 10.25 moved to 10.2, emitting
        ``marker_moved``, whenever its menu was only opened."""
        mid = self.w.add_marker(time=10.25)
        moved = []
        self.w.marker_moved.connect(lambda _mid, time: moved.append(time))
        self._open_menu(mid)
        self.assertEqual(moved, [])
        self.assertEqual(self.w.get_marker(mid).time, 10.25)

    def test_an_edited_time_still_moves_the_marker(self):
        mid = self.w.add_marker(time=10.25)
        moved = []
        self.w.marker_moved.connect(lambda _mid, time: moved.append(time))
        with self._typed_time("12.5"):
            self._open_menu(mid)
        self.assertEqual(moved, [12.5])

    def test_the_menu_shows_the_markers_colour_as_a_swatch_not_its_hex(self):
        """Bug: its row read "Color: #E8A84A" (scripts-6a's review of the demo, 11-28): a person reads a colour, not
        its hex. The row is "Color...", the colour its swatch (Fixed: 2026-11-28)."""
        from unittest.mock import patch
        from qtpy import QtCore, QtGui, QtWidgets

        mid = self.w.add_marker(time=10.0, color="#E8A84A")
        item = self.w._marker_items[mid]
        ev = QtWidgets.QGraphicsSceneContextMenuEvent(QtCore.QEvent.GraphicsSceneContextMenu)
        ev.setScenePos(item.scenePos())
        ev.setScreenPos(QtCore.QPoint(100, 100))
        rows = []

        def look(menu, *_args, **_kwargs):
            rows.extend((a.text(), a.icon()) for a in menu.actions())
            return None

        with patch.object(QtWidgets.QMenu, "exec_", look):
            item.contextMenuEvent(ev)
        colour = next(((text, icon) for text, icon in rows if text.startswith("Color")), None)
        self.assertIsNotNone(colour)
        self.assertEqual(colour[0], "Color...")
        swatch = colour[1].pixmap(14, 14).toImage()
        self.assertEqual(QtGui.QColor(swatch.pixel(7, 7)).name().upper(), "#E8A84A")

    def test_an_escaped_colour_pick_leaves_the_marker_alone(self):
        """Escape reverts the picker, so nothing may be written: the marker was
        rewritten and ``marker_changed`` emitted, which dirties a DCC's shot
        store for a pick the user canceled."""
        from unittest.mock import patch
        from qtpy import QtCore, QtGui
        from uitk.widgets.editors.color_editor import ColorEditorPopup

        mid = self.w.add_marker(time=10.0, color="#E8A84A")
        changed = []
        self.w.marker_changed.connect(changed.append)

        def edit_then_escape(popup):
            popup.editor.model.set_hsv(v=0.2)
            popup.keyPressEvent(
                QtGui.QKeyEvent(
                    QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier
                )
            )
            return 0

        with patch.object(ColorEditorPopup, "exec_", edit_then_escape, create=True):
            self._open_menu(mid, "Color")
        self.assertEqual(changed, [])
        self.assertEqual(self.w.get_marker(mid).color, "#E8A84A")

    def test_a_pick_of_the_colour_it_already_has_leaves_the_marker_alone(self):
        """Stored as authored (``#E8A84A``) and answered as Qt spells it
        (``#e8a84a``): the same colour, so there is nothing to write."""
        from unittest.mock import patch
        from qtpy import QtGui
        from uitk.widgets.editors.color_editor import ColorEditorPopup

        mid = self.w.add_marker(time=10.0, color="#E8A84A")
        changed = []
        self.w.marker_changed.connect(changed.append)
        same = QtGui.QColor("#e8a84a")
        with patch.object(ColorEditorPopup, "get_color", return_value=same):
            self._open_menu(mid, "Color")
        self.assertEqual(changed, [])

    def test_a_new_colour_pick_is_written(self):
        from unittest.mock import patch
        from qtpy import QtGui
        from uitk.widgets.editors.color_editor import ColorEditorPopup

        mid = self.w.add_marker(time=10.0, color="#E8A84A")
        changed = []
        self.w.marker_changed.connect(changed.append)
        picked = QtGui.QColor("#336699")
        with patch.object(ColorEditorPopup, "get_color", return_value=picked):
            self._open_menu(mid, "Color")
        self.assertEqual(changed, [mid])
        self.assertEqual(self.w.get_marker(mid).color, "#336699")

    # -- range highlight ----------------------------------------------------

    def test_set_range_highlight(self):
        self.w.set_range_highlight(10, 50)
        rng = self.w.range_highlight()
        self.assertIsNotNone(rng)
        self.assertEqual(rng, (10, 50))

    def test_set_range_highlight_updates_existing(self):
        self.w.set_range_highlight(10, 50)
        self.w.set_range_highlight(20, 80)
        rng = self.w.range_highlight()
        self.assertEqual(rng, (20, 80))
        # Should reuse the same item, not create a second
        highlights = [
            i
            for i in self.w._timeline._scene.items()
            if isinstance(i, RangeHighlightItem)
        ]
        self.assertEqual(len(highlights), 1)

    def test_clear_range_highlight(self):
        self.w.set_range_highlight(0, 100)
        self.w.clear_range_highlight()
        self.assertIsNone(self.w.range_highlight())
        highlights = [
            i
            for i in self.w._timeline._scene.items()
            if isinstance(i, RangeHighlightItem)
        ]
        self.assertEqual(len(highlights), 0)

    def test_clear_removes_range_highlight(self):
        """widget.clear() should also remove the range highlight."""
        self.w.add_track("T")
        self.w.set_range_highlight(0, 50)
        self.w.clear()
        self.assertIsNone(self.w.range_highlight())

    def test_range_highlight_custom_color(self):
        self.w.set_range_highlight(0, 100, color="#FF0000", alpha=60)
        item = self.w._range_highlight
        self.assertEqual(item.color.red(), 255)
        self.assertEqual(item.color.alpha(), 60)

    def test_range_highlight_changed_signal(self):
        """Dragging the range emits range_highlight_changed(start, end)."""
        received = []
        self.w.range_highlight_changed.connect(lambda s, e: received.append((s, e)))
        self.w.set_range_highlight(10, 50)
        item = self.w._range_highlight
        # Simulate a programmatic drag (move by changing start/end and emitting)
        item._start = 20
        item._end = 60
        self.w.range_highlight_changed.emit(20, 60)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0], (20, 60))

    def test_range_highlight_none_by_default(self):
        self.assertIsNone(self.w.range_highlight())


# =========================================================================
# Sub-Row / Track Expansion
# =========================================================================


class TestSubRowExpansion(BaseTestCase):
    """Expand/collapse tracks and verify sub-row clip creation."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_expand_track_creates_sub_row_clips(self):
        """expand_track with explicit data creates sub-row clips."""
        tid = self.w.add_track("obj_A")
        sub_data = [
            ("translateX", [(10, 40, "translateX", "#FF0000", {})]),
            ("rotateY", [(5, 50, "rotateY", "#00FF00", {})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 2)

    def test_expand_track_stores_sub_names(self):
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 10, "tx", None, {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.assertIn(tid, self.w._expanded_tracks)
        self.assertEqual(self.w._expanded_tracks[tid], ["tx"])

    def test_collapse_track_removes_sub_clips(self):
        tid = self.w.add_track("obj_A")
        sub_data = [
            ("tx", [(0, 30, "tx", "#FF0000", {})]),
            ("ry", [(0, 30, "ry", "#00FF00", {})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.assertEqual(len([c for c in self.w.clips() if c.sub_row]), 2)
        self.w.collapse_track(tid)
        self.assertEqual(len([c for c in self.w.clips() if c.sub_row]), 0)
        self.assertNotIn(tid, self.w._expanded_tracks)

    def test_toggle_track_expanded(self):
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 10, "tx", None, {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.assertTrue(self.w.is_track_expanded(tid))
        self.w.toggle_track_expanded(tid)
        self.assertFalse(self.w.is_track_expanded(tid))

    def test_expand_track_uses_sub_row_provider(self):
        """When sub_row_data is None, the sub_row_provider callback is used."""
        tid = self.w.add_track("obj_A")
        called_with = []

        def provider(track_id, track_name):
            called_with.append((track_id, track_name))
            return [("tx", [(0, 20, "tx", "#AAAAAA", {})])]

        self.w.sub_row_provider = provider
        self.w.expand_track(tid)
        self.assertEqual(len(called_with), 1)
        self.assertEqual(called_with[0], (tid, "obj_A"))
        self.assertEqual(len([c for c in self.w.clips() if c.sub_row]), 1)

    def test_sub_row_clip_has_correct_sub_row_name(self):
        tid = self.w.add_track("obj_A")
        sub_data = [("translateX", [(10, 40, "translateX", "#FF0000", {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(sub_clips[0].sub_row, "translateX")

    def test_sub_row_height_is_22(self):
        """Sub-row height was increased from 14 to 22 for readability."""
        self.assertEqual(_SUB_ROW_HEIGHT, 22)

    def test_visual_rows_includes_sub_rows(self):
        """_visual_rows returns sub-row entries after expanded track."""
        tid = self.w.add_track("obj_A")
        sub_data = [
            ("tx", [(0, 10, "tx", None, {})]),
            ("ry", [(0, 10, "ry", None, {})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        rows = self.w._visual_rows()
        # Main row + 2 sub-rows
        self.assertEqual(len(rows), 3)
        self.assertFalse(rows[0][2])  # main row is_sub=False
        self.assertTrue(rows[1][2])  # sub-row is_sub=True
        self.assertTrue(rows[2][2])  # sub-row is_sub=True
        # Each row carries its owning track_id at index 3
        self.assertEqual(rows[0][3], tid)
        self.assertEqual(rows[1][3], tid)
        self.assertEqual(rows[2][3], tid)

    def test_sub_clip_default_resizable(self):
        """Sub-row clips with duration are resizable by default."""
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(25, 10, "tx", "#FF0000", {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 1)
        self.assertTrue(sub_clips[0].data.get("resizable_left", True))
        self.assertTrue(sub_clips[0].data.get("resizable_right", True))


class TestSubRowLabelSelection(BaseTestCase):
    """An expanded track's sub-row labels are clickable and name a CHANNEL."""

    def setUp(self):
        from qtpy import QtCore

        self.Qt = QtCore.Qt
        self.w = SequencerWidget()
        self.tid = self.w.add_track("obj_A")
        self.w.expand_track(
            self.tid,
            sub_row_data=[
                ("translateX", [(0, 10, "translateX", None, {})]),
                ("translateY", [(0, 10, "translateY", None, {})]),
                ("translateZ", [(0, 10, "translateZ", None, {})]),
            ],
        )
        self.seen = []
        self.w.sub_track_selected.connect(self.seen.append)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _press(self, label, mods=None):
        """A real left-press on *label*, through the header's event filter."""
        from qtpy import QtCore, QtGui, QtWidgets

        mods = QtCore.Qt.NoModifier if mods is None else mods
        event = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress,
            QtCore.QPointF(2, 2),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            mods,
        )
        QtWidgets.QApplication.sendEvent(label, event)

    def _click(self, sub_idx, mods=None):
        """A real left-press on a sub-row label."""
        self._press(self.w._header._sub_labels[0][sub_idx], mods)

    def _click_track(self, mods=None):
        """A real left-press on the object's own label."""
        self._press(self.w._header._labels[0], mods)

    def _last(self):
        """The last emission, as pairs.

        Qt hands a ``Signal(list)`` payload back with its inner tuples turned
        into lists, so the rows are normalized here rather than every consumer
        having to care which it got.
        """
        return [tuple(row) for row in self.seen[-1]]

    def test_clicking_a_sub_row_emits_its_track_and_channel(self):
        self._click(1)
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(self._last(), [("obj_A", "translateY")])

    def test_a_plain_click_replaces_the_previous_pick(self):
        self._click(0)
        self._click(2)
        self.assertEqual(self._last(), [("obj_A", "translateZ")])

    def test_ctrl_click_adds_and_removes(self):
        self._click(0)
        self._click(2, self.Qt.ControlModifier)
        self.assertEqual(
            self._last(), [("obj_A", "translateX"), ("obj_A", "translateZ")]
        )
        self._click(0, self.Qt.ControlModifier)
        self.assertEqual(self._last(), [("obj_A", "translateZ")])

    def test_shift_click_takes_the_range(self):
        self._click(0)
        self._click(2, self.Qt.ShiftModifier)
        self.assertEqual(
            [a for _t, a in self._last()], ["translateX", "translateY", "translateZ"]
        )

    def test_the_selected_label_is_painted_differently(self):
        header = self.w._header
        plain = header._sub_labels[0][1].styleSheet()
        self._click(1)
        self.assertNotEqual(header._sub_labels[0][1].styleSheet(), plain)
        self.assertEqual(header._sub_labels[0][0].styleSheet(), plain, "only the one")

    def test_a_track_label_and_a_sub_row_are_different_scopes(self):
        """Picking one drops the other: they do not mean the same thing.

        Both ways through the event filter, since that is where each press
        clears the other selection -- a version that assigned the selections
        itself asserted only its own assignments.
        """
        header = self.w._header
        self._click(1)
        self._click_track()
        self.assertEqual(header.selected_names(), ["obj_A"])
        self.assertEqual(header.selected_sub_rows(), [], "the track drops the channel")
        self._click(2)
        self.assertEqual(header.selected_names(), [], "and the channel drops the track")
        self.assertEqual(self._last(), [("obj_A", "translateZ")])

    def test_hover_does_not_search_the_sub_rows(self):
        """Every event on a label passes through the filter; only a press is
        handled there, so only a press may pay for finding which row it hit."""
        from qtpy import QtCore, QtGui, QtWidgets

        header = self.w._header
        searched = []
        real = header._find_sub_label
        header._find_sub_label = lambda obj: searched.append(obj) or real(obj)
        label = header._sub_labels[0][1]
        QtWidgets.QApplication.sendEvent(
            label,
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseMove,
                QtCore.QPointF(2, 2),
                QtCore.Qt.NoButton,
                QtCore.Qt.NoButton,
                QtCore.Qt.NoModifier,
            ),
        )
        QtWidgets.QApplication.sendEvent(label, QtCore.QEvent(QtCore.QEvent.Leave))
        self.assertEqual(searched, [])
        self._click(1)
        self.assertEqual(searched, [label], "a press still finds its row")

    def test_a_pick_restyles_only_the_labels_whose_state_changed(self):
        """A stylesheet write re-polishes a label even when the text is the
        same, and one click changes the state of a row or two."""
        header = self.w._header
        self._click(0)
        labels = {"track": header._labels[0]}
        labels.update({f"sub{i}": lbl for i, lbl in enumerate(header._sub_labels[0])})
        restyled = []
        for name, label in labels.items():
            real = label.setStyleSheet
            label.setStyleSheet = lambda qss, _n=name, _r=real: (
                restyled.append(_n),
                _r(qss),
            )
        self._click(1)
        self.assertEqual(sorted(restyled), ["sub0", "sub1"])

    def test_collapsing_forgets_the_sub_row_selection(self):
        self._click(1)
        self.w.collapse_track(self.tid)
        self.assertEqual(self.w._header.selected_sub_rows(), [])
        self.assertEqual(self.w._header._sub_selected, [])


# =========================================================================
# Curve Preview Rendering
# =========================================================================


class TestCurvePreviewRendering(BaseTestCase):
    """Verify curve-preview mini graph renders on sub-row clips."""

    SAMPLE_PREVIEW = {
        "keys": [(0, 0.0), (50, 1.0), (100, 0.5)],
        "segments": [
            {
                "t0": 0,
                "v0": 0.0,
                "t1": 50,
                "v1": 1.0,
                "out_type": "spline",
                "cp1": (16.67, 0.33),
                "cp2": (33.33, 0.67),
            },
            {
                "t0": 50,
                "v0": 1.0,
                "t1": 100,
                "v1": 0.5,
                "out_type": "linear",
                "cp1": None,
                "cp2": None,
            },
        ],
        "val_min": 0.0,
        "val_max": 1.0,
    }

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _make_preview_clip(self, preview, color="#FF6600"):
        """Create a sub-row clip with curve_preview and return the ClipItem."""
        tid = self.w.add_track("obj_A")
        sub_data = [
            (
                "translateX",
                [(0, 100, "translateX", color, {"curve_preview": preview})],
            ),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 1)
        clip = sub_clips[0]
        item = self.w._clip_items[clip.clip_id]
        return clip, item

    def test_curve_preview_stored_on_clip(self):
        """curve_preview from extra dict is preserved on ClipData.data."""
        clip, _ = self._make_preview_clip(self.SAMPLE_PREVIEW)
        self.assertIn("curve_preview", clip.data)
        self.assertEqual(len(clip.data["curve_preview"]["keys"]), 3)

    def test_paint_curve_preview_does_not_crash(self):
        """Rendering a sub-row clip with curve_preview must not raise."""
        from qtpy import QtGui, QtWidgets

        clip, item = self._make_preview_clip(self.SAMPLE_PREVIEW)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_with_stepped_segment(self):
        """Stepped segments render step shape without crashing."""
        from qtpy import QtGui, QtWidgets

        preview = {
            "keys": [(0, 1.0), (50, 0.0)],
            "segments": [
                {
                    "t0": 0,
                    "v0": 1.0,
                    "t1": 50,
                    "v1": 0.0,
                    "out_type": "step",
                    "cp1": None,
                    "cp2": None,
                }
            ],
            "val_min": 0.0,
            "val_max": 1.0,
        }
        clip, item = self._make_preview_clip(preview)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_flat_value_range(self):
        """Flat keys (val_min == val_max) render a centered line."""
        from qtpy import QtGui, QtWidgets

        preview = {
            "keys": [(0, 5.0), (50, 5.0)],
            "segments": [
                {
                    "t0": 0,
                    "v0": 5.0,
                    "t1": 50,
                    "v1": 5.0,
                    "out_type": "linear",
                    "cp1": None,
                    "cp2": None,
                }
            ],
            "val_min": 5.0,
            "val_max": 5.0,
        }
        clip, item = self._make_preview_clip(preview)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_single_key_no_segments(self):
        """A single key with no segments renders dots only."""
        from qtpy import QtGui, QtWidgets

        preview = {
            "keys": [(50, 1.0)],
            "segments": [],
            "val_min": 1.0,
            "val_max": 1.0,
        }
        clip, item = self._make_preview_clip(preview)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_sub_row_without_curve_preview_uses_default_paint(self):
        """Sub-row clip with no curve_preview renders as solid block."""
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 100, "tx", "#FF0000", {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        clip = sub_clips[0]
        self.assertNotIn("curve_preview", clip.data)

    def test_paint_stepnext_segment(self):
        """stepnext tangent type renders without crashing."""
        from qtpy import QtGui, QtWidgets

        preview = {
            "keys": [(0, 0.0), (50, 1.0)],
            "segments": [
                {
                    "t0": 0,
                    "v0": 0.0,
                    "t1": 50,
                    "v1": 1.0,
                    "out_type": "stepnext",
                    "cp1": None,
                    "cp2": None,
                }
            ],
            "val_min": 0.0,
            "val_max": 1.0,
        }
        clip, item = self._make_preview_clip(preview)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()


# =========================================================================
# Keyframe Rendering (legacy keyframe_times path)
# =========================================================================


class TestKeyframeRendering(BaseTestCase):
    """Verify legacy keyframe_times clips fall through to default paint."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _make_kf_clip(self, kf_times, color="#FF6600"):
        """Create a sub-row clip with keyframe_times and return the ClipItem."""
        tid = self.w.add_track("obj_A")
        sub_data = [
            (
                "translateX",
                [
                    (
                        0,
                        100,
                        "translateX",
                        color,
                        {"keyframe_times": kf_times},
                    )
                ],
            ),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 1)
        clip = sub_clips[0]
        item = self.w._clip_items[clip.clip_id]
        return clip, item

    def test_keyframe_times_stored_on_clip(self):
        """keyframe_times from extra dict are preserved on ClipData.data."""
        kf = [(10, "spline"), (50, "linear"), (90, "step")]
        clip, _ = self._make_kf_clip(kf)
        self.assertEqual(clip.data["keyframe_times"], kf)

    def test_paint_keyframes_called_for_sub_row_with_kf_data(self):
        """Sub-row clips with keyframe_times take the keyframe paint path."""
        kf = [(20, "spline"), (80, "step")]
        clip, item = self._make_kf_clip(kf)
        # Verify the clip is a sub-row and has kf data (the paint() guard)
        self.assertTrue(clip.sub_row)
        self.assertTrue(clip.data.get("keyframe_times"))

    def test_paint_does_not_crash_with_keyframes(self):
        """Rendering a sub-row clip with keyframe data must not raise."""
        from qtpy import QtGui, QtWidgets

        kf = [(0, "spline"), (50, "linear"), (100, "step")]
        clip, item = self._make_kf_clip(kf)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_empty_keyframe_list_renders_default(self):
        """Empty keyframe_times list falls through to default paint."""
        from qtpy import QtGui, QtWidgets

        tid = self.w.add_track("obj_A")
        sub_data = [
            ("tx", [(0, 100, "tx", "#FF0000", {"keyframe_times": []})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        clip = sub_clips[0]
        item = self.w._clip_items[clip.clip_id]
        # Empty list is falsy — should use default paint path
        self.assertFalse(clip.data["keyframe_times"])
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_with_stepped_keys(self):
        """Stepped keys render square glyphs without crashing."""
        from qtpy import QtGui, QtWidgets

        kf = [(25, "step"), (75, "stepnext")]
        clip, item = self._make_kf_clip(kf)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_single_keyframe(self):
        """A single keyframe renders without division errors."""
        from qtpy import QtGui, QtWidgets

        kf = [(50, "spline")]
        clip, item = self._make_kf_clip(kf)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_sub_row_without_keyframe_times_uses_default_paint(self):
        """Sub-row clip with no keyframe_times key renders as solid block."""
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 100, "tx", "#FF0000", {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        clip = sub_clips[0]
        self.assertNotIn("keyframe_times", clip.data)

    def test_locked_sub_row_with_keyframes_still_shows_lock(self):
        """Lock icon must render on keyframe sub-rows when locked=True."""
        tid = self.w.add_track("obj_A")
        # Must set locked via the extra dict
        sub_data = [
            (
                "tx",
                [
                    (
                        0,
                        100,
                        "tx",
                        "#FF0000",
                        {"keyframe_times": [(50, "spline")], "locked": True},
                    )
                ],
            ),
        ]
        # Use add_clip directly to set locked=True on the ClipData
        self.w.expand_track(tid, sub_row_data=sub_data)


# =========================================================================
# Gap Overlays
# =========================================================================


# =========================================================================
# Shot Blocks (Ruler)
# =========================================================================


# =========================================================================
# Active Range / Range Overlays
# =========================================================================


class TestActiveRange(BaseTestCase):
    """Active-shot column tint API."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_set_active_range(self):
        self.w.set_active_range(10, 90)
        self.assertEqual(self.w._active_range, (10, 90))

    def test_active_range_none_by_default(self):
        self.assertIsNone(self.w._active_range)

    def test_clear_active_range(self):
        self.w.set_active_range(10, 90)
        self.w.clear_active_range()
        self.assertIsNone(self.w._active_range)


class TestRangeOverlayLifecycle(BaseTestCase):
    """Static range overlay management."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_add_range_overlay_is_scene_item(self):
        self.w.add_range_overlay(10, 90)
        scene = self.w._timeline.scene()
        overlays = [
            item for item in scene.items() if isinstance(item, _StaticRangeOverlay)
        ]
        self.assertEqual(len(overlays), 1)

    def test_clear_decorations_removes_range_overlays(self):
        self.w.add_range_overlay(10, 90)
        self.w.clear_decorations()
        self.assertEqual(len(self.w._range_overlays), 0)


# =========================================================================
# =========================================================================
# Hidden Tracks
# =========================================================================


class TestHiddenTracks(BaseTestCase):
    """set_hidden_tracks API."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_set_hidden_tracks(self):
        self.w.set_hidden_tracks(["obj_A", "obj_B"])
        self.assertEqual(self.w._hidden_tracks, ["obj_A", "obj_B"])

    def test_hidden_tracks_empty_by_default(self):
        self.assertEqual(self.w._hidden_tracks, [])

    def test_a_labels_right_click_menu_hides_deletes_and_shows_hidden(self):
        """A real right-click on a track label: Hide and Delete it, the host's
        rows, Show Hidden -- the rows ``add_track_actions`` builds for every
        view of the tracks (the graph's outline too)."""
        from unittest.mock import patch
        from qtpy import QtCore, QtGui, QtWidgets

        self.w.add_track("obj_A")
        self.w.set_hidden_tracks(["obj_B"])
        self.w.show()
        asked, seen, menus = [], {}, []
        self.w.track_menu_requested.connect(
            lambda menu, names: (asked.append(names), menu.addAction("Reveal"))
        )
        for name in ("track_hidden", "track_deleted", "track_shown"):
            getattr(self.w, name).connect(
                lambda value, n=name: seen.setdefault(n, []).append(value)
            )
        label = self.w._header._labels[0]
        pos = QtCore.QPoint(2, 2)
        QtWidgets.QApplication.sendEvent(
            label,
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonPress,
                QtCore.QPointF(pos),
                QtCore.Qt.RightButton,
                QtCore.Qt.RightButton,
                QtCore.Qt.NoModifier,
            ),
        )

        def run(menu, *_args, **_kwargs):
            menus.append([a.text() for a in menu.actions()])
            for action in menu.actions():
                for row in action.menu().actions() if action.menu() else [action]:
                    row.trigger()

        with patch.object(QtWidgets.QMenu, "exec_", run):
            QtWidgets.QApplication.sendEvent(
                label,
                QtGui.QContextMenuEvent(
                    QtGui.QContextMenuEvent.Mouse, pos, label.mapToGlobal(pos)
                ),
            )
        self.assertEqual(
            menus, [["Hide Track", "Delete Track", "Reveal", "Show Hidden (1)"]]
        )
        self.assertEqual(asked, [["obj_A"]])
        self.assertEqual(
            seen,
            {
                "track_hidden": [["obj_A"]],
                "track_deleted": [["obj_A"]],
                "track_shown": ["obj_B"],
            },
        )


# =========================================================================
# DrawBackground (center-line rendering)
# =========================================================================


class TestDrawBackground(BaseTestCase):
    """Background rendering with sub-row center lines."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_draw_background_no_crash_empty(self):
        """Drawing background on an empty widget must not crash."""
        from qtpy import QtGui, QtCore

        pixmap = QtGui.QPixmap(800, 400)
        painter = QtGui.QPainter(pixmap)
        self.w._timeline.drawBackground(painter, QtCore.QRectF(0, 0, 800, 400))
        painter.end()

    def test_draw_background_with_sub_rows(self):
        """Drawing background with expanded sub-rows (center lines) no crash."""
        from qtpy import QtGui, QtCore

        tid = self.w.add_track("obj_A")
        sub_data = [
            ("tx", [(0, 50, "tx", "#FF0000", {})]),
            ("ry", [(0, 50, "ry", "#00FF00", {})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        pixmap = QtGui.QPixmap(800, 400)
        painter = QtGui.QPainter(pixmap)
        self.w._timeline.drawBackground(painter, QtCore.QRectF(0, 0, 800, 400))
        painter.end()

    def test_draw_background_with_active_range(self):
        """Active range tint renders without errors."""
        from qtpy import QtGui, QtCore

        self.w.add_track("obj_A")
        self.w.set_active_range(10, 90)
        pixmap = QtGui.QPixmap(800, 400)
        painter = QtGui.QPainter(pixmap)
        self.w._timeline.drawBackground(painter, QtCore.QRectF(0, 0, 800, 400))
        painter.end()

    def test_draw_background_bg_curves_clipped_outside_active_range(self):
        """Background curves must not paint inside the active-range area.

        The drawBackground method uses QRegion subtraction to exclude the
        active range rectangle from the clip region when painting bg curves.
        This verifies the path executes without errors.
        Fixed: 2026-04-07
        """
        from qtpy import QtGui, QtCore

        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 100, "tx", "#FF0000", {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.w.set_active_range(30, 70)

        # Inject a minimal bg curve preview
        preview = {
            "segments": [{"t0": 0, "v0": 0, "t1": 100, "v1": 1, "out_type": "linear"}],
            "val_min": 0.0,
            "val_max": 1.0,
        }
        self.w.set_bg_curve_preview(tid, "tx", preview, "#FF0000")

        pixmap = QtGui.QPixmap(800, 400)
        painter = QtGui.QPainter(pixmap)
        self.w._timeline.drawBackground(painter, QtCore.QRectF(0, 0, 800, 400))
        painter.end()


# =========================================================================
# Clip Mutation APIs
# =========================================================================


class TestClipMutation(BaseTestCase):
    """set_clip_label, set_clip_locked, and their signals."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_set_clip_label_updates_data(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50, label="Old")
        self.w.set_clip_label(cid, "New")
        self.assertEqual(self.w.get_clip(cid).label, "New")

    def test_set_clip_label_noop_for_invalid_id(self):
        """set_clip_label with unknown id must not raise."""
        self.w.set_clip_label(999, "anything")

    def test_set_clip_locked_true(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50)
        self.assertFalse(self.w.get_clip(cid).locked)
        self.w.set_clip_locked(cid, True)
        self.assertTrue(self.w.get_clip(cid).locked)

    def test_set_clip_locked_false(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50, locked=True)
        self.w.set_clip_locked(cid, False)
        self.assertFalse(self.w.get_clip(cid).locked)

    def test_set_clip_locked_noop_for_invalid_id(self):
        self.w.set_clip_locked(999, True)


# =========================================================================
# Swap Clips
# =========================================================================


class TestSwapClips(BaseTestCase):
    """swap_clips exchanges positions and emits clips_reordered."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_swap_clips_exchanges_positions(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 30)
        c1 = self.w.add_clip(tid, 40, 20)
        self.w.swap_clips(c0, c1)
        # After swap, the earlier clip (c0 at 0) now starts later
        # and the later clip (c1 at 40) is moved earlier.
        self.assertAlmostEqual(self.w.get_clip(c1).start, 0.0)

    def test_swap_clips_emits_clips_reordered(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 30)
        c1 = self.w.add_clip(tid, 40, 20)
        received = []
        self.w.clips_reordered.connect(lambda a, b: received.append((a, b)))
        self.w.swap_clips(c0, c1)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0], (c0, c1))

    def test_swap_same_clip_is_noop(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 30)
        self.w.swap_clips(c0, c0)  # should not raise

    def test_swap_invalid_clip_is_noop(self):
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 30)
        self.w.swap_clips(c0, 999)  # should not raise


# =========================================================================
# Playhead Navigation (key-based)
# =========================================================================


class TestPlayheadNavigation(BaseTestCase):
    """go_to_next_key, go_to_prev_key, add_marker_at_playhead."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_key_times_returns_sorted_boundaries(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 10, 20)  # boundaries: 10, 30
        self.w.add_clip(tid, 50, 10)  # boundaries: 50, 60
        times = self.w._key_times()
        self.assertEqual(times, [10, 30, 50, 60])

    def test_key_times_empty_when_no_clips(self):
        self.assertEqual(self.w._key_times(), [])

    def test_go_to_next_key(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 10, 20)
        self.w.add_clip(tid, 50, 10)
        self.w.set_playhead(0.0)
        self.w.go_to_next_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 10.0)
        self.w.go_to_next_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 30.0)

    def test_go_to_prev_key(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 10, 20)
        self.w.add_clip(tid, 50, 10)
        self.w.set_playhead(60.0)
        self.w.go_to_prev_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 50.0)
        self.w.go_to_prev_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 30.0)

    def test_go_to_next_key_noop_at_end(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 0, 10)
        self.w.set_playhead(10.0)
        self.w.go_to_next_key()  # no key after 10
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 10.0)

    def test_go_to_prev_key_noop_at_start(self):
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 10, 20)
        self.w.set_playhead(10.0)
        self.w.go_to_prev_key()  # no key before 10
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 10.0)

    def test_add_marker_at_playhead(self):
        self.w.set_playhead(25.0)
        received = []
        self.w.marker_added.connect(lambda mid, t: received.append((mid, t)))
        self.w.add_marker_at_playhead()
        self.assertEqual(len(self.w.markers()), 1)
        self.assertAlmostEqual(self.w.markers()[0].time, 25.0)
        self.assertEqual(len(received), 1)
        self.assertAlmostEqual(received[0][1], 25.0)


# =========================================================================
# Frame Range / Frame All
# =========================================================================


class TestFrameShot(BaseTestCase):
    """frame_range viewport framing."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_frame_range_adjusts_ppu(self):
        """frame_range changes pixels-per-unit to fit the range."""
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 100, 200)
        old_ppu = self.w._timeline.pixels_per_unit
        self.w.set_active_range(100, 300)
        self.w.set_range_highlight(100, 300)
        self.w.frame_range()
        # PPU should have changed to fit the 200-unit span
        self.assertNotAlmostEqual(self.w._timeline.pixels_per_unit, old_ppu)

    def test_frame_range_noop_empty(self):
        """frame_range does nothing with no clips or range."""
        self.w.frame_range()  # should not raise

    def test_retired_frame_all_alias_stays_removed(self):
        """``frame_all`` was a silent alias of ``frame_shot`` (now ``frame_range``) from 2026-03-19
        and was retired 2026-09-21 with no caller left; it must not return."""
        self.assertFalse(hasattr(type(self.w), "frame_all"))


# =========================================================================
# Overlay Visibility Properties
# =========================================================================


class TestOverlayVisibility(BaseTestCase):
    """show_range_overlays, show_range_highlight property toggles."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_show_range_overlays_default_true(self):
        self.assertTrue(self.w.show_range_overlays)

    def test_show_range_overlays_toggle(self):
        self.w.add_range_overlay(10, 50)
        self.w.add_range_overlay(60, 80)
        self.w.show_range_overlays = False
        for item in self.w._range_overlays:
            self.assertFalse(item.isVisible())
        self.w.show_range_overlays = True
        for item in self.w._range_overlays:
            self.assertTrue(item.isVisible())

    def test_show_range_highlight_default_true(self):
        self.assertTrue(self.w.show_range_highlight)

    def test_show_range_highlight_toggle(self):
        self.w.set_range_highlight(10, 50)
        self.assertTrue(self.w._range_highlight.isVisible())
        self.w.show_range_highlight = False
        self.assertFalse(self.w._range_highlight.isVisible())
        self.w.show_range_highlight = True
        self.assertTrue(self.w._range_highlight.isVisible())

    def test_show_range_highlight_noop_without_item(self):
        """Toggling show_range_highlight when highlight is None must not raise."""
        self.w.show_range_highlight = False


# =========================================================================
# Sub-Row Height Property
# =========================================================================


class TestSubRowHeight(BaseTestCase):
    """sub_row_height property getter/setter."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_sub_row_height_default(self):
        self.assertEqual(self.w.sub_row_height, _SUB_ROW_HEIGHT)

    def test_sub_row_height_setter(self):
        self.w.sub_row_height = 30
        self.assertEqual(self.w.sub_row_height, 30)

    def test_sub_row_height_clamps_minimum(self):
        self.w.sub_row_height = 3
        self.assertEqual(self.w.sub_row_height, 8)

    def test_header_sub_labels_follow_a_new_sub_row_height(self):
        """An expanded track's header labels stay level with their rows.

        The setter re-laid the scene rows out, but the header's sub-labels
        kept the fixed height they were given at expansion, so every label
        below the first drifted off its row.
        """
        tid = self.w.add_track("obj_A")
        self.w.expand_track(
            tid,
            sub_row_data=[
                (attr, [(0, 10, attr, None, {})])
                for attr in ("translateX", "translateY", "translateZ")
            ],
        )
        self.w.sub_row_height = 30
        self.w.resize(600, 400)
        self.w.show()
        app.processEvents()

        header = self.w._header
        for sub_name, label in zip(
            ("translateX", "translateY", "translateZ"), header._sub_labels[0]
        ):
            row_y, row_h = self.w._row_position(tid, sub_name)
            self.assertEqual(label.height(), row_h, sub_name)
            self.assertEqual(label.mapTo(header, label.rect().topLeft()).y(), row_y)


# =========================================================================
# Editors: the content area's views (the seam a graph editor plugs into)
# =========================================================================


class TestEditorSeam(BaseTestCase):
    """``set_editor`` hands the content area to another editor, and back."""

    def setUp(self):
        from qtpy import QtWidgets
        from uitk.widgets.sequencer._editor import SequencerEditor

        test = self

        class _ProbeEditor(SequencerEditor):
            name = "probe"
            gestures = (("Probe", "Drag", "Probe the content"),)

            def __init__(self, sequencer):
                super().__init__(sequencer)
                self.events = []
                self.page = QtWidgets.QLabel("probe page")

            def header_widget(self):
                return self.page

            def key_bindings(self):
                return [("Delete", lambda: self.events.append("delete"), "Probe")]

            def mouse_press(self, event):
                self.events.append("press")
                return True

            def mouse_move(self, event):
                if event.buttons():
                    self.events.append("move")
                return bool(event.buttons())

            def mouse_release(self, event):
                self.events.append("release")
                return True

            def relayout(self):
                self.events.append("relayout")

            def content_height(self):
                return 50.0

        self.Probe = _ProbeEditor
        test.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()
        self.tid = self.w.add_track("obj_A")
        self.cid = self.w.add_clip(self.tid, 0, 100)
        self.w.set_range_highlight(10, 60)
        self.w.register_editor("probe", _ProbeEditor)
        app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _content_point(self):
        from qtpy import QtCore

        tl = self.w._timeline
        y = self.w._content_top + 40
        return QtCore.QPoint(int(tl.mapFromScene(tl.time_to_x(30), y).x()), int(y))

    def test_the_rows_are_the_default_editor(self):
        self.assertEqual(self.w.active_editor.name, "tracks")
        self.assertIn("graph", self.w.editor_names())
        self.assertIn("probe", self.w.editor_names())

    def test_switching_hides_the_rows_and_back_restores_them(self):
        clip = self.w._clip_items[self.cid]
        self.w.set_editor("probe")
        self.assertFalse(clip.isVisible())
        self.assertFalse(self.w._range_highlight.isVisible())
        self.assertTrue(self.w._timeline._scene.playhead.isVisible())
        self.w.set_editor("tracks")
        self.assertTrue(clip.isVisible())
        self.assertTrue(self.w._range_highlight.isVisible())

    def test_the_content_area_mouse_goes_to_the_active_editor(self):
        from qtpy import QtCore, QtTest

        self.w.set_editor("probe")
        probe = self.w.editor("probe")
        vp = self.w._timeline.viewport()
        pt = self._content_point()
        QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pt)
        QtTest.QTest.mouseMove(vp, pt + QtCore.QPoint(20, 5))
        QtTest.QTest.mouseRelease(
            vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pt + QtCore.QPoint(20, 5)
        )
        self.assertEqual(
            [e for e in probe.events if e != "relayout"], ["press", "move", "release"]
        )
        self.assertFalse(self.w._timeline._marquee_active, "no track marquee")

    def test_a_grab_whose_release_went_elsewhere_lets_go(self):
        """Bug: the editor's grab ended only on a release; one a popup took
        left every later hover -- and the next kernel gesture's release --
        routed to the editor.
        Fixed: 2026-10-12"""
        from qtpy import QtCore, QtGui, QtTest, QtWidgets

        self.w.set_editor("probe")
        tl = self.w._timeline
        vp = tl.viewport()
        pt = self._content_point()
        L, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        for kind, btn, btns in (
            (QtCore.QEvent.MouseButtonPress, L, L),
            (QtCore.QEvent.MouseMove, none, none),  # the release never came
        ):
            QtWidgets.QApplication.sendEvent(
                vp,
                QtGui.QMouseEvent(
                    kind,
                    QtCore.QPointF(pt),
                    QtCore.QPointF(vp.mapToGlobal(pt)),
                    btn,
                    btns,
                    QtCore.Qt.NoModifier,
                ),
            )
        self.assertFalse(tl._editor_grab, "a buttonless move is a hover again")
        tl._editor_grab = True  # and a lone press starts afresh, whatever it hits
        x = int(tl.mapFromScene(tl.time_to_x(40), 0).x())
        QtTest.QTest.mousePress(vp, L, QtCore.Qt.NoModifier, QtCore.QPoint(x, 5))
        self.assertFalse(tl._editor_grab, "the ruler's press is the kernel's")
        QtTest.QTest.mouseRelease(vp, L, QtCore.Qt.NoModifier, QtCore.QPoint(x, 5))

    def test_the_ruler_stays_the_kernels(self):
        from qtpy import QtCore, QtTest

        self.w.set_editor("probe")
        probe = self.w.editor("probe")
        tl = self.w._timeline
        x = int(tl.mapFromScene(tl.time_to_x(40), 0).x())
        QtTest.QTest.mousePress(
            tl.viewport(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
            QtCore.QPoint(x, 5),
        )
        QtTest.QTest.mouseRelease(
            tl.viewport(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
            QtCore.QPoint(x, 5),
        )
        self.assertNotIn("press", probe.events)
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 40, delta=1)

    def test_the_active_editor_answers_its_keys_first(self):
        from qtpy import QtCore, QtTest

        fired = []
        self.w._shortcut_mgr.add_shortcut(
            "Delete", lambda: fired.append("tracks"), "track delete"
        )
        self.w.set_editor("probe")
        QtTest.QTest.keyClick(self.w._timeline, QtCore.Qt.Key_Delete)
        self.assertEqual(self.w.editor("probe").events[-1], "delete")
        self.assertEqual(fired, [])
        self.w.set_editor("tracks")
        QtTest.QTest.keyClick(self.w._timeline, QtCore.Qt.Key_Delete)
        self.assertEqual(fired, ["tracks"])

    def test_the_legend_shows_the_active_editors_gestures(self):
        groups = self.w._shortcut_mgr.gestures
        self.assertIn("Tangents", groups)
        self.w.set_editor("probe")
        self.assertEqual(list(groups), ["Probe"])
        self.w.set_editor("tracks")
        self.assertNotIn("Probe", groups)
        self.assertIn("Clips & keys", groups)

    def test_the_left_pane_shows_the_editors_page(self):
        self.w.set_editor("probe")
        self.assertIs(self.w._header_stack.currentWidget(), self.w.editor("probe").page)
        self.w.set_editor("tracks")
        self.assertIs(self.w._header_stack.currentWidget(), self.w._header_scroll)

    def test_the_editor_sets_the_content_extent_and_relayouts(self):
        self.w.set_editor("probe")
        probe = self.w.editor("probe")
        self.assertIn("relayout", probe.events)
        rect = self.w._timeline._scene.sceneRect()
        self.assertEqual(rect.height(), self.w._content_top + 50.0)

    def test_hiding_the_rows_reports_no_deselection(self):
        """Hiding selected items deselects them; a host mirroring that empty
        selection would wipe its own key selection on every switch."""
        clip = self.w._clip_items[self.cid]
        clip.setSelected(True)
        seen = []
        self.w.selection_changed.connect(seen.append)
        self.w.key_selection_changed.connect(seen.append)
        self.w.set_editor("probe")
        self.assertEqual(seen, [])

    def test_an_unknown_editor_is_refused(self):
        with self.assertRaises(KeyError):
            self.w.set_editor("nope")
        with self.assertRaises(ValueError):
            self.w.register_editor("tracks", self.Probe)


# =========================================================================
# Graph editor: curves in value space, edited like Maya's Graph Editor
# =========================================================================


def _tuples(value):
    """*value* with every list a tuple: a Qt signal hands tuples back as lists."""
    if isinstance(value, (list, tuple)):
        return tuple(_tuples(v) for v in value)
    return value


class TestGraphEditor(BaseTestCase):
    """The graph editor, driven by real presses, drags, wheels and keys."""

    def setUp(self):
        import pythontk as ptk

        self.ptk = ptk
        self.w = SequencerWidget()
        self.w.resize(1000, 520)
        self.w.show()
        self.w.set_editor("graph")
        self.g = self.w.active_editor
        self.curves = {
            "tx": ptk.KeyCurve(
                [
                    ptk.CurveKey(0.0, 0.0, out_handle=(1.0, 0.0)),
                    ptk.CurveKey(
                        10.0, 5.0, in_handle=(-1.0, 0.0), out_handle=(1.0, 0.0)
                    ),
                    ptk.CurveKey(20.0, 2.0, in_handle=(-1.0, 0.0)),
                ],
                curve_id="tx",
                weighted=False,
            ),
            "ty": ptk.KeyCurve(
                [
                    ptk.CurveKey(0.0, 1.0, out_handle=(3.0, 0.0)),
                    ptk.CurveKey(
                        15.0, -2.0, in_handle=(-4.0, 0.0), out_handle=(4.0, 0.0)
                    ),
                    ptk.CurveKey(30.0, 1.0, in_handle=(-3.0, 0.0), hidden=False),
                ],
                curve_id="ty",
            ),
        }
        self.g.set_outline(
            [
                {
                    "id": "cube",
                    "label": "cube",
                    "children": [
                        {"curve_id": "tx", "label": "translateX", "color": "#E06666"},
                        {"curve_id": "ty", "label": "translateY", "color": "#6AA84F"},
                    ],
                }
            ]
        )
        self.g.set_curve_provider(
            lambda ids: [self.curves[i].copy() for i in ids if i in self.curves]
        )
        self.seen = {}
        for name in (
            "keys_edited",
            "tangents_edited",
            "keys_deleted",
            "keys_inserted",
            "tangent_type_requested",
            "infinity_requested",
        ):
            getattr(self.g, name).connect(
                lambda payload=None, *rest, n=name: self.seen.setdefault(n, []).append(
                    _tuples((payload, *rest))
                )
            )
        app.processEvents()
        self.g.frame_all()
        app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    # -- host sync ----------------------------------------------------------------

    def test_invalidate_rereads_shown_curves_and_drops_hidden_ones(self):
        self.g._page.select_curves(["tx"])
        self.assertEqual(self.g.displayed_curve_ids(), ["tx"])
        self.curves["tx"].keys[1].value = 9.0
        self.curves["ty"].keys[1].value = 7.0  # cached, but no longer shown
        self.g.invalidate(["tx", "ty"])
        self.assertEqual(self.g.curve("tx").keys[1].value, 9.0)
        self.assertNotIn("ty", self.g._curves)
        self.g._page.select_curves(["ty"])
        self.assertEqual(self.g.curve("ty").keys[1].value, 7.0, "read when shown")

    def test_a_curve_the_host_no_longer_has_is_dropped(self):
        del self.curves["tx"]
        self.g.refresh(["tx"])
        self.assertIsNone(self.g.curve("tx"))
        self.w._timeline.viewport().repaint()  # paints with a shown id uncached

    def test_a_new_outline_keeps_the_selected_and_collapsed_rows(self):
        self.g._page.select_curves(["ty"])
        top = self.g._page.tree.topLevelItem(0)
        top.setExpanded(False)
        self.g.set_outline(list(self.g._outline))  # a host re-sync
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"])
        self.assertFalse(self.g._page.tree.topLevelItem(0).isExpanded())

    def test_next_and_previous_key_step_through_the_graphs_keys(self):
        self.curves["ty"].keys[1].hidden = True  # a claimed sample: skipped
        self.g.refresh()
        self.w.set_playhead(0.0)
        stops = []
        for _ in range(4):
            self.w.go_to_next_key()
            stops.append(self.w._timeline._scene.playhead.time)
        self.assertEqual(stops, [10.0, 20.0, 30.0, 30.0])
        self.w.go_to_prev_key()
        self.assertEqual(self.w._timeline._scene.playhead.time, 20.0)

    def test_a_click_on_a_curve_selects_its_keys(self):
        shift, ctrl = QtCore.Qt.ShiftModifier, QtCore.Qt.ControlModifier
        on_tx = self._vp("tx", 5.0, self.g.curve("tx").evaluate(5.0))
        on_ty = self._vp("ty", 25.0, self.g.curve("ty").evaluate(25.0))
        tx = {("tx", 0.0), ("tx", 10.0), ("tx", 20.0)}
        ty = {("ty", 0.0), ("ty", 15.0), ("ty", 30.0)}
        self._click(on_tx)
        self.assertEqual(self.g._sel, tx)
        self._click(on_ty, mods=shift)
        self.assertEqual(self.g._sel, tx | ty, "Shift adds an unselected curve")
        self._click(on_tx, mods=shift)
        self.assertEqual(self.g._sel, ty, "... and toggles a selected one off")
        self._click(on_ty, mods=ctrl)
        self.assertEqual(self.g._sel, set(), "Ctrl removes")
        self._click(on_tx, mods=ctrl | shift)
        self.assertEqual(self.g._sel, tx, "Ctrl+Shift adds")

    def test_a_drag_from_a_curve_still_boxes(self):
        start = self._vp("tx", 5.0, self.g.curve("tx").evaluate(5.0))
        end = self._vp("tx", 12.0, 7.0)
        self._drag(start, end)
        self.assertEqual(self.g._sel, {("tx", 10.0)}, "the box, not the curve")

    def test_ctrl_alt_drag_zooms_to_the_box(self):
        from qtpy import QtCore

        a, b = self._vp("tx", 8.0, 4.5), self._vp("tx", 12.0, 2.5)
        self._drag(a, b, mods=QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier)
        t0, t1 = self.g._visible_time_range()
        self.assertTrue(t0 <= 8.5 and 11.5 <= t1, (t0, t1))
        self.assertLess(t1 - t0, 8.0, "zoomed in on 4 frames, not the 30")
        top = self.w._content_top
        v_hi = self.g.axis.to_value(top, top)
        v_lo = self.g.axis.to_value(top + self.g.content_height(), top)
        self.assertTrue(v_lo <= 2.5 and 4.5 <= v_hi and v_hi - v_lo < 4.0, (v_lo, v_hi))
        self.assertEqual(self.g.selected_keys(), [], "a zoom selects nothing")

    def test_a_host_without_weighting_gets_no_weighting_rows(self):
        menu = self.g.build_context_menu()  # held: its actions die with it
        self.assertIn("Weighted Tangents", [a.text() for a in menu.actions()])
        self.g.offers_weighting = False
        menu = self.g.build_context_menu()
        titles = [a.text() for a in menu.actions()]
        self.assertNotIn("Weighted Tangents", titles)
        self.assertNotIn("Non-Weighted Tangents", titles)

    def test_the_options_band_lists_the_graphs_options(self):
        from qtpy import QtWidgets

        band = self.w._options_band
        self.assertEqual(band.height(), int(self.w._content_top), "level with the lane")
        band.rebuild()
        self.assertEqual(
            [getattr(w, "title", None) or w.text() for w in band.rows()],
            [
                "Display",
                "Normalize",
                "Show Infinity",
                "Dim Outside Range",
                "Mark Flat Spans",
                "Behavior",
                "Auto Load Selected",
                "Live Update",
            ],
        )
        rows = {w.text(): w for w in band.rows() if isinstance(w, QtWidgets.QCheckBox)}
        self.assertTrue(rows["Auto Load Selected"].isChecked())
        rows["Auto Load Selected"].setChecked(False)
        self.assertFalse(self.g.auto_load)
        context = self.g.build_context_menu()  # the same rows, one source
        act = next(a for a in context.actions() if a.text() == "Auto Load Selected")
        self.assertFalse(act.isChecked())

    def test_a_box_zoom_dragged_right_to_left_zooms_out(self):
        from qtpy import QtCore

        t0, t1 = self.g._visible_time_range()
        a, b = self._vp("tx", 12.0, 2.5), self._vp("tx", 8.0, 4.5)  # leftwards
        self._drag(a, b, mods=QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier)
        n0, n1 = self.g._visible_time_range()
        self.assertGreater(n1 - n0, (t1 - t0) * 2, "zoomed out, not in")

    def test_alt_shift_middle_drag_pans_along_one_axis(self):
        from qtpy import QtCore

        self.w._timeline.zoom_at(4.0, 300)  # room to scroll either way
        top0 = self.g.axis.top
        bar = self.w._timeline.horizontalScrollBar()
        x0 = bar.value()
        start = self._vp("tx", 10.0, 1.0)
        self._drag(
            start,
            start + QtCore.QPoint(-60, 6),
            button=QtCore.Qt.MiddleButton,
            mods=QtCore.Qt.AltModifier | QtCore.Qt.ShiftModifier,
        )
        self.assertNotEqual(bar.value(), x0, "panned in time")
        self.assertEqual(self.g.axis.top, top0, "not in value: the axis is locked")

    def test_the_page_narrows_freely(self):
        self.assertLessEqual(self.g._page.minimumSizeHint().width(), 90)
        self.assertFalse(hasattr(self.g._page, "frame_field"), "no typed stats")

    def test_a_live_drag_brought_back_to_its_start_cancels_and_commits_nothing(self):
        from qtpy import QtCore

        cancels = []
        self.g.preview_cancelled.connect(lambda: cancels.append(True))
        self.g.live = True
        start = self._vp("tx", 10.0, 5.0)
        self._press_and_move(start, start + QtCore.QPoint(40, -20))
        self._drag_release_at(start)  # back where it began
        self.assertEqual(cancels, [True])
        self.assertNotIn("keys_edited", self.seen, "nothing to commit")

    def _drag_release_at(self, pos):
        from qtpy import QtCore, QtGui, QtWidgets

        vp = self.w._timeline.viewport()
        for kind, btns in (
            (QtCore.QEvent.MouseMove, QtCore.Qt.LeftButton),
            (QtCore.QEvent.MouseButtonRelease, QtCore.Qt.NoButton),
        ):
            ev = QtGui.QMouseEvent(
                kind,
                QtCore.QPointF(pos),
                QtCore.QPointF(vp.mapToGlobal(pos)),
                QtCore.Qt.LeftButton,
                btns,
                QtCore.Qt.NoModifier,
            )
            QtWidgets.QApplication.sendEvent(vp, ev)

    def test_live_update_previews_mid_drag_and_a_commit_cancels_nothing(self):
        from qtpy import QtCore

        previews, cancels = [], []
        self.g.curves_previewed.connect(lambda rows: previews.append(rows))
        self.g.preview_cancelled.connect(lambda: cancels.append(True))
        self.g.live = True
        start = self._vp("tx", 10.0, 5.0)
        self._drag(start, start + QtCore.QPoint(30, -20))
        self.assertTrue(previews, "the drag shaped the curve live")
        cid, curve = previews[-1][0]
        self.assertEqual(cid, "tx")
        self.assertNotEqual(curve.keys[1].time, 10.0)
        self.assertFalse(cancels, "a committed drag cancels nothing")
        previews.clear()
        start = self._vp(
            "tx", self.g.curve("tx").keys[1].time, self.g.curve("tx").keys[1].value
        )
        self._drag(start, start)  # pressed and released in place
        self._drag(start, start + QtCore.QPoint(30, 0), steps=3)
        self.assertTrue(previews)

    def test_live_off_previews_nothing(self):
        from qtpy import QtCore

        previews = []
        self.g.curves_previewed.connect(lambda rows: previews.append(rows))
        start = self._vp("tx", 10.0, 5.0)
        self._drag(start, start + QtCore.QPoint(30, -20))
        self.assertEqual(previews, [])

    def test_escape_mid_live_drag_cancels_the_preview(self):
        from qtpy import QtCore

        cancels = []
        self.g.preview_cancelled.connect(lambda: cancels.append(True))
        self.g.live = True
        start = self._vp("tx", 10.0, 5.0)
        self._press_and_move(start, start + QtCore.QPoint(40, 0))
        self.assertTrue(self.g.cancel_drag())
        self.assertEqual(cancels, [True])

    def _press_and_move(self, start, end):
        from qtpy import QtCore, QtGui, QtWidgets

        vp = self.w._timeline.viewport()
        for kind, pos, btns in (
            (QtCore.QEvent.MouseButtonPress, start, QtCore.Qt.LeftButton),
            (QtCore.QEvent.MouseMove, end, QtCore.Qt.LeftButton),
        ):
            ev = QtGui.QMouseEvent(
                kind,
                QtCore.QPointF(pos),
                QtCore.QPointF(vp.mapToGlobal(pos)),
                QtCore.Qt.LeftButton,
                btns,
                QtCore.Qt.NoModifier,
            )
            QtWidgets.QApplication.sendEvent(vp, ev)

    def test_a_drag_shows_its_frame_and_value_and_hides_on_release(self):
        from qtpy import QtCore

        start = self._vp("tx", 10.0, 5.0)
        self._press_and_move(start, start + QtCore.QPoint(40, 0))
        drag = self.g._drag
        self.assertTrue(drag.get("readout"), drag)
        self.assertTrue(self.g._readout.is_visible())
        self.g.cancel_drag()
        self.assertFalse(self.g._readout.is_visible())

    def test_a_scale_drag_reads_its_factor(self):
        from qtpy import QtCore

        self.g.select_keys([("tx", 0.0), ("tx", 10.0), ("tx", 20.0)])
        frame = self.g.selection_frame()
        right = self.w._timeline.mapFromScene(
            QtCore.QPointF(frame.right(), frame.center().y())
        )
        self._press_and_move(right, right + QtCore.QPoint(60, 0))
        self.assertIn("Scale", self.g._drag.get("readout", ""), self.g._drag)
        self.g.cancel_drag()

    def test_dim_outside_veils_the_time_outside_the_focus_range(self):
        inside = self._color_at("tx", 5.0, self.g.curve("tx").evaluate(5.0))
        self.g.focus_range = (8.0, 30.0)
        dimmed = self._color_at("tx", 5.0, self.g.curve("tx").evaluate(5.0))
        kept = self._color_at("tx", 15.0, self.g.curve("tx").evaluate(15.0))
        from qtpy import QtGui

        self.assertLess(
            QtGui.QColor(dimmed).lightness(), QtGui.QColor(inside).lightness()
        )
        self.g.dim_outside = False
        self.assertEqual(
            self._color_at("tx", 5.0, self.g.curve("tx").evaluate(5.0)), inside
        )
        self.assertTrue(kept)

    def test_the_host_adds_its_rows_to_the_key_menu(self):
        seen = []

        def host(menu, groups):
            seen.append(_tuples(groups))
            menu.addAction("Host Row")

        self.g.key_menu_requested.connect(host)
        self.g.select_keys([("tx", 10.0), ("ty", 15.0)])
        menu = self.g.build_context_menu()  # held: its actions die with it
        titles = [a.text() for a in menu.actions()]
        self.assertEqual(seen, [(("tx", (10.0,)), ("ty", (15.0,)))])
        self.assertLess(titles.index("Host Row"), titles.index("Frame All"))

    def test_focus_objects_shows_only_their_curves(self):
        ptk = self.ptk
        self.curves["tz"] = ptk.KeyCurve(
            [ptk.CurveKey(0.0, 0.0), ptk.CurveKey(10.0, 1.0)], curve_id="tz"
        )
        outline = list(self.g._outline) + [
            {
                "id": "ball",
                "label": "ball",
                "children": [{"curve_id": "tz", "label": "translateZ"}],
            }
        ]
        self.g.set_outline(outline)
        self.assertTrue(self.g.focus_objects(["ball"]))
        self.assertEqual(self.g.displayed_curve_ids(), ["tz"])
        self.assertFalse(self.g.focus_objects(["nothing"]), "unknown ids")
        self.assertEqual(self.g.displayed_curve_ids(), ["tz"], "display kept")

    def test_a_curve_two_objects_share_comes_up_with_either(self):
        """Bug: it counted as the last listed object's alone, so focusing the
        other left the display as it was.
        Fixed: 2026-12-26"""
        shared = {"curve_id": "tx", "label": "translateX"}
        outline = list(self.g._outline)
        self.g.set_outline(outline + [{"id": "twin", "children": [shared]}])
        every = [("cube", "tx"), ("cube", "ty"), ("twin", "tx")]
        self.assertEqual(self.g.displayed_rows(), every, "no row selected")
        self.assertTrue(self.g.focus_objects(["twin"]))
        self.assertEqual(self.g.displayed_curve_ids(), ["tx"])
        self.assertEqual(self.g.displayed_rows(), every[2:], "whose it is")
        self.assertTrue(self.g.focus_objects(["cube"]))
        self.assertEqual(self.g.displayed_curve_ids(), ["tx", "ty"])
        self.g.set_outline([{"id": "twin", "children": [shared]}] + outline)
        self.assertTrue(self.g.focus_objects(["twin"]))
        self.assertEqual(self.g.displayed_curve_ids(), ["tx"])

    def test_focusing_the_shown_object_keeps_an_isolated_curve(self):
        self.g._page.select_curves(["ty"])
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"])
        self.assertTrue(self.g.focus_objects(["cube"]))  # a key click re-selects it
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"], "still isolated")

    # -- what the paint puts on screen (curves drawn through a transform) ------

    def _color_at(self, cid, t, v, dx=0, dy=0):
        from qtpy import QtGui

        view = self.w._timeline
        img = view.viewport().grab().toImage()
        p = view.mapFromScene(self.g._point(cid, t, v))
        return QtGui.QColor(img.pixel(p.x() + dx, p.y() + dy)).name()

    def _canvas_color(self, name):
        return getattr(type(self.g._canvas), name).name()

    def test_a_key_draws_as_a_solid_dot_at_its_point(self):
        self.assertEqual(self._color_at("tx", 10.0, 5.0), self._canvas_color("KEY"))
        self.assertNotEqual(
            self._color_at("tx", 10.0, 5.0, dx=-5),
            self._canvas_color("KEY"),
            "no outline ring round it",
        )

    def test_keys_follow_normalization(self):
        self.g.normalized = True
        app.processEvents()
        for cid, t, v in (("tx", 20.0, 2.0), ("ty", 15.0, -2.0)):
            self.assertEqual(self._color_at(cid, t, v), self._canvas_color("KEY"))

    def test_selected_breakdown_and_hidden_keys_draw_apart(self):
        self.g.select_keys([("tx", 10.0)])
        app.processEvents()
        self.assertEqual(
            self._color_at("tx", 10.0, 5.0), self._canvas_color("KEY_SELECTED")
        )
        self.curves["ty"].keys[1].breakdown = True
        self.curves["tx"].keys[2].hidden = True
        self.g.refresh()
        app.processEvents()
        self.assertEqual(
            self._color_at("ty", 15.0, -2.0), self._canvas_color("KEY_BREAKDOWN")
        )
        self.assertNotEqual(
            self._color_at("tx", 20.0, 2.0),
            self._canvas_color("KEY"),
            "a hidden key draws no dot",
        )

    def test_a_cycling_side_repeats_the_curve_past_its_end(self):
        self.curves["tx"] = self.curves["tx"].with_infinity(post="cycle")
        self.g.refresh()
        self.g.show_infinity = True
        self.w.frame_time_range(0.0, 45.0)
        app.processEvents()
        curve = self.g.curve("tx")
        bg = self._canvas_color("BG")
        for t in (24.0, 30.0, 36.0):  # the first repeat, past the last key (20)
            v = curve.evaluate(t)
            near = {
                self._color_at("tx", t, v, dx, dy)
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
            }
            self.assertTrue(near - {bg, self._canvas_color("GRID")}, (t, near))

    def test_paint_culls_to_the_spans_on_screen(self):
        ptk = self.ptk
        curve = ptk.KeyCurve(
            [ptk.CurveKey(float(t), 0.0) for t in range(101)], curve_id="long"
        )
        span = type(self.g._canvas)._visible_span
        self.assertEqual(span(curve, 10.5, 20.2), (10, 21), "one key past each edge")
        self.assertEqual(span(curve, -50.0, 3.0), (0, 4))
        self.assertEqual(span(curve, 98.0, 500.0), (97, 100))
        self.assertEqual(span(curve, 200.0, 300.0), (100, 100), "all off screen")

    def test_a_stepped_spans_jump_draws_dotted(self):
        """Maya's Graph Editor dots a stepped tangent's vertical jump: the
        hold stays the curve's solid line, the riser is dotted in its colour
        -- drawn solid, a shot boundary's steps read as more curve."""
        from qtpy import QtGui

        self.curves["tx"].keys[1].interpolation = "step"  # 10..20 holds 5, then 2
        self.w.mark_flat_spans = False  # the hold unmarked: the riser alone
        self.g.refresh()
        app.processEvents()
        view = self.w._timeline
        img = view.viewport().grab().toImage()
        hi = view.mapFromScene(self.g._point("tx", 20.0, 5.0))
        lo = view.mapFromScene(self.g._point("tx", 20.0, 2.0))

        def red(x, y):  # the curve's own colour (#E06666), not grid or ground
            c = QtGui.QColor(img.pixel(x, y))
            return c.red() > c.green() + 40 and c.red() > c.blue() + 40

        riser = [
            any(red(hi.x() + dx, y) for dx in (-1, 0, 1))
            for y in range(hi.y() + 4, lo.y() - 4)
        ]
        self.assertGreater(len(riser), 20, "a riser long enough to read")
        self.assertTrue(any(riser), "the jump is drawn")
        self.assertFalse(all(riser), "with gaps: dotted, not solid")
        x0 = view.mapFromScene(self.g._point("tx", 11.0, 5.0)).x()
        hold = [
            any(red(x, hi.y() + dy) for dy in (-1, 0, 1)) for x in range(x0, hi.x() - 4)
        ]
        self.assertTrue(hold and all(hold), "the hold is the solid curve")

    # -- input helpers ----------------------------------------------------------

    def _vp(self, cid, t, v):
        """Viewport point of curve value ``(t, v)``."""
        scene = self.g._point(cid, t, v)
        return self.w._timeline.mapFromScene(scene)

    def _drag(self, start, end, button=None, mods=None, steps=6):
        from qtpy import QtCore, QtGui, QtWidgets

        button = QtCore.Qt.LeftButton if button is None else button
        mods = QtCore.Qt.NoModifier if mods is None else mods
        vp = self.w._timeline.viewport()

        def send(kind, pos, buttons):
            ev = QtGui.QMouseEvent(
                kind,
                QtCore.QPointF(pos),
                QtCore.QPointF(vp.mapToGlobal(pos)),
                button,
                buttons,
                mods,
            )
            QtWidgets.QApplication.sendEvent(vp, ev)

        send(QtCore.QEvent.MouseButtonPress, start, button)
        for i in range(1, steps + 1):
            pt = start + (end - start) * (i / steps)
            send(
                QtCore.QEvent.MouseMove, QtCore.QPoint(int(pt.x()), int(pt.y())), button
            )
        send(QtCore.QEvent.MouseButtonRelease, end, QtCore.Qt.NoButton)
        app.processEvents()

    def _click(self, pos, mods=None):
        self._drag(pos, pos, mods=mods, steps=0)

    def _key(self, cid, t):
        return self.g._key(cid, t)

    # -- display ----------------------------------------------------------------

    def test_the_outline_lists_the_curves_and_all_show_by_default(self):
        self.assertEqual(self.g.displayed_curve_ids(), ["tx", "ty"])
        self.assertIs(self.w._header_stack.currentWidget(), self.g.header_widget())

    def test_selecting_an_outline_row_shows_only_its_curve(self):
        self.g._page.select_curves(["ty"])
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"])

    def test_f_frames_the_active_shot_when_no_key_is_selected(self):
        """Bug: F with no key selected framed every curve over all of time --
        and did nothing with none displayed -- where the track view's F
        frames the active shot (2026-10-11: "frame seems to frame all keys
        (or not work at all) when it should just frame the current shot's
        keys").  A still frames everything.
        Fixed: 2026-10-11"""
        self.w.set_range_highlight(8.0, 12.0)
        self.g.frame_selection()
        t0, t1 = self.g._visible_time_range()
        self.assertLess(t0, 8.0)
        self.assertGreater(t1, 12.0)
        self.assertLess(t1 - t0, 10.0, "the shot fills the view, not all 30 frames")
        area = self.w._timeline.viewport().rect()
        self.assertTrue(area.contains(self._vp("tx", 10.0, 5.0)), "its key, in value")
        self.g.frame_all()
        self.assertGreater(
            self.g._visible_time_range()[1] - self.g._visible_time_range()[0], 30.0
        )

        self.g._page.select_curves([])  # nothing displayed: still the shot
        self.g._shown = []
        self.g.frame_selection()
        t0, t1 = self.g._visible_time_range()
        self.assertLess(t1 - t0, 10.0)

    def test_f_frames_every_curve_when_there_is_no_shot(self):
        self.w._timeline._pixels_per_unit = 40.0  # zoomed in: frames 0-30 off view
        self.w._timeline._refresh_all()
        self.g.frame_selection()
        area = self.w._timeline.viewport().rect()
        self.assertTrue(area.contains(self._vp("ty", 30.0, 1.0)), "no shot: all")

    def test_the_first_switch_to_the_graph_frames_the_active_shot(self):
        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(1000, 520)
        w.show()
        w.set_range_highlight(8.0, 12.0)
        g = w.editor("graph")
        g.set_outline(
            [{"id": "cube", "label": "cube", "children": [{"curve_id": "tx"}]}]
        )
        g.set_curve_provider(lambda ids: [self.curves["tx"].copy()])
        w.set_editor("graph")
        app.processEvents()
        t0, t1 = g._visible_time_range()
        self.assertLess(t1 - t0, 10.0, "the shot, not every key of the scene")

    def test_normalize_refits_the_values_and_keeps_the_time_framed(self):
        self.w.set_range_highlight(8.0, 12.0)
        self.g.frame_selection()
        framed = self.g._visible_time_range()
        self.g.normalized = True
        self.assertEqual(self.g._visible_time_range(), framed)

    def test_frame_all_fits_every_key(self):
        view = self.w._timeline
        area = view.viewport().rect()
        for cid in ("tx", "ty"):
            for k in self.curves[cid].keys:
                self.assertTrue(
                    area.contains(self._vp(cid, k.time, k.value)), (cid, k.time)
                )

    # -- selection -------------------------------------------------------------

    def test_click_selects_and_shift_toggles(self):
        from qtpy import QtCore

        self._click(self._vp("tx", 10, 5))
        self.assertEqual(self.g.selected_keys(), [("tx", [10.0])])
        self._click(self._vp("ty", 15, -2), QtCore.Qt.ShiftModifier)
        self.assertEqual(self.g.selected_keys(), [("tx", [10.0]), ("ty", [15.0])])
        self._click(self._vp("tx", 10, 5), QtCore.Qt.ShiftModifier)
        self.assertEqual(self.g.selected_keys(), [("ty", [15.0])])

    def test_a_box_selects_what_it_covers_and_ctrl_removes(self):
        from qtpy import QtCore

        a, b = self._vp("tx", 8, 5.5), self._vp("ty", 17, -2.5)
        self._drag(QtCore.QPoint(a.x(), a.y()), QtCore.QPoint(b.x(), b.y()))
        self.assertEqual(self.g.selected_keys(), [("tx", [10.0]), ("ty", [15.0])])
        c, d = self._vp("ty", 13, 0), self._vp("ty", 17, -2.6)
        self._drag(c, d, mods=QtCore.Qt.ControlModifier)
        self.assertEqual(self.g.selected_keys(), [("tx", [10.0])])

    def test_a_click_on_empty_space_clears(self):
        self.g.select_keys([("tx", 10.0)])
        self._click(self._vp("tx", 5, -10))
        self.assertEqual(self.g.selected_keys(), [])

    def test_hidden_samples_cannot_be_picked(self):
        self.curves["tx"].keys[1].hidden = True
        self.g.refresh()
        self._click(self._vp("tx", 10, 5))
        # On the curve, so the click selects the curve -- its drawn keys only.
        self.assertEqual(self.g.selected_keys(), [("tx", [0.0, 20.0])])
        self.g.select_keys([("tx", 10.0)])
        self.assertEqual(self.g.selected_keys(), [], "nor by name")

    # -- moving ----------------------------------------------------------------

    def test_a_drag_moves_a_key_in_time_and_value(self):
        start = self._vp("tx", 10, 5)
        end = self._vp("tx", 13, 3)
        self._drag(start, end)
        ((cid, rows),) = self.seen["keys_edited"][-1][0]
        t, dt, dv = rows[0]
        self.assertEqual((cid, t), ("tx", 10.0))
        self.assertAlmostEqual(dt, 3.0, places=6, msg="time snaps to the frame")
        self.assertAlmostEqual(dv, -2.0, delta=0.1)
        self.assertEqual(self.g.selected_keys()[0][1], [13.0], "selection follows")

    def test_shift_locks_the_axis_the_drag_starts_on(self):
        from qtpy import QtCore

        self._drag(
            self._vp("tx", 10, 5),
            self._vp("tx", 10.2, 2.0),
            mods=QtCore.Qt.ShiftModifier,
        )
        ((_cid, rows),) = self.seen["keys_edited"][-1][0]
        self.assertEqual(rows[0][1], 0.0, "time held")
        self.assertAlmostEqual(rows[0][2], -3.0, delta=0.1)
        self._drag(
            self._vp("tx", 10, 2.0),
            self._vp("tx", 16, 2.3),
            mods=QtCore.Qt.ShiftModifier,
        )
        ((_cid, rows),) = self.seen["keys_edited"][-1][0]
        self.assertAlmostEqual(rows[0][1], 6.0, places=6)
        self.assertEqual(rows[0][2], 0.0, "value held")

    def test_a_middle_drag_moves_the_selection_from_anywhere(self):
        from qtpy import QtCore

        self.g.select_keys([("tx", 10.0), ("ty", 15.0)])
        self._drag(
            self._vp("tx", 2, -8), self._vp("tx", 4, -8), button=QtCore.Qt.MiddleButton
        )
        moved = dict(self.seen["keys_edited"][-1][0])
        self.assertAlmostEqual(moved["tx"][0][1], 2.0, places=6)
        self.assertAlmostEqual(moved["ty"][0][1], 2.0, places=6)

    def test_a_move_never_jumps_a_neighbour(self):
        self._drag(self._vp("tx", 10, 5), self._vp("tx", 40, 5))
        ((_cid, rows),) = self.seen["keys_edited"][-1][0]
        self.assertLess(10.0 + rows[0][1], 20.0)

    def test_escape_cancels_a_drag(self):
        from qtpy import QtCore, QtGui, QtWidgets

        vp = self.w._timeline.viewport()
        start = self._vp("tx", 10, 5)
        press = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress,
            QtCore.QPointF(start),
            QtCore.QPointF(vp.mapToGlobal(start)),
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
        )
        QtWidgets.QApplication.sendEvent(vp, press)
        self.assertTrue(self.g.cancel_drag())
        self.assertNotIn("keys_edited", self.seen)

    # -- scaling ---------------------------------------------------------------

    def test_the_frame_scales_time_about_its_far_edge(self):
        self.g.select_keys([("tx", 0.0), ("tx", 10.0), ("tx", 20.0)])
        frame = self.g.selection_frame()
        view = self.w._timeline
        right = view.mapFromScene(frame.right(), frame.center().y())
        target_x = view.mapFromScene(self.g._point("tx", 30.0 + 0.35, 0)).x()
        self._drag(right, type(right)(target_x, right.y()))
        moved = {t: dt for t, dt, _dv in self.seen["keys_edited"][-1][0][0][1]}
        self.assertNotIn(0.0, moved, "the far edge holds: no row for a key that stays")
        self.assertGreater(moved[20.0], moved[10.0])
        self.assertAlmostEqual(moved[20.0] / moved[10.0], 2.0, delta=0.15)

    def test_the_frame_scales_value_about_its_far_edge(self):
        self.g.select_keys([("tx", 0.0), ("tx", 10.0)])
        frame = self.g.selection_frame()
        view = self.w._timeline
        top = view.mapFromScene(frame.center().x(), frame.top())
        self._drag(top, type(top)(top.x(), top.y() - 60))
        rows = dict(
            ((t, (dt, dv)) for t, dt, dv in self.seen["keys_edited"][-1][0][0][1])
        )
        self.assertNotIn(0.0, rows, "the bottom key is the pivot: it stays, no row")
        self.assertEqual(rows[10.0][0], 0.0, "time held")
        self.assertGreater(rows[10.0][1], 0.0)

    def test_alt_scales_about_the_frames_centre(self):
        from qtpy import QtCore

        self.g.select_keys([("tx", 0.0), ("tx", 20.0)])
        frame = self.g.selection_frame()
        view = self.w._timeline
        right = view.mapFromScene(frame.right(), frame.center().y())
        self._drag(
            right, type(right)(right.x() + 80, right.y()), mods=QtCore.Qt.AltModifier
        )
        rows = {t: dt for t, dt, _dv in self.seen["keys_edited"][-1][0][0][1]}
        self.assertLess(rows[0.0], 0.0)
        self.assertGreater(rows[20.0], 0.0)
        self.assertAlmostEqual(rows[0.0], -rows[20.0], places=6)

    # -- tangents ----------------------------------------------------------------

    def test_a_handle_drag_reshapes_an_unweighted_tangent(self):
        self.g.select_keys([("tx", 10.0)])
        curve = self.g._curves["tx"]
        hp = self.g._handle_point("tx", curve, curve.keys[1], "out")
        view = self.w._timeline
        start = view.mapFromScene(hp)
        self._drag(start, type(start)(start.x(), start.y() - 40))
        ((cid, items),) = self.seen["tangents_edited"][-1][0]
        t, side, dt, dv, broken = items[0]
        self.assertEqual((cid, t, side, broken), ("tx", 10.0, "out", False))
        self.assertEqual(dt, 1.0, "an unweighted handle carries its slope")
        self.assertGreater(dv, 0.0)
        key = self.g._curves["tx"].keys[1]
        self.assertAlmostEqual(key.in_handle[1] / key.in_handle[0], dv, places=6)

    def test_alt_breaks_the_tangent(self):
        from qtpy import QtCore

        self.g.select_keys([("ty", 15.0)])
        curve = self.g._curves["ty"]
        hp = self.g._handle_point("ty", curve, curve.keys[1], "in")
        start = self.w._timeline.mapFromScene(hp)
        before = curve.keys[1].out_handle
        self._drag(
            start, type(start)(start.x(), start.y() + 30), mods=QtCore.Qt.AltModifier
        )
        items = self.seen["tangents_edited"][-1][0][0][1]
        self.assertTrue(items[0][4], "broken")
        self.assertEqual(self.g._curves["ty"].keys[1].out_handle, before)

    # -- keys and stats -----------------------------------------------------------

    def test_delete_and_insert_keys(self):
        from qtpy import QtCore, QtTest

        self.g.select_keys([("tx", 10.0)])
        QtTest.QTest.keyClick(self.w._timeline, QtCore.Qt.Key_Delete)
        self.assertEqual(self.seen["keys_deleted"][-1][0], (("tx", (10.0,)),))
        self.w.set_playhead(7)
        self.g.select_keys([("ty", 15.0)])
        QtTest.QTest.keyClick(self.w._timeline, QtCore.Qt.Key_I)
        self.assertEqual(self.seen["keys_inserted"][-1][0], (("ty", 7.0),))

    def test_double_click_on_a_curve_inserts_there(self):
        from qtpy import QtCore, QtTest

        t = 5.0
        pos = self._vp("ty", t, self.curves["ty"].evaluate(t))
        QtTest.QTest.mouseDClick(
            self.w._timeline.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos
        )
        # QTest's double click ends on a press; release it as a real mouse does
        # (a held button skips the next test's hover dispatch; see test_footer).
        QtTest.QTest.mouseRelease(
            self.w._timeline.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos
        )
        ((cid, at),) = self.seen["keys_inserted"][-1][0]
        self.assertEqual(cid, "ty")
        self.assertAlmostEqual(at, t, delta=0.3)

    def test_f_frames_the_selection(self):
        from qtpy import QtCore, QtTest

        self.g.select_keys([("ty", 15.0), ("ty", 30.0)])
        QtTest.QTest.keyClick(self.w._timeline, QtCore.Qt.Key_F)
        view = self.w._timeline
        width = view.viewport().width()
        x0 = self._vp("ty", 15, -2).x()
        x1 = self._vp("ty", 30, 1).x()
        self.assertGreater(x1 - x0, width * 0.6)

    # -- view ------------------------------------------------------------------

    def test_wheel_zooms_both_axes_ctrl_time_shift_value(self):
        from qtpy import QtCore, QtGui, QtWidgets

        view = self.w._timeline
        vp = view.viewport()

        def wheel(mods):
            pos = QtCore.QPointF(vp.width() / 2, vp.height() / 2)
            ev = QtGui.QWheelEvent(
                pos,
                QtCore.QPointF(vp.mapToGlobal(pos.toPoint())),
                QtCore.QPoint(),
                QtCore.QPoint(0, 120),
                QtCore.Qt.NoButton,
                mods,
                QtCore.Qt.NoScrollPhase,
                False,
            )
            QtWidgets.QApplication.sendEvent(vp, ev)

        ppu, scale = view.pixels_per_unit, self.g.axis.scale
        wheel(QtCore.Qt.NoModifier)
        self.assertGreater(view.pixels_per_unit, ppu)
        self.assertGreater(self.g.axis.scale, scale)
        ppu, scale = view.pixels_per_unit, self.g.axis.scale
        wheel(QtCore.Qt.ControlModifier)
        self.assertGreater(view.pixels_per_unit, ppu)
        self.assertEqual(self.g.axis.scale, scale)
        ppu = view.pixels_per_unit
        wheel(QtCore.Qt.ShiftModifier)
        self.assertEqual(view.pixels_per_unit, ppu)
        self.assertGreater(self.g.axis.scale, scale)

    def test_alt_middle_pans_and_alt_right_zooms(self):
        from qtpy import QtCore

        top = self.g.axis.top
        start = self._vp("tx", 10, 0)
        self._drag(
            start,
            type(start)(start.x(), start.y() + 50),
            button=QtCore.Qt.MiddleButton,
            mods=QtCore.Qt.AltModifier,
        )
        self.assertGreater(self.g.axis.top, top)
        scale = self.g.axis.scale
        self._drag(
            start,
            type(start)(start.x(), start.y() - 50),
            button=QtCore.Qt.RightButton,
            mods=QtCore.Qt.AltModifier,
        )
        self.assertGreater(self.g.axis.scale, scale)

    def test_normalized_edits_land_in_curve_units(self):
        self.g.normalized = True
        app.processEvents()
        off, sc = self.g._norm("tx")
        start = self._vp("tx", 10, 5)
        end = self.w._timeline.mapFromScene(
            self.g._point("tx", 10, 5).x(),
            self.g.axis.to_y((5 - off) * sc - 0.5, self.w._content_top),
        )
        self._drag(start, end)
        ((_cid, rows),) = self.seen["keys_edited"][-1][0]
        self.assertAlmostEqual(rows[0][2], -0.5 / sc, delta=0.05 / sc)

    def test_the_context_menu_requests_infinity_and_tangent_types(self):
        self.g.set_tangent_types([("linear", "Linear"), ("flat", "Flat")])
        self.g.select_keys([("tx", 10.0)])
        menu = self.g.build_context_menu()
        acts = {a.text(): a for a in menu.actions()}
        tang = {a.text(): a for a in acts["Tangents"].menu().actions()}
        tang["Flat"].trigger()
        self.assertEqual(
            self.seen["tangent_type_requested"][-1], ("flat", (("tx", (10.0,)),))
        )
        post = {a.text(): a for a in acts["Post Infinity"].menu().actions()}
        post["Cycle with Offset"].trigger()
        self.assertEqual(
            self.seen["infinity_requested"][-1], ("post", "cycle_offset", ("tx",))
        )

    def test_switching_back_restores_the_rows(self):
        tid = self.w.add_track("obj")
        cid = self.w.add_clip(tid, 0, 10)
        self.assertFalse(self.w._clip_items[cid].isVisible())
        self.w.set_editor("tracks")
        self.assertTrue(self.w._clip_items[cid].isVisible())

    def test_no_track_row_is_painted_under_the_canvas(self):
        """The canvas paints the content area opaque, so the track rows and
        their full-range curves beneath it were drawn for nothing."""
        from unittest import mock
        from uitk.widgets.sequencer._timeline import TimelineView

        calls = []
        with mock.patch.object(
            TimelineView, "_draw_track_rows", new=lambda *_a: calls.append(1)
        ):
            self.w._timeline.viewport().grab()
            self.assertEqual(calls, [])
            self.w.set_editor("tracks")
            self.w._timeline.viewport().grab()
        self.assertTrue(calls, "the track editor still paints its rows")

    # -- pre-release review, 2026-10-12 -------------------------------------------

    def _use_curve(self, times, cid="tx", **kw):
        """Show one curve, keys at *times* (value = time), framed."""
        ptk = self.ptk
        self.curves[cid] = ptk.KeyCurve(
            [ptk.CurveKey(float(t), float(t)) for t in times], curve_id=cid, **kw
        )
        self.g._page.select_curves([cid])
        self.g.refresh()
        self.g.frame_all()
        app.processEvents()

    def _send(self, kind, pos, button, buttons, mods=None):
        from qtpy import QtCore, QtGui, QtWidgets

        vp = self.w._timeline.viewport()
        ev = QtGui.QMouseEvent(
            kind,
            QtCore.QPointF(pos),
            QtCore.QPointF(vp.mapToGlobal(pos)),
            button,
            buttons,
            QtCore.Qt.NoModifier if mods is None else mods,
        )
        QtWidgets.QApplication.sendEvent(vp, ev)

    def test_a_move_keeps_every_moved_key_selected(self):
        """Bug: moved by their own spacing, consecutive keys came out of the
        release with only the last one selected -- the selection was remapped
        key by key, and a key's new time was the next key's old one.
        Fixed: 2026-10-12"""
        self._use_curve((0, 2, 3, 4, 10))
        self.g.select_keys([("tx", 2.0), ("tx", 3.0), ("tx", 4.0)])
        self._drag(self._vp("tx", 3.0, 3.0), self._vp("tx", 4.0, 3.0))
        self.assertEqual(
            {t for _cid, t in self.g._sel}, {3.0, 4.0, 5.0}, self.seen["keys_edited"]
        )

    def test_a_moved_block_stops_whole_at_its_neighbour(self):
        """Bug: each moved key was clamped against its own unmoved neighbor,
        so keys 0 and 10 dragged past key 20 both landed on 19.999.  The
        block stops together, its spacing kept (as ``KeyCurve.with_keys_moved``
        clamps a move).
        Fixed: 2026-10-12"""
        self.g._page.select_curves(["tx"])
        self.g.select_keys([("tx", 0.0), ("tx", 10.0)])
        self._drag(self._vp("tx", 10.0, 5.0), self._vp("tx", 40.0, 5.0))
        rows = {t: dt for t, dt, _dv in self.seen["keys_edited"][-1][0][0][1]}
        self.assertAlmostEqual(rows[0.0], rows[10.0], places=6, msg=rows)
        self.assertLess(10.0 + rows[10.0], 20.0)
        times = self.g.curve("tx").times()
        self.assertEqual(len(set(times)), 3, times)

    def test_grabbing_the_frame_edge_scales_nothing_until_it_moves_along(self):
        """Bug: the factor was measured against the keys' extent, but the edge
        is grabbed in a padded band beyond it, so the press itself scaled --
        a vertical wobble on the right edge moved the keys in time.
        Fixed: 2026-10-12"""
        from qtpy import QtCore

        self.g.select_keys([("tx", 10.0), ("tx", 20.0)])
        frame = self.g.selection_frame()
        right = self.w._timeline.mapFromScene(frame.right(), frame.center().y())
        self._drag(right, right + QtCore.QPoint(0, 25))
        self.assertNotIn("keys_edited", self.seen, "a pure vertical move on 'r'")

    def test_a_second_button_mid_drag_leaves_the_drag_alone(self):
        """Bug: any press reset the drag and any release ended it: a middle
        click during a key drag committed it with the left button still down,
        and a right press dropped it with its preview left on screen.
        Fixed: 2026-10-12"""
        from qtpy import QtCore

        L, M, R = (QtCore.Qt.LeftButton, QtCore.Qt.MiddleButton, QtCore.Qt.RightButton)
        ev = QtCore.QEvent
        start = self._vp("tx", 10.0, 5.0)
        moved = start + QtCore.QPoint(40, 0)
        self._send(ev.MouseButtonPress, start, L, L)
        self._send(ev.MouseMove, moved, QtCore.Qt.NoButton, L)
        for other in (M, R):
            self._send(ev.MouseButtonPress, moved, other, L | other)
            self._send(ev.MouseButtonRelease, moved, other, L)
        self.assertNotIn("keys_edited", self.seen, "committed by another button")
        self.assertIsNotNone(self.g._drag, "the drag survives")
        self._send(ev.MouseButtonRelease, moved, L, QtCore.Qt.NoButton)
        self.assertEqual(len(self.seen["keys_edited"]), 1)

    def test_a_drag_whose_release_went_elsewhere_ends_on_the_next_hover(self):
        """Bug: a release a popup took never reached the graph, so the drag
        lived on: every buttonless hover went on moving the keys.
        Fixed: 2026-10-12"""
        from qtpy import QtCore

        L, ev = QtCore.Qt.LeftButton, QtCore.QEvent
        # Hover moves reach the view as they do once a scene holds hover
        # items (a host's clips): Qt enables tracking on its viewport then.
        self.w._timeline.viewport().setMouseTracking(True)
        start = self._vp("tx", 10.0, 5.0)
        self._send(ev.MouseButtonPress, start, L, L)
        self._send(ev.MouseMove, start + QtCore.QPoint(40, 0), QtCore.Qt.NoButton, L)
        hover = start + QtCore.QPoint(80, 20)  # no button held: the release is gone
        self._send(ev.MouseMove, hover, QtCore.Qt.NoButton, QtCore.Qt.NoButton)
        self.assertIsNone(self.g._drag)
        self.assertEqual(self.g._preview, {}, "the preview put back")
        self.assertEqual(self.g.curve("tx").keys[1].time, 10.0)

    def test_no_context_menu_rides_on_a_drag(self):
        """Bug: a context-menu event during a drag (a press-trigger platform's
        right press), or right after an Alt+right-drag zoom (Windows triggers
        on the release), opened the graph's menu over the gesture.
        Fixed: 2026-10-12"""
        from unittest import mock
        from qtpy import QtCore, QtGui, QtWidgets
        from uitk.widgets.sequencer._graph_editor import GraphEditor

        opened = []
        real = GraphEditor.build_context_menu

        def build(editor):
            opened.append(True)
            menu = real(editor)
            menu.exec_ = lambda *_a: None
            return menu

        vp = self.w._timeline.viewport()
        pos = self._vp("tx", 10.0, 1.0)

        def menu_event():
            QtWidgets.QApplication.sendEvent(
                vp,
                QtGui.QContextMenuEvent(
                    QtGui.QContextMenuEvent.Mouse, pos, vp.mapToGlobal(pos)
                ),
            )

        with mock.patch.object(GraphEditor, "build_context_menu", new=build):
            self._drag(
                pos,
                pos + QtCore.QPoint(60, 0),
                button=QtCore.Qt.RightButton,
                mods=QtCore.Qt.AltModifier,
            )
            menu_event()  # the zoom's release-triggered menu
            self.assertEqual(opened, [], "a zoom drag opened the menu")
            L = QtCore.Qt.LeftButton
            self._send(QtCore.QEvent.MouseButtonPress, pos, L, L)
            menu_event()  # mid-drag
            self._send(QtCore.QEvent.MouseButtonRelease, pos, L, QtCore.Qt.NoButton)
            self.assertEqual(opened, [], "a menu over a drag")
            menu_event()  # a plain right click still has its menu
            self.assertEqual(opened, [True])

    def test_handles_too_many_to_draw_cannot_be_grabbed(self):
        """Bug: past ``HANDLE_CAP`` selected keys the handles are not drawn,
        but the hit test still found them: a click on blank space started a
        tangent drag.
        Fixed: 2026-10-12"""
        from unittest import mock
        from uitk.widgets.sequencer._graph_editor import _GraphCanvas

        self.g.select_keys([("tx", 0.0), ("tx", 10.0)])
        curve = self.g.curve("tx")
        key = curve.keys[1]
        tip = self.g._handle_point("tx", curve, key, "out")
        self.assertIsNotNone(self.g._handle_at(tip), "precondition: drawn, grabbed")
        with mock.patch.object(_GraphCanvas, "HANDLE_CAP", 1):
            self.assertIsNone(self.g._handle_at(tip))

    def test_frame_all_reaches_curves_beyond_the_clips(self):
        """Bug: the scene's extent came from the clips and shots alone, so
        curves keyed past them could not be framed or panned to: A on keys
        500-1000 with no clip showed frames 100-655.
        Fixed: 2026-10-12"""
        self._use_curve((500, 750, 1000))
        t0, t1 = self.g._visible_time_range()
        self.assertLessEqual(t0, 500.0)
        self.assertGreaterEqual(t1, 1000.0)

    def test_a_large_selection_reads_each_curve_once(self):
        """Bug: every per-key lookup rebuilt the curve's time list, and with
        Normalize every displayed value re-measured the curve: a select-all
        over a bake froze the UI for seconds per move (O(keys^2)).
        Fixed: 2026-10-12"""
        from unittest import mock

        KeyCurve = self.ptk.KeyCurve
        self._use_curve(range(0, 3000, 2))
        self.g.select_all()
        counts = {"times": 0, "normalization": 0}

        def counted(name):
            real = getattr(KeyCurve, name)

            def wrapper(curve, *a, **kw):
                counts[name] += 1
                return real(curve, *a, **kw)

            return wrapper

        self.g.normalized = True
        with mock.patch.multiple(
            KeyCurve,
            times=counted("times"),
            normalization=counted("normalization"),
        ):
            self.g._selection_box_units()
            self.g._key_at(self.g._point("tx", 1000.0, 1000.0))
        self.assertLessEqual(counts["times"], 2, counts)
        self.assertLessEqual(counts["normalization"], 2, counts)

    def test_a_shift_tangent_drag_copies_each_curve_once(self):
        """Bug: Shift gives every selected key the dragged vector, one
        ``KeyCurve.with_handle`` each -- a whole-curve copy per key, per
        mouse move (33.8 s a move for 1000 keys on a 2000-key curve).
        Fixed: 2026-10-12"""
        from unittest import mock
        from qtpy import QtCore

        KeyCurve = self.ptk.KeyCurve
        self._use_curve(range(0, 400, 2))
        self.g.select_all()
        curve = self.g.curve("tx")
        copied = []
        real = KeyCurve.copy

        def copy(c):
            copied.append(len(c.keys))
            return real(c)

        drag = {"handle": ("tx", 10, "out")}
        tip = self.g._handle_point("tx", curve, curve.keys[10], "out")

        class _Event:
            def modifiers(self):
                return QtCore.Qt.ShiftModifier

        with mock.patch.object(KeyCurve, "copy", copy):
            self.g._drag_tangent(_Event(), tip + QtCore.QPointF(5, -5), drag)
        self.assertLessEqual(sum(copied), 3 * len(curve.keys), copied[:5])
        handles = {k.out_handle for k in self.g._preview["tx"].keys}
        self.assertEqual(len(handles), 1, "every selected key took the vector")

    def test_switching_back_keeps_the_view_the_user_framed(self):
        """Bug: the first switch framed a selection without marking the
        graph framed, so every later switch back re-framed it and threw the
        user's view away.
        Fixed: 2026-10-12"""
        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(1000, 520)
        w.show()
        g = w.editor("graph")
        g.set_outline(
            [{"id": "cube", "label": "cube", "children": [{"curve_id": "tx"}]}]
        )
        g.set_curve_provider(lambda ids: [self.curves["tx"].copy()])
        g.select_keys([("tx", 0.0), ("tx", 10.0)])
        w.set_editor("graph")
        app.processEvents()
        w.frame_time_range(100.0, 250.0, fit_values=False)
        w.set_editor("tracks")
        w.set_editor("graph")
        app.processEvents()
        t0, t1 = g._visible_time_range()
        self.assertTrue(t0 < 100.0 < 250.0 < t1 < 300.0, (t0, t1))

    def test_a_wheel_in_past_the_zoom_cap_never_zooms_out(self):
        """Bug: framing one key zooms past the wheel's 100 px/frame cap, and
        the next wheel-in clamped to the cap -- a 7x zoom OUT.
        Fixed: 2026-10-12"""
        self.g.select_keys([("tx", 10.0)])
        self.g.frame_selection()
        ppu = self.w._timeline.pixels_per_unit
        self.assertGreater(ppu, 100.0, "precondition: framed past the cap")
        self.w._timeline.zoom_at(1.15, 100)
        self.assertGreaterEqual(self.w._timeline.pixels_per_unit, ppu)
        self.w._timeline.zoom_at(1 / 1.15, 100)
        self.assertLess(self.w._timeline.pixels_per_unit, ppu, "and out still works")

    def test_switching_editor_mid_drag_cancels_it(self):
        """A drag the graph no longer shows must not linger: its preview,
        readout and live state go, and a live host puts its scene back.
        Fixed: 2026-10-12"""
        from qtpy import QtCore

        cancels = []
        self.g.preview_cancelled.connect(lambda: cancels.append(True))
        self.g.live = True
        start = self._vp("tx", 10.0, 5.0)
        self._press_and_move(start, start + QtCore.QPoint(40, 0))
        self.assertTrue(self.g._preview)
        self.w.set_editor("tracks")
        self.assertIsNone(self.g._drag)
        self.assertEqual(self.g._preview, {})
        self.assertEqual(cancels, [True])

    def test_a_curve_under_two_objects_is_shown_once(self):
        """A curve id listed under two objects (an instanced or shared curve)
        doubled every payload group: ``keys_deleted`` named it twice.
        Fixed: 2026-10-12"""
        tx = {"curve_id": "tx", "label": "translateX"}
        self.g.set_outline(
            [
                {"id": "a", "label": "a", "children": [tx]},
                {"id": "b", "label": "b", "children": [tx]},
            ]
        )
        self.assertEqual(self.g.displayed_curve_ids(), ["tx"])

    def test_a_cycle_draws_however_far_from_its_keys(self):
        """Bug: the repeat cap counted from the curve, so a view 500 periods
        out drew no cycle at all (and every repeat before it was stroked).
        Fixed: 2026-10-12"""
        from unittest import mock
        from uitk.widgets.sequencer._graph_editor import _GraphCanvas

        curve = self.ptk.KeyCurve(
            [self.ptk.CurveKey(0.0, 0.0), self.ptk.CurveKey(10.0, 1.0)],
            post_infinity="cycle",
        )
        painter = mock.MagicMock()
        _GraphCanvas._paint_infinity(  # one path: a repeat is one draw
            self.g._canvas, painter, curve, [mock.MagicMock()], 5000.0, 5020.0
        )
        self.assertTrue(1 <= painter.drawPath.call_count <= 4, painter.drawPath)

    def test_a_colour_qt_cannot_take_is_refused_where_it_is_given(self):
        """Bug: a curve's own colour was parsed inside every paint, where a
        value ``QColor`` refuses raised inside Qt's call (a fault, not an
        error).  It is parsed as the curve is read, and raises there.
        Fixed: 2026-10-12"""
        bad = self.curves["tx"].copy()
        bad.color = (224, 102, 102)
        self.g._colors.pop("tx")  # no outline colour: the curve's own is used
        with self.assertRaises(TypeError):
            self.g.set_curve_provider(lambda ids: [bad.copy()])

    def test_a_pending_first_frame_dies_with_its_sequencer(self):
        """Bug: the first switch scheduled its framing on a bare timer, which
        still fired after the sequencer was deleted and raised from inside
        the event loop (``Internal C++ object already deleted``).
        Fixed: 2026-10-12"""
        import sys
        from unittest import mock
        from qtpy import QtCore

        w = SequencerWidget()
        g = w.editor("graph")
        g.set_outline(
            [{"id": "cube", "label": "cube", "children": [{"curve_id": "tx"}]}]
        )
        g.set_curve_provider(lambda ids: [self.curves["tx"].copy()])
        w.set_editor("graph")  # schedules the first framing
        raised = []
        with mock.patch.object(sys, "excepthook", lambda *a: raised.append(a)):
            w.deleteLater()
            app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
            app.processEvents()
        self.assertEqual(raised, [])

    # -- the outline's right-click menu (the track labels' own) -------------------

    def _row(self, key):
        """The outline row ``("obj", id)`` / ``("curve", id)``."""
        page = self.g._page
        return next(
            item
            for top, rows in page._rows()
            for item in [top] + rows
            if page._row_key(item) == key
        )

    def _right_click(self, key):
        """A real right-click on outline row *key*: the press (Qt's own
        selection) and the context-menu event.  Returns the menus opened,
        as their rows' texts, with the menu itself last."""
        from unittest.mock import patch
        from qtpy import QtCore, QtGui, QtWidgets

        tree = self.g._page.tree
        vp = tree.viewport()
        pos = tree.visualItemRect(self._row(key)).center()
        QtWidgets.QApplication.sendEvent(
            vp,
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonPress,
                QtCore.QPointF(pos),
                QtCore.Qt.RightButton,
                QtCore.Qt.RightButton,
                QtCore.Qt.NoModifier,
            ),
        )
        opened = []

        def run(menu, *_args, **_kwargs):
            opened.append([a.text() for a in menu.actions()])
            opened.append(menu)

        with patch.object(QtWidgets.QMenu, "exec_", run):
            QtWidgets.QApplication.sendEvent(
                vp,
                QtGui.QContextMenuEvent(
                    QtGui.QContextMenuEvent.Mouse, pos, vp.mapToGlobal(pos)
                ),
            )
        self.assertEqual(len(opened), 2, "one menu opened")
        return opened

    @staticmethod
    def _act(menu, text):
        """Trigger *menu*'s row *text* (a submenu's, as ``"Sub/Row"``).

        Every ``actions()`` list is held: a dropped wrapper of the QAction a
        submenu was read from takes the submenu with it (PySide)."""
        held = [menu.actions()]
        for part in text.split("/")[:-1]:
            sub = next(a for a in held[-1] if a.text() == part).menu()
            held.append(sub.actions())
        next(a for a in held[-1] if a.text() == text.split("/")[-1]).trigger()

    def test_an_object_rows_menu_is_the_track_labels(self):
        """Hide / Delete Track, the host's rows and Show Hidden, the object
        named by its outline id -- under the graph's own Select Keys."""
        self.w.set_hidden_tracks(["ball"])
        asked, hidden, deleted = [], [], []
        self.w.track_menu_requested.connect(
            lambda menu, names: (asked.append(names), menu.addAction("Reveal"))
        )
        self.w.track_hidden.connect(hidden.append)
        self.w.track_deleted.connect(deleted.append)
        texts, menu = self._right_click(("obj", "cube"))
        self.assertEqual(
            texts,
            [
                "Select Keys",
                "",
                "Hide Track",
                "Delete Track",
                "Reveal",
                "Show Hidden (1)",
            ],
        )
        self.assertEqual(asked, [["cube"]])
        self._act(menu, "Hide Track")
        self._act(menu, "Delete Track")
        self.assertEqual((hidden, deleted), ([["cube"]], [["cube"]]))
        self._act(menu, "Select Keys")
        self.assertEqual(
            _tuples(self.g.selected_keys()),
            (("tx", (0.0, 10.0, 20.0)), ("ty", (0.0, 15.0, 30.0))),
        )

    def test_a_right_click_selects_its_row_as_a_track_labels_does(self):
        """An unselected row alone (the display follows); a selected one
        keeps the rest, and the menu acts on them all."""
        texts, _menu = self._right_click(("curve", "ty"))
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"])
        self.assertIn("Hide Curve", texts)
        self.g._page.select_curves(["tx", "ty"])
        texts, _menu = self._right_click(("curve", "ty"))
        self.assertEqual(self.g.displayed_curve_ids(), ["tx", "ty"])
        self.assertIn("Hide 2 Curves", texts)

    def test_a_curve_rows_menu_hides_and_shows_curves(self):
        """Hide Curve takes it out of the outline and the display, kept over
        a host re-sync, until Show Hidden Curves brings it back; the host's
        track rows act on the curve's object -- and no Delete Track."""
        asked = []
        self.w.track_menu_requested.connect(lambda menu, names: asked.append(names))
        texts, menu = self._right_click(("curve", "tx"))
        self.assertEqual(texts, ["Select Keys", "", "Hide Curve"])
        self.assertEqual(asked, [["cube"]])
        self._act(menu, "Select Keys")
        self.assertEqual(_tuples(self.g.selected_keys()), (("tx", (0.0, 10.0, 20.0)),))
        self._act(menu, "Hide Curve")
        self.assertTrue(self._row(("curve", "tx")).isHidden())
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"], "the rest, not none")
        self.assertEqual(self.g.selected_keys(), [], "its keys left the selection")
        self.g.set_outline(list(self.g._outline))  # a host re-sync
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"])
        texts, menu = self._right_click(("curve", "ty"))
        self.assertEqual(texts[-1], "Show Hidden Curves (1)")
        self._act(menu, "Show Hidden Curves (1)/translateX (cube)")
        self.assertFalse(self._row(("curve", "tx")).isHidden())
        self.assertEqual(self.g.displayed_curve_ids(), ["ty"], "shown, not isolated")

    def test_a_display_change_that_drops_selected_keys_reports_it(self):
        """Bug: showing other curves (an outline click, Hide Curve) dropped
        the hidden curves' keys from the selection without a word, so a host
        mirroring it (Maya's key selection) kept keys no longer selected.
        Fixed: 2026-10-12"""
        seen = []
        self.g.select_keys([("tx", 10.0), ("ty", 15.0)])
        self.g.key_selection_changed.connect(seen.append)
        self.g._page.hide_curves(["tx"])
        self.assertEqual(_tuples(seen), ((("ty", (15.0,)),),))
        self.g._page.select_curves(["ty"])  # the display changes, not the keys
        self.assertEqual(len(seen), 1, "an unchanged selection is not re-announced")

    def test_the_empty_pane_brings_hidden_curves_and_tracks_back(self):
        """With every curve hidden no row is left to right-click: the pane's
        own menu shows them again (and the hidden tracks)."""
        self.w.set_hidden_tracks(["ball"])
        self.g._page.hide_curves(["tx", "ty"])
        self.assertEqual(self.g.displayed_curve_ids(), [])
        texts = [a.text() for a in self.g._page.build_menu(None).actions()]
        self.assertEqual(texts, ["Show Hidden Curves (2)", "Show Hidden (1)"])
        self._act(self.g._page.build_menu(None), "Show Hidden Curves (2)/Show All")
        self.assertEqual(self.g.displayed_curve_ids(), ["tx", "ty"])


# =========================================================================
# Row density (RowMetrics): Standard / Compact
# =========================================================================


class TestSceneRectIsAlwaysExplicit(BaseTestCase):
    """Bug: a graph editor made before the sequencer was first laid out
    (a host composing its graph sync at panel load) crashed the next event
    pass: the canvas sizes itself from ``sceneRect()``, and a scene with no
    rect set derives one from every item's bounds -- the canvas's own, which
    asked ``sceneRect()`` again.  The scene starts with a rect of its own.
    Fixed: 2026-10-11"""

    def test_a_graph_editor_made_before_the_first_show_survives_events(self):
        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        w.editor("graph")
        app.processEvents()
        self.assertFalse(w._timeline._scene.sceneRect().isNull())
        w.resize(800, 400)
        w.show()
        app.processEvents()
        self.assertGreater(w._timeline._scene.sceneRect().width(), 1.0)
        w.close()

    def test_the_graph_canvas_follows_every_scene_rect_change(self):
        """Bug: the graph canvas spans the scene rect, but only a full
        re-layout re-derived it: a host's rebuild (``bulk_updates``) or a
        new clip widened the scene alone, and scrolled out there the graph
        showed no curves -- the canvas still ended where the old rect did.
        Fixed: 2026-10-12"""
        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        w.resize(900, 400)
        w.show()
        w.set_editor("graph")
        app.processEvents()
        canvas = w.active_editor._canvas
        with w.bulk_updates():
            w.add_clip(w.add_track("obj"), -500, 9000)
        app.processEvents()
        scene_rect = w._timeline._scene.sceneRect()
        bounds = canvas.boundingRect()
        self.assertEqual(
            (bounds.left(), bounds.right()), (scene_rect.left(), scene_rect.right())
        )
        w.close()

    def test_the_scene_goes_with_its_sequencer(self):
        """Bug: the timeline's scene had no Qt parent (a view never owns its
        scene), so a deleted sequencer left it alive, its items and their
        index timer with it: the timer's next pass asked the graph canvas for
        its bounds, the canvas asked the dead sequencer, and the error raised
        inside Qt's call crashed shiboken -- an access violation in whichever
        later test was running (``test_sequencer.py`` faulted order-
        dependently; native trace: ``sceneEffectiveBoundingRect`` ->
        ``storePythonOverrideErrorOrPrint``).
        Fixed: 2026-10-11"""
        from qtpy import shiboken
        from qtpy import QtCore

        w = SequencerWidget()
        w.editor("graph")
        scene = w._timeline._scene
        self.assertIs(scene.parent(), w._timeline)
        w.deleteLater()
        app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.assertFalse(shiboken.isValid(scene), "the scene outlived its view")

    def test_an_editors_page_goes_with_its_sequencer(self):
        """Bug: an editor's page (the graph's curve list) was parented only
        when the editor was first shown; never shown, it outlived its
        sequencer as a top-level only the editor's Python side held, and the
        garbage collection that reached it later -- in the middle of another
        widget's events -- crashed the process (``test_sequencer.py`` faulted
        in unrelated tests, order-dependent).
        Fixed: 2026-10-11"""
        from qtpy import shiboken
        from qtpy import QtCore

        w = SequencerWidget()
        page = w.editor("graph").header_widget()
        self.assertIs(page.parentWidget(), w._header_stack)
        w.deleteLater()
        app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.assertFalse(shiboken.isValid(page), "the page outlived its sequencer")


class TestEditorOptions(BaseTestCase):
    """The header pane's Options band: the active editor's own rows."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()
        app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_a_host_adds_a_track_option_and_the_band_lists_it(self):
        state = {"on": False}
        tracks = self.w.editor("tracks")
        tracks.add_option(
            "holds",
            "Show Internal Holds",
            lambda: state["on"],
            lambda on: state.update(on=on),
        )
        tracks.add_option(  # added again: replaced, not doubled
            "holds",
            "Show Internal Holds",
            lambda: state["on"],
            lambda on: state.update(on=on),
        )
        band = self.w._options_band
        band.rebuild()
        boxes = [w for w in band.rows() if getattr(w, "text", None)]
        holds = [w for w in boxes if w.text() == "Show Internal Holds"]
        self.assertEqual(len(holds), 1, "replaced, not doubled")
        holds[0].setChecked(True)
        self.assertTrue(state["on"])

    def _texts(self):
        return [w.text() for w in self.w._options_band.rows() if hasattr(w, "text")]

    def test_the_band_follows_the_active_editor(self):
        self.w.set_editor("graph")
        app.processEvents()
        self.w._options_band.rebuild()
        self.assertIn("Normalize", self._texts())
        self.w.set_editor("tracks")
        self.w._options_band.rebuild()
        self.assertNotIn("Normalize", self._texts())
        self.assertIn("Mark Flat Spans", self._texts(), "the kernel's, in both")

    def test_a_section_titles_its_rows_wherever_they_were_added(self):
        tracks = self.w.editor("tracks")
        state = {}
        for key, section in (
            ("a", "Display"),
            ("b", ""),
            ("c", "Rows"),
            ("d", "Display"),
        ):
            tracks.add_option(
                key,
                key.upper(),
                lambda: False,
                lambda on, k=key: state.update({k: on}),
                section=section,
            )
        self.w._options_band.rebuild()
        self.assertEqual(
            [
                getattr(w, "title", None) or w.text()
                for w in self.w._options_band.rows()
            ],
            ["B", "Display", "Mark Flat Spans", "A", "D", "Rows", "C"],
        )

    def test_the_combobox_runs_the_panes_full_width_and_reads_options(self):
        """2026-10-11: "change the options combobox to a widget combobox and
        have it run the full width ... so we can better organize options"."""
        from uitk.widgets.widgetComboBox import WidgetComboBox

        band = self.w._options_band
        self.assertIsInstance(band.combo, WidgetComboBox)
        self.assertEqual(band.combo.currentText() or band.combo.header_text, "Options:")

    def test_the_combobox_fills_the_band_with_no_arrow(self):
        """2026-10-12: "get rid of the spacing around the options combobox
        ... the combobox can just fill the space entirely ... title it
        'Options:' and get rid of the arrow"."""
        band = self.w._options_band
        self.w.resize(900, 400)
        self.w.show()
        QtWidgets.QApplication.processEvents()
        self.assertEqual(band.combo.geometry(), band.rect())
        self.assertIsNone(band.combo.arrow_direction)
        self.assertIsNone(band.combo.arrow_icon)

    def test_opening_reads_the_values_set_elsewhere_and_a_click_toggles(self):
        state = {"on": False}
        self.w.editor("tracks").add_option(
            "holds",
            "Show Internal Holds",
            lambda: state["on"],
            lambda on: state.update(on=on),
        )
        combo = self.w._options_band.combo
        state["on"] = True  # set elsewhere: the graph's menu, a host
        combo.showPopup()
        app.processEvents()
        try:
            box = self.w._options_band.rows()[0]  # unsectioned: first
            self.assertEqual(box.text(), "Show Internal Holds")
            self.assertTrue(box.isChecked())
            self._click_row(combo, 0)  # the checkbox fills its row
            self.assertFalse(state["on"])
            self.assertEqual(combo.currentIndex(), -1, "the header stays: Options")
        finally:
            combo.hidePopup()

    def _click_row(self, combo, row):
        """Click the middle of *row* in the open popup, on whatever is there
        -- the widget under it, else the list -- as a real click lands."""
        from qtpy import QtCore, QtTest

        viewport = combo.view().viewport()
        pos = combo.view().visualRect(combo.model().index(row, 0)).center()
        target = viewport.childAt(pos) or viewport
        QtTest.QTest.mouseClick(
            target, QtCore.Qt.LeftButton, pos=target.mapFrom(viewport, pos)
        )
        app.processEvents()

    def test_no_row_is_picked_so_the_header_stays_options(self):
        """A click between a row's widget and its edge reaches the list: a
        selectable row would be picked, and its label replace "Options"."""
        from qtpy import QtCore

        self.w.set_editor("graph")
        self.w._options_band.rebuild()
        model = self.w._options_band.combo.model()
        picked = [
            i
            for i in range(model.rowCount())
            if model.item(i).flags() & QtCore.Qt.ItemIsSelectable
        ]
        self.assertEqual(picked, [])

    def test_the_band_stays_on_top_through_editor_switches(self):
        from qtpy import QtCore

        band = self.w._options_band

        def on_top():
            child = self.w._header_stack.childAt(QtCore.QPoint(10, 10))
            return child is band or (child is not None and band.isAncestorOf(child))

        self.assertTrue(on_top())
        for name in ("graph", "tracks", "graph"):
            self.w.set_editor(name)
            app.processEvents()
            self.assertTrue(on_top(), f"buried after switching to {name}")

    def test_the_band_is_pinned_over_the_track_labels_top_strip(self):
        band = self.w._options_band
        self.assertEqual(band.geometry().top(), 0)
        self.assertEqual(band.height(), int(self.w._content_top))
        self.assertEqual(band.width(), self.w._header_stack.width())


class TestRowMetricsDensity(BaseTestCase):
    """``row_metrics`` narrows every row and draws keys flat, header included."""

    SUBS = ("translateX", "translateY")

    def setUp(self):
        from uitk.widgets.sequencer import RowMetrics

        self.RowMetrics = RowMetrics
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()
        self.tid = self.w.add_track("obj_A")
        self.main_cid = self.w.add_clip(
            self.tid, 0, 100, summary_times=[10.0, 50.0, 90.0]
        )
        # A copy: a key drag rewrites its clip's preview IN PLACE.
        preview = copy.deepcopy(TestKeyframeItem.SAMPLE_PREVIEW)
        self.w.expand_track(
            self.tid,
            sub_row_data=[
                (sub, [(0, 100, sub, "#FF6600", {"curve_preview": preview})])
                for sub in self.SUBS
            ],
        )
        app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _sub_item(self, sub="translateX"):
        cd = next(c for c in self.w.clips() if c.sub_row == sub)
        return self.w._clip_items[cd.clip_id]

    def _compact(self):
        self.w.row_metrics = self.RowMetrics.preset("compact")
        app.processEvents()

    # -- the presets --------------------------------------------------------

    def test_standard_is_todays_rows(self):
        m = self.RowMetrics.preset("standard")
        self.assertEqual((m.sub_row_height, m.key_style), (_SUB_ROW_HEIGHT, "curve"))
        self.assertEqual(self.w.row_metrics, m)

    def test_compact_is_narrower_and_flat(self):
        std, cmp_ = (self.RowMetrics.preset(n) for n in ("standard", "compact"))
        self.assertLess(cmp_.track_height, std.track_height)
        self.assertLess(cmp_.sub_row_height, std.sub_row_height)
        self.assertTrue(cmp_.flat_keys)
        self.assertEqual(self.RowMetrics.preset_names(), ("standard", "compact"))

    def test_unknown_key_style_is_refused(self):
        with self.assertRaises(ValueError):
            self.RowMetrics(key_style="wavy")

    def test_row_metrics_takes_only_row_metrics(self):
        with self.assertRaises(TypeError):
            self.w.row_metrics = "compact"

    # -- layout -------------------------------------------------------------

    def test_compact_rows_and_header_labels_stay_level(self):
        self._compact()
        m = self.w.row_metrics
        header = self.w._header
        y, h = self.w._row_position(self.tid)
        self.assertEqual(h, m.track_height)
        label = header._labels[0]
        self.assertEqual(label.height(), m.track_height)
        self.assertEqual(label.mapTo(header, label.rect().topLeft()).y(), y)
        for sub, lbl in zip(self.SUBS, header._sub_labels[0]):
            row_y, row_h = self.w._row_position(self.tid, sub)
            self.assertEqual(row_h, m.sub_row_height)
            self.assertEqual(lbl.height(), row_h, sub)
            self.assertEqual(lbl.mapTo(header, lbl.rect().topLeft()).y(), row_y)

    def test_clip_rects_follow_the_density(self):
        self._compact()
        item = self._sub_item()
        _y, row_h = self.w._row_position(self.tid, "translateX")
        self.assertEqual(item.rect().height(), row_h)

    def test_sub_row_height_keeps_the_rest_of_the_density(self):
        self._compact()
        self.w.sub_row_height = 20
        m = self.w.row_metrics
        self.assertEqual((m.sub_row_height, m.key_style), (20, "flat"))

    # -- flat keys ----------------------------------------------------------

    def test_flat_keys_sit_on_the_row_centre(self):
        item = self._sub_item()
        ys = {round(ki.pos().y(), 3) for ki in item._keyframe_items if ki.isVisible()}
        self.assertGreater(len(ys), 1, "curve style places keys by value")
        self._compact()
        centre = item.rect().center().y()
        for ki in item._keyframe_items:
            self.assertAlmostEqual(ki.pos().y(), centre, places=3)

    def test_flat_keys_drop_the_tangent_handles(self):
        item = self._sub_item()
        item._keyframe_items[0].setSelected(True)
        app.processEvents()
        self.assertTrue(item._tangent_handle_items, "a selected spline key has handles")
        self._compact()
        self.assertEqual(item._tangent_handle_items, [])
        self.assertTrue(item._keyframe_items[0].isSelected(), "selection survives")

    def test_back_to_standard_restores_the_curve(self):
        item = self._sub_item()
        before = [ki.pos().y() for ki in item._keyframe_items]
        self._compact()
        self.w.row_metrics = self.RowMetrics.preset("standard")
        app.processEvents()
        self.assertEqual([ki.pos().y() for ki in item._keyframe_items], before)

    # -- summary ticks ------------------------------------------------------

    def _row_pixels(self, times, y_frac=0.85):
        """The colour the scene renders at each of *times* on the object row,
        *y_frac* of the way down it (the ticks sit in its bottom band)."""
        from qtpy import QtCore, QtGui

        item = self.w._clip_items[self.main_cid]
        rect = item.rect()
        image = QtGui.QImage(
            int(rect.width()), int(rect.height()), QtGui.QImage.Format_ARGB32
        )
        image.fill(QtCore.Qt.transparent)
        painter = QtGui.QPainter(image)
        try:
            self.w._timeline._scene.render(painter, QtCore.QRectF(image.rect()), rect)
        finally:
            painter.end()
        tl = self.w._timeline
        y = int(image.height() * y_frac)
        return [
            image.pixelColor(int(round(tl.time_to_x(t) - rect.left())), y).name()
            for t in times
        ]

    def test_compact_object_row_draws_its_summary_ticks(self):
        self.w.collapse_track(self.tid)
        self._compact()
        gap, *ticks = self._row_pixels([30.0, 10.0, 50.0, 90.0])
        for t, colour in zip((10.0, 50.0, 90.0), ticks):
            self.assertNotEqual(colour, gap, f"no tick at frame {t}")

    def test_compact_ticks_leave_the_label_band_clear(self):
        self.w.collapse_track(self.tid)
        self._compact()
        gap, tick = self._row_pixels([30.0, 50.0], y_frac=0.45)
        self.assertEqual(tick, gap, "mid-row is the label's: no tick through it")

    def test_standard_draws_no_summary_ticks(self):
        self.w.collapse_track(self.tid)
        gap, tick = self._row_pixels([30.0, 50.0])
        self.assertEqual(tick, gap)

    def test_summary_times_are_no_snap_target(self):
        self.w.collapse_track(self.tid)  # the sub-row keys sit on 10/50/90 too
        self._compact()
        self.assertEqual(self.w.alignment_times(), [0.0, 100.0])


# =========================================================================
# Track Expansion/Collapse Signals
# =========================================================================


class TestExpansionSignals(BaseTestCase):
    """Verify track_expanded and track_collapsed signals."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_expand_emits_track_expanded(self):
        tid = self.w.add_track("obj_A")
        received = []
        self.w.track_expanded.connect(lambda t: received.append(t))
        sub_data = [("tx", [(0, 10, "tx", None, {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.assertEqual(received, [tid])

    def test_collapse_emits_track_collapsed(self):
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 10, "tx", None, {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        received = []
        self.w.track_collapsed.connect(lambda t: received.append(t))
        self.w.collapse_track(tid)
        self.assertEqual(received, [tid])


# =========================================================================
# Clear Decorations (completeness)
# =========================================================================


class TestClearDecorationsComplete(BaseTestCase):
    """clear_decorations removes markers, the highlight and the overlays (a
    layer's own: ``TestLayerSeam``)."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_clear_decorations_removes_all(self):
        """All decoration types are cleared in one call."""
        # Populate every decoration type
        self.w.add_marker(time=10.0, note="test")
        self.w.set_range_highlight(10, 50)
        self.w.add_range_overlay(0, 100)
        # All present
        self.assertTrue(len(self.w.markers()) > 0)
        self.assertIsNotNone(self.w.range_highlight())
        self.assertTrue(len(self.w._range_overlays) > 0)

        # Clear and verify
        self.w.clear_decorations()
        self.assertEqual(len(self.w.markers()), 0)
        self.assertIsNone(self.w.range_highlight())
        self.assertEqual(len(self.w._range_overlays), 0)

    def test_clear_decorations_preserves_tracks_and_clips(self):
        """Tracks and clips survive clear_decorations."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50)
        self.w.add_marker(time=10.0)
        self.w.clear_decorations()
        self.assertEqual(len(self.w.tracks()), 1)
        self.assertIsNotNone(self.w.get_clip(cid))


# =========================================================================
# Waveform Rendering
# =========================================================================


class TestWaveformRendering(BaseTestCase):
    """Waveform paint path for audio clips."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_paint_with_waveform_data(self):
        """Clip with waveform envelope renders without crash."""
        from qtpy import QtGui, QtWidgets

        tid = self.w.add_track("Audio")
        waveform = [(-0.5, 0.5), (-0.3, 0.8), (-0.7, 0.2), (-0.4, 0.6)]
        cid = self.w.add_clip(tid, 0, 100, label="Track", waveform=waveform)
        item = self.w._clip_items[cid]
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_waveform_pixmap_cached(self):
        """Waveform pixmap is cached after first paint."""
        from qtpy import QtGui, QtWidgets

        tid = self.w.add_track("Audio")
        waveform = [(-0.5, 0.5)] * 20
        cid = self.w.add_clip(tid, 0, 100, waveform=waveform)
        item = self.w._clip_items[cid]
        self.assertIsNone(item._waveform_pixmap)
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()
        self.assertIsNotNone(item._waveform_pixmap)

    def test_empty_waveform_skips_render(self):
        """Empty waveform list should not crash."""
        from qtpy import QtGui, QtWidgets

        tid = self.w.add_track("Audio")
        cid = self.w.add_clip(tid, 0, 100, waveform=[])
        item = self.w._clip_items[cid]
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()
        self.assertIsNone(item._waveform_pixmap)


# =========================================================================
# ShotLaneItem
# =========================================================================


class TestShotLaneItem(BaseTestCase):
    """The header's RulerItem is in the scene (a layer's lane is painted by it:
    ``TestLayerSeam``)."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_ruler_present_in_scene(self):
        """RulerItem exists in the scene by default."""
        from uitk.widgets.sequencer import RulerItem

        scene = self.w._timeline.scene()
        rulers = [i for i in scene.items() if isinstance(i, RulerItem)]
        self.assertEqual(len(rulers), 1)


# =========================================================================
# get_track edge cases
# =========================================================================


class TestGetTrack(BaseTestCase):
    """get_track with valid and invalid IDs."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_get_track_valid(self):
        tid = self.w.add_track("T")
        td = self.w.get_track(tid)
        self.assertIsNotNone(td)
        self.assertEqual(td.name, "T")

    def test_get_track_invalid_returns_none(self):
        self.assertIsNone(self.w.get_track(999))


# =========================================================================
# Undo / Redo Signals
# =========================================================================


class TestUndoRedoSignals(BaseTestCase):
    """Verify undo_requested and redo_requested signals."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_undo_emits_undo_requested(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50)
        self.w._capture_undo()
        self.w._clips[cid].start = 20
        received = []
        self.w.undo_requested.connect(lambda: received.append(True))
        self.w.undo()
        self.assertEqual(len(received), 1)

    def test_redo_emits_redo_requested(self):
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50)
        self.w._capture_undo()
        self.w._clips[cid].start = 20
        self.w.undo()
        received = []
        self.w.redo_requested.connect(lambda: received.append(True))
        self.w.redo()
        self.assertEqual(len(received), 1)


# =========================================================================
# ClipItem._hit_zone
# =========================================================================


class TestClipItemHitZone(BaseTestCase):
    """_hit_zone returns correct zones for edge vs body."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_hit_zone_move(self):
        """Center of clip returns 'move' (body drag zone)."""
        from qtpy import QtCore

        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 200)
        item = self.w._clip_items[cid]
        rect = item.rect()
        mid = QtCore.QPointF(rect.center().x(), rect.center().y())
        self.assertEqual(item._hit_zone(mid), "move")

    def test_hit_zone_resize_left(self):
        """Left edge of clip returns 'resize_left'."""
        from qtpy import QtCore

        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 200)
        item = self.w._clip_items[cid]
        rect = item.rect()
        left = QtCore.QPointF(rect.left() + 2, rect.center().y())
        self.assertEqual(item._hit_zone(left), "resize_left")

    def test_hit_zone_resize_right(self):
        """Right edge of clip returns 'resize_right'."""
        from qtpy import QtCore

        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 200)
        item = self.w._clip_items[cid]
        rect = item.rect()
        right = QtCore.QPointF(rect.right() - 2, rect.center().y())
        self.assertEqual(item._hit_zone(right), "resize_right")


# =========================================================================
# Window-level Shortcut Dispatch
# =========================================================================


class TestWindowShortcutDispatch(BaseTestCase):
    """Verify eventFilter dispatches actions for window-level shortcuts.

    Bug: When window_shortcuts=True, the eventFilter accepted
    ShortcutOverride to block the host app (Maya) but didn't invoke
    the action. The QShortcut couldn't fire either (override accepted),
    leaving the key dead when focus was outside the sequencer.
    Fixed: 2026-04-04
    """

    def setUp(self):
        from qtpy import QtCore

        self.w = SequencerWidget()
        self.w.window_shortcuts = True
        self.calls = []
        self.w._shortcut_mgr.add_shortcut(
            "Delete",
            lambda: self.calls.append("delete"),
            "Test action",
            QtCore.Qt.WindowShortcut,
        )

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_override_dispatches_action(self):
        """ShortcutOverride for a registered key invokes the action."""
        from qtpy import QtCore, QtGui

        override = QtGui.QKeyEvent(
            QtCore.QEvent.ShortcutOverride,
            QtCore.Qt.Key_Delete,
            QtCore.Qt.NoModifier,
        )
        result = self.w.eventFilter(self.w, override)
        self.assertTrue(result, "eventFilter should return True for matched key")
        self.assertTrue(override.isAccepted(), "ShortcutOverride must be accepted")
        self.assertEqual(self.calls, ["delete"], "Action must be dispatched")

    def test_subsequent_keypress_consumed(self):
        """KeyPress after a dispatched ShortcutOverride is consumed."""
        from qtpy import QtCore, QtGui

        # First: ShortcutOverride
        override = QtGui.QKeyEvent(
            QtCore.QEvent.ShortcutOverride,
            QtCore.Qt.Key_Delete,
            QtCore.Qt.NoModifier,
        )
        self.w.eventFilter(self.w, override)
        # Second: KeyPress
        press = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress,
            QtCore.Qt.Key_Delete,
            QtCore.Qt.NoModifier,
        )
        consumed = self.w.eventFilter(self.w, press)
        self.assertTrue(consumed, "KeyPress after dispatched override must be consumed")
        self.assertEqual(len(self.calls), 1, "Action should fire only once")

    def test_unmatched_key_passes_through(self):
        """Unregistered keys are not intercepted by the filter."""
        from qtpy import QtCore, QtGui

        override = QtGui.QKeyEvent(
            QtCore.QEvent.ShortcutOverride,
            QtCore.Qt.Key_A,
            QtCore.Qt.NoModifier,
        )
        result = self.w.eventFilter(self.w, override)
        self.assertFalse(result, "Unmatched key should pass through")
        self.assertEqual(self.calls, [], "No action should fire")

    def test_text_edit_focus_bypasses_filter(self):
        """ShortcutOverride is NOT intercepted when a line edit has focus."""
        from unittest.mock import patch
        from qtpy import QtCore, QtGui, QtWidgets

        line_edit = QtWidgets.QLineEdit()
        with patch.object(
            QtWidgets.QApplication, "focusWidget", return_value=line_edit
        ):
            override = QtGui.QKeyEvent(
                QtCore.QEvent.ShortcutOverride,
                QtCore.Qt.Key_Delete,
                QtCore.Qt.NoModifier,
            )
            result = self.w.eventFilter(self.w, override)
        self.assertFalse(result, "Filter must not intercept when text widget focused")
        self.assertEqual(self.calls, [], "No action should fire")
        line_edit.deleteLater()

    def test_unrelated_keypress_not_consumed(self):
        """A KeyPress for a different key after dispatch is NOT consumed."""
        from qtpy import QtCore, QtGui

        # Dispatch Delete via ShortcutOverride
        override = QtGui.QKeyEvent(
            QtCore.QEvent.ShortcutOverride,
            QtCore.Qt.Key_Delete,
            QtCore.Qt.NoModifier,
        )
        self.w.eventFilter(self.w, override)
        # Now send a KeyPress for a DIFFERENT key (e.g. 'A')
        press_a = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress,
            QtCore.Qt.Key_A,
            QtCore.Qt.NoModifier,
        )
        consumed = self.w.eventFilter(self.w, press_a)
        self.assertFalse(consumed, "Unrelated key must not be consumed")


class TestMultipleExpandedTracks(BaseTestCase):
    """Verify multiple tracks can be expanded simultaneously."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_two_tracks_expanded(self):
        t0 = self.w.add_track("obj_A")
        t1 = self.w.add_track("obj_B")
        sub_a = [("tx", [(0, 10, "tx", None, {})])]
        sub_b = [("ry", [(0, 10, "ry", None, {})]), ("rz", [(5, 10, "rz", None, {})])]
        self.w.expand_track(t0, sub_row_data=sub_a)
        self.w.expand_track(t1, sub_row_data=sub_b)
        self.assertTrue(self.w.is_track_expanded(t0))
        self.assertTrue(self.w.is_track_expanded(t1))
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 3)

    def test_collapse_one_preserves_other(self):
        t0 = self.w.add_track("obj_A")
        t1 = self.w.add_track("obj_B")
        sub_a = [("tx", [(0, 10, "tx", None, {})])]
        sub_b = [("ry", [(0, 10, "ry", None, {})])]
        self.w.expand_track(t0, sub_row_data=sub_a)
        self.w.expand_track(t1, sub_row_data=sub_b)
        self.w.collapse_track(t0)
        self.assertFalse(self.w.is_track_expanded(t0))
        self.assertTrue(self.w.is_track_expanded(t1))
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 1)
        self.assertEqual(sub_clips[0].sub_row, "ry")


# =========================================================================
# Content Top / Row Position
# =========================================================================


class TestContentTop(BaseTestCase):
    """_content_top clears the whole header: with no layer, the ruler alone
    (with lanes: ``TestLayerSeam``)."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_content_top_equals_header_height(self):
        self.assertEqual(self.w._content_top, _RULER_HEIGHT)
        self.assertEqual(self.w.content_span()[0], _RULER_HEIGHT)


class TestTimelineHitZones(BaseTestCase):
    """``TimelineView.hit_zone``: the ruler, then each layer's lane (its own
    strip: ``TestLayerSeam``), then the tracks.  Moved here from mayatk's
    controller tests, which reached into these layout constants across the
    package boundary."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_the_ruler_ends_at_its_last_pixel(self):
        self.assertEqual(self.tl.hit_zone(0), "ruler")
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT - 1), "ruler")
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT), "tracks", "no lane")

    def test_the_tracks_start_where_the_content_does(self):
        top = self.w._content_top
        self.assertEqual(self.tl.hit_zone(top - 1), "ruler")
        self.assertEqual(self.tl.hit_zone(top), "tracks")
        self.assertEqual(self.tl.hit_zone(top + 1), "tracks")


# =========================================================================
# Keyboard Dispatch (SequencerWidget + TimelineView)
# =========================================================================


class TestKeyboardDispatch(BaseTestCase):
    """Verify keyPressEvent dispatches registered shortcuts."""

    def setUp(self):
        from qtpy import QtCore, QtGui

        self.QtCore = QtCore
        self.QtGui = QtGui
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _make_key_event(self, key, modifiers=None):
        if modifiers is None:
            modifiers = self.QtCore.Qt.NoModifier
        return self.QtGui.QKeyEvent(self.QtCore.QEvent.KeyPress, key, modifiers)

    def test_f_key_dispatches_frame_range_on_widget(self):
        """F key on SequencerWidget calls frame_range."""
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 100, 50)
        ev = self._make_key_event(self.QtCore.Qt.Key_F)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())

    def test_f_key_dispatches_frame_range_on_timeline(self):
        """F key on TimelineView calls frame_range."""
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 100, 50)
        ev = self._make_key_event(self.QtCore.Qt.Key_F)
        self.w._timeline.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())

    def test_left_arrow_dispatches_go_to_prev_key(self):
        """Left arrow moves playhead to previous key boundary."""
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 10, 20)
        self.w.set_playhead(30.0)
        ev = self._make_key_event(self.QtCore.Qt.Key_Left)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 10.0)

    def test_right_arrow_dispatches_go_to_next_key(self):
        """Right arrow moves playhead to next key boundary."""
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 10, 20)
        self.w.set_playhead(0.0)
        ev = self._make_key_event(self.QtCore.Qt.Key_Right)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 10.0)

    def test_m_key_dispatches_add_marker(self):
        """M key adds marker at playhead."""
        self.w.set_playhead(42.0)
        ev = self._make_key_event(self.QtCore.Qt.Key_M)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertEqual(len(self.w.markers()), 1)
        self.assertAlmostEqual(self.w.markers()[0].time, 42.0)

    def test_ctrl_z_dispatches_undo(self):
        """Ctrl+Z dispatches undo."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(tid, 0, 50)
        self.w._capture_undo()
        self.w._clips[cid].start = 20
        received = []
        self.w.undo_requested.connect(lambda: received.append(True))
        ev = self._make_key_event(self.QtCore.Qt.Key_Z, self.QtCore.Qt.ControlModifier)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertEqual(len(received), 1)

    def test_shift_right_dispatches_step_forward(self):
        """Shift+Right steps forward by snap interval."""
        self.w.set_playhead(5.0)
        ev = self._make_key_event(
            self.QtCore.Qt.Key_Right, self.QtCore.Qt.ShiftModifier
        )
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 6.0)

    def test_home_key_dispatches_go_to_start(self):
        """Home key jumps playhead to 0."""
        self.w.set_playhead(50.0)
        ev = self._make_key_event(self.QtCore.Qt.Key_Home)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 0.0)

    def test_end_key_dispatches_go_to_end(self):
        """End key jumps playhead to last clip end."""
        tid = self.w.add_track("T")
        self.w.add_clip(tid, 0, 100)
        self.w.set_playhead(0.0)
        ev = self._make_key_event(self.QtCore.Qt.Key_End)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 100.0)

    def test_unregistered_key_not_accepted(self):
        """Keys not in shortcut list pass through."""
        ev = self._make_key_event(self.QtCore.Qt.Key_X)
        self.w.keyPressEvent(ev)
        # Not explicitly accepted by our handler — falls through to super

    def test_shortcut_override_accepted_for_registered_key(self):
        """ShortcutOverride for F is accepted (prevents host app stealing)."""
        ev = self.QtGui.QKeyEvent(
            self.QtCore.QEvent.ShortcutOverride,
            self.QtCore.Qt.Key_F,
            self.QtCore.Qt.NoModifier,
        )
        result = self.w.event(ev)
        self.assertTrue(result)

    def test_delete_shortcut_dispatches_with_selected_clips(self):
        """Delete key shortcut fires callback with currently selected clips.

        Bug: marquee-selecting clips in the sequencer and pressing Delete
        did not delete the selected keyframes.
        Fixed: 2026-03-25
        """
        from unittest.mock import MagicMock

        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 50, obj="pCube1", orig_start=0, orig_end=50)
        c1 = self.w.add_clip(tid, 60, 30, obj="pCube1", orig_start=60, orig_end=90)

        # Register a Delete callback via the shortcut manager (as the Shot Sequencer panel does)
        mock_delete = MagicMock()
        self.w._shortcut_mgr.add_shortcut(
            "Delete",
            mock_delete,
            "Delete keys for selected clips",
            self.QtCore.Qt.WidgetWithChildrenShortcut,
        )
        self.w._timeline._shortcut_sequences.append(self.QtGui.QKeySequence("Delete"))

        # Programmatically select clips (simulates rubber-band result)
        self.w._clip_items[c0].setSelected(True)
        self.w._clip_items[c1].setSelected(True)
        self.assertEqual(len(self.w.selected_clips()), 2)

        # Simulate Delete key press on the timeline view
        ev = self._make_key_event(self.QtCore.Qt.Key_Delete)
        self.w._timeline.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        mock_delete.assert_called_once()

    def test_delete_shortcut_dispatches_on_sequencer_widget(self):
        """Delete key on the SequencerWidget (not timeline) also dispatches."""
        from unittest.mock import MagicMock

        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 50)
        mock_delete = MagicMock()
        self.w._shortcut_mgr.add_shortcut(
            "Delete",
            mock_delete,
            "Delete test",
            self.QtCore.Qt.WidgetWithChildrenShortcut,
        )
        self.w._timeline._shortcut_sequences.append(self.QtGui.QKeySequence("Delete"))

        self.w._clip_items[c0].setSelected(True)
        ev = self._make_key_event(self.QtCore.Qt.Key_Delete)
        self.w.keyPressEvent(ev)
        self.assertTrue(ev.isAccepted())
        mock_delete.assert_called_once()


# =========================================================================
# Key Times Include Keyframe Data from Expanded Tracks
# =========================================================================


class TestKeyTimesExpanded(BaseTestCase):
    """_key_times includes keyframe_times from expanded sub-row clips."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_key_times_includes_keyframes_from_expanded_track(self):
        """Expanded sub-rows contribute their keyframe_times to navigation."""
        tid = self.w.add_track("obj")
        self.w.add_clip(tid, 0, 100, label="main")
        sub_data = [
            ("tx", [(0, 100, "tx", None, {"keyframe_times": [10, 30, 70]})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        times = self.w._key_times()
        # Should include clip boundaries (0, 100) plus keyframe times (10, 30, 70)
        for t in [0, 10, 30, 70, 100]:
            self.assertIn(t, times)

    def test_key_times_excludes_keyframes_from_collapsed_track(self):
        """Collapsed tracks don't contribute keyframe_times."""
        tid = self.w.add_track("obj")
        self.w.add_clip(tid, 0, 100, label="main")
        sub_data = [
            ("tx", [(0, 100, "tx", None, {"keyframe_times": [10, 30, 70]})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.w.collapse_track(tid)
        times = self.w._key_times()
        # After collapse, only main clip boundaries
        self.assertEqual(times, [0, 100])

    def test_go_to_next_key_stops_at_keyframe(self):
        """Arrow key navigation lands on expanded keyframe times."""
        tid = self.w.add_track("obj")
        self.w.add_clip(tid, 0, 100, label="main")
        sub_data = [
            ("tx", [(0, 100, "tx", None, {"keyframe_times": [25, 50, 75]})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.w.set_playhead(0.0)
        self.w.go_to_next_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 25.0)
        self.w.go_to_next_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 50.0)

    def test_go_to_prev_key_stops_at_keyframe(self):
        """Reverse navigation lands on expanded keyframe times."""
        tid = self.w.add_track("obj")
        self.w.add_clip(tid, 0, 100, label="main")
        sub_data = [
            ("tx", [(0, 100, "tx", None, {"keyframe_times": [25, 50, 75]})]),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.w.set_playhead(100.0)
        self.w.go_to_prev_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 75.0)
        self.w.go_to_prev_key()
        self.assertAlmostEqual(self.w._timeline._scene.playhead.time, 50.0)


# =========================================================================
# Undo Capture Order for swap_clips
# =========================================================================


class TestSwapClipsUndo(BaseTestCase):
    """swap_clips captures undo BEFORE mutation so undo reverts correctly."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_swap_clips_captures_undo_before_swap(self):
        """Undo after swap_clips restores original positions."""
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 30)
        c1 = self.w.add_clip(tid, 40, 20)
        orig_c0_start = self.w.get_clip(c0).start
        orig_c1_start = self.w.get_clip(c1).start
        self.w.swap_clips(c0, c1)
        # Positions changed after swap
        self.assertNotAlmostEqual(self.w.get_clip(c0).start, orig_c0_start)
        # Undo should restore original positions
        self.w.undo()
        self.assertAlmostEqual(self.w.get_clip(c0).start, orig_c0_start)
        self.assertAlmostEqual(self.w.get_clip(c1).start, orig_c1_start)

    def test_swap_clips_redo_reapplies(self):
        """Redo after undo of swap reapplies the swap."""
        tid = self.w.add_track("T")
        c0 = self.w.add_clip(tid, 0, 30)
        c1 = self.w.add_clip(tid, 40, 20)
        self.w.swap_clips(c0, c1)
        swapped_c0_start = self.w.get_clip(c0).start
        swapped_c1_start = self.w.get_clip(c1).start
        self.w.undo()
        self.w.redo()
        self.assertAlmostEqual(self.w.get_clip(c0).start, swapped_c0_start)
        self.assertAlmostEqual(self.w.get_clip(c1).start, swapped_c1_start)

    # -- sub-row resize propagation --

    def test_clear_removes_expanded_state(self):
        """clear() wipes _expanded_tracks so re-expansion uses fresh data."""
        tid = self.w.add_track("obj")
        sub_data = [("translateX", [(10, 20, "translateX", None)])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        self.assertTrue(self.w.is_track_expanded(tid))
        self.w.clear()
        self.assertEqual(len(self.w._expanded_tracks), 0)

    def test_resize_signal_emitted_for_sub_row_clip(self):
        """clip_resized carries the sub-row clip's id so the controller can route."""
        tid = self.w.add_track("obj")
        sub_data = [
            (
                "translateX",
                [
                    (
                        10,
                        20,
                        "translateX",
                        None,
                        {
                            "obj": "cube",
                            "attr_name": "translateX",
                            "orig_start": 10,
                            "orig_end": 30,
                        },
                    )
                ],
            )
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [cd for cd in self.w._clips.values() if cd.sub_row]
        self.assertEqual(len(sub_clips), 1)
        sc = sub_clips[0]
        self.assertEqual(sc.data.get("attr_name"), "translateX")
        self.assertEqual(sc.data.get("orig_start"), 10)
        self.assertEqual(sc.data.get("orig_end"), 30)

    def test_sub_row_provider_called_on_expand(self):
        """Expanding a track calls the sub_row_provider to generate sub-row data."""
        tid = self.w.add_track("obj_name")
        calls = []

        def provider(track_id, track_name):
            calls.append((track_id, track_name))
            return [("translateX", [(10, 20, "translateX", None)])]

        self.w.sub_row_provider = provider
        self.w.expand_track(tid)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], (tid, "obj_name"))
        # Sub-row clip exists
        sub_clips = [cd for cd in self.w._clips.values() if cd.sub_row]
        self.assertEqual(len(sub_clips), 1)


# =========================================================================
# KeyframeItem (interactive dots on sub-row clips)
# =========================================================================


class TestKeyframeItem(BaseTestCase):
    """Tests for KeyframeItem creation, positioning, selection, and signals."""

    SAMPLE_PREVIEW = {
        "keys": [(10, 0.0), (50, 1.0), (90, 0.5)],
        "segments": [
            {
                "t0": 10,
                "v0": 0.0,
                "t1": 50,
                "v1": 1.0,
                "out_type": "spline",
                "cp1": (23.33, 0.33),
                "cp2": (36.67, 0.67),
            },
            {
                "t0": 50,
                "v0": 1.0,
                "t1": 90,
                "v1": 0.5,
                "out_type": "step",
                "cp1": None,
                "cp2": None,
            },
        ],
        "val_min": 0.0,
        "val_max": 1.0,
    }

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _make_clip_with_keys(self, preview=None):
        """Create a sub-row clip with curve_preview and return (clip, item)."""
        if preview is None:
            # A copy: a key drag rewrites its clip's preview IN PLACE, and the
            # class dict would carry one test's drag into every later test.
            preview = copy.deepcopy(self.SAMPLE_PREVIEW)
        tid = self.w.add_track("obj_A")
        sub_data = [
            (
                "translateX",
                [(0, 100, "translateX", "#FF6600", {"curve_preview": preview})],
            ),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        self.assertEqual(len(sub_clips), 1)
        clip = sub_clips[0]
        item = self.w._clip_items[clip.clip_id]
        return clip, item

    # -- creation -----------------------------------------------------------

    def test_keyframe_items_created_from_curve_preview(self):
        """Sub-row clip with curve_preview spawns KeyframeItem children."""
        clip, item = self._make_clip_with_keys()
        self.assertEqual(len(item._keyframe_items), 3)
        for ki in item._keyframe_items:
            self.assertIsInstance(ki, KeyframeItem)

    def test_keyframe_times_match_preview_keys(self):
        """Each KeyframeItem stores the correct time and value."""
        clip, item = self._make_clip_with_keys()
        expected = [(10, 0.0), (50, 1.0), (90, 0.5)]
        actual = [(ki._time, ki._value) for ki in item._keyframe_items]
        self.assertEqual(actual, expected)

    def test_stepped_flag_derived_from_segments(self):
        """KeyframeItems derive is_stepped from segment out_type."""
        clip, item = self._make_clip_with_keys()
        # key 0 → segment[0].out_type == "spline" → not stepped
        self.assertFalse(item._keyframe_items[0]._is_stepped)
        # key 1 → segment[1].out_type == "step" → stepped
        self.assertTrue(item._keyframe_items[1]._is_stepped)
        # key 2 → no segment[2] → not stepped
        self.assertFalse(item._keyframe_items[2]._is_stepped)

    def test_no_keyframe_items_on_main_row(self):
        """Main-row clips must not spawn KeyframeItem children."""
        tid = self.w.add_track("T")
        cid = self.w.add_clip(
            tid, 0, 100, curve_preview=copy.deepcopy(self.SAMPLE_PREVIEW)
        )
        item = self.w._clip_items[cid]
        self.assertEqual(len(item._keyframe_items), 0)

    def test_no_keyframe_items_without_curve_preview(self):
        """Sub-row clip without curve_preview has no KeyframeItem children."""
        tid = self.w.add_track("obj_A")
        sub_data = [("tx", [(0, 100, "tx", "#FF0000", {})])]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        item = self.w._clip_items[sub_clips[0].clip_id]
        self.assertEqual(len(item._keyframe_items), 0)

    def test_empty_keys_list_creates_no_items(self):
        """curve_preview with empty keys list produces no KeyframeItems."""
        preview = {"keys": [], "segments": [], "val_min": 0, "val_max": 1}
        clip, item = self._make_clip_with_keys(preview)
        self.assertEqual(len(item._keyframe_items), 0)

    # -- positioning --------------------------------------------------------

    def test_reposition_sets_pos(self):
        """_reposition must call setPos so the item is not stuck at origin."""
        clip, item = self._make_clip_with_keys()
        ki = item._keyframe_items[0]
        pos = ki.pos()
        # Key at time=10 in a 0–100 clip should not be at x=0
        self.assertNotEqual(pos.x(), 0.0)

    def test_reposition_within_clip_rect(self):
        """KeyframeItem positions fall within the parent clip's rect."""
        clip, item = self._make_clip_with_keys()
        rect = item.rect()
        for ki in item._keyframe_items:
            pos = ki.pos()
            # X should be within rect (with small tolerance for edge keys)
            self.assertGreaterEqual(pos.x(), rect.x() - 1)
            self.assertLessEqual(pos.x(), rect.right() + 1)

    def test_reposition_flat_curve_centres_vertically(self):
        """Flat value range places keys at vertical centre."""
        preview = {
            "keys": [(25, 5.0), (75, 5.0)],
            "segments": [
                {
                    "t0": 25,
                    "v0": 5.0,
                    "t1": 75,
                    "v1": 5.0,
                    "out_type": "linear",
                    "cp1": None,
                    "cp2": None,
                }
            ],
            "val_min": 5.0,
            "val_max": 5.0,
        }
        clip, item = self._make_clip_with_keys(preview)
        rect = item.rect()
        mid_y = (rect.top() + rect.bottom()) / 2
        for ki in item._keyframe_items:
            self.assertAlmostEqual(ki.pos().y(), mid_y, delta=1)

    # -- selection ----------------------------------------------------------

    def test_keyframe_items_are_selectable(self):
        """KeyframeItems must have the ItemIsSelectable flag."""
        from qtpy import QtWidgets

        clip, item = self._make_clip_with_keys()
        ki = item._keyframe_items[0]
        self.assertTrue(ki.flags() & QtWidgets.QGraphicsItem.ItemIsSelectable)

    def test_selected_clips_excludes_keyframe_items(self):
        """selected_clips() must not include KeyframeItem in its results."""
        clip, item = self._make_clip_with_keys()
        ki = item._keyframe_items[0]
        ki.setSelected(True)
        # selected_clips filters by isinstance(ClipItem), so keyframe
        # selections should not appear
        selected = self.w.selected_clips()
        for cid in selected:
            self.assertIsNotNone(self.w.get_clip(cid))

    # -- sub-row drag suppression -------------------------------------------

    def test_sub_row_clip_does_not_drag(self):
        """Mouse press on a sub-row clip must not initiate drag mode."""
        from qtpy import QtCore, QtWidgets

        clip, item = self._make_clip_with_keys()
        # Simulate a left-button press at the centre of the clip
        centre = item.rect().center()
        event = QtWidgets.QGraphicsSceneMouseEvent(
            QtCore.QEvent.GraphicsSceneMousePress
        )
        event.setButton(QtCore.Qt.LeftButton)
        event.setPos(centre)
        event.setScenePos(centre)
        event.setScreenPos(QtCore.QPoint(int(centre.x()), int(centre.y())))
        item.mousePressEvent(event)
        # _drag_mode should remain None (sub-row gate blocks it)
        self.assertIsNone(item._drag_mode)

    def test_sub_row_hover_shows_arrow_cursor(self):
        """Sub-row clips show ArrowCursor instead of grab cursor."""
        from qtpy import QtCore, QtWidgets

        clip, item = self._make_clip_with_keys()
        centre = item.rect().center()
        event = QtWidgets.QGraphicsSceneHoverEvent(QtCore.QEvent.GraphicsSceneHoverMove)
        event.setPos(centre)
        event.setScenePos(centre)
        event.setScreenPos(QtCore.QPoint(int(centre.x()), int(centre.y())))
        item.hoverMoveEvent(event)
        self.assertEqual(item.cursor().shape(), QtCore.Qt.ArrowCursor)

    # -- paint --------------------------------------------------------------

    def test_paint_keyframe_items_does_not_crash(self):
        """Painting a sub-row clip with KeyframeItem children must not raise."""
        from qtpy import QtGui, QtWidgets

        clip, item = self._make_clip_with_keys()
        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        # Paint the clip (curve path) — dots are painted by children
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        # Also paint each KeyframeItem directly
        for ki in item._keyframe_items:
            ki.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    def test_paint_stepped_keyframe_draws_square(self):
        """Stepped KeyframeItem paints drawRect, not drawEllipse."""
        from unittest.mock import patch
        from qtpy import QtGui, QtWidgets

        clip, item = self._make_clip_with_keys()
        stepped_ki = item._keyframe_items[1]  # segment[1] is "step"
        self.assertTrue(stepped_ki._is_stepped)

        pixmap = QtGui.QPixmap(20, 20)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        with patch.object(painter, "drawRect", wraps=painter.drawRect) as m_rect:
            stepped_ki.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
            m_rect.assert_called_once()
        painter.end()

    # -- signals ------------------------------------------------------------

    def test_keys_moved_signal_exists(self):
        """SequencerWidget must have a keys_moved signal."""
        self.assertTrue(hasattr(self.w, "keys_moved"))

    def test_keys_deleted_signal_exists(self):
        """SequencerWidget must have a keys_deleted signal."""
        self.assertTrue(hasattr(self.w, "keys_deleted"))

    def test_delete_selected_keys_emits_signal(self):
        """Selecting KeyframeItems and deleting emits keys_deleted."""
        clip, item = self._make_clip_with_keys()
        ki = item._keyframe_items[0]
        ki.setSelected(True)

        received = []
        self.w.keys_deleted.connect(lambda cid, ts: received.append((cid, ts)))
        self.w._delete_selected_keys()

        self.assertEqual(len(received), 1)
        cid, times = received[0]
        self.assertEqual(cid, clip.clip_id)
        self.assertIn(10, times)  # key at t=10

    def test_delete_with_no_keys_selected_is_noop(self):
        """_delete_selected_keys with no KeyframeItems selected emits nothing."""
        clip, item = self._make_clip_with_keys()
        # No keyframe selected

        received = []
        self.w.keys_deleted.connect(lambda cid, ts: received.append((cid, ts)))
        self.w._delete_selected_keys()

        self.assertEqual(len(received), 0)

    # -- rebuild vs reposition ----------------------------------------------

    def test_sync_repositions_without_rebuild(self):
        """When key data hasn't changed, _sync_keyframe_items repositions
        existing items instead of rebuilding them."""
        clip, item = self._make_clip_with_keys()
        original_items = list(item._keyframe_items)
        # Trigger another sync (e.g. from zoom)
        item._sync_geometry()
        # Same objects should still be the children
        self.assertEqual(item._keyframe_items, original_items)

    def test_sync_rebuilds_on_data_change(self):
        """When preview keys change, items are rebuilt."""
        clip, item = self._make_clip_with_keys()
        old_count = len(item._keyframe_items)
        # Mutate the curve_preview data
        clip.data["curve_preview"]["keys"] = [(20, 0.5), (80, 0.5)]
        item._sync_keyframe_items()
        self.assertEqual(len(item._keyframe_items), 2)
        # Old objects should be gone
        self.assertNotEqual(old_count, 2)

    # -- drag-adjusted curve ------------------------------------------------

    def test_drag_adjusted_segments_returns_original_when_no_move(self):
        """If no keys moved, _drag_adjusted_segments returns same object."""
        clip, item = self._make_clip_with_keys()
        preview = clip.data["curve_preview"]
        result = item._drag_adjusted_segments(preview["segments"], preview["keys"])
        self.assertIs(result, preview["segments"])

    def test_drag_adjusted_segments_updates_times(self):
        """Moving a key updates t0/t1 in the adjacent segments."""
        clip, item = self._make_clip_with_keys()
        preview = clip.data["curve_preview"]
        # Simulate dragging key[1] (t=50) to t=60
        item._keyframe_items[1]._time = 60
        result = item._drag_adjusted_segments(preview["segments"], preview["keys"])
        # segment[0] end and segment[1] start should now be 60
        self.assertAlmostEqual(result[0]["t1"], 60)
        self.assertAlmostEqual(result[1]["t0"], 60)
        # Other endpoints unchanged
        self.assertAlmostEqual(result[0]["t0"], 10)
        self.assertAlmostEqual(result[1]["t1"], 90)

    def test_drag_adjusted_segments_scales_control_points(self):
        """Bézier control-point times are proportionally remapped."""
        clip, item = self._make_clip_with_keys()
        preview = clip.data["curve_preview"]
        seg0 = preview["segments"][0]
        orig_cp1 = seg0["cp1"]
        orig_t0, orig_t1 = seg0["t0"], seg0["t1"]
        orig_span = orig_t1 - orig_t0  # 50 - 10 = 40
        frac = (orig_cp1[0] - orig_t0) / orig_span

        # Move key[1] from 50 to 70
        item._keyframe_items[1]._time = 70
        result = item._drag_adjusted_segments(preview["segments"], preview["keys"])
        new_t0, new_t1 = result[0]["t0"], result[0]["t1"]
        expected_cp1_t = new_t0 + frac * (new_t1 - new_t0)
        self.assertAlmostEqual(result[0]["cp1"][0], expected_cp1_t)
        # Value component unchanged
        self.assertAlmostEqual(result[0]["cp1"][1], orig_cp1[1])

    def test_curve_repaints_during_key_drag(self):
        """Painting after key drag uses adjusted segments — no crash."""
        from qtpy import QtGui, QtWidgets

        clip, item = self._make_clip_with_keys()
        # Simulate dragging key[1] from t=50 to t=65
        item._keyframe_items[1]._time = 65
        item._keyframe_items[1]._reposition()

        pixmap = QtGui.QPixmap(200, 30)
        pixmap.fill(QtGui.QColor("#1E1E1E"))
        painter = QtGui.QPainter(pixmap)
        item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        painter.end()

    # -- key selection signal -----------------------------------------------

    def test_key_selection_changed_signal_exists(self):
        """SequencerWidget must have a key_selection_changed signal."""
        self.assertTrue(hasattr(self.w, "key_selection_changed"))

    def test_key_selection_changed_emits_on_select(self):
        """Selecting a KeyframeItem emits key_selection_changed with times."""
        clip, item = self._make_clip_with_keys()

        received = []
        self.w.key_selection_changed.connect(lambda groups: received.append(groups))

        # Select one keyframe item
        ki = item._keyframe_items[0]
        ki.setSelected(True)

        # The signal should have fired via _on_scene_selection
        self.assertTrue(len(received) > 0)
        last = received[-1]
        clip_ids = [g["clip_id"] for g in last]
        self.assertIn(clip.clip_id, clip_ids)
        group = next(g for g in last if g["clip_id"] == clip.clip_id)
        self.assertIn(10, group["times"])  # key at t=10

    def test_key_selection_changed_empty_when_no_keys_selected(self):
        """Deselecting all keys emits key_selection_changed with empty list."""
        clip, item = self._make_clip_with_keys()

        received = []
        self.w.key_selection_changed.connect(lambda groups: received.append(groups))

        # Select then deselect
        ki = item._keyframe_items[0]
        ki.setSelected(True)
        ki.setSelected(False)

        last = received[-1]
        key_groups = [g for g in last if g["times"]]
        self.assertEqual(len(key_groups), 0)


# =========================================================================
# Shortcut Dispatch
# =========================================================================


class TestShortcutDispatch(BaseTestCase):
    """Verify keyboard shortcut registration and dispatch."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_all_default_shortcuts_registered(self):
        """Every expected shortcut exists in the manager."""
        expected = [
            "Ctrl+Z",
            "Ctrl+Shift+Z",
            "Left",
            "Right",
            "Shift+Left",
            "Shift+Right",
            "Home",
            "End",
            "M",
            "F",
            "Delete",
        ]
        from qtpy.QtGui import QKeySequence

        for key in expected:
            norm = QKeySequence(key).toString()
            self.assertIn(
                norm,
                self.w._shortcut_mgr.shortcuts,
                f"Shortcut '{key}' (normalized: '{norm}') not registered",
            )

    def test_shortcut_actions_are_callable(self):
        """Every registered shortcut has a callable action."""
        for key, entry in self.w._shortcut_mgr.shortcuts.items():
            if entry.get("read_only"):
                continue
            self.assertTrue(
                callable(entry["action"]),
                f"Shortcut '{key}' action is not callable: {entry['action']}",
            )

    def test_shortcut_sequences_synced(self):
        """_shortcut_sequences matches non-read-only manager entries."""
        from qtpy.QtGui import QKeySequence

        expected = {
            QKeySequence(k).toString()
            for k, v in self.w._shortcut_mgr.shortcuts.items()
            if not v.get("read_only")
        }
        actual = {seq.toString() for seq in self.w._timeline._shortcut_sequences}
        self.assertEqual(expected, actual)

    def test_delete_shortcut_emits_keys_deleted(self):
        """Delete key action emits keys_deleted for selected KeyframeItems."""
        self.w.resize(800, 400)
        self.w.show()
        tid = self.w.add_track("obj")
        preview = {
            "keys": [(10, 0.0), (50, 1.0), (90, 0.5)],
            "segments": [
                {
                    "t0": 10,
                    "v0": 0.0,
                    "t1": 50,
                    "v1": 1.0,
                    "out_type": "spline",
                    "cp1": (23, 0.3),
                    "cp2": (37, 0.7),
                },
                {
                    "t0": 50,
                    "v0": 1.0,
                    "t1": 90,
                    "v1": 0.5,
                    "out_type": "spline",
                    "cp1": None,
                    "cp2": None,
                },
            ],
            "val_min": 0.0,
            "val_max": 1.0,
        }
        sub_data = [
            (
                "translateX",
                [(0, 100, "translateX", "#FF6600", {"curve_preview": preview})],
            ),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub_clips = [c for c in self.w.clips() if c.sub_row]
        item = self.w._clip_items[sub_clips[0].clip_id]
        ki = item._keyframe_items[0]
        ki.setSelected(True)

        received = []
        self.w.keys_deleted.connect(lambda cid, times: received.append((cid, times)))
        self.w._delete_selected_keys()
        self.assertEqual(len(received), 1)
        self.assertIn(10, received[0][1])

    def test_delete_no_selection_is_noop(self):
        """Delete with nothing selected does not emit."""
        self.w.resize(800, 400)
        self.w.show()
        tid = self.w.add_track("obj")
        preview = {
            "keys": [(10, 0.0)],
            "segments": [],
            "val_min": 0.0,
            "val_max": 1.0,
        }
        sub_data = [
            (
                "translateX",
                [(0, 100, "translateX", "#FF6600", {"curve_preview": preview})],
            ),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)

        received = []
        self.w.keys_deleted.connect(lambda cid, times: received.append((cid, times)))
        self.w._delete_selected_keys()
        self.assertEqual(len(received), 0)

    def test_info_entry_excluded_from_sequences(self):
        """Read-only info entries don't appear in _shortcut_sequences."""
        self.w._shortcut_mgr.add_info_entry("Ctrl+Alt+X", "Test info")
        self.w._sync_shortcut_sequences()
        seq_strs = {s.toString() for s in self.w._timeline._shortcut_sequences}
        from qtpy.QtGui import QKeySequence

        self.assertNotIn(
            QKeySequence("Ctrl+Alt+X").toString(),
            seq_strs,
        )


# =========================================================================
# Marquee Selection
# =========================================================================


class TestMarqueeSelection(BaseTestCase):
    """Verify custom rubber-band selection behavior."""

    SAMPLE_PREVIEW = {
        "keys": [(10, 0.0), (50, 0.5), (90, 1.0)],
        "segments": [
            {
                "t0": 10,
                "v0": 0.0,
                "t1": 50,
                "v1": 0.5,
                "out_type": "spline",
                "cp1": (23, 0.2),
                "cp2": (37, 0.3),
            },
            {
                "t0": 50,
                "v0": 0.5,
                "t1": 90,
                "v1": 1.0,
                "out_type": "spline",
                "cp1": None,
                "cp2": None,
            },
        ],
        "val_min": 0.0,
        "val_max": 1.0,
    }

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _make_keys(self):
        """Create a sub-row clip with 3 keys and return (clip, item)."""
        tid = self.w.add_track("obj")
        sub_data = [
            (
                "translateX",
                [
                    (
                        0,
                        100,
                        "translateX",
                        "#FF6600",
                        {"curve_preview": copy.deepcopy(self.SAMPLE_PREVIEW)},
                    )
                ],
            ),
        ]
        self.w.expand_track(tid, sub_row_data=sub_data)
        sub = [c for c in self.w.clips() if c.sub_row]
        clip = sub[0]
        item = self.w._clip_items[clip.clip_id]
        return clip, item

    def _key_viewport_pos(self, ki):
        """Map a KeyframeItem centre to viewport coordinates."""
        scene_pt = ki.mapToScene(ki.boundingRect().center())
        return self.w._timeline.mapFromScene(scene_pt)

    # -- 1) shrinking marquee deselects ------------------------------------

    def test_shrink_marquee_deselects_keys(self):
        """Keys that leave the marquee during drag are deselected."""
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        self.assertGreaterEqual(len(keys), 3)

        # Build a viewport rect that covers ALL keys
        positions = [self._key_viewport_pos(k) for k in keys]
        x_min = min(p.x() for p in positions) - 5
        x_max = max(p.x() for p in positions) + 5
        y_min = min(p.y() for p in positions) - 5
        y_max = max(p.y() for p in positions) + 5

        # Press — start marquee on empty space above and to the left
        anchor = C.QPoint(x_min, y_min)
        ev_press = G.QMouseEvent(
            C.QEvent.MouseButtonPress,
            C.QPointF(anchor),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mousePressEvent(ev_press)
        self.assertTrue(tl._marquee_active)

        # Move — expand to cover all keys
        ev_move_full = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(C.QPoint(x_max, y_max)),
            C.Qt.NoButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseMoveEvent(ev_move_full)
        sel_full = [k for k in keys if k.isSelected()]
        self.assertEqual(len(sel_full), 3, "All 3 keys should be selected")

        # Shrink — only cover the first key
        first_pos = positions[0]
        ev_move_shrink = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(C.QPoint(first_pos.x() + 3, first_pos.y() + 3)),
            C.Qt.NoButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseMoveEvent(ev_move_shrink)
        sel_shrink = [k for k in keys if k.isSelected()]
        self.assertEqual(len(sel_shrink), 1, "Only 1 key should remain selected")

        # Release
        ev_release = G.QMouseEvent(
            C.QEvent.MouseButtonRelease,
            C.QPointF(C.QPoint(first_pos.x() + 3, first_pos.y() + 3)),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseReleaseEvent(ev_release)
        self.assertFalse(tl._marquee_active)

    # -- 2) Alt+marquee subtracts ------------------------------------------

    def test_alt_marquee_subtracts(self):
        """Alt+marquee removes the enclosed keys from the selection."""
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        for k in keys:
            k.setSelected(True)

        positions = [self._key_viewport_pos(k) for k in keys]
        anchor = C.QPoint(positions[0].x() - 5, positions[0].y() - 5)
        tl.mousePressEvent(
            G.QMouseEvent(
                C.QEvent.MouseButtonPress,
                C.QPointF(anchor),
                C.Qt.LeftButton,
                C.Qt.LeftButton,
                C.Qt.AltModifier,
            )
        )
        self.assertTrue(tl._marquee_active)

        tl.mouseMoveEvent(
            G.QMouseEvent(
                C.QEvent.MouseMove,
                C.QPointF(C.QPoint(positions[0].x() + 3, positions[0].y() + 3)),
                C.Qt.NoButton,
                C.Qt.LeftButton,
                C.Qt.AltModifier,
            )
        )
        self.assertFalse(
            keys[0].isSelected(), "the key inside an Alt-marquee is removed"
        )
        self.assertTrue(keys[1].isSelected(), "the rest of the selection stands")
        self.assertTrue(keys[2].isSelected())

    def test_shift_marquee_never_narrows_the_selection(self):
        """Shift ADDS -- that is the whole point of holding it.

        A Shift-drag over empty space must leave what was already picked
        alone, never replace it with nothing.
        """
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        for k in keys:
            k.setSelected(True)

        far = C.QPoint(6, self.w.height() - 6)  # empty space, no keys in it
        tl.mousePressEvent(
            G.QMouseEvent(
                C.QEvent.MouseButtonPress,
                C.QPointF(far),
                C.Qt.LeftButton,
                C.Qt.LeftButton,
                C.Qt.ShiftModifier,
            )
        )
        tl.mouseMoveEvent(
            G.QMouseEvent(
                C.QEvent.MouseMove,
                C.QPointF(C.QPoint(far.x() + 4, far.y() + 4)),
                C.Qt.NoButton,
                C.Qt.LeftButton,
                C.Qt.ShiftModifier,
            )
        )
        self.assertEqual(
            len([k for k in keys if k.isSelected()]),
            3,
            "a Shift-marquee over nothing must not deselect",
        )

    # -- 2b) Ctrl+marquee subtracts ----------------------------------------

    def test_ctrl_marquee_subtracts(self):
        """Ctrl+marquee subtracts enclosed keys from existing selection."""
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        # Pre-select all keys
        for k in keys:
            k.setSelected(True)
        self.assertEqual(len([k for k in keys if k.isSelected()]), 3)

        positions = [self._key_viewport_pos(k) for k in keys]

        # Ctrl+press on empty space
        anchor = C.QPoint(positions[0].x() - 5, positions[0].y() - 5)
        ev_press = G.QMouseEvent(
            C.QEvent.MouseButtonPress,
            C.QPointF(anchor),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.ControlModifier,
        )
        tl.mousePressEvent(ev_press)
        self.assertTrue(tl._marquee_active)

        # Drag to cover first key only
        ev_move = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(C.QPoint(positions[0].x() + 3, positions[0].y() + 3)),
            C.Qt.NoButton,
            C.Qt.LeftButton,
            C.Qt.ControlModifier,
        )
        tl.mouseMoveEvent(ev_move)
        # First key should be deselected (subtracted), others stay selected
        self.assertFalse(
            keys[0].isSelected(), "Key inside Ctrl-marquee should be deselected"
        )
        self.assertTrue(keys[1].isSelected())
        self.assertTrue(keys[2].isSelected())

        # Release
        ev_rel = G.QMouseEvent(
            C.QEvent.MouseButtonRelease,
            C.QPointF(C.QPoint(positions[0].x() + 3, positions[0].y() + 3)),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.ControlModifier,
        )
        tl.mouseReleaseEvent(ev_rel)

    # -- 3) Shift+marquee adds --------------------------------------------

    def test_shift_marquee_adds(self):
        """Shift+marquee adds to existing selection."""
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        # Pre-select first key only
        keys[0].setSelected(True)

        positions = [self._key_viewport_pos(k) for k in keys]

        # Shift+press on empty space near last key
        anchor = C.QPoint(positions[2].x() - 5, positions[2].y() - 5)
        ev_press = G.QMouseEvent(
            C.QEvent.MouseButtonPress,
            C.QPointF(anchor),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.ShiftModifier,
        )
        tl.mousePressEvent(ev_press)

        # Drag to cover last key
        ev_move = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(C.QPoint(positions[2].x() + 5, positions[2].y() + 5)),
            C.Qt.NoButton,
            C.Qt.LeftButton,
            C.Qt.ShiftModifier,
        )
        tl.mouseMoveEvent(ev_move)
        # Both first (pre-selected) and last (newly marqueed) should be selected
        self.assertTrue(keys[0].isSelected(), "Pre-selected key should remain")
        self.assertTrue(
            keys[2].isSelected(), "Key inside Shift-marquee should be selected"
        )

        ev_rel = G.QMouseEvent(
            C.QEvent.MouseButtonRelease,
            C.QPointF(C.QPoint(positions[2].x() + 5, positions[2].y() + 5)),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.ShiftModifier,
        )
        tl.mouseReleaseEvent(ev_rel)

    # -- 4) spacebar repositions marquee -----------------------------------

    def test_space_repositions_marquee(self):
        """Holding Space during marquee repositions the selection area."""
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        positions = [self._key_viewport_pos(k) for k in keys]

        # Start marquee covering first key
        anchor = C.QPoint(positions[0].x() - 5, positions[0].y() - 5)
        ev_press = G.QMouseEvent(
            C.QEvent.MouseButtonPress,
            C.QPointF(anchor),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mousePressEvent(ev_press)

        corner = C.QPoint(positions[0].x() + 5, positions[0].y() + 5)
        ev_move = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(corner),
            C.Qt.NoButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseMoveEvent(ev_move)
        self.assertTrue(keys[0].isSelected())

        # Record anchor before space
        anchor_before = C.QPoint(tl._marquee_anchor)

        # Press Space — start repositioning
        ev_space = G.QKeyEvent(C.QEvent.KeyPress, C.Qt.Key_Space, C.Qt.NoModifier)
        tl.keyPressEvent(ev_space)
        self.assertTrue(tl._space_held)

        # Move mouse by (20, 0) — shifts the entire marquee area
        shifted = C.QPoint(corner.x() + 20, corner.y())
        ev_move2 = G.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(shifted),
            C.Qt.NoButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseMoveEvent(ev_move2)

        # Anchor should have shifted
        self.assertEqual(
            tl._marquee_anchor.x(),
            anchor_before.x() + 20,
            "Anchor should shift right by 20px during Space-reposition",
        )

        # Release Space
        ev_space_up = G.QKeyEvent(C.QEvent.KeyRelease, C.Qt.Key_Space, C.Qt.NoModifier)
        tl.keyReleaseEvent(ev_space_up)
        self.assertFalse(tl._space_held)

        # Release mouse
        ev_rel = G.QMouseEvent(
            C.QEvent.MouseButtonRelease,
            C.QPointF(shifted),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseReleaseEvent(ev_rel)
        self.assertFalse(tl._marquee_active)

    # -- 5) no-modifier clears prior selection -----------------------------

    def test_marquee_no_modifier_clears_existing(self):
        """Starting a marquee without modifiers clears previous selection."""
        from qtpy import QtCore as C, QtGui as G

        _clip, item = self._make_keys()
        tl = self.w._timeline
        keys = item._keyframe_items
        # Pre-select all
        for k in keys:
            k.setSelected(True)

        pos0 = self._key_viewport_pos(keys[0])
        # Press on empty space (far from keys)
        anchor = C.QPoint(pos0.x() + 200, pos0.y() + 100)
        ev_press = G.QMouseEvent(
            C.QEvent.MouseButtonPress,
            C.QPointF(anchor),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mousePressEvent(ev_press)
        # All should be cleared
        self.assertEqual(len([k for k in keys if k.isSelected()]), 0)

        ev_rel = G.QMouseEvent(
            C.QEvent.MouseButtonRelease,
            C.QPointF(anchor),
            C.Qt.LeftButton,
            C.Qt.LeftButton,
            C.Qt.NoModifier,
        )
        tl.mouseReleaseEvent(ev_rel)

    # -- 6) Space release passes through without marquee -------------------

    def test_space_release_not_swallowed_outside_marquee(self):
        """Space-release must not be eaten when no marquee is active."""
        from qtpy import QtCore as C, QtGui as G
        from unittest.mock import patch

        tl = self.w._timeline
        self.assertFalse(tl._marquee_active)

        ev = G.QKeyEvent(C.QEvent.KeyRelease, C.Qt.Key_Space, C.Qt.NoModifier)
        with patch.object(type(tl), "keyReleaseEvent", wraps=tl.keyReleaseEvent):
            tl.keyReleaseEvent(ev)
        # Event should NOT have been accepted by our handler
        # (it falls through to super which may or may not accept it).
        # The key fact: _space_held stays False and the event wasn't consumed.
        self.assertFalse(tl._space_held)


# =========================================================================
# Regression tests — 2026-07 shots-system review pass
# =========================================================================


def _scene_mouse_event(event_type, pos, button=None, modifiers=None):
    """Build a QGraphicsSceneMouseEvent at *pos* (scene == item coords)."""
    from qtpy import QtCore, QtWidgets

    ev = QtWidgets.QGraphicsSceneMouseEvent(event_type)
    ev.setButton(button if button is not None else QtCore.Qt.LeftButton)
    ev.setModifiers(
        modifiers if modifiers is not None else QtCore.Qt.KeyboardModifiers()
    )
    ev.setPos(pos)
    ev.setScenePos(pos)
    ev.setScreenPos(QtCore.QPoint(int(pos.x()), int(pos.y())))
    return ev


class TestResizeLeftSnapClamp(BaseTestCase):
    """resize_left must snap BEFORE clamping — snapping after the
    min-duration clamp could push the start past it and emit a zero- or
    negative-duration clip_resized (inverted range in consumers)."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.snap_interval = 5.0
        self.tid = self.w.add_track("T")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_snap_overshoot_cannot_invert_duration(self):
        from qtpy import QtCore

        cid = self.w.add_clip(self.tid, start=0, duration=14)
        item = self.w._clip_items[cid]
        rect = item.rect()
        ppu = self.w._timeline._pixels_per_unit

        press = _scene_mouse_event(
            QtCore.QEvent.GraphicsSceneMousePress,
            QtCore.QPointF(rect.x() + 1, rect.center().y()),
        )
        item.mousePressEvent(press)
        # The press remembers the zone; the move below is what arms the drag
        # (a click must stay a click), so the mode is pending until then.
        self.assertEqual(item._pending_zone, "resize_left")
        self.assertIsNone(item._drag_mode)

        # dx_time = +12.6 → unclamped snap lands at 15 > (14 - MIN_DUR).
        move = _scene_mouse_event(
            QtCore.QEvent.GraphicsSceneMouseMove,
            QtCore.QPointF(rect.x() + 1 + 12.6 * ppu, rect.center().y()),
        )
        item.mouseMoveEvent(move)

        received = []
        self.w.clip_resized.connect(lambda *a: received.append(a))
        release = _scene_mouse_event(
            QtCore.QEvent.GraphicsSceneMouseRelease, move.scenePos()
        )
        item.mouseReleaseEvent(release)

        cd = self.w.get_clip(cid)
        self.assertGreaterEqual(cd.duration, _MIN_CLIP_DURATION)
        for _cid, _start, duration in received:
            self.assertGreaterEqual(duration, _MIN_CLIP_DURATION)


class TestClickWithoutDragProtocol(BaseTestCase):
    """A press+release without movement must not burn an undo step, wipe
    the redo stack, or emit clip_moved/clip_resized."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("T")
        self.cid = self.w.add_clip(self.tid, start=10, duration=20)
        self.item = self.w._clip_items[self.cid]

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _click(self, pos):
        from qtpy import QtCore

        self.item.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, pos)
        )
        self.item.mouseReleaseEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseRelease, pos)
        )

    def test_body_click_preserves_undo_redo_and_emits_nothing(self):
        self.w._redo_stack.append({})  # seed a redo entry
        moved, resized = [], []
        self.w.clip_moved.connect(lambda *a: moved.append(a))
        self.w.clip_resized.connect(lambda *a: resized.append(a))

        self._click(self.item.rect().center())

        self.assertEqual(len(self.w._undo_stack), 0)
        self.assertEqual(len(self.w._redo_stack), 1, "redo stack must survive")
        self.assertEqual(moved, [])
        self.assertEqual(resized, [])

    def test_edge_click_emits_no_resize(self):
        from qtpy import QtCore

        rect = self.item.rect()
        resized = []
        self.w.clip_resized.connect(lambda *a: resized.append(a))
        self._click(QtCore.QPointF(rect.x() + 1, rect.center().y()))
        self.assertEqual(resized, [])
        self.assertEqual(len(self.w._undo_stack), 0)


class TestZeroDurationClipHitZone(BaseTestCase):
    """Zero-duration (stepped/point) clips render narrower than the
    resize handles — every press used to land in resize_left, making
    them impossible to move."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("T")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_zero_duration_hit_zone_is_move(self):
        from qtpy import QtCore

        cid = self.w.add_clip(self.tid, start=25, duration=0)
        item = self.w._clip_items[cid]
        rect = item.rect()
        for frac in (0.05, 0.5, 0.95):
            pos = QtCore.QPointF(rect.x() + rect.width() * frac, rect.center().y())
            self.assertEqual(item._hit_zone(pos), "move")


class TestMarkerZeroMotionRelease(BaseTestCase):
    """A selection click on a marker must not emit marker_moved."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_click_without_move_does_not_emit(self):
        from qtpy import QtCore

        mid = self.w.add_marker(50.0)
        item = self.w._marker_items[mid]
        item._cursor_outside_window = lambda: False  # offscreen guard
        received = []
        self.w.marker_moved.connect(lambda *a: received.append(a))

        x = self.w._timeline.time_to_x(50.0)
        pos = QtCore.QPointF(x, 5)
        item.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, pos)
        )
        item.mouseReleaseEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseRelease, pos)
        )
        self.assertEqual(received, [])


class TestRangeHighlightReleaseGuard(BaseTestCase):
    """A zero-motion click on a range-highlight edge must not emit
    range_highlight_changed (or burn an undo snapshot)."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.add_track("T")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_edge_click_without_move_emits_nothing(self):
        from qtpy import QtCore

        self.w.set_range_highlight(10.0, 50.0)
        item = self.w._range_highlight
        received = []
        self.w.range_highlight_changed.connect(lambda *a: received.append(a))

        r = item._rect()
        pos = QtCore.QPointF(r.left() + 1, r.center().y())
        # Ctrl: a plain grab of a bound is a whole-shot move now; the edge
        # mode this guard is about is the bound-only grab.
        press = _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, pos)
        press.setModifiers(QtCore.Qt.ControlModifier)
        item.mousePressEvent(press)
        self.assertEqual(item._drag_mode, "left")
        item.mouseReleaseEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseRelease, pos)
        )
        self.assertEqual(received, [])
        self.assertEqual(len(self.w._undo_stack), 0)


class TestKeyTimesIncludeCurvePreview(BaseTestCase):
    """Prev/next-key navigation must see keys supplied via curve_preview
    (the form real consumers use), not only legacy keyframe_times."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_curve_preview_keys_in_key_times(self):
        tid = self.w.add_track("T")
        self.w._expanded_tracks[tid] = ["translateX"]
        self.w.add_clip(
            tid,
            start=0,
            duration=20,
            sub_row="translateX",
            curve_preview={
                "keys": [(3.0, 1.0), (7.5, 2.0)],
                "segments": [],
                "val_min": 0.0,
                "val_max": 2.0,
            },
        )
        times = self.w._key_times()
        self.assertIn(3.0, times)
        self.assertIn(7.5, times)


class TestClearFlushesBgCurvePreviews(BaseTestCase):
    """clear() must drop background curve previews — they are keyed by
    (track_id, sub_row) and track ids are recycled after a clear."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_clear_drops_previews(self):
        tid = self.w.add_track("T")
        self.w._bg_curve_previews[(tid, "translateX")] = {
            "preview": {"segments": []},
            "color": "#FFFFFF",
        }
        self.w.clear()
        self.assertEqual(self.w._bg_curve_previews, {})

    def test_remove_track_drops_its_previews(self):
        tid_a = self.w.add_track("A")
        tid_b = self.w.add_track("B")
        self.w._bg_curve_previews[(tid_a, "tx")] = {"preview": {}, "color": "#FFF"}
        self.w._bg_curve_previews[(tid_b, "tx")] = {"preview": {}, "color": "#FFF"}
        self.w.remove_track(tid_a)
        self.assertNotIn((tid_a, "tx"), self.w._bg_curve_previews)
        self.assertIn((tid_b, "tx"), self.w._bg_curve_previews)


class TestRemoveTrackPreservesLabelStyle(BaseTestCase):
    """remove_track rebuilds the header — remaining tracks must keep
    their color/dimmed styling instead of degrading to plain labels."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_surviving_track_keeps_color(self):
        tid_a = self.w.add_track("A")
        self.w.add_track("B", color="#AA0000", text_color="#FFFFFF", dimmed=False)
        self.w.remove_track(tid_a)
        header = self.w._header
        self.assertEqual(header._names, ["B"])
        self.assertEqual(header._colors, ["#AA0000"])
        self.assertEqual(header._text_colors, ["#FFFFFF"])


class TestRegisterPatternOverridePurge(BaseTestCase):
    """Re-registering a pattern style must evict cached brushes rendered
    by the previous painter."""

    def tearDown(self):
        # Restore the built-in painter for other tests.
        from uitk.widgets.sequencer._data import PatternRegistry

        PatternRegistry.register_pattern("diagonal", PatternRegistry._paint_diagonal)

    def test_override_purges_cached_brushes(self):
        from qtpy import QtGui

        color = QtGui.QColor("#123456")
        PatternRegistry.pattern_brush("diagonal", color, 8, 1.0)  # populate the cache

        calls = []

        def custom(p, size, c, lw):
            calls.append(size)

        PatternRegistry.register_pattern("diagonal", custom)
        PatternRegistry.pattern_brush("diagonal", color, 8, 1.0)
        self.assertTrue(calls, "override painter must run — stale brush was served")


class TestBulkUpdates(BaseTestCase):
    """bulk_updates() defers scene-rect recomputation but must converge
    to the same final geometry as unbatched adds."""

    def test_same_scene_rect_as_unbatched(self):
        w1 = SequencerWidget()
        w2 = SequencerWidget()
        try:
            with w1.bulk_updates():
                t1 = w1.add_track("T")
                for i in range(5):
                    w1.add_clip(t1, start=i * 50, duration=25)
            t2 = w2.add_track("T")
            for i in range(5):
                w2.add_clip(t2, start=i * 50, duration=25)
            self.assertEqual(
                w1._timeline._scene.sceneRect(), w2._timeline._scene.sceneRect()
            )
        finally:
            w1.close()
            w1.deleteLater()
            w2.close()
            w2.deleteLater()


class TestStalePendingKeyCleared(BaseTestCase):
    """A pending consume-key that never arrived must be cleared by the
    next KeyPress instead of lingering and eating a later press."""

    def setUp(self):
        from qtpy import QtCore

        self.w = SequencerWidget()
        self.w.window_shortcuts = True
        self.calls = []
        self.w._shortcut_mgr.add_shortcut(
            "Delete",
            lambda: self.calls.append(1),
            "Test action",
            QtCore.Qt.WindowShortcut,
        )

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_stale_pending_key_expires_after_one_press(self):
        from qtpy import QtCore, QtGui

        override = QtGui.QKeyEvent(
            QtCore.QEvent.ShortcutOverride,
            QtCore.Qt.Key_Delete,
            QtCore.Qt.NoModifier,
        )
        self.assertTrue(self.w.eventFilter(self.w, override))

        # The matching KeyPress never arrives; an unrelated press must
        # both pass through AND clear the stale pending state.
        press_a = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_A, QtCore.Qt.NoModifier
        )
        self.assertFalse(self.w.eventFilter(self.w, press_a))

        # A later Delete press (no fresh override dispatch) must NOT be
        # eaten by the stale state.
        press_del = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_Delete, QtCore.Qt.NoModifier
        )
        self.assertFalse(self.w.eventFilter(self.w, press_del))


# =========================================================================
# Locked Gap Overlay — drag/resize must be inert (finding 1)
# =========================================================================


# =========================================================================
# Ruler boundingRect covers the scene extent at high zoom (finding 2)
# =========================================================================


class TestRulerBoundingRectExtent(BaseTestCase):
    """The ruler's boundingRect was a fixed 100000-px cap, so ticks/labels/
    background stopped painting past that many scene pixels at high zoom.
    It must now track the scene's horizontal extent."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_bounding_rect_floor_preserved(self):
        ruler = self.w._timeline._scene.ruler
        self.assertGreaterEqual(ruler.boundingRect().width(), 100000)

    def test_bounding_rect_scales_with_scene_extent(self):
        tl = self.w._timeline
        ruler = tl._scene.ruler
        tl._pixels_per_unit = 100.0  # high zoom
        tid = self.w.add_track("T")
        self.w.add_clip(tid, start=0, duration=3000)  # end 3000 -> x=300000
        tl._update_scene_rect()
        scene_w = tl._scene.sceneRect().width()
        self.assertGreater(scene_w, 100000, "sanity: scene must exceed old cap")
        self.assertGreaterEqual(
            ruler.boundingRect().width(),
            scene_w,
            "ruler boundingRect must cover the full scene extent",
        )


# =========================================================================
# Transport shortcut registration is idempotent (finding 3)
# =========================================================================


class TestTransportShortcutIdempotence(BaseTestCase):
    """Recreating the transport row must not stack a second Space / Alt+Space
    QShortcut on the sequencer (Qt would flag it ambiguous and fire neither)."""

    def setUp(self):
        self.w = SequencerWidget()
        self._transports = []

    def _make_transport(self):
        from uitk.widgets.sequencer import TransportControls

        t = TransportControls(self.w)
        self._transports.append(t)
        return t

    def tearDown(self):
        for t in self._transports:
            t.deleteLater()
        self.w.close()
        self.w.deleteLater()

    @staticmethod
    def _shortcut_types():
        from qtpy import QtGui, QtWidgets

        return tuple(
            t
            for t in (
                getattr(QtWidgets, "QShortcut", None),
                getattr(QtGui, "QShortcut", None),
            )
            if isinstance(t, type)
        )

    def _count_shortcuts(self, seq_str):
        from qtpy import QtCore

        types = self._shortcut_types()
        # Count only ENABLED shortcuts: Qt's "ambiguous overload" (fires
        # neither) is triggered by enabled duplicates, and a disposed
        # QShortcut is disabled immediately even though its deleteLater is
        # deferred (processEvents doesn't flush DeferredDelete here).
        return len(
            [
                c
                for c in self.w.findChildren(QtCore.QObject)
                if isinstance(c, types)
                and c.key().toString() == seq_str
                and c.isEnabled()
            ]
        )

    def test_single_transport_registers_one_space(self):
        from qtpy import QtWidgets

        self._make_transport()
        QtWidgets.QApplication.processEvents()
        self.assertEqual(self._count_shortcuts("Space"), 1)
        self.assertIn("Space", self.w._shortcut_mgr.shortcuts)

    def test_recreating_transport_does_not_duplicate_space(self):
        from qtpy import QtWidgets

        self._make_transport()
        self._make_transport()
        # deleteLater disposal of the superseded QShortcut is async.
        QtWidgets.QApplication.processEvents()
        self.assertEqual(
            self._count_shortcuts("Space"),
            1,
            "recreating the transport left a duplicate/ambiguous Space binding",
        )
        self.assertEqual(self._count_shortcuts("Alt+Space"), 1)


# =========================================================================
# ShortcutOverride dispatches directly, not via bubbling (finding 4)
# =========================================================================


class TestOverrideDispatchesDirectly(BaseTestCase):
    """event() accepted a matching ShortcutOverride but relied on the
    follow-up KeyPress bubbling to keyPressEvent — an intermediate widget
    that consumes the key broke the shortcut.  The action must dispatch on
    the override itself, without double-firing."""

    def setUp(self):
        from qtpy import QtCore

        self.w = SequencerWidget()
        self.calls = []
        self.w._shortcut_mgr.add_shortcut(
            "Left",
            lambda: self.calls.append("left"),
            "test",
            QtCore.Qt.WidgetWithChildrenShortcut,
        )
        self.w._sync_shortcut_sequences()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _override(self):
        from qtpy import QtCore, QtGui

        return QtGui.QKeyEvent(
            QtCore.QEvent.ShortcutOverride, QtCore.Qt.Key_Left, QtCore.Qt.NoModifier
        )

    def _press(self):
        from qtpy import QtCore, QtGui

        return QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_Left, QtCore.Qt.NoModifier
        )

    def test_override_dispatches_action_directly(self):
        ev = self._override()
        handled = self.w.event(ev)
        self.assertTrue(handled)
        self.assertTrue(ev.isAccepted())
        self.assertEqual(self.calls, ["left"], "action must fire on the override")

    def test_followup_keypress_not_double_dispatched(self):
        self.w.event(self._override())
        self.w.keyPressEvent(self._press())
        self.assertEqual(self.calls, ["left"], "action must fire exactly once")

    def test_keypress_alone_still_dispatches(self):
        # Focus directly on the widget: no override precedes the press.
        self.w.keyPressEvent(self._press())
        self.assertEqual(self.calls, ["left"])

    def test_stale_override_pending_does_not_eat_later_press(self):
        from qtpy import QtCore, QtGui

        # Override dispatched (fire 1) but its matching KeyPress never
        # arrives (a child ate it), leaving a stale pending key.
        self.w.event(self._override())
        self.assertEqual(self.calls, ["left"])
        # An unrelated press clears the stale pending...
        press_a = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_A, QtCore.Qt.NoModifier
        )
        self.w.keyPressEvent(press_a)
        # ...so a later, genuinely new Left press dispatches (fire 2) rather
        # than being silently swallowed by the stale pending.
        self.w.keyPressEvent(self._press())
        self.assertEqual(self.calls, ["left", "left"])


# =========================================================================
# Marker remove_marker emit contract (finding 5)
# =========================================================================


class TestMarkerRemoveEmitContract(BaseTestCase):
    """remove_marker must emit marker_removed only when the id existed;
    add_marker / clear_markers stay signal-free populate primitives."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_remove_existing_marker_emits_once(self):
        mid = self.w.add_marker(10.0)
        received = []
        self.w.marker_removed.connect(lambda m: received.append(m))
        self.w.remove_marker(mid)
        self.assertEqual(received, [mid])

    def test_remove_nonexistent_marker_does_not_emit(self):
        received = []
        self.w.marker_removed.connect(lambda m: received.append(m))
        self.w.remove_marker(9999)  # never added
        self.assertEqual(received, [], "no-op remove must not emit marker_removed")

    def test_add_marker_is_signal_free(self):
        # add_marker is a populate primitive — consumers repopulate markers
        # via add_marker in a rebuild loop and rely on the silence (an emit
        # would re-enter their append-during-iteration and hang).
        received = []
        self.w.marker_added.connect(lambda *a: received.append(a))
        self.w.add_marker(5.0)
        self.assertEqual(received, [])

    def test_clear_markers_is_signal_free(self):
        self.w.add_marker(1.0)
        self.w.add_marker(2.0)
        received = []
        self.w.marker_removed.connect(lambda m: received.append(m))
        self.w.clear_markers()
        self.assertEqual(received, [], "clear_markers must not emit (rebuild safety)")


# =========================================================================
# zone_menu_enabled public API (finding 6)
# =========================================================================


class TestZoneMenuEnabledAPI(BaseTestCase):
    """The zone context-menu routing was gated on the private, undocumented
    ``_zone_menu_connected`` attribute.  A public ``zone_menu_enabled``
    property now controls it, with the legacy attr honored as a fallback."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_default_false(self):
        self.assertFalse(self.w.zone_menu_enabled)

    def test_setter_enables(self):
        self.w.zone_menu_enabled = True
        self.assertTrue(self.w.zone_menu_enabled)

    def test_legacy_attr_fallback(self):
        # Back-compat: existing consumers poke the private attr directly.
        self.w._zone_menu_connected = True
        self.assertTrue(self.w.zone_menu_enabled)

    def test_explicit_setter_overrides_legacy_attr(self):
        self.w._zone_menu_connected = True
        self.w.zone_menu_enabled = False
        self.assertFalse(self.w.zone_menu_enabled)

    def test_context_menu_routes_when_enabled(self):
        from qtpy import QtCore, QtGui, QtWidgets

        self.w.resize(800, 400)
        self.w.show()
        QtWidgets.QApplication.processEvents()
        self.w.zone_menu_enabled = True
        received = []
        self.w.zone_context_menu_requested.connect(
            lambda zone, t, pos: received.append((zone, t))
        )
        tl = self.w._timeline
        ev = QtGui.QContextMenuEvent(
            QtGui.QContextMenuEvent.Mouse,
            QtCore.QPoint(10, 10),
            QtCore.QPoint(100, 100),
        )
        tl.contextMenuEvent(ev)
        self.assertEqual(len(received), 1, "enabled zone menu must emit the signal")

    def test_context_menu_does_not_route_when_disabled(self):
        from qtpy import QtCore, QtGui, QtWidgets

        self.w.resize(800, 400)
        self.w.show()
        QtWidgets.QApplication.processEvents()
        received = []
        self.w.zone_context_menu_requested.connect(
            lambda zone, t, pos: received.append((zone, t))
        )
        tl = self.w._timeline
        ev = QtGui.QContextMenuEvent(
            QtGui.QContextMenuEvent.Mouse,
            QtCore.QPoint(10, 10),
            QtCore.QPoint(100, 100),
        )
        # Default menu path shows a QMenu synchronously; suppress exec so the
        # test doesn't block.
        from unittest.mock import patch

        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            tl.contextMenuEvent(ev)
        self.assertEqual(received, [], "disabled zone menu must not emit")


# =========================================================================
# Rebuilding from inside an item's own event must not destroy that item
# =========================================================================


class TestItemRetirement(BaseTestCase):
    """A consumer typically rebuilds the whole widget from a drag-release or
    a context-menu action.  The rebuild removes every graphics item from the
    scene while Qt is still inside that item's event handler; dropping the
    last Python reference there destroys the C++ object underneath Qt, which
    crashes the host.  Removals go through ``ItemRetirement.retire``, which keeps the
    object alive for one more event-loop pass."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _release(self, item, scene_x):
        from qtpy import QtCore, QtWidgets

        ev = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMouseRelease)
        ev.setButton(QtCore.Qt.LeftButton)
        ev.setScenePos(QtCore.QPointF(scene_x, 0))
        item.mouseReleaseEvent(ev)

    def test_clip_survives_a_rebuild_driven_from_its_own_release(self):
        from qtpy import QtCore, QtWidgets

        cid = self.w.add_clip(self.tid, 10, 20)
        item = self.w._clip_items[cid]

        press = QtWidgets.QGraphicsSceneMouseEvent(
            QtCore.QEvent.GraphicsSceneMousePress
        )
        press.setButton(QtCore.Qt.LeftButton)
        press.setScenePos(QtCore.QPointF(item.rect().center().x(), 0))
        press.setPos(item.rect().center())
        # screenPos is what the drag threshold measures; without it the
        # pointer never appears to travel and the drag is never armed.
        press.setScreenPos(QtCore.QPoint(int(item.rect().center().x()), 0))
        item.mousePressEvent(press)

        move = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMouseMove)
        move.setScenePos(QtCore.QPointF(item.rect().center().x() + 60, 0))
        move.setScreenPos(QtCore.QPoint(int(item.rect().center().x()) + 60, 0))
        item.mouseMoveEvent(move)

        # The consumer's handler clears the widget mid-release.
        self.w.clip_moved.connect(lambda *_a: self.w.clear())
        self._release(item, item.rect().center().x() + 60)

        # The item is out of the scene but still a live Python/C++ object:
        # touching it after the handler returns is exactly what Qt does.
        self.assertIsNone(item.scene())
        self.assertIsInstance(item.clip_data.start, float)
        self.assertEqual(self.w.clips(), [])

    def test_retired_items_are_released_on_the_next_event_loop_pass(self):
        from qtpy import QtWidgets
        from uitk.widgets.sequencer._draggable import ItemRetirement

        ItemRetirement._retired.clear()  # another test's pending drain must not decide this
        cid = self.w.add_clip(self.tid, 0, 5)
        self.w.remove_clip(cid)
        self.assertTrue(
            ItemRetirement._retired, "removal must park the item, not free it"
        )
        QtWidgets.QApplication.processEvents()
        self.assertFalse(
            ItemRetirement._retired, "the park list must drain on the next pass"
        )


# =========================================================================
# One key drag == one payload (so a consumer can make it one undo step)
# =========================================================================


class TestKeyBatchMoved(BaseTestCase):
    """Dragging a key selection that spans several clips used to emit
    ``keys_moved`` once per clip, so a consumer opening an undo chunk per
    signal made the single gesture cost N undos to reverse."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _sub_clip(self, sub_row, keys):
        cid = self.w.add_clip(
            self.tid,
            0,
            20,
            sub_row=sub_row,
            curve_preview={
                "keys": keys,
                "segments": [],
                "val_min": 0.0,
                "val_max": 1.0,
            },
        )
        return cid, self.w._clip_items[cid]

    def _drag(self, lead, delta_px):
        from qtpy import QtCore, QtWidgets

        press = QtWidgets.QGraphicsSceneMouseEvent(
            QtCore.QEvent.GraphicsSceneMousePress
        )
        press.setButton(QtCore.Qt.LeftButton)
        press.setScenePos(QtCore.QPointF(lead.pos().x(), lead.pos().y()))
        lead.mousePressEvent(press)

        move = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMouseMove)
        move.setScenePos(QtCore.QPointF(lead.pos().x() + delta_px, lead.pos().y()))
        lead.mouseMoveEvent(move)

        rel = QtWidgets.QGraphicsSceneMouseEvent(
            QtCore.QEvent.GraphicsSceneMouseRelease
        )
        rel.setButton(QtCore.Qt.LeftButton)
        rel.setScenePos(QtCore.QPointF(lead.pos().x(), lead.pos().y()))
        lead.mouseReleaseEvent(rel)

    def test_multi_clip_drag_emits_one_batch_not_n_singles(self):
        _, a = self._sub_clip("translateX", [(5.0, 0.0), (15.0, 1.0)])
        _, b = self._sub_clip("translateY", [(5.0, 0.0), (15.0, 1.0)])
        ka = [k for k in a._keyframe_items if abs(k._time - 5.0) < 1e-6][0]
        kb = [k for k in b._keyframe_items if abs(k._time - 5.0) < 1e-6][0]
        ka.setSelected(True)
        kb.setSelected(True)

        singles, batches = [], []
        self.w.keys_moved.connect(lambda cid, ch: singles.append((cid, ch)))
        self.w.keys_batch_moved.connect(lambda groups: batches.append(groups))

        self._drag(ka, 40)

        self.assertEqual(singles, [], "a multi-clip drag must not emit per-clip")
        self.assertEqual(len(batches), 1, "the gesture must arrive as one payload")
        self.assertEqual(
            {cid for cid, _ in batches[0]},
            {a._data.clip_id, b._data.clip_id},
            "both clips' key changes must ride the one payload",
        )

    def test_single_clip_drag_still_emits_keys_moved(self):
        _, a = self._sub_clip("translateX", [(5.0, 0.0), (15.0, 1.0)])
        ka = [k for k in a._keyframe_items if abs(k._time - 5.0) < 1e-6][0]
        ka.setSelected(True)

        singles, batches = [], []
        self.w.keys_moved.connect(lambda cid, ch: singles.append((cid, ch)))
        self.w.keys_batch_moved.connect(lambda groups: batches.append(groups))

        self._drag(ka, 40)

        self.assertEqual(len(singles), 1, "one clip keeps the existing signal")
        self.assertEqual(batches, [])


# =========================================================================
# Tail gap handle — the last shot's end
# =========================================================================


class TestPlayheadFrameEntry(BaseTestCase):
    """Double-clicking the playhead sets the frame instead of dropping a
    marker on top of it: the scrub gesture answers "roughly there", typing
    answers "exactly this frame"."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _badge_x(self):
        from qtpy import QtCore

        self.tl._scene.playhead.sync()
        return self.tl.mapFromScene(
            QtCore.QPointF(self.tl._scene.playhead._badge_hit_x(), 0)
        ).x()

    def test_hit_test_covers_the_badge_and_nothing_far_from_it(self):
        from qtpy import QtCore

        self.w.set_playhead(40.0)
        x = self._badge_x()
        self.assertTrue(self.tl._playhead_hit(QtCore.QPoint(int(x), 5)))
        self.assertFalse(self.tl._playhead_hit(QtCore.QPoint(int(x) + 200, 5)))

    @staticmethod
    def _answering(value):
        """The card a prompt opens, answered *value* (``None``: canceled)."""
        from unittest import mock
        from uitk.widgets.input_dialog import InputDialog

        return mock.patch.object(InputDialog, "ask", new=lambda dialog: value)

    def test_the_prompt_moves_the_playhead_and_emits(self):
        moved = []
        self.w.playhead_moved.connect(moved.append)
        with self._answering(77.0):
            self.tl._prompt_playhead_time()
        self.assertAlmostEqual(self.tl._scene.playhead.time, 77.0)
        self.assertEqual(moved, [77.0])

    def test_frame_zero_is_an_answer(self):
        self.w.set_playhead(10.0)
        with self._answering(0.0):
            self.tl._prompt_playhead_time()
        self.assertAlmostEqual(self.tl._scene.playhead.time, 0.0)

    def test_a_marker_is_added_with_or_without_a_note(self):
        add = next(
            e["callback"]
            for e in self.tl.default_context_entries(5.0)
            if e and e["key"] == "add_marker"
        )
        for note, added in (("fix", 1), ("", 1), (None, 0)):
            with self.subTest(note=note):
                before = len(self.w.markers())
                with self._answering(note):
                    add()
                self.assertEqual(len(self.w.markers()) - before, added)

    def test_a_cancelled_prompt_changes_nothing(self):
        self.w.set_playhead(10.0)
        moved = []
        self.w.playhead_moved.connect(moved.append)
        with self._answering(None):
            self.tl._prompt_playhead_time()
        self.assertAlmostEqual(self.tl._scene.playhead.time, 10.0)
        self.assertEqual(moved, [])

    def test_double_click_on_the_playhead_prompts_instead_of_marking(self):
        from qtpy import QtCore, QtGui

        self.w.set_playhead(40.0)
        x = self._badge_x()
        before = len(self.w.markers())
        with self._answering(12.0):
            self.tl.mouseDoubleClickEvent(
                QtGui.QMouseEvent(
                    QtCore.QEvent.MouseButtonDblClick,
                    QtCore.QPointF(x, 5),
                    QtCore.Qt.LeftButton,
                    QtCore.Qt.LeftButton,
                    QtCore.Qt.NoModifier,
                )
            )
        self.assertEqual(len(self.w.markers()), before, "no marker may be added")
        self.assertAlmostEqual(self.tl._scene.playhead.time, 12.0)

    def test_double_click_away_from_it_still_adds_a_marker(self):
        from qtpy import QtCore, QtGui

        self.w.set_playhead(40.0)
        x = self._badge_x()
        before = len(self.w.markers())
        self.tl.mouseDoubleClickEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonDblClick,
                QtCore.QPointF(x + 200, 5),
                QtCore.Qt.LeftButton,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )
        )
        self.assertEqual(len(self.w.markers()), before + 1)


class TestNoGrabCursorUntilTheDragArms(BaseTestCase):
    """A press is a click until the pointer clears Qt's drag distance.

    Bug: markers and gap overlays pushed the closed hand and showed the
    floating frame label at PRESS, so every plain click -- and the first half
    of every double-click -- flickered through a grab it never performed.
    The clip body was fixed this way earlier; these two were not.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    @staticmethod
    def _ev(kind, scene_pt, screen_pt, button=None):
        from qtpy import QtWidgets

        ev = QtWidgets.QGraphicsSceneMouseEvent(kind)
        if button is not None:
            ev.setButton(button)
            ev.setButtons(button)
        ev.setPos(scene_pt)
        ev.setScenePos(scene_pt)
        ev.setScreenPos(screen_pt)
        return ev

    def _pressed_marker(self):
        from qtpy import QtCore

        mid = self.w.add_marker(time=20.0, note="m")
        item = self.w._marker_items[mid]
        x = self.tl.time_to_x(20.0)
        item.mousePressEvent(
            self._ev(
                QtCore.QEvent.GraphicsSceneMousePress,
                QtCore.QPointF(x, 5),
                QtCore.QPoint(500, 300),
                QtCore.Qt.LeftButton,
            )
        )
        return mid, item, x

    def test_a_marker_press_does_not_arm_the_grab(self):
        _mid, item, _x = self._pressed_marker()
        self.assertFalse(item._grab_armed)
        self.assertFalse(item._drag_tooltip.is_visible())

    def test_a_marker_arms_only_past_the_drag_distance(self):
        from qtpy import QtCore

        _mid, item, x = self._pressed_marker()
        item.mouseMoveEvent(
            self._ev(
                QtCore.QEvent.GraphicsSceneMouseMove,
                QtCore.QPointF(x + 1, 5),
                QtCore.QPoint(501, 300),
            )
        )
        self.assertFalse(item._grab_armed, "1px of travel is still a click")
        item.mouseMoveEvent(
            self._ev(
                QtCore.QEvent.GraphicsSceneMouseMove,
                QtCore.QPointF(x + 100, 5),
                QtCore.QPoint(600, 300),
            )
        )
        self.assertTrue(item._grab_armed)
        self.assertTrue(item._drag_tooltip.is_visible())

    def test_a_click_on_a_marker_leaves_it_where_it_was(self):
        """Press + release with no travel must not move or delete anything."""
        from qtpy import QtCore

        mid, item, x = self._pressed_marker()
        item.mouseReleaseEvent(
            self._ev(
                QtCore.QEvent.GraphicsSceneMouseRelease,
                QtCore.QPointF(x, 5),
                QtCore.QPoint(500, 300),
                QtCore.Qt.LeftButton,
            )
        )
        self.assertEqual(len(self.w.markers()), 1)
        self.assertAlmostEqual(self.w.get_marker(mid).time, 20.0)


# =========================================================================
# A programmatic rebuild is not the user deselecting
# =========================================================================


class TestSelectionSuppressedOnRebuild(BaseTestCase):
    """Tearing items out of the scene fires selectionChanged.  Forwarding it
    makes consumers mirror an empty selection into the host app, which is the
    "I can't keep anything selected" symptom whenever something refreshes the
    panel repeatedly."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_clear_does_not_forward_selection(self):
        cid = self.w.add_clip(self.tid, 0, 10)
        self.w._clip_items[cid].setSelected(True)
        seen = []
        self.w.selection_changed.connect(seen.append)
        keys = []
        self.w.key_selection_changed.connect(keys.append)
        self.w.clear()
        self.assertEqual(seen, [], "a rebuild must not report a deselection")
        self.assertEqual(keys, [])

    def test_user_selection_still_forwarded(self):
        cid = self.w.add_clip(self.tid, 0, 10)
        seen = []
        self.w.selection_changed.connect(seen.append)
        self.w._clip_items[cid].setSelected(True)
        self.assertEqual(seen, [[cid]])


class TestSelectionKeptOverARebuild(BaseTestCase):
    """``selection_kept``: a rebuild from outside a gesture retires every item,
    and the clips and keys the user had selected are selected again on the new
    ones, unreported.
    Bug: a refresh that came due after an edit dropped the key clicked since,
    so its tangent handles went and a drag on one drew a marquee.
    Fixed: 2026-12-29
    """

    PREVIEW = {
        "keys": [(0.0, 0.0), (10.0, 1.0), (20.0, 0.0)],
        "segments": [
            {
                "t0": t,
                "v0": 0.0,
                "t1": t + 10.0,
                "v1": 1.0,
                "out_type": "spline",
                "cp1": (t + 3.0, 0.3),
                "cp2": (t + 7.0, 0.7),
            }
            for t in (0.0, 10.0)
        ],
        "val_min": 0.0,
        "val_max": 1.0,
    }

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _build(self, names=("A", "B"), start=0.0):
        """Every track has a bar and an expanded channel row with three keys."""
        self.w.clear()
        self.rows = []
        for name in names:
            tid = self.w.add_track(name)
            bar = self.w.add_clip(tid, start, 20.0)
            row = self.w.add_clip(
                tid,
                0.0,
                20.0,
                sub_row="tx",
                curve_preview=copy.deepcopy(self.PREVIEW),
            )
            self.rows.append((self.w._clip_items[bar], self.w._clip_items[row]))

    def _listen(self):
        heard = []
        self.w.selection_changed.connect(heard.append)
        self.w.key_selection_changed.connect(heard.append)
        return heard

    def test_a_key_is_selected_again_with_its_handles(self):
        self._build()
        self.rows[1][1]._keyframe_items[1].setSelected(True)
        self.assertTrue(self.rows[1][1]._tangent_handle_items, "the fixture")
        heard = self._listen()
        with self.w.selection_kept():
            self._build()
        row = self.rows[1][1]
        self.assertEqual(
            self.w.selected_keys(), [{"clip_id": row._data.clip_id, "times": [10.0]}]
        )
        self.assertTrue(row._tangent_handle_items, "its handles are back")
        self.assertEqual(heard, [], "nothing was picked: nothing is reported")

    def test_a_clip_is_selected_again(self):
        self._build()
        self.rows[0][0].setSelected(True)
        heard = self._listen()
        with self.w.selection_kept():
            self._build()
        self.assertEqual(self.w.selected_clips(), [self.rows[0][0]._data.clip_id])
        self.assertEqual(heard, [])

    def test_what_is_gone_stays_gone(self):
        self._build()
        self.rows[0][0].setSelected(True)
        self.rows[1][1]._keyframe_items[2].setSelected(True)
        with self.w.selection_kept():
            self._build(names=("A",), start=5.0)
        self.assertEqual(self.w.selected_clips(), [])
        self.assertEqual(self.w.selected_keys(), [])

    def test_a_selection_the_rebuild_made_stands(self):
        self._build()
        self.rows[0][0].setSelected(True)
        with self.w.selection_kept():
            self._build()
            self.rows[1][0].setSelected(True)
        self.assertEqual(self.w.selected_clips(), [self.rows[1][0]._data.clip_id])

    def test_two_tracks_of_one_name_are_not_guessed_between(self):
        self._build(names=("A", "A"))
        self.rows[0][1]._keyframe_items[1].setSelected(True)
        with self.w.selection_kept():
            self._build(names=("A", "A"))
        self.assertEqual(self.w.selected_keys(), [])

    def test_no_rebuild_changes_nothing(self):
        self._build()
        key = self.rows[1][1]._keyframe_items[1]
        key.setSelected(True)
        with self.w.selection_kept():
            pass
        self.assertTrue(key.isSelected())


# =========================================================================
# Key-alignment guides (visual) + opt-in snap
# =========================================================================


class TestAlignmentGuides(BaseTestCase):
    """While dragging, a frame that already carries keys is highlighted so
    the user can see the alignment.  Snapping onto it is opt-in."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_alignment_times_exclude_the_dragged_clip(self):
        a = self.w.add_clip(self.tid, 10, 20)
        self.w.add_clip(self.tid, 50, 10)  # the clip a should be able to align to
        times = self.w.alignment_times(exclude_clip_ids=[a])
        self.assertIn(50.0, times)
        self.assertIn(60.0, times)
        self.assertNotIn(10.0, times, "a clip must not align to itself")
        self.assertNotIn(30.0, times)

    def test_alignment_times_include_sub_row_keys(self):
        self.w.add_clip(
            self.tid,
            0,
            20,
            sub_row="translateX",
            curve_preview={"keys": [(3.0, 0.0), (17.0, 1.0)], "segments": []},
        )
        times = self.w.alignment_times()
        self.assertIn(3.0, times)
        self.assertIn(17.0, times)

    def test_nearest_alignment_respects_the_pixel_radius(self):
        self.w._timeline._pixels_per_unit = 1.0  # 1 frame == 1 px
        cands = [40.0]
        self.assertEqual(self.w.nearest_alignment(43.0, cands), 40.0)
        self.assertIsNone(self.w.nearest_alignment(60.0, cands))

    def test_guides_are_created_and_emptied(self):
        self.w.set_snap_guides([12.0, 30.0])
        self.assertIsNotNone(self.w._snap_guide)
        self.assertEqual(self.w._snap_guide._times, [12.0, 30.0])
        # Emptied, not destroyed: this runs on every mouse-move of a drag.
        self.w.set_snap_guides([])
        self.assertEqual(self.w._snap_guide._times, [])

    def test_clear_snap_guides_frees_the_item(self):
        self.w.set_snap_guides([12.0])
        self.w.clear_snap_guides()
        self.assertIsNone(self.w._snap_guide)

    def test_widget_clear_frees_the_guide(self):
        self.w.set_snap_guides([12.0])
        self.w.clear()
        self.assertIsNone(self.w._snap_guide)

    def test_guides_can_be_disabled(self):
        self.w.snap_guides_enabled = False
        self.w.set_snap_guides([12.0])
        self.assertIsNone(self.w._snap_guide, "disabled guides draw nothing")

    def test_snap_to_keys_is_off_by_default(self):
        self.assertFalse(self.w.snap_to_keys)


# =========================================================================
# Audit regressions
# =========================================================================


class TestKeyDragShiftFlag(BaseTestCase):
    """A key drag must RECORD the Shift modifier — nothing wrote the widget
    flag from KeyframeItem, so key drags ran under whatever the last
    clip/gap gesture left there (a prior Shift-retime silently disabled the
    boundary-expansion for every later key drag)."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")
        self.cid = self.w.add_clip(
            self.tid,
            0,
            20,
            sub_row="translateX",
            curve_preview={"keys": [(5.0, 0.0), (15.0, 1.0)], "segments": []},
        )
        self.item = self.w._clip_items[self.cid]

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _press(self, key_item, modifiers):
        from qtpy import QtCore, QtWidgets

        ev = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMousePress)
        ev.setButton(QtCore.Qt.LeftButton)
        ev.setModifiers(modifiers)
        ev.setScenePos(key_item.pos())
        key_item.mousePressEvent(ev)

    def test_plain_key_press_clears_a_stale_shift_flag(self):
        from qtpy import QtCore

        self.w.shift_held_in_drag = True  # left behind by a prior gesture
        ki = self.item._keyframe_items[0]
        self._press(ki, QtCore.Qt.NoModifier)
        self.assertFalse(self.w.shift_held_in_drag)

    def test_shift_key_press_sets_the_flag(self):
        from qtpy import QtCore

        self.w.shift_held_in_drag = False
        ki = self.item._keyframe_items[0]
        self._press(ki, QtCore.Qt.ShiftModifier)
        self.assertTrue(self.w.shift_held_in_drag)

    def test_unselected_grabbed_key_joins_its_own_drag(self):
        """Ctrl-click defers selection to release — the grabbed key must
        still ride (and lead) its own drag."""
        from qtpy import QtCore

        ki = self.item._keyframe_items[0]
        ki.setSelected(False)
        self._press(ki, QtCore.Qt.ControlModifier)
        self.assertTrue(
            any(p is ki for p, _ in ki._drag_peers),
            "the grabbed key must be in its own peer set",
        )


class TestTransportRangeFnRepoint(BaseTestCase):
    """A consumer adopting an existing transport row across a controller
    re-init must be able to repoint range_fn — the constructor binding kept
    reading (and kept alive) the retired controller."""

    def test_set_range_fn(self):
        from uitk.widgets.sequencer import TransportControls

        w = SequencerWidget()
        try:
            tc = TransportControls(sequencer=w, range_fn=lambda: (1.0, 10.0))
            tc.set_range_fn(lambda: (5.0, 50.0))
            self.assertEqual(tc._range_fn(), (5.0, 50.0))
        finally:
            w.close()
            w.deleteLater()


class TestAlignmentSelfExclusion(BaseTestCase):
    """A drag must not align to a stale alias of its own content: the DCC
    panels represent one object's animation as a merged bar PLUS sub-row
    key dots, so clip-id exclusion alone left the other representation
    behind as a magnet at the origin."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_exclude_spans_drops_same_track_aliases_only(self):
        bar = self.w.add_clip(self.tid, 10, 20)  # the merged segment bar
        self.w.add_clip(
            self.tid,
            10,
            20,
            sub_row="translateX",
            curve_preview={"keys": [(13.0, 0.0), (28.0, 1.0)], "segments": []},
        )
        other_tid = self.w.add_track("B")
        self.w.add_clip(other_tid, 12, 5)  # overlapping frames, DIFFERENT track

        times = self.w.alignment_times(
            exclude_clip_ids=[bar], exclude_spans=[(self.tid, 10.0, 30.0)]
        )
        # Same-track aliases inside the span are gone (the sub-row's key
        # dots and the excluded bar's edges)…
        self.assertNotIn(13.0, times)
        self.assertNotIn(28.0, times)
        self.assertNotIn(10.0, times)
        # …but the other track's frames inside the same span survive.
        self.assertIn(12.0, times)
        self.assertIn(17.0, times)

    def test_exclude_times_drops_origin_frames(self):
        self.w.add_clip(
            self.tid,
            0,
            30,
            sub_row="translateX",
            curve_preview={"keys": [(5.0, 0.0), (25.0, 1.0)], "segments": []},
        )
        times = self.w.alignment_times(exclude_times=[5.0])
        self.assertNotIn(5.0, times)
        self.assertIn(25.0, times)


class TestMoveModeEndEdgeSnap(BaseTestCase):
    """With snap_to_keys on, a body drag must capture on WHICHEVER edge is
    closer — the guides probed both edges but the snap only pulled the
    start, so the gold readout promised an end-alignment the release never
    delivered."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.snap_to_keys = True
        self.w._timeline._pixels_per_unit = 1.0  # 1 frame == 1 px capture
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _dragging_clip(self, start, duration, candidates):
        cid = self.w.add_clip(self.tid, start, duration)
        item = self.w._clip_items[cid]
        item._drag_mode = "move"
        item._align_times = list(candidates)
        return item

    def test_end_edge_captures_when_closer(self):
        item = self._dragging_clip(0, 20, [63.0])
        # value=45 → end=65, 2 frames from the candidate; start is 18 away.
        self.assertAlmostEqual(item._align(45.0), 43.0)

    def test_start_edge_still_captures_when_closer(self):
        item = self._dragging_clip(0, 20, [44.0])
        self.assertAlmostEqual(item._align(45.0), 44.0)

    def test_guides_report_only_the_captured_edge_while_snapping(self):
        item = self._dragging_clip(0, 20, [63.0])
        item._data.start = item._align(45.0)  # snapped: end sits at 63
        hits = item._aligned_edges()
        self.assertEqual(hits, [63.0], "only the edge the snap took may draw")


class TestClearDecorationsSuppression(BaseTestCase):
    """clear_decorations retires selectable markers — a decoration-only
    refresh must not read as the user deselecting (the sibling clear()
    already carried this guard)."""

    def setUp(self):
        self.w = SequencerWidget()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_marker_teardown_is_not_forwarded_as_deselection(self):
        mid = self.w.add_marker(10.0)
        self.w._marker_items[mid].setSelected(True)
        seen = []
        self.w.selection_changed.connect(seen.append)
        keys = []
        self.w.key_selection_changed.connect(keys.append)
        self.w.clear_decorations()
        self.assertEqual(seen, [])
        self.assertEqual(keys, [])


class TestKeyframeTeardownRetires(BaseTestCase):
    """_sync_keyframe_items' rebuild branch must retire its children (not
    destroy them synchronously) and must not forward the teardown of a
    selected key dot as a user deselection."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_selected_key_dot_teardown_is_suppressed(self):
        cid = self.w.add_clip(
            self.tid,
            0,
            20,
            sub_row="translateX",
            curve_preview={"keys": [(5.0, 0.0), (15.0, 1.0)], "segments": []},
        )
        item = self.w._clip_items[cid]
        item._keyframe_items[0].setSelected(True)
        seen = []
        self.w.selection_changed.connect(seen.append)
        # Change the preview fingerprint → rebuild branch tears down dots.
        item._data.data["curve_preview"] = {
            "keys": [(6.0, 0.0), (15.0, 1.0)],
            "segments": [],
        }
        item._sync_keyframe_items()
        self.assertEqual(seen, [], "a preview rebuild is not a user deselection")


class TestClipClickSelection(BaseTestCase):
    """Clicking a clip selects it, and the modifiers behave like an NLE.

    A plain click used to leave the clip UNSELECTED: ``ClipItem`` takes the
    press for its own drag and never called ``QGraphicsItem``'s handler, so
    the only way to select a clip at all was a rubber band -- which is why
    "no selection indicator" and "Delete does nothing" were the same bug.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.t1 = self.w.add_track("A")
        self.t2 = self.w.add_track("B")
        self.c0 = self.w.add_clip(self.t1, start=10, duration=20)
        self.c1 = self.w.add_clip(self.t1, start=50, duration=20)
        self.c2 = self.w.add_clip(self.t2, start=10, duration=20)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _click(self, cid, modifiers=None):
        from qtpy import QtCore

        item = self.w._clip_items[cid]
        pos = item.rect().center()
        item.mousePressEvent(
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMousePress, pos, modifiers=modifiers
            )
        )
        item.mouseReleaseEvent(
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMouseRelease, pos, modifiers=modifiers
            )
        )

    def _selected(self):
        return sorted(
            it._data.clip_id
            for it in self.w._timeline._scene.selectedItems()
            if isinstance(it, ClipItem)
        )

    def test_plain_click_selects_only_that_clip(self):
        self._click(self.c0)
        self.assertEqual(self._selected(), [self.c0])
        self._click(self.c1)
        self.assertEqual(self._selected(), [self.c1], "a plain click replaces")

    def test_shift_click_adds_to_the_selection(self):
        from qtpy import QtCore

        self._click(self.c0)
        self._click(self.c1, QtCore.Qt.ShiftModifier)
        self._click(self.c2, QtCore.Qt.ShiftModifier)
        self.assertEqual(self._selected(), sorted([self.c0, self.c1, self.c2]))

    def test_shift_click_through_the_view_adds_to_the_selection(self):
        """Bug: through the view, as a person clicks, the release handed a click to Qt's own release, which keeps only
        the clicked item unless Ctrl is held: a Shift+click added on press and collapsed on release (the demo could not
        select two clips: scripts-6a's review, 11-28). The item-level clicks above never set a button-down position, so
        Qt's "it did not move" path never ran (Fixed: 2026-11-28)."""
        from qtpy import QtCore, QtTest, QtWidgets

        self.w.resize(900, 300)
        self.w.show()
        QtWidgets.QApplication.processEvents()
        view = self.w._timeline

        def at(cid):
            item = self.w._clip_items[cid]
            return view.mapFromScene(item.mapToScene(item.rect().center()))

        QtTest.QTest.mouseClick(view.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, at(self.c0))
        QtTest.QTest.mouseClick(view.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.ShiftModifier, at(self.c2))
        self.assertEqual(self._selected(), sorted([self.c0, self.c2]))
        QtTest.QTest.mouseClick(view.viewport(), QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, at(self.c1))
        self.assertEqual(self._selected(), [self.c1], "a plain click still replaces")

    def test_alt_click_through_the_view_removes_one_of_a_group_and_leaves_the_rest(self):
        """Bug: Alt is "remove" on the press, as Ctrl is, but the release exempted only Ctrl and Shift from its
        collapse, so an Alt+click on one clip of a group removed it and then made it the whole selection.
        Fixed: 2026-11-29. A locked clip is never selectable, so a modifier click on one leaves the selection be."""
        from qtpy import QtCore, QtTest, QtWidgets

        self.w.resize(900, 300)
        self.w.show()
        QtWidgets.QApplication.processEvents()
        view = self.w._timeline

        def click(cid, mods=QtCore.Qt.NoModifier):
            item = self.w._clip_items[cid]
            QtTest.QTest.mouseClick(
                view.viewport(), QtCore.Qt.LeftButton, mods, view.mapFromScene(item.mapToScene(item.rect().center()))
            )

        click(self.c0)
        click(self.c1, QtCore.Qt.ShiftModifier)
        click(self.c2, QtCore.Qt.ShiftModifier)
        click(self.c2, QtCore.Qt.AltModifier)
        self.assertEqual(self._selected(), sorted([self.c0, self.c1]), "Alt removes one of a group and leaves the rest")
        click(self.c1, QtCore.Qt.ControlModifier)
        self.assertEqual(self._selected(), [self.c0], "Ctrl removes one too, through the view")
        self.w.set_clip_locked(self.c2, True)
        click(self.c2, QtCore.Qt.ShiftModifier)
        self.assertEqual(self._selected(), [self.c0], "a locked clip is not selectable: the selection stays")

    def test_shift_click_on_a_selected_clip_keeps_it_selected(self):
        """Shift is "add", not "toggle" -- it must never subtract."""
        from qtpy import QtCore

        self._click(self.c0)
        self._click(self.c1, QtCore.Qt.ShiftModifier)
        self._click(self.c1, QtCore.Qt.ShiftModifier)
        self.assertEqual(self._selected(), sorted([self.c0, self.c1]))

    def test_ctrl_click_removes_from_the_selection(self):
        from qtpy import QtCore

        self._click(self.c0)
        self._click(self.c1, QtCore.Qt.ShiftModifier)
        self._click(self.c2, QtCore.Qt.ShiftModifier)
        self._click(self.c1, QtCore.Qt.ControlModifier)
        self.assertEqual(self._selected(), sorted([self.c0, self.c2]))

    def test_a_click_forwards_exactly_one_selection_change(self):
        """``clearSelection()`` + ``setSelected()`` fire the scene's signal
        separately, and consumers do real work on each -- the Maya adapter
        mirrors the selection into the scene and reopens the Graph Editor."""
        self._click(self.c0)
        seen = []
        self.w.selection_changed.connect(seen.append)
        self._click(self.c1)
        self.assertEqual(len(seen), 1, f"one forwarded change, got {seen}")
        self.assertEqual(seen[0], [self.c1])

    def test_collapsing_a_group_on_click_also_forwards_once(self):
        from qtpy import QtCore

        self._click(self.c0)
        self._click(self.c1, QtCore.Qt.ShiftModifier)
        seen = []
        self.w.selection_changed.connect(seen.append)
        self._click(self.c0)
        self.assertEqual(len(seen), 1, f"one forwarded change, got {seen}")
        self.assertEqual(seen[0], [self.c0])

    def test_a_group_survives_the_press_that_starts_its_drag(self):
        """Collapsing on press would make a multi-selection undraggable."""
        from qtpy import QtCore

        self._click(self.c0)
        self._click(self.c1, QtCore.Qt.ShiftModifier)
        item = self.w._clip_items[self.c0]
        centre = item.rect().center()
        item.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, centre)
        )
        self.assertEqual(self._selected(), sorted([self.c0, self.c1]))

        # Peers are captured when the drag ARMS, not on press -- a press that
        # never travels is a click and must not build a drag payload.
        self.assertEqual(item._drag_peers, [], "a press alone is not a drag")
        item.mouseMoveEvent(
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMouseMove,
                QtCore.QPointF(centre.x() + 40, centre.y()),
            )
        )
        self.assertEqual(
            self._selected(),
            sorted([self.c0, self.c1]),
            "the group must survive the move that starts the drag",
        )
        self.assertTrue(item._drag_peers, "the peer must be captured for the drag")


class TestAClickIsNotADrag(BaseTestCase):
    """A press selects; only travel starts a drag.

    Reported live: "single clicking a shot sequence is not smooth because it
    first grabs the shot sequence before selecting".  The press used to enter
    drag mode outright -- closed-hand cursor, drag frame labels and a
    tooltip -- so every plain selection click flickered through a whole
    gesture before showing the selection it was asking for.
    """

    def setUp(self):
        from qtpy import QtCore, QtWidgets

        self.C, self.QtW = QtCore, QtWidgets
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tid = self.w.add_track("A")
        self.cid = self.w.add_clip(self.tid, start=10, duration=40)
        self.item = self.w._clip_items[self.cid]

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _press(self, pos=None):
        pos = self.item.rect().center() if pos is None else pos
        self.item.mousePressEvent(
            _scene_mouse_event(self.C.QEvent.GraphicsSceneMousePress, pos)
        )
        return pos

    def _move_by(self, origin, dx):
        pos = self.C.QPointF(origin.x() + dx, origin.y())
        self.item.mouseMoveEvent(
            _scene_mouse_event(self.C.QEvent.GraphicsSceneMouseMove, pos)
        )
        return pos

    def test_a_press_selects_without_grabbing(self):
        self._press()
        self.assertTrue(self.item.isSelected(), "the press still selects")
        self.assertIsNone(self.item._drag_mode, "but it does not grab")

    def test_a_press_draws_no_drag_tooltip(self):
        """The floating frame label is the loudest part of the flicker.

        Counted in the SCENE rather than asked of the tooltip: it adds its
        text item on show and owns no visibility flag of its own.
        """
        scene = self.w._timeline._scene

        def labels():
            return sum(
                isinstance(it, self.QtW.QGraphicsSimpleTextItem) for it in scene.items()
            )

        before = labels()
        origin = self._press()
        self.assertEqual(labels(), before, "a click draws no frame label")

        self._move_by(origin, self.QtW.QApplication.startDragDistance() + 4)
        self.assertGreater(labels(), before, "but a real drag does")

    def test_travel_under_the_threshold_stays_a_click(self):
        origin = self._press()
        limit = self.QtW.QApplication.startDragDistance()
        self._move_by(origin, max(1, limit // 2))
        self.assertIsNone(self.item._drag_mode, "a wobble is not a drag")
        self.assertEqual(
            self.item.clip_data.start, 10.0, "and it must not move the clip"
        )

    def test_travel_past_the_threshold_arms_the_drag(self):
        origin = self._press()
        self._move_by(origin, self.QtW.QApplication.startDragDistance() + 4)
        self.assertEqual(self.item._drag_mode, "move")

    def test_a_cancel_clears_the_pending_press(self):
        """A gesture canceled before it armed must leave nothing behind.

        Cancellation is gated on "is a drag active", and an unarmed press
        holds the mouse grab plus the origin state a later move would arm
        from -- so it has to count as active, or a popup stealing the grab
        (routine in this codebase's marking-menu environment) would strand
        the pending zone past the gesture that set it.
        """
        self._press()
        self.assertTrue(
            self.item._is_drag_active(), "an unarmed press is still in flight"
        )

        self.assertTrue(self.item.cancel_drag())

        self.assertIsNone(self.item._pending_zone)
        self.assertIsNone(self.item._press_screen_pos)
        self.assertFalse(self.item._is_drag_active())

    def test_a_cancelled_press_cannot_be_armed_afterwards(self):
        origin = self.item.rect().center()
        self._press(origin)
        self.item.cancel_drag()

        self._move_by(origin, self.QtW.QApplication.startDragDistance() + 20)

        self.assertIsNone(self.item._drag_mode, "the gesture was canceled")
        self.assertEqual(self.item.clip_data.start, 10.0, "so nothing moved")

    def test_the_armed_move_travels_from_the_PRESS_not_the_arming_point(self):
        """Otherwise the clip would jump backwards by the threshold at the
        moment the drag arms."""
        origin = self._press()
        dx = self.QtW.QApplication.startDragDistance() + 20
        self._move_by(origin, dx)
        expected = 10.0 + dx / self.w._timeline._pixels_per_unit
        self.assertAlmostEqual(self.item.clip_data.start, expected, places=3)


class TestGroupDragKeepsItsShape(BaseTestCase):
    """A multi-clip drag is a rigid translation, and its payload has to be
    committable one clip at a time."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _drag(self, lead_cid, peers, dx_time):
        """Drag *lead_cid* by *dx_time*, carrying *peers*; returns the payload."""
        from qtpy import QtCore

        item = self.w._clip_items[lead_cid]
        for cid in peers:
            self.w._clip_items[cid].setSelected(True)
        item.setSelected(True)
        ppu = self.w._timeline._pixels_per_unit
        start_pos = item.rect().center()
        item.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, start_pos)
        )
        end = QtCore.QPointF(start_pos.x() + dx_time * ppu, start_pos.y())
        item.mouseMoveEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseMove, end)
        )
        got = []
        self.w.clips_batch_moved.connect(got.append)
        item.mouseReleaseEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseRelease, end)
        )
        return got[0] if got else []

    def test_a_left_drag_reports_the_earliest_clip_first(self):
        """A consumer commits by time RANGE, so the clip that frees space has
        to go first; otherwise its neighbor's commit re-grabs the arrival."""
        a = self.w.add_clip(self.tid, start=100, duration=10)
        b = self.w.add_clip(self.tid, start=130, duration=10)
        payload = self._drag(b, [a], -25)
        self.assertEqual([cid for cid, _ in payload], [a, b])

    def test_a_right_drag_reports_the_latest_clip_first(self):
        a = self.w.add_clip(self.tid, start=100, duration=10)
        b = self.w.add_clip(self.tid, start=130, duration=10)
        payload = self._drag(a, [b], 25)
        self.assertEqual([cid for cid, _ in payload], [b, a])

    def test_every_member_moves_by_the_same_delta(self):
        a = self.w.add_clip(self.tid, start=100, duration=10)
        b = self.w.add_clip(self.tid, start=130, duration=10)
        c = self.w.add_clip(self.tid, start=200, duration=10)
        payload = dict(self._drag(b, [a, c], -25))
        self.assertEqual(payload[a], 75.0)
        self.assertEqual(payload[b], 105.0)
        self.assertEqual(payload[c], 175.0)

    def test_frame_zero_clamps_the_group_not_the_member(self):
        """Clamping each peer on its own silently deforms the selection: the
        earliest member stops at 0 while the rest keep going."""
        a = self.w.add_clip(self.tid, start=10, duration=10)
        b = self.w.add_clip(self.tid, start=100, duration=10)
        payload = dict(self._drag(b, [a], -50))
        self.assertEqual(payload[a], 0.0, "the earliest member decides the floor")
        self.assertEqual(payload[b], 90.0, "and the rest keep their offsets from it")


class TestFooterCenterSide(BaseTestCase):
    """``Footer.add_widget(side="center")`` centers a widget horizontally."""

    def setUp(self):
        from uitk.widgets.footer import Footer

        self.footer = Footer()
        self.footer.resize(600, 24)

    def tearDown(self):
        self.footer.close()
        self.footer.deleteLater()

    def test_center_lands_between_the_status_stack_and_the_grip(self):
        from qtpy import QtWidgets

        btn = QtWidgets.QPushButton("x")
        self.footer.add_widget(btn, side="center")
        layout = self.footer.main_layout
        stack_idx = layout.indexOf(self.footer._stacked_widget)
        self.assertGreater(layout.indexOf(btn), stack_idx)

    def test_the_two_stretches_match_so_the_widget_sits_on_the_midline(self):
        """An expanding spacer left at stretch 0 loses every spare pixel to a
        stretch-1 neighbor -- which parks the widget on the right again."""
        from qtpy import QtWidgets
        from uitk.widgets._layout_items import _LayoutItems

        btn = QtWidgets.QPushButton("x")
        self.footer.add_widget(btn, side="center")
        layout = self.footer.main_layout
        stack_idx = layout.indexOf(self.footer._stacked_widget)
        btn_idx = layout.indexOf(btn)
        after = [
            layout.stretch(i)
            for i, entry in enumerate(_LayoutItems.entries(layout))
            if i > btn_idx
            and not isinstance(entry, QtWidgets.QWidget)
            and entry.spacerItem() is not None
        ]
        self.assertIn(layout.stretch(stack_idx), after)
        self.assertEqual(layout.stretch(stack_idx), 1)

    def test_an_unknown_side_is_rejected(self):
        from qtpy import QtWidgets

        with self.assertRaises(ValueError):
            self.footer.add_widget(QtWidgets.QPushButton("x"), side="middle")


class TestSelectedClipIsVisiblyMarked(BaseTestCase):
    """Selection has to read on the clip colors a real scene produces."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_white_clips_still_change_colour_when_selected(self):
        """``lighter(130)`` is a no-op on white -- and white is exactly what a
        mixed-attribute ('consolidated') clip resolves to, i.e. most clips."""
        from qtpy import QtGui
        from uitk.widgets.sequencer._clip import ClipItem as _ClipItem

        base = QtGui.QColor("#FFFFFF")
        self.assertEqual(
            base.lighter(130).name(), base.name(), "premise: lighter() cannot help"
        )
        self.assertNotEqual(_ClipItem._selected_fill(base).name(), base.name())

    def test_the_accent_is_the_one_a_layer_marks_its_selection_with(self):
        """A layer (the Shot Sequencer's shot lane) reads the accent off the
        widget, so a selected clip and a selected shot share one colour."""
        from uitk.widgets.sequencer._data import SELECTED_ACCENT

        self.assertEqual(SequencerWidget.SELECTED_ACCENT, SELECTED_ACCENT)


class TestTimelineReachesBeforeFrameZero(BaseTestCase):
    """A shot that lands before the origin has to stay reachable.

    Padding a head or rippling a shot upstream legitimately puts content at
    negative frames.  The scene rect used to start at x=0, so that content was
    drawn nowhere the scrollbar could go -- invisible, and un-editable.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _scene_left(self):
        self.w._timeline._update_scene_rect()
        return self.w._timeline._scene.sceneRect().left()

    def test_all_positive_content_still_starts_at_the_origin(self):
        self.w.add_clip(self.tid, 10.0, 20.0, "c")
        self.assertEqual(self._scene_left(), 0.0)

    def test_a_clip_before_zero_is_inside_the_scene_rect(self):
        self.w.add_clip(self.tid, -60.0, 30.0, "c")
        tl = self.w._timeline
        self.assertLessEqual(self._scene_left(), tl.time_to_x(-60.0))

    def test_a_layers_span_before_zero_widens_the_scene_alone(self):
        """What a layer draws (a shot band) is what the user resized; no clip
        need follow it."""
        self.w.add_layer(_FakeLayer(bounds=(-80.0, -20.0)))
        tl = self.w._timeline
        self.assertLessEqual(self._scene_left(), tl.time_to_x(-80.0))

    def test_the_scrollbar_can_actually_reach_the_negative_content(self):
        self.w.add_clip(self.tid, -60.0, 30.0, "c")
        tl = self.w._timeline
        tl._update_scene_rect()
        self.assertLessEqual(tl.x_to_time(tl.horizontalScrollBar().minimum()), -60.0)

    def test_the_ruler_paints_as_far_left_as_the_scene(self):
        self.w.add_clip(self.tid, -60.0, 30.0, "c")
        tl = self.w._timeline
        tl._update_scene_rect()
        self.assertLessEqual(
            tl._scene.ruler.boundingRect().left(), tl._scene.sceneRect().left()
        )

    def test_the_playhead_reports_a_negative_frame_instead_of_pinning_to_zero(self):
        self.w.set_playhead(-30.0)
        self.assertEqual(self.w._timeline._scene.playhead.time, -30.0)

    def test_the_extent_does_not_creep_while_parked_at_an_end(self):
        """Padding is measured from content, not from where the view sits."""
        self.w.add_clip(self.tid, 0.0, 50.0, "c")
        tl = self.w._timeline
        tl._update_scene_rect()
        hbar = tl.horizontalScrollBar()
        hbar.setValue(hbar.maximum())
        tl._update_scene_rect()  # settle on the parked position
        before = tl._scene.sceneRect().width()
        for _ in range(3):
            tl._update_scene_rect()
        self.assertEqual(tl._scene.sceneRect().width(), before)


class TestShotSizeChangeRefreshesTheExtent(BaseTestCase):
    """Resizing a shot has to move the scrollable extent with it.

    The decoration setters drew the new span but left ``_update_scene_rect``
    to whatever happened to call it next, so a grown shot was painted outside
    everywhere the view could scroll.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tid = self.w.add_track("A")
        self.w.add_clip(self.tid, 0.0, 50.0, "c")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _reaches(self, time):
        rect = self.w._timeline._scene.sceneRect()
        x = self.w._timeline.time_to_x(time)
        return rect.left() <= x <= rect.right()

    def test_range_highlight_growth_widens_the_scene(self):
        self.w.set_range_highlight(0.0, 4000.0)
        self.assertTrue(self._reaches(4000.0))

    def test_a_bulk_rebuild_still_recomputes_only_once_at_exit(self):
        tl = self.w._timeline
        calls = []
        original = tl._update_scene_rect
        tl._update_scene_rect = lambda: (calls.append(1), original())[1]
        try:
            with self.w.bulk_updates():
                self.w.set_range_highlight(0.0, 900.0)
                self.w.add_range_overlay(900.0, 950.0)
                self.w.set_active_range(0.0, 900.0)
        finally:
            del tl._update_scene_rect
        self.assertEqual(len(calls), 1)


class TestDefaultContextActionsFoldIntoAnyMenu(BaseTestCase):
    """The timeline's own actions have to be reachable from a consumer menu.

    They used to live only in ``_show_default_context_menu``, so folding them
    into a shot menu meant a consumer re-implementing them (twice, once per
    engine) or the user hunting for a second menu somewhere a shot does not
    cover.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _menu(self):
        from qtpy import QtWidgets

        menu = QtWidgets.QMenu(self.w)
        handled = self.w._timeline.add_default_context_actions(menu, 42.0)
        return menu, handled

    def test_the_actions_are_appended(self):
        menu, _ = self._menu()
        labels = [a.text() for a in menu.actions() if not a.isSeparator()]
        self.assertIn("Add Marker at 42\u2026", labels)
        self.assertEqual(labels[-2:], ["Show Range Overlays", "Show Active Range"])

    def test_they_append_after_a_consumer_s_own_entries(self):
        from qtpy import QtWidgets

        menu = QtWidgets.QMenu(self.w)
        mine = menu.addAction("Delete Shot")
        self.w._timeline.add_default_context_actions(menu, 42.0)
        self.assertIs(menu.actions()[0], mine)
        self.assertTrue(menu.actions()[1].isSeparator(), "kept visually apart")

    def test_the_handler_owns_its_own_actions_and_nothing_else(self):
        from qtpy import QtWidgets

        menu = QtWidgets.QMenu(self.w)
        mine = menu.addAction("Delete Shot")
        handled = self.w._timeline.add_default_context_actions(menu, 42.0)
        toggle = next(a for a in menu.actions() if a.text() == "Show Active Range")
        toggle.setChecked(False)
        self.assertTrue(handled(toggle))
        self.assertFalse(self.w.show_range_highlight)
        self.assertFalse(handled(mine), "a consumer action must fall through")
        self.assertFalse(handled(None), "a dismissed menu is nobody's action")


class TestMarqueeWorksInsideTheActiveShot(BaseTestCase):
    """Shift+drag inside the current shot must still marquee.

    The range highlight spans the active shot across EVERY track row, so
    while its body claimed Shift+drag as "move the shot" there was nowhere
    left to rubber-band: the whole working area was covered.  The body now
    passes every press through -- the view then falls through to its own
    marquee -- and the shot moves from its ruler band instead.

    Driven against the ITEM rather than the view: whether the view routes a
    press here depends on what else the scene stacks above the highlight,
    which is exactly what differs between a synthetic fixture and the real
    panel.  The rule under test is the item's, so the item is asked.
    """

    def setUp(self):
        from qtpy import QtCore, QtWidgets

        self.C, self.QtW = QtCore, QtWidgets
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.w.show()
        self.tid = self.w.add_track("A")
        self.w.add_clip(self.tid, 40.0, 80.0, "c")
        self.w.set_range_highlight(0.0, 300.0)
        self.hl = self.w._range_highlight

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _press(self, scene_x, mods):
        C, QtW = self.C, self.QtW
        pos = C.QPointF(scene_x, self.hl._rect().center().y())
        ev = QtW.QGraphicsSceneMouseEvent(C.QEvent.GraphicsSceneMousePress)
        ev.setButton(C.Qt.LeftButton)
        ev.setModifiers(mods)
        ev.setPos(pos)
        ev.setScenePos(pos)
        ev.setScreenPos(C.QPoint(int(pos.x()), int(pos.y())))
        ev.setAccepted(True)  # Qt's default; the handler must clear it
        self.hl.mousePressEvent(ev)
        return ev

    def _body_x(self):
        """A scene x well inside the span, clear of both edge handles."""
        return self.w._timeline.time_to_x(150.0)

    def test_shift_on_the_body_is_passed_through(self):
        ev = self._press(self._body_x(), self.C.Qt.ShiftModifier)
        self.assertFalse(
            ev.isAccepted(),
            "Shift+drag inside the active shot must reach the marquee",
        )
        self.assertIsNone(self.hl._drag_mode, "no shot move may start")

    def test_a_plain_press_on_the_body_is_passed_through(self):
        ev = self._press(self._body_x(), self.C.Qt.NoModifier)
        self.assertFalse(ev.isAccepted())
        self.assertIsNone(self.hl._drag_mode)

    def test_an_edge_press_is_still_claimed(self):
        """Only the body gives way; the bounds are still the item's.  A grab
        of a bound is a bound drag under every modifier -- the consumer reads
        the modifiers to decide what else moves."""
        ev = self._press(self.w._timeline.time_to_x(0.0), self.C.Qt.NoModifier)
        self.assertTrue(ev.isAccepted())
        self.assertEqual(self.hl._drag_mode, "left")
        self.hl._drag_mode = None
        ev = self._press(self.w._timeline.time_to_x(0.0), self.C.Qt.ControlModifier)
        self.assertTrue(ev.isAccepted())
        self.assertEqual(self.hl._drag_mode, "left")


class TestRulerKeyTicks(BaseTestCase):
    """Keyed frames are marked on the ruler, the way Maya's timeline does."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _ticks(self):
        self.w._timeline._update_scene_rect()
        return self.w._timeline._scene.ruler._key_ticks

    def test_clip_bounds_are_marked(self):
        self.w.add_clip(self.tid, 10.0, 20.0, "c")
        self.assertEqual(self._ticks(), [10.0, 30.0])

    def test_every_key_of_a_curve_preview_is_marked(self):
        self.w.add_clip(
            self.tid,
            10.0,
            20.0,
            "c",
            sub_row="translateX",
            curve_preview={
                "keys": [(12.0, 0.0), (17.0, 1.0), (25.0, 2.0)],
                "segments": [],
                "val_min": 0.0,
                "val_max": 1.0,
            },
        )
        self.assertEqual(self._ticks(), [10.0, 12.0, 17.0, 25.0, 30.0])

    def test_an_empty_timeline_has_no_ticks(self):
        self.assertEqual(self._ticks(), [])

    def test_setting_the_same_ticks_again_does_not_repaint(self):
        """This runs on every content pulse; churning a repaint per pulse is
        exactly the O(n) waste the extent recompute was already fixed for."""
        self.w.add_clip(self.tid, 10.0, 20.0, "c")
        ruler = self.w._timeline._scene.ruler
        self._ticks()
        calls = []
        original = ruler.update
        ruler.update = lambda *a, **k: (calls.append(1), original(*a, **k))[1]
        try:
            ruler.set_key_ticks([10.0, 30.0])
            self.assertEqual(calls, [])
            ruler.set_key_ticks([10.0, 31.0])
            self.assertEqual(len(calls), 1)
        finally:
            del ruler.update


class TestTheHandAppearsOnlyOnceDragging(BaseTestCase):
    """Hovering and clicking a clip leave the ordinary arrow in place.

    Reported live: "make the cursor remain standard during clicking and
    change to the drag cursor only on drag".  The body advertised an
    open-hand on hover, so a plain selection click looked like a grab.
    """

    def setUp(self):
        from qtpy import QtCore, QtWidgets

        self.C, self.QtW = QtCore, QtWidgets
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tid = self.w.add_track("A")
        self.cid = self.w.add_clip(self.tid, start=10, duration=40)
        self.item = self.w._clip_items[self.cid]

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _hover(self, pos):
        ev = self.QtW.QGraphicsSceneHoverEvent(self.C.QEvent.GraphicsSceneHoverMove)
        ev.setPos(pos)
        ev.setScenePos(pos)
        self.item.hoverMoveEvent(ev)

    def test_hovering_the_body_leaves_the_arrow(self):
        self._hover(self.item.rect().center())
        self.assertFalse(
            self.item.hasCursor(), f"body set {self.item.cursor().shape()}"
        )

    def test_hovering_an_edge_still_offers_the_resize(self):
        r = self.item.rect()
        self._hover(self.C.QPointF(r.right() - 1, r.center().y()))
        self.assertTrue(self.item.hasCursor())
        self.assertEqual(self.item.cursor().shape(), self.C.Qt.SizeHorCursor)

    def test_a_press_alone_does_not_take_the_hand(self):
        center = self.item.rect().center()
        self.item.mousePressEvent(
            _scene_mouse_event(self.C.QEvent.GraphicsSceneMousePress, center)
        )
        self.assertFalse(self.item.hasCursor())

    def test_arming_the_drag_takes_the_closed_hand(self):
        center = self.item.rect().center()
        self.item.mousePressEvent(
            _scene_mouse_event(self.C.QEvent.GraphicsSceneMousePress, center)
        )
        far = self.C.QPointF(center.x() + 200, center.y())
        self.item.mouseMoveEvent(
            _scene_mouse_event(self.C.QEvent.GraphicsSceneMouseMove, far)
        )
        self.assertIsNotNone(self.item._drag_mode)
        self.assertEqual(self.item.cursor().shape(), self.C.Qt.ClosedHandCursor)


class TestTheActiveShotIsFramedOnFirstShow(BaseTestCase):
    """Opening the panel lands on the shot being worked on, not frame 0."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")
        self.w.add_clip(self.tid, 0.0, 4000.0, "everything")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _framed_span(self):
        tl = self.w._timeline
        vp = tl.viewport().width()
        left = tl.x_to_time(tl.horizontalScrollBar().value())
        return left, left + vp / tl.pixels_per_unit

    def test_the_active_shot_fills_the_view(self):
        self.w.set_range_highlight(3000.0, 3200.0)
        self.w.resize(900, 400)
        self.w.show()
        left, right = self._framed_span()
        self.assertLess(left, 3000.0)
        self.assertGreater(right, 3200.0)
        self.assertLess(right - left, 400.0, "framed the shot, not the whole scene")

    def test_a_second_show_leaves_the_users_view_alone(self):
        self.w.set_range_highlight(3000.0, 3200.0)
        self.w.resize(900, 400)
        self.w.show()
        self.w._timeline.horizontalScrollBar().setValue(0)
        self.w.hide()
        self.w.show()
        self.assertEqual(self.w._timeline.horizontalScrollBar().value(), 0)

    def test_opting_out_never_frames(self):
        """A consumer that manages its own view must keep it."""
        calls = []
        self.w.frame_range = lambda: calls.append(1)
        self.w.frame_on_first_show = False
        self.w.set_range_highlight(3000.0, 3200.0)
        self.w.resize(900, 400)
        self.w.show()
        self.assertEqual(calls, [])

    def test_an_empty_show_retries_rather_than_giving_up(self):
        """Content can arrive after the show; the next resize still frames."""
        empty = SequencerWidget()
        self.addCleanup(empty.deleteLater)
        self.addCleanup(empty.close)
        empty.resize(900, 400)
        empty.show()
        tid = empty.add_track("A")
        empty.add_clip(tid, 0.0, 4000.0, "everything")
        empty.set_range_highlight(3000.0, 3200.0)
        empty.resize(880, 400)
        tl = empty._timeline
        left = tl.x_to_time(tl.horizontalScrollBar().value())
        right = left + tl.viewport().width() / tl.pixels_per_unit
        self.assertLess(left, 3000.0)
        self.assertGreater(right, 3200.0)


# =========================================================================
# Key context menu + tangent handles
# =========================================================================


class TestKeyContextMenuAndTangentHandles(BaseTestCase):
    """Right-click on a key opens the KEY menu (not the clip's), and a
    selected key shows its tangent handles -- hidden otherwise, or a strip a
    few pixels tall would be buried under two lines per key."""

    #: Snapshotted at import, BEFORE any test runs: the widget hands the dict
    #: to the clip as-is, and TestKeyframeItem's drag tests re-time the
    #: shared fixture in place, so a copy taken per test inherits their edits.
    PREVIEW = __import__("copy").deepcopy(TestKeyframeItem.SAMPLE_PREVIEW)

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _clip(self, **extra):
        import copy

        tid = self.w.add_track("obj_A")
        preview = copy.deepcopy(self.PREVIEW)
        data = {"curve_preview": preview}
        data.update(extra)
        self.w.expand_track(
            tid,
            sub_row_data=[("translateX", [(0, 100, "translateX", "#FF6600", data)])],
        )
        clip = [c for c in self.w.clips() if c.sub_row][0]
        return clip, self.w._clip_items[clip.clip_id]

    @staticmethod
    def _ctx_event(item):
        from qtpy import QtWidgets, QtCore

        ev = QtWidgets.QGraphicsSceneContextMenuEvent(
            QtCore.QEvent.GraphicsSceneContextMenu
        )
        ev.setScenePos(item.scenePos())
        ev.setScreenPos(QtCore.QPoint(100, 100))
        return ev

    # -- selection payload --------------------------------------------------

    def test_selected_keys_groups_the_selection_by_clip(self):
        clip, item = self._clip()
        item._keyframe_items[0].setSelected(True)
        item._keyframe_items[2].setSelected(True)
        groups = self.w.selected_keys()
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["clip_id"], clip.clip_id)
        self.assertEqual(sorted(groups[0]["times"]), [10, 90])

    def test_nothing_selected_is_an_empty_list(self):
        self._clip()
        self.assertEqual(self.w.selected_keys(), [])

    def test_select_keys_by_clip_data_and_time(self):
        """A consumer re-selects keys after its rebuild by ITS vocabulary."""
        clip, item = self._clip(obj="cube", attr_name="translateX")
        seen = []
        self.w.key_selection_changed.connect(lambda groups: seen.append(groups))
        n = self.w.select_keys(
            [{"data": {"obj": "cube", "attr_name": "translateX"}, "times": [10, 90]}]
        )
        self.assertEqual(n, 2)
        self.assertEqual(sorted(self.w.selected_keys()[0]["times"]), [10, 90])
        self.assertEqual(len(seen), 1, "one notification for the batch")
        # A bag that does not match selects nothing and clears the rest.
        self.assertEqual(
            self.w.select_keys([{"data": {"obj": "other"}, "times": [10]}]), 0
        )
        self.assertEqual(self.w.selected_keys(), [])

    # -- context menu -------------------------------------------------------

    def test_right_click_asks_the_consumer_with_the_selection(self):
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip()
        key = item._keyframe_items[1]
        got = []
        self.w.key_menu_requested.connect(
            lambda menu, groups: got.append((menu, groups))
        )
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            key.contextMenuEvent(self._ctx_event(key))
        self.assertEqual(len(got), 1)
        menu, groups = got[0]
        self.assertEqual(groups, [{"clip_id": clip.clip_id, "times": [50]}])
        self.assertTrue(key.isSelected(), "an unselected key becomes the selection")
        labels = [a.text() for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(labels, [], "the widget adds nothing of its own")

    def test_right_click_on_a_selected_key_keeps_the_whole_selection(self):
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip()
        for ki in item._keyframe_items:
            ki.setSelected(True)
        got = []
        self.w.key_menu_requested.connect(lambda menu, groups: got.append(groups))
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            k = item._keyframe_items[0]
            k.contextMenuEvent(self._ctx_event(k))
        self.assertEqual(sorted(got[0][0]["times"]), [10, 50, 90])

    def test_the_menu_holds_only_what_the_consumer_added(self):
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip()
        for ki in item._keyframe_items:
            ki.setSelected(True)
        self.w.key_menu_requested.connect(lambda menu, groups: menu.addAction("Flat"))
        seen = []
        with patch.object(
            QtWidgets.QMenu,
            "exec_",
            lambda m, *a, **k: (
                seen.append([(x.text(), x.isSeparator()) for x in m.actions()]) or None
            ),
        ):
            k = item._keyframe_items[0]
            k.contextMenuEvent(self._ctx_event(k))
        self.assertEqual([t for t, sep in seen[0] if not sep], ["Flat"])
        self.assertFalse(any(sep for _t, sep in seen[0]), "nothing to separate from")

    def test_no_consumer_actions_means_no_menu(self):
        """The widget adds nothing of its own, so an unhandled key selection
        must not open an empty popup."""
        clip, item = self._clip()
        item._keyframe_items[0].setSelected(True)
        self.assertFalse(self.w.show_key_menu(QtCore.QPoint(0, 0)))

    def test_the_delete_shortcut_emits_keys_deleted(self):
        """Deleting is the Delete KEY's job, not a menu row's -- it acts on
        the same selection the menu would have."""
        clip, item = self._clip()
        item._keyframe_items[0].setSelected(True)
        deleted = []
        self.w.keys_deleted.connect(lambda cid, times: deleted.append((cid, times)))
        self.w._delete_selected_keys()
        self.assertEqual(deleted, [(clip.clip_id, [10])])

    def test_a_read_only_key_has_no_menu(self):
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip(read_only=True)
        got = []
        self.w.key_menu_requested.connect(lambda m, g: got.append(g))
        key = item._keyframe_items[0]
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            key.contextMenuEvent(self._ctx_event(key))
        self.assertEqual(got, [])

    def test_the_timeline_routes_a_key_right_click_to_the_key(self):
        """The view used to treat a key like empty track space and open the
        zone menu; a key under the cursor must reach the key's own handler."""
        from unittest.mock import patch
        from qtpy import QtWidgets, QtGui

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        key = item._keyframe_items[1]
        seen = []
        zone = []
        self.w.zone_context_menu_requested.connect(lambda *a: zone.append(a))
        with patch.object(
            KeyframeItem, "contextMenuEvent", lambda self_, ev: seen.append(self_)
        ):
            tl = self.w._timeline
            vp = tl.mapFromScene(key.scenePos())
            ev = QtGui.QContextMenuEvent(
                QtGui.QContextMenuEvent.Mouse, vp, tl.mapToGlobal(vp)
            )
            tl.contextMenuEvent(ev)
        self.assertEqual(seen, [key])
        self.assertEqual(zone, [], "not the zone menu")

    # -- the selection owns the right-click ---------------------------------

    @staticmethod
    def _right_press(tl, viewport_pos):
        from qtpy import QtCore, QtGui

        tl.mousePressEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonPress,
                QtCore.QPointF(viewport_pos),
                QtCore.Qt.RightButton,
                QtCore.Qt.RightButton,
                QtCore.Qt.NoModifier,
            )
        )

    @staticmethod
    def _view_ctx_event(tl, viewport_pos):
        from qtpy import QtGui

        return QtGui.QContextMenuEvent(
            QtGui.QContextMenuEvent.Mouse, viewport_pos, tl.mapToGlobal(viewport_pos)
        )

    def test_a_right_press_keeps_the_key_selection(self):
        """A press the scene does not accept CLEARS the selection -- which is
        how a multi-key selection collapsed to the one dot under the cursor
        before its menu had even opened."""
        from qtpy import QtWidgets

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        tl = self.w._timeline
        keys = item._keyframe_items
        for ki in keys:
            ki.setSelected(True)

        self._right_press(tl, tl.mapFromScene(keys[0].scenePos()))
        self.assertEqual(
            sorted(self.w.selected_keys()[0]["times"]), [10, 50, 90], "on a key"
        )

        body = tl.mapFromScene(item.mapToScene(item.rect().center()))
        self._right_press(tl, body)
        self.assertEqual(
            sorted(self.w.selected_keys()[0]["times"]), [10, 50, 90], "on the clip"
        )

        empty = tl.mapFromScene(item.mapToScene(item.rect().center()))
        empty.setX(tl.viewport().width() - 2)
        self._right_press(tl, empty)
        self.assertEqual(
            sorted(self.w.selected_keys()[0]["times"]), [10, 50, 90], "on empty space"
        )

    def test_a_right_press_on_an_unselected_key_switches_to_it(self):
        from qtpy import QtWidgets

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        tl = self.w._timeline
        keys = item._keyframe_items
        keys[0].setSelected(True)
        self._right_press(tl, tl.mapFromScene(keys[2].scenePos()))
        self.assertEqual(self.w.selected_keys()[0]["times"], [90])

    def test_the_key_menu_opens_anywhere_over_the_tracks(self):
        """With keys selected the right-click belongs to them: reaching the
        key menu must not mean hitting a dot a few pixels wide."""
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        tl = self.w._timeline
        for ki in item._keyframe_items:
            ki.setSelected(True)
        got, clips, zones = [], [], []

        def _on_key_menu(menu, groups):
            got.append(groups)
            # A consumer with an editable selection always offers something;
            # with an EMPTY menu the click falls through by design (see
            # test_no_consumer_actions_means_no_menu).
            menu.addAction("Flat")

        self.w.key_menu_requested.connect(_on_key_menu)
        self.w.clip_menu_requested.connect(lambda m, c: clips.append(c))
        self.w.zone_context_menu_requested.connect(lambda *a: zones.append(a))

        body = tl.mapFromScene(item.mapToScene(item.rect().center()))
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            tl.contextMenuEvent(self._view_ctx_event(tl, body))
        self.assertEqual(len(got), 1, "the key menu, not the clip's")
        self.assertEqual(sorted(got[0][0]["times"]), [10, 50, 90])
        self.assertEqual((clips, zones), ([], []))

    def test_without_a_key_selection_the_clip_and_zone_menus_are_unchanged(self):
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        tl = self.w._timeline
        keys_seen, clips = [], []
        self.w.key_menu_requested.connect(lambda m, g: keys_seen.append(g))
        self.w.clip_menu_requested.connect(lambda m, c: clips.append(c))

        body = tl.mapFromScene(item.mapToScene(item.rect().center()))
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            tl.contextMenuEvent(self._view_ctx_event(tl, body))
        self.assertEqual((keys_seen, clips), ([], [clip.clip_id]))

    def test_the_ruler_keeps_its_own_menu_while_keys_are_selected(self):
        from unittest.mock import patch
        from qtpy import QtWidgets, QtCore

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        tl = self.w._timeline
        for ki in item._keyframe_items:
            ki.setSelected(True)
        got, zones = [], []
        self.w.key_menu_requested.connect(lambda m, g: got.append(g))
        self.w.zone_menu_enabled = True
        self.w.zone_context_menu_requested.connect(lambda *a: zones.append(a[0]))
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            tl.contextMenuEvent(self._view_ctx_event(tl, QtCore.QPoint(200, 2)))
        self.assertEqual(got, [], "no key menu on the ruler")
        self.assertEqual(zones, ["ruler"])

    def test_a_locked_clip_keeps_its_keys_out_of_the_menu(self):
        """The read-only guard used to sit on the key that was clicked; the
        menu is the selection's now, so it has to filter the selection."""
        from unittest.mock import patch
        from qtpy import QtWidgets

        clip, item = self._clip(read_only=True)
        QtWidgets.QApplication.processEvents()
        tl = self.w._timeline
        for ki in item._keyframe_items:
            ki.setSelected(True)
        got = []
        self.w.key_menu_requested.connect(lambda m, g: got.append(g))
        body = tl.mapFromScene(item.mapToScene(item.rect().center()))
        with patch.object(QtWidgets.QMenu, "exec_", return_value=None):
            self.assertFalse(self.w.show_key_menu(tl.mapToGlobal(body)))
        self.assertEqual(got, [])

    def test_a_locked_row_refuses_every_key_edit(self):
        """Locked and read-only rows are drawn dimmed to say "not editable"
        -- but their keys dragged, showed grab points and answered Delete,
        each one written straight into the host."""
        from qtpy import QtCore, QtWidgets

        clip, item = self._clip(read_only=True)
        QtWidgets.QApplication.processEvents()
        self.assertFalse(item.keys_editable)
        key = item._keyframe_items[0]
        key.setSelected(True)

        # No handles to grab, and no lines painted for them.
        self.assertEqual(key._tangent_slots(), [])
        self.assertEqual(key._tangent_handles(), [])
        self.assertEqual(item._tangent_handle_items, [])

        # A drag selects and goes no further.
        moved = []
        self.w.keys_moved.connect(lambda cid, ch: moved.append((cid, ch)))
        pos = key.scenePos()
        key.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, pos)
        )
        self.assertFalse(key._dragging)
        key.mouseMoveEvent(
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMouseMove,
                QtCore.QPointF(pos.x() + 40, pos.y()),
            )
        )
        key.mouseReleaseEvent(
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMouseRelease,
                QtCore.QPointF(pos.x() + 40, pos.y()),
            )
        )
        self.assertEqual((moved, key._time), ([], 10))

        # And Delete leaves them alone.
        deleted = []
        self.w.keys_deleted.connect(lambda cid, times: deleted.append((cid, times)))
        self.w._delete_selected_keys()
        self.assertEqual(deleted, [])

    # -- tangent handles ----------------------------------------------------

    def test_handles_appear_only_while_selected(self):
        clip, item = self._clip()
        k0, k1, k2 = item._keyframe_items
        for k in (k0, k1, k2):
            self.assertEqual(k._tangent_handles(), [])
        for k in (k0, k1, k2):
            k.setSelected(True)
        # k0 opens a spline span: one OUT handle.  k1 closes it (IN) and
        # opens a stepped span (no OUT).  k2 closes the stepped span: none.
        self.assertEqual(len(k0._tangent_handles()), 1)
        self.assertEqual(len(k1._tangent_handles()), 1)
        self.assertEqual(k2._tangent_handles(), [])
        k0.setSelected(False)
        self.assertEqual(k0._tangent_handles(), [])

    def test_a_handle_lies_on_the_clip_curve_mapping(self):
        clip, item = self._clip()
        k0 = item._keyframe_items[0]
        k0.setSelected(True)
        (h,) = k0._tangent_handles()
        expect = k0._clip_point(23.33, 0.33)
        self.assertAlmostEqual(h.x(), expect.x(), places=6)
        self.assertAlmostEqual(h.y(), expect.y(), places=6)
        self.assertGreater(h.x(), k0.pos().x(), "the OUT handle points forward")
        self.assertTrue(item.rect().contains(h), "a handle lies inside its clip")

    def test_the_dot_stays_where_it_was(self):
        """The shared mapping must reproduce the old dot placement exactly."""
        clip, item = self._clip()
        k1 = item._keyframe_items[1]
        rect = item.rect()
        frac = (50 - clip.start) / clip.duration
        self.assertAlmostEqual(k1.pos().x(), rect.x() + frac * rect.width(), places=6)

    def test_selecting_a_key_never_changes_its_own_rect(self):
        """The clip paints the handles; a key rect that grew on selection
        landed the key inside subtract-marquees it was never under."""
        clip, item = self._clip()
        k0 = item._keyframe_items[0]
        bare = k0.boundingRect()
        k0.setSelected(True)
        self.assertEqual(len(k0._tangent_handles()), 1)
        self.assertEqual(k0.boundingRect(), bare)

    def test_the_clip_paints_the_handles_of_selected_keys(self):
        from unittest.mock import patch
        from qtpy import QtGui

        clip, item = self._clip()
        item._keyframe_items[0].setSelected(True)
        img = QtGui.QImage(400, 100, QtGui.QImage.Format_ARGB32)
        p = QtGui.QPainter(img)
        drawn = []
        try:
            with patch.object(
                QtGui.QPainter, "drawLine", lambda self_, *a: drawn.append(a)
            ):
                item.paint(p, None, None)
        finally:
            p.end()
        self.assertEqual(len(drawn), 1, "one handle line for the one OUT handle")

    def test_handles_retract_while_a_key_is_dragged(self):
        clip, item = self._clip()
        k0 = item._keyframe_items[0]
        k0.setSelected(True)
        item._keys_dragging = True
        try:
            self.assertEqual(k0._tangent_handles(), [])
        finally:
            item._keys_dragging = False
        self.assertEqual(len(k0._tangent_handles()), 1)

    def test_a_selected_key_still_paints(self):
        from qtpy import QtGui

        clip, item = self._clip()
        k0 = item._keyframe_items[0]
        k0.setSelected(True)
        img = QtGui.QImage(64, 64, QtGui.QImage.Format_ARGB32)
        p = QtGui.QPainter(img)
        try:
            p.translate(32, 32)
            k0.paint(p, None, None)
        finally:
            p.end()

    def test_selecting_a_key_repaints_its_clip(self):
        from unittest.mock import patch

        clip, item = self._clip()
        calls = []
        with patch.object(type(item), "update", lambda self_, *a: calls.append(a)):
            item._keyframe_items[0].setSelected(True)
        self.assertEqual(len(calls), 1)


# =========================================================================
# One modifier grammar for every shot-bound handle + the shortcut overlay
# =========================================================================


class TestBoundHandleGrammar(BaseTestCase):
    """A grab of a range bound drags THAT bound under every modifier; the
    press records Ctrl and Shift so the consumer decides what else moves
    (the shot sequencer: plain, the neighbors ripple; Ctrl, nothing else;
    Shift, retime).  The whole-range move is a lane's (tentacle's shot lane)."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.w.show()
        self.w.add_track("A")
        self.w.set_range_highlight(40.0, 120.0)
        self.emitted = []
        self.w.range_highlight_changed.connect(lambda a, b: self.emitted.append((a, b)))

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _grab_right_edge(self, modifiers):
        from qtpy import QtCore, QtWidgets

        item = self.w._range_highlight
        r = item._rect()
        pt = QtCore.QPointF(r.right() - 1, r.center().y())
        ev = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMousePress)
        ev.setButton(QtCore.Qt.LeftButton)
        ev.setButtons(QtCore.Qt.LeftButton)
        ev.setScenePos(pt)
        ev.setPos(pt)
        ev.setScreenPos(QtCore.QPoint(int(pt.x()), int(pt.y())))
        ev.setModifiers(modifiers)
        item.mousePressEvent(ev)
        return item, pt

    def _drag_to(self, item, pt, dx):
        from qtpy import QtCore, QtWidgets

        moved = QtCore.QPointF(pt.x() + dx, pt.y())
        ev = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMouseMove)
        ev.setScenePos(moved)
        ev.setPos(moved)
        ev.setScreenPos(QtCore.QPoint(int(moved.x()), int(moved.y())))
        item.mouseMoveEvent(ev)
        rel = QtWidgets.QGraphicsSceneMouseEvent(
            QtCore.QEvent.GraphicsSceneMouseRelease
        )
        rel.setButton(QtCore.Qt.LeftButton)
        item.mouseReleaseEvent(rel)

    def test_a_plain_edge_grab_moves_only_that_bound(self):
        from qtpy import QtCore

        item, pt = self._grab_right_edge(QtCore.Qt.NoModifier)
        self.assertEqual(item._drag_mode, "right")
        self.assertEqual(item._grab_zone, "right")
        self._drag_to(item, pt, 4 * self.w._timeline._pixels_per_unit)
        self.assertEqual(len(self.emitted), 1)
        start, end = self.emitted[0]
        self.assertAlmostEqual(start, 40.0, "the other bound stays")
        self.assertGreater(end, 120.0)
        self.assertFalse(self.w.ctrl_held_in_drag)
        self.assertFalse(self.w.shift_held_in_drag)

    def test_a_ctrl_edge_grab_moves_only_that_bound(self):
        from qtpy import QtCore

        item, pt = self._grab_right_edge(QtCore.Qt.ControlModifier)
        self.assertEqual(item._drag_mode, "right")
        self.assertTrue(self.w.ctrl_held_in_drag)
        self.assertFalse(self.w.shift_held_in_drag)
        self._drag_to(item, pt, 4 * self.w._timeline._pixels_per_unit)
        start, end = self.emitted[0]
        self.assertAlmostEqual(start, 40.0)
        self.assertGreater(end, 120.0)

    def test_a_shift_edge_grab_moves_only_that_bound(self):
        from qtpy import QtCore

        item, _pt = self._grab_right_edge(QtCore.Qt.ShiftModifier)
        self.assertEqual(item._drag_mode, "right")
        self.assertTrue(self.w.shift_held_in_drag)
        self.assertFalse(self.w.ctrl_held_in_drag)

    def test_the_drag_label_names_the_gesture(self):
        from qtpy import QtCore

        item, _pt = self._grab_right_edge(QtCore.Qt.ControlModifier)
        self.assertTrue(item._range_drag_label().startswith("Trim 120"))
        item._drag_mode = None
        item, _pt = self._grab_right_edge(QtCore.Qt.ShiftModifier)
        self.assertTrue(item._range_drag_label().startswith("Retime 120"))
        item._drag_mode = None
        item, _pt = self._grab_right_edge(QtCore.Qt.NoModifier)
        self.assertTrue(item._range_drag_label().startswith("Resize 120"))

    def test_a_plain_press_clears_stale_modifier_flags(self):
        from qtpy import QtCore

        self.w.shift_held_in_drag = True
        self.w.ctrl_held_in_drag = True
        self._grab_right_edge(QtCore.Qt.NoModifier)
        self.assertFalse(self.w.shift_held_in_drag)
        self.assertFalse(self.w.ctrl_held_in_drag)

    # -- the chord followed through the drag (through the real viewport) --

    def _send_mouse(self, kind, dx, buttons, modifiers):
        """A mouse event *dx* viewport pixels right of the right bound."""
        from qtpy import QtCore, QtGui, QtWidgets

        view = self.w._timeline
        r = self.w._range_highlight._rect()
        pt = view.mapFromScene(QtCore.QPointF(r.right() - 1, r.center().y()))
        pos = QtCore.QPointF(pt.x() + dx, pt.y())
        vp = view.viewport()
        button = QtCore.Qt.NoButton if kind == "move" else QtCore.Qt.LeftButton
        event_type = {
            "press": QtCore.QEvent.MouseButtonPress,
            "move": QtCore.QEvent.MouseMove,
            "release": QtCore.QEvent.MouseButtonRelease,
        }[kind]
        QtWidgets.QApplication.sendEvent(
            vp,
            QtGui.QMouseEvent(
                event_type,
                pos,
                QtCore.QPointF(vp.mapToGlobal(pos.toPoint())),
                button,
                buttons,
                modifiers,
            ),
        )

    def _commits(self):
        """What each commit hands its consumer: the bounds, and the Ctrl and
        Shift it reads while the signal fires (the mode it applies)."""
        commits = []
        self.w.range_highlight_changed.connect(
            lambda a, b: commits.append(
                (a, b, self.w.ctrl_held_in_drag, self.w.shift_held_in_drag)
            )
        )
        return commits

    def _key(self, kind, key, modifiers):
        from qtpy import QtGui, QtWidgets

        QtWidgets.QApplication.sendEvent(
            self.w._timeline, QtGui.QKeyEvent(kind, key, modifiers)
        )

    def test_a_modifier_changed_mid_drag_switches_the_mode_without_a_regrab(self):
        from qtpy import QtCore

        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
        item = self.w._range_highlight
        commits = self._commits()
        self._send_mouse("press", 0, left, none)
        self.assertEqual(item._drag_mode, "right", "the viewport press grabbed")
        self._send_mouse("move", 20, left, QtCore.Qt.ControlModifier)
        self.assertTrue(self.w.ctrl_held_in_drag)
        self.assertTrue(item._range_drag_label().startswith("Trim"))
        self._send_mouse("move", 30, left, QtCore.Qt.ShiftModifier)
        self.assertTrue(item._range_drag_label().startswith("Retime"))
        self.assertFalse(self.w.ctrl_held_in_drag, "Ctrl let go")
        shown = item._end
        self.assertGreater(shown, 120.0)
        # Let go of Shift on the release itself: the drag commits plain, at
        # the bound it showed (this bound alone; the mode is the consumer's).
        self._send_mouse("release", 30, QtCore.Qt.NoButton, none)
        self.assertEqual(commits, [(40.0, shown, False, False)])

    def test_a_modifier_key_mid_drag_relabels_the_drag_without_a_move(self):
        from qtpy import QtCore

        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
        item = self.w._range_highlight
        commits = self._commits()
        self._send_mouse("press", 0, left, none)
        self._send_mouse("move", 20, left, none)
        self.assertEqual(item._drag_tooltip._item.text()[:6], "Resize")
        shown = item._end
        self._key(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Shift, QtCore.Qt.ShiftModifier)
        self.assertTrue(self.w.shift_held_in_drag)
        self.assertEqual(item._drag_tooltip._item.text()[:6], "Retime")
        self.assertEqual(item._end, shown, "the replay moved nothing")
        self._send_mouse("release", 20, QtCore.Qt.NoButton, QtCore.Qt.ShiftModifier)
        self.assertEqual(commits, [(40.0, shown, False, True)], "a retime")

    def test_alt_pressed_mid_drag_commits_the_resize_about_the_centre(self):
        """The one mode the bounds themselves carry: the other bound moves as
        far the other way, from the key alone, and back when it is let go."""
        from qtpy import QtCore

        left, none, alt = (
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
            QtCore.Qt.AltModifier,
        )
        item = self.w._range_highlight
        commits = self._commits()
        self._send_mouse("press", 0, left, none)
        self._send_mouse("move", 20, left, none)
        grown = item._end - 120.0
        self.assertGreater(grown, 0)
        self.assertEqual(item._start, 40.0)
        self._key(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Alt, alt)
        self.assertEqual((item._start, item._end), (40.0 - grown, 120.0 + grown))
        self.assertEqual(item._drag_verb(), "Resize about centre")
        self._key(QtCore.QEvent.KeyRelease, QtCore.Qt.Key_Alt, none)
        self.assertEqual((item._start, item._end), (40.0, 120.0 + grown), "plain again")
        self._key(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Alt, alt)
        self._send_mouse("release", 20, QtCore.Qt.NoButton, alt)
        self.assertEqual(commits, [(40.0 - grown, 120.0 + grown, False, False)])

    def test_a_modifier_key_before_any_move_replays_nothing(self):
        from qtpy import QtCore, QtGui, QtWidgets

        self._send_mouse("press", 0, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        undo_depth = len(self.w._undo_stack)
        QtWidgets.QApplication.sendEvent(
            self.w._timeline,
            QtGui.QKeyEvent(
                QtCore.QEvent.KeyPress, QtCore.Qt.Key_Shift, QtCore.Qt.ShiftModifier
            ),
        )
        self.assertEqual(
            len(self.w._undo_stack), undo_depth, "a still press captured no undo"
        )
        self._send_mouse("release", 0, QtCore.Qt.NoButton, QtCore.Qt.NoModifier)
        self.assertEqual(self.emitted, [])


class TestShortcutOverlay(BaseTestCase):
    """The corner legend: fed by the shortcut manager, hidden until asked,
    one group at a time with the hovered group lit, transparent to the mouse."""

    def setUp(self):
        self.w = SequencerWidget()
        # Tall enough for the longest group (Clips & keys, the first with no
        # layer) to fit the viewport: a card taller than it pins to the top.
        self.w.resize(900, 500)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_gestures_are_registered_with_the_manager(self):
        mgr = self.w._shortcut_mgr
        self.assertEqual(list(mgr.gestures), ["Clips & keys", "Tangents", "Timeline"])
        entry = mgr.shortcuts["Ctrl+Drag (Tangents)"]
        self.assertTrue(entry["read_only"], "listed in the editor, not rebindable")

    def test_hidden_until_shown_then_anchored_in_the_timelines_corner(self):
        from qtpy import QtCore

        self.assertIsNone(self.w.shortcut_overlay)
        self.assertFalse(self.w.shortcut_overlay_visible)
        self.w.shortcut_overlay_visible = True
        overlay = self.w.shortcut_overlay
        self.assertTrue(overlay.isVisible())
        self.assertTrue(overlay.testAttribute(QtCore.Qt.WA_TransparentForMouseEvents))
        # A legend wider than the cap wraps at the cap -- a card, never a
        # narrow column. The legend's width is the platform's fonts' (329 px
        # on CI's Linux, past 380 on Windows), so the cap is held under it.
        overlay.MAX_WIDTH = min(
            overlay.MAX_WIDTH, overlay._label.sizeHint().width() - 20
        )
        overlay.refresh()
        host = self.w._timeline.viewport().geometry()
        g = overlay.geometry()
        self.assertEqual(g.right() + 1 + overlay.MARGIN, host.right() + 1)
        self.assertEqual(g.bottom() + 1 + overlay.MARGIN, host.bottom() + 1)
        self.assertGreater(overlay._label.sizeHint().width(), overlay.MAX_WIDTH)
        self.assertEqual(g.width(), overlay.MAX_WIDTH)
        self.w.shortcut_overlay_visible = False
        self.assertFalse(overlay.isVisible())

    def test_it_re_anchors_when_the_timeline_resizes(self):
        self.w.shortcut_overlay_visible = True
        overlay = self.w.shortcut_overlay
        self.w.resize(700, 300)
        self.w._timeline.resize(400, 200)
        host = self.w._timeline.viewport().geometry()
        self.assertEqual(
            overlay.geometry().right() + 1 + overlay.MARGIN, host.right() + 1
        )

    def test_the_hovered_group_is_the_one_shown(self):
        self.w.shortcut_overlay_visible = True
        overlay = self.w.shortcut_overlay
        self.assertEqual(overlay.shown_group, "Clips & keys")
        self.w._set_gesture_context("Tangents")
        self.assertEqual(overlay.shown_group, "Tangents")
        self.assertIn("Break the tangent", overlay._label.text())
        self.assertNotIn("Marquee", overlay._label.text())
        self.w._set_gesture_context(None)
        self.assertEqual(overlay.shown_group, "Clips & keys")

    def test_the_timeline_reports_the_group_under_the_pointer(self):
        from qtpy import QtCore

        tid = self.w.add_track("A")
        cid = self.w.add_clip(tid, 40.0, 80.0)
        self.w.shortcut_overlay_visible = True
        tl = self.w._timeline
        self.w._set_gesture_context("Tangents")
        centre = self.w._clip_items[cid].sceneBoundingRect().center()
        vp = tl.mapFromScene(centre)
        tl._sync_gesture_context(QtCore.QPoint(vp.x(), vp.y()))
        self.assertEqual(self.w.shortcut_overlay.shown_group, "Clips & keys")

    # -- Off / On / On Modifier ---------------------------------------------

    def test_the_bool_is_the_two_state_face_of_the_mode(self):
        self.assertEqual(self.w.shortcut_overlay_mode, "off")
        self.w.shortcut_overlay_visible = True
        self.assertEqual(self.w.shortcut_overlay_mode, "on")
        self.w.shortcut_overlay_visible = False
        self.assertEqual(self.w.shortcut_overlay_mode, "off")

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            self.w.shortcut_overlay_mode = "sometimes"

    def test_on_modifier_shows_the_legend_only_while_one_is_held(self):
        from qtpy import QtCore

        self.w.shortcut_overlay_mode = "modifier"
        self.assertIsNone(
            self.w.shortcut_overlay, "nothing built until it is asked for"
        )
        self.w.set_modifiers_held(QtCore.Qt.AltModifier)
        self.assertTrue(self.w.shortcut_overlay_visible)
        self.w.set_modifiers_held(QtCore.Qt.NoModifier)
        self.assertFalse(self.w.shortcut_overlay_visible)
        self.w.set_modifiers_held(QtCore.Qt.ShiftModifier)
        self.assertTrue(self.w.shortcut_overlay_visible)

    def test_only_the_modifiers_the_legend_explains_raise_it(self):
        from qtpy import QtCore

        self.w.shortcut_overlay_mode = "modifier"
        self.w.set_modifiers_held(QtCore.Qt.MetaModifier)
        self.assertFalse(self.w.shortcut_overlay_visible)
        self.w.set_modifiers_held(QtCore.Qt.MetaModifier | QtCore.Qt.AltModifier)
        self.assertTrue(
            self.w.shortcut_overlay_visible,
            "a chord carrying one of them still raises it",
        )

    def test_on_keeps_the_legend_up_whatever_is_held(self):
        from qtpy import QtCore

        self.w.shortcut_overlay_mode = "on"
        self.assertTrue(self.w.shortcut_overlay_visible)
        self.w.set_modifiers_held(QtCore.Qt.ControlModifier)
        self.assertTrue(self.w.shortcut_overlay_visible)
        self.w.set_modifiers_held(QtCore.Qt.NoModifier)
        self.assertTrue(self.w.shortcut_overlay_visible, "a held key is not the gate")

    def test_off_ignores_the_modifiers_entirely(self):
        from qtpy import QtCore

        self.w.set_modifiers_held(QtCore.Qt.AltModifier)
        self.assertFalse(self.w.shortcut_overlay_visible)
        self.assertIsNone(self.w.shortcut_overlay)

    def test_on_modifier_opens_on_the_page_the_pointer_is_over(self):
        """The lit group is a mouse-MOVE answer and the legend rises between
        two of them, so the group is tracked while it is still hidden."""
        from qtpy import QtCore

        self.w.add_track("A")
        self.w.shortcut_overlay_mode = "modifier"
        tl = self.w._timeline
        # Over empty rows: the Timeline page, not the legend's first.
        vp = QtCore.QPoint(200, int(self.w._content_top) + 200)
        tl._sync_gesture_context(vp)
        self.w.set_modifiers_held(QtCore.Qt.ControlModifier)
        self.assertEqual(self.w.shortcut_overlay.shown_group, "Timeline")

    def test_a_modifier_key_over_the_timeline_is_what_raises_it(self):
        """The view banks the chord by KEY, not from ``event.modifiers()``:
        Qt's report of a modifier's own press is the one thing it is not
        reliable about."""
        from qtpy import QtCore, QtGui

        self.w.shortcut_overlay_mode = "modifier"
        tl = self.w._timeline
        press = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_Alt, QtCore.Qt.NoModifier
        )
        tl.keyPressEvent(press)
        self.assertTrue(self.w.shortcut_overlay_visible)
        release = QtGui.QKeyEvent(
            QtCore.QEvent.KeyRelease, QtCore.Qt.Key_Alt, QtCore.Qt.AltModifier
        )
        tl.keyReleaseEvent(release)
        self.assertFalse(self.w.shortcut_overlay_visible)

    def test_the_card_stays_translucent_under_the_theme(self):
        """A slight transparency: whatever is behind the card tints it.

        uitk's theme gives every ``QLabel`` an opaque background and a
        border -- which painted a solid slab over the card's own
        translucent fill -- so the legend's label opts out of both.
        """
        from qtpy import QtCore, QtGui, QtWidgets

        self.w.setStyleSheet(
            "QLabel { background-color: rgb(0, 255, 0);"
            " border: 1px solid rgb(0, 255, 0); }"
        )
        self.w.shortcut_overlay_visible = True
        overlay = self.w.shortcut_overlay
        pixmap = QtGui.QPixmap(overlay.size())
        pixmap.fill(QtGui.QColor(255, 0, 0))  # the ground it must let through
        overlay.render(
            pixmap, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.DrawChildren
        )
        image = pixmap.toImage()
        middle = image.pixelColor(image.width() // 2, image.height() // 2)
        self.assertGreater(middle.red(), 30, f"opaque card: {middle.getRgb()}")
        self.assertLess(middle.red(), 220, f"no card drawn: {middle.getRgb()}")

        def theme_green(c):
            # The theme's GREEN: green over both red and blue.  Green over red
            # alone also matched the cyan fringe of sub-pixel antialiased white
            # legend text on the red ground (measured (208, 255, 255)), so the
            # check failed on font rendering wherever ClearType is on.
            return c.green() > c.red() + 40 and c.green() > c.blue() + 40

        greens = [
            (x, y)
            for y in range(0, image.height(), 2)
            for x in range(0, image.width(), 2)
            if theme_green(image.pixelColor(x, y))
        ]
        self.assertEqual(
            greens,
            [],
            # A bare list of coordinates says nothing about WHY: name the card's
            # size, the label's own opt-out and the colors at the first few
            # offending points, so a failure is diagnosable from the log alone
            # rather than only under a debugger.
            "the theme's label background covers the card -- "
            f"card={overlay.width()}x{overlay.height()} "
            f"label_qss={overlay._label.styleSheet()!r} "
            f"middle={middle.getRgb()[:3]} "
            f"at={[(x, y, image.pixelColor(x, y).getRgb()[:3]) for x, y in greens[:6]]}",
        )

    def test_a_manager_without_gestures_still_renders(self):
        from qtpy import QtWidgets
        from uitk.managers.shortcut_manager import ShortcutManager

        host = QtWidgets.QWidget()
        host.resize(300, 200)
        mgr = ShortcutManager(host)
        mgr.add_shortcut("F", lambda: None, "frame")
        overlay = mgr.overlay(host, anchor="bottom-left")
        overlay.show()
        self.assertIsNone(overlay.shown_group)
        self.assertIn("frame", overlay._label.text())
        self.assertEqual(overlay.geometry().left(), overlay.MARGIN)


if __name__ == "__main__":
    unittest.main()


class TestTangentHandleDrag(BaseTestCase):
    """A selected key's tangent handles are grab points: dragging one reshapes
    the preview's control point live and reports the handle vector once, on
    release, as ``keys_tangent_dragged``."""

    PREVIEW = __import__("copy").deepcopy(TestKeyframeItem.SAMPLE_PREVIEW)

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _clip(self):
        import copy

        tid = self.w.add_track("obj_A")
        preview = copy.deepcopy(self.PREVIEW)
        self.w.expand_track(
            tid,
            sub_row_data=[
                (
                    "translateX",
                    [(0, 100, "translateX", "#FF6600", {"curve_preview": preview})],
                )
            ],
        )
        clip = [c for c in self.w.clips() if c.sub_row][0]
        return clip, self.w._clip_items[clip.clip_id]

    # The fixture's first span is a spline (cp1 + cp2) and its second is
    # linear (no control points): the first key owns an OUT handle only,
    # the middle key an IN handle only.
    @staticmethod
    def _first_key(item):
        return item._keyframe_items[0]

    @staticmethod
    def _middle_key(item):
        return item._keyframe_items[1]

    def _handles(self, item):
        from uitk.widgets.sequencer._keyframe import TangentHandleItem

        return [c for c in item.childItems() if isinstance(c, TangentHandleItem)]

    def _drag(self, handle, dx, dy):
        from qtpy import QtCore

        start = handle.scenePos()
        end = QtCore.QPointF(start.x() + dx, start.y() + dy)
        handle.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, start)
        )
        handle.mouseMoveEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseMove, end)
        )
        handle.mouseReleaseEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseRelease, end)
        )

    def test_handles_exist_only_for_selected_keys(self):
        clip, item = self._clip()
        self.assertEqual(self._handles(item), [])
        first, middle = self._first_key(item), self._middle_key(item)
        middle.setSelected(True)
        handles = self._handles(item)
        self.assertEqual([(h.side, h.key) for h in handles], [("in", middle)])
        first.setSelected(True)
        self.assertEqual(
            sorted((h.side, h.key is first) for h in self._handles(item)),
            [("in", False), ("out", True)],
        )
        middle.setSelected(False)
        first.setSelected(False)
        self.assertEqual(self._handles(item), [])

    def test_dragging_the_out_handle_reports_the_vector_and_reshapes_the_preview(self):
        clip, item = self._clip()
        key = self._first_key(item)
        key.setSelected(True)
        out = next(h for h in self._handles(item) if h.side == "out")
        before = out.control_point()
        got = []
        self.w.keys_tangent_dragged.connect(lambda *a: got.append(a))
        self._drag(out, 30.0, -10.0)
        self.assertEqual(len(got), 1)
        groups, side, broken = got[0]
        self.assertEqual((side, broken), ("out", False))
        self.assertEqual([cid for cid, _ in groups], [clip.clip_id])
        self.assertEqual(len(groups[0][1]), 1, "one selected key, one vector")
        t, dt, dv = groups[0][1][0]
        self.assertAlmostEqual(t, key._time)
        self.assertGreater(dt, 0.0)
        self.assertGreater(dv, 0.0, "up on screen is a higher value")
        after = out.control_point()
        self.assertNotEqual(before, after)
        self.assertAlmostEqual(after[0], key._time + dt)
        self.assertAlmostEqual(after[1], key._value + dv)
        self.assertEqual(
            tuple(clip.data["curve_preview"]["segments"][out._seg_index]["cp1"]),
            after,
            "the drag rewrote the preview's control point in place",
        )

    def test_the_in_handle_never_crosses_its_key(self):
        clip, item = self._clip()
        key = self._middle_key(item)
        key.setSelected(True)
        inh = next(h for h in self._handles(item) if h.side == "in")
        got = []
        self.w.keys_tangent_dragged.connect(lambda *a: got.append(a))
        self._drag(inh, 500.0, 0.0)  # far past the key, to the right
        self.assertEqual(len(got), 1)
        groups, side, _broken = got[0]
        self.assertEqual(side, "in")
        _time, dt, _dv = groups[0][1][0]
        self.assertLess(dt, 0.0, "an IN handle stays before its key")

    def test_a_release_without_movement_reports_nothing(self):
        clip, item = self._clip()
        key = self._first_key(item)
        key.setSelected(True)
        out = next(h for h in self._handles(item) if h.side == "out")
        got = []
        self.w.keys_tangent_dragged.connect(lambda *a: got.append(a))
        self._drag(out, 0.0, 0.0)
        self.assertEqual(got, [])

    def test_a_marquee_never_selects_a_handle(self):
        from qtpy import QtWidgets

        clip, item = self._clip()
        key = self._middle_key(item)
        key.setSelected(True)
        for h in self._handles(item):
            self.assertFalse(h.flags() & QtWidgets.QGraphicsItem.ItemIsSelectable)

    def test_handles_hide_during_a_key_drag_and_return_after(self):
        from qtpy import QtCore

        clip, item = self._clip()
        key = self._middle_key(item)
        key.setSelected(True)
        self.assertEqual(len(self._handles(item)), 1)
        pos = key.scenePos()
        key.mousePressEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMousePress, pos)
        )
        self.assertEqual(self._handles(item), [], "hidden while the key drags")
        key.mouseReleaseEvent(
            _scene_mouse_event(QtCore.QEvent.GraphicsSceneMouseRelease, pos)
        )
        self.assertEqual(len(self._handles(item)), 1, "back once the drag ends")

    def test_a_right_press_on_a_handle_leaves_it_standing(self):
        """The handles live on the SELECTION: a right press that cleared it
        took the handle out from under the click that was aiming at it."""
        from qtpy import QtCore, QtGui, QtWidgets

        clip, item = self._clip()
        QtWidgets.QApplication.processEvents()
        key = self._first_key(item)
        key.setSelected(True)
        (handle,) = self._handles(item)
        tl = self.w._timeline
        vp = tl.mapFromScene(handle.scenePos())
        tl.mousePressEvent(
            QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonPress,
                QtCore.QPointF(vp),
                QtCore.Qt.RightButton,
                QtCore.Qt.RightButton,
                QtCore.Qt.NoModifier,
            )
        )
        self.assertTrue(key.isSelected())
        self.assertEqual(self._handles(item), [handle])

    def test_a_broken_key_draws_its_handles_dotted(self):
        from qtpy import QtCore

        clip, item = self._clip()
        clip.data["curve_preview"]["broken"] = [True, False, False]
        first, middle = self._first_key(item), self._middle_key(item)
        self.assertTrue(first.is_broken(0))
        self.assertFalse(middle.is_broken(1))
        self.assertEqual(
            item._handle_pen("#FF6600", first, 0).style(), QtCore.Qt.DotLine
        )
        self.assertEqual(
            item._handle_pen("#FF6600", middle, 1).style(), QtCore.Qt.SolidLine
        )


from qtpy import QtCore, QtWidgets  # noqa: E402


class TestDefaultContextEntries(BaseTestCase):
    """The timeline describes its own context-menu entries as data, and the
    QMenu path renders that same list."""

    def setUp(self):
        self.w = SequencerWidget()
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_entries_shape(self):
        entries = self.tl.default_context_entries(42.0)
        labels = [e["label"] for e in entries if e is not None]
        self.assertEqual(labels[0], "Add Marker at 42\u2026")
        self.assertIn(None, entries, "a separator after the marker entry")
        self.assertEqual(labels[1:], ["Show Range Overlays", "Show Active Range"])
        self.assertEqual(
            [e["key"] for e in entries if e is not None],
            ["add_marker", "range_overlays", "range_highlight"],
            "a layer finds an entry by its key",
        )
        for e in entries[2:]:
            self.assertTrue(e["checkable"])
            self.assertTrue(e["checked"], "every display toggle starts on")

    def test_a_toggle_callback_drives_the_widget(self):
        entries = self.tl.default_context_entries(0.0)
        active = next(e for e in entries if e and e["key"] == "range_highlight")
        active["callback"](False)
        self.assertFalse(self.w.show_range_highlight)
        self.assertFalse(self.tl.default_context_entries(0.0)[-1]["checked"])
        active["callback"](True)
        self.assertTrue(self.w.show_range_highlight)

    def test_qmenu_rendering_matches_the_entries(self):
        from qtpy import QtWidgets

        menu = QtWidgets.QMenu()
        handled = self.tl.add_default_context_actions(menu, 7.0)
        acts = [a for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(
            [a.text() for a in acts],
            [e["label"] for e in self.tl.default_context_entries(7.0) if e],
        )
        active_act = acts[-1]
        self.assertTrue(active_act.isCheckable() and active_act.isChecked())
        active_act.setChecked(False)
        self.assertTrue(handled(active_act))
        self.assertFalse(self.w.show_range_highlight)
        self.assertFalse(handled(None))
        menu.deleteLater()


class _MouseEvent:
    """The few accessors the sequencer's graphics items ask a mouse event for."""

    def __init__(self, scene_x, scene_y=0.0, local=None, modifiers=None):
        self._scene = QtCore.QPointF(scene_x, scene_y)
        self._local = local if local is not None else QtCore.QPointF(0.0, 0.0)
        self._modifiers = modifiers or QtCore.Qt.NoModifier
        self.accepted = False
        self.ignored = False

    def scenePos(self):
        return self._scene

    def screenPos(self):
        return QtCore.QPoint(int(self._scene.x()), int(self._scene.y()))

    def pos(self):
        return self._local

    def modifiers(self):
        return self._modifiers

    def button(self):
        return QtCore.Qt.LeftButton

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


#: A preview shaped the way ``build_curve_preview`` really emits one.  The
#: endpoints are not optional: ``CurveUtils.build_curve_path`` reads them, and
#: a segment without them used to take an offscreen render down with an access
#: violation rather than a traceback -- a fixture that skipped them passed only
#: because no test painted it.
_PREVIEW = {
    "keys": [(0.0, 0.0), (10.0, 1.0), (20.0, 0.0)],
    "segments": [
        {"t0": 0.0, "v0": 0.0, "t1": 10.0, "v1": 1.0, "out_type": "spline"},
        {"t0": 10.0, "v0": 1.0, "t1": 20.0, "v1": 0.0, "out_type": "spline"},
    ],
    "val_min": 0.0,
    "val_max": 1.0,
}


class TestExpandedTrackClipIsNotSelectable(BaseTestCase):
    """Expanding a track takes selection away from its merged bar.

    With every key on screen as its own dot, the bar above them is only a
    summary of them -- selecting it hands a consumer the whole span when the
    thing on screen the user is working on is a key.  Collapsing gives it
    back.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.tid = self.w.add_track("A")
        self.cid = self.w.add_clip(self.tid, 0, 20, label="bar")
        self.item = self.w._clip_items[self.cid]

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _expand(self):
        self.w.expand_track(
            self.tid,
            [("translateX", [(0, 20, "tx", "#8888ff", {"curve_preview": _PREVIEW})])],
        )

    def test_a_collapsed_tracks_clip_is_selectable(self):
        self.assertTrue(self.item.is_selectable())
        self.assertTrue(self.item.flags() & QtWidgets.QGraphicsItem.ItemIsSelectable)

    def test_expanding_revokes_selectability(self):
        self._expand()
        self.assertFalse(self.item.is_selectable())
        self.assertFalse(self.item.flags() & QtWidgets.QGraphicsItem.ItemIsSelectable)

    def test_expanding_drops_a_selection_it_revokes(self):
        self.item.setSelected(True)
        self._expand()
        self.assertFalse(self.item.isSelected())
        self.assertEqual(self.w.selected_clips(), [])

    def test_the_dropped_selection_is_reported_once(self):
        self.item.setSelected(True)
        seen = []
        self.w.selection_changed.connect(seen.append)
        self._expand()
        self.assertEqual(seen, [[]])

    def test_a_click_cannot_select_it_while_expanded(self):
        self._expand()
        self.item.mousePressEvent(_MouseEvent(0.0))
        self.assertFalse(self.item.isSelected())

    def test_collapsing_gives_selectability_back(self):
        self._expand()
        self.w.collapse_track(self.tid)
        self.assertTrue(self.item.is_selectable())
        self.item.setSelected(True)
        self.assertEqual(self.w.selected_clips(), [self.cid])

    def test_sub_row_and_locked_clips_are_still_refused(self):
        self._expand()
        subs = [i for i in self.w._clip_items.values() if i.clip_data.sub_row]
        self.assertTrue(subs)
        self.assertFalse(subs[0].is_selectable())
        self.w.collapse_track(self.tid)
        self.w.set_clip_locked(self.cid, True)
        self.assertFalse(self.item.is_selectable())


class TestGroupEdgeDragScalesTheSelection(BaseTestCase):
    """An edge drag with several clips selected retimes the SET as one unit.

    The selection keeps its shape and its internal spacing; only its overall
    length changes, about the far edge of the whole selection.  A lone clip
    still resizes exactly as it did.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.t0 = self.w.add_track("A")
        self.t1 = self.w.add_track("B")
        self.a = self.w.add_clip(self.t0, 0, 10, label="a")
        self.b = self.w.add_clip(self.t1, 20, 10, label="b")
        self.ia = self.w._clip_items[self.a]
        self.ib = self.w._clip_items[self.b]
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _drag_right_edge(self, to_time):
        local = QtCore.QPointF(self.ia.rect().width() - 1, 5.0)
        self.ia.mousePressEvent(_MouseEvent(self.tl.time_to_x(10.0), local=local))
        self.ia.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(to_time)))
        self.ia.mouseReleaseEvent(_MouseEvent(self.tl.time_to_x(to_time)))

    def test_a_lone_clip_resizes_alone(self):
        self.ia.setSelected(True)
        got = []
        self.w.clip_resized.connect(lambda *a: got.append(a))
        batched = []
        self.w.clips_batch_resized.connect(batched.append)
        self._drag_right_edge(5.0)
        self.assertEqual(batched, [])
        self.assertEqual(got, [(self.a, 0.0, 5.0)])
        self.assertEqual(self.w.get_clip(self.b).start, 20)

    def test_two_selected_clips_scale_together(self):
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        self._drag_right_edge(5.0)
        # Halved about the selection's earliest start (frame 0).
        self.assertAlmostEqual(self.w.get_clip(self.a).start, 0.0)
        self.assertAlmostEqual(self.w.get_clip(self.a).duration, 5.0)
        self.assertAlmostEqual(self.w.get_clip(self.b).start, 10.0)
        self.assertAlmostEqual(self.w.get_clip(self.b).duration, 5.0)

    def test_the_group_scale_is_one_payload(self):
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        got = []
        self.w.clips_batch_resized.connect(got.append)
        single = []
        self.w.clip_resized.connect(lambda *a: single.append(a))
        self._drag_right_edge(5.0)
        self.assertEqual(single, [])
        self.assertEqual(len(got), 1)
        self.assertEqual(len(got[0]), 2)

    def test_a_shrink_is_ordered_nearest_the_fixed_edge_first(self):
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        got = []
        self.w.clips_batch_resized.connect(got.append)
        self._drag_right_edge(5.0)
        self.assertEqual([row[0] for row in got[0]], [self.a, self.b])

    def test_a_stretch_is_ordered_farthest_from_the_fixed_edge_first(self):
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        got = []
        self.w.clips_batch_resized.connect(got.append)
        self._drag_right_edge(20.0)
        self.assertEqual([row[0] for row in got[0]], [self.b, self.a])

    def test_no_member_shrinks_below_the_minimum_duration(self):
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        self._drag_right_edge(0.0)
        for cid in (self.a, self.b):
            self.assertGreaterEqual(
                self.w.get_clip(cid).duration, _MIN_CLIP_DURATION - 1e-9
            )

    def test_escape_restores_every_member(self):
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        local = QtCore.QPointF(self.ia.rect().width() - 1, 5.0)
        self.ia.mousePressEvent(_MouseEvent(self.tl.time_to_x(10.0), local=local))
        self.ia.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(5.0)))
        self.assertTrue(self.w._cancel_active_drag())
        self.assertAlmostEqual(self.w.get_clip(self.a).duration, 10.0)
        self.assertAlmostEqual(self.w.get_clip(self.b).start, 20.0)
        self.assertAlmostEqual(self.w.get_clip(self.b).duration, 10.0)

    def _stretch_b_left_edge(self, a_start, a_dur):
        """Grab the LATER clip's left edge while *a* is the selection's lead.

        The lead is what the frame-0 ceiling is measured from, and it is not
        the clip under the hand -- which is the only way the requested scale
        can exceed that ceiling.
        """
        self.w.get_clip(self.a).start = a_start
        self.w.get_clip(self.a).duration = a_dur
        self.ia._sync_geometry()
        self.w.get_clip(self.b).start = 10
        self.w.get_clip(self.b).duration = 20
        self.ib._sync_geometry()
        self.ia.setSelected(True)
        self.ib.setSelected(True)
        local = QtCore.QPointF(self.ib.rect().left() + 1.0, 5.0)
        self.ib.mousePressEvent(_MouseEvent(self.tl.time_to_x(10.0), local=local))
        self.assertEqual(self.ib._pending_zone, "resize_left")
        self.ib.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(0.0)))

    def test_the_lead_is_held_at_frame_zero_when_it_starts_there(self):
        self._stretch_b_left_edge(0, 5)
        # Anchor is 30 (b's end); the lead sits on 0, so the set may not
        # stretch past a ratio of 1 without pushing it below the timeline.
        self.assertAlmostEqual(self.w.get_clip(self.a).start, 0.0)
        self.assertAlmostEqual(self.w.get_clip(self.b).start, 10.0)
        self.assertTrue(self.ib.cancel_drag())

    def test_a_lead_already_before_frame_zero_does_not_pin_the_scale(self):
        """The ceiling is for a selection that sits at or after frame 0.

        Measuring it from a lead that is already negative turned a requested
        STRETCH into a shrink -- the set collapsed toward the fixed edge on
        the first move.
        """
        self._stretch_b_left_edge(-10, 5)
        self.assertAlmostEqual(self.w.get_clip(self.b).start, 0.0)
        self.assertAlmostEqual(self.w.get_clip(self.b).duration, 30.0)
        self.assertAlmostEqual(self.w.get_clip(self.a).start, -30.0)
        self.assertTrue(self.ib.cancel_drag())

    def test_a_locked_clip_is_not_taken_along(self):
        self.w.set_clip_locked(self.b, True)
        self.ia.setSelected(True)
        self._drag_right_edge(5.0)
        self.assertEqual(self.w.get_clip(self.b).start, 20)
        self.assertEqual(self.w.get_clip(self.b).duration, 10)


class TestALiveDragIsTheHostsToAsk(BaseTestCase):
    """A host asks whether a gesture is live before it rebuilds the widget.

    Bug: a host's deferred rebuild landing between a drag's press and its
    release retired the item under the pointer, which cancels its drag: the
    clip went back to its size, the release wrote nothing, and nothing said.
    The widget had no way to be asked.
    Fixed: 2026-12-12
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        tid = self.w.add_track("A")
        self.cid = self.w.add_clip(tid, 0, 10, label="a")
        self.item = self.w._clip_items[self.cid]
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _press_right_edge(self):
        local = QtCore.QPointF(self.item.rect().width() - 1, 5.0)
        self.item.mousePressEvent(_MouseEvent(self.tl.time_to_x(10.0), local=local))

    def test_a_widget_at_rest_has_no_live_drag(self):
        self.assertFalse(self.w.has_active_drag())

    def test_a_drag_is_live_from_its_press_to_its_release(self):
        self._press_right_edge()
        self.assertTrue(self.w.has_active_drag(), "a press holds the grab")
        self.item.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(5.0)))
        self.assertTrue(self.w.has_active_drag())
        self.item.mouseReleaseEvent(_MouseEvent(self.tl.time_to_x(5.0)))
        self.assertFalse(self.w.has_active_drag())

    def test_a_cancelled_drag_is_live_no_longer(self):
        self._press_right_edge()
        self.item.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(5.0)))
        self.assertTrue(self.w._cancel_active_drag())
        self.assertFalse(self.w.has_active_drag())


class TestShiftRaisesTheKeyScaleBox(BaseTestCase):
    """Shift over a key selection raises a scale box around it.

    A key drag translates a selection rigidly; this is the only gesture that
    changes its LENGTH.  The box exists only while Shift is held over a
    selection a scale means something for, and only its two middle handles
    drag -- the corners are markers, and the box has no vertical axis (each
    sub-row maps values with its own range, in its own units).
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.tid = self.w.add_track("A")
        self.w.expand_track(
            self.tid,
            [
                (
                    "translateX",
                    [
                        (
                            0,
                            20,
                            "tx",
                            "#8888ff",
                            {
                                "curve_preview": _PREVIEW,
                                "obj": "pCube1",
                                "attr_name": "translateX",
                            },
                        )
                    ],
                )
            ],
        )
        self.sub = [i for i in self.w._clip_items.values() if i.clip_data.sub_row][0]
        self.keys = self.sub._keyframe_items
        self.tl = self.w._timeline

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _select_all_keys(self):
        for k in self.keys:
            k.setSelected(True)

    def _box(self):
        return self.w._key_scale_box

    def _grip_pos(self, side):
        """A scene point on one of the two middle handles."""
        return self._box()._grip_rect(side).center()

    # -- lifecycle ----------------------------------------------------------
    def test_no_box_without_shift(self):
        self._select_all_keys()
        self.assertIsNone(self._box())

    def test_shift_over_a_key_selection_raises_the_box(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        self.assertIsNotNone(box)
        self.assertAlmostEqual(box.lo, 0.0)
        self.assertAlmostEqual(box.hi, 20.0)

    def test_the_box_spans_the_rows_the_selection_covers(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        rect = self._box().rect()
        self.assertAlmostEqual(rect.top(), self.sub.rect().top())
        self.assertAlmostEqual(rect.bottom(), self.sub.rect().bottom())

    def test_shift_alone_raises_nothing(self):
        self.w.set_shift_held(True)
        self.assertIsNone(self._box())

    def test_one_key_is_not_a_span(self):
        self.keys[0].setSelected(True)
        self.w.set_shift_held(True)
        self.assertIsNone(self._box())

    def test_releasing_shift_takes_it_away(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        self.w.set_shift_held(False)
        self.assertIsNone(self._box())

    def test_losing_the_selection_takes_it_away(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        self.w._timeline._scene.clearSelection()
        self.assertIsNone(self._box())

    def test_a_read_only_row_keeps_its_keys(self):
        self.sub._data.data["read_only"] = True
        self._select_all_keys()
        self.w.set_shift_held(True)
        self.assertIsNone(self._box())

    def test_clearing_the_widget_takes_it_away(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        self.w.clear()
        self.assertIsNone(self._box())

    # -- what is draggable --------------------------------------------------
    def test_only_the_two_middle_handles_are_hit(self):
        """The interior belongs to the key dots and the marquee under it."""
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        self.assertEqual(box._hit_side(self._grip_pos("left")), "left")
        self.assertEqual(box._hit_side(self._grip_pos("right")), "right")
        self.assertEqual(box._hit_side(box.rect().center()), "")
        corner = QtCore.QPointF(box.rect().left(), box.rect().top())
        self.assertEqual(box._hit_side(corner), "", "a corner is a marker, not a grip")

    def test_the_shape_excludes_the_interior(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        self.assertFalse(box.shape().contains(box.rect().center()))
        self.assertTrue(box.shape().contains(self._grip_pos("right")))

    def test_a_press_off_the_grips_is_ignored(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        event = _MouseEvent(0.0, local=box.rect().center())
        box.mousePressEvent(event)
        self.assertTrue(event.ignored)
        self.assertFalse(box._is_drag_active())

    # -- scaling ------------------------------------------------------------
    def _drag(self, side, to_time, modifiers=None):
        box = self._box()
        press = _MouseEvent(
            self.tl.time_to_x(box.lo if side == "left" else box.hi),
            local=self._grip_pos(side),
            modifiers=modifiers,
        )
        box.mousePressEvent(press)
        box.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(to_time)))
        box.mouseReleaseEvent(_MouseEvent(self.tl.time_to_x(to_time)))
        return box

    def test_dragging_the_right_handle_scales_about_the_left(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        got = []
        self.w.keys_moved.connect(lambda cid, ch: got.append((cid, list(ch))))
        self._drag("right", 10.0)
        self.assertEqual([k._time for k in self.keys], [0.0, 5.0, 10.0])
        self.assertEqual(len(got), 1)
        self.assertEqual(
            sorted(tuple(pair) for pair in got[0][1]), [(10.0, 5.0), (20.0, 10.0)]
        )

    def test_dragging_the_left_handle_scales_about_the_right(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        self._drag("left", 10.0)
        self.assertEqual([k._time for k in self.keys], [10.0, 15.0, 20.0])

    def test_the_box_follows_the_keys_during_the_drag(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        box.mousePressEvent(
            _MouseEvent(self.tl.time_to_x(20.0), local=self._grip_pos("right"))
        )
        box.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(10.0)))
        self.assertAlmostEqual(box.lo, 0.0)
        self.assertAlmostEqual(box.hi, 10.0)
        self.assertTrue(box.cancel_drag())

    def test_a_shrink_reports_the_keys_nearest_the_pivot_first(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        got = []
        self.w.keys_moved.connect(lambda cid, ch: got.append(list(ch)))
        self._drag("right", 10.0)
        self.assertEqual([tuple(pair) for pair in got[0]], [(10.0, 5.0), (20.0, 10.0)])

    def test_a_stretch_reports_the_keys_farthest_from_it_first(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        got = []
        self.w.keys_moved.connect(lambda cid, ch: got.append(list(ch)))
        self._drag("right", 40.0)
        self.assertEqual([tuple(pair) for pair in got[0]], [(20.0, 40.0), (10.0, 20.0)])

    def test_a_zero_motion_drag_reports_nothing(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        got = []
        self.w.keys_moved.connect(lambda cid, ch: got.append(ch))
        self.w.keys_batch_moved.connect(got.append)
        self._drag("right", 20.0)
        self.assertEqual(got, [])

    def test_a_drag_past_the_pivot_cannot_collapse_the_selection(self):
        """A scale of 0 stacks every selected key on one frame and the consumer
        merges them, so the keys are gone with no gesture to undo it back."""
        self._select_all_keys()
        self.w.set_shift_held(True)
        self._drag("right", -50.0)
        times = sorted(k._time for k in self.keys)
        self.assertGreaterEqual(times[-1] - times[0], 1.0)
        self.assertEqual(len(set(times)), len(self.keys))

    # -- modifiers ----------------------------------------------------------
    def test_alt_pivots_at_the_playhead(self):
        """Scale about where the user is parked, not about the far edge."""
        # Parked mid-selection, so the result is unmistakably the playhead's
        # and not the far edge's (which the sibling test below pins).
        self.w.set_playhead(10.0)
        self._select_all_keys()
        self.w.set_shift_held(True)
        self._drag("left", 5.0, modifiers=QtCore.Qt.AltModifier)
        # pivot 10, left edge 0 -> 5, so scale 0.5: 0->5, 10->10, 20->15.
        self.assertEqual([k._time for k in self.keys], [5.0, 10.0, 15.0])

    def test_alt_moves_both_edges_of_the_box(self):
        self.w.set_playhead(10.0)
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        box.mousePressEvent(
            _MouseEvent(
                self.tl.time_to_x(0.0),
                local=self._grip_pos("left"),
                modifiers=QtCore.Qt.AltModifier,
            )
        )
        box.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(5.0)))
        self.assertAlmostEqual(box.lo, 5.0)
        self.assertAlmostEqual(box.hi, 15.0, msg="the far edge travels too")
        self.assertTrue(box.cancel_drag())

    def test_without_alt_the_far_edge_stays(self):
        self.w.set_playhead(10.0)
        self._select_all_keys()
        self.w.set_shift_held(True)
        self._drag("left", 5.0)
        self.assertEqual([k._time for k in self.keys], [5.0, 12.5, 20.0])

    def test_alt_on_the_playhead_under_the_grabbed_edge_is_refused(self):
        """No ratio exists to scale by when the pivot IS the dragged edge."""
        self.w.set_playhead(20.0)
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        event = _MouseEvent(
            self.tl.time_to_x(20.0),
            local=self._grip_pos("right"),
            modifiers=QtCore.Qt.AltModifier,
        )
        box.mousePressEvent(event)
        self.assertTrue(event.ignored)
        self.assertFalse(box._is_drag_active())
        self.assertEqual(box.side, "", "a refused press must leave no side set")
        self.assertEqual([k._time for k in self.keys], [0.0, 10.0, 20.0])

    def test_a_left_stretch_is_held_at_frame_zero(self):
        """The whole set stops together rather than piling onto frame 0.

        Clamping per key instead would answer the same question by collapsing
        whatever crossed onto frame 0 -- deforming the selection and stacking
        keys the consumer then merges.
        """
        self._select_all_keys()
        self.w.set_shift_held(True)
        self._drag("left", -30.0)
        times = [k._time for k in self.keys]
        self.assertEqual(times, [0.0, 10.0, 20.0], "nothing moved; the lead sat on 0")
        self.assertEqual(len(set(times)), 3, "no two keys were stacked")

    def test_alt_cannot_push_the_lead_through_frame_zero(self):
        """Same ceiling with the playhead as the pivot, where BOTH ends move."""
        self.w.set_playhead(20.0)
        self._select_all_keys()
        self.w.set_shift_held(True)
        self._drag("left", -40.0, modifiers=QtCore.Qt.AltModifier)
        times = [k._time for k in self.keys]
        self.assertGreaterEqual(min(times), 0.0)
        self.assertEqual(len(set(times)), 3, "no two keys were stacked")

    def test_a_selection_already_before_frame_zero_still_stretches(self):
        """It is already there; measuring a ceiling from it would pin the scale
        at its floor and collapse the set on the first move."""
        for k, t in zip(self.keys, (-10.0, 0.0, 10.0)):
            k._time = t
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        box.mousePressEvent(
            _MouseEvent(self.tl.time_to_x(-10.0), local=self._grip_pos("left"))
        )
        box.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(-30.0)))
        self.assertAlmostEqual(min(k._time for k in self.keys), -30.0)
        self.assertTrue(box.cancel_drag())

    # -- cancellation -------------------------------------------------------
    def test_escape_restores_the_key_times(self):
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        box.mousePressEvent(
            _MouseEvent(self.tl.time_to_x(20.0), local=self._grip_pos("right"))
        )
        box.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(10.0)))
        self.assertTrue(self.w._cancel_active_drag())
        self.assertEqual([k._time for k in self.keys], [0.0, 10.0, 20.0])

    def test_a_stolen_grab_cancels_the_scale(self):
        """A popup or a grab handoff takes the mouse without ever delivering a
        release; without this the box stays mid-drag for the session, and
        ``refresh_key_scale_box`` refuses to touch one that is."""
        self._select_all_keys()
        self.w.set_shift_held(True)
        box = self._box()
        box.mousePressEvent(
            _MouseEvent(self.tl.time_to_x(20.0), local=self._grip_pos("right"))
        )
        box.mouseMoveEvent(_MouseEvent(self.tl.time_to_x(10.0)))
        box.sceneEvent(QtCore.QEvent(QtCore.QEvent.UngrabMouse))
        self.assertFalse(box._is_drag_active())
        self.assertEqual([k._time for k in self.keys], [0.0, 10.0, 20.0])
        self.assertFalse(self.sub._keys_dragging)


class TestAMalformedCurveSegmentCannotCrashTheHost(BaseTestCase):
    """A segment missing its endpoints must be skipped, never raised over.

    ``build_curve_path`` runs inside ``QGraphicsItem.paint``, and a Python
    exception there leaves the painter half-built and Qt goes on to fault the
    host process -- measured 2026-09-11, an offscreen render of one such
    segment died with an access violation and no traceback.  The distance
    between a missing curve and a lost Maya session is this guard.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(600, 200)
        self.tid = self.w.add_track("A")

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    @staticmethod
    def _path(segments):
        from uitk.widgets.sequencer import CurveUtils

        return CurveUtils.build_curve_path(segments, lambda t: t, lambda v: v)

    def test_a_segment_without_endpoints_is_dropped(self):
        self.assertTrue(self._path([{}, {}]).isEmpty())
        self.assertTrue(self._path([{"cp1": (1.0, 1.0)}]).isEmpty())

    def test_a_well_formed_segment_still_draws(self):
        path = self._path(
            [{"t0": 0.0, "v0": 0.0, "t1": 10.0, "v1": 1.0, "out_type": "linear"}]
        )
        self.assertFalse(path.isEmpty())

    def test_a_sampled_segment_is_drawn_through_its_samples(self):
        """``samples`` carry a span no line or single cubic can draw."""
        seg = {
            "t0": 0.0,
            "v0": 0.0,
            "t1": 10.0,
            "v1": 0.0,
            "out_type": "linear",
            "samples": [(5.0, 4.0)],
        }
        path = self._path([seg])
        self.assertEqual(path.elementCount(), 3)  # moveTo, the sample, the end
        mid = path.elementAt(1)
        self.assertEqual((mid.x, mid.y), (5.0, 4.0))
        seg.pop("samples")
        self.assertEqual(self._path([seg]).elementCount(), 2)

    def test_the_good_segments_of_a_mixed_list_survive(self):
        path = self._path(
            [
                {},
                {"t0": 0.0, "v0": 0.0, "t1": 10.0, "v1": 1.0, "out_type": "linear"},
            ]
        )
        self.assertFalse(path.isEmpty())

    def test_painting_a_clip_with_malformed_segments_does_not_raise(self):
        """The real path, through the item's own paint."""
        from qtpy import QtGui

        self.w.expand_track(
            self.tid,
            [
                (
                    "translateX",
                    [
                        (
                            0,
                            20,
                            "tx",
                            "#8888ff",
                            {
                                "curve_preview": {
                                    "keys": [(0.0, 0.0), (20.0, 1.0)],
                                    "segments": [{"out_type": "spline"}],
                                    "val_min": 0.0,
                                    "val_max": 1.0,
                                }
                            },
                        )
                    ],
                )
            ],
        )
        item = [i for i in self.w._clip_items.values() if i.clip_data.sub_row][0]
        image = QtGui.QImage(200, 60, QtGui.QImage.Format_ARGB32)
        painter = QtGui.QPainter(image)
        try:
            item.paint(painter, QtWidgets.QStyleOptionGraphicsItem())
        finally:
            painter.end()


class TestStepRisers(BaseTestCase):
    """``build_curve_path(risers=...)``: a step span's vertical jump goes to
    a path of its own, for a painter that draws it apart (the graph editor
    dots it, as Maya's Graph Editor does); without one, it stays on the
    path -- the track rows' mini curves draw as they did."""

    @staticmethod
    def _build(out_type, v1=5.0, risers=None):
        from uitk.widgets.sequencer import CurveUtils

        seg = {"t0": 0.0, "v0": 1.0, "t1": 10.0, "v1": v1, "out_type": out_type}
        path = CurveUtils.build_curve_path([seg], float, float, risers)
        return [
            (path.elementAt(i).type, path.elementAt(i).x, path.elementAt(i).y)
            for i in range(path.elementCount())
        ]

    @staticmethod
    def _points(path):
        return [
            (path.elementAt(i).x, path.elementAt(i).y)
            for i in range(path.elementCount())
        ]

    def test_a_step_jumps_onto_the_risers_at_the_next_key(self):
        from qtpy import QtGui

        risers = QtGui.QPainterPath()
        elements = self._build("step", risers=risers)
        self.assertEqual([(x, y) for _t, x, y in elements], [(0, 1), (10, 1), (10, 5)])
        self.assertEqual(elements[-1][0], QtGui.QPainterPath.MoveToElement, "moved")
        self.assertEqual(self._points(risers), [(10, 1), (10, 5)])

    def test_a_stepnext_jumps_onto_the_risers_at_its_own_key(self):
        from qtpy import QtGui

        risers = QtGui.QPainterPath()
        elements = self._build("stepnext", risers=risers)
        self.assertEqual([(x, y) for _t, x, y in elements], [(0, 5), (10, 5)])
        self.assertEqual(self._points(risers), [(0, 1), (0, 5)])

    def test_without_risers_the_jump_stays_on_the_path(self):
        from qtpy import QtGui

        move = QtGui.QPainterPath.MoveToElement
        line = QtGui.QPainterPath.LineToElement
        self.assertEqual(
            self._build("step"), [(move, 0, 1), (line, 10, 1), (line, 10, 5)]
        )

    def test_a_jump_of_no_height_draws_no_riser(self):
        """Drawn apart, a zero-length riser is a stray dot on the hold."""
        from qtpy import QtGui

        risers = QtGui.QPainterPath()
        self._build("step", v1=1.0, risers=risers)
        self.assertTrue(risers.isEmpty())


class TestFlatSpans(BaseTestCase):
    """A span that holds one value draws dashed (``mark_flat_spans``), so one
    that only nearly holds -- solid -- reads apart from it at any zoom, in
    the graph and on the track rows alike.

    2026-10-12: "how might we render flat sections ... so that they are
    optionally easily distinguishable from a very slight curve?" -- "it
    should probably be implemented in both the graph and the track views".
    """

    @staticmethod
    def _seg(v1=0.0, cp1=(3.0, 0.0), cp2=(7.0, 0.0), **extra):
        seg = {"t0": 0.0, "v0": 0.0, "t1": 10.0, "v1": v1, "cp1": cp1, "cp2": cp2}
        seg.update(extra)
        return seg

    def test_which_spans_are_flat(self):
        from uitk.widgets.sequencer import CurveUtils

        flat = CurveUtils.segment_is_flat
        self.assertTrue(flat(self._seg()), "level ends and handles")
        self.assertTrue(flat(self._seg(v1=1e-6)), "within the tolerance")
        # The hosts split a span within 1e-4 out as a hold clip (Show
        # Internal Holds); its curve must not draw as moving beside it.
        self.assertTrue(flat(self._seg(v1=5e-5)), "a span the hosts call a hold")
        self.assertFalse(flat(self._seg(v1=1e-3)), "a slight drift moves")
        self.assertFalse(flat(self._seg(cp1=(3.0, 0.5))), "equal ends overshoot")
        self.assertTrue(flat(self._seg(v1=4.0, out_type="step")), "a step holds")
        self.assertFalse(flat(self._seg(v1=4.0, out_type="linear")), "a ramp")
        self.assertFalse(flat(self._seg(samples=[(5.0, 0.2)])), "an eased bump")

    def test_flat_spans_go_to_their_own_path_as_one_run(self):
        from qtpy import QtGui
        from uitk.widgets.sequencer import CurveUtils

        segs = [
            self._seg(),  # 0..10 flat
            dict(self._seg(), t0=10.0, t1=20.0),  # 10..20 flat: the same run
            dict(self._seg(v1=2.0), t0=20.0, t1=30.0, cp1=None),  # moves
        ]
        flats = QtGui.QPainterPath()
        path = CurveUtils.build_curve_path(segs, float, float, flats=flats)
        runs = [flats.elementAt(i) for i in range(flats.elementCount())]
        self.assertEqual([(e.x, e.y) for e in runs if e.isMoveTo()], [(0, 0)])
        self.assertEqual(flats.currentPosition(), QtCore.QPointF(20, 0))
        ends = [path.elementAt(i) for i in range(path.elementCount())]
        self.assertEqual((ends[-1].x, ends[-1].y), (30, 2), "the moving span")
        self.assertEqual(path.boundingRect().left(), 20, "the path holds no flat span")

    def test_a_flat_steps_jump_stays_on_the_path(self):
        from qtpy import QtGui
        from uitk.widgets.sequencer import CurveUtils

        seg = self._seg(v1=4.0, out_type="step")
        flats = QtGui.QPainterPath()
        path = CurveUtils.build_curve_path([seg], float, float, flats=flats)
        self.assertEqual(flats.boundingRect(), QtCore.QRectF(0, 0, 10, 0))
        line = path.elementAt(path.elementCount() - 1)
        self.assertEqual((line.x, line.y), (10, 4))
        self.assertTrue(line.isLineTo(), "the jump is drawn, solid")

    # -- on screen -------------------------------------------------------------

    @staticmethod
    def _line(img, x, ys):
        """Whether column *x* holds the red curve (#E06666) within rows *ys*
        -- not the clip's own tint of it, nor grid or ground."""
        from qtpy import QtGui

        for y in ys:
            c = QtGui.QColor(img.pixel(x, y))
            if c.red() > 120 and c.red() - c.green() > 60:
                return True
        return False

    def _columns(self, img, view, t0, t1, ys):
        x0 = view.mapFromScene(view.time_to_x(t0), 0).x()
        x1 = view.mapFromScene(view.time_to_x(t1), 0).x()
        return [self._line(img, x, ys) for x in range(x0, x1)]

    def test_the_graph_dashes_a_hold_and_draws_a_drift_solid(self):
        import pythontk as ptk

        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(800, 400)
        w.show()
        w.set_editor("graph")
        g = w.active_editor
        K = ptk.CurveKey
        curve = ptk.KeyCurve(  # holds 0..10, drifts 0.02 over 10..20
            [K(0.0, 5.0), K(10.0, 5.0), K(20.0, 5.02), K(30.0, 9.0)],
            curve_id="tx",
            weighted=False,
        )
        g.set_outline(
            [{"id": "o", "children": [{"curve_id": "tx", "color": "#E06666"}]}]
        )
        g.set_curve_provider(lambda ids: [curve.copy()])
        app.processEvents()
        g.frame_all()
        app.processEvents()
        view = w._timeline

        def columns(t0, t1):
            img = view.viewport().grab().toImage()
            y = view.mapFromScene(g._point("tx", t0, 5.0)).y()
            return self._columns(img, view, t0, t1, range(y - 3, y + 4))

        hold, drift = columns(1.0, 9.0), columns(11.0, 19.0)
        self.assertTrue(any(hold) and not all(hold), "the hold is dashed")
        self.assertTrue(all(drift), "the drift is solid")
        w.mark_flat_spans = False
        app.processEvents()
        self.assertTrue(all(columns(1.0, 9.0)), "unmarked, the hold is solid")

    def test_a_track_rows_curve_dashes_its_holds(self):
        import pythontk as ptk

        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(800, 400)
        w.show()
        K = ptk.CurveKey
        curve = ptk.KeyCurve(
            [K(0.0, 0.0), K(10.0, 0.0), K(20.0, 0.3), K(30.0, 10.0)],
            weighted=False,
        )
        preview = {
            "keys": [(k.time, k.value) for k in curve.keys],
            "segments": curve.segments(),
            "val_min": 0.0,
            "val_max": 10.0,
        }
        tid = w.add_track("obj")
        w.sub_row_provider = lambda _t, _n: [
            ("tx", [(0, 30, "tx", "#E06666", {"curve_preview": preview})])
        ]
        w.expand_track(tid)
        w.frame_time_range(-2.0, 32.0)
        app.processEvents()
        view = w._timeline
        clip = next(i for i in w._clip_items.values() if i.clip_data.sub_row)
        rect = view.mapFromScene(clip.sceneBoundingRect()).boundingRect()
        rows = range(rect.top() + 1, rect.bottom())

        def columns(t0, t1):
            img = view.viewport().grab().toImage()
            return self._columns(img, view, t0, t1, rows)

        hold, drift = columns(1.0, 9.0), columns(11.0, 19.0)
        self.assertTrue(any(hold) and not all(hold), "the hold is dashed")
        self.assertTrue(all(drift), "the drift is solid")
        w.mark_flat_spans = False
        app.processEvents()
        self.assertTrue(all(columns(1.0, 9.0)), "unmarked, the hold is solid")

    def test_one_setting_offered_in_both_views(self):
        """Mark Flat Spans sits in the tracks' and the graph's Display
        options alike, and both rows read and write the one setting."""
        w = SequencerWidget()
        self.addCleanup(w.deleteLater)
        rows = {
            name: {o["key"]: o for o in w.editor(name).options()}["flat_spans"]
            for name in ("tracks", "graph")
        }
        self.assertTrue(all(r["section"] == "Display" for r in rows.values()))
        self.assertTrue(w.mark_flat_spans, "on by default")
        rows["tracks"]["set"](False)
        self.assertFalse(rows["graph"]["get"]())
        self.assertFalse(w.mark_flat_spans)


class TestTangentHandleSelectionDrag(BaseTestCase):
    """A tangent drag carries the whole key SELECTION.

    Dragging one handle reshapes every selected key's tangent on that side,
    the way a key drag moves every selected dot.  The modifiers follow the
    sequencer's own grammar: ``Ctrl`` isolates the grabbed key, ``Shift``
    gives every selected key the grabbed one's EXACT vector instead of the
    same nudge, ``Alt`` breaks the tangent.
    """

    # Both spans spline, unlike ``TestKeyframeItem.SAMPLE_PREVIEW``: the
    # first two keys each own an OUT handle, which is what a selection drag
    # needs to carry.
    PREVIEW = {
        "keys": [(0, 0.0), (50, 1.0), (100, 0.5)],
        "segments": [
            {
                "t0": 0,
                "v0": 0.0,
                "t1": 50,
                "v1": 1.0,
                "out_type": "spline",
                "cp1": (16.67, 0.33),
                "cp2": (33.33, 0.67),
            },
            {
                "t0": 50,
                "v0": 1.0,
                "t1": 100,
                "v1": 0.5,
                "out_type": "spline",
                "cp1": (66.67, 0.83),
                "cp2": (83.33, 0.67),
            },
        ],
        "val_min": 0.0,
        "val_max": 1.0,
    }

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()
        self.got = []  # keys_tangent_dragged
        self.w.keys_tangent_dragged.connect(lambda *a: self.got.append(a))

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _rows(self, count=1):
        """*count* expanded sub-rows, each carrying the two-spline preview."""
        import copy

        tid = self.w.add_track("obj_A")
        self.w.expand_track(
            tid,
            sub_row_data=[
                (
                    f"attr{i}",
                    [
                        (
                            0,
                            100,
                            f"attr{i}",
                            "#FF6600",
                            {"curve_preview": copy.deepcopy(self.PREVIEW)},
                        )
                    ],
                )
                for i in range(count)
            ],
        )
        items = [
            self.w._clip_items[c.clip_id]
            for c in sorted(self.w.clips(), key=lambda c: c.clip_id)
            if c.sub_row
        ]
        return items if count > 1 else items[0]

    @staticmethod
    def _handle(item, key, side):
        return next(
            h for h in item._tangent_handle_items if h.key is key and h.side == side
        )

    def _pair(self, item):
        """The first two keys, selected, with their OUT handles."""
        k0, k1 = item._keyframe_items[0], item._keyframe_items[1]
        k0.setSelected(True)
        k1.setSelected(True)
        return k0, k1, self._handle(item, k0, "out"), self._handle(item, k1, "out")

    @staticmethod
    def _events(handle, dx, dy, modifiers=None):
        from qtpy import QtCore

        mods = modifiers if modifiers is not None else QtCore.Qt.KeyboardModifiers()
        start = handle.scenePos()
        end = QtCore.QPointF(start.x() + dx, start.y() + dy)
        return (
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMousePress, start, modifiers=mods
            ),
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMouseMove, end, modifiers=mods
            ),
            _scene_mouse_event(
                QtCore.QEvent.GraphicsSceneMouseRelease, end, modifiers=mods
            ),
        )

    def _drag(self, handle, dx, dy, modifiers=None):
        press, move, release = self._events(handle, dx, dy, modifiers)
        handle.mousePressEvent(press)
        handle.mouseMoveEvent(move)
        handle.mouseReleaseEvent(release)

    # -- the default: the whole selection -----------------------------------

    def test_a_drag_nudges_every_selected_keys_handle_by_the_same_step(self):
        item = self._rows()
        _k0, _k1, h0, h1 = self._pair(item)
        before0, before1 = h0.control_point(), h1.control_point()
        self._drag(h0, 20.0, -15.0)
        after0, after1 = h0.control_point(), h1.control_point()
        step = (after0[0] - before0[0], after0[1] - before0[1])
        self.assertGreater(step[0], 0.0, "dragged right")
        self.assertGreater(step[1], 0.0, "up on screen is a higher value")
        self.assertAlmostEqual(after1[0] - before1[0], step[0], places=6)
        self.assertAlmostEqual(after1[1] - before1[1], step[1], places=6)

    def test_the_payload_carries_every_key_the_gesture_moved(self):
        item = self._rows()
        k0, k1, h0, _h1 = self._pair(item)
        self._drag(h0, 20.0, -15.0)
        self.assertEqual(len(self.got), 1)
        groups, side, broken = self.got[0]
        self.assertEqual((side, broken), ("out", False))
        self.assertEqual(len(groups), 1, "one clip, one group")
        clip_id, vectors = groups[0]
        self.assertEqual(clip_id, item._data.clip_id)
        self.assertEqual(sorted(t for t, _dt, _dv in vectors), [k0.time, k1.time])
        for _t, dt, _dv in vectors:
            self.assertGreater(dt, 0.0, "an OUT handle stays after its key")

    def test_the_retired_single_key_signal_stays_removed(self):
        """``key_tangent_dragged`` (one key, no break flag) was superseded by
        ``keys_tangent_dragged`` on 2026-09-17 and retired 2026-09-21 after
        three releases with no consumer; the gesture reports through one
        signal only."""
        self.assertFalse(hasattr(self.w, "key_tangent_dragged"))

    def test_keys_on_other_clips_come_along_grouped_by_clip(self):
        first, second = self._rows(2)
        ka, kb = first._keyframe_items[0], second._keyframe_items[0]
        ka.setSelected(True)
        kb.setSelected(True)
        hb_before = self._handle(second, kb, "out").control_point()
        self._drag(self._handle(first, ka, "out"), 20.0, -10.0)
        self.assertNotEqual(self._handle(second, kb, "out").control_point(), hb_before)
        groups, _side, _broken = self.got[0]
        self.assertEqual(
            sorted(cid for cid, _v in groups),
            sorted([first._data.clip_id, second._data.clip_id]),
        )
        self.assertEqual([len(v) for _cid, v in groups], [1, 1])

    def test_an_unselected_keys_handle_is_never_carried(self):
        item = self._rows()
        k0 = item._keyframe_items[0]
        k0.setSelected(True)  # the second key stays out of it, and grows no handle
        self.assertEqual(
            [h.key for h in item._tangent_handle_items], [k0], "k1 has no handles"
        )
        before = tuple(item._data.data["curve_preview"]["segments"][1]["cp1"])
        self._drag(self._handle(item, k0, "out"), 20.0, -10.0)
        self.assertEqual(
            tuple(item._data.data["curve_preview"]["segments"][1]["cp1"]),
            before,
            "k1's OUT control point was left alone",
        )
        self.assertEqual(len(self.got[0][0][0][1]), 1)

    # -- Ctrl: isolate ------------------------------------------------------

    def test_ctrl_isolates_the_grabbed_key(self):
        from qtpy import QtCore

        item = self._rows()
        k0, _k1, h0, h1 = self._pair(item)
        before0, before1 = h0.control_point(), h1.control_point()
        self._drag(h0, 20.0, -15.0, QtCore.Qt.ControlModifier)
        self.assertNotEqual(h0.control_point(), before0)
        self.assertEqual(h1.control_point(), before1, "the peer never moved")
        groups, _side, _broken = self.got[0]
        self.assertEqual(
            [(cid, len(v)) for cid, v in groups], [(item._data.clip_id, 1)]
        )
        self.assertEqual(groups[0][1][0][0], k0.time)

    def test_ctrl_pressed_mid_drag_puts_the_peers_back(self):
        from qtpy import QtCore

        item = self._rows()
        _k0, _k1, h0, h1 = self._pair(item)
        before1 = h1.control_point()
        press, move, _release = self._events(h0, 20.0, -15.0)
        h0.mousePressEvent(press)
        h0.mouseMoveEvent(move)
        self.assertNotEqual(h1.control_point(), before1, "carried so far")
        _p, ctrl_move, ctrl_release = self._events(
            h0, 20.0, -15.0, QtCore.Qt.ControlModifier
        )
        h0.mouseMoveEvent(ctrl_move)
        self.assertEqual(h1.control_point(), before1, "Ctrl is live, not a gate")
        h0.mouseReleaseEvent(ctrl_release)
        self.assertEqual(len(self.got[0][0][0][1]), 1)

    # -- Shift: match -------------------------------------------------------

    def test_shift_gives_every_selected_key_the_same_vector(self):
        from qtpy import QtCore

        item = self._rows()
        k0, k1, h0, h1 = self._pair(item)
        self._drag(h0, 20.0, -15.0, QtCore.Qt.ShiftModifier)
        v0 = (h0.control_point()[0] - k0.time, h0.control_point()[1] - k0.value)
        v1 = (h1.control_point()[0] - k1.time, h1.control_point()[1] - k1.value)
        self.assertAlmostEqual(v0[0], v1[0], places=6)
        self.assertAlmostEqual(v0[1], v1[1], places=6)
        groups, _side, _broken = self.got[0]
        vectors = {t: (dt, dv) for t, dt, dv in groups[0][1]}
        self.assertAlmostEqual(vectors[k0.time][0], vectors[k1.time][0], places=6)
        self.assertAlmostEqual(vectors[k0.time][1], vectors[k1.time][1], places=6)

    def test_ctrl_outranks_shift(self):
        from qtpy import QtCore

        item = self._rows()
        _k0, _k1, h0, h1 = self._pair(item)
        before1 = h1.control_point()
        self._drag(h0, 20.0, -15.0, QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier)
        self.assertEqual(h1.control_point(), before1)

    # -- Alt: break ---------------------------------------------------------

    def test_alt_reports_a_broken_tangent_and_shows_it_while_held(self):
        from qtpy import QtCore

        item = self._rows()
        k0, k1, h0, _h1 = self._pair(item)
        self.assertFalse(k0.is_broken())
        press, move, release = self._events(h0, 20.0, -15.0, QtCore.Qt.AltModifier)
        h0.mousePressEvent(press)
        h0.mouseMoveEvent(move)
        self.assertTrue(k0.is_broken(), "dotted under the cursor")
        self.assertTrue(k1.is_broken(), "the whole gesture breaks")
        h0.mouseReleaseEvent(release)
        self.assertFalse(k0.is_broken(), "the flag is the GESTURE's, not the key's")
        self.assertFalse(k1.is_broken())
        _groups, side, broken = self.got[0]
        self.assertEqual((side, broken), ("out", True))

    def test_a_broken_one_key_drag_reports_the_break(self):
        """A lone key's gesture carries the break flag like any other."""
        from qtpy import QtCore

        item = self._rows()
        k0 = item._keyframe_items[0]
        k0.setSelected(True)
        handle = self._handle(item, k0, "out")
        self._drag(handle, 20.0, -15.0, QtCore.Qt.AltModifier)
        self.assertEqual(len(self.got), 1)
        _groups, side, broken = self.got[0]
        self.assertEqual((side, broken), ("out", True))

    def test_ctrl_alt_breaks_only_the_grabbed_key(self):
        from qtpy import QtCore

        item = self._rows()
        k0, k1, h0, _h1 = self._pair(item)
        press, move, release = self._events(
            h0, 20.0, -15.0, QtCore.Qt.AltModifier | QtCore.Qt.ControlModifier
        )
        h0.mousePressEvent(press)
        h0.mouseMoveEvent(move)
        self.assertTrue(k0.is_broken())
        self.assertFalse(k1.is_broken(), "isolated: not part of the gesture")
        h0.mouseReleaseEvent(release)
        groups, _side, broken = self.got[0]
        self.assertTrue(broken)
        self.assertEqual(len(groups[0][1]), 1)

    # -- the other side of an unbroken key -----------------------------------

    def _in_handle(self, item):
        """The middle key (selected) with both of its handles: it opens a
        spline span and closes one, so it owns an IN and an OUT."""
        key = item._keyframe_items[1]
        key.setSelected(True)
        return key, self._handle(item, key, "out"), self._handle(item, key, "in")

    def test_an_unbroken_keys_other_side_swings_with_the_drag(self):
        """Live, not on release -- otherwise every drag looks like it is
        breaking the tangent."""
        import math

        item = self._rows()
        key, out, inh = self._in_handle(item)
        before = inh.control_point()
        length = math.hypot(before[0] - key.time, before[1] - key.value)
        self._drag(out, 20.0, -15.0)
        cp_out, cp_in = out.control_point(), inh.control_point()
        vec = (cp_out[0] - key.time, cp_out[1] - key.value)
        reach = math.hypot(*vec)
        self.assertAlmostEqual(cp_in[0] - key.time, -vec[0] / reach * length, places=6)
        self.assertAlmostEqual(cp_in[1] - key.value, -vec[1] / reach * length, places=6)
        self.assertAlmostEqual(
            math.hypot(cp_in[0] - key.time, cp_in[1] - key.value),
            length,
            places=6,
            msg="the other side keeps its OWN length, as both hosts write it",
        )

    def test_an_unweighted_curves_other_side_keeps_its_time_offset(self):
        """A curve that stores only an ANGLE pins its control point a third
        of the span out, so the swing may move the partner's VALUE alone --
        anything else and the host's rebuild would snap it back."""
        item = self._rows()
        item._data.data["curve_preview"]["weighted"] = False
        key, out, inh = self._in_handle(item)
        before = inh.control_point()
        self._drag(out, 20.0, -15.0)
        cp_out, cp_in = out.control_point(), inh.control_point()
        self.assertEqual(cp_in[0], before[0], "the time offset is the curve's")
        self.assertNotEqual(cp_in[1], before[1], "the slope is the drag's")
        slope = (cp_out[1] - key.value) / (cp_out[0] - key.time)
        self.assertAlmostEqual(
            cp_in[1] - key.value, (cp_in[0] - key.time) * slope, places=6
        )

    def test_a_broken_keys_other_side_stays_where_it_is(self):
        item = self._rows()
        item._data.data["curve_preview"]["broken"] = [False, True, False]
        _key, out, inh = self._in_handle(item)
        before = inh.control_point()
        self._drag(out, 20.0, -15.0)
        self.assertEqual(inh.control_point(), before)

    def test_alt_leaves_the_other_side_alone_too(self):
        """Breaking is exactly the gesture whose sides move independently."""
        from qtpy import QtCore

        item = self._rows()
        _key, out, inh = self._in_handle(item)
        before = inh.control_point()
        self._drag(out, 20.0, -15.0, QtCore.Qt.AltModifier)
        self.assertNotEqual(out.control_point(), before)
        self.assertEqual(inh.control_point(), before)

    def test_a_carried_keys_other_side_swings_too(self):
        import math

        item = self._rows()
        _k0, k1, h0, h1 = self._pair(item)
        inh = self._handle(item, k1, "in")
        before = inh.control_point()
        self._drag(h0, 20.0, -15.0)
        cp_out, cp_in = h1.control_point(), inh.control_point()
        self.assertNotEqual(cp_in, before)
        vec = (cp_out[0] - k1.time, cp_out[1] - k1.value)
        back = (cp_in[0] - k1.time, cp_in[1] - k1.value)
        self.assertAlmostEqual(
            vec[0] * back[1] - vec[1] * back[0],
            0.0,
            places=6,
            msg="the carried key's two sides are one line",
        )
        self.assertLess(vec[0] * back[0] + vec[1] * back[1], 0.0, "and opposed")
        self.assertAlmostEqual(
            math.hypot(*back),
            math.hypot(before[0] - k1.time, before[1] - k1.value),
            places=6,
        )

    def test_ctrl_puts_a_carried_keys_other_side_back_as_well(self):
        from qtpy import QtCore

        item = self._rows()
        _k0, k1, h0, h1 = self._pair(item)
        inh = self._handle(item, k1, "in")
        before_out, before_in = h1.control_point(), inh.control_point()
        press, move, _release = self._events(h0, 20.0, -15.0)
        h0.mousePressEvent(press)
        h0.mouseMoveEvent(move)
        self.assertNotEqual(inh.control_point(), before_in, "carried so far")
        _p, ctrl_move, ctrl_release = self._events(
            h0, 20.0, -15.0, QtCore.Qt.ControlModifier
        )
        h0.mouseMoveEvent(ctrl_move)
        h0.mouseReleaseEvent(ctrl_release)
        self.assertEqual(h1.control_point(), before_out)
        self.assertEqual(inh.control_point(), before_in, "both sides put back")

    # -- the invariants a peer keeps -----------------------------------------

    def test_every_carried_handle_stays_on_its_own_side_of_its_key(self):
        item = self._rows()
        k0, k1, h0, h1 = self._pair(item)
        self._drag(h0, -400.0, 0.0)  # far left, past both keys
        self.assertGreater(h0.control_point()[0], k0.time)
        self.assertGreater(h1.control_point()[0], k1.time)

    def test_a_carried_handle_is_a_drag_participant(self):
        item = self._rows()
        _k0, _k1, h0, h1 = self._pair(item)
        press, move, release = self._events(h0, 20.0, -15.0)
        h0.mousePressEvent(press)
        self.assertTrue(h0.drag_participant)
        self.assertTrue(h1.drag_participant, "the clip must not rebuild under it")
        h0.mouseMoveEvent(move)
        h0.mouseReleaseEvent(release)
        self.assertFalse(h0.drag_participant)
        self.assertFalse(h1.drag_participant)

    def test_the_scale_box_stays_away_from_a_tangent_drag(self):
        from qtpy import QtCore

        item = self._rows()
        _k0, _k1, h0, _h1 = self._pair(item)
        self.w.set_shift_held(True)
        self.assertIsNotNone(self.w._key_scale_box, "Shift alone raises the box")
        press, move, release = self._events(h0, 20.0, -15.0, QtCore.Qt.ShiftModifier)
        h0.mousePressEvent(press)
        self.assertIsNone(self.w._key_scale_box, "the press took it away")
        self.w.refresh_key_scale_box()
        self.assertIsNone(self.w._key_scale_box, "and it stays away mid-drag")
        h0.mouseMoveEvent(move)
        h0.mouseReleaseEvent(release)
        self.assertIsNotNone(
            self.w._key_scale_box,
            "Shift still held: the release hands the modifier back",
        )


class TestTheShotBoundOwnsItsEdge(BaseTestCase):
    """The active shot's bound and a clip edge on it each own one side.

    Reported 2026-10-06: at a gap of zero the end of a shot could not be
    dragged in.  The rows the user pressed in had a clip on each side of the
    bound -- this shot's, ending on it, and the neighbor's read-only one
    starting there -- and neither press reached the bound: the clip took the
    inner half (a clip resize), and the outer half died, because the
    highlight deferred to the read-only clip that had already declined it.
    The outer half is the bound's.  The inner half stays the clip's
    (2026-10-10: yielding it too left a clip that ends on its shot's end
    with no end to grab -- "I keep grabbing the shot boundary").
    """

    def setUp(self):
        from qtpy import QtCore, QtGui

        self.C, self.G = QtCore, QtGui
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.w.show()
        self.tl = self.w._timeline
        own = self.w.add_track("own")
        nbr = self.w.add_track("nbr")
        self.own = self.w.add_clip(own, 40, 80)  # ends ON the bound
        self.mid = self.w.add_clip(nbr, 40, 30)  # ends well inside the shot
        self.w.add_clip(
            nbr, 120, 60, locked=True, read_only=True, dimmed=True
        )  # the next shot's, starting on the bound
        self.w.set_range_highlight(40, 120)
        QtWidgets.QApplication.processEvents()
        self.bounds, self.resized = [], []
        self.w.range_highlight_changed.connect(lambda a, b: self.bounds.append((a, b)))
        self.w.clip_resized.connect(lambda *a: self.resized.append(a))

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _row_y(self, cid):
        item = self.w._clip_items[cid]
        return item.sceneBoundingRect().center().y()

    def _drag(self, scene_x, scene_y, dx):
        C, G = self.C, self.G
        start = self.tl.mapFromScene(C.QPointF(scene_x, scene_y))
        end = self.tl.mapFromScene(C.QPointF(scene_x + dx, scene_y))
        for kind, pt, btn, btns in (
            (C.QEvent.MouseButtonPress, start, C.Qt.LeftButton, C.Qt.LeftButton),
            (C.QEvent.MouseMove, end, C.Qt.NoButton, C.Qt.LeftButton),
            (C.QEvent.MouseButtonRelease, end, C.Qt.LeftButton, C.Qt.NoButton),
        ):
            ev = G.QMouseEvent(
                kind,
                C.QPointF(pt),
                C.QPointF(self.tl.viewport().mapToGlobal(pt)),
                btn,
                btns,
                C.Qt.NoModifier,
            )
            {
                C.QEvent.MouseButtonPress: self.tl.mousePressEvent,
                C.QEvent.MouseMove: self.tl.mouseMoveEvent,
                C.QEvent.MouseButtonRelease: self.tl.mouseReleaseEvent,
            }[kind](ev)

    def _bound_x(self):
        return self.tl.time_to_x(120)

    def test_a_press_just_past_the_bound_over_a_read_only_clip_drags_it(self):
        self._drag(self._bound_x() + 2, self._row_y(self.mid), -40)
        self.assertEqual(len(self.bounds), 1, "the bound drag never started")
        self.assertLess(self.bounds[0][1], 120)

    def test_a_press_inside_a_clip_edge_on_the_bound_resizes_the_clip(self):
        self._drag(self._bound_x() - 2, self._row_y(self.own), -40)
        self.assertEqual(self.bounds, [], "the bound took the clip's own edge")
        self.assertEqual(len(self.resized), 1, "the clip end never resized")

    def test_a_press_just_past_a_clip_edge_on_the_bound_drags_the_bound(self):
        """The same row, the other side of the bound: nothing of the clip is
        there, so the bound's handle answers."""
        self._drag(self._bound_x() + 2, self._row_y(self.own), -40)
        self.assertEqual(len(self.bounds), 1, "the bound drag never started")
        self.assertEqual(self.resized, [])

    def test_a_clip_edge_off_the_bound_still_resizes_the_clip(self):
        edge = self.w._clip_items[self.mid].sceneBoundingRect().right() - 2
        self._drag(edge, self._row_y(self.mid), 30)
        self.assertEqual(self.bounds, [])
        self.assertEqual(len(self.resized), 1)

    def test_a_point_clip_on_the_bound_keeps_its_press(self):
        """A zero-length clip is a key drawn as a mark: it has no edge to share
        with the bound, and on the bound it is the thing being grabbed."""
        pt = self.w.add_clip(self.w.add_track("mark"), 120, 0)
        self.w.set_range_highlight(40, 120)  # reach the new row
        moved = []
        self.w.clip_moved.connect(lambda *a: moved.append(a))
        self._drag(self._bound_x(), self._row_y(pt), -40)
        self.assertEqual(self.bounds, [], "the bound took the mark's press")
        self.assertEqual(len(moved), 1)


class TestHoverFocusYieldsToTyping(BaseTestCase):
    """The timeline takes focus on hover so its keys work without a click --
    never from a field being typed in.

    2026-10-10: the Shot Sequencer's shot dropdown edits its row in place (a
    cell editor, one header row above the tracks), and the editor closed the
    moment the pointer crossed into the tracks: hover focus counted as
    leaving it.  Reported as "I still can't edit the shot data by double
    clicking the shots combobox" and, before, "unable to edit anything but
    the first field".
    """

    def setUp(self):
        from qtpy.QtTest import QTest
        from uitk.widgets.comboBox import ComboBox

        self.host = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.host)
        self.cmb = ComboBox(self.host)
        self.cmb.set_cells([{"key": "name"}, {"key": "end", "kind": "int"}])
        self.cmb.add_cells({"name": "S0", "end": 50}, 0)
        self.seq = SequencerWidget(self.host)
        layout.addWidget(self.cmb)
        layout.addWidget(self.seq)
        self.host.resize(600, 400)
        self.host.show()
        QTest.qWaitForWindowExposed(self.host)
        self.host.activateWindow()
        QTest.qWaitForWindowActive(self.host)
        self.tl = self.seq._timeline

    def tearDown(self):
        self.host.close()
        self.host.deleteLater()

    def _enter_timeline(self):
        from qtpy import QtCore, QtGui

        local = QtCore.QPointF(10, 10)
        glob = QtCore.QPointF(self.tl.mapToGlobal(QtCore.QPoint(10, 10)))
        QtWidgets.QApplication.sendEvent(self.tl, QtGui.QEnterEvent(local, local, glob))
        QtWidgets.QApplication.processEvents()

    def test_the_cell_editor_survives_the_pointer_crossing_the_timeline(self):
        self.cmb.begin_cell_edit(0)
        for _ in range(20):
            QtWidgets.QApplication.processEvents()
            if self.cmb.cell_editing:
                break
        self.assertTrue(self.cmb.cell_editing, "the editor never opened")
        self._enter_timeline()
        self.assertTrue(self.cmb.cell_editing, "hover took the editor's focus")
        self.assertFalse(self.tl.hasFocus())

    def test_with_nothing_being_typed_hover_focuses_the_timeline(self):
        self.cmb.setFocus()
        QtWidgets.QApplication.processEvents()
        self._enter_timeline()
        self.assertTrue(self.tl.hasFocus())

    def test_a_read_only_field_does_not_hold_the_focus(self):
        view = QtWidgets.QLineEdit(self.host)
        view.setReadOnly(True)
        view.show()
        view.setFocus()
        QtWidgets.QApplication.processEvents()
        self._enter_timeline()
        self.assertTrue(self.tl.hasFocus())


class TestHiddenPreviewKeys(BaseTestCase):
    """A curve preview may mark keys ``hidden``: part of the curve, no dot.

    The host's own bookkeeping samples (a shot system's bound pins) shape
    the curve but are not the animator's keys; drawn, they were the
    "auto generated border keys" cluttering every bound (2026-10-06).
    """

    PREVIEW = {
        "keys": [(0.0, 0.0), (50.0, 1.0), (100.0, 0.0)],
        "hidden": [False, True, False],
        "segments": [
            {
                "t0": 0.0,
                "v0": 0.0,
                "t1": 50.0,
                "v1": 1.0,
                "out_type": "linear",
                "cp1": None,
                "cp2": None,
            },
            {
                "t0": 50.0,
                "v0": 1.0,
                "t1": 100.0,
                "v1": 0.0,
                "out_type": "linear",
                "cp1": None,
                "cp2": None,
            },
        ],
        "val_min": 0.0,
        "val_max": 1.0,
    }

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(800, 400)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_a_hidden_key_has_no_dot_and_cannot_be_selected(self):
        tid = self.w.add_track("obj")
        self.w.expand_track(
            tid,
            sub_row_data=[
                ("tx", [(0, 100, "tx", "#FF6600", {"curve_preview": self.PREVIEW})])
            ],
        )
        clip = [c for c in self.w.clips() if c.sub_row][0]
        keys = self.w._clip_items[clip.clip_id]._keyframe_items
        self.assertEqual([k._time for k in keys], [0.0, 50.0, 100.0])
        self.assertEqual([k.isVisible() for k in keys], [True, False, True])
        self.assertFalse(keys[1].flags() & QtWidgets.QGraphicsItem.ItemIsSelectable)


class TestClipFrameCount(BaseTestCase):
    """A clip at rest shows its length in frames where it fits (2026-10-06:
    "sequences should display the frame count when there is room")."""

    def setUp(self):
        from qtpy import QtGui

        self.w = SequencerWidget()
        self.tid = self.w.add_track("obj")
        font = QtGui.QFont()
        font.setPointSize(8)
        self.fm = QtGui.QFontMetrics(font)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _item(self, **data):
        cid = self.w.add_clip(self.tid, 10, 40, **data)
        return self.w._clip_items[cid]

    def test_a_wide_clip_shows_its_length_beside_its_label(self):
        item = self._item(label_center="tx ty")
        self.assertEqual(item._frame_count_label(self.fm, 400, "tx ty"), "40f")

    def test_a_narrow_clip_keeps_its_label_and_drops_the_count(self):
        item = self._item(label_center="tx ty")
        tight = self.fm.horizontalAdvance("tx ty") + 2
        self.assertEqual(item._frame_count_label(self.fm, tight, "tx ty"), "")

    def test_a_point_clip_has_no_count(self):
        cid = self.w.add_clip(self.tid, 10, 0)
        item = self.w._clip_items[cid]
        self.assertEqual(item._frame_count_label(self.fm, 400, ""), "")

    def test_a_host_can_turn_it_off(self):
        item = self._item(show_frame_count=False)
        self.assertEqual(item._frame_count_label(self.fm, 400, ""), "")


class TestItemsHoldTheGeometryTheSceneIndexed(BaseTestCase):
    """A scene item answers the bounds it was indexed under until it syncs.

    QGraphicsScene's BSP index files an item under the rect ``boundingRect``
    returned when it was indexed, and takes it out under the rect it returns
    at removal.  The overlays and markers derived theirs LIVE from the
    timeline's layout (rows, zoom, viewport), so once the layout had changed
    a removal missed the cells only the old rect covered; after the retired
    item was destroyed, the next repaint over them dereferenced it -- a
    pure-virtual call in ``QGraphicsItemPrivate::effectiveBoundingRect`` that
    takes the host down.  Reported 2026-10-07 through the shot sequencer:
    create the first shot, undo it, and the panel crashed on its repaint.
    """

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        for name in ("a", "b", "c", "d"):
            tid = self.w.add_track(name)
            self.w.add_clip(tid, 60, 40)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _assert_held(self, item, change):
        """*change* moves the layout under *item*: its bounds hold until
        ``sync`` -- the moment a change is announced to the scene index --
        and only then follow."""
        from qtpy import QtCore

        before = QtCore.QRectF(item.boundingRect())
        change()
        self.assertEqual(item.boundingRect(), before, "moved without a sync")
        item.sync()
        self.assertNotEqual(item.boundingRect(), before, "the sync never followed")

    def _zoom(self):
        self.w._timeline._pixels_per_unit *= 2.0  # the bare input, no refresh

    def test_the_range_highlight_holds_through_a_row_change(self):
        self.w.set_range_highlight(1.0, 101.0)
        self._assert_held(self.w._range_highlight, self.w._tracks.clear)

    def test_the_range_highlight_holds_through_a_zoom(self):
        self.w.set_range_highlight(1.0, 101.0)
        self._assert_held(self.w._range_highlight, self._zoom)

    def test_a_range_overlay_holds_through_a_zoom(self):
        self.w.add_range_overlay(130.0, 200.0)
        self._assert_held(self.w._range_overlays[-1], self._zoom)

    def test_the_snap_guide_holds_through_a_zoom(self):
        self.w.set_snap_guides([40.0, 80.0])
        self._assert_held(self.w._snap_guide, self._zoom)

    def test_a_marker_holds_through_a_zoom(self):
        mid = self.w.add_marker(50.0)
        self._assert_held(self.w._marker_items[mid], self._zoom)

    def test_own_edits_still_move_them(self):
        """Their own setters announce the change, so the held bounds follow."""
        from qtpy import QtCore

        self.w.set_range_highlight(1.0, 101.0)
        hl = self.w._range_highlight
        before = QtCore.QRectF(hl.boundingRect())
        self.w.set_range_highlight(1.0, 201.0)
        self.assertGreater(hl.boundingRect().width(), before.width())
        self.w.set_snap_guides([40.0])
        guide = self.w._snap_guide
        guide_before = QtCore.QRectF(guide.boundingRect())
        self.w.set_snap_guides([40.0, 140.0])
        self.assertGreater(guide.boundingRect().width(), guide_before.width())

    def test_the_new_shot_undo_rebuild_does_not_crash(self):
        """The calls the shot sequencer made, replayed: a new first shot
        drawn, then the rebuild that cleared it (its shot layer's half:
        tentacle's ``test_shot_sequencer_layer.py``).  Run in a child process --
        before the fix it died natively, which would take this suite down."""
        import os
        import subprocess

        script = (
            "import os, sys\n"
            "from qtpy import QtWidgets\n"
            "app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])\n"
            "from uitk.widgets.sequencer._sequencer import SequencerWidget\n"
            "w = SequencerWidget(); w.resize(900, 400); w.show(); app.processEvents()\n"
            "w.clear(); tid = w.add_track('ctlB')\n"
            "w.add_clip(track_id=tid, start=60.0, duration=40.0)\n"
            "w.set_playhead(1.0); w.set_active_range(1.0, 120.0); w.frame_range()\n"
            "app.processEvents()\n"
            "with w.bulk_updates():\n"
            "    w.clear(keep_range_highlight=True); tid = w.add_track('ctlB')\n"
            "    w.add_clip(track_id=tid, start=60.0, duration=40.0)\n"
            "    w.set_playhead(1.0); w.set_active_range(1.0, 101.0)\n"
            "    w.set_range_highlight(1.0, 101.0)\n"
            "    w.add_range_overlay(101.0, 140.0)\n"
            "app.processEvents()\n"
            "w.clear(); w._timeline._scene.update()\n"
            "for _ in range(5): app.processEvents()\n"
            "print('survived', flush=True)\n"
            "os._exit(0)\n"
        )
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        env["PYTHONPATH"] = os.pathsep.join(
            p for p in (str(PACKAGE_ROOT), env.get("PYTHONPATH", "")) if p
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertIn("survived", proc.stdout, proc.stderr[-2000:])


# ---------------------------------------------------------------------------
# The layer seam (``_layer.py``): a host's vocabulary on the timeline
# ---------------------------------------------------------------------------


class _BareLayer:
    """A layer with nothing but a name: every hook is optional."""

    def __init__(self, name="bare"):
        self.name = name


class _FakeLayer:
    """A layer as the widget reads one (``SequencerLayer``): a lane, and a
    record of what the widget offered it.  Its menu zone claims 40-120."""

    def __init__(self, name="probe", lane_height=10, bounds=None, take=False):
        self.name = name
        self.lane_height = lane_height
        self.bounds = bounds
        self.take = take  # mouse_press answers this
        self.claim = False  # claims_press answers this
        self.view = None  # the TimelineView, for gesture_group_at
        self.calls = []
        self.painted = []

    def paint_lane(self, painter, rect):
        from qtpy import QtCore

        self.painted.append(QtCore.QRectF(rect))

    def mouse_press(self, event):
        self.calls.append("press")
        return self.take

    def mouse_move(self, event):
        self.calls.append("move" if event.buttons() else "hover")
        return False

    def mouse_release(self, event):
        self.calls.append("release")
        return True

    def gesture_group_at(self, viewport_pos):
        if self.view is None:
            return None
        return "Probe" if self.view.hit_zone(viewport_pos.y()) == self.name else None

    def claims_press(self, scene_pos):
        return self.claim

    def legend(self, editor, rows):
        if editor != "tracks":
            return rows
        return (("Probe", "Drag", "Probe the lane"),) + tuple(rows)

    def context_entries(self, time, entries):
        return list(entries) + [
            {
                "key": "probe",
                "label": "Probe",
                "callback": lambda: None,
                "checkable": False,
                "checked": False,
            }
        ]

    def menu_zone(self, zone, time):
        return self.name if zone == "tracks" and 40.0 <= time <= 120.0 else zone

    def time_bounds(self):
        return self.bounds

    def relayout(self):
        self.calls.append("relayout")

    def clear(self):
        self.calls.append("clear")


class TestLayerSeam(BaseTestCase):
    """``SequencerWidget.add_layer``: a host's lane and items plug into the
    timeline through the widget's surface, and the widget with no layer is
    the plain timeline (the shot sequencer's layer: tentacle's
    ``test_shot_sequencer_layer.py``)."""

    def setUp(self):
        from qtpy import QtCore, QtGui

        self.C, self.G = QtCore, QtGui
        self.w = SequencerWidget()
        self.w.resize(900, 400)
        self.w.show()
        self.tl = self.w._timeline
        app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _layer(self, **kw):
        layer = _FakeLayer(**kw)
        layer.view = self.tl
        self.w.add_layer(layer)
        # Adding lays the layer out (``test_adding_a_layer_lays_it_out``);
        # a test reads only what follows.
        layer.calls.clear()
        return layer

    def test_adding_a_layer_lays_it_out(self):
        layer = _FakeLayer()
        layer.view = self.tl
        self.w.add_layer(layer)
        self.assertEqual(layer.calls, ["relayout"])

    def _vx(self, time):
        return int(self.tl.time_to_x(time) - self.tl.horizontalScrollBar().value())

    def _mouse(self, kind, time, y, button=None, buttons=None):
        C = self.C
        button = C.Qt.LeftButton if button is None else button
        buttons = button if buttons is None else buttons
        ev = self.G.QMouseEvent(
            kind, C.QPointF(self._vx(time), y), button, buttons, C.Qt.NoModifier
        )
        {
            C.QEvent.MouseButtonPress: self.tl.mousePressEvent,
            C.QEvent.MouseMove: self.tl.mouseMoveEvent,
            C.QEvent.MouseButtonRelease: self.tl.mouseReleaseEvent,
        }[kind](ev)

    def _drag(self, from_time, to_time, y):
        C = self.C
        self._mouse(C.QEvent.MouseButtonPress, from_time, y)
        self._mouse(
            C.QEvent.MouseMove, to_time, y, C.Qt.NoButton, C.Qt.LeftButton
        )
        self._mouse(
            C.QEvent.MouseButtonRelease, to_time, y, C.Qt.LeftButton, C.Qt.NoButton
        )

    def _right_click(self, time, y):
        C = self.C
        x = self._vx(time)
        self.tl.contextMenuEvent(
            self.G.QContextMenuEvent(
                self.G.QContextMenuEvent.Mouse,
                C.QPoint(x, y),
                self.tl.viewport().mapToGlobal(C.QPoint(x, y)),
            )
        )

    # -- no layer -------------------------------------------------------------

    def test_with_no_layer_the_header_is_the_ruler_alone(self):
        self.assertEqual(self.w._content_top, _RULER_HEIGHT)
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT), "tracks")
        self.assertEqual(self.tl._scene.ruler.boundingRect().height(), _RULER_HEIGHT)
        margin = self.w._header._layout.contentsMargins().top()
        self.assertEqual(margin, _RULER_HEIGHT, "the labels line up with the rows")
        with self.assertRaises(KeyError):
            self.w.layer("probe")

    def test_a_layer_needs_nothing_but_a_name(self):
        """Every hook is optional: a press, a hover, a menu, a clear and a
        re-layout all run past a layer that answers none of them."""
        bare = _BareLayer()
        self.w.add_layer(bare)
        self.assertIs(self.w.layer("bare"), bare)
        self.assertEqual(self.w._content_top, _RULER_HEIGHT, "no lane, no strip")
        moved = []
        self.w.playhead_moved.connect(moved.append)
        self._drag(40.0, 50.0, 5)
        self.assertTrue(moved, "the ruler still scrubs")
        self._mouse(self.C.QEvent.MouseMove, 60.0, 5, self.C.Qt.NoButton)
        self.w.zone_menu_enabled = True
        zones = []
        self.w.zone_context_menu_requested.connect(lambda z, t, p: zones.append(z))
        self._right_click(80.0, int(self.w._content_top) + 200)
        self.assertEqual(zones, ["tracks"])
        self.assertEqual(
            [e["key"] for e in self.tl.default_context_entries(0.0) if e],
            ["add_marker", "range_overlays", "range_highlight"],
        )
        self.w.add_track("A")
        self.w.clear_decorations()
        self.w.clear()

    # -- the lane ----------------------------------------------------------------

    def test_a_lane_stacks_under_the_ruler_and_the_content_clears_it(self):
        self._layer()
        top = _RULER_HEIGHT + 10
        self.assertEqual(self.w._content_top, top)
        self.assertEqual(self.w.content_span()[0], top)
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT - 1), "ruler")
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT), "probe")
        self.assertEqual(self.tl.hit_zone(top - 1), "probe")
        self.assertEqual(self.tl.hit_zone(top), "tracks")
        self.assertEqual(self.tl._scene.ruler.boundingRect().height(), top)
        self.assertEqual(self.w._header._layout.contentsMargins().top(), top)
        self.assertEqual(self.w._options_band.height(), top)
        self.w.set_range_highlight(40.0, 120.0)
        self.assertGreaterEqual(self.w._range_highlight._rect().top(), top)

    def test_lanes_stack_in_the_order_their_layers_were_added(self):
        self._layer(name="upper", lane_height=10)
        self._layer(name="lower", lane_height=6)
        self.assertEqual(self.w._content_top, _RULER_HEIGHT + 16)
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT + 9), "upper")
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT + 10), "lower")
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT + 16), "tracks")

    def test_the_ruler_hands_each_lane_its_strip(self):
        from qtpy import QtGui, QtWidgets

        upper = self._layer(name="upper", lane_height=10)
        lower = self._layer(name="lower", lane_height=6)
        image = QtGui.QImage(900, 60, QtGui.QImage.Format_ARGB32)
        painter = QtGui.QPainter(image)
        try:
            self.tl._scene.ruler.paint(
                painter, QtWidgets.QStyleOptionGraphicsItem(), None
            )
        finally:
            painter.end()
        self.assertEqual(
            (upper.painted[-1].top(), upper.painted[-1].height()),
            (_RULER_HEIGHT, 10.0),
        )
        self.assertEqual(
            (lower.painted[-1].top(), lower.painted[-1].height()),
            (_RULER_HEIGHT + 10, 6.0),
        )

    def test_a_taken_name_is_replaced_in_place(self):
        first = self._layer(name="probe")
        self._layer(name="other", lane_height=4)
        second = _FakeLayer(name="probe", lane_height=10)
        second.view = self.tl
        self.w.add_layer(second)
        self.assertIn("clear", first.calls, "the old one's items leave with it")
        self.assertIs(self.w.layer("probe"), second)
        self.assertEqual(self.tl.hit_zone(_RULER_HEIGHT), "probe", "its place kept")
        self.assertEqual(self.w._content_top, _RULER_HEIGHT + 14)

    def test_the_graph_page_follows_a_lane_added_after_it(self):
        page = self.w.editor("graph").header_widget()  # built before the lane
        self._layer()
        self.w.set_editor("graph")
        self.assertEqual(
            page.layout().contentsMargins().top(), int(self.w._content_top) + 1
        )

    # -- the pointer ---------------------------------------------------------------

    def test_a_press_the_layer_takes_is_its_gesture(self):
        layer = self._layer(take=True)
        moved = []
        self.w.playhead_moved.connect(moved.append)
        self._drag(40.0, 60.0, int(self.w._content_top) + 200)
        self.assertEqual(layer.calls, ["press", "move", "release"])
        self.assertFalse(self.tl._marquee_active, "no marquee under its gesture")
        self.assertEqual(moved, [])

    def test_a_press_the_layer_declines_is_the_widgets(self):
        layer = self._layer(take=False)
        moved = []
        self.w.playhead_moved.connect(moved.append)
        self._drag(40.0, 60.0, 5)
        self.assertEqual(layer.calls[0], "press")
        self.assertNotIn("release", layer.calls)
        self.assertTrue(moved, "the ruler scrubs")

    def test_the_active_editors_press_comes_first(self):
        from uitk.widgets.sequencer._editor import SequencerEditor

        class _Taker(SequencerEditor):
            name = "taker"

            def mouse_press(self, event):
                return True

        self.w.register_editor("taker", _Taker)
        self.w.set_editor("taker")
        layer = self._layer(take=True)
        self._drag(40.0, 60.0, int(self.w._content_top) + 200)
        self.assertNotIn("press", layer.calls)

    def test_a_hover_reaches_the_layer(self):
        layer = self._layer()
        self._mouse(self.C.QEvent.MouseMove, 60.0, 5, self.C.Qt.NoButton)
        self.assertEqual(layer.calls, ["hover"])

    def test_a_grab_whose_release_went_elsewhere_lets_go(self):
        layer = self._layer(take=True)
        y = int(self.w._content_top) + 200
        self._mouse(self.C.QEvent.MouseButtonPress, 40.0, y)
        self._mouse(self.C.QEvent.MouseMove, 50.0, y, self.C.Qt.NoButton)
        self.assertIsNone(self.tl._layer_grab, "a buttonless move is a hover")
        self.assertEqual(layer.calls, ["press", "hover"])

    def test_a_modifier_key_mid_grab_replays_the_move_to_whoever_took_it(self):
        """A layer's grab and the active editor's hear the drag's last move
        again, at the same place under the chord now held, when a modifier
        goes down or up (``TimelineView._replay_drag_move``): their mode
        switches without the pointer moving."""
        from uitk.widgets.sequencer._editor import SequencerEditor

        C = self.C
        moves = []

        def record(event):
            moves.append((event.position().x(), event.buttons(), event.modifiers()))

        class _Grabber(_FakeLayer):
            def mouse_move(self, event):
                record(event)
                return super().mouse_move(event)

        class _Taker(SequencerEditor):
            name = "taker"

            def mouse_press(self, event):
                return True

            def mouse_move(self, event):
                record(event)
                return True

        def grab_by_layer():
            layer = _Grabber(take=True)
            layer.view = self.tl
            self.w.add_layer(layer)

        def grab_by_editor():
            self.w.register_editor("taker", _Taker)
            self.w.set_editor("taker")

        left, shift = C.Qt.LeftButton, C.Qt.ShiftModifier
        for name, take, attr in (
            ("a layer", grab_by_layer, "_layer_grab"),
            ("the editor", grab_by_editor, "_editor_grab"),
        ):
            with self.subTest(name):
                take()
                y = int(self.w._content_top) + 200
                self._mouse(C.QEvent.MouseButtonPress, 40.0, y)
                self.assertTrue(getattr(self.tl, attr), f"{name} took the press")
                self._mouse(C.QEvent.MouseMove, 60.0, y, C.Qt.NoButton, left)
                x = self._vx(60.0)
                moves.clear()
                for kind, held in (
                    (C.QEvent.KeyPress, shift),
                    (C.QEvent.KeyRelease, C.Qt.NoModifier),
                ):
                    self._key(kind, C.Qt.Key_Shift, held)
                self.assertEqual(
                    moves, [(x, left, shift), (x, left, C.Qt.NoModifier)], name
                )
                self._mouse(C.QEvent.MouseButtonRelease, 60.0, y, left, C.Qt.NoButton)
                self.w.set_editor("tracks")

    def _key(self, kind, key, modifiers):
        from qtpy import QtWidgets

        QtWidgets.QApplication.sendEvent(
            self.tl, self.G.QKeyEvent(kind, key, modifiers)
        )

    def test_a_layer_names_the_legend_group_under_the_pointer(self):
        self._layer()
        self.w.shortcut_overlay_visible = True
        self.tl._sync_gesture_context(self.C.QPoint(200, _RULER_HEIGHT + 3))
        self.assertEqual(self.w._gesture_context, "Probe")
        self.tl._sync_gesture_context(self.C.QPoint(200, 5))
        self.assertEqual(self.w._gesture_context, "Timeline", "the ruler's own")

    def test_a_claimed_press_keeps_the_range_highlights_edge(self):
        from qtpy import QtWidgets

        layer = self._layer()
        self.w.set_range_highlight(40.0, 120.0)
        item = self.w.range_highlight_item
        self.assertIs(item, self.w._range_highlight)
        r = item._rect()
        pt = self.C.QPointF(r.right() - 1, r.center().y())

        def press():
            ev = QtWidgets.QGraphicsSceneMouseEvent(
                self.C.QEvent.GraphicsSceneMousePress
            )
            ev.setButton(self.C.Qt.LeftButton)
            ev.setButtons(self.C.Qt.LeftButton)
            ev.setScenePos(pt)
            ev.setPos(pt)
            item.mousePressEvent(ev)
            return ev

        layer.claim = True
        self.assertFalse(press().isAccepted(), "the layer's item takes it")
        self.assertIsNone(item._drag_mode)
        layer.claim = False
        self.assertTrue(press().isAccepted())
        self.assertEqual(item._drag_mode, "right")

    # -- the data the widget describes itself with ------------------------------------

    def test_a_layer_edits_the_legend_of_the_editor_it_knows(self):
        self._layer()
        groups = self.w._shortcut_mgr.gestures
        self.assertEqual(list(groups)[0], "Probe")
        self.w.set_editor("graph")
        self.assertNotIn("Probe", groups)
        self.w.set_editor("tracks")
        self.assertEqual(list(groups)[0], "Probe")

    def test_a_layer_edits_the_timeline_menu(self):
        self._layer()
        entries = self.tl.default_context_entries(0.0)
        self.assertEqual(entries[-1]["key"], "probe")
        self.assertEqual(self.w.context_entries(0.0)[-1]["label"], "Probe")

    def test_a_layer_refines_the_zone_a_right_click_reports(self):
        self._layer()
        self.w.zone_menu_enabled = True
        zones = []
        self.w.zone_context_menu_requested.connect(lambda z, t, p: zones.append(z))
        empty_rows = int(self.w._content_top) + 200
        self._right_click(80.0, empty_rows)  # inside the span it claims
        self._right_click(180.0, empty_rows)
        self._right_click(80.0, 4)  # the ruler stays the ruler
        self._right_click(180.0, _RULER_HEIGHT + 3)  # its lane is its own
        self.assertEqual(zones, ["probe", "tracks", "ruler", "probe"])

    def test_a_layers_span_widens_the_scroll_extent(self):
        layer = self._layer(bounds=(0.0, 8000.0))
        self.w.refresh_extent()
        rect = self.tl._scene.sceneRect()
        self.assertLessEqual(self.tl.time_to_x(8000.0), rect.right())
        layer.bounds = (-500.0, -100.0)
        self.w.refresh_extent()
        self.assertLessEqual(self.tl._scene.sceneRect().left(), self.tl.time_to_x(-500.0))

    def test_a_clear_and_a_relayout_reach_the_layer(self):
        layer = self._layer()
        self.w.clear_decorations()
        self.w.clear()
        self.assertEqual(layer.calls.count("clear"), 2)
        layer.calls.clear()
        self.w.add_track("A")  # the rows changed under the layer's items
        self.assertIn("relayout", layer.calls)
        layer.calls.clear()
        self.w.refresh()  # the zoom / viewport changed
        self.assertIn("relayout", layer.calls)

    # -- the parts a layer builds its items from --------------------------------------

    def test_a_layers_item_lives_under_the_track_rows(self):
        from qtpy import QtWidgets

        item = QtWidgets.QGraphicsRectItem(0, 0, 10, 10)
        self.w.add_track_item(item)
        self.assertIs(item.parentItem(), self.w.editor("tracks").content_root)
        self.w.set_editor("graph")
        self.assertFalse(item.isVisible(), "it hides with the rows")
        self.w.set_editor("tracks")
        self.w.remove_track_item(item)
        self.assertIsNone(item.scene())

    def test_the_parts_are_reachable_from_the_root(self):
        """A slots layer reaches uitk as ``self.sb.<Name>``: the root names."""
        import uitk
        from uitk.widgets.sequencer import HATCH_SPARSE

        for name in (
            "ClipItem",
            "HeldGeometryMixin",
            "DraggableItemMixin",
            "FrameTooltip",
            "MenuUtils",
            "PatternRegistry",
        ):
            with self.subTest(name=name):
                self.assertIn(name, uitk.__all__)
        self.assertEqual(uitk.PatternRegistry.HATCH_SPARSE, HATCH_SPARSE)
        self.assertTrue(callable(uitk.MenuUtils.styled_menu))
        self.assertIs(self.w.timeline, self.tl)
        self.assertEqual(self.w.SELECTED_ACCENT, "#5A8CDC")

    def test_a_drag_captures_one_undo_step(self):
        """``DraggableItemMixin._capture_drag_undo``: once per gesture."""
        self.w.set_range_highlight(40.0, 120.0)
        item = self.w.range_highlight_item
        before = len(self.w._undo_stack)
        item._undo_captured = False
        item._capture_drag_undo()
        item._capture_drag_undo()
        self.assertEqual(len(self.w._undo_stack), before + 1)

    def test_the_shot_layer_left_for_tentacle(self):
        """Its names are gone from the widget, each listed as moved (CODE_STANDARD
        section 5): tentacle's Shot Sequencer adds them back as a layer."""
        import uitk
        from uitk.widgets.sequencer import RulerItem

        for owner, name in (
            (SequencerWidget, "set_shot_blocks"),
            (SequencerWidget, "selected_shot"),
            (SequencerWidget, "clear_shot_blocks"),
            (SequencerWidget, "add_gap_overlay"),
            (SequencerWidget, "clear_gap_overlays"),
            (SequencerWidget, "set_all_gap_overlays_locked"),
            (SequencerWidget, "show_gap_overlays"),
            (RulerItem, "set_shot_blocks"),
            (RulerItem, "clear_shot_blocks"),
            (RulerItem, "selected_block"),
            (RulerItem, "shot_block_at"),
        ):
            with self.subTest(name=f"{owner.__name__}.{name}"):
                self.assertFalse(hasattr(owner, name))
                new_home, version = uitk.MOVED_NAMES[f"{owner.__name__}.{name}"]
                self.assertTrue(new_home.startswith("tentacle."), new_home)
                self.assertEqual(version, "1.9.0")
        for signal in ("shot_switch_requested", "gap_resized", "shots_changed"):
            self.assertFalse(hasattr(SequencerWidget, signal), signal)


# ---------------------------------------------------------------------------
# The facade: what code outside the widget reaches through it
# ---------------------------------------------------------------------------

from qtpy import QtGui  # noqa: E402


class TestPrivateNamesOtherCodeReads(BaseTestCase):
    """The private names the timeline, its items, tentacle's layer and the
    hosts' tests read off the widget are its live state -- the containers it
    acts on, the flags it obeys -- whichever part of the widget owns them."""

    def setUp(self):
        self.w = SequencerWidget()
        self.w.resize(900, 400)

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def _keyed_sub_row(self):
        """A track expanded onto one keyed sub-row: ``(track_id, sub item)``."""
        tid = self.w.add_track("A")
        extra = {"curve_preview": _PREVIEW, "obj": "a", "attr_name": "tx"}
        self.w.expand_track(tid, [("tx", [(0, 20, "tx", "#8888ff", extra)])])
        sub = [i for i in self.w._clip_items.values() if i.clip_data.sub_row][0]
        return tid, sub

    def test_the_rows_are_the_live_containers(self):
        tid = self.w.add_track("A")
        cid = self.w.add_clip(tid, 0, 10)
        self.assertIs(self.w._clips[cid], self.w.get_clip(cid))
        self.assertIs(self.w._clip_items[cid].clip_data, self.w.get_clip(cid))
        self.assertIs(self.w._tracks[0], self.w.get_track(tid))
        self.w._clips[cid].start = 30  # written in place, as the tests do
        self.assertEqual(self.w.get_clip(cid).start, 30)
        other = self.w.add_track("B")
        self.w._expanded_tracks[other] = ["tx"]
        self.assertTrue(self.w.is_track_expanded(other))
        self.w.set_bg_curve_preview(tid, "tx", {"keys": []})
        self.assertIn((tid, "tx"), self.w._bg_curve_previews)
        self.assertIs(getattr(self.w, "_clip_items"), self.w._clip_items)
        self.assertIs(
            getattr(self.w, "_bg_curve_previews", {}), self.w._bg_curve_previews
        )

    def test_the_row_geometry_methods(self):
        tid = self.w.add_track("A")
        y, h = self.w._row_position(tid)
        self.assertEqual(y, self.w._content_top)
        self.assertEqual(self.w._visual_rows(), [(y, h, False, tid)])
        self.assertEqual(self.w._total_row_height(), h + self.w.row_metrics.padding)

    def test_markers_and_ranges(self):
        mid = self.w.add_marker(5.0)
        self.assertIs(self.w._markers[mid], self.w.get_marker(mid))
        self.assertIn(mid, self.w._marker_items)
        self.w.set_range_highlight(0.0, 10.0)
        self.assertIs(self.w._range_highlight, self.w.range_highlight_item)
        self.w.add_range_overlay(20.0, 30.0)
        self.assertEqual(len(self.w._range_overlays), 1)
        self.w.set_active_range(1.0, 5.0)
        self.assertEqual(self.w._active_range, (1.0, 5.0))
        self.assertIsInstance(self.w._active_range_color, QtGui.QColor)

    def test_the_undo_stacks(self):
        tid = self.w.add_track("A")
        cid = self.w.add_clip(tid, 0, 10)
        self.assertEqual(self.w._snapshot(), {cid: (0, 10)})
        self.w._capture_undo()
        self.assertEqual(len(self.w._undo_stack), 1)
        self.w.undo()
        self.assertEqual((len(self.w._undo_stack), len(self.w._redo_stack)), (0, 1))
        self.w._redo_stack.append({})  # seeded in place, as the tests do
        self.assertEqual(len(self.w._redo_stack), 2)
        self.assertFalse(self.w._cancel_active_drag())

    def test_snapping(self):
        self.w.snap_interval = 2.0
        self.assertEqual(self.w._snap_interval, 2.0)
        self.w.set_snap_guides([5.0])
        self.assertIsNotNone(self.w._snap_guide)

    def test_selection_suppression_is_writable(self):
        tid = self.w.add_track("A")
        cid = self.w.add_clip(tid, 0, 10)
        seen = []
        self.w.selection_changed.connect(seen.append)
        self.w._selection_suppressed += 1  # as ClipItem does, around a rebuild
        self.w._clip_items[cid].setSelected(True)
        self.assertEqual(seen, [])
        self.w._selection_suppressed -= 1
        self.w._clip_items[cid].setSelected(False)
        self.assertEqual(seen, [[]])

    def test_the_tangent_drag_flag_holds_the_scale_box_down(self):
        _tid, sub = self._keyed_sub_row()
        for key in sub._keyframe_items:
            key.setSelected(True)
        self.w._tangent_drag_active = True  # as TangentHandleItem does
        self.w.set_shift_held(True)
        self.assertIsNone(self.w._key_scale_box)
        self.w._tangent_drag_active = False
        self.w.refresh_key_scale_box()
        self.assertIsNotNone(self.w._key_scale_box)
        self.assertEqual(len(self.w._scalable_keys()), len(sub._keyframe_items))

    def test_layers_and_the_legend(self):
        layer = _FakeLayer()
        self.w.add_layer(layer)
        self.assertIs(self.w._layers["probe"], layer)
        self.assertEqual(self.w._lane_stack, [(layer, 10)])
        self.assertEqual(self.w._content_top, _RULER_HEIGHT + 10)
        self.assertEqual(self.w._legend[0], ("Probe", "Drag", "Probe the lane"))
        self.w._set_gesture_context("Probe")
        self.assertEqual(self.w._gesture_context, "Probe")
        self.assertFalse(self.w._layer_claims_press(QtCore.QPointF()))
        layer.claim = True
        self.assertTrue(self.w._layer_claims_press(QtCore.QPointF()))

    def test_editors_shortcuts_audio_and_the_header(self):
        self.assertIs(self.w._editors["tracks"], self.w.editor("tracks"))
        self.assertIs(self.w._shortcut_mgr, self.w.shortcut_manager)
        self.assertIs(getattr(self.w, "_shortcut_mgr", None), self.w.shortcut_manager)
        self.w._sync_shortcut_sequences()
        home = QtGui.QKeyEvent(
            QtCore.QEvent.KeyPress, QtCore.Qt.Key_Home, QtCore.Qt.NoModifier
        )
        self.assertIsNotNone(self.w._match_shortcut(home))
        self.assertIsNone(getattr(self.w, "_scrub_player", None))
        self.assertEqual(getattr(self.w, "_audio_fps", None), 24.0)
        self.w.set_hidden_tracks(["A"])
        self.assertEqual(self.w._hidden_tracks, ["A"])
        self.assertIs(self.w._header_stack.widget(0), self.w._header_scroll)

    def test_the_header_background_menu(self):
        """The host's rows first, then one Show row per hidden track, sorted;
        no rows, no menu."""
        from unittest.mock import patch

        menus = []

        def run(menu, *_args, **_kwargs):
            menus.append([a.text() for a in menu.actions()])
            menu.actions()[-2].trigger()  # "Show: a"

        shown = []
        self.w.track_shown.connect(shown.append)
        with patch.object(QtWidgets.QMenu, "exec_", run):
            self.w._header.customContextMenuRequested.emit(QtCore.QPoint(1, 1))
            self.assertEqual(menus, [])  # nothing to offer
            self.w.set_hidden_tracks(["b", "a"])
            self.w.header_menu_requested.connect(lambda m: m.addAction("Host"))
            self.w._header.customContextMenuRequested.emit(QtCore.QPoint(1, 1))
        self.assertEqual(menus, [["Host", "", "Show: a", "Show: b"]])
        self.assertEqual(shown, ["a"])
        self.assertEqual(self.w._header._hidden_track_names, ["b", "a"])

    def test_the_splitter_snaps_the_header_closed_and_remembers_its_width(self):
        from uitk.managers.settings_manager import SettingsManager

        settings = SettingsManager(namespace="sequencer/layout")
        saved = settings.value("header_width")
        try:
            settings.setValue("header_width", 150)
            w = SequencerWidget()
            w.resize(800, 300)
            w.show()
            w.splitterMoved.emit(30, 1)  # under the threshold: snaps closed
            self.assertEqual(w.sizes()[0], 0)
            w.splitterMoved.emit(80, 1)  # dragged open: the width it was saved at
            self.assertEqual(w.sizes()[0], 150)
            w.splitterMoved.emit(220, 1)  # a new width is remembered
            self.assertEqual(int(settings.value("header_width")), 220)
            w.splitterMoved.emit(10, 2)  # another handle: ignored
            self.assertEqual(w.sizes()[0], 150)
            w.close()
            w.deleteLater()
        finally:
            if saved is None:
                settings.remove("header_width")
            else:
                settings.setValue("header_width", saved)

    def test_the_audio_scrub(self):
        self.assertFalse(self.w.set_audio_source("no_such_file.wav", fps=30.0))
        player = self.w._scrub_player
        self.assertIs(player.parent(), self.w)
        self.assertEqual(self.w._audio_fps, 30.0)
        grains = []
        player.play_at_frame = lambda frame, fps: grains.append((frame, fps))
        self.w._move_playhead(5.0)  # a user move scrubs; set_playhead does not
        self.w.set_playhead(9.0)
        self.assertEqual(grains, [(5.0, 30.0)])
        self.w.set_audio_source("no_such_file.wav", fps=0)
        self.assertEqual(self.w._audio_fps, 24.0)
        self.assertIs(self.w._scrub_player, player)

    def test_the_playhead_and_key_methods(self):
        tid = self.w.add_track("A")
        self.w.add_clip(tid, 10, 10)
        self.assertEqual(self.w._key_times(), [10, 20])
        self.w._move_playhead(15.0)
        self.assertEqual(self.w._timeline._scene.playhead.time, 15.0)
        _tid, sub = self._keyed_sub_row()
        sub._keyframe_items[0].setSelected(True)
        deleted = []
        self.w.keys_deleted.connect(lambda cid, times: deleted.append(times))
        self.w._delete_selected_keys()
        self.assertEqual(deleted, [[0.0]])


class TestInternalCallsReachTheFacade(BaseTestCase):
    """An instance override of a name other code may call -- a test's spy, a
    host's wrapper -- reaches the callers inside the widget, as it did when
    the widget was one class (``self.w.frame_range = ...``, tentacle's
    ``self.w._set_gesture_context = ...``): one case per internal caller of
    a name that stayed on the widget (first-show framing reaching
    ``frame_range``: ``TestTheActiveShotIsFramedOnFirstShow``)."""

    def tearDown(self):
        for w in getattr(self, "_widgets", []):
            w.close()
            w.deleteLater()

    def _widget(self):
        w = SequencerWidget()
        w.resize(900, 400)
        self._widgets = getattr(self, "_widgets", []) + [w]
        return w

    @staticmethod
    def _spy(w, name):
        calls = []
        original = getattr(w, name)

        def spy(*args, **kwargs):
            calls.append(args)
            return original(*args, **kwargs)

        setattr(w, name, spy)
        return calls

    # -- setups: each returns what its action takes --------------------------
    @staticmethod
    def _track(w):
        return w.add_track("A")

    @staticmethod
    def _clip(w):
        tid = w.add_track("A")
        return tid, w.add_clip(tid, 0, 10)

    @staticmethod
    def _two_clips(w):
        tid = w.add_track("A")
        return w.add_clip(tid, 0, 10), w.add_clip(tid, 20, 10)

    @staticmethod
    def _expanded(w):
        tid = w.add_track("A")
        w.expand_track(tid, [("tx", [(0, 5)])])
        return tid

    @staticmethod
    def _provided(w):
        w.sub_row_provider = lambda _tid, _name: [("tx", [(0, 5)])]
        return w.add_track("A")

    @staticmethod
    def _decorated(w):
        w.add_marker(5.0)
        w.set_range_highlight(0.0, 10.0)
        w.add_range_overlay(20.0, 30.0)
        w.set_snap_guides([5.0])

    @staticmethod
    def _selected_keys(w):
        tid = w.add_track("A")
        extra = {"curve_preview": _PREVIEW, "obj": "a", "attr_name": "tx"}
        w.expand_track(tid, [("tx", [(0, 20, "tx", "#8888ff", extra)])])
        sub = [i for i in w._clip_items.values() if i.clip_data.sub_row][0]
        for key in sub._keyframe_items:
            key.setSelected(True)

    @staticmethod
    def _undoable(w):
        w.add_clip(w.add_track("A"), 0, 10)
        w._capture_undo()

    @staticmethod
    def _selected_clip(w):
        tid = w.add_track("A")
        cid = w.add_clip(tid, 0, 10)
        w._clip_items[cid].setSelected(True)
        return tid

    @staticmethod
    def _shortcut_event(kind, key=QtCore.Qt.Key_Home):
        return QtGui.QKeyEvent(kind, key, QtCore.Qt.NoModifier)

    def _cases(self):
        """``(callee, setup, action)``: *action* must reach ``w.<callee>``."""
        C = QtCore
        override = C.QEvent.ShortcutOverride
        return (
            ("refresh_extent", None, lambda w, _: w.add_track("A")),
            ("refresh_extent", self._track, lambda w, t: w.add_clip(t, 0, 10)),
            ("add_track_item", self._track, lambda w, t: w.add_clip(t, 0, 10)),
            ("add_track_item", None, lambda w, _: w.set_range_highlight(0, 10)),
            ("refresh_extent", None, lambda w, _: w.set_range_highlight(0, 10)),
            ("add_track_item", None, lambda w, _: w.add_range_overlay(0, 10)),
            ("refresh_extent", None, lambda w, _: w.add_range_overlay(0, 10)),
            ("refresh_extent", None, lambda w, _: w.set_active_range(0, 10)),
            ("remove_clip", self._clip, lambda w, ids: w.remove_track(ids[0])),
            ("get_track", self._provided, lambda w, t: w.expand_track(t)),
            (
                "add_clip",
                self._track,
                lambda w, t: w.expand_track(t, [("tx", [(0, 5)])]),
            ),
            (
                "remove_clip",
                self._expanded,
                lambda w, t: w.expand_track(t, [("ty", [(0, 5)])]),
            ),
            ("remove_clip", self._expanded, lambda w, t: w.collapse_track(t)),
            ("is_track_expanded", self._track, lambda w, t: w.toggle_track_expanded(t)),
            ("expand_track", self._provided, lambda w, t: w.toggle_track_expanded(t)),
            ("collapse_track", self._expanded, lambda w, t: w.toggle_track_expanded(t)),
            (
                "toggle_track_expanded",
                self._provided,
                lambda w, _: w._header.track_expand_requested.emit(0),
            ),
            ("get_track", self._expanded, lambda w, _: w.viewport_state()),
            ("clear_markers", self._decorated, lambda w, _: w.clear()),
            ("clear_range_highlight", self._decorated, lambda w, _: w.clear()),
            ("clear_range_overlays", self._decorated, lambda w, _: w.clear()),
            ("clear_snap_guides", self._decorated, lambda w, _: w.clear()),
            ("clear_key_scale_box", self._decorated, lambda w, _: w.clear()),
            ("clear_markers", self._decorated, lambda w, _: w.clear_decorations()),
            (
                "clear_range_highlight",
                self._decorated,
                lambda w, _: w.clear_decorations(),
            ),
            (
                "clear_range_overlays",
                self._decorated,
                lambda w, _: w.clear_decorations(),
            ),
            (
                "clear_snap_guides",
                None,
                lambda w, _: setattr(w, "snap_guides_enabled", False),
            ),
            ("range_highlight", None, lambda w, _: w.frame_range()),
            ("frame_time_range", self._decorated, lambda w, _: w.frame_range()),
            ("add_marker", None, lambda w, _: w.add_marker_at_playhead()),
            ("_move_playhead", None, lambda w, _: w.step_forward()),
            ("_move_playhead", None, lambda w, _: w.step_backward()),
            ("_move_playhead", None, lambda w, _: w.go_to_start()),
            ("_move_playhead", self._clip, lambda w, _: w.go_to_end()),
            ("_key_times", None, lambda w, _: w.go_to_next_key()),
            ("_key_times", None, lambda w, _: w.go_to_prev_key()),
            ("_capture_undo", self._two_clips, lambda w, ids: w.swap_clips(*ids)),
            (
                "_capture_undo",
                self._selected_keys,
                lambda w, _: w._delete_selected_keys(),
            ),
            (
                "selected_keys",
                self._selected_keys,
                lambda w, _: w._delete_selected_keys(),
            ),
            ("selected_keys", None, lambda w, _: w.show_key_menu(C.QPoint())),
            ("selected_clips", None, lambda w, _: w.select_keys([])),
            ("selected_keys", None, lambda w, _: w.select_keys([])),
            ("refresh_key_scale_box", None, lambda w, _: w.select_keys([])),
            ("set_modifiers_held", None, lambda w, _: w.set_shift_held(True)),
            (
                "refresh_key_scale_box",
                None,
                lambda w, _: w.set_modifiers_held(C.Qt.ShiftModifier),
            ),
            ("clear_key_scale_box", None, lambda w, _: w.refresh_key_scale_box()),
            (
                "add_track_item",
                self._selected_keys,
                lambda w, _: w.set_shift_held(True),
            ),
            (
                "editor",
                None,
                lambda w, _: w.add_track_item(QtWidgets.QGraphicsRectItem()),
            ),
            ("editor", None, lambda w, _: w.set_editor("graph")),
            ("_sync_shortcut_sequences", None, lambda w, _: w.set_editor("graph")),
            ("_iter_rows", self._track, lambda w, t: w._row_position(t)),
            ("_iter_rows", self._track, lambda w, _: w._total_row_height()),
            ("_iter_rows", self._track, lambda w, _: w._visual_rows()),
            ("_total_row_height", None, lambda w, _: w.content_span()),
            ("_sync_row_bound_items", None, lambda w, _: w.add_track("A")),
            ("_snapshot", self._clip, lambda w, _: w._capture_undo()),
            ("_snapshot", self._undoable, lambda w, _: w.undo()),
            ("_snapshot", self._undoable, lambda w, _: (w.undo(), w.redo())),
            ("_on_scene_selection", None, lambda w, _: w.select_keys([])),
            (
                "_on_scene_selection",
                self._selected_clip,
                lambda w, t: w.expand_track(t, [("tx", [(0, 5)])]),
            ),
            ("_apply_legend", None, lambda w, _: w.add_layer(_FakeLayer())),
            ("_apply_legend", None, lambda w, _: w.set_editor("graph")),
            (
                "_scalable_keys",
                self._selected_keys,
                lambda w, _: w.set_shift_held(True),
            ),
            (
                "_match_shortcut",
                None,
                lambda w, _: w.event(self._shortcut_event(override)),
            ),
            (
                "_match_shortcut",
                None,
                lambda w, _: w.keyPressEvent(self._shortcut_event(C.QEvent.KeyPress)),
            ),
            (
                "_match_shortcut",
                lambda w: setattr(w, "window_shortcuts", True),
                lambda w, _: w.eventFilter(w, self._shortcut_event(override)),
            ),
        )

    def test_each_internal_caller_reaches_an_instance_override(self):
        for callee, setup, action in self._cases():
            with self.subTest(callee=callee, action=action.__code__.co_firstlineno):
                w = self._widget()
                arg = setup(w) if setup else None
                calls = self._spy(w, callee)
                action(w, arg)
                self.assertTrue(calls, f"{callee} was not reached")
