"""The candidate's name and certificate issue end to end, browser to database (BR-008, ADR 0004, ADR 0006).

Opt-in, local only: `ATTEST_TEST_E2E=1` with `ATTEST_TEST_POSTGRES_URL` (a disposable database is created and
dropped, `tests/disposable_postgres`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis only: logging in writes
refresh tokens and login counters there, which expire on their own; nothing is flushed), `node`,
`apps/web/node_modules`, the end-to-end build in `apps/web/.next-e2e` (`ATTEST_E2E_PAGES=1 pnpm build` first:
this test never builds) and Chrome or Chromium (`ATTEST_TEST_CHROME`, or found on PATH).

It seeds three synthetic verified accounts (one with a stored name saved before the name rules, which breaks
one), starts FastAPI and `next start` with PostgreSQL, Redis and the API each behind a relay the browser test
can cut (`tests/switchable_port`), then runs `apps/web/tests/candidateName.e2e.test.ts` in headless Chrome on
the test-only page that mounts the real name form and issue hook. The password is generated per run and
never printed; the logs and the node output are checked for names, e-mails, the password and cookies.
"""

import os
import secrets
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.engine import create_engine
from src.infrastructure.database.models import AccountRow
from tests.certificate_tables import create_certificate_tables
from tests.disposable_postgres import disposable_database
from tests.live_stack import (
    NODE,
    WEB_DEPENDENCIES,
    WEB_DIR,
    as_json,
    free_port,
    run_node_test,
    running_api,
    running_web,
)
from tests.switchable_port import control_server, switchable_port

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
CHROME = os.environ.get("ATTEST_TEST_CHROME") or next(filter(None, map(shutil.which, BROWSERS)), None)
E2E_BUILT = (WEB_DIR / ".next-e2e" / "BUILD_ID").is_file()
WEB_TEST = "tests/candidateName.e2e.test.ts"
NODE_TESTS = 19

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("ATTEST_TEST_E2E"), reason="ATTEST_TEST_E2E is not set"),
    pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set"),
    pytest.mark.skipif(not REDIS_URL, reason="ATTEST_TEST_REDIS_URL is not set"),
    pytest.mark.skipif(NODE is None, reason="node is not installed"),
    pytest.mark.skipif(not WEB_DEPENDENCIES, reason="apps/web dependencies are not installed"),
    pytest.mark.skipif(
        not E2E_BUILT, reason="no end-to-end build: run `ATTEST_E2E_PAGES=1 pnpm build` in apps/web"
    ),
    pytest.mark.skipif(CHROME is None, reason="no Chrome or Chromium found (set ATTEST_TEST_CHROME)"),
]

# Synthetic: example.com is reserved for documentation (the API refuses special-use domains such as .test).
ACCOUNTS = {"ana": "ana@example.com", "bea": "bea@example.com", "legacy": "legacy@example.com"}
NAMES = {
    "ana": "Zoë Ñandú Exemplo",
    "bea": "Bea Exemplo",
    "legacyStored": "Ana  Legado",  # two spaces: breaks the spacing rule, as a name saved before the rules
    "legacyFixed": "Ana Legado",
}


def _through_relay(raw_url: str, port: int) -> str:
    """The same Redis URL (password and database kept) pointed at the relay on 127.0.0.1."""
    parts = urlsplit(raw_url)
    credentials, _, _ = parts.netloc.rpartition("@")
    netloc = f"{credentials}@127.0.0.1:{port}" if credentials else f"127.0.0.1:{port}"
    return parts._replace(netloc=netloc).geturl()


async def _seed(database_url: str, password: str) -> None:
    engine = create_engine(database_url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(create_certificate_tables)
        hashed = await BcryptPasswordHasher(rounds=4).hash(password)
        now = datetime.now(UTC)
        stored = {"ana": None, "bea": None, "legacy": NAMES["legacyStored"]}
        async with async_sessionmaker(engine)() as session, session.begin():
            for key, email in ACCOUNTS.items():
                session.add(
                    AccountRow(
                        id=uuid.uuid4(),
                        email=email,
                        name=stored[key],
                        password_hash=hashed,
                        email_verified_at=now,
                        created_at=now,
                    )
                )
    finally:
        await engine.dispose()


async def _stored_names(database_url: str) -> dict[str, str | None]:
    engine = create_engine(database_url)
    try:
        async with engine.connect() as conn:
            rows = (await conn.execute(select(AccountRow.email, AccountRow.name))).all()
    finally:
        await engine.dispose()
    return {email: name for email, name in rows}  # noqa: C416 (Row tuples, typed for mypy)


async def test_candidate_name_and_issue_from_browser_to_database(tmp_path: Path) -> None:
    assert CHROME is not None
    password = f"Synthetic-{secrets.token_urlsafe(18)}!"
    redis = urlsplit(REDIS_URL)
    assert redis.hostname is not None
    assert redis.port is not None
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        await _seed(database_url, password)
        assert url.host is not None
        with (
            switchable_port(url.host, url.port or 5432) as postgres_relay,
            switchable_port(redis.hostname, redis.port) as redis_relay,
        ):
            api_database = url.set(host="127.0.0.1", port=postgres_relay.port).render_as_string(
                hide_password=False
            )
            api_redis = _through_relay(REDIS_URL, redis_relay.port)
            web_port = free_port()
            web_origin = f"http://127.0.0.1:{web_port}"
            api_env = {
                "REDIS_URL": api_redis,
                "SECRET_KEY": secrets.token_hex(32),
                "FRONTEND_ORIGINS": web_origin,
            }
            with running_api(tmp_path, api_database, api_env) as (api_url, api_log):
                api = urlsplit(api_url)
                assert api.hostname is not None
                assert api.port is not None
                with (
                    switchable_port(api.hostname, api.port) as api_relay,
                    control_server(
                        {"postgres": postgres_relay, "redis": redis_relay, "api": api_relay}
                    ) as control,
                    running_web(
                        tmp_path,
                        f"http://127.0.0.1:{api_relay.port}",
                        {"ATTEST_E2E_PAGES": "1"},
                        port=web_port,
                    ) as (web_url, web_log),
                ):
                    fixture = {
                        "web": web_url,
                        "chrome": CHROME,
                        "control": control,
                        "password": password,
                        "accounts": ACCOUNTS,
                        "names": NAMES,
                    }
                    output = run_node_test(
                        WEB_TEST, {"ATTEST_E2E_NAME": as_json(fixture)}, expected_passes=NODE_TESTS
                    )
                    logs = {"api": api_log.read_text(), "web": web_log.read_text()}
        stored = await _stored_names(database_url)

    # Exactly what the browser saved, byte for byte; the save attempted during the outage left nothing.
    assert stored == {
        ACCOUNTS["ana"]: NAMES["ana"],
        ACCOUNTS["bea"]: NAMES["bea"],
        ACCOUNTS["legacy"]: NAMES["legacyFixed"],
    }
    private = [*NAMES.values(), "Intruso", "Ana Outra", *ACCOUNTS.values(), password]
    for label, text in (("node output", output), ("API log", logs["api"]), ("web log", logs["web"])):
        for value in private:
            assert value not in text, f"a synthetic name, e-mail or the password reached the {label}"
        for cookie in ("attest_access=", "attest_refresh="):
            assert cookie not in text, f"a session cookie reached the {label}"
