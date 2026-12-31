# !/usr/bin/python
# coding=utf-8
"""A sandbox off the user's settings, and a stage that opens a tool's real panel unseen, works it and
takes its picture; for tests and agents, no product code imports it.

- :class:`TestSandbox` keeps a run off the user's saved settings, presets, browser,
  temp folder and trash.
- :class:`PanelStage` opens a tool's real panel where no one sees it, clicks, types
  and chooses in it, and takes its picture; :class:`StageError` says what stopped a
  step. :class:`StageGuard` is what keeps an open panel from the person's desktop,
  :class:`PanelReader` how a panel's windows, names and rows are read.
- :class:`PanelSweep` opens every panel of a package and reports what one complained of.
- :class:`QtWait` waits for a condition, within a budget.
"""

from pythontk.core_utils.module_resolver import lazy_exports

lazy_exports(
    globals(),
    {
        "test_sandbox": ["TestSandbox"],
        "qt_wait": ["QtWait"],
        "panel_reader": ["PanelReader", "StageError"],
        "stage_guard": ["StageGuard"],
        "panel_stage": ["PanelStage"],
        "panel_sweep": ["PanelSweep"],
    },
)
