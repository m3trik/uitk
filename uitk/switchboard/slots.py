# !/usr/bin/python
# coding=utf-8
import contextlib
import inspect
import traceback
import weakref
from functools import wraps
from typing import Optional, Union, Type, Callable
from qtpy import QtWidgets, QtCore
import pythontk as ptk
from uitk.managers.cancel_manager import CancelManager
from uitk.managers.cursor_manager import CursorManager
from uitk.managers.icon_manager import IconManager
from uitk.switchboard.history import History


class Signals:
    """Decorator to specify which signals a slot should connect to.

    This class takes one or more signal names as strings during initialization
    and assigns them as attributes to the decorated function. The signals can be
    later retrieved for connecting the slot method to the respective signals.

    Attributes:
        signals (tuple of str): Signal names as strings.

    Example:
        @Signals("clicked", "pressed")
        def my_button(self, widget=None):
            print("Button interacted")

        @Signals.blockSignals
        def update_widget(self):
            self.spinbox.setValue(10)  # Won't trigger valueChanged
    """

    def __init__(self, *signals):
        # Zero args is a valid "opt out of auto-connection" sentinel: an empty
        # ``signals`` tuple makes ``connect_slot`` iterate nothing, so the slot
        # is wired manually. (docs/reference/slots.md §5.)
        for signal in signals:
            if not isinstance(signal, str):
                raise TypeError(f"Signal must be a string, not {type(signal)}")
        self.signals = signals

    def __call__(self, func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)

        wrapper.signals = self.signals
        return wrapper

    @classmethod
    def blockSignals(cls, func):
        """Decorator that blocks widget signals during method execution.

        Restores the *prior* block state on exit (not an unconditional
        unblock), so calling a decorated method from within a caller that has
        already blocked signals does not silently re-enable them.
        """

        @wraps(func)
        def wrapper(self, *args, **kwargs):
            was_blocked = self.signalsBlocked()
            self.blockSignals(True)
            try:
                return func(self, *args, **kwargs)
            finally:
                self.blockSignals(was_blocked)

        return wrapper

    @staticmethod
    def rewire(owner, **handlers) -> None:
        """Connect *owner*'s signals to *handlers*, each in place of the handler
        the last ``rewire`` connected.

        A widget outlives the slots instance that wired it (a reload builds a new
        one on the same widget), so an ``*_init`` wires by hand on every call and
        what the dead instance left is dropped. The last connection is remembered
        on *owner* and dropped by the handle ``connect`` returned: a blanket
        ``disconnect()`` would take the widget's own connections with it, and by
        handler Maya's Qt (PySide 6.5) often refuses a method, leaving both to
        answer. A function is dropped by itself first: by the handle alone that Qt
        keeps it, and with it the dead instance a lambda closes over.

        Parameters:
            owner (QObject): What emits: a widget, a delegate, a timer.
            **handlers: ``signal name=handler``. A signal *owner* lacks is skipped.

        Example:
            Signals.rewire(table, itemChanged=self._edited, itemSelectionChanged=self._picked)
        """
        wired = owner.__dict__.setdefault("_rewired", {})
        for name, handler in handlers.items():
            signal = getattr(owner, name, None)
            if signal is None:
                continue
            if name in wired:
                connection, function = wired[name]
                if function is not None:
                    with contextlib.suppress(TypeError, RuntimeError, SystemError):
                        signal.disconnect(function)
                QtCore.QObject.disconnect(connection)
            function = None if inspect.ismethod(handler) else handler
            wired[name] = signal.connect(handler), function


class Cancelable:
    """Decorator: enable cooperative cancel + warning dialog for a heavy slot.

    Apply to slot methods that do bulk synchronous work the user might
    want to abort mid-flight. The Switchboard dispatcher runs a decorated
    slot inside a :class:`~pythontk.CancelScope` — the same object the
    progress bar reports into — and wraps it in
    :func:`pythontk.ExecutionMonitor.execution_monitor`, which:

    * shows a "still running…" dialog (Keep Waiting / Cancel) after
      ``timeout`` seconds,
    * lets the user hold Esc to request cancellation,
    * spawns a near-cursor spinner subprocess (separate process,
      animates regardless of the main-thread event loop) after the
      threshold lapses.

    **Cancellation is cooperative.** Requesting it sets a flag; the slot
    stops at its next checkpoint. A slot gets checkpoints for free by
    reporting progress (``sb.progress`` → ``update()`` returns ``False``
    once cancelled), and helpers nested arbitrarily deep can add one with
    ``ptk.CancelScope.check()`` without taking a scope parameter. A slot
    that is one monolithic host call has no checkpoint and therefore
    cannot be stopped — the dialog says so rather than pretending.

    Plain (undecorated) slots run without any of this — the dispatcher's
    universal wait cursor is the only feedback. Restricting the
    monitor to opt-in slots avoids the per-invocation cost of spawning
    the monitor thread for every UI interaction.

    Example::

        @Cancelable(60)
        def tb016(self, widget):
            # Heavy: scan every animated transform in the scene.
            with self.sb.progress(text="Scanning") as update:
                for i, obj in enumerate(objects):
                    if not update(i + 1):
                        break          # user cancelled
                    scan(obj)

        @Cancelable(300, message="Texture optimization", rollback=True)
        def tb022(self, widget):
            mtk.MapOptimizer.batch_optimize_maps(...)

    Args:
        timeout: Seconds before the warning dialog appears. Must be > 0.
        message: Optional human-readable description used in the dialog
            and logger output. Defaults to a generic message built from
            the slot name.
        rollback: Ask the host to undo a cancelled run (Maya: the
            dispatcher's undo chunk). Opt-in, because a cancelled slot
            that already cleans up after itself would be undone twice,
            and some host operations are not safely undoable. Ignored
            when the host provides no transaction.
    """

    def __init__(
        self,
        timeout: float,
        *,
        message: Optional[str] = None,
        rollback: bool = False,
    ):
        if not (isinstance(timeout, (int, float)) and timeout > 0):
            raise ValueError(
                f"Cancelable(timeout=...): timeout must be a positive number, "
                f"got {timeout!r}"
            )
        self.timeout = float(timeout)
        self.message = message
        self.rollback = bool(rollback)

    def __call__(self, func: Callable) -> Callable:
        func._cancelable_meta = {
            "timeout": self.timeout,
            "message": self.message,
            "rollback": self.rollback,
        }
        return func


class _ThreadSafeLogProxy(QtCore.QObject):
    """Marshal log calls from the monitor thread onto the main thread.

    :class:`~pythontk.ExecutionMonitor` logs from its background thread. The
    ecosystem's ``LoggingMixin`` routes records into Qt panel sinks, and
    touching a widget from a non-GUI thread crashes the host — so the raw
    logger cannot be handed across. A queued signal hands the record back to
    the thread that owns the widgets.

    Records emitted while the main thread is blocked are delivered when it
    next services its event loop (typically when the slot returns); the
    long-execution dialog is a separate process and still appears on time.
    """

    _record = QtCore.Signal(str, str)

    def __init__(self, logger):
        super().__init__()
        self._logger = logger
        # AutoConnection: direct on the main thread, queued from the monitor.
        self._record.connect(self._write)

    def _write(self, level: str, message: str):
        try:
            getattr(self._logger, level, self._logger.info)(message)
        except Exception:
            pass

    def debug(self, message):
        self._record.emit("debug", str(message))

    def info(self, message):
        self._record.emit("info", str(message))

    def warning(self, message):
        self._record.emit("warning", str(message))

    def error(self, message):
        self._record.emit("error", str(message))

    def critical(self, message):
        self._record.emit("critical", str(message))


class SlotWrapper:
    """Wrapper class for slots to handle argument injection, history tracking, debounce, and timeout monitoring.

    Debounce
    --------
    If ``widget.debounce`` is set to a positive integer (milliseconds) --
    a Python attribute, or a ``debounce`` dynamic property declared in the
    .ui -- the slot call is deferred until that many ms elapse without
    another signal.  Each new signal restarts the timer so rapid changes
    (e.g. spinner increments) coalesce into a single slot invocation. A
    widget that exposes ``adjusting`` (the uitk spin boxes: a mouse button
    held on the box, an edit typed but not yet committed) holds the call
    while it is True, so the slot runs once the user is done adjusting.
    """

    # Class-level cache: slot FUNCTION object -> (param_names frozenset,
    # wants_widget bool). Keyed on the underlying function (``__func__``), NOT
    # ``id(slot)``: ``slot`` is a bound method produced fresh by ``getattr`` on
    # every dispatch, bound methods are freelisted in CPython, and their ids are
    # reused immediately once the transient SlotWrapper dies — so an id-keyed
    # cache can serve a stale signature for a *different* slot (wrong/absent
    # widget injection). A WeakKeyDictionary on the function object (which lives
    # as long as its class) both avoids id reuse and self-evicts when the
    # defining class is dropped.
    _sig_cache: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()

    @staticmethod
    def _slot_busy_opt_out(widget, sb) -> bool:
        """True when the slot dispatcher should skip the busy-cursor change.

        Rapid-fire signals (sliders, text-changed) set
        ``widget.no_busy_indicator = True`` to avoid flashing the cursor on
        every event. The UI may also set ``ui.no_busy_indicator`` to
        suppress for an entire window. Defensive: a misbehaving ``@property``
        must not propagate into slot dispatch.
        """
        try:
            if getattr(widget, "no_busy_indicator", False):
                return True
        except Exception:
            pass
        ui = getattr(sb, "active_ui", None)
        if ui is None:
            ui = getattr(sb, "_current_ui", None)
        try:
            if ui is not None and getattr(ui, "no_busy_indicator", False):
                return True
        except Exception:
            pass
        return False

    def __init__(self, slot, widget, switchboard):
        self.slot = slot
        self.widget = widget
        self.sb = switchboard
        self._debounce_timer = None
        self._debounce_args = None
        self._debounce_kwargs = None

        # Cache inspect.signature per slot function to avoid repeated
        # introspection. Key on the underlying function object so id reuse of
        # transient bound methods can never surface a stale entry (see
        # _sig_cache docstring). Callables without a __func__ (or that can't be
        # weak-referenced) simply skip the cache rather than risk a bad key.
        func = getattr(slot, "__func__", slot)
        cached = None
        try:
            cached = SlotWrapper._sig_cache.get(func)
        except TypeError:  # func not weak-referenceable
            func = None
        if cached is not None:
            self.param_names, self.wants_widget = cached
        else:
            sig = inspect.signature(slot)
            self.param_names = frozenset(sig.parameters.keys())
            self.wants_widget = "widget" in self.param_names
            if func is not None:
                with contextlib.suppress(TypeError):
                    SlotWrapper._sig_cache[func] = (
                        self.param_names,
                        self.wants_widget,
                    )

    def _get_timeout(self):
        """Resolve the cancel-timeout for this slot, if any.

        Resolution order (first wins):

        1. ``widget.slot_timeout`` — per-widget runtime override.
        2. :class:`Cancelable` decorator metadata — declared at the slot
           definition site (``@Cancelable(timeout=N)``).
        3. ``ui.default_slot_timeout`` — opt-in UI-wide fallback. No
           longer set automatically by the marking menu; only honored
           when a UI explicitly sets it.

        Returns ``None`` when no source provides a timeout — that's the
        normal path for plain slots, which run without monitor overhead
        and rely only on the dispatcher's wait cursor for feedback.
        """
        # 1. per-widget runtime override
        timeout = getattr(self.widget, "slot_timeout", None)

        # 2. decorator metadata (``@Cancelable(timeout=N)``)
        if timeout is None:
            meta = getattr(self.slot, "_cancelable_meta", None)
            if isinstance(meta, dict):
                timeout = meta.get("timeout")

        # 3. UI-wide fallback (only when a host has explicitly opted in)
        if (
            timeout is None
            and hasattr(self.widget, "ui")
            and hasattr(self.widget.ui, "default_slot_timeout")
        ):
            timeout = self.widget.ui.default_slot_timeout

        if timeout:
            self.sb.logger.debug(
                f"Resolved timeout for {self.widget.objectName()}: {timeout}"
            )

        return timeout

    def __call__(self, *args, **kwargs):
        """The method called by the Qt Signal."""

        # Argument Injection Logic
        if self.wants_widget and "widget" not in kwargs:
            kwargs["widget"] = self.widget

        # Filter kwargs to match signature (prevents TypeErrors)
        filtered_kwargs = {k: v for k, v in kwargs.items() if k in self.param_names}

        # Debounce: defer the call if the widget requests it
        debounce_ms = self._debounce_ms()
        if debounce_ms > 0:
            self._debounce_args = args
            self._debounce_kwargs = filtered_kwargs
            if self._debounce_timer is None:
                from qtpy.QtCore import QTimer

                self._debounce_timer = QTimer(self.widget)
                self._debounce_timer.setSingleShot(True)
                self._debounce_timer.timeout.connect(self._flush_debounce)
            self._debounce_timer.setInterval(int(debounce_ms))
            self._debounce_timer.start()
            return None

        return self._invoke(*args, **filtered_kwargs)

    def _debounce_ms(self):
        """The widget's debounce window in ms: its ``debounce`` attribute
        when set (0 switches it off), else the ``debounce`` dynamic
        property a .ui can declare; 0 without either."""
        value = getattr(self.widget, "debounce", None)
        if value is None:
            try:
                value = self.widget.property("debounce")
            except (AttributeError, RuntimeError):
                value = None
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    def _widget_adjusting(self):
        """Is the widget still being adjusted? Widgets opt in by exposing
        ``adjusting`` (a mouse button held on a spin box, a typed edit not
        yet committed); the debounced call waits while it is True."""
        try:
            return bool(getattr(self.widget, "adjusting", False))
        except (AttributeError, RuntimeError):
            return False

    def _flush_debounce(self):
        """Execute the deferred slot call after the debounce timer fires --
        or look again after another window while the widget reports it is
        still being adjusted."""
        if self._widget_adjusting() and self._debounce_timer is not None:
            self._debounce_timer.start()
            return
        args = self._debounce_args or ()
        kwargs = self._debounce_kwargs or {}
        self._debounce_args = None
        self._debounce_kwargs = None
        self._invoke(*args, **kwargs)

    def _invoke(self, *args, **kwargs):
        """Execute the slot with history tracking and optional timeout.

        Universal feedback: switches the application override-cursor to
        :data:`Qt.WaitCursor` for the slot's duration. The cursor is
        OS-managed and animates regardless of whether the slot blocks
        the Qt event loop (Maya ``cmds.*``, Max maxops, etc.) — the one
        feedback affordance that survives a frozen main thread. Slots
        that want richer in-widget feedback (status text, progress bar,
        indeterminate "tick" indicator) opt in cooperatively via
        :meth:`Switchboard.progress` / :meth:`Footer.progress`, which
        drive :meth:`ProgressBar.update_progress` — that method calls
        ``QApplication.processEvents`` per tick to keep the bar
        responsive between work chunks.

        Per-slot opt-out via ``widget.no_busy_indicator = True`` (or on
        the UI) is honored for rapid-fire signals.
        """

        # History Tracking. slot_history keeps bare methods (back-compat:
        # prev_slot consumers read __doc__/__name__ off them). The live wrapper
        # — which carries the widget context repeat_last() needs — is captured
        # separately. Suppressed while repeat_last() re-dispatches so a repeat
        # bound as a slot can't capture itself.
        self.sb.slot_history(add=self.slot)
        if not getattr(self.sb, "_suppress_slot_capture", False):
            self.sb._last_slot_wrapper = self
            # Capture the exact args/kwargs this slot ran with so repeat_last()
            # can replay it faithfully. Many slots take a signal payload as a
            # required positional (e.g. a list slot's clicked ``item``); a bare
            # wrapper() re-call would drop it and raise TypeError.
            self._last_invocation_args = args
            self._last_invocation_kwargs = kwargs

        # Wait cursor for the slot's duration — ``CursorManager.busy``: an
        # owned entry on Qt's override stack, removed on exit wherever it
        # sits (never the top of the stack blind), and suspended while a
        # native modal dialog blocks the app (Maya fileDialog2, OS pickers —
        # interactive, so the hourglass would be wrong over them). The cursor
        # is OS-driven so it animates even when Maya's cmds.* holds the Qt
        # event loop. A cursor failure never blocks dispatch: the scope
        # swallows its own errors.
        if SlotWrapper._slot_busy_opt_out(self.widget, self.sb):
            busy = contextlib.nullcontext()
        else:
            busy = CursorManager.busy()

        with busy:
            timeout = self._get_timeout()
            if timeout and timeout > 0:
                return self._invoke_cancelable(timeout, *args, **kwargs)
            return self.slot(*args, **kwargs)

    def _invoke_cancelable(self, timeout, *args, **kwargs):
        """Run a ``@Cancelable`` slot inside a scope, monitor and transaction.

        The scope is *activated* for the call, which is what makes the rest of
        the stack cooperate without being passed anything: ``sb.progress``
        adopts it in ``ProgressBar.start_task``, and any depth of nested helper
        can reach it via ``ptk.CancelScope.check()``.

        Both consumption styles land here. A slot that breaks out of its loop
        returns normally with ``scope.cancelled`` set; one that lets
        :class:`~pythontk.OperationCancelled` propagate is caught below. Either
        way the same cleanup runs, so rollback and reporting can't depend on
        which style the slot author picked.
        """
        meta = getattr(self.slot, "_cancelable_meta", None)
        meta = meta if isinstance(meta, dict) else {}
        # Honor a custom message from @Cancelable(message=...) when one was
        # supplied; otherwise build a generic one from the slot identity.
        label = meta.get("message") or (
            f"Slot '{self.slot.__name__}' on '{self.widget.objectName()}'"
        )
        rollback = bool(meta.get("rollback"))

        provider = CancelManager.provider()
        scope = CancelManager.new_scope(label)

        if rollback and not getattr(provider, "supports_rollback", False):
            # Say so once, up front. A slot author who asked for rollback is
            # relying on it; silently not doing it would let them ship a slot
            # that leaves partial work behind in this host.
            self.sb.logger.warning(
                f"'{label}' requested rollback, but the '{provider.name}' host "
                "cannot undo a cancelled operation; partial changes will "
                "remain if it is cancelled."
            )

        token = None
        try:
            token = provider.begin(scope, label, rollback=rollback)
        except Exception as e:
            self.sb.logger.debug(f"Cancel provider failed to open a bracket: {e}")

        cancelled_by_exception = False
        ran_to_completion = False
        try:
            monitored_slot = ptk.ExecutionMonitor.execution_monitor(
                threshold=timeout,
                message=label,
                logger=_ThreadSafeLogProxy(self.sb.logger),
                allow_escape_cancel=True,
                indicator=True,
                cancel_scope=scope,
            )(self.slot)

            with scope.activate():
                outcome = monitored_slot(*args, **kwargs)
            # Only reached when the slot returned normally; the report below
            # distinguishes "ignored the cancel and finished" from "died".
            ran_to_completion = True
            return outcome

        except ptk.OperationCancelled:
            cancelled_by_exception = True
            return None
        except KeyboardInterrupt:
            # Only reachable via the dialog's explicit *Force Stop* button,
            # which the user chose knowing the operation can't stop cleanly.
            self.sb.logger.warning(
                f"Execution of {self.slot.__name__} force-stopped by user."
            )
            return None
        finally:
            # ``consumed``, NOT ``cancelled``: the flag being set only means a
            # stop was requested, and a slot with no cooperative checkpoints
            # runs to completion with it set behind it. Treating that as a
            # cancellation would hand ``rollback=True`` a fully-completed run
            # to undo -- destroying work the user never asked to lose, which
            # is far worse than not offering rollback at all. ``consumed`` is
            # True only once a checkpoint actually reported the stop, which is
            # the only evidence the slot could have abandoned anything.
            was_cancelled = cancelled_by_exception or scope.consumed
            try:
                provider.end(token, cancelled=was_cancelled, rollback=rollback)
            except Exception as e:
                self.sb.logger.error(
                    f"Cancel provider failed to close cleanly: {e}", exc_info=True
                )
            if was_cancelled:
                self.sb.logger.warning(f"'{label}' cancelled by user ({scope.reason}).")
                self._report_cancelled(label)
            elif scope.cancelled and ran_to_completion:
                # Requested but never consumed, and the slot returned normally:
                # it reached no checkpoint and finished. Saying nothing would
                # recreate the complaint this whole mechanism exists to answer
                # -- "I pressed Esc and nothing happened" -- so name the reason
                # instead of leaving the user to guess, and be explicit that
                # the work FINISHED, since that is what decides whether they
                # need to undo anything. Gated on returning normally: a slot
                # that raised did not run to completion, and claiming it did
                # would send them looking for changes that were never made.
                self.sb.logger.warning(
                    f"'{label}' could not be cancelled: it reached no "
                    "checkpoint, so it ran to completion. Report progress "
                    "(sb.progress) or call ptk.CancelScope.check() inside the "
                    "slot to make it interruptible."
                )

    def _report_cancelled(self, label):
        """Surface the cancellation in the UI's footer, when it has one."""
        try:
            ui = getattr(self.sb, "active_ui", None) or getattr(
                self.sb, "_current_ui", None
            )
            footer = getattr(ui, "footer", None) if ui is not None else None
            if footer is not None and hasattr(footer, "setStatusText"):
                footer.setStatusText("Cancelled")
        except Exception:
            pass


class _Slots:
    """Slot resolution and signal-slot wiring behind the Switchboard: slot
    classes and their instances, deferred widget init, signal connection and the
    slot dispatch history ``repeat_last`` replays. Owns that history; reads the
    Switchboard (registries, slot instances, the missing-slot hook, its
    ``default_signals``) at call time.
    """

    #: The class default of the Switchboard's ``default_signals``; the wiring
    #: reads the Switchboard's, so one reassigned there reaches it.
    default_signals = {
        QtWidgets.QAction: "triggered",
        QtWidgets.QCheckBox: "toggled",
        QtWidgets.QComboBox: "currentIndexChanged",
        QtWidgets.QDateEdit: "dateChanged",
        QtWidgets.QDateTimeEdit: "dateTimeChanged",
        QtWidgets.QDial: "valueChanged",
        QtWidgets.QDoubleSpinBox: "valueChanged",
        QtWidgets.QLabel: "released",
        QtWidgets.QLineEdit: "textChanged",
        QtWidgets.QListWidget: "itemClicked",
        QtWidgets.QMenu: "triggered",
        QtWidgets.QMenuBar: "triggered",
        QtWidgets.QProgressBar: "valueChanged",
        QtWidgets.QPushButton: "clicked",
        QtWidgets.QRadioButton: "toggled",
        QtWidgets.QScrollBar: "valueChanged",
        QtWidgets.QSlider: "valueChanged",
        QtWidgets.QSpinBox: "valueChanged",
        QtWidgets.QStackedWidget: "currentChanged",
        QtWidgets.QTabBar: "currentChanged",
        QtWidgets.QTabWidget: "currentChanged",
        QtWidgets.QTableWidget: "cellChanged",
        QtWidgets.QTextEdit: "textChanged",
        QtWidgets.QTimeEdit: "timeChanged",
        QtWidgets.QToolBox: "currentChanged",
        QtWidgets.QTreeWidget: "itemClicked",
    }

    def __init__(self, sb):
        self._sb = sb
        # Previously-called slots (bound methods). Strong refs — a slot's
        # lifetime is tied to its UI, which the UI history already governs.
        self._slot_history = History(
            maxlen=200, key=lambda m: m.__name__, filter_unmapped=True
        )
        # Last slot invocation, captured as its live SlotWrapper (widget context
        # intact) so repeat_last() can re-run it. The slot_history above keeps
        # bare methods for back-compat; the wrapper is what knows how to invoke.
        self.last_wrapper = None
        # Set while repeat_last() re-dispatches so the re-run doesn't overwrite
        # the captured wrapper (a repeat bound as a slot would capture itself).
        self.suppress_capture = False

    def get_default_signals(self, widget: QtWidgets.QWidget) -> set:
        signals = set()
        for widget_type, signal_name in self._sb.default_signals.items():
            if isinstance(widget, widget_type):
                signal = getattr(widget, signal_name, None)
                if signal is not None:
                    signals.add(signal)
        return signals

    def get_available_signals(self, widget, derived=True, exc=None):
        signals = set()
        clss = widget if isinstance(widget, type) else type(widget)
        signal_type = type(QtCore.Signal())
        for subcls in clss.mro():
            for k, v in sorted(vars(subcls).items()):
                if isinstance(v, signal_type):
                    # derived=False keeps only signals defined on the given class
                    # itself; exc drops signals defined on any excluded class.
                    if (not derived and subcls is not clss) or (
                        exc and (subcls in exc or subcls.__name__ in exc)
                    ):
                        continue
                    signals.add(k)
        return signals

    def find_slots_class(
        self, base_name: str, allow_sole_fallback: bool = False
    ) -> Optional[Type]:
        """Resolve the slot class for ``base_name``.

        ``allow_sole_fallback`` enables the explicit single-class binding (step
        3): only the slot-*creation* callers — which already hold a real,
        registered UI — opt in. The UI-*resolution* caller
        (``_resolve_ui_using_slots``) leaves it ``False`` so an unknown attribute
        still raises ``AttributeError`` instead of fabricating a phantom UI from
        the sole class.
        """
        # 1. Try resolving by class name (Standard convention)
        try_names = self._sb.get_slot_class_names(base_name)

        self._sb.logger.debug(f"[find_slots_class] Looking for classes: {try_names}")

        for name in try_names:
            cls = self._sb.registry.slot_registry.get(
                classname=name, return_field="classobj"
            )
            if cls:
                self._sb.logger.debug(
                    f"[find_slots_class] Resolved class '{name}' to {cls}"
                )
                return cls

        # 2. Try resolving by module/file name (Fallback)
        # Look for files like <name>Slots.py or <name>_slots.py and use the first class found in them
        try_files = self._sb.get_slot_file_names(base_name)
        self._sb.logger.debug(f"[find_slots_class] Looking for files: {try_files}")

        for name in try_files:
            # Check assuming standard .py extension.
            # get() returns the first match unless distinct is specified, which works for us
            # as we want a class from that file.
            cls = self._sb.registry.slot_registry.get(
                filename=f"{name}.py", return_field="classobj"
            )
            if cls:
                self._sb.logger.debug(
                    f"[find_slots_class] Resolved file '{name}.py' to {cls}"
                )
                return cls

        # 3. Explicit single-class binding (convention-independent fallback).
        # A Switchboard built for one panel has exactly one registered slot
        # class; honor it for that panel's UI even when the class name doesn't
        # follow the <ui-basename> convention — i.e. an explicit
        # ``slot_source=SomeSlots`` passed to the constructor is respected
        # regardless of name. Restricted to the unambiguous single-class case,
        # so multi-UI apps (which rely on name-matching to pick the right class)
        # are unaffected; name/file matching above still takes precedence. Only
        # the slot-creation callers opt in (see ``allow_sole_fallback``) — the
        # UI-name resolver must NOT, or any unknown attribute would resolve.
        if allow_sole_fallback:
            registered = [
                c
                for c in (
                    self._sb.registry.slot_registry.get(return_field="classobj") or []
                )
                if c is not None
            ]
            unique = list(dict.fromkeys(registered))
            if len(unique) == 1:
                self._sb.logger.debug(
                    f"[find_slots_class] No name match for '{base_name}'; binding "
                    f"the sole registered slot class {unique[0]}"
                )
                return unique[0]

        return None

    def slots_instantiated(self, key: str) -> bool:
        return key in self._sb.slot_instances and not isinstance(
            self._sb.slot_instances.raw(key), self._sb.slot_instances.Placeholder
        )

    def get_slots_instance(self, ui: Union[str, QtWidgets.QWidget]) -> Optional[object]:
        if isinstance(ui, str):
            ui = self._sb.get_ui(ui)

        key = self._sb.get_base_name(ui.objectName())

        # Check if already instantiated
        if self._sb.slots_instantiated(key):
            return self._sb.slot_instances[key]

        # Check if creation is in progress using placeholder metadata
        placeholder = self._sb.slot_instances.get_placeholder(key)
        if placeholder and placeholder.meta.get("creation_in_progress", False):
            self._sb.logger.debug(
                f"[get_slots_instance] [{ui.objectName()}] Slots creation already in progress"
            )
            return None

        # Find and create the slots instance. ``ui`` is a real registered UI
        # here, so honor an explicit single slot class even on a name mismatch.
        slots_cls = self.find_slots_class(key, allow_sole_fallback=True)
        if slots_cls:
            try:
                # Set creation in progress flag
                if not placeholder:
                    placeholder = self._sb.slot_instances.Placeholder(
                        slots_cls, meta={"creation_in_progress": True}
                    )
                    self._sb.slot_instances.set_placeholder(key, placeholder)
                else:
                    placeholder.meta["creation_in_progress"] = True

                self._sb.logger.debug(
                    f"[get_slots_instance] [{ui.objectName()}] Creating slots instance"
                )
                instance = self.create_slots_instance(ui, slots_cls)
                return instance
            finally:
                # Clear flag in case the placeholder still exists
                placeholder = self._sb.slot_instances.get_placeholder(key)
                if placeholder and "creation_in_progress" in placeholder.meta:
                    placeholder.meta["creation_in_progress"] = False

        return None

    def _get_deferred_widgets(self, key: str) -> list:
        """Helper method to extract deferred widgets from a placeholder."""
        placeholder = self._sb.slot_instances.get_placeholder(key)
        if placeholder and "deferred_widgets" in placeholder.meta:
            return placeholder.meta.get("deferred_widgets", [])
        return []

    def create_slots_instance(
        self, ui: QtWidgets.QWidget, slots_cls: Type
    ) -> Optional[object]:
        """Create and initialize a new slots instance."""
        key = self._sb.get_base_name(ui.objectName())
        self._sb.logger.debug(
            f"[{ui.objectName()}] Creating slots instance: {slots_cls}"
        )

        try:
            # Get deferred widgets BEFORE creating the instance
            deferred_widgets = self._get_deferred_widgets(key)

            # Ensure the UI is accessible via loaded_ui during construction.
            # When resolution uses WeakValueDictionary, the entry can be lost
            # before the slots constructor accesses it (e.g. loaded_ui.<name>).
            # Only pre-store when the base name matches the objectName (no tags
            # stripped).  For tagged UIs like "display#submenu", storing under
            # the base name "display" clobbers the resolution path for the
            # standalone "display" UI, causing slots to get the wrong self.ui.
            if key == ui.objectName() and not self._sb.loaded_ui.has(key):
                self._sb.loaded_ui[key] = ui

            instance = slots_cls(switchboard=self._sb)

            # Register shortcuts
            self._sb.register_slots_shortcuts(ui, instance)

            # Update storage
            self._sb.slot_instances[key] = instance
            ui.connected_slots["default"] = instance

            # Process deferred widgets AFTER instance is created
            self.process_deferred_widgets(ui, deferred_widgets)

            return instance
        except Exception as e:
            # Use logger's built-in spam prevention with a custom cache key
            cache_key = (
                f"{slots_cls.__name__ if slots_cls else 'Unknown'}_{type(e).__name__}"
            )
            deferred_count = (
                len(deferred_widgets) if "deferred_widgets" in locals() else 0
            )
            # Resolve names defensively: a deferred wrapper may itself be the
            # dead C++ object that triggered this failure, so fall back to the
            # name stamped at defer time rather than re-raising while logging.
            deferred_names = []
            if "deferred_widgets" in locals() and deferred_widgets:
                for w in deferred_widgets:
                    try:
                        deferred_names.append(w.objectName())
                    except (RuntimeError, AttributeError):
                        deferred_names.append(
                            getattr(w, "_deferred_object_name", "<deleted>")
                        )
            error_message = (
                f"[_create_slots_instance] [{ui.objectName()}] Failed to create slots instance for '{key}':\n"
                f"  Error: {type(e).__name__}: {e}\n"
                f"  Slots Class: {slots_cls.__name__ if slots_cls else 'Unknown'} "
                f"(from {getattr(slots_cls, '__module__', 'Unknown') if slots_cls else 'Unknown'})\n"
                f"  Deferred Widgets: {deferred_count} widgets - {deferred_names}\n"
                f"  Traceback:\n{traceback.format_exc()}"
            )
            self._sb.logger.error_once(error_message, cache_key=cache_key)
            return None

    def perform_slot_init(self, ui: QtWidgets.QWidget, widget: QtWidgets.QWidget):
        """Initialize a slot for a widget."""
        # Only skip if already initialized AND not refreshing
        if getattr(widget, "is_initialized", False) and not getattr(
            widget, "refresh_on_show", False
        ):
            self._sb.logger.debug(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Already initialized, skipping"
            )
            return

        slots = self._sb.get_slots_instance(ui)
        if not slots:
            self._sb.logger.debug(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] No slots instance found"
            )
            return

        # Check for and call the widget-specific init method
        name = widget.objectName()
        slot_func = getattr(slots, f"{name}{self._sb.INIT_SUFFIX}", None)
        if isinstance(widget, QtWidgets.QAbstractButton) and (
            slot_func or callable(getattr(slots, name, None))
        ):  # the panel's own, so its icon can be changed by itself
            base_name = self._sb.get_base_name(ui.objectName())
            IconManager.name_button(widget, f"{base_name}/{name}")
        if slot_func:
            try:
                slot_func(widget)
                self._sb.logger.debug(
                    f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Init method executed"
                )
            except Exception as e:
                # exc_info: the message alone names no file or line to fix.
                self._sb.logger.error(
                    f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Error in init method: {e}",
                    exc_info=True,
                )
        else:
            self._sb.logger.debug(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] No init method found"
            )

        try:  # Connect widget signals to slots
            widget.connect_slot()
        except Exception as e:
            self._sb.logger.error(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Error connecting slot: {e}",
                exc_info=True,
            )

        # Mark widget as initialized
        widget.is_initialized = True

        try:  # Register child widgets
            self._sb.logger.debug(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Calling register_children .."
            )
            widget.register_children()
            self._sb.logger.debug(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Finished registering children from slot init"
            )
        except Exception as e:
            self._sb.logger.error(
                f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Error registering children: {e}",
                exc_info=True,
            )

        self._sb.logger.debug(
            f"[_perform_slot_init] [{ui.objectName()}.{widget.objectName()}] Slot initialization complete"
        )

    def _perform_state_init(
        self, ui: QtWidgets.QWidget, widget: QtWidgets.QWidget
    ) -> None:
        """Initialize widget state: capture default value then restore persistent state.

        This is separated from _perform_slot_init to allow batch processing:
        all widgets complete their slot initialization (including configuration
        in slots class __init__) before any state operations occur.

        Parameters:
            ui: The parent UI widget.
            widget: The widget to initialize state for.
        """
        # Skip if widget doesn't support state restoration
        if not getattr(widget, "restore_state", False):
            return

        # Capture widget default AFTER init (which may populate/configure widget)
        # but BEFORE restoring persistent state
        try:
            ui.state.capture_default(widget)
            self._sb.logger.debug(
                f"[_perform_state_init] [{ui.objectName()}.{widget.objectName()}] Default captured"
            )
        except Exception as e:
            self._sb.logger.debug(
                f"[_perform_state_init] [{ui.objectName()}.{widget.objectName()}] Error capturing default: {e}"
            )

        # Restore widget state from persistent storage
        try:
            widget.perform_restore_state()
            self._sb.logger.debug(
                f"[_perform_state_init] [{ui.objectName()}.{widget.objectName()}] State restored"
            )
        except Exception as e:
            self._sb.logger.error(
                f"[_perform_state_init] [{ui.objectName()}.{widget.objectName()}] Error restoring state: {e}",
                exc_info=True,
            )

    def revive_deferred_widget(
        self, ui: QtWidgets.QWidget, widget: QtWidgets.QWidget
    ) -> Optional[QtWidgets.QWidget]:
        """Return a live wrapper for a deferred widget, re-resolving if stale.

        A widget registered/deferred during a slots ``__init__`` can be
        reparented before it is processed — most commonly by an option-box wrap
        (e.g. ``add_reset_buttons``), which moves the widget into a container and
        invalidates the Python wrapper captured at defer time. The underlying
        QWidget still exists, so re-resolve it by the name stamped in
        ``_add_to_placeholder`` and repair the switchboard bookkeeping (the
        ``ui.<name>`` attribute and ``ui.widgets`` set, both of which still hold
        the dead wrapper) so downstream ``self.ui.<name>`` access also lands on
        the live wrapper.

        Returns the live widget, or ``None`` if it can't be recovered — the
        caller then skips it rather than crashing the whole panel open.
        """
        if self._sb._widget_is_alive(widget):
            return widget

        try:
            name = getattr(widget, "_deferred_object_name", None)
        except (RuntimeError, AttributeError):
            name = None
        if not name:
            return None

        fresh = self._sb._get_widget_from_ui(ui, name)
        if fresh is None or not self._sb._widget_is_alive(fresh):
            return None

        # Drop the dead wrapper and (re)register the live one. register_widget
        # re-points the ui.<name> attribute, re-adds to ui.widgets, and runs the
        # widget's init (now that the slots instance exists) — the subsequent
        # init phases below are then idempotent no-ops for it.
        ui.widgets.discard(widget)
        if fresh not in ui.widgets:
            ui.register_widget(fresh)

        self._sb.logger.debug(
            f"[_revive_deferred_widget] [{ui.objectName()}.{name}] "
            "re-resolved a reparented deferred widget"
        )
        return fresh

    def process_deferred_widgets(
        self, ui: QtWidgets.QWidget, deferred_widgets: list
    ) -> None:
        """Process deferred widgets for initialization."""
        if not deferred_widgets:
            self._sb.logger.debug(
                f"[_process_deferred_widgets] [{ui.objectName()}] No deferred widgets to process"
            )
            return

        # Re-resolve any widget whose wrapper was invalidated by a reparent
        # (e.g. an option-box wrap) after it was deferred, so neither the
        # logging below nor the init phases touch a dead C++ object — that would
        # otherwise abort the entire panel open. Unrecoverable widgets are
        # dropped rather than allowed to crash the batch.
        revived = []
        for widget in deferred_widgets:
            live = self.revive_deferred_widget(ui, widget)
            if live is not None:
                revived.append(live)
        deferred_widgets = revived
        if not deferred_widgets:
            return

        self._sb.logger.debug(
            f"[_process_deferred_widgets] [{ui.objectName()}] Processing deferred widgets: {[w.objectName() for w in deferred_widgets]}"
        )

        # Suppress QSettings writes for the whole batch. The immediate
        # init_slot path blocks each widget's signals around slot-init +
        # restore (so an init-time value change can't echo back as a save
        # before the persisted value is restored). The deferred batch ran
        # *unblocked*, so a widget whose ``*_init`` mutates its value
        # (``addItems`` flips a combo to index 0, ``setChecked`` fires
        # ``toggled``) persisted that post-init default over the stored
        # value before Phase 2 restored it — values silently reset to
        # defaults. Suppressing saves across both phases closes that gap
        # without changing whether slots fire (restore stays per
        # ``block_signals_on_restore``).
        state = getattr(ui, "state", None)
        suppress = getattr(state, "suppress_save", None)
        ctx = suppress() if callable(suppress) else contextlib.nullcontext()
        with ctx:
            # Phase 1: Run slot initialization for ALL deferred widgets first
            # This allows slots class __init__ to complete all widget configuration
            # before any state operations occur
            for widget in deferred_widgets:
                try:
                    self.perform_slot_init(ui, widget)
                except Exception as e:
                    self._sb.logger.error(
                        f"[_process_deferred_widgets] [{ui.objectName()}.{widget.objectName()}] Failed slot init: {e}",
                        exc_info=True,
                    )

            # Phase 2: Run state initialization for ALL widgets
            # Now that all widgets are configured, capture defaults and restore state
            for widget in deferred_widgets:
                try:
                    self._perform_state_init(ui, widget)
                except Exception as e:
                    self._sb.logger.error(
                        f"[_process_deferred_widgets] [{ui.objectName()}.{widget.objectName()}] Failed state init: {e}",
                        exc_info=True,
                    )

        # Clear the deferred widgets from the placeholder
        key = self._sb.get_base_name(ui.objectName())
        placeholder = self._sb.slot_instances.get_placeholder(key)
        if placeholder and "deferred_widgets" in placeholder.meta:
            placeholder.meta["deferred_widgets"] = []
            self._sb.logger.debug(
                f"[_process_deferred_widgets] [{ui.objectName()}] Cleared deferred widgets list"
            )

    def add_to_placeholder(self, key: str, widget: QtWidgets.QWidget) -> None:
        """Add a widget to a placeholder's deferred_widgets metadata."""
        # Stamp the objectName now, while the wrapper is guaranteed live. A
        # deferred widget can be reparented before it is processed (e.g. an
        # option-box wrap via add_reset_buttons), which invalidates this Python
        # wrapper; the stamped name lets _revive_deferred_widget re-resolve a
        # fresh wrapper instead of crashing on the dead one. It is a plain
        # Python attribute, so it stays readable even after the C++ side dies.
        try:
            widget._deferred_object_name = widget.objectName()
        except (RuntimeError, AttributeError):
            pass

        placeholder = self._sb.slot_instances.get_placeholder(key)
        if placeholder:
            # Add widget to existing placeholder's metadata
            placeholder.meta.setdefault("deferred_widgets", []).append(widget)
            self._sb.logger.debug(
                f"[_add_to_placeholder] [{widget.ui.objectName()}.{widget.objectName()}] Added to placeholder metadata"
            )
        else:
            # Create new placeholder with widget in metadata. ``widget.ui`` is a
            # real registered UI, so honor an explicit single slot class here too.
            slots_cls = self.find_slots_class(key, allow_sole_fallback=True)
            if slots_cls:
                placeholder = self._sb.slot_instances.Placeholder(
                    slots_cls, meta={"deferred_widgets": [widget]}
                )
                self._sb.slot_instances.set_placeholder(key, placeholder)
                self._sb.logger.debug(
                    f"[_add_to_placeholder] [{widget.ui.objectName()}.{widget.objectName()}] Created placeholder with metadata"
                )
        self._sb.logger.debug(
            f"[_add_to_placeholder] [{widget.ui.objectName()}.{widget.objectName()}] Added to placeholder '{key}'"
        )

    def init_slot(self, widget: QtWidgets.QWidget, block_signals: bool = True) -> None:
        if not isinstance(widget, QtWidgets.QWidget):
            return

        ui = widget.ui
        key = self._sb.get_base_name(ui.objectName())

        # Fast path: if slots are already instantiated, skip placeholder/find entirely
        if self._sb.slots_instantiated(key):
            slots = self._sb.slot_instances[key]
        else:
            # Add to placeholder first, in case slot isn't ready
            self.add_to_placeholder(key, widget)
            # Then try to get or create the slots instance
            slots = self._sb.get_slots_instance(ui)

        # If slots instance exists, process immediately (not deferred)
        if slots:
            if block_signals:
                was_blocked = widget.blockSignals(True)
                try:
                    self.perform_slot_init(ui, widget)
                    self._perform_state_init(ui, widget)
                finally:
                    widget.blockSignals(was_blocked)
            else:
                self.perform_slot_init(ui, widget)
                self._perform_state_init(ui, widget)

    def call_slot(self, widget: QtWidgets.QWidget, *args, **kwargs):
        if not isinstance(widget, QtWidgets.QWidget):
            self._sb.logger.debug(f"[call_slot] Expected QWidget, got {type(widget)}")
            return

        ui_name = (
            widget.ui.objectName()
            if hasattr(widget, "ui") and widget.ui
            else "UnknownUI"
        )
        widget_name = widget.objectName()
        self._sb.logger.debug(f"[call_slot] [{ui_name}.{widget_name}] Calling slot")

        slot = self._persistent_slot_wrapper(widget)
        if slot:
            slot(*args, **kwargs)
        else:
            self._sb.logger.debug(
                f"[call_slot] [{ui_name}.{widget_name}] No callable slot found"
            )

    def _persistent_slot_wrapper(self, widget: QtWidgets.QWidget):
        """Return a SlotWrapper for *widget* that outlives the dispatch call.

        A debounced slot defers itself onto a QTimer wired to the wrapper's
        bound method, so a wrapper that dies when the caller returns takes
        the pending call with it. Prefer the wrapper already connected to
        the widget's signal (programmatic and GUI dispatch then share one
        debounce window); otherwise cache one per widget.
        """
        ui = getattr(widget, "ui", None)
        connected = getattr(ui, "connected_slots", {}).get(widget)
        if connected:
            return next(iter(connected.values()))

        try:
            cache = self._call_slot_wrappers
        except AttributeError:
            cache = self._call_slot_wrappers = weakref.WeakKeyDictionary()
        wrapper = cache.get(widget)
        if wrapper is None:
            wrapper = self._sb.get_slot(
                self._sb.get_slots_instance(ui),
                widget.objectName(),
                wrap=True,
                widget=widget,
            )
            if isinstance(wrapper, SlotWrapper):
                cache[widget] = wrapper
        return wrapper

    def get_slot(
        self,
        slot_class: object,
        slot_name: str,
        wrap: bool = False,
        widget: Optional[QtWidgets.QWidget] = None,
    ) -> Optional[Callable]:
        try:
            slot = getattr(slot_class, slot_name)
        except AttributeError:
            if widget:
                self._sb.logger.debug(
                    f"[get_slot] [{widget.ui.objectName()}.{slot_name}] Slot not found in '{slot_class.__class__.__name__}'"
                )
            else:
                self._sb.logger.debug(
                    f"[get_slot] [{slot_name}] Slot not found in '{slot_class.__class__.__name__}'"
                )
            return None
        except Exception:
            if widget:
                self._sb.logger.error(
                    f"[get_slot] [{widget.ui.objectName()}.{slot_name}] Error accessing slot in '{slot_class.__class__.__name__}':\n{traceback.format_exc()}"
                )
            else:
                self._sb.logger.error(
                    f"[get_slot] [{slot_name}] Error accessing slot in '{slot_class.__class__.__name__}':\n{traceback.format_exc()}"
                )
            return None

        if wrap and widget:
            return self._create_slot_wrapper(slot, widget)

        return slot

    def get_slot_from_widget(
        self, widget: QtWidgets.QWidget, wrap: bool = False
    ) -> Optional[Callable]:
        self._sb.logger.debug(
            f"[get_slot_from_widget] [{widget.ui.objectName()}.{widget.objectName()}] Getting slot from widget"
        )

        slot_class = self._sb.get_slots_instance(widget.ui)
        return self._sb.get_slot(
            slot_class, widget.objectName(), wrap=wrap, widget=widget
        )

    def mark_missing_slot(self, widget):
        widget.setEnabled(False)
        widget.setToolTip(
            f"Not implemented: no '{widget.objectName()}' slot for "
            f"'{widget.ui.objectName()}'."
        )

    def _slot_signal(self, widget):
        """The signal :meth:`connect_slot` wires a widget's slot to when the
        slot names none: the widget's own ``state_signal`` (a check list's
        value is its checked set, not the row ``itemClicked`` carries), else
        its type's entry in the Switchboard's ``default_signals`` -- the
        answer ``widget.default_signals()`` and persistence give."""
        return getattr(widget, "state_signal", None) or self._sb.default_signals.get(
            widget.derived_type
        )

    def notify_missing_slot(self, widget):
        hook = getattr(self._sb, "on_missing_slot", None)
        if not hook:
            return
        from uitk.widgets.menuButton import MenuButton

        if isinstance(widget, MenuButton):
            return
        if not self._slot_signal(widget):
            return
        try:
            hook(widget)
        except Exception as error:
            self._sb.logger.debug(f"[notify_missing_slot] hook raised: {error}")

    def connect_slot(self, widget, slot=None):
        ui_name = widget.ui.objectName()
        widget_name = widget.objectName()

        if not slot:
            slot = self._sb.get_slot_from_widget(widget)
            if not slot:
                self._sb.logger.debug(
                    f"[connect_slot] [{ui_name}.{widget_name}] No slot found for widget"
                )
                self._sb.notify_missing_slot(widget)
                return

        # A widget's slot is resolved by ``getattr(slots, objectName)``. When the
        # objectName collides with a non-method attribute on the slots class
        # (e.g. a footer widget stored as ``self.<objectName>``), that attribute
        # comes back here. Connecting a signal to it raised the cryptic
        # "<obj> is not a callable object". Skip with an actionable warning
        # instead — a non-callable can never be a valid slot.
        if not callable(slot):
            self._sb.logger.warning(
                f"[connect_slot] [{ui_name}.{widget_name}] Resolved slot is a "
                f"non-callable {type(slot).__name__}; the widget's objectName "
                f"collides with a non-method attribute on the slots class. "
                f"Skipping (store such widgets under a non-colliding attribute name)."
            )
            return

        signals = getattr(slot, "signals", ptk.make_iterable(self._slot_signal(widget)))

        for signal_name in signals:
            if not isinstance(signal_name, str):
                self._sb.logger.error(
                    f"[connect_slot] [{ui_name}.{widget_name}] Invalid signal type: {type(signal_name)}"
                )
                continue

            signal = getattr(widget, signal_name, None)
            if not signal:
                self._sb.logger.debug(
                    f"[connect_slot] [{ui_name}.{widget_name}] Signal '{signal_name}' not found"
                )
                continue

            # Skip if already connected
            if (
                widget in widget.ui.connected_slots
                and signal_name in widget.ui.connected_slots[widget]
            ):
                continue

            try:
                slot_wrapper = self._create_slot_wrapper(slot, widget)
                signal.connect(slot_wrapper)
                widget.ui.connected_slots.setdefault(widget, {})[signal_name] = (
                    slot_wrapper
                )
                self._sb.logger.debug(
                    f"[connect_slot] [{ui_name}.{widget_name}] Connected to signal '{signal_name}'"
                )
            except Exception as e:
                self._sb.logger.error(
                    f"[connect_slot] [{ui_name}.{widget_name}] Error connecting to signal '{signal_name}': {e}",
                    exc_info=True,
                )

    def _create_slot_wrapper(self, slot, widget):
        """Creates a wrapper object for a slot that includes the widget as a parameter if possible.

        Parameters:
            slot (callable): The slot function to be wrapped.
            widget (QWidget): The widget that the slot is connected to.

        Returns:
            SlotWrapper: The slot wrapper object.
        """
        return SlotWrapper(slot, widget, self._sb)

    def slot_history(
        self,
        index=None,
        allow_duplicates=False,
        inc=None,
        exc=None,
        add=None,
        remove=None,
        length=200,
    ):
        hist = self._slot_history
        hist.maxlen = length
        if add:
            hist.add(add)
        if remove:
            hist.remove(remove)
        return hist.get(index, allow_duplicates=allow_duplicates, inc=inc, exc=exc)

    def repeat_last(self):
        wrapper = self.last_wrapper
        if wrapper is None:
            self._sb.logger.debug("[repeat_last] No slot to repeat")
            return None
        # The slot's widget/UI was torn down since it last ran (dead C++
        # wrapper): repeating is undefined, so fail soft. Probed up front, not
        # by catching RuntimeError around the call: maya.cmds raises
        # RuntimeError for nearly every failure, so that catch also swallowed
        # the slot's own errors, and a slot that never touches its widget
        # re-ran against the dead one.
        widget = getattr(wrapper, "widget", None)
        if widget is not None and not self._sb._widget_is_alive(widget):
            self._sb.logger.debug("[repeat_last] last slot's widget is gone")
            return None
        # Replay with the exact args/kwargs the slot last ran with (incl. any
        # signal payload such as a list slot's required ``item``). Calling the
        # wrapper bare drops those and raises TypeError for slots that require
        # a positional. Go through _invoke so the wait cursor / timeout still
        # apply but debounce is bypassed (a repeat should fire immediately).
        args = getattr(wrapper, "_last_invocation_args", ())
        kwargs = getattr(wrapper, "_last_invocation_kwargs", {})
        self.suppress_capture = True
        try:
            return wrapper._invoke(*args, **kwargs)
        finally:
            self.suppress_capture = False


# --------------------------------------------------------------------------------------------

if __name__ == "__main__":
    ...

# --------------------------------------------------------------------------------------------
# Notes
# --------------------------------------------------------------------------------------------
