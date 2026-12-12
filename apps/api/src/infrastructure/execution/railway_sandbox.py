"""Railway Sandboxes over HTTP (ADR 0011): a fresh Linux machine per execution, destroyed afterwards.

This module only opens, drives and destroys one. `code_executor` isolates the candidate's code inside it:
Railway gives every sandbox outbound internet and no switch for it.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

logger = logging.getLogger(__name__)

BACKBOARD = "https://backboard.railway.com"
# Railway builds these steps once per environment and keeps the result. Changing one makes the next execution
# wait for a new build (38 s on 2026-12-12): run scripts/railway_sandbox_check.py before the deploy.
TEMPLATE = (
    "/usr/bin/python3 -m pip --version || (apt-get update && apt-get install -y python3-pip)",
    "/usr/bin/python3 -m pip install --break-system-packages --target /opt/py pytest==9.2.0 pydantic==2.14.4",
    "mkdir -p /opt/ts && cd /opt/ts && npm init -y && npm install --save-exact vitest@5.1.2",
    # The image may keep node in root's home, where the unprivileged user cannot reach it.
    'test -x /usr/local/bin/node || install -m 755 "$(node -p process.execPath)" /usr/local/bin/node',
)
BUILD_SECONDS = 180
START_SECONDS = 60
POLL_SECONDS = 0.5
# What destroys a sandbox when this process dies before it does.
IDLE_MINUTES = 5


class SandboxUnavailable(Exception):
    """Railway refused, failed or took too long. `step` is ours and safe to log; the message may quote it."""

    def __init__(self, step: str, detail: str = "") -> None:
        super().__init__(f"{step}: {detail}" if detail else step)
        self.step = step


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


class CommandResult(_Reply):
    """Railway cuts each stream at 16,000 bytes."""

    exit_code: int | None = Field(default=None, alias="exitCode")
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = Field(default=False, alias="timedOut")


type Execute = Callable[[str, int], Awaitable[CommandResult]]


class _Resource(_Reply):
    id: str
    status: str


class _ProjectToken(_Reply):
    environment_id: str = Field(alias="environmentId")


class _Data(_Reply):
    token: _ProjectToken | None = Field(default=None, alias="projectToken")
    resource: _Resource | None = None


class _Error(_Reply):
    message: str = ""


class _Envelope(_Reply):
    data: _Data | None = None
    errors: list[_Error] | None = None


class _Session(_Reply):
    token: str
    base_url: str = Field(alias="baseUrl")


class RailwaySandbox:
    """`token` is a project token of an environment that holds nothing else: it controls all of it."""

    def __init__(self, token: SecretStr, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            timeout=30, headers={"Project-Access-Token": token.get_secret_value()}, transport=transport
        )
        # A client of its own: the machine's gateway gets the session token, never the project token.
        self._gateway = httpx.AsyncClient(transport=transport)
        self._environment = ""
        self._template_ready = False
        self._preparing = asyncio.Lock()

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._gateway.aclose()

    async def warm(self) -> None:
        """Build or confirm the template in the background so the first candidate does not wait."""
        try:
            await self._prepare()
        except SandboxUnavailable as error:
            logger.warning("sandbox warm-up stopped at step %s", error.step)

    @asynccontextmanager
    async def open(self) -> AsyncIterator[Execute]:
        """A running sandbox, destroyed on the way out. Raises `SandboxUnavailable`."""
        await self._prepare()
        sandbox = await self._create()
        try:
            await self._wait("start", self._status_query(), sandbox, "RUNNING", START_SECONDS)
            session = await self._session(sandbox.id)

            async def execute(command: str, seconds: int) -> CommandResult:
                return await self._execute(session, command, seconds)

            yield execute
        finally:
            await self._destroy(sandbox.id)

    async def _prepare(self) -> None:
        async with self._preparing:
            if not self._environment:
                data = await self._graphql("token", "query { projectToken { environmentId } }", {})
                if data.token is None:
                    raise SandboxUnavailable("token", "not a project token")
                self._environment = data.token.environment_id
            if not self._template_ready:
                build = await self._resource(
                    "template",
                    "mutation($e: String!, $input: SandboxTemplateInput!) "
                    "{ resource: sandboxTemplateBuild(environmentId: $e, input: $input) { id status } }",
                    {"e": self._environment, "input": {"instructions": list(TEMPLATE)}},
                )
                check = (
                    "query($e: String!, $id: ID!) "
                    "{ resource: sandboxTemplateBuild(environmentId: $e, id: $id) { id status } }"
                )
                await self._wait("template", check, build, "READY", BUILD_SECONDS)
                self._template_ready = True

    async def _create(self) -> _Resource:
        query = (
            "mutation($input: SandboxCreateInput!) { resource: sandboxCreate(input: $input) { id status } }"
        )
        try:
            return await self._resource(
                "create",
                query,
                {
                    "input": {
                        "environmentId": self._environment,
                        "template": {"instructions": list(TEMPLATE)},
                        "networkIsolation": "ISOLATED",
                        "idleTimeoutMinutes": IDLE_MINUTES,
                        "resources": {"cpu": 1, "memoryGB": 1},
                    }
                },
            )
        except SandboxUnavailable:
            self._template_ready = False  # Railway may have dropped it: the next execution builds it again
            raise

    @staticmethod
    def _status_query() -> str:
        return (
            "query($e: String!, $id: String!) { resource: sandbox(environmentId: $e, id: $id) { id status } }"
        )

    async def _wait(self, step: str, query: str, resource: _Resource, ready: str, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while resource.status != ready:
            if resource.status in ("FAILED", "DESTROYED", "DESTROYING") or time.monotonic() > deadline:
                raise SandboxUnavailable(step, f"stopped at {resource.status}")
            await asyncio.sleep(POLL_SECONDS)
            resource = await self._resource(step, query, {"e": self._environment, "id": resource.id})

    async def _destroy(self, sandbox_id: str) -> None:
        query = (
            "mutation($e: String!, $id: String!) "
            "{ resource: sandboxDestroy(environmentId: $e, id: $id) { id status } }"
        )
        try:
            await self._graphql("destroy", query, {"e": self._environment, "id": sandbox_id})
        except SandboxUnavailable:
            # The result stands. Railway destroys an idle sandbox by itself after IDLE_MINUTES.
            logger.warning("a sandbox was not destroyed; its idle timeout will")

    async def _session(self, sandbox_id: str) -> _Session:
        body = {
            "environmentId": self._environment,
            "instanceId": sandbox_id,
            "kind": "sandbox",
            "scope": "shell",
        }
        answer = await self._post(self._http, "session", f"{BACKBOARD}/api/v1/shell-sessions", body)
        return self._parse("session", _Session, answer)

    async def _execute(self, session: _Session, command: str, seconds: int) -> CommandResult:
        answer = await self._post(
            self._gateway,
            "execute",
            f"{session.base_url}/http/exec",
            {"command": command, "wait": True, "timeoutSec": seconds},
            headers={"Authorization": f"Bearer {session.token}"},
            timeout=seconds + 15,
        )
        return self._parse("execute", CommandResult, answer)

    async def _resource(self, step: str, query: str, variables: dict[str, object]) -> _Resource:
        resource = (await self._graphql(step, query, variables)).resource
        if resource is None:
            raise SandboxUnavailable(step, "no answer")
        return resource

    async def _graphql(self, step: str, query: str, variables: dict[str, object]) -> _Data:
        body = {"query": query, "variables": variables}
        envelope = self._parse(
            step, _Envelope, await self._post(self._http, step, f"{BACKBOARD}/graphql/v2", body)
        )
        if envelope.errors or envelope.data is None:
            raise SandboxUnavailable(step, "; ".join(error.message for error in envelope.errors or []))
        return envelope.data

    @staticmethod
    async def _post(
        client: httpx.AsyncClient,
        step: str,
        url: str,
        body: Mapping[str, object],
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 30,  # noqa: ASYNC109 (httpx's own timeout, passed through)
    ) -> bytes:
        # No retry here: creating and executing are not repeatable calls. The caller repeats the whole run.
        try:
            answer = await client.post(url, json=body, headers=headers, timeout=timeout)
            answer.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise SandboxUnavailable(step, f"status {error.response.status_code}") from None
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise SandboxUnavailable(step, type(error).__name__) from None
        return answer.content

    @staticmethod
    def _parse[T: BaseModel](step: str, model: type[T], content: bytes) -> T:
        try:
            return model.model_validate_json(content)
        except ValidationError:
            raise SandboxUnavailable(step, "unexpected answer") from None
