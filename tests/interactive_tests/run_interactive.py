# !/usr/bin/python
# coding=utf-8
"""The stacked controller's checks inside a real Maya, by hand::

    python uitk/tests/interactive_tests/run_interactive.py

Starts a new hidden Maya through mayatk's runner (never a session a person has open), runs
``test_stacked_controller_payload.py`` in it, printed as it comes, and ends it. Exits 0 when every test ran and
passed.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE / "test_stacked_controller_payload.py"

for _package in ("mayatk", "uitk", "pythontk"):  # the sibling checkouts
    sys.path.insert(0, str(HERE.parents[2] / _package))


def main() -> int:
    import mayatk as mtk
    import pythontk as ptk

    code = f"import runpy\nrunpy.run_path({str(PAYLOAD)!r}, run_name='__main__')\n"
    host = mtk.MayaWindowSceneFiles.operation_host(
        env=dict(os.environ, INTERACTIVE_TESTS="1"),  # what lets the payload's tests run
        on_output=lambda text: print(text, end="", flush=True),
    )
    outcome = ptk.PythonConsole.run_in(host, code, host="maya")
    if outcome.ok:
        print("SUCCESS: StackedController tests passed.")
        return 0
    print(f"FAILURE: {outcome.error or outcome.status}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
