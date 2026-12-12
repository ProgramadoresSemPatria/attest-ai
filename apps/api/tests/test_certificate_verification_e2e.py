"""The public verification page end to end, browser to database (BR-008, BR-009, ADR 0004, ADR 0005).

Opt-in, local only: `ATTEST_TEST_E2E=1` with `ATTEST_TEST_POSTGRES_URL` (a disposable database is created and
dropped, `tests/disposable_postgres`), `node`, `apps/web/node_modules`, a production build in `apps/web/.next`
(`pnpm build` first: this test never builds) and Chrome or Chromium (`ATTEST_TEST_CHROME`, or found on PATH).

It seeds synthetic certificates through the real repository, starts FastAPI under uvicorn, a recording proxy
in front of it (to count lookups, see the headers the web sends and simulate an outage or a slow API) and
`next start` with `TZ=Pacific/Kiritimati` (UTC+14, so a date formatted in the server's zone would show the
wrong day), then runs `apps/web/tests/certificateVerificationPage.e2e.test.tsx` in headless Chrome.
"""

import dataclasses
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.ports.certificate_repository import CertificateStored
from src.domain.entities.certificate import CERTIFICATE_FORMAT_V1, StoredCertificate
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import CertificateRow
from tests.certificate_tables import create_certificate_tables
from tests.disposable_postgres import disposable_database
from tests.live_stack import (
    NODE,
    WEB_DEPENDENCIES,
    WEB_DIR,
    as_json,
    assert_no_identifier,
    delete_certificate_command,
    recording_upstream,
    run_node_test,
    running_api,
    running_web,
)
from tests.test_certificate_hash import (
    V1_DIGEST,
    V1_RECORD,
    V1_SALT,
    V2_DIGEST,
    V2_RECORD,
    V2_SALT,
    V4_DIGEST,
    V4_RECORD,
    V4_SALT,
)

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
CHROME = os.environ.get("ATTEST_TEST_CHROME") or next(filter(None, map(shutil.which, BROWSERS)), None)
WEB_BUILT = (WEB_DIR / ".next" / "BUILD_ID").is_file()
WEB_TEST = "tests/certificateVerificationPage.e2e.test.tsx"

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("ATTEST_TEST_E2E"), reason="ATTEST_TEST_E2E is not set"),
    pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set"),
    pytest.mark.skipif(NODE is None, reason="node is not installed"),
    pytest.mark.skipif(not WEB_DEPENDENCIES, reason="apps/web dependencies are not installed"),
    pytest.mark.skipif(not WEB_BUILT, reason="no production build in apps/web"),
    pytest.mark.skipif(CHROME is None, reason="no Chrome or Chromium found"),
]

HASHER = Sha256CertificateHasher()
TRACK_LABELS = {
    Track.DATA_ENGINEER: "Data Engineer",
    Track.AI_ENGINEER: "AI Engineer",
    Track.FULL_STACK_ENGINEER: "Full Stack Engineer",
}
# Fixed tests in the node file, besides one per valid certificate.
FIXED_NODE_TESTS = 10


def _sealed(**changes: object) -> StoredCertificate:
    """A synthetic certificate sealed by the production `seal`, under an assessment of its own."""
    record = dataclasses.replace(V1_RECORD, assessment_id=uuid4(), **changes)
    sealed = HASHER.seal(record)
    return StoredCertificate(record=record, certificate_hash=sealed.certificate_hash, salt=sealed.salt)


V1 = StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT)
V2 = StoredCertificate(record=V2_RECORD, certificate_hash=V2_DIGEST, salt=V2_SALT)
V4 = StoredCertificate(record=V4_RECORD, certificate_hash=V4_DIGEST, salt=V4_SALT)
MARKUP_NAME = _sealed(
    candidate_name='Zoë O\'Brien <img src=x onerror=alert(1)> & "Ünal"',
    track=Track.AI_ENGINEER,
    issued_at=datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC),
    technical_score=0,
    reasoning_score=100,
    independence_score=57,
)
MIXED_DIRECTION = _sealed(
    candidate_name="Ali علي حسن 2026 Jr.",
    track=Track.FULL_STACK_ENGINEER,
    issued_at=datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC),
    technical_score=100,
    reasoning_score=0,
    independence_score=42,
)
TAMPERED = _sealed(candidate_name="Tampered Sentinel Qxv")
REMOVABLE = _sealed(candidate_name="Removal Sentinel Qyw", track=Track.AI_ENGINEER)
UNKNOWN = "f" * 64
STORED = [V1, V2, V4, MARKUP_NAME, MIXED_DIRECTION, TAMPERED, REMOVABLE]
VALID = [
    ("ADR 0004 reference vector", V1),
    ("accented Latin name, UTC day edge", V2),
    ("Persian name with a non-joiner", V4),
    ("name that looks like markup", MARKUP_NAME),
    ("mixed-direction name with digits", MIXED_DIRECTION),
]


def _expected(label: str, certificate: StoredCertificate) -> dict[str, object]:
    record = certificate.record
    return {
        "label": label,
        "id": certificate.certificate_hash,
        "name": record.candidate_name,
        "track": TRACK_LABELS[record.track],
        # The issue date in UTC, independent of the web server's zone.
        "date": record.issued_at.astimezone(UTC).strftime("%d/%m/%Y"),
        "issuedAt": record.issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scores": [record.technical_score, record.reasoning_score, record.independence_score],
    }


def _private_values() -> list[str]:
    values = [CERTIFICATE_FORMAT_V1]
    for certificate in STORED:
        values += [certificate.salt.hex(), str(certificate.record.assessment_id)]
    return values


async def _seed(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(create_certificate_tables)
    repository = SqlCertificateRepository(create_session_factory(engine), HASHER)
    for certificate in STORED:
        assert isinstance(await repository.add_once(certificate), CertificateStored)
    # Past the repository's checked write: the stored record no longer matches its hash.
    async with engine.begin() as conn:
        await conn.execute(
            update(CertificateRow)
            .where(CertificateRow.certificate_hash == TAMPERED.certificate_hash)
            .values(technical_score=TAMPERED.record.technical_score + 1)
        )


async def test_public_verification_page_from_browser_to_database(tmp_path: Path) -> None:
    assert CHROME is not None
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        engine = create_engine(database_url)
        try:
            await _seed(engine)
        finally:
            await engine.dispose()

        with (
            running_api(tmp_path, database_url) as (api_url, api_log),
            recording_upstream(api_url) as upstream_url,
            running_web(tmp_path, upstream_url, {"TZ": "Pacific/Kiritimati"}) as (web_url, web_log),
        ):
            fixture = {
                "web": web_url,
                "upstream": upstream_url,
                "chrome": CHROME,
                "valid": [_expected(label, certificate) for label, certificate in VALID],
                "tampered": {"id": TAMPERED.certificate_hash, "name": TAMPERED.record.candidate_name},
                "removable": _expected("removable", REMOVABLE),
                "removeCommand": delete_certificate_command(REMOVABLE.certificate_hash),
                "unknown": UNKNOWN,
                "privateValues": _private_values(),
            }
            output = run_node_test(
                WEB_TEST,
                {"ATTEST_E2E": as_json(fixture), "ATTEST_LIVE_DATABASE_URL": database_url},
                expected_passes=len(VALID) + FIXED_NODE_TESTS,
            )
            logs = {"api": api_log.read_text(), "web": web_log.read_text()}

    identifiers = [certificate.certificate_hash for certificate in STORED] + [UNKNOWN]
    # No log holds an identifier: the web and the test output none of it, the API at most 12 characters.
    assert_no_identifier(output, identifiers, prefix=12)
    assert_no_identifier(logs["web"], identifiers, prefix=12)
    assert_no_identifier(logs["api"], identifiers, prefix=13)
