# !/usr/bin/python
# coding=utf-8
"""Every panel of a package opened unseen, and what any of them complained of."""

import contextlib
import logging
import os
import warnings
from typing import Callable, List, Mapping, NamedTuple, Sequence

import pythontk as ptk
from qtpy import QtCore, QtWidgets

from uitk.testing.panel_reader import PanelReader, StageError
from uitk.testing.panel_stage import PanelStage
from uitk.testing.stage_guard import StageGuard


class PanelSweepReport(NamedTuple):
    """What a :class:`PanelSweep` found: an issue's ``location`` is the panel."""

    opened: List[str]
    issues: List[ptk.Issue]

    @property
    def ok(self) -> bool:
        return not self.issues

    def __str__(self) -> str:
        lines = [f"{len(self.opened)} panels opened, {len(self.issues)} issues"]
        for issue in self.issues:
            lines.append(f"  {issue.location}: {issue.severity}: {issue.message}")
        return "\n".join(lines)


class PanelSweep:
    """Opens each of *panels* unseen, lets it settle and closes it. What it raises, and
    each warning or error said meanwhile, is an issue: a panel no one has touched has
    nothing to complain of. So is a widget cut off by the row or group that holds it.

    ::

        report = PanelSweep({"packer": PackerUI, "converter": ConverterUI}).run()
        self.assertTrue(report.ok, report)

    Parameters:
        panels: ``{name: what PanelStage.open is given for it}``.
        expected: What a panel may say as it opens, by some of its words: that this
            machine lacks the program it works with.
    """

    #: The environment variable that keeps a sweep to some panels, by name with commas
    #: between: a change to one tool's own files opens that tool's panel alone.
    ONLY = "PANELS"

    def __init__(self, panels: Mapping[str, Callable], expected: Sequence[str] = ()):
        self.panels = dict(panels)
        self.expected = tuple(expected)

    def run(self) -> PanelSweepReport:
        """Raises ValueError where :attr:`ONLY` names a panel there is none of."""
        only = [name for name in os.environ.get(self.ONLY, "").split(",") if name]
        unknown = [name for name in only if name not in self.panels]
        if unknown:
            raise ValueError(f"{self.ONLY}: no panel {', '.join(unknown)}")
        report = PanelSweepReport([], [])
        with StageGuard.up():  # between two panels too
            for name in only or self.panels:
                with self._heard(name, report.issues):
                    self._open(name, report)
        return report

    def _open(self, name: str, report: PanelSweepReport) -> None:
        try:
            with PanelStage.open(self.panels[name]) as stage:
                stage.settle()
                for words in self._cut(stage.panel):
                    report.issues.append(ptk.Issue("panel.cut", words, "warning", name))
            report.opened.append(name)
        except Exception as error:  # the next still opens
            words = str(error)
            if not isinstance(error, StageError):
                words = f"{type(error).__name__}: {words}"
            report.issues.append(ptk.Issue("panel.open", words, location=name))

    @staticmethod
    def _cut(panel: QtWidgets.QWidget) -> List[str]:
        """Each widget of *panel* that shows in part, and the one that cuts it; what
        such a widget holds goes unsaid, and so do Qt's own parts. One folded away shows
        nothing, and one in a scroll area is scrolled to."""
        found, cut = [], []
        for widget in panel.findChildren(QtWidgets.QWidget):  # a holder before its own
            holder = widget.parentWidget()
            if not widget.isVisible() or widget.objectName().startswith("qt_"):
                continue
            if any(each.isAncestorOf(widget) for each in cut):
                continue
            while holder is not None:
                if isinstance(holder.parentWidget(), QtWidgets.QAbstractScrollArea):
                    break
                whole = QtCore.QRect(widget.mapTo(holder, QtCore.QPoint()), widget.size())
                shown = whole & holder.rect()
                if shown.isEmpty():
                    break
                if shown != whole:
                    cut.append(widget)
                    found.append(
                        f"{PanelReader.describe(widget)} shows {shown.width()} x "
                        f"{shown.height()} of its {whole.width()} x {whole.height()} px: "
                        f"{PanelReader.describe(holder)} cuts it"
                    )
                    break
                holder = None if holder.isWindow() else holder.parentWidget()
        return found

    @contextlib.contextmanager
    def _heard(self, name: str, issues: list):
        """Each warning and error logged inside, by whatever logger: one with handlers
        of its own hands nothing on to the root."""
        handle = logging.Logger.handle

        def heard(logger, record):
            words = f"{logger.name}: {record.getMessage()}"
            known = any(part in words for part in self.expected)
            if record.levelno >= logging.WARNING and not known:
                severity = "error" if record.levelno >= logging.ERROR else "warning"
                issues.append(ptk.Issue("panel.log", words, severity, name))
            return handle(logger, record)

        with warnings.catch_warnings():
            warnings.simplefilter("always")
            logging.captureWarnings(True)
            logging.Logger.handle = heard
            try:
                yield
            finally:
                logging.Logger.handle = handle
                logging.captureWarnings(False)
