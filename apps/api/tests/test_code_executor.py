"""BR-003 and BR-004: the sandbox executor, with the sandbox and Railway's API faked.

The isolation itself only exists on Linux: `test_code_sandbox.py` runs the same commands for real.
"""

import asyncio
import base64
import json
import os
import re
import subprocess
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from src.application.dto.challenge import PythonPartContent, SourceFile, TypeScriptPartContent
from src.application.ports.execution import CodeResult, ExecutionBusy, ExecutionFailed
from src.infrastructure.execution import railway_sandbox
from src.infrastructure.execution.code_executor import (
    _PYTEST_DRIVER_SOURCE,
    KILLED,
    SandboxCodeExecutor,
    build_command,
)
from src.infrastructure.execution.railway_sandbox import (
    CommandResult,
    Execute,
    RailwaySandbox,
    SandboxUnavailable,
)
from src.main import create_app
from tests.conftest import make_settings

TYPESCRIPT = TypeScriptPartContent(
    files=(),
    visible_tests=(SourceFile("a.test.ts", "shown"),),
    hidden_tests=(SourceFile("b.test.ts", "secret b"), SourceFile("c.test.ts", "secret c")),
)
PYTHON = PythonPartContent(
    files=(), visible_tests=(SourceFile("test_a.py", "a"),), hidden_tests=(SourceFile("test_b.py", "b"),)
)


def line(index: int, code: int, output: str = "") -> str:
    return f"{index} {code} {base64.b64encode(output.encode()).decode()}\n"


class FakeHost:
    """Answers each command with `answer(command)`; counts the sandboxes open at once."""

    def __init__(self, answer: Callable[[str], CommandResult | Exception]) -> None:
        self.answer = answer
        self.open_now = 0
        self.gate: asyncio.Event | None = None

    @asynccontextmanager
    async def open(self) -> AsyncIterator[Execute]:
        async def execute(command: str, seconds: int) -> CommandResult:
            if self.gate is not None:
                await self.gate.wait()
            answer = self.answer(command)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.open_now += 1
        try:
            yield execute
        finally:
            self.open_now -= 1


def run(
    answer: CommandResult | Exception | Callable[[str], CommandResult | Exception],
    content: PythonPartContent | TypeScriptPartContent = TYPESCRIPT,
    code: str = "x",
) -> CodeResult:
    host = FakeHost(answer if callable(answer) else lambda _: answer)
    result = asyncio.run(SandboxCodeExecutor(host).run(content, code))
    assert host.open_now == 0
    return result


def test_br004_each_file_passes_by_its_own_exit_code() -> None:
    result = run(CommandResult(stdout=line(0, 0) + line(1, 1) + line(2, 0)))
    assert result == CodeResult(visible=(True,), hidden=(False, True), visible_output="")


def test_br002_only_a_visible_file_shows_what_it_printed() -> None:
    result = run(CommandResult(stdout=line(0, 1, "expected 3, got 4") + line(1, 1, "secret b") + line(2, 1)))
    assert result.visible_output == "expected 3, got 4"


def test_br003_a_killed_run_says_so() -> None:
    assert (
        "limit exceeded"
        in run(CommandResult(stdout=line(0, KILLED) + line(1, 0) + line(2, 0))).visible_output
    )


def test_files_a_stopped_command_did_not_reach_fail() -> None:
    result = run(CommandResult.model_validate({"stdout": line(0, 0), "timedOut": True}))
    assert result == CodeResult(visible=(True,), hidden=(False, False), visible_output="")


def test_a_broken_sandbox_decides_nothing_about_the_code() -> None:
    for answer in (CommandResult(stdout="tar: not found"), SandboxUnavailable("execute")):
        with pytest.raises(ExecutionBusy):
            run(answer)


def test_br004_a_python_file_passes_only_with_the_code_of_its_run() -> None:
    def right(command: str) -> CommandResult:
        found = re.search(r"echo (\d+) \| unshare", command)
        assert found is not None
        return CommandResult(stdout=line(0, int(found[1])) + line(1, 0))

    # The second file ended with 0, as `os._exit(0)` in the candidate's module would.
    assert run(right, PYTHON) == CodeResult(visible=(True,), hidden=(False,), visible_output="")


def test_code_that_does_not_fit_fails_without_a_sandbox() -> None:
    noise = os.urandom(100_000).hex()
    result = run(SandboxUnavailable("never opened"), code=noise)
    assert not any((*result.visible, *result.hidden))
    assert "too large" in result.visible_output


@pytest.mark.parametrize(
    "path", ["../x.test.ts", "/etc/x", "a b.test.ts", "a;id.test.ts", "-x.test.ts", "a/../b"]
)
def test_br003_a_path_that_leaves_the_folder_or_needs_quoting_is_refused(path: str) -> None:
    content = TypeScriptPartContent(files=(), visible_tests=(SourceFile(path, "x"),), hidden_tests=())
    with pytest.raises(ExecutionFailed):
        build_command(content, "x", success=0, seconds=5)


def test_the_cap_counts_sandboxes_whose_caller_left() -> None:
    async def scenario() -> None:
        host = FakeHost(lambda _: CommandResult(stdout=line(0, 0) + line(1, 0) + line(2, 0)))
        host.gate = asyncio.Event()
        executor = SandboxCodeExecutor(host, max_concurrent=1, slot_wait_seconds=0.05)
        first = asyncio.create_task(executor.run(TYPESCRIPT, "x"))
        await asyncio.sleep(0.01)
        first.cancel()
        with pytest.raises(ExecutionBusy):
            await executor.run(TYPESCRIPT, "x")
        host.gate.set()
        assert (await executor.run(TYPESCRIPT, "x")).visible == (True,)
        assert host.open_now == 0

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("solution", "passes"),
    [
        ("def total(items):\n    return sum(items)\n", True),
        ("def total(items):\n    return 0\n", False),
        ("import os\nos._exit(0)\n", False),
        ("import sys\nsys.exit(0)\n", False),
        ("import pytest\n\ndef total(items):\n    pytest.skip('no')\n", False),
        ("import pytest\n\ndef total(items):\n    pytest.xfail('no')\n", False),
        ("import pytest\npytest.skip('no', allow_module_level=True)\n", False),
    ],
)
def test_br004_the_pytest_driver_refuses_a_forged_end(tmp_path: Path, solution: str, passes: bool) -> None:
    (tmp_path / "driver.py").write_text(_PYTEST_DRIVER_SOURCE, encoding="utf-8")
    (tmp_path / "solution.py").write_text(solution, encoding="utf-8")
    test = "from solution import total\n\n\ndef test_adds():\n    assert total([1, 2]) == 3\n"
    (tmp_path / "test_total.py").write_text(test, encoding="utf-8")
    ended = subprocess.run(
        [sys.executable, "driver.py", "test_total.py"],
        input="77\n",
        text=True,
        capture_output=True,
        cwd=tmp_path,
        check=False,
    )
    assert (ended.returncode == 77) is passes


class FakeRailway:
    """Railway's API as the calls of the 2026-12-12 check saw it."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.refuse = ""
        self.builds = ["BUILDING", "READY"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/shell-sessions"):
            self.calls.append("session")
            return httpx.Response(200, json={"token": "short-lived", "baseUrl": "https://gateway.test"})
        if request.url.host == "gateway.test":
            self.calls.append("exec")
            assert request.headers["Authorization"] == "Bearer short-lived"
            assert "Project-Access-Token" not in request.headers
            if self.refuse == "exec":
                return httpx.Response(502)
            return httpx.Response(200, json={"exitCode": 0, "stdout": "hi", "stderr": "", "timedOut": False})
        assert request.headers["Project-Access-Token"] == "project-token"
        query = json.loads(request.content)["query"]
        found = re.search(r"sandboxTemplateBuild|sandboxCreate|sandboxDestroy|projectToken|sandbox\(", query)
        assert found is not None
        name = found[0].strip("(")
        self.calls.append(name)
        if name == self.refuse:
            return httpx.Response(200, json={"data": None, "errors": [{"message": "no"}]})
        if name == "projectToken":
            return httpx.Response(200, json={"data": {"projectToken": {"environmentId": "env"}}})
        status = {"sandboxTemplateBuild": self.builds[0], "sandboxCreate": "CREATING", "sandbox": "RUNNING"}
        if name == "sandboxTemplateBuild" and len(self.builds) > 1:
            self.builds.pop(0)
        answer = {"id": "box", "status": status.get(name, "DESTROYING")}
        return httpx.Response(200, json={"data": {"resource": answer}})


def drive(railway: FakeRailway, times: int = 1) -> list[CommandResult]:
    async def scenario() -> list[CommandResult]:
        sandbox = RailwaySandbox(SecretStr("project-token"), transport=httpx.MockTransport(railway))
        results = []
        try:
            for _ in range(times):
                async with sandbox.open() as execute:
                    results.append(await execute("echo hi", 5))
        finally:
            await sandbox.aclose()
        return results

    return asyncio.run(scenario())


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(railway_sandbox, "POLL_SECONDS", 0)


def test_every_execution_gets_a_sandbox_of_its_own_and_destroys_it() -> None:
    railway = FakeRailway()
    assert [result.stdout for result in drive(railway, times=2)] == ["hi", "hi"]
    one = ["sandboxCreate", "sandbox", "session", "exec", "sandboxDestroy"]
    # The token and the template are asked once; the template is waited for before the first sandbox.
    assert railway.calls == ["projectToken", "sandboxTemplateBuild", "sandboxTemplateBuild", *one, *one]


def test_a_sandbox_whose_command_failed_is_destroyed_too() -> None:
    railway = FakeRailway()
    railway.refuse = "exec"
    with pytest.raises(SandboxUnavailable):
        drive(railway)
    assert railway.calls[-1] == "sandboxDestroy"


def test_a_failed_destroy_keeps_the_result() -> None:
    railway = FakeRailway()
    railway.refuse = "sandboxDestroy"
    assert drive(railway)[0].stdout == "hi"


@pytest.mark.parametrize("builds", [["FAILED"], ["BUILDING", "FAILED"]])
def test_no_sandbox_is_created_without_its_template(builds: list[str]) -> None:
    railway = FakeRailway()
    railway.builds = builds
    with pytest.raises(SandboxUnavailable):
        drive(railway)
    assert "sandboxCreate" not in railway.calls


def test_the_executor_is_on_only_with_a_token() -> None:
    assert create_app(make_settings()).state.code_executor is None
    app = create_app(make_settings(railway_sandbox_token=SecretStr("t")))
    assert isinstance(app.state.code_executor, SandboxCodeExecutor)


def test_warm_prepares_the_template_and_tolerates_an_outage() -> None:
    async def scenario() -> None:
        railway = FakeRailway()
        sandbox = RailwaySandbox(SecretStr("project-token"), transport=httpx.MockTransport(railway))
        try:
            await sandbox.warm()
            assert railway.calls == ["projectToken", "sandboxTemplateBuild", "sandboxTemplateBuild"]
            async with sandbox.open() as execute:
                await execute("echo hi", 5)
            assert railway.calls.count("sandboxTemplateBuild") == 2
        finally:
            await sandbox.aclose()

        down = FakeRailway()
        down.refuse = "projectToken"
        broken = RailwaySandbox(SecretStr("project-token"), transport=httpx.MockTransport(down))
        try:
            await broken.warm()
        finally:
            await broken.aclose()

    asyncio.run(scenario())
