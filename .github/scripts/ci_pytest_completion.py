"""pytest plugin loaded only by CI (`-p ci_pytest_completion`): records whether the session ran to its end.

pytest's exit code alone cannot tell. A test that calls `pytest.exit(returncode=0)` stops the run early with
exit 0, and a process that calls `os._exit(0)` ends pytest before it writes anything. At
`pytest_sessionfinish` this plugin writes, to the file named by `PYTEST_COMPLETION_FILE`, how many tests
were collected and deselected, how many reached an outcome, how many of those were skipped or xfailed, and
the exit status.
`pytest_report.py` then refuses a run whose record is missing or whose selected tests did not all reach an
outcome. Without the variable the plugin writes nothing, so a local run is unchanged.

It guards against accidents, not against hostile test code: code that runs inside pytest can also rewrite
this plugin's state or its file.
"""

import json
import os
from pathlib import Path

import pytest

_state = {"deselected": 0, "selected": 0}
_finished: set[str] = set()
_skipped: set[str] = set()
_xfailed: set[str] = set()


def pytest_deselected(items: list[pytest.Item]) -> None:
    _state["deselected"] += len(items)


def pytest_collection_finish(session: pytest.Session) -> None:
    _state["selected"] = len(session.items)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    # A test reaches its outcome in the call phase, or in setup when setup skips or fails it. Teardown never
    # decides whether the test ran; a teardown error is still reported by pytest and fails the exit code.
    if report.when == "call" or (report.when == "setup" and not report.passed):
        _finished.add(report.nodeid)
        if report.skipped and hasattr(report, "wasxfail"):
            _xfailed.add(report.nodeid)  # ran and failed as expected; an xpass is a pass
        elif report.skipped:
            _skipped.add(report.nodeid)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    path = os.environ.get("PYTEST_COMPLETION_FILE")
    if not path:
        return
    record = {
        "collected": session.testscollected,
        "deselected": _state["deselected"],
        "selected": _state["selected"],
        "finished": len(_finished),
        "skipped": len(_skipped),
        "xfailed": len(_xfailed),
        "exitstatus": int(exitstatus),
    }
    Path(path).write_text(json.dumps(record), encoding="utf-8")
