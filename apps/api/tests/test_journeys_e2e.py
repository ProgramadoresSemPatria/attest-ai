"""The candidate's journeys in a real browser, with Playwright (BR-004, BR-006 to 009, 011 to 014, 020).

Opt-in, local only: `ATTEST_TEST_E2E=1` with `ATTEST_TEST_POSTGRES_URL` (a disposable database per run, its
schema from `alembic upgrade head`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis), `node`,
`apps/web/node_modules`, the production build in `apps/web/.next` (`pnpm build` first: this test never
builds), Chrome or Chromium (`ATTEST_TEST_CHROME`, or on PATH) and network access to Monaco's CDN.

The two runs, a desktop and a 390 px phone (the projects in `apps/web/playwright.config.ts`), each get a
stack of their own: `next start`, FastAPI as `tests.scripted_api:app` (the production wiring, no model
called) and a database, so a failure in one leaves the other untouched. `apps/web/tests/journeys/` then signs
up with the code from the console mailer, recovers a password, takes an assessment from its start to the
public certificate page, and resumes and abandons another. A journey that did not run or was skipped fails
the test. Playwright leaves a trace and a screenshot of each failure in `apps/web/test-results/`.

The passwords are generated per run, and the logs are checked for them and for session cookies. The API's log
does hold the e-mails and codes: that is what its console mailer is for, never used in prod.
"""

import json
import os
import secrets
import shutil
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

import anyio
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.config import get_settings
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.engine import create_engine
from src.infrastructure.database.models import AccountRow
from tests.assessment_fakes import (
    ANSWERS,
    CHALLENGE_OUTPUT,
    FIRST_QUESTION,
    SCENARIO,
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
    BASE_ENV,
    NODE,
    WEB_DEPENDENCIES,
    WEB_DIR,
    as_json,
    free_port,
    running_api,
    running_web,
)
from tests.scripted_api import script_json

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
# Playwright wants the executable's path, not its name on PATH.
CHROME = next(filter(None, map(shutil.which, (os.environ.get("ATTEST_TEST_CHROME") or "", *BROWSERS))), None)
BUILT = (WEB_DIR / ".next" / "BUILD_ID").is_file()
PLAYWRIGHT = WEB_DIR / "node_modules" / "@playwright" / "test" / "cli.js"
# One per journey: a journey added in apps/web/tests/journeys/ is counted here.
JOURNEYS = 4
QUESTIONS = (FIRST_QUESTION, SECOND_QUESTION, THIRD_QUESTION)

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

    # Two assessments start, and only one goes through the interview to its grade.
    return script_json(
        challenge=[reply(CHALLENGE_OUTPUT), reply(CHALLENGE_OUTPUT)],
        questions=[reply(question) for question in QUESTIONS],
        grading=[reply(grading())],
        feedback=[reply(feedback())],
    )


def _question_text(output: dict[str, object]) -> str:
    question = output["question"]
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


async def _seed(database_url: str, emails: list[str], password: str) -> None:
    """Verified accounts with no name, so the certificate has to ask for it."""
    engine = create_engine(database_url)
    try:
        hashed = await BcryptPasswordHasher(rounds=4).hash(password)
        now = datetime.now(UTC)
        async with async_sessionmaker(engine)() as session, session.begin():
            for email in emails:
                session.add(
                    AccountRow(
                        id=uuid.uuid4(),
                        email=email,
                        password_hash=hashed,
                        email_verified_at=now,
                        created_at=now,
                    )
                )
    finally:
        await engine.dispose()


async def _stored(database_url: str, email: str) -> tuple[str, str]:
    """The status and the submission of the account's one assessment."""
    engine = create_engine(database_url)
    try:
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT status, COALESCE(CAST(submission AS TEXT), '') FROM assessments"
                        " WHERE account_id = (SELECT id FROM accounts WHERE email = :email)"
                    ),
                    {"email": email},
                )
            ).one()
    finally:
        await engine.dispose()
    return str(row[0]), str(row[1])


def _run_playwright(project: str, stack: dict[str, object], report: Path) -> str:
    """Runs one project's journeys; returns the output once every journey ran and passed."""
    assert NODE is not None
    result = subprocess.run(  # noqa: S603 (fixed argv: node and this repository's Playwright)
        [NODE, str(PLAYWRIGHT), "test", f"--project={project}"],
        cwd=WEB_DIR,
        env={**BASE_ENV, "ATTEST_JOURNEYS": as_json(stack)},
        capture_output=True,
        check=False,
        encoding="utf-8",
        timeout=420,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    counts = json.loads(report.read_text(encoding="utf-8"))["stats"]
    assert counts["expected"] == JOURNEYS, output
    assert (counts["unexpected"], counts["flaky"], counts["skipped"]) == (0, 0, 0), output
    return output


@pytest.mark.parametrize("project", ["desktop", "mobile"])
async def test_journeys_from_browser_to_database(
    project: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    password = f"Synthetic-{secrets.token_urlsafe(18)}1!"
    new_password = f"Replaced-{secrets.token_urlsafe(18)}1!"
    # New addresses per run: Redis keeps the counters per e-mail. Synthetic: example.com is reserved.
    run = secrets.token_hex(4)
    accounts = {
        role: f"{role}-{run}@example.com" for role in ("newcomer", "recovering", "candidate", "returning")
    }
    seeded = [email for role, email in accounts.items() if role != "newcomer"]
    web_port = free_port()
    report = tmp_path / "journeys.json"
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        await _migrate(database_url, monkeypatch)
        await _seed(database_url, seeded, password)
        api_env = {
            "REDIS_URL": REDIS_URL,
            "SECRET_KEY": secrets.token_hex(32),
            "FRONTEND_ORIGINS": f"http://127.0.0.1:{web_port}",
            "ATTEST_SCRIPTED_AI": _script(),
        }
        with (
            running_api(tmp_path, database_url, api_env, target="tests.scripted_api:app") as (api_url, log),
            running_web(tmp_path, api_url, port=web_port) as (web_url, web_log),
        ):
            stack: dict[str, object] = {
                "web": web_url,
                "chrome": CHROME,
                "report": str(report),
                "apiLog": str(log),
                "password": password,
                "newPassword": new_password,
                "accounts": accounts,
                "candidateName": "Synthetic Journey Candidate",
                "scenario": SCENARIO,
                "solutions": SOLUTIONS,
                "questions": [_question_text(question) for question in QUESTIONS],
                "answers": ANSWERS,
            }
            output = _run_playwright(project, stack, report)
            api_text, web_text = log.read_text(), web_log.read_text()
        passed, submission = await _stored(database_url, accounts["candidate"])
        abandoned, _ = await _stored(database_url, accounts["returning"])

    assert (passed, abandoned) == ("passed", "abandoned")
    for solution in SOLUTIONS:
        assert json.dumps(solution) in submission, "the stored submission is not what the editor held"
    credentials = (password, new_password, "attest_access=", "attest_refresh=")
    for label, content in (("Playwright output", output), ("API log", api_text), ("web log", web_text)):
        for private in credentials:
            assert private not in content, f"a password or a cookie reached the {label}"
    for email in accounts.values():
        assert email not in web_text, "an e-mail reached the web log"
