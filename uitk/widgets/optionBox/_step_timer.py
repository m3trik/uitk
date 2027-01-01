# !/usr/bin/python
# coding=utf-8
"""How long the steps of one option-box call take, for a panel that opens slowly."""

import logging
import time


class _StepTimer:
    """Says in the debug log how long each step of one call took. At any higher
    level it says nothing, and costs one clock read.

    Parameters:
        logger: The object's logger; its level is read once, here.
        call: What is timed, as the log names it.
    """

    def __init__(self, logger: logging.Logger, call: str) -> None:
        self._logger = logger
        self._call = call
        self._on = logger.level <= logging.DEBUG
        self._start = self._last = time.perf_counter()

    def step(self, name: str) -> None:
        """The step *name* has ended."""
        if self._on:
            now = time.perf_counter()
            self._logger.debug(
                f"{self._call} [{name}]: {(now - self._last) * 1000:.3f}ms "
                f"(total: {(now - self._start) * 1000:.3f}ms)"
            )
            self._last = now

    def total(self, how: str) -> None:
        """The call has ended, *how* it did."""
        if self._on:
            took = (time.perf_counter() - self._start) * 1000
            self._logger.debug(f"{self._call}: TOTAL {how} in {took:.3f}ms")
