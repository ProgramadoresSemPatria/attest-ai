"""The web BFF's `verifyCertificate` against this API over real HTTP (BR-009, ADR 0004, ADR 0005).

Opt-in, local only: set `ATTEST_TEST_BFF=1`; needs `node` and `apps/web/node_modules`. The PostgreSQL test
also needs `ATTEST_TEST_POSTGRES_URL` and runs in a database created and dropped for it
(`tests/disposable_postgres`).

Each test starts the real app with uvicorn in a child process, from a scratch directory (so no `.env` is read)
and with a minimal environment, then runs `apps/web/tests/certificateVerificationApi.integration.test.ts`
with node, which calls the real BFF service with `API_URL` pointed at that server. Python owns the fixture:
the certificates stored, and the result the BFF must give for each identifier.
"""

import dataclasses
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.ports.certificate_repository import CertificateStored
from src.domain.entities.certificate import StoredCertificate
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import Base, CertificateRow
from tests.disposable_postgres import disposable_database
from tests.test_certificate_hash import (
    V1_DIGEST,
    V1_RECORD,
    V1_SALT,
    V2_DIGEST,
    V2_RECORD,
    V2_SALT,
    V3_RECORD,
    V4_DIGEST,
    V4_RECORD,
    V4_SALT,
)

API_DIR = Path(__file__).resolve().parents[1]
WEB_DIR = API_DIR.parent / "web"
WEB_TEST = "tests/certificateVerificationApi.integration.test.ts"
NODE = shutil.which("node")
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("ATTEST_TEST_BFF"), reason="ATTEST_TEST_BFF is not set"),
    pytest.mark.skipif(NODE is None, reason="node is not installed"),
    pytest.mark.skipif(
        not (WEB_DIR / "node_modules" / "typescript").is_dir(),
        reason="apps/web dependencies are not installed",
    ),
]
needs_postgres = pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")

V1 = StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT)
V2 = StoredCertificate(record=V2_RECORD, certificate_hash=V2_DIGEST, salt=V2_SALT)
# V3 shares V1's assessment, and storage keeps one certificate per assessment: sealed again, by the production
# `seal` with a fresh salt, under an assessment of its own.
_V3_RECORD = dataclasses.replace(V3_RECORD, assessment_id=uuid4())
_V3_SEALED = Sha256CertificateHasher().seal(_V3_RECORD)
V3 = StoredCertificate(record=_V3_RECORD, certificate_hash=_V3_SEALED.certificate_hash, salt=_V3_SEALED.salt)
V3_DIGEST = V3.certificate_hash
V4 = StoredCertificate(record=V4_RECORD, certificate_hash=V4_DIGEST, salt=V4_SALT)
UNKNOWN = "0123456789abcdef" * 4
MALFORMED = V1_DIGEST.upper()

VALID = "valid"
INVALID = {"status": "invalid"}
NOT_FOUND = {"status": "not_found"}
UNAVAILABLE = {"status": "unavailable"}

# Run by the node test between two reads: removes one certificate, as removal (BR-009, not built) would.
DELETE_SCRIPT = """
import asyncio, os, sys
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

async def main() -> None:
    engine = create_async_engine(os.environ["ATTEST_BFF_DATABASE_URL"])
    async with engine.begin() as conn:
        result = await conn.execute(
            text("DELETE FROM certificates WHERE certificate_hash = :hash"), {"hash": sys.argv[1]}
        )
        assert result.rowcount == 1
    await engine.dispose()

asyncio.run(main())
"""


def _valid(certificate: StoredCertificate) -> dict[str, Any]:
    record = certificate.record
    return {
        "status": VALID,
        "certificate": {
            "candidateName": record.candidate_name,
            "track": record.track.value,
            "issuedAt": record.issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "technicalScore": record.technical_score,
            "reasoningScore": record.reasoning_score,
            "independenceScore": record.independence_score,
        },
    }


def _case(label: str, certificate_id: str, expected: dict[str, Any], *, answers: bool) -> dict[str, Any]:
    return {"label": label, "id": certificate_id, "expected": expected, "answers": answers}


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


@contextmanager
def _api(scratch: Path, database_url: str | None) -> Iterator[tuple[str, Path]]:
    """The real app (`src.main:app`) under uvicorn on a free local port; yields its URL and its log file."""
    port = _free_port()
    env = {"PATH": os.environ["PATH"], "ENVIRONMENT": "test", "COOKIE_SECURE": "false"}
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    log_path = scratch / f"api-{port}.log"
    with log_path.open("w") as log:
        server = subprocess.Popen(  # noqa: S603 (fixed argv: this interpreter, uvicorn, a local port)
            [
                *(sys.executable, "-m", "uvicorn", "src.main:app", "--app-dir", str(API_DIR)),
                *("--host", "127.0.0.1", "--port", str(port), "--no-access-log"),
            ],
            cwd=scratch,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            url = f"http://127.0.0.1:{port}"
            _wait_until_up(url, server, log_path)
            yield url, log_path
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def _wait_until_up(url: str, server: subprocess.Popen[bytes], log_path: Path) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if server.poll() is not None:
            pytest.fail(f"the API exited at start:\n{log_path.read_text()}")
        try:
            if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    pytest.fail("the API did not answer /health within 30 seconds")


def _run_bff(api_url: str, fixture: dict[str, Any], extra_env: dict[str, str] | None = None) -> str:
    """Runs the node integration test; returns its output after checking every test ran and passed."""
    assert NODE is not None
    env = {"PATH": os.environ["PATH"], "API_URL": api_url, "ATTEST_BFF_INTEGRATION": json.dumps(fixture)}
    env.update(extra_env or {})
    result = subprocess.run(  # noqa: S603 (fixed argv: node and this repository's test file)
        [NODE, "--import", "./tests/support/register.mjs", "--test", "--test-reporter=tap", WEB_TEST],
        cwd=WEB_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = result.stdout + result.stderr
    expected = sum(2 if case["answers"] else 1 for case in fixture["cases"]) + (
        1 if "change" in fixture else 0
    )
    assert result.returncode == 0, output
    assert _tap_count(output, "pass") == expected, output
    assert _tap_count(output, "fail") == 0, output
    assert _tap_count(output, "skipped") == 0, output
    return output


def _tap_count(output: str, name: str) -> int:
    found = re.search(rf"^# {name} (\d+)$", output, re.MULTILINE)
    assert found, f"no '# {name}' line in the node output"
    return int(found.group(1))


def _assert_no_identifier(text: str, identifiers: list[str], *, prefix: int) -> None:
    for identifier in identifiers:
        assert identifier[:prefix] not in text, "a certificate identifier reached a log"


async def _seed(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    hasher = Sha256CertificateHasher()
    repository = SqlCertificateRepository(create_session_factory(engine), hasher)
    for certificate in (V1, V2, V3, V4):
        assert isinstance(await repository.add_once(certificate), CertificateStored)
    # Past the repository's checked write, as a broken or edited row would be: V2 no longer matches its hash.
    changed_score = 0 if V2_RECORD.technical_score != 0 else 1
    async with engine.begin() as conn:
        await conn.execute(
            update(CertificateRow)
            .where(CertificateRow.certificate_hash == V2_DIGEST)
            .values(technical_score=changed_score)
        )


@needs_postgres
async def test_bff_reads_real_answers_from_postgres(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        engine = create_engine(database_url)
        try:
            await _seed(engine)
        finally:
            await engine.dispose()

        fixture = {
            "cases": [
                _case("valid: ADR 0004 reference vector", V1_DIGEST, _valid(V1), answers=True),
                _case("valid: quotes and backslashes in the name", V3_DIGEST, _valid(V3), answers=True),
                _case("valid: right-to-left name with a joiner", V4_DIGEST, _valid(V4), answers=True),
                _case("invalid: stored record changed after sealing", V2_DIGEST, INVALID, answers=True),
                _case("not_found: well-formed but unknown", UNKNOWN, NOT_FOUND, answers=True),
                # The BFF refuses it before any request, so it gets no wire check.
                _case("not_found: malformed, never sent", MALFORMED, NOT_FOUND, answers=False),
            ],
            "change": {
                "id": V3_DIGEST,
                "before": _valid(V3),
                "after": NOT_FOUND,
                "command": [sys.executable, "-c", DELETE_SCRIPT, V3_DIGEST],
            },
        }
        with _api(tmp_path, database_url) as (api_url, log_path):
            output = _run_bff(api_url, fixture, {"ATTEST_BFF_DATABASE_URL": database_url})
            api_log = log_path.read_text()

    identifiers = [V1_DIGEST, V2_DIGEST, V3_DIGEST, V4_DIGEST, UNKNOWN]
    # The BFF logs nothing of an identifier; the app writes at most a 12-character prefix (ADR 0004).
    _assert_no_identifier(output, identifiers, prefix=12)
    _assert_no_identifier(api_log, identifiers, prefix=13)


async def test_bff_is_unavailable_when_the_api_has_no_database(tmp_path: Path) -> None:
    # The route answers 503 SERVICE_UNAVAILABLE: no verification is wired without a database.
    with _api(tmp_path, None) as (api_url, _):
        _run_bff(
            api_url,
            {"cases": [_case("unavailable: API without a database", V1_DIGEST, UNAVAILABLE, answers=True)]},
        )


async def test_bff_is_unavailable_when_the_database_is_unreachable(tmp_path: Path) -> None:
    # A configured database that refuses connections: the API's own failure, never a verdict.
    closed = f"postgresql+asyncpg://nobody:nothing@127.0.0.1:{_free_port()}/none"
    with _api(tmp_path, closed) as (api_url, _):
        output = _run_bff(
            api_url,
            {"cases": [_case("unavailable: database unreachable", V1_DIGEST, UNAVAILABLE, answers=True)]},
        )
    _assert_no_identifier(output, [V1_DIGEST], prefix=12)


async def test_bff_is_unavailable_when_nothing_listens(tmp_path: Path) -> None:
    api_url = f"http://127.0.0.1:{_free_port()}"
    _run_bff(
        api_url, {"cases": [_case("unavailable: connection refused", V1_DIGEST, UNAVAILABLE, answers=False)]}
    )
