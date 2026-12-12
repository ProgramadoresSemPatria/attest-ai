"""The results page end to end, browser to database, with scripted AI (BR-006, BR-007, BR-015, ADR 0005).

Opt-in, local only: `ATTEST_TEST_E2E=1` with `ATTEST_TEST_POSTGRES_URL` (a disposable database per run, its
schema from `alembic upgrade head`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis: logging in writes
refresh tokens and counters there), `node`, `apps/web/node_modules`, the production build in `apps/web/.next`
(`pnpm build` first: this test never builds) and Chrome or Chromium (`ATTEST_TEST_CHROME`, or on PATH).

Two FastAPI processes share the database, Redis and signing key:
- `tests.scripted_api:app`, the production wiring with scripted AI (no model is called), behind a relay the
  browser test can cut, served to the browser by one `next start`;
- `src.main:app` with no AI provider configured, which still reads stored assessments, served by a second
  `next start`.

Over HTTP it takes one account's assessment through the whole interview and another account's up to the
first question, then runs `apps/web/tests/assessmentResults.e2e.test.ts` in headless Chrome against the real
`/results/[sessionId]` page: logging in through the form, the grade pending while no AI answers (at the
interview's end, on the page's read and on its request) with no verdict, stored on retry with the final score
and FastAPI's pass, the feedback pending and stored on retry, both read back, the certificate offered for the
passed assessment and issued on request, another account's assessment not found, an unfinished interview, a
cut API, a stored result read through an API with no AI provider, and no session. The password is generated
per run and never printed; the logs and the node output are checked for e-mails, the password and cookies.
"""

import os
import re
import secrets
import shutil
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import anyio
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.config import get_settings
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.engine import create_engine
from src.infrastructure.database.models import AccountRow
from tests.assessment_fakes import (
    ANSWERS,
    CHALLENGE_OUTPUT,
    FIRST_QUESTION,
    SECOND_QUESTION,
    SOLUTIONS,
    THIRD_QUESTION,
    as_text,
    feedback,
    grading,
)
from tests.disposable_postgres import disposable_database
from tests.live_stack import (
    API_DIR,
    NODE,
    WEB_DEPENDENCIES,
    WEB_DIR,
    as_json,
    free_port,
    run_node_test,
    running_api,
    running_web,
)
from tests.scripted_api import script_json
from tests.switchable_port import control_server, switchable_port

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
CHROME = os.environ.get("ATTEST_TEST_CHROME") or next(filter(None, map(shutil.which, BROWSERS)), None)
BUILT = (WEB_DIR / ".next" / "BUILD_ID").is_file()
WEB_TEST = "tests/assessmentResults.e2e.test.ts"
NODE_TESTS = 11
# Synthetic: example.com is reserved for documentation (the API refuses special-use domains such as .test).
ACCOUNTS = {"owner": "results-e2e-owner@example.com", "other": "results-e2e-other@example.com"}

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("ATTEST_TEST_E2E"), reason="ATTEST_TEST_E2E is not set"),
    pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set"),
    pytest.mark.skipif(not REDIS_URL, reason="ATTEST_TEST_REDIS_URL is not set"),
    pytest.mark.skipif(NODE is None, reason="node is not installed"),
    pytest.mark.skipif(not WEB_DEPENDENCIES, reason="apps/web dependencies are not installed"),
    pytest.mark.skipif(not BUILT, reason="no production build: run `pnpm build` in apps/web"),
    pytest.mark.skipif(CHROME is None, reason="no Chrome or Chromium found (set ATTEST_TEST_CHROME)"),
]

DOWN: dict[str, object] = {"down": True}
# Three failures: the one scripted provider's three attempts, so the step answers 503.
PROVIDER_DOWN = [DOWN, DOWN, DOWN]


def _script() -> str:
    def reply(output: dict[str, object]) -> dict[str, object]:
        return {"reply": as_text(output)}

    # In the order the run asks: the owner's whole interview, then the other account's first question. The
    # grade is down three times: when the interview ends, when the page reads the pending assessment and when
    # it asks for the grade (the browser shows it pending), then answers on retry. The feedback is down once,
    # then answers on retry. Nothing more: a step asked for again would find the script exhausted (503).
    return script_json(
        challenge=[reply(CHALLENGE_OUTPUT), reply(CHALLENGE_OUTPUT)],
        questions=[
            *(reply(q) for q in (FIRST_QUESTION, SECOND_QUESTION, THIRD_QUESTION)),
            reply(FIRST_QUESTION),
        ],
        grading=[*PROVIDER_DOWN, *PROVIDER_DOWN, *PROVIDER_DOWN, reply(grading())],
        feedback=[*PROVIDER_DOWN, reply(feedback())],
    )


async def _migrate(database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("ENVIRONMENT", "dev")
    get_settings.cache_clear()
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    try:
        await anyio.to_thread.run_sync(command.upgrade, config, "head")
    finally:
        get_settings.cache_clear()


async def _seed(database_url: str, password: str) -> None:
    engine = create_engine(database_url)
    try:
        hashed = await BcryptPasswordHasher(rounds=4).hash(password)
        now = datetime.now(UTC)
        async with async_sessionmaker(engine)() as session, session.begin():
            for email in ACCOUNTS.values():
                session.add(
                    AccountRow(
                        id=uuid.uuid4(),
                        email=email,
                        name="Synthetic Results Candidate",
                        password_hash=hashed,
                        email_verified_at=now,
                        created_at=now,
                    )
                )
    finally:
        await engine.dispose()


async def _start(api_url: str, origin: str, email: str, password: str, *, finish: bool) -> str:
    """One assessment over HTTP: generated, submitted and, with `finish`, interviewed to the end."""
    async with httpx.AsyncClient(base_url=api_url, headers={"origin": origin}, timeout=15) as client:
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        started = await client.post("/api/v1/challenge/generate", json={"track": "data_engineer"})
        assert started.status_code == 201, started.text
        assessment_id: str = started.json()["id"]
        submitted = await client.post(
            "/api/v1/challenge/submit", json={"assessment_id": assessment_id, "parts": list(SOLUTIONS)}
        )
        assert submitted.status_code == 200, submitted.text
        if finish:
            for turn, answer in enumerate(ANSWERS, start=1):
                step = await client.post(
                    "/api/v1/interview/respond",
                    json={"assessment_id": assessment_id, "turn": turn, "answer": answer},
                )
                assert step.status_code == 200, step.text
            assert step.json()["interview_finished"] is True
            assert step.json()["assessment"]["status"] == "pending"  # no AI answered the grade
        return assessment_id


async def _stored(api_url: str, origin: str, password: str, assessment_id: str) -> dict[str, object]:
    async with httpx.AsyncClient(base_url=api_url, headers={"origin": origin}, timeout=15) as client:
        credentials = {"email": ACCOUNTS["owner"], "password": password}
        login = await client.post("/api/v1/auth/login", json=credentials)
        assert login.status_code == 200, login.text
        stored: dict[str, object] = (await client.get(f"/api/v1/assessment/{assessment_id}")).json()
        return stored


async def test_results_page_from_browser_to_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert CHROME is not None
    password = f"Synthetic-{secrets.token_urlsafe(18)}!"
    secret_key = secrets.token_hex(32)
    web_port, unwired_web_port = free_port(), free_port()
    web_origin = f"http://127.0.0.1:{web_port}"
    unwired_origin = f"http://127.0.0.1:{unwired_web_port}"
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        await _migrate(database_url, monkeypatch)
        await _seed(database_url, password)
        shared = {"REDIS_URL": REDIS_URL, "SECRET_KEY": secret_key}
        scripted_env = {**shared, "FRONTEND_ORIGINS": web_origin, "ATTEST_SCRIPTED_AI": _script()}
        unwired_env = {**shared, "FRONTEND_ORIGINS": unwired_origin}  # no AI provider: reads only
        scripted = "tests.scripted_api:app"
        with (
            running_api(tmp_path, database_url, scripted_env, target=scripted) as (api_url, log),
            running_api(tmp_path, database_url, unwired_env) as (unwired_api_url, unwired_log),
        ):
            owner_id = await _start(api_url, web_origin, ACCOUNTS["owner"], password, finish=True)
            other_id = await _start(api_url, web_origin, ACCOUNTS["other"], password, finish=False)
            api = urlsplit(api_url)
            assert api.hostname is not None
            assert api.port is not None
            with (
                switchable_port(api.hostname, api.port) as api_relay,
                control_server({"api": api_relay}) as control,
                running_web(tmp_path, f"http://127.0.0.1:{api_relay.port}", port=web_port) as web,
                running_web(tmp_path, unwired_api_url, port=unwired_web_port) as unwired_web,
            ):
                (web_url, web_log), (unwired_web_url, unwired_web_log) = web, unwired_web
                fixture = {
                    "web": web_url,
                    "unwiredWeb": unwired_web_url,
                    "chrome": CHROME,
                    "control": control,
                    "password": password,
                    "accounts": ACCOUNTS,
                    "ownerAssessment": owner_id,
                    "otherAssessment": other_id,
                }
                output = run_node_test(
                    WEB_TEST, {"ATTEST_E2E_RESULTS": as_json(fixture)}, expected_passes=NODE_TESTS
                )
                # The known login race runs as one `todo` test: reported on every run, never failing it.
                assert re.search(r"^# todo 1$", output, re.MULTILINE), output
                for line in output.splitlines():
                    if "# TODO" in line:
                        warnings.warn(line.strip(), stacklevel=1)
                logs = {
                    "API log": log.read_text(),
                    "unwired API log": unwired_log.read_text(),
                    "web log": web_log.read_text(),
                    "unwired web log": unwired_web_log.read_text(),
                }
            stored = await _stored(api_url, web_origin, password, owner_id)

    assert stored["status"] == "passed"  # FastAPI's grade, stored on the page's retry
    assert stored["report"] is not None
    assert stored["feedback"] is not None
    for label, text in (("node output", output), *logs.items()):
        for private in (password, *ACCOUNTS.values(), "attest_access=", "attest_refresh="):
            assert private not in text, f"a credential, cookie or e-mail reached the {label}"
