"""Real processes for the opt-in, local-only tests that cross the web and the API over HTTP.

Every server binds to 127.0.0.1 on a free port and gets a minimal environment, never this shell's: no secret,
no `.env` (the API starts from a scratch directory) and no Redis. Nothing here runs unless a test opts in.
"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

API_DIR = Path(__file__).resolve().parents[1]
WEB_DIR = API_DIR.parent / "web"
NODE = shutil.which("node")
WEB_DEPENDENCIES = (WEB_DIR / "node_modules" / "typescript").is_dir()
# What every process below starts from. Windows needs SYSTEMROOT to open a socket, TEMP for a browser profile.
BASE_ENV = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT", "TEMP") if name in os.environ}

# Run by a node test between two reads: deletes one certificate row, standing in for removal (BR-009, not
# built). The database URL comes from `ATTEST_LIVE_DATABASE_URL`, the hash from argv.
DELETE_CERTIFICATE_SCRIPT = """
import asyncio, os, sys
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

async def main() -> None:
    engine = create_async_engine(os.environ["ATTEST_LIVE_DATABASE_URL"])
    async with engine.begin() as conn:
        result = await conn.execute(
            text("DELETE FROM certificates WHERE certificate_hash = :hash"), {"hash": sys.argv[1]}
        )
        assert result.rowcount == 1
    await engine.dispose()

asyncio.run(main())
"""


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def delete_certificate_command(certificate_hash: str) -> list[str]:
    return [sys.executable, "-c", DELETE_CERTIFICATE_SCRIPT, certificate_hash]


@contextmanager
def _process(
    argv: list[str], *, cwd: Path, env: dict[str, str], log_path: Path
) -> Iterator[subprocess.Popen[bytes]]:
    with log_path.open("w") as log:
        # Fixed argv: this interpreter or node, and this repository's servers.
        process = subprocess.Popen(argv, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)  # noqa: S603
        try:
            yield process
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def wait_until_up(url: str, process: subprocess.Popen[bytes], log_path: Path, *, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"{url} exited at start:\n{log_path.read_text()}")
        try:
            httpx.get(url, timeout=1)
        except httpx.TransportError:
            time.sleep(0.2)
        else:
            return
    pytest.fail(f"{url} did not answer within {timeout:.0f} seconds")


@contextmanager
def running_api(
    scratch: Path,
    database_url: str | None,
    extra_env: dict[str, str] | None = None,
    *,
    target: str = "src.main:app",
) -> Iterator[tuple[str, Path]]:
    """The real app (`src.main:app`) under uvicorn; yields its URL and its log file (no access log).

    `extra_env` adds settings such as `REDIS_URL`, `SECRET_KEY` and `FRONTEND_ORIGINS`, for a test that
    logs in. `target` serves another app object, such as `tests.scripted_api:app` (scripted AI).
    """
    port = free_port()
    env = {**BASE_ENV, "ENVIRONMENT": "test", "COOKIE_SECURE": "false", **(extra_env or {})}
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    log_path = scratch / f"api-{port}.log"
    argv = [
        *(sys.executable, "-m", "uvicorn", target, "--app-dir", str(API_DIR)),
        *("--host", "127.0.0.1", "--port", str(port), "--no-access-log"),
    ]
    with _process(argv, cwd=scratch, env=env, log_path=log_path) as process:
        url = f"http://127.0.0.1:{port}"
        wait_until_up(f"{url}/health", process, log_path)
        yield url, log_path


@contextmanager
def running_web(
    scratch: Path, api_url: str, extra_env: dict[str, str] | None = None, *, port: int | None = None
) -> Iterator[tuple[str, Path]]:
    """`next start` on the existing production build in `apps/web/.next`; yields its URL and its log file.

    `port` lets a caller know the web's origin before it starts (the API's `FRONTEND_ORIGINS`); with
    `ATTEST_E2E_PAGES=1` in `extra_env`, `next start` serves the end-to-end build in `.next-e2e` instead.
    """
    assert NODE is not None
    port = port or free_port()
    url = f"http://127.0.0.1:{port}"
    env = {
        **BASE_ENV,
        "NODE_ENV": "production",
        "NEXT_TELEMETRY_DISABLED": "1",
        "API_URL": api_url,
        "PUBLIC_ORIGIN": url,
        **(extra_env or {}),
    }
    log_path = scratch / f"web-{port}.log"
    argv = [NODE, str(WEB_DIR / "node_modules" / "next" / "dist" / "bin" / "next"), "start"]
    argv += ["--hostname", "127.0.0.1", "--port", str(port)]
    with _process(argv, cwd=WEB_DIR, env=env, log_path=log_path) as process:
        wait_until_up(f"{url}/login", process, log_path, timeout=60)
        yield url, log_path


def run_node_test(test_file: str, env: dict[str, str], *, expected_passes: int, timeout: float = 300) -> str:
    """Runs one node test file from `apps/web`; returns its output once every test ran and passed."""
    assert NODE is not None
    result = subprocess.run(  # noqa: S603 (fixed argv: node and this repository's test file)
        [NODE, "--import", "./tests/support/register.mjs", "--test", "--test-reporter=tap", test_file],
        cwd=WEB_DIR,
        env={**BASE_ENV, **env},
        capture_output=True,
        check=False,
        text=True,
        timeout=timeout,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert _tap_count(output, "pass") == expected_passes, output
    assert _tap_count(output, "fail") == 0, output
    assert _tap_count(output, "skipped") == 0, output
    return output


def _tap_count(output: str, name: str) -> int:
    found = re.search(rf"^# {name} (\d+)$", output, re.MULTILINE)
    assert found, f"no '# {name}' line in the node output"
    return int(found.group(1))


def assert_no_identifier(text: str, identifiers: list[str], *, prefix: int) -> None:
    for identifier in identifiers:
        assert identifier[:prefix] not in text, "a certificate identifier reached a log"


def as_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


class _UpstreamState:
    def __init__(self, target: str) -> None:
        self.target = target
        self.mode = "pass"
        self.delay = 0.0
        self.requests: list[dict[str, object]] = []
        self.lock = threading.Lock()


# Not forwarded: set again by the client or by this proxy for the body it sends.
_HOP_HEADERS = {"connection", "content-length", "content-encoding", "host", "keep-alive", "transfer-encoding"}


def _upstream_handler(state: _UpstreamState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        # `format` is the parameter's name in BaseHTTPRequestHandler.log_message, which this overrides.
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return None

        def do_GET(self) -> None:
            self._handle()

        def do_POST(self) -> None:
            self._handle()

        def _handle(self) -> None:
            if self.path.startswith("/__live/"):
                self._control()
                return
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length) if length else None
            with state.lock:
                headers = {name.lower(): value for name, value in self.headers.items()}
                state.requests.append({"method": self.command, "path": self.path, "headers": headers})
                mode, delay = state.mode, state.delay
            if mode == "down":
                # As a crashed API: the connection drops with no answer.
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            if delay:
                time.sleep(delay)
            if mode == "garbage":
                self._reply(200, b'{"status":"valid","certificate":', "application/json")
                return
            forwarded = {k: v for k, v in self.headers.items() if k.lower() not in _HOP_HEADERS}
            upstream = httpx.request(
                self.command, state.target + self.path, headers=forwarded, content=body, timeout=10
            )
            self.send_response(upstream.status_code)
            for name, value in upstream.headers.multi_items():
                if name.lower() not in _HOP_HEADERS:
                    self.send_header(name, value)
            self.send_header("content-length", str(len(upstream.content)))
            self.end_headers()
            self.wfile.write(upstream.content)

        def _control(self) -> None:
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            with state.lock:
                if url.path == "/__live/mode":
                    state.mode = query["mode"][0]
                    state.delay = float(query.get("delay", ["0"])[0])
                    payload: object = {"mode": state.mode, "delay": state.delay}
                elif url.path == "/__live/requests":
                    payload = state.requests
                elif url.path == "/__live/reset":
                    state.requests.clear()
                    payload = {}
                else:
                    self._reply(404, b"{}", "application/json")
                    return
            self._reply(200, json.dumps(payload).encode(), "application/json")

        def _reply(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("content-type", content_type)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


@contextmanager
def recording_upstream(target: str) -> Iterator[str]:
    """An HTTP proxy in front of `target` that records every request (method, path, headers) and can drop,
    delay or garble answers. Controlled over `/__live/mode?mode=pass|down|garbage&delay=<s>`,
    `/__live/requests` and `/__live/reset`. Yields its URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _upstream_handler(_UpstreamState(target)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)
