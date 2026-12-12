"""The web's results procedures against this API over real HTTP, with scripted AI (BR-006, BR-007, BR-015).

Opt-in, local only: `ATTEST_TEST_BFF=1`, `ATTEST_TEST_POSTGRES_URL` (a disposable database per run, its
schema from `alembic upgrade head`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis: logging in writes
refresh tokens and counters there). Needs `node` and `apps/web/node_modules`.

The API runs under uvicorn as `tests.scripted_api:app`: the production wiring with scripted AI providers, so
the run is deterministic and calls no model. This test logs two synthetic accounts in, takes one assessment
through generation, submission and the whole interview over HTTP, then runs
`apps/web/tests/assessmentResultsApi.integration.test.ts`, which calls the real tRPC procedures with
`API_URL` pointed at the running API: the results read, the report and the feedback each pending while the
provider is down, then retried, a concurrent request seeing the step still running, the stored grade ending
the assessment as passed (BR-007) and the feedback written after it, certificate issue reached past
eligibility, and another account answered not found.
"""

import os
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path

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
from tests.live_stack import API_DIR, NODE, WEB_DEPENDENCIES, as_json, run_node_test, running_api
from tests.scripted_api import script_json

WEB_TEST = "tests/assessmentResultsApi.integration.test.ts"
NODE_TESTS = 6
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
ORIGIN = "http://127.0.0.1:3999"
ACCOUNTS = {"owner": "results-owner@example.com", "other": "results-other@example.com"}

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("ATTEST_TEST_BFF"), reason="ATTEST_TEST_BFF is not set"),
    pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set"),
    pytest.mark.skipif(not REDIS_URL, reason="ATTEST_TEST_REDIS_URL is not set"),
    pytest.mark.skipif(NODE is None, reason="node is not installed"),
    pytest.mark.skipif(not WEB_DEPENDENCIES, reason="apps/web dependencies are not installed"),
]

DOWN: dict[str, object] = {"down": True}
# Three failures: the one scripted provider's three attempts, so the call answers 503.
PROVIDER_DOWN = [DOWN, DOWN, DOWN]


def _script() -> str:
    def reply(output: dict[str, object], delay: float = 0.0) -> dict[str, object]:
        return {"reply": as_text(output), "delay": delay}

    return script_json(
        challenge=[reply(CHALLENGE_OUTPUT)],
        questions=[reply(FIRST_QUESTION), reply(SECOND_QUESTION), reply(THIRD_QUESTION)],
        # Down for four grading attempts (the last answer, the first results read, the report request and
        # the read after it: BR-018), then slow enough for a second request to find the step running.
        grading=[*PROVIDER_DOWN * 4, reply(grading(), delay=2.0)],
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


def _cookie(client: httpx.AsyncClient) -> str:
    return "; ".join(f"{name}={value}" for name, value in client.cookies.items())


async def _login(api_url: str, email: str, password: str) -> httpx.AsyncClient:
    client = httpx.AsyncClient(base_url=api_url, headers={"origin": ORIGIN}, timeout=15)
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return client


async def _interview(client: httpx.AsyncClient) -> str:
    started = await client.post("/api/v1/challenge/generate", json={"track": "data_engineer"})
    assert started.status_code == 201, started.text
    assessment_id: str = started.json()["id"]
    submitted = await client.post(
        "/api/v1/challenge/submit", json={"assessment_id": assessment_id, "parts": SOLUTIONS}
    )
    assert submitted.status_code == 200, submitted.text
    # Two parts answered: three questions (BR-006).
    for turn, answer in enumerate(ANSWERS, start=1):
        step = await client.post(
            "/api/v1/interview/respond", json={"assessment_id": assessment_id, "turn": turn, "answer": answer}
        )
        assert step.status_code == 200, step.text
    assert step.json()["interview_finished"] is True
    return assessment_id


async def test_results_procedures_against_the_running_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    password = f"Synthetic-{secrets.token_urlsafe(18)}!"
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        await _migrate(database_url, monkeypatch)
        await _seed(database_url, password)
        api_env = {
            "REDIS_URL": REDIS_URL,
            "SECRET_KEY": secrets.token_hex(32),
            "FRONTEND_ORIGINS": ORIGIN,
            "ATTEST_SCRIPTED_AI": _script(),
        }
        with running_api(tmp_path, database_url, api_env, target="tests.scripted_api:app") as (api_url, log):
            owner = await _login(api_url, ACCOUNTS["owner"], password)
            other = await _login(api_url, ACCOUNTS["other"], password)
            try:
                assessment_id = await _interview(owner)
                fixture = {
                    "assessmentId": assessment_id,
                    "origin": ORIGIN,
                    "ownerCookie": _cookie(owner),
                    "otherCookie": _cookie(other),
                }
                output = run_node_test(
                    WEB_TEST,
                    {"API_URL": api_url, "ATTEST_RESULTS_INTEGRATION": as_json(fixture)},
                    expected_passes=NODE_TESTS,
                )
                # What the procedures left stored, read with the owner's own session.
                stored = (await owner.get(f"/api/v1/assessment/{assessment_id}")).json()
            finally:
                await owner.aclose()
                await other.aclose()
            api_log = log.read_text()

    assert stored["status"] == "passed"  # every hidden test passed, reasoning 80 (BR-007)
    assert stored["report"] is not None
    assert stored["feedback"] is not None
    for private in (password, *ACCOUNTS.values(), "attest_access=", "attest_refresh="):
        assert private not in output, "a credential or e-mail reached the node output"
        assert private not in api_log, "a credential or e-mail reached the API log"
