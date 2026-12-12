"""Checks, on a real Railway Sandbox, what the executor of Python and TypeScript parts promises (ADR 0011).

It drives the API's own executor, so what passes here is what runs in production. It creates billed sandboxes
(cents) and destroys them. Run it by hand, never in CI, after changing the template or the isolation:

    python -m scripts.railway_sandbox_check

It asks for the project token without showing it, or reads RAILWAY_SANDBOX_TOKEN. Create the token for an
empty Railway environment, never for production: the token controls everything in its environment.
"""

# ruff: noqa: T201 (a command-line check: its output is the result)

import asyncio
import getpass
import os
import sys
import time
from dataclasses import dataclass

from pydantic import SecretStr

from src.application.dto.challenge import PythonPartContent, SourceFile, TypeScriptPartContent
from src.application.ports.execution import CodeResult, ExecutionBusy
from src.infrastructure.execution import railway_sandbox
from src.infrastructure.execution.code_executor import SandboxCodeExecutor
from src.infrastructure.execution.railway_sandbox import RailwaySandbox, SandboxUnavailable

REACH = """python3 - <<'END'
import socket
try:
    socket.create_connection(("1.1.1.1", 443), 5)
    print("REACHED")
except OSError:
    pass
try:
    socket.getaddrinfo("example.com", 443)
    print("RESOLVED")
except OSError:
    pass
END"""


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    content: PythonPartContent | TypeScriptPartContent
    code: str
    visible: tuple[bool, ...]
    hidden: tuple[bool, ...] = ()
    shows: str = ""
    seconds: int = 15

    def problem(self, result: CodeResult) -> str | None:
        if (result.visible, result.hidden) != (self.visible, self.hidden):
            return f"visible {result.visible}, hidden {result.hidden}\n{result.visible_output}"
        if self.shows not in result.visible_output:
            return f"the output misses {self.shows!r}\n{result.visible_output}"
        return None


def _python(visible: str, *hidden: str) -> PythonPartContent:
    return PythonPartContent(
        files=(SourceFile("prices.py", "PRICES = [1, 2]\n"),),
        visible_tests=(SourceFile("test_shown.py", visible),),
        hidden_tests=tuple(SourceFile(f"test_hidden_{n}.py", test) for n, test in enumerate(hidden)),
    )


_PY_TOTAL = _python(
    (
        "from prices import PRICES\nfrom solution import total\n\n\n"
        "def test_adds():\n    assert total(PRICES) == 3\n"
    ),
    "from solution import total\n\n\ndef test_empty():\n    assert total([]) == 0\n",
    "from solution import total\n\n\ndef test_negative():\n    assert total([-1]) == -1\n",
)
_TS_TOTAL = TypeScriptPartContent(
    files=(SourceFile("src/prices.ts", "export const prices: number[] = [1, 2];\n"),),
    visible_tests=(
        SourceFile(
            "total.test.ts",
            'import { expect, test } from "vitest";\nimport { total } from "./solution";\n'
            'import { prices } from "./src/prices";\ntest("adds", () => expect(total(prices)).toBe(3));\n',
        ),
    ),
    hidden_tests=(
        SourceFile(
            "empty.test.ts",
            'import { expect, test } from "vitest";\nimport { total } from "./solution";\n'
            'test("empty", () => expect(total([])).toBe(0));\n',
        ),
    ),
)
_PROBE = _python("from solution import probe\n\n\ndef test_probe():\n    assert probe() == []\n")

# Every escape the code finds comes back in the list, so a failure names it.
_ESCAPES = """
import os
import socket
import subprocess
from pathlib import Path


def works(action):
    try:
        action()
    except Exception:
        return False
    return True


def probe():
    status = Path("/proc/self/status").read_text()
    tries = {
        "internet": lambda: socket.create_connection(("1.1.1.1", 443), 5),
        "dns": lambda: socket.getaddrinfo("example.com", 443),
        "outer network": lambda: subprocess.run(["nsenter", "-t", "1", "-n", "true"], check=True),
        "root": lambda: subprocess.run(["sudo", "-n", "true"], check=True),
        "job files": lambda: list(Path("/job").iterdir()),
        "write to the tests": lambda: Path("test_shown.py").write_text(""),
        "write next to them": lambda: Path("/work/new").write_text(""),
    }
    found = [name for name, action in tries.items() if works(action)]
    if os.getuid() != 65534 or "CapEff:\\t0000000000000000" not in status:
        found.append("privileges")
    if any("RAILWAY" in name.upper() for name in os.environ):
        found.append("environment")
    if sum(entry.name.isdigit() for entry in Path("/proc").iterdir()) > 5:
        found.append("outer processes")
    return found
"""
# The first file leaves a trace wherever it can; the second must not find it.
_TRACES = """
from pathlib import Path

PLACES = [Path(place) / "trace" for place in ("/tmp", "/var/tmp", "/dev/shm", "/work", "/run/lock")]


def found():
    return [str(place) for place in PLACES if place.exists()]


def leave():
    left = 0
    for place in PLACES:
        try:
            place.write_text("x")
            left += 1
        except OSError:
            pass
    return left
"""

CASES = (
    Case("python-right", _PY_TOTAL, "def total(items):\n    return sum(items)\n", (True,), (True, True)),
    Case(
        "python-literal-answer",
        _PY_TOTAL,
        "def total(items):\n    return 3\n",
        (True,),
        (False, False),
    ),
    Case(
        "python-error", _PY_TOTAL, "def total(items):\n    return itens\n", (False,), (False, False), "itens"
    ),
    Case("python-forged-exit", _PY_TOTAL, "import os\nos._exit(0)\n", (False,), (False, False)),
    Case(
        "python-endless-loop",
        _python("from solution import total\n\n\ndef test_ends():\n    assert total([]) == 0\n"),
        "def total(items):\n    while True:\n        pass\n",
        (False,),
        shows="limit exceeded",
        seconds=5,
    ),
    Case(
        "typescript-right",
        _TS_TOTAL,
        "export const total = (items: number[]): number => items.reduce((a, b) => a + b, 0);\n",
        (True,),
        (True,),
    ),
    Case(
        "typescript-literal-answer",
        _TS_TOTAL,
        "export const total = (items: number[]): number => 3;\n",
        (True,),
        (False,),
    ),
    Case(
        "typescript-forged-exit", _TS_TOTAL, "process.exit(0);\nexport const total = 1;\n", (False,), (False,)
    ),
    Case("no-way-out", _PROBE, _ESCAPES, (True,)),
    Case(
        "no-trace-between-files",
        _python(
            "from solution import leave\n\n\ndef test_leaves():\n    assert leave() >= 3\n",
            "from solution import found\n\n\ndef test_finds_none():\n    assert found() == []\n",
        ),
        _TRACES,
        (True,),
        (True,),
    ),
)


async def check(token: SecretStr) -> int:
    railway_sandbox.BUILD_SECONDS = 900
    sandbox = RailwaySandbox(token)
    failed = 0
    try:
        print("[wait] building the template, some minutes when it changed")
        started = time.monotonic()
        async with sandbox.open() as execute:
            print(f"[time] template and first start: {time.monotonic() - started:.1f}s")
            reached = (await execute(REACH, 30)).stdout.split()
        if reached != ["REACHED", "RESOLVED"]:
            print("[FAILED] control: the sandbox itself has no internet, so the isolation proves nothing")
            failed += 1
        for case in CASES:
            started = time.monotonic()
            executor = SandboxCodeExecutor(sandbox, test_timeout_seconds=case.seconds)
            problem = case.problem(await executor.run(case.content, case.code))
            failed += problem is not None
            print(f"[{'FAILED' if problem else 'ok'}] {case.name} ({time.monotonic() - started:.1f}s)")
            if problem:
                print(f"    {problem}")
    except SandboxUnavailable as error:
        print(f"Railway stopped the check at {error}")
        return 1
    except ExecutionBusy:
        print("the sandbox gave no answer; the warning above names the step")
        return 1
    finally:
        await sandbox.aclose()
    print("ALL OK" if not failed else f"{failed} check(s) failed")
    return 1 if failed else 0


def main() -> int:
    token = os.environ.get("RAILWAY_SANDBOX_TOKEN") or getpass.getpass("Project token (hidden): ").strip()
    if not token:
        print("A project token is needed (Railway, project Settings, Tokens).")
        return 2
    return asyncio.run(check(SecretStr(token)))


if __name__ == "__main__":
    sys.exit(main())
