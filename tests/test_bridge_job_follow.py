# !/usr/bin/python
# coding=utf-8
"""A panel's job in an application: queued, followed off the UI thread, ended.

The half every panel that runs a script in an open application shares
(:class:`uitk.bridge._job_follow._JobFollow`, reached through
:class:`uitk.bridge.ParamPanelSlots`), over a panel never built and a task
finished by hand.
"""

import types
import unittest
from unittest import mock

from uitk.bridge import ParamPanelSlots


class _Task:
    """A ``BackgroundTask`` the test ends: ``finish()``."""

    made = []

    def __init__(self, work, name):
        self.work, self.name, self.finish = work, name, None
        self.made.append(self)

    def result(self):
        return self.work()

    def when_done(self, _parent, callback):
        self.finish = callback


class _Footer:
    def __init__(self):
        self.said, self.busy = [], False

    def start_progress(self, text=""):
        self.busy = True
        self.said.append(text)

    def finish_progress(self, text=""):
        self.busy = False
        self.said.append(text)


class _Engine:
    """What the panel asks of an engine that queues its scripts in an app."""

    def __init__(self):
        self.logger = mock.MagicMock()
        self.concluded, self.canceled = [], []

    @staticmethod
    def follow(result):
        return {"state": "done", "job": result["job"]}

    def conclude(self, task, job=None):
        self.concluded.append(job)
        return task.result()

    def cancel(self, result):
        self.canceled.append(result)


class _Panel(ParamPanelSlots):
    JOB_APP = "Easel"
    bridge_class = _Engine
    ended = 0

    def _on_job_ended(self):
        self.ended += 1


class JobFollowTestCase(unittest.TestCase):
    def setUp(self):
        _Task.made = []
        self.panel = _Panel.__new__(_Panel)
        self.panel.sb = types.SimpleNamespace(BackgroundTask=_Task)
        self.panel.ui = types.SimpleNamespace(footer=_Footer())
        self.panel._bridge = _Engine()
        self.footer, self.engine = self.panel.ui.footer, self.panel._bridge

    def warned(self):
        return [call.args[0] for call in self.engine.logger.warning.call_args_list]


class TestAQueuedScript(JobFollowTestCase):
    def test_it_is_followed_until_the_engine_says_how_it_ended(self):
        result = {"job": "j1"}
        task = self.panel._queued(result, "Bake")
        self.assertIs(self.panel._running, result)
        self.assertEqual((task.name, self.footer.busy), ("easel-script", True))
        task.finish()
        self.assertEqual(self.engine.concluded, ["j1"])
        self.assertIsNone(self.panel._running)
        self.assertEqual(
            self.footer.said, ["Bake: running in Easel…", "Bake: done in Easel."]
        )
        self.assertEqual(self.panel.ended, 1)

    def test_a_send_with_no_job_is_not_followed(self):
        for result in (None, {}, {"job": None}):
            self.assertIsNone(self.panel._queued(result, "Bake"))
        self.assertEqual(_Task.made, [])
        self.assertFalse(self.panel._job_in_flight())

    def test_a_cancel_while_the_app_starts_stops_the_script_once_it_is_queued(self):
        self.panel._queued({"pending": True}, "Bake")
        self.panel.cancel_script()
        self.assertEqual(self.engine.canceled, [])
        self.panel._queued({"job": "j1"}, "Bake")
        self.assertEqual(self.engine.canceled, [{"job": "j1"}])

    def test_a_cancel_while_the_app_starts_is_of_that_send_alone(self):
        self.panel._queued({"pending": True}, "Bake")
        self.panel.cancel_script()
        self.panel._queued({}, "Bake")  # it never came up
        self.panel._queued({"job": "j2"}, "Bake")
        self.assertEqual(self.engine.canceled, [])

    def test_a_pending_send_waits_for_the_app_then_is_followed(self):
        self.assertIsNone(self.panel._queued({"pending": True}, "Bake"))
        self.assertTrue(self.panel._starting)
        self.assertTrue(self.panel._job_in_flight())
        self.assertIn("Easel is still starting", self.warned()[-1])
        self.panel._in_background(
            lambda: "", lambda _error: self.panel._queued({"job": "j1"}, "Bake")
        )
        starting = _Task.made[0]
        self.assertEqual(starting.name, "easel-deliver")
        starting.finish()
        self.assertFalse(self.panel._starting)
        self.assertEqual(self.panel._running, {"job": "j1"})

    def test_one_job_at_a_time(self):
        self.assertFalse(self.panel._job_in_flight())
        self.panel._queued({"job": "j1"}, "Bake")
        self.assertTrue(self.panel._job_in_flight())
        self.assertIn("A script is still running in Easel", self.warned()[-1])

    def test_a_cancel_reaches_the_job_followed(self):
        self.panel.cancel_script()
        self.engine.logger.info.assert_called_once_with("No script is running in Easel.")
        self.panel._queued({"job": "j1"}, "Bake")
        self.panel.cancel_script()
        self.assertEqual(self.engine.canceled, [{"job": "j1"}])


class TestAnyJob(JobFollowTestCase):
    """``_follow_job``, for an engine with an answer of its own."""

    def test_the_panel_waits_and_concludes_its_own_way(self):
        task = self.panel._follow_job(
            "job", "Export", lambda: 7, lambda done: f"{done.result()} files."
        )
        task.finish()
        self.assertEqual(self.footer.said[-1], "Export: 7 files.")

    def test_a_job_nothing_follows_leaves_the_panel_runnable(self):
        """Nothing would ever end the wait: every later Run was refused."""

        def unwired(_task, _parent, _callback):
            raise RuntimeError("no event loop to come back on")

        with mock.patch.object(_Task, "when_done", unwired):
            with self.assertRaises(RuntimeError):
                self.panel._follow_job("job", "Export", lambda: 7, str)
        self.assertIsNone(self.panel._running)
        self.assertFalse(self.footer.busy)
        self.assertEqual(self.footer.said[-1], "Export: queued in Easel, not followed.")

    def test_a_panel_with_no_footer_follows_too(self):
        self.panel.ui = types.SimpleNamespace()
        self.panel._follow_job("job", "Export", lambda: 7, str).finish()
        self.assertEqual(self.panel.ended, 1)


if __name__ == "__main__":
    unittest.main()
