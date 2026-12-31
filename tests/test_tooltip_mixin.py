# !/usr/bin/python
# coding=utf-8
"""Unit tests for the tooltip mixin: the presenter, the bind surface, and the
Qt side of the DSL.

The DSL itself (``fmt`` / ``kbd`` / ``hl`` / ``wrap`` / ``display_ms`` ...) is
``pythontk.TooltipFormat`` and is tested in pythontk's ``test_tooltip_format``;
what stays here needs Qt -- that the headless plain/rich detector agrees with
``Qt.mightBeRichText``, and that managed widgets show their tips through the
presenter.
"""

import unittest

from qtpy import QtWidgets

from conftest import setup_qt_application
from pythontk import TooltipFormat


class TestReachability(unittest.TestCase):
    """The DSL must be reachable without importing uitk internals — consumers
    (tentacle slots, DCC panels) build tooltips off the objects they already
    hold: a registered widget, or the Switchboard."""

    def test_proxy_carries_the_format_dsl(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipProxy

        # widget.tooltip.fmt(...) alongside widget.tooltip.bind(...)
        self.assertTrue(issubclass(TooltipProxy, TooltipFormat))
        for name in (
            "fmt",
            "kbd",
            "hl",
            "placeholder_preview",
            "stored_items",
            "wrap",
            "display_ms",
            "bind",
        ):
            self.assertTrue(hasattr(TooltipProxy, name), name)

    def test_switchboard_namespace_is_the_superset(self):
        """sb owns the surface; the per-widget proxy is the convenience form.

        The switchboard namespace must carry everything the widget proxy does
        (so `sb.tooltip.<x>` never surprises), plus the batch `bind` only it can
        serve — resolving a "chk000-2" range needs the switchboard's resolver.
        """
        from uitk.switchboard import Switchboard
        from uitk.widgets.mixins.tooltip_mixin import TooltipNamespace, TooltipProxy

        self.assertTrue(issubclass(TooltipNamespace, TooltipFormat))
        proxy_surface = {n for n in dir(TooltipProxy) if not n.startswith("_")}
        ns_surface = {n for n in dir(TooltipNamespace) if not n.startswith("_")}
        self.assertTrue(
            proxy_surface <= ns_surface,
            f"widget.tooltip exposes what sb.tooltip lacks: {proxy_surface - ns_surface}",
        )
        sb = Switchboard()
        self.assertIsInstance(sb.tooltip, TooltipNamespace)
        self.assertIn("<b>Title</b>", sb.tooltip.fmt(title="Title"))


class TestModuleInvariant(unittest.TestCase):
    """The module states it carries no top-level function definitions (helpers live
    on classes, per the package standard). Pin it — it was broken once already."""

    def test_no_top_level_functions(self):
        import ast
        import inspect

        from uitk.widgets.mixins import tooltip_mixin

        tree = ast.parse(inspect.getsource(tooltip_mixin))
        offenders = [
            n.name
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        self.assertEqual(offenders, [], f"module-level def(s): {offenders}")


class TestBind(unittest.TestCase):
    """`bind` installs a lazy provider; both entry points share one installer."""

    @classmethod
    def setUpClass(cls):
        cls.app = setup_qt_application()

    def _widget(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipProxy

        w = QtWidgets.QWidget()
        w.tooltip = TooltipProxy(w)
        return w

    @staticmethod
    def _filter_of(widget):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        return widget.property(TooltipPresenter._FILTER_PROP)

    @staticmethod
    def _hover(widget):
        """Deliver a real QEvent.ToolTip so the installed provider(s) actually run."""
        from qtpy import QtCore, QtGui

        pos = QtCore.QPoint(0, 0)
        QtWidgets.QApplication.sendEvent(
            widget, QtGui.QHelpEvent(QtCore.QEvent.ToolTip, pos, pos)
        )

    def test_widget_bind_installs_a_provider(self):
        w = self._widget()
        w.tooltip.bind(lambda: "live")
        self.assertIsNotNone(self._filter_of(w))
        self._hover(w)
        self.assertEqual(w.toolTip(), "live")

    def test_provider_is_re_evaluated_on_every_hover(self):
        w = self._widget()
        state = {"n": 0}

        def provider():
            state["n"] += 1
            return f"call {state['n']}"

        w.tooltip.bind(provider)
        self._hover(w)
        self.assertEqual(w.toolTip(), "call 1")
        self._hover(w)
        self.assertEqual(w.toolTip(), "call 2")

    def test_rebinding_replaces_rather_than_stacks(self):
        """Regression: the filter is tracked on the WIDGET, so binding twice — by
        either route — swaps the provider instead of layering event filters.

        Qt runs event filters newest-first, so a *stacked* older provider would
        run LAST and win, leaving the stale "first" text. The widget keeps ONE
        presenter filter for life (re-installing it would also move it to the
        front of the queue); a rebind swaps the provider on it.
        """
        from uitk.switchboard import Switchboard

        w = self._widget()
        w.tooltip.bind(lambda: "first")
        first = self._filter_of(w)
        Switchboard().tooltip.bind(w, lambda: "second")
        self.assertIs(first, self._filter_of(w))
        self._hover(w)
        self.assertEqual(w.toolTip(), "second")

    def test_a_tip_after_a_collection_still_shows(self):
        """The tip keeper is the application's own, held by its class: parented to
        Qt's tip window it was held by nothing, and a collection took its timer while
        Qt still called it (the error, raised in an event filter, crashed Linux)."""
        import gc

        from qtpy import QtCore

        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        first = self._widget()
        first.tooltip.bind(lambda: "first")
        self._hover(first)
        del first
        gc.collect()
        TooltipPresenter.show_text(QtCore.QPoint(0, 0), "next", self._widget())
        TooltipPresenter.show_text(QtCore.QPoint(0, 0), "")

    def test_switchboard_bind_accepts_one_widget_or_many(self):
        from uitk.switchboard import Switchboard

        sb = Switchboard()
        a, b = self._widget(), self._widget()
        self.assertEqual(sb.tooltip.bind(a, lambda: "x"), [a])
        self.assertEqual(sb.tooltip.bind([a, b], lambda: "x"), [a, b])
        self.assertIsNotNone(self._filter_of(b))

    def test_unresolvable_name_pattern_says_what_to_do(self):
        """A range needs a UI to resolve against; the failure must name the fix
        rather than surface the resolver's bare 'expected QWidget, got NoneType'."""
        from uitk.switchboard import Switchboard

        sb = Switchboard()  # no ui_source, so current_ui resolves to None
        self.assertIsNone(sb.current_ui)
        with self.assertRaises(ValueError) as ctx:
            sb.tooltip.bind("chk000-2", lambda: "x")
        self.assertIn("ui=", str(ctx.exception))

    def test_bind_tolerates_a_dead_widget(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipProxy

        w = QtWidgets.QWidget()
        proxy = TooltipProxy(w)
        del w
        proxy.bind(lambda: "x")  # must not raise


#: 85 characters, one sentence -- over any readable soft width on its own.
_SENT = (
    "Exports the selected objects to the configured output folder using the "
    "active preset."
)


class TestWrapKeepsTheTextFormat(unittest.TestCase):
    """Qt picks plain vs rich with ``Qt.mightBeRichText`` -- and only from the
    FIRST line. ``wrap`` must land on the same side, or it would turn a plain
    tooltip holding ``<Enter>`` into HTML that swallows the key name."""

    W, S = 60, 15

    @classmethod
    def setUpClass(cls):
        setup_qt_application()

    def test_plain_with_an_unknown_tag_stays_plain(self):
        from qtpy import QtGui

        text = "Press <Enter> to confirm. " + " ".join([_SENT] * 2)
        self.assertFalse(QtGui.Qt.mightBeRichText(text))
        wrapped = TooltipFormat.wrap(text, width=self.W, slack=self.S)  # auto-detect
        self.assertFalse(QtGui.Qt.mightBeRichText(wrapped))
        self.assertIn("<Enter>", wrapped)
        self.assertIn("\n", wrapped)

    def test_rich_stays_rich(self):
        from qtpy import QtGui

        wrapped = TooltipFormat.wrap(f"<b>Export</b> {_SENT} {_SENT}")
        self.assertTrue(QtGui.Qt.mightBeRichText(wrapped))

    def test_the_qt_free_detector_agrees_with_qt(self):
        """The headless fallback (no binding) must classify exactly as Qt does."""
        from qtpy import QtGui

        corpus = [
            "",
            "plain",
            "  <b>x</b>",
            "Press <Enter> to go",
            "a\n<b>x</b>",
            "<!-- c --><b>x</b>",
            "a &lt; b",
            "<br/>x",
            "< b>x",
            "<B>x</B>",
            "<h1 >x",
            "  <!DOCTYPE html>",
            "<?xml version='1.0'?><b>x</b>",
            "<link>x",
            "<del>x",
            "<mark>x",
            "<table><tr><td>x",
            "<qt>x",
            "<nobr>x",
            "<font color=red>x",
            "<span style='a:b'>x",
            "a<b",
            "<b",
            "x <img src='a.png'>",
            "<!x>",
            "<ul><li>a",
        ]
        for text in corpus:
            self.assertEqual(
                TooltipFormat._is_rich_port(text),
                bool(QtGui.Qt.mightBeRichText(text)),
                repr(text),
            )


class TestPresenter(unittest.TestCase):
    """Managed widgets show their tooltip through the presenter -- wrapped, and up
    for the dynamic display time. Driven through real ``QEvent.ToolTip`` delivery
    and read back from ``QToolTip``, not from the presenter's own bookkeeping."""

    LONG = " ".join([_SENT] * 3)

    @classmethod
    def setUpClass(cls):
        cls.app = setup_qt_application()

    def setUp(self):
        self._widgets = []

    def tearDown(self):
        QtWidgets.QToolTip.hideText()
        for w in self._widgets:
            w.close()
            w.deleteLater()
        self.app.processEvents()

    def _show(self, widget):
        self._widgets.append(widget)
        widget.resize(240, 120)
        widget.show()
        self.app.processEvents()
        return widget

    @staticmethod
    def _hover(widget, pos=None):
        from qtpy import QtCore, QtGui

        pos = pos or QtCore.QPoint(2, 2)
        QtWidgets.QApplication.sendEvent(
            widget,
            QtGui.QHelpEvent(QtCore.QEvent.ToolTip, pos, widget.mapToGlobal(pos)),
        )

    def _capture_show_text(self):
        """Record every QToolTip.showText call while still letting it show."""
        from unittest import mock

        calls = []
        original = QtWidgets.QToolTip.showText

        def _record(*args):
            calls.append(args)
            return original(*args)

        patcher = mock.patch.object(QtWidgets.QToolTip, "showText", new=_record)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_an_unmanaged_widget_shows_qts_raw_text(self):
        """Control: the baseline the presenter exists to change."""
        w = self._show(QtWidgets.QPushButton("x"))
        w.setToolTip(self.LONG)
        self._hover(w)
        self.assertEqual(QtWidgets.QToolTip.text(), self.LONG)

    def test_a_managed_widget_shows_the_wrapped_text(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        w = self._show(QtWidgets.QPushButton("x"))
        w.setToolTip(self.LONG)
        TooltipPresenter.manage(w)
        self._hover(w)
        self.assertTrue(QtWidgets.QToolTip.isVisible())
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))
        self.assertEqual(w.toolTip(), self.LONG, "the authored text is left alone")

    def test_the_display_time_scales_with_the_content(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        calls = self._capture_show_text()
        w = self._show(QtWidgets.QPushButton("x"))
        w.setToolTip(self.LONG)
        TooltipPresenter.manage(w)
        self._hover(w)
        self.assertEqual(calls[-1][-1], TooltipFormat.display_ms(self.LONG))

    def test_an_explicit_widget_duration_wins(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        calls = self._capture_show_text()
        w = self._show(QtWidgets.QPushButton("x"))
        w.setToolTip(self.LONG)
        w.setToolTipDuration(1234)
        TooltipPresenter.manage(w)
        self._hover(w)
        self.assertEqual(calls[-1][-1], 1234)

    def test_the_dynamic_display_time_can_be_switched_off(self):
        from unittest import mock

        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        calls = self._capture_show_text()
        w = self._show(QtWidgets.QPushButton("x"))
        w.setToolTip(self.LONG)
        TooltipPresenter.manage(w)
        with mock.patch.object(TooltipPresenter, "DYNAMIC_DURATION", False):
            self._hover(w)
        self.assertEqual(calls[-1][-1], -1, "-1 hands the timing back to Qt")

    def test_a_bound_provider_feeds_the_presenter(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipProxy

        w = self._show(QtWidgets.QPushButton("x"))
        TooltipProxy(w).bind(lambda: self.LONG)
        self._hover(w)
        self.assertEqual(w.toolTip(), self.LONG)
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))

    def test_manage_is_idempotent(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        w = self._show(QtWidgets.QPushButton("x"))
        first = TooltipPresenter.manage(w)
        self.assertIs(TooltipPresenter.manage(w), first)

    def test_item_view_item_tooltips_are_wrapped(self):
        from qtpy import QtCore

        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        view = self._show(QtWidgets.QListWidget())
        view.addItem("with tip")
        view.item(0).setData(QtCore.Qt.ToolTipRole, self.LONG)
        TooltipPresenter.manage(view)
        self._hover(view.viewport(), view.visualItemRect(view.item(0)).center())
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))

    def test_a_tip_a_row_shares_stays_up_across_that_row(self):
        """Qt scopes an item's tip to its one cell, hiding it 300 ms after the
        pointer leaves -- a row-wide tip (one table row described whole) went
        as the pointer drifted into the next column. It stays up over the run
        of cells that show it, and no further. Added: 2026-10-22"""
        from qtpy import QtCore

        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        view = self._show(QtWidgets.QTableWidget(2, 4))
        for row, col, tip in [(0, c, self.LONG) for c in range(3)] + [
            (0, 3, "its own"),
            (1, 0, self.LONG),
        ]:
            item = QtWidgets.QTableWidgetItem("x")
            item.setToolTip(tip)
            view.setItem(row, col, item)
        TooltipPresenter.manage(view)
        calls = self._capture_show_text()
        cell = view.visualRect(view.model().index(0, 1))
        self._hover(view.viewport(), cell.center())
        expected = view.visualRect(view.model().index(0, 0)).united(
            view.visualRect(view.model().index(0, 2))
        )
        self.assertEqual(calls[-1][3], expected)
        self._hover(view.viewport(), view.visualRect(view.model().index(0, 3)).center())
        self.assertEqual(calls[-1][3], view.visualRect(view.model().index(0, 3)))
        self.assertIsInstance(calls[-1][3], QtCore.QRect)

    def test_a_tip_a_view_composes_stays_up_across_its_run_too(self):
        """The cells of a row share the tip that is SHOWN, which a view may
        compose at hover time (``item_tooltip``: a ``TreeWidget`` row's
        status), not their ``ToolTipRole``. Read from the role, a row status
        had a run of one cell: it went as the pointer crossed into the next
        column and came back only once the pointer rested. A cell adding its
        own text still ends the run."""
        tree, row, cell = self._status_row_tree()
        row.setToolTip(3, "its own")
        calls = self._capture_show_text()
        self._hover(tree.viewport(), cell(1).center())
        self.assertEqual(calls[-1][1], "Missing: lid")
        self.assertEqual(calls[-1][3], cell(0).united(cell(2)))
        self._hover(tree.viewport(), cell(3).center())
        self.assertEqual(calls[-1][1], "Missing: lid\n\nits own")
        self.assertEqual(calls[-1][3], cell(3))

    def test_a_hidden_column_does_not_end_a_tips_run(self):
        """A hidden cell shows nothing, so the run passes over it whatever tip
        it would have shown: a ``TreeWidget`` with ``elided_tooltips`` reads a
        hidden cell as cut short, and a table's may carry another tip."""
        tree, row, cell = self._status_row_tree()
        tree.elided_tooltips = True
        tree.setColumnHidden(1, True)
        self.app.processEvents()
        calls = self._capture_show_text()
        self._hover(tree.viewport(), cell(0).center())
        self.assertEqual(calls[-1][1], "Missing: lid")
        self.assertEqual(calls[-1][3], cell(0).united(cell(2)).united(cell(3)))

        view = self._show(QtWidgets.QTableWidget(1, 3))
        for col, tip in enumerate((self.LONG, "hidden, its own", self.LONG)):
            item = QtWidgets.QTableWidgetItem("x")
            item.setToolTip(tip)
            view.setItem(0, col, item)
        view.setColumnHidden(1, True)
        self.app.processEvents()
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        TooltipPresenter.manage(view)
        first, last = (view.visualRect(view.model().index(0, c)) for c in (0, 2))
        self._hover(view.viewport(), first.center())
        self.assertEqual(calls[-1][3], first.united(last))

    def _status_row_tree(self):
        """A shown four-column ``TreeWidget`` whose one row has a row tooltip
        (which manages the tree): ``(tree, row, cell)``, ``cell(col)`` the
        cell's rect in the viewport."""
        from uitk.widgets.treeWidget import TreeWidget

        tree = self._show(TreeWidget())
        tree.setColumnCount(4)
        tree.resize(480, 120)
        row = QtWidgets.QTreeWidgetItem(["A01", "Open", "40", "x"])
        tree.addTopLevelItem(row)
        tree.set_row_tooltip(row, "Missing: lid")
        self.app.processEvents()

        def cell(col):
            return tree.visualRect(tree.indexFromItem(row, col))

        return tree, row, cell

    def test_a_window_panels_own_content_is_managed_once_shown(self):
        """``MainWindow`` registers every widget of a ``.ui``; a ``WindowPanel``
        subclass builds its body itself (the UI Browser's table), so its
        item tooltips -- an app's whole description -- showed unwrapped."""
        from qtpy import QtCore

        from uitk.widgets.windowPanel import WindowPanel

        panel = WindowPanel(title="Probe")
        view = QtWidgets.QListWidget()
        view.addItem("with tip")
        view.item(0).setData(QtCore.Qt.ToolTipRole, self.LONG)
        panel.body_layout.addWidget(view)
        self._show(panel)
        self._hover(view.viewport(), view.visualItemRect(view.item(0)).center())
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))

    def test_an_item_without_a_tip_falls_through_to_the_views_own(self):

        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        view = self._show(QtWidgets.QListWidget())
        view.addItem("no tip")
        view.setToolTip(self.LONG)
        TooltipPresenter.manage(view)
        self._hover(view.viewport(), view.visualItemRect(view.item(0)).center())
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))

    def test_combo_popup_item_tooltips_are_wrapped(self):
        from qtpy import QtCore

        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        combo = self._show(QtWidgets.QComboBox())
        combo.addItems(["a", "b"])
        combo.setItemData(1, self.LONG, QtCore.Qt.ToolTipRole)
        TooltipPresenter.manage(combo)
        combo.showPopup()
        self.addCleanup(combo.hidePopup)
        self.app.processEvents()
        view = combo.view()
        rect = view.visualRect(combo.model().index(1, 0))
        self._hover(view.viewport(), rect.center())
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))

    def test_qt_keeps_the_explicit_rich_breaks(self):
        """Sizing guard: laid out like Qt's tooltip label, the wrapped rich text is
        exactly its own lines tall -- Qt did not squeeze and re-wrap it."""
        from qtpy import QtGui

        text = f"<p>{self.LONG}</p>"
        wrapped = TooltipFormat.wrap(text)

        def height(html):
            label = QtWidgets.QLabel()
            label.setFont(QtWidgets.QToolTip.font())
            label.setWordWrap(True)  # what QTipLabel does for rich text
            label.setText(html)
            return label.sizeHint().height()

        line = QtGui.QFontMetrics(QtWidgets.QToolTip.font()).lineSpacing()
        lines = wrapped.count("<br>") + 1
        self.assertLess(height(wrapped), (lines + 1) * line)
        # Control: the same breaks WITHOUT the container are squeezed taller.
        bare = wrapped.split(">", 1)[1].rsplit("</div>", 1)[0]
        self.assertGreater(height(bare), height(wrapped))

    def test_graphics_item_tooltips_are_wrapped(self):
        """A graphics item's tooltip (the sequencer's clips and marker notes) is
        shown by the scene over the view's viewport -- managed with the view."""
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        view = QtWidgets.QGraphicsView()
        scene = QtWidgets.QGraphicsScene(view)
        view.setScene(scene)
        item = scene.addRect(0, 0, 60, 30)
        item.setToolTip(self.LONG)
        self._show(view)
        TooltipPresenter.manage(view)
        self._hover(
            view.viewport(), view.mapFromScene(item.sceneBoundingRect().center())
        )
        self.assertEqual(QtWidgets.QToolTip.text(), TooltipFormat.wrap(self.LONG))


class _TipOnScreen(unittest.TestCase):
    """A small window, its buttons, and the tip Qt has up."""

    TIP = "Remove every reference.\nThe files stay.\nThe scene is not saved."

    @classmethod
    def setUpClass(cls):
        cls.app = setup_qt_application()

    def _panel(self, size, inset):
        """A bare window *size* big, its bottom edge *inset* px off the screen's."""
        from qtpy import QtCore

        panel = QtWidgets.QWidget(None, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
        panel.resize(*size)
        screen = self.app.primaryScreen().geometry()
        panel.move(screen.center().x(), screen.bottom() + 1 - size[1] - inset)
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close)
        self.addCleanup(self._drop_tip)
        return panel

    @staticmethod
    def _tip():
        return next(
            (
                w
                for w in QtWidgets.QApplication.topLevelWidgets()
                if w.objectName() == "qtooltip_label" and w.isVisible()
            ),
            None,
        )

    @classmethod
    def _drop_tip(cls):
        tip = cls._tip()
        if tip is not None:
            tip.hide()  # at once: hideText() waits 300 ms

    def _hover(self, widget, pos, fresh=True):
        """Hover *widget* at *pos*; the tip's place, and the pointer's, on screen."""
        if fresh:
            self._drop_tip()
        TestPresenter._hover(widget, pos)
        tip = self._tip()
        self.assertIsNotNone(tip, "no tip was shown")
        return tip.geometry(), widget.mapToGlobal(pos)

    def _button(self, inset):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        panel = self._panel((200, 100), inset)
        button = QtWidgets.QPushButton(panel)
        button.setGeometry(90, 81, 19, 19)
        button.setToolTip(self.TIP)
        TooltipPresenter.manage(button)
        panel.show()
        self.app.processEvents()
        return button


class TestATipKeepsClearOfThePointer(_TipOnScreen):
    """A tip never lies on what it describes, where the pointer would run into it.

    Near the bottom of the screen Qt turns a tip up over the pointer, a few pixels
    off it: over a 19 px icon button the tip lay on the button itself, so a small
    move put the pointer on the tip, Qt took that for leaving the button and hid it,
    and the next move showed it again.
    """

    def _assert_the_button_stays_clear(self, button):
        from qtpy import QtCore

        place = QtCore.QRect(button.mapToGlobal(QtCore.QPoint(0, 0)), button.size())
        screen = self.app.primaryScreen().geometry()
        for y in range(button.height()):
            with self.subTest(y=y):
                tip, pointer = self._hover(button, QtCore.QPoint(9, y))
                self.assertFalse(tip.intersects(place), f"{tip} covers {place}")
                if tip.top() > pointer.y():  # below: under the arrow drawn there
                    self.assertGreaterEqual(tip.top() - pointer.y(), 16)
                self.assertTrue(screen.contains(tip), f"{tip} leaves the screen")

    def test_a_tip_turned_up_at_the_screens_edge_stays_off_its_button(self):
        self._assert_the_button_stays_clear(self._button(inset=10))

    def test_a_tip_below_stays_off_its_button(self):
        self._assert_the_button_stays_clear(self._button(inset=300))

    def test_a_tip_stays_off_the_row_it_describes(self):
        from qtpy import QtCore
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        panel = self._panel((200, 100), 10)
        table = QtWidgets.QTableWidget(5, 1, panel)
        table.horizontalHeader().hide()
        table.verticalHeader().hide()
        table.setGeometry(0, 0, 200, 100)
        for row in range(5):
            table.setRowHeight(row, 19)
            item = QtWidgets.QTableWidgetItem("row")
            item.setToolTip(self.TIP)
            table.setItem(row, 0, item)
        TooltipPresenter.manage(table)
        panel.show()
        self.app.processEvents()
        view = table.viewport()
        cell = table.visualRect(table.model().index(4, 0))
        tip, _ = self._hover(view, cell.center())
        place = QtCore.QRect(view.mapToGlobal(cell.topLeft()), cell.size())
        self.assertFalse(tip.intersects(place), f"{tip} covers {place}")

    def test_over_a_tall_widget_a_tip_turned_up_leaves_room_to_move(self):
        """The whole of a tall widget cannot be kept clear: the pointer's reach is."""
        from qtpy import QtCore
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        panel = self._panel((200, 200), 10)
        area = QtWidgets.QFrame(panel)
        area.setGeometry(0, 0, 200, 200)
        area.setToolTip(self.TIP)
        TooltipPresenter.manage(area)
        panel.show()
        self.app.processEvents()
        tip, pointer = self._hover(area, QtCore.QPoint(60, 190))
        self.assertGreaterEqual(pointer.y() - tip.bottom(), 16)

    def test_an_animated_tip_is_placed_too_and_the_setting_stays(self):
        """Qt rolls a tip in through a window of its own, placed before the tip is."""
        from qtpy import QtCore

        effects = (QtCore.Qt.UI_General, QtCore.Qt.UI_AnimateTooltip)
        for effect in effects:
            on = self.app.isEffectEnabled(effect)
            self.addCleanup(self.app.setEffectEnabled, effect, on)
            self.app.setEffectEnabled(effect, True)
        button = self._button(inset=10)
        tip, _ = self._hover(button, QtCore.QPoint(9, 15))
        place = QtCore.QRect(button.mapToGlobal(QtCore.QPoint(0, 0)), button.size())
        self.assertFalse(tip.intersects(place), f"{tip} covers {place}")
        self.assertTrue(all(map(self.app.isEffectEnabled, effects)))

    def test_a_tip_that_is_up_is_left_where_it_is(self):
        """Qt leaves a tip in place as the pointer rests again on one widget."""
        from qtpy import QtCore

        button = self._button(inset=10)
        first, _ = self._hover(button, QtCore.QPoint(9, 15))
        again, _ = self._hover(button, QtCore.QPoint(3, 4), fresh=False)
        self.assertEqual(first, again)


class TestATipStaysWhileThePointerIsThere(_TipOnScreen):
    """A tip hides once the pointer has left what it describes, and not before.

    Qt starts a 300 ms hide on any Leave, and showing the same tip again does not
    stop it: a pointer that slipped off a 19 px button for a moment and came back
    lost its tip a moment later, resting on the button.
    """

    def setUp(self):
        from qtpy import QtCore, QtGui
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        self.presenter = TooltipPresenter
        self.button = self._button(inset=300)
        self.on = self.button.mapToGlobal(QtCore.QPoint(9, 9))
        self.off = self.on - QtCore.QPoint(0, 15)  # the panel, just above it
        self.point = QtGui.QCursor.setPos
        self.addCleanup(self.point, self.button.window().pos() - QtCore.QPoint(50, 50))
        self.point(self.off)
        self._wait(20)
        self.point(self.on)
        self._wait(20)

    @staticmethod
    def _wait(ms):
        from qtpy.QtTest import QTest

        QTest.qWait(ms)

    def _show(self, widget=None):
        from qtpy import QtCore

        self._hover(widget or self.button, QtCore.QPoint(9, 9))

    def _slip(self, ms=60):
        self.point(self.off)
        self._wait(ms)
        self.point(self.on)

    def test_a_slip_off_the_button_and_back_leaves_it_up(self):
        self._show()
        self._slip()
        self._wait(450)
        self.assertIsNotNone(self._tip(), "the tip hid under a resting pointer")

    def test_every_later_slip_leaves_it_up_too(self):
        self._show()
        self._slip()
        for _ in range(8):  # Qt's hide now comes due every 300 ms: meet it
            self._wait(40)
            self._slip(90)
            self.assertIsNotNone(self._tip(), "a short slip hid the tip")

    def test_a_leave_sent_by_another_widget_leaves_it_up(self):
        from qtpy import QtCore

        self._show()
        other = QtWidgets.QWidget(self.button.window())
        self.app.sendEvent(other, QtCore.QEvent(QtCore.QEvent.Type.Leave))
        self._wait(450)
        self.assertIsNotNone(self._tip(), "another widget's Leave hid the tip")

    def test_it_hides_once_the_pointer_is_gone(self):
        self._show()
        self.point(self.off)
        self._wait(450)
        self.assertIsNone(self._tip(), "the tip outstayed the pointer")

    def test_it_hides_once_the_pointer_is_gone_after_a_slip(self):
        self._show()
        self._slip()
        self._wait(450)
        self.point(self.off)
        self._wait(750)
        self.assertIsNone(self._tip(), "the tip outstayed the pointer")

    def test_its_display_time_still_ends_it(self):
        self.button.setToolTipDuration(500)
        self._show()
        self._slip()
        self._wait(200)  # well within it: a busy machine is late
        self.assertIsNotNone(self._tip())
        self._wait(450)  # and before Qt wakes the next one, 700 ms on
        self.assertIsNone(self._tip(), "the tip outlived its display time")

    def test_hiding_it_by_hand_hides_it(self):
        self._show()
        self.presenter.show_text(self.on, "", self.button)
        self._wait(450)
        self.assertIsNone(self._tip(), "an empty text left the tip up")

    def test_what_has_no_tip_of_its_own_ends_it(self):
        """A drawn item's tip goes as the pointer moves off the item, in the view."""
        from qtpy import QtCore

        scene = QtWidgets.QGraphicsScene(0, 0, 200, 60)
        self.addCleanup(scene.deleteLater)
        scene.addRect(0, 0, 40, 40).setToolTip(self.TIP)
        view = QtWidgets.QGraphicsView(scene, self.button.window())
        view.setGeometry(0, 0, 200, 60)
        view.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        view.show()
        self.presenter.manage(view)
        port = view.viewport()
        self.point(port.mapToGlobal(QtCore.QPoint(9, 9)))
        self._wait(20)
        self._show(port)
        bare = QtCore.QPoint(150, 30)
        self.point(port.mapToGlobal(bare))
        TestPresenter._hover(port, bare)
        self._wait(450)
        self.assertIsNone(self._tip(), "an item's tip stayed over the bare view")


class TestCompositesJoinThePresenter(unittest.TestCase):
    """What uitk builds in code is never registered, so each composite hands
    its tooltip-bearing parts to the presenter where it builds them."""

    @classmethod
    def setUpClass(cls):
        cls.app = setup_qt_application()

    def assertTipsManaged(self, root):
        """Every widget under *root* that carries a tooltip is managed."""
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter

        tipped = [w for w in root.findChildren(QtWidgets.QWidget) if w.toolTip()]
        self.assertTrue(tipped, "the fixture built nothing with a tooltip")
        unmanaged = [
            f"{type(w).__name__} {w.toolTip()[:40]!r}"
            for w in tipped
            if w.property(TooltipPresenter._FILTER_PROP) is None
        ]
        self.assertEqual(unmanaged, [])

    def test_footer_action_buttons(self):
        from uitk.widgets.footer import Footer

        footer = Footer()
        self.addCleanup(footer.deleteLater)
        footer.add_action_button(text="X", tooltip="Do the thing.")
        self.assertTipsManaged(footer)

    def test_option_box_options(self):
        """Every option's widget comes out of ``BaseOption.widget``."""
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter
        from uitk.widgets.optionBox.options.browse import BrowseOption

        button = BrowseOption(tooltip="Pick a file.").widget
        self.addCleanup(button.deleteLater)
        self.assertIsNotNone(button.property(TooltipPresenter._FILTER_PROP))

    def test_tree_header_action_buttons(self):
        from uitk.widgets.treeWidget import TreeWidget

        tree = TreeWidget()
        self.addCleanup(tree.deleteLater)
        tree.header_actions.add("x", "close", tooltip="Close it.")
        self.assertTipsManaged(tree)

    def test_window_panel_rows(self):
        from uitk.widgets.windowPanel import WindowPanel

        panel = WindowPanel(title="Probe")
        self.addCleanup(panel.deleteLater)
        panel.add("QLineEdit", label="Search in", hint="Searched recursively.")
        self.assertTipsManaged(panel)

    def test_menu_action_buttons(self):
        from uitk.widgets.menu import ActionButtonManager, _ActionButtonConfig

        host = QtWidgets.QWidget()
        self.addCleanup(host.deleteLater)
        manager = ActionButtonManager(host)
        manager.add_button("apply", _ActionButtonConfig("Apply", tooltip="Run it."))
        self.addCleanup(manager.container.deleteLater)
        self.assertTipsManaged(manager.container)

    def test_form_panel_fields(self):
        from uitk.widgets.formPanel import FormPanel

        panel = FormPanel([{"name": "count", "value": 3, "hint": "How many."}])
        self.addCleanup(panel.deleteLater)
        self.assertTipsManaged(panel)

    def test_transport_controls(self):
        from uitk.widgets.sequencer import SequencerWidget
        from uitk.widgets.sequencer._transport_controls import TransportControls

        sequencer = SequencerWidget()
        self.addCleanup(sequencer.deleteLater)
        controls = TransportControls(sequencer)
        self.addCleanup(controls.deleteLater)
        self.assertTipsManaged(controls)

    def test_sequencer_timeline_items(self):
        from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter
        from uitk.widgets.sequencer import SequencerWidget

        sequencer = SequencerWidget()
        self.addCleanup(sequencer.deleteLater)
        viewport = sequencer._timeline.viewport()
        self.assertIsNotNone(viewport.property(TooltipPresenter._FILTER_PROP))


if __name__ == "__main__":
    unittest.main()
