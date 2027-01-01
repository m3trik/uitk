# !/usr/bin/python
# coding=utf-8
"""The job a parameter panel runs in an open application: one part of :class:`~uitk.bridge.slots.ParamPanelSlots`.

A run that hands its script to an application gets a job back and does not wait
for it: the job is followed off the UI thread, so the panel and its host stay
live, and the footer and the log say how it ended.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Optional

if TYPE_CHECKING:  # annotation only; the facade imports this module
    from uitk.bridge.slots import ParamPanelSlots


class _JobFollow(object):
    """The one job a panel follows, from the send to its end.

    The application is the panel's ``JOB_APP``. An engine that queues its
    scripts answers for a job with ``follow(result)`` (wait, off the UI thread,
    saying nothing), ``conclude(task, job=)`` (its status, logged) and
    ``cancel(result)``; a panel over any other engine calls :meth:`follow` with
    a wait and an end of its own.
    """

    def __init__(self, panel: "ParamPanelSlots") -> None:
        self._panel = panel
        #: The job followed now, or None: what the send answered.
        self.running: Any = None
        #: A send waiting on the application (starting, opening its project).
        self.starting = False
        #: Cancel Script was asked for while it was starting.
        self._withdrawn = False

    def in_flight(self) -> bool:
        """Whether a send or a job is under way, said in the log. The panel
        follows one: a second would take its place, and Cancel Script would
        reach the wrong one."""
        app = self._panel.JOB_APP
        if self.starting:
            said = f"{app} is still starting or opening the project: Run again once the script is queued."
        elif self.running is not None:
            said = f"A script is still running in {app}: Run again when it ends, or stop it first (Cancel Script)."
        else:
            return False
        self._panel.bridge.logger.warning(said)
        return True

    def cancel(self) -> None:
        """Ask the application to stop the job followed."""
        bridge = self._panel.bridge
        if self.starting:
            self._withdrawn = True
            bridge.logger.info(f"{self._panel.JOB_APP} is still starting: the script is stopped as soon as it is queued.")
            return
        if self.running is None:
            bridge.logger.info(f"No script is running in {self._panel.JOB_APP}.")
            return
        bridge.cancel(self.running)

    def in_background(self, work: Callable[[], Any], then: Callable[[Any], None]) -> None:
        """Run *work* (the engine's waits: an application starting, a project
        opening) off the UI thread; *then* gets what it returned, on it."""
        panel = self._panel
        task = panel.sb.BackgroundTask(work, f"{panel.JOB_APP.lower()}-deliver")
        task.when_done(panel.ui, lambda: then(task.result()))

    def queued(self, result: Optional[Dict[str, Any]], label: str):
        """Follow the job a send answered with, when there is one.

        Parameters:
            result: The engine's answer: ``job`` once the script is queued,
                ``pending`` while the application is still starting (the engine
                then calls back with the job), else nothing was queued.
            label: The script's name, as the footer says it.

        Returns:
            BackgroundTask | None: The task following the job.
        """
        result = result or {}
        self.starting = bool(result.get("pending"))
        if self.starting:
            return None
        withdrawn, self._withdrawn = self._withdrawn, False
        if not result.get("job"):
            return None
        panel = self._panel

        def conclude(task) -> str:
            status = panel.bridge.conclude(task, job=result.get("job"))
            return f"{status.get('state', 'failed')} in {panel.JOB_APP}."

        task = self.follow(
            result, label, lambda: panel.bridge_class.follow(result), conclude
        )
        if withdrawn:
            self.cancel()
        return task

    def follow(
        self,
        job: Any,
        label: str,
        wait: Callable[[], Any],
        conclude: Callable[[Any], str],
    ):
        """Follow *job* off the UI thread until *wait* returns.

        Parameters:
            job: What the panel holds as its job until then (:attr:`running`).
            label: The job's name, as the footer says it.
            wait: Runs off the UI thread and touches no widget.
            conclude: Runs on the UI thread with the finished task, whose
                ``result()`` is what *wait* returned or raised: logs how the job
                ended and returns the footer's words for it.

        Returns:
            BackgroundTask: The task following the job.
        """
        panel = self._panel
        app = panel.JOB_APP
        footer = getattr(panel.ui, "footer", None)

        def done() -> None:
            if self.running is job:
                self.running = None
            ended = conclude(task)
            if footer is not None:
                footer.finish_progress(f"{label}: {ended}")
            panel._on_job_ended()

        self.running = job
        try:
            if footer is not None:
                footer.start_progress(text=f"{label}: running in {app}…")
            task = panel.sb.BackgroundTask(wait, f"{app.lower()}-script")
            task.when_done(panel.ui, done)
        except Exception:
            # Nothing follows the job now: the panel must not go on waiting for
            # it, nor its footer say it is running.
            self.running = None
            if footer is not None:
                footer.finish_progress(f"{label}: queued in {app}, not followed.")
            raise
        return task
