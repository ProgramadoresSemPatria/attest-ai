"""The challenge screen end to end: browser, web, BFF, FastAPI, PostgreSQL and Redis (BR-002, BR-004, BR-006).

Opt-in, local only: `ATTEST_TEST_E2E=1`, `ATTEST_TEST_POSTGRES_URL` (a disposable database per run, its
schema from `alembic upgrade head`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis). Needs `node`,
`apps/web/node_modules`, a production build from `pnpm build` (the test never builds), Chrome or Chromium,
and network access to Monaco's CDN, from which the page loads the editor.

FastAPI runs as `tests.scripted_api:app` (scripted AI). One synthetic account logs in through the login form;
its assessment is generated over HTTP with the two-part challenge in `tests/assessment_fakes.py`. The browser
then sees both parts, each in its own editor seeded with the starter query, the time left, a part run on its
visible data without submitting, a blank part marked and named in the confirmation without blocking the send,
one submission after the confirmation, and the interview on its first question; a reopened
challenge goes to the interview, and an assessment that is not the account's is not found. The stored
submission holds exactly the queries the editors held.
"""

import json
import os
import secrets
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

import anyio
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.config import get_settings
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.engine import create_engine
from src.infrastructure.database.models import AccountRow
from tests.assessment_fakes import CHALLENGE_OUTPUT, FIRST_QUESTION, SCENARIO, SOLUTIONS, as_text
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

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
CHROME = os.environ.get("ATTEST_TEST_CHROME") or next(filter(None, map(shutil.which, BROWSERS)), None)
BUILT = (WEB_DIR / ".next" / "BUILD_ID").is_file()
WEB_TEST = "tests/assessmentChallenge.e2e.test.ts"
NODE_TESTS = 8
# Synthetic: example.com is reserved for documentation (the API refuses special-use domains such as .test).
EMAIL = "challenge-e2e@example.com"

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


def _script() -> str:
    def reply(output: dict[str, object]) -> dict[str, object]:
        return {"reply": as_text(output)}

    # One challenge and one first question: a second submission run would find the script exhausted.
    return script_json(challenge=[reply(CHALLENGE_OUTPUT)], questions=[reply(FIRST_QUESTION)])


def _parts() -> list[dict[str, object]]:
    parts = CHALLENGE_OUTPUT["parts"]
    assert isinstance(parts, list)
    return [part for part in parts if isinstance(part, dict)]


def _question_text() -> str:
    question = FIRST_QUESTION["question"]
    assert isinstance(question, dict)
    return str(question["text"])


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
            session.add(
                AccountRow(
                    id=uuid.uuid4(),
                    email=EMAIL,
                    name="Synthetic Challenge Candidate",
                    password_hash=hashed,
                    email_verified_at=now,
                    created_at=now,
                )
            )
    finally:
        await engine.dispose()


async def _generate(api_url: str, origin: str, password: str) -> str:
    async with httpx.AsyncClient(base_url=api_url, headers={"origin": origin}, timeout=15) as client:
        login = await client.post("/api/v1/auth/login", json={"email": EMAIL, "password": password})
        assert login.status_code == 200, login.text
        started = await client.post("/api/v1/challenge/generate", json={"track": "data_engineer"})
        assert started.status_code == 201, started.text
        assessment_id: str = started.json()["id"]
        return assessment_id


async def _stored_submission(database_url: str, assessment_id: str) -> str:
    engine = create_engine(database_url)
    try:
        async with engine.connect() as conn:
            stored = await conn.scalar(
                text("SELECT CAST(submission AS TEXT) FROM assessments WHERE id = :id"),
                {"id": uuid.UUID(assessment_id)},
            )
    finally:
        await engine.dispose()
    assert isinstance(stored, str)
    return stored


async def test_challenge_screen_from_browser_to_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert CHROME is not None
    password = f"Synthetic-{secrets.token_urlsafe(18)}!"
    web_port = free_port()
    web_origin = f"http://127.0.0.1:{web_port}"
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        await _migrate(database_url, monkeypatch)
        await _seed(database_url, password)
        api_env = {
            "REDIS_URL": REDIS_URL,
            "SECRET_KEY": secrets.token_hex(32),
            "FRONTEND_ORIGINS": web_origin,
            "ATTEST_SCRIPTED_AI": _script(),
        }
        with running_api(tmp_path, database_url, api_env, target="tests.scripted_api:app") as (api_url, log):
            assessment_id = await _generate(api_url, web_origin, password)
            with running_web(tmp_path, api_url, port=web_port) as (web_url, web_log):
                fixture = {
                    "web": web_url,
                    "chrome": CHROME,
                    "password": password,
                    "email": EMAIL,
                    "assessmentId": assessment_id,
                    "scenario": SCENARIO,
                    "statements": [part["statement"] for part in _parts()],
                    "starters": [part["starter_code"] for part in _parts()],
                    "solutions": list(SOLUTIONS),
                    "firstQuestion": _question_text(),
                }
                output = run_node_test(
                    WEB_TEST, {"ATTEST_E2E_CHALLENGE": as_json(fixture)}, expected_passes=NODE_TESTS
                )
                logs = {"API log": log.read_text(), "web log": web_log.read_text()}
        stored = await _stored_submission(database_url, assessment_id)

    for solution in SOLUTIONS:
        assert json.dumps(solution) in stored, "the stored submission is not exactly what the editors held"
    for label, content in (("node output", output), *logs.items()):
        for private in (password, EMAIL, "attest_access=", "attest_refresh="):
            assert private not in content, f"a credential or e-mail reached the {label}"
