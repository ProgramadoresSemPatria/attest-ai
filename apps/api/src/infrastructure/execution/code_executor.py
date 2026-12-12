"""Runs the test files of a Python or TypeScript part inside a sandbox (BR-003, BR-004, ADR 0011).

Each test file runs on its own, in Linux namespaces with no network, as an unprivileged user with no
capabilities, under a time limit. The visible files run first and a hidden file is readable only during its
own run, so nothing the candidate is shown can carry one (BR-002).
"""

import asyncio
import base64
import io
import logging
import re
import secrets
import tarfile
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from src.application.dto.challenge import PythonPartContent, SourceFile, TypeScriptPartContent
from src.application.ports.execution import CodeResult, ExecutionBusy, ExecutionFailed, ExecutionFailure
from src.domain.policies.challenge_shape import PYTHON_SOLUTION_MODULE, TYPESCRIPT_SOLUTION_MODULE
from src.infrastructure.execution.railway_sandbox import CommandResult, Execute, SandboxUnavailable

logger = logging.getLogger(__name__)

# Linux refuses a single argument above 128 KiB, and the archive travels in one.
MAX_ARCHIVE_CHARS = 100_000
# The whole command, whatever its number of test files; a file it did not reach is a failed one.
TOTAL_SECONDS = 100
# Railway cuts stdout at 16,000 bytes, and base64 takes 4 for each 3.
VISIBLE_OUTPUT_BYTES = 10_000
# How `timeout -s KILL` ends, and a process killed for memory.
KILLED = 137

_SAFE_PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*")
_LINE = re.compile(r"^(\d+) (\d+) ([A-Za-z0-9+/=]*)$", re.MULTILINE)

# The candidate's module runs inside the pytest process, so exit code 0 alone proves nothing: `os._exit(0)` or
# `pytest.skip()` would give it. A file passes only with the code drawn for this run, sent on stdin, when a
# test passed and none failed or was skipped. Code that inspects the interpreter can still find it (ADR 0011).
_PYTEST_DRIVER = "_attest_run.py"
_PYTEST_DRIVER_SOURCE = """import sys

import pytest

code = int(sys.stdin.readline())


class Seen:
    passed = 0
    other = 0

    def pytest_runtest_logreport(self, report):
        if report.failed or report.skipped or hasattr(report, "wasxfail"):
            self.other += 1
        elif report.when == "call":
            self.passed += 1


seen = Seen()
ended = pytest.main(["-q", "--tb=short", "-p", "no:cacheprovider", sys.argv[1]], plugins=[seen])
sys.exit(code if ended == 0 and seen.passed and not seen.other else 1)
"""

# Root prepares the namespaces, then drops to `nobody` for good: without capabilities it cannot leave them.
# The disk is read-only to the run; the folders it can write are its own and end with it, so one test file
# leaves nothing for the next.
ISOLATED = (
    "unshare --net --pid --fork --mount-proc --ipc sh -c '"
    "ip link set lo up; "
    "for d in /tmp /var/tmp /dev/shm /run; do mount -t tmpfs -o size=64m,mode=1777 tmpfs $d || exit 1; done; "
    "mount -o remount,bind,ro / || exit 1; "
    "cd /work && exec setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs --bounding-set=-all "
    "prlimit --nproc=256 --fsize=10000000 "
    "env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/tmp PYTHONPATH=/opt/py "
    'PYTHONDONTWRITEBYTECODE=1 NO_COLOR=1 CI=1 timeout -s KILL {seconds} "$@"\' sh'
)


class SandboxHost(Protocol):
    def open(self) -> AbstractAsyncContextManager[Execute]: ...


class SandboxCodeExecutor:
    """At most `max_concurrent` sandboxes at once; above it a run waits `slot_wait_seconds`, then is refused.

    The default stays well below the 50 Railway allows per environment: every API instance has its own count.
    """

    def __init__(
        self,
        host: SandboxHost,
        *,
        max_concurrent: int = 10,
        test_timeout_seconds: int = 15,
        slot_wait_seconds: float = 5,
    ) -> None:
        self._host = host
        self._test_timeout = test_timeout_seconds
        self._slot_wait = slot_wait_seconds
        self._slots = asyncio.Semaphore(max_concurrent)

    async def run(self, content: PythonPartContent | TypeScriptPartContent, code: str) -> CodeResult:
        success = secrets.randbelow(100) + 20 if isinstance(content, PythonPartContent) else 0
        tests = (*content.visible_tests, *content.hidden_tests)
        command = build_command(content, code, success=success, seconds=self._test_timeout)
        if command is None:
            return CodeResult(
                visible=(False,) * len(content.visible_tests),
                hidden=(False,) * len(content.hidden_tests),
                visible_output="the code is too large",
            )
        try:
            async with asyncio.timeout(self._slot_wait):
                await self._slots.acquire()
        except TimeoutError:
            raise ExecutionBusy from None
        # The slot is freed when the sandbox is gone, not when the caller stops waiting: a cancelled request
        # would otherwise leave its sandbox running, and billing, outside the cap.
        job = asyncio.create_task(self._execute(command, min(TOTAL_SECONDS, self._budget(len(tests)))))
        job.add_done_callback(lambda _: self._slots.release())
        answer = await asyncio.shield(job)
        return _read(answer, success, visible=len(content.visible_tests), hidden=len(content.hidden_tests))

    def _budget(self, tests: int) -> int:
        return tests * (self._test_timeout + 2) + 5

    async def _execute(self, command: str, seconds: int) -> CommandResult:
        try:
            async with self._host.open() as execute:
                return await execute(command, seconds)
        except SandboxUnavailable as error:
            logger.warning("sandbox unavailable at step %s", error.step)
            raise ExecutionBusy from None


def build_command(
    content: PythonPartContent | TypeScriptPartContent, code: str, *, success: int, seconds: int
) -> str | None:
    """The root script that runs each test file, isolated, and prints `<index> <exit code> <base64 output>`
    for it. None when the code does not fit."""
    tests = (*content.visible_tests, *content.hidden_tests)
    python = isinstance(content, PythonPartContent)
    solution = PYTHON_SOLUTION_MODULE if python else TYPESCRIPT_SOLUTION_MODULE
    files = {f"shared/{_safe(source)}": source.content for source in content.files}
    files[f"shared/{solution}"] = code
    if python:
        files[f"shared/{_PYTEST_DRIVER}"] = _PYTEST_DRIVER_SOURCE
    files |= {f"tests/{index}/{_safe(test)}": test.content for index, test in enumerate(tests)}
    archive = _archive(files)
    if len(archive) > MAX_ARCHIVE_CHARS:
        return None
    shown = VISIBLE_OUTPUT_BYTES // max(1, len(content.visible_tests))
    runner = f"python3 {_PYTEST_DRIVER}" if python else "node node_modules/vitest/vitest.mjs run"
    lines = [
        "umask 077; cd / && rm -rf /job && mkdir /job || exit 1",
        f"echo {archive} | base64 -d | tar -xzC /job --no-same-owner || exit 1",
        "run() {",
        "  rm -rf /work && mkdir /work && cp -r /job/shared/. /job/tests/$1/. /work/ || exit 1",
        "  ln -s /opt/ts/node_modules /work/node_modules && chmod -R a+rX /work || exit 1",
        "  index=$1 bytes=$2; shift 2",
        f'  echo {success} | {ISOLATED.format(seconds=seconds)} "$@" > /job/out 2>&1; code=$?',
        '  echo "$index $code $(tail -c $bytes /job/out | base64 -w0)"',
        "}",
    ]
    lines += [
        f"run {index} {shown if index < len(content.visible_tests) else 0} {runner} {test.path}"
        for index, test in enumerate(tests)
    ]
    return "\n".join(lines)


def _safe(source: SourceFile) -> str:
    """The path as written, refused unless it stays inside the folder and needs no quoting in a shell."""
    if not _SAFE_PATH.fullmatch(source.path):
        raise ExecutionFailed(ExecutionFailure.DATASET, "the test files did not load")
    return source.path


def _archive(files: Mapping[str, str]) -> str:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            data = content.encode("utf-8", "replace")
            entry = tarfile.TarInfo(path)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _read(answer: CommandResult, success: int, *, visible: int, hidden: int) -> CodeResult:
    codes = {int(index): (int(code), output) for index, code, output in _LINE.findall(answer.stdout)}
    if len(codes) < visible + hidden and not answer.timed_out:
        # The root script broke: that is ours or Railway's, never the candidate's.
        logger.warning("the sandbox answered %d of %d test files", len(codes), visible + hidden)
        raise ExecutionBusy
    passed = tuple(index in codes and codes[index][0] == success for index in range(visible + hidden))
    return CodeResult(
        visible=passed[:visible],
        hidden=passed[visible:],
        visible_output="\n".join(
            _shown(*codes.get(index, (KILLED, ""))) for index in range(visible) if not passed[index]
        ),
    )


def _shown(code: int, output: str) -> str:
    text = base64.b64decode(output).decode("utf-8", "replace").strip()
    return f"{text}\ntime or memory limit exceeded".strip() if code == KILLED else text
