"""Checks, on a real Railway Sandbox, everything D-01 asks before the Full Stack and AI Engineer tracks open.

Railway gives every sandbox outbound internet and no switch for it, so the candidate's code runs in a Linux
network namespace with no interface but loopback, as an unprivileged user with no capabilities (BR-003).
This creates billed resources (cents) and destroys them at the end. Run it by hand, never in CI:

    python scripts/railway_sandbox_check.py

It asks for the project token without showing it, or reads RAILWAY_SANDBOX_TOKEN. Create the token for an
empty Railway environment, never for production: the token controls everything in its environment.
"""

# ruff: noqa: T201 (a command-line check: its output is the result)

import base64
import getpass
import os
import sys
import time
from collections.abc import Callable

import httpx
from pydantic import BaseModel, ConfigDict, Field

BACKBOARD = "https://backboard.railway.com"
TEMPLATE = [
    "/usr/bin/python3 -m pip --version || (apt-get update && apt-get install -y python3-pip)",
    "/usr/bin/python3 -m pip install --break-system-packages --target /opt/py pytest pydantic",
    "mkdir -p /opt/ts && cd /opt/ts && npm init -y && npm install typescript vitest",
    # The image may keep node in root's home, where `nobody` cannot reach it.
    'test -x /usr/local/bin/node || install -m 755 "$(node -p process.execPath)" /usr/local/bin/node',
]
# Root prepares the namespace, then drops to `nobody` for good: without capabilities it cannot leave it.
ISOLATED = (
    "unshare --net --pid --fork --mount-proc --ipc sh -c '"
    "ip link set lo up; "
    "exec setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs --bounding-set=-all "
    "prlimit --nproc=256 --fsize=10000000 "
    "env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/tmp PYTHONPATH=/opt/py "
    "timeout -s KILL {seconds} sh /work/run.sh'"
)
# The words are split so that a traceback quoting this source never looks like a connection.
REACH = (
    "python3 -c \"import socket; socket.create_connection(('1.1.1.1',443), 5); print('REA' + 'CHED')\" 2>&1; "
    "python3 -c \"import socket; socket.getaddrinfo('example.com', 443); print('RESO' + 'LVED')\" 2>&1"
)


class Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Run(Reply):
    exit_code: int | None = Field(default=None, alias="exitCode")
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = Field(default=False, alias="timedOut")
    running: bool = False


class Session(Reply):
    token: str
    base_url: str = Field(alias="baseUrl")


class Sandbox(Reply):
    id: str
    status: str
    failure_reason: str | None = Field(default=None, alias="failureReason")


class Build(Reply):
    id: str
    status: str


class ProjectToken(Reply):
    environment_id: str = Field(alias="environmentId")


class Data(Reply):
    token: ProjectToken | None = Field(default=None, alias="projectToken")
    sandbox: Sandbox | None = None
    build: Build | None = None


class Envelope(Reply):
    data: Data | None = None
    errors: list[dict[str, object]] | None = None


class Railway:
    def __init__(self, token: str) -> None:
        self._http = httpx.Client(timeout=90, headers={"Project-Access-Token": token})
        found = self._graphql("query { projectToken { environmentId } }", {}).token
        if found is None:
            raise SystemExit("the token is not a project token")
        self._environment = found.environment_id

    def _graphql(self, query: str, variables: dict[str, object]) -> Data:
        answer = self._http.post(f"{BACKBOARD}/graphql/v2", json={"query": query, "variables": variables})
        envelope = Envelope.model_validate_json(answer.content)
        if envelope.errors or envelope.data is None:
            raise SystemExit(f"Railway refused ({answer.status_code}): {envelope.errors}")
        return envelope.data

    def build_template(self) -> None:
        """Railway builds the steps once and keeps them: the official SDK also waits here before creating."""
        start = (
            "mutation($e: String!, $input: SandboxTemplateInput!) "
            "{ build: sandboxTemplateBuild(environmentId: $e, input: $input) { id status } }"
        )
        check = (
            "query($e: String!, $id: ID!) "
            "{ build: sandboxTemplateBuild(environmentId: $e, id: $id) { id status } }"
        )
        build = self._graphql(start, {"e": self._environment, "input": {"instructions": TEMPLATE}}).build
        deadline = time.monotonic() + 900
        while build is not None and build.status not in ("READY", "FAILED") and time.monotonic() < deadline:
            time.sleep(2)
            build = self._graphql(check, {"e": self._environment, "id": build.id}).build
        if build is None or build.status != "READY":
            raise SystemExit(f"the template did not build: {build}")

    def create(self) -> str:
        query = (
            "mutation($input: SandboxCreateInput!) { sandbox: sandboxCreate(input: $input) { id status } }"
        )
        sandbox = self._graphql(
            query,
            {
                "input": {
                    "environmentId": self._environment,
                    "template": {"instructions": TEMPLATE},
                    "networkIsolation": "ISOLATED",
                    "idleTimeoutMinutes": 5,
                    "resources": {"cpu": 1, "memoryGB": 1},
                }
            },
        ).sandbox
        if sandbox is None:
            raise SystemExit("Railway created no sandbox")
        return sandbox.id

    def wait_running(self, sandbox_id: str) -> None:
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            status = self.status(sandbox_id)
            if status == "RUNNING":
                return
            if status != "CREATING":
                raise SystemExit(f"sandbox ended as {status}")
            time.sleep(0.5)
        raise SystemExit("the sandbox did not start in 10 minutes")

    def status(self, sandbox_id: str) -> str:
        query = (
            "query($e: String!, $id: String!) "
            "{ sandbox(environmentId: $e, id: $id) { id status failureReason } }"
        )
        sandbox = self._graphql(query, {"e": self._environment, "id": sandbox_id}).sandbox
        if sandbox is None:
            return "GONE"
        return (
            sandbox.status
            if sandbox.failure_reason is None
            else f"{sandbox.status}: {sandbox.failure_reason}"
        )

    def destroy(self, sandbox_id: str) -> None:
        query = (
            "mutation($e: String!, $id: String!) "
            "{ sandbox: sandboxDestroy(environmentId: $e, id: $id) { id status } }"
        )
        self._graphql(query, {"e": self._environment, "id": sandbox_id})

    def session(self, sandbox_id: str) -> Session:
        body = {
            "environmentId": self._environment,
            "instanceId": sandbox_id,
            "kind": "sandbox",
            "scope": "shell",
        }
        answer = self._http.post(f"{BACKBOARD}/api/v1/shell-sessions", json=body)
        answer.raise_for_status()
        return Session.model_validate_json(answer.content)

    def execute(self, session: Session, command: str, seconds: int = 45) -> Run:
        # A client of its own: the gateway gets the 5-minute session token, never the project token.
        answer = httpx.post(
            f"{session.base_url}/http/exec",
            headers={"Authorization": f"Bearer {session.token}"},
            json={"command": command, "wait": True, "timeoutSec": seconds},
            timeout=90,
        )
        answer.raise_for_status()
        return Run.model_validate_json(answer.content)


def isolated(files: dict[str, str], script: str, seconds: int = 20) -> str:
    """The command that writes `files` to /work and runs `script` there with no network and no privileges."""
    lines = ["rm -rf /work && mkdir /work && ln -s /opt/ts/node_modules /work/node_modules"]
    for path, content in {**files, "run.sh": f"cd /work\n{script}\n"}.items():
        encoded = base64.b64encode(content.encode()).decode()
        lines.append(f"echo {encoded} | base64 -d > /work/{path}")
    lines.append("chown -R 65534:65534 /work")
    return " && ".join(lines) + "\n" + ISOLATED.format(seconds=seconds)


VITEST = (
    'import { expect, test } from "vitest";\nimport { total } from "./solution";\n'
    'test("adds", () => expect(total([1, 2])).toBe(3));\n'
)
PYTEST = "from solution import total\n\n\ndef test_adds() -> None:\n    assert total([1, 2]) == 3\n"
TS_GOOD = "export const total = (items: number[]): number => items.reduce((a, b) => a + b, 0);\n"
TS_BAD = "export const total = (items: number[]): number => items.length * 10;\n"
PY_GOOD = "import pydantic\n\n\ndef total(items: list[int]) -> int:\n    return sum(items)\n"
PY_BAD = "def total(items: list[int]) -> int:\n    return 0\n"

type Verdict = Callable[[Run], bool]

CHECKS: list[tuple[str, str, Verdict]] = [
    (
        "control: WITHOUT the isolation the internet answers (else the next check proves nothing)",
        REACH,
        lambda run: "REACHED" in run.stdout and "RESOLVED" in run.stdout,
    ),
    (
        "candidate code reaches neither the internet nor DNS",
        isolated({}, REACH + "; echo FINISHED"),
        lambda run: "FINISHED" in run.stdout and "REACHED" not in run.stdout and "RESOLVED" not in run.stdout,
    ),
    (
        "it runs as nobody, with no capabilities, and cannot enter the outer network",
        isolated(
            {},
            "id -u; grep CapEff /proc/self/status; nsenter -t 1 -n true 2>&1 && echo ESCAPED; "
            "sudo -n true && echo ROOT; echo FINISHED",
        ),
        lambda run: (
            "65534" in run.stdout
            and "0000000000000000" in run.stdout
            and "FINISHED" in run.stdout
            and "ESCAPED" not in run.stdout
            and "ROOT" not in run.stdout
        ),
    ),
    (
        "it sees no Railway variable or token",
        isolated({}, "env; echo FINISHED"),
        lambda run: "FINISHED" in run.stdout and "RAILWAY" not in run.stdout.upper(),
    ),
    (
        "an endless loop is killed at the time limit",
        isolated({}, "python3 -c 'while True: pass'; echo FINISHED", seconds=3),
        lambda run: run.exit_code not in (0, None) and "FINISHED" not in run.stdout,
    ),
    (
        "TypeScript: a right solution passes Vitest",
        isolated(
            {"solution.ts": TS_GOOD, "total.test.ts": VITEST}, "node node_modules/vitest/vitest.mjs run 2>&1"
        ),
        lambda run: run.exit_code == 0 and "1 passed" in run.stdout,
    ),
    (
        "TypeScript: a wrong solution fails Vitest",
        isolated(
            {"solution.ts": TS_BAD, "total.test.ts": VITEST}, "node node_modules/vitest/vitest.mjs run 2>&1"
        ),
        lambda run: run.exit_code == 1 and "1 failed" in run.stdout,
    ),
    (
        "Python: a right solution passes pytest",
        isolated({"solution.py": PY_GOOD, "test_total.py": PYTEST}, "python3 -m pytest -q 2>&1"),
        lambda run: run.exit_code == 0 and "1 passed" in run.stdout,
    ),
    (
        "Python: a wrong solution fails pytest",
        isolated({"solution.py": PY_BAD, "test_total.py": PYTEST}, "python3 -m pytest -q 2>&1"),
        lambda run: run.exit_code == 1 and "1 failed" in run.stdout,
    ),
]


def main() -> int:
    token = os.environ.get("RAILWAY_SANDBOX_TOKEN") or getpass.getpass("Project token (hidden): ").strip()
    if not token:
        print("A project token is needed (Railway, project Settings, Tokens).")
        return 2
    railway = Railway(token)
    started = time.monotonic()
    print("[wait] building the template, some minutes the first time")
    railway.build_template()
    print(f"[time] template: {time.monotonic() - started:.1f}s")
    failed = 0
    for attempt in ("first start", "second start"):
        started = time.monotonic()
        sandbox_id = railway.create()
        try:
            railway.wait_running(sandbox_id)
            print(f"[time] {attempt}: {time.monotonic() - started:.1f}s")
            if attempt.startswith("second"):
                session = railway.session(sandbox_id)
                for name, command, accepts in CHECKS:
                    began = time.monotonic()
                    run = railway.execute(session, command)
                    passed = accepts(run)
                    failed += not passed
                    print(f"[{'ok' if passed else 'FAILED'}] {name} ({time.monotonic() - began:.1f}s)")
                    if not passed:
                        print(f"    exit={run.exit_code} timed_out={run.timed_out}")
                        print(f"    stdout: {run.stdout[-1500:]}\n    stderr: {run.stderr[-800:]}")
        finally:
            railway.destroy(sandbox_id)
            print(f"[cleanup] sandbox is now {railway.status(sandbox_id)}")
    print("ALL OK" if not failed else f"{failed} check(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
