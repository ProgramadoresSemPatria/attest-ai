"""The web's journey procedures against this API over real HTTP, with scripted AI (BR-006, BR-014).

Opt-in, local only: `ATTEST_TEST_BFF=1`, `ATTEST_TEST_POSTGRES_URL` (a disposable database per run, its
schema from `alembic upgrade head`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis: logging in writes
refresh tokens and counters there). Needs `node` and `apps/web/node_modules`.

The API runs under uvicorn as `tests.scripted_api:app`, the production wiring with scripted AI providers, so
the run is deterministic and calls no model. This test logs two synthetic accounts in and runs
`apps/web/tests/assessmentJourneyApi.integration.test.ts`, which calls the real tRPC procedures with
`API_URL` pointed at the running API: start, a second start answered with the open assessment, the challenge
read, one part run, every part submitted, a prepared first question while the AI fails, the same and
different codes sent again, every answer, the end and the stored grade, an answer after it, abandon refused
and the waiting period; another account abandoning its own assessment; a third sending every part blank and
ending not passed with no interview; and the other accounts answered not found.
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

WEB_TEST = "tests/assessmentJourneyApi.integration.test.ts"
NODE_TESTS = 14
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
ORIGIN = "http://127.0.0.1:3999"
ACCOUNTS = {
    "owner": "journey-owner@example.com",
    "other": "journey-other@example.com",
    "blank": "journey-blank@example.com",
}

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
    def reply(output: dict[str, object]) -> dict[str, object]:
        return {"reply": as_text(output)}

    # In the order the run asks: three starts that generate (the owner's, the other account's, the blank
    # one's); the first question down on every attempt, so a prepared one is asked; the second and third from
    # the AI; then the grade and the feedback.
    return script_json(
        challenge=[reply(CHALLENGE_OUTPUT), reply(CHALLENGE_OUTPUT), reply(CHALLENGE_OUTPUT)],
        questions=[*PROVIDER_DOWN, reply(SECOND_QUESTION), reply(THIRD_QUESTION)],
        grading=[reply(grading())],
        feedback=[reply(feedback())],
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
                        name="Synthetic Journey Candidate",
                        password_hash=hashed,
                        email_verified_at=now,
                        created_at=now,
                    )
                )
    finally:
        await engine.dispose()


async def _session_cookie(api_url: str, email: str, password: str) -> str:
    async with httpx.AsyncClient(base_url=api_url, headers={"origin": ORIGIN}, timeout=15) as client:
        response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return "; ".join(f"{name}={value}" for name, value in client.cookies.items())


async def test_journey_procedures_against_the_running_api(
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
            fixture = {
                "api": api_url,
                "origin": ORIGIN,
                "ownerCookie": await _session_cookie(api_url, ACCOUNTS["owner"], password),
                "otherCookie": await _session_cookie(api_url, ACCOUNTS["other"], password),
                "blankCookie": await _session_cookie(api_url, ACCOUNTS["blank"], password),
                "solutions": list(SOLUTIONS),
                "answers": list(ANSWERS),
            }
            output = run_node_test(
                WEB_TEST,
                {"API_URL": api_url, "ATTEST_JOURNEY_INTEGRATION": as_json(fixture)},
                expected_passes=NODE_TESTS,
            )
            api_log = log.read_text()

    for private in (password, *ACCOUNTS.values(), "attest_access=", "attest_refresh="):
        assert private not in output, "a credential or e-mail reached the node output"
        assert private not in api_log, "a credential or e-mail reached the API log"
