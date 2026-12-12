"""BR-003: the real commands of the sandbox executor, on a real Linux machine.

Needs root, `unshare`, node and the packages of `TEMPLATE`, so it runs only with ATTEST_TEST_SANDBOX=1: CI's
`api (code sandbox)` job sets it on a throwaway runner. It proves the isolation, not Railway: for that, run
scripts/railway_sandbox_check.py.
"""

import asyncio
import os
import subprocess
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from scripts.railway_sandbox_check import CASES, REACH, Case
from src.infrastructure.execution.code_executor import SandboxCodeExecutor
from src.infrastructure.execution.railway_sandbox import CommandResult, Execute

pytestmark = pytest.mark.skipif(
    os.environ.get("ATTEST_TEST_SANDBOX") != "1", reason="needs ATTEST_TEST_SANDBOX=1 on a throwaway Linux"
)


def as_root(command: str) -> CommandResult:
    # The secret proves that the isolated code does not see the outer environment.
    ended = subprocess.run(  # noqa: S603 (our own command, on a throwaway machine)
        ["/usr/bin/sudo", "env", "RAILWAY_SECRET=leaked", "sh", "-c", command],
        capture_output=True,
        text=True,
        check=False,
    )
    return CommandResult.model_validate(
        {"exitCode": ended.returncode, "stdout": ended.stdout, "stderr": ended.stderr}
    )


class ThisMachine:
    @asynccontextmanager
    async def open(self) -> AsyncIterator[Execute]:
        async def execute(command: str, seconds: int) -> CommandResult:
            return await asyncio.to_thread(as_root, command)

        yield execute


def test_the_machine_itself_reaches_the_internet() -> None:
    """The control: without it, "the candidate's code reaches nothing" would prove nothing."""
    assert as_root(REACH).stdout.split() == ["REACHED", "RESOLVED"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_br003_the_isolation_holds(case: Case) -> None:
    executor = SandboxCodeExecutor(ThisMachine(), test_timeout_seconds=case.seconds)
    result = asyncio.run(executor.run(case.content, case.code))
    assert case.problem(result) is None
