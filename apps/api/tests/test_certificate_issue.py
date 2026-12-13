"""BR-008: issuing the logged-in candidate's certificate (ADR 0004).

The eligibility policy is pure. The use case runs on the real issuing core, repository and hasher, on SQLite
and, when `ATTEST_TEST_POSTGRES_URL` is set, on PostgreSQL (the fixtures of `test_certificate_repository.py`).
Assessments and the account's name are not stored anywhere yet, so their two ports are fakes here, holding
facts as their future stores must: scoped to the owner, final once finished.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.ports.certificate_issue import AssessmentForCertificate
from src.application.services.certificate_issuance import CertificateIssuance
from src.application.use_cases.certificate_issue import (
    AssessmentNotEligible,
    AssessmentNotFound,
    CandidateNameMissing,
    CandidateNameNotCertifiable,
    CertificateGranted,
    IssueCertificate,
)
from src.domain.exceptions.certificate import RecordRule
from src.domain.policies.certificate_eligibility import (
    Eligible,
    FinalScores,
    NotEligible,
    NotEligibleReason,
    certificate_eligibility,
)
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.main import create_app
from tests.certificate_tables import create_certificate_tables
from tests.conftest import Outbox, make_auth, make_settings
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_certificate_repository import (  # noqa: F401 (pytest fixtures, used by name)
    HASHER,
    _count,
    engine,
    sessions,
    shared_engine,
)

pytestmark = pytest.mark.anyio

OWNER = UUID("11111111-1111-4111-8111-111111111111")
STRANGER = UUID("22222222-2222-4222-8222-222222222222")
NAME = "Ana Souza"
SCORES = FinalScores(technical=88, reasoning=80, independence=76)
NOW = datetime(2026, 12, 12, 14, 3, 7, 500_000, tzinfo=UTC)
GENERATE = "/api/v1/certificate/generate"


def _passed(account_id: UUID = OWNER, **changes: object) -> AssessmentForCertificate:
    facts = AssessmentForCertificate(
        assessment_id=uuid4(),
        account_id=account_id,
        track=Track.DATA_ENGINEER,
        status=AssessmentStatus.PASSED,
        interview_finished=True,
        final_scores=SCORES,
    )
    return replace(facts, **changes)  # type: ignore[arg-type]


class FakeAssessments:
    """Scoped to the owner in the lookup itself, as the real store must be."""

    def __init__(self, *assessments: AssessmentForCertificate, ignore_owner: bool = False) -> None:
        self.by_id = {a.assessment_id: a for a in assessments}
        self.ignore_owner = ignore_owner
        self.error: Exception | None = None

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> AssessmentForCertificate | None:
        if self.error is not None:
            raise self.error
        found = self.by_id.get(assessment_id)
        if found is None or (found.account_id != account_id and not self.ignore_owner):
            return None
        return found


class FakeNames:
    def __init__(self, names: dict[UUID, str] | None = None) -> None:
        self.names = {OWNER: NAME} if names is None else names
        self.calls = 0

    async def get_name(self, account_id: UUID) -> str | None:
        self.calls += 1
        return self.names.get(account_id)


def _use_case(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    assessments: FakeAssessments,
    names: FakeNames | None = None,
) -> IssueCertificate:
    issuance = CertificateIssuance(SqlCertificateRepository(sessions, HASHER), HASHER, lambda: NOW)
    return IssueCertificate(assessments, names or FakeNames(), issuance)


# --- The eligibility policy ---------------------------------------------------------------------------------


def test_policy_eligible_only_when_passed_with_interview_and_report() -> None:
    eligible = certificate_eligibility(AssessmentStatus.PASSED, interview_finished=True, final_scores=SCORES)
    assert eligible == Eligible(SCORES)


@pytest.mark.parametrize(
    ("status", "interview_finished", "scores", "reason"),
    [
        (AssessmentStatus.IN_PROGRESS, False, None, NotEligibleReason.NOT_FINISHED),
        (AssessmentStatus.IN_PROGRESS, True, SCORES, NotEligibleReason.NOT_FINISHED),
        (AssessmentStatus.NOT_PASSED, True, SCORES, NotEligibleReason.NOT_PASSED),
        (AssessmentStatus.ABANDONED, False, None, NotEligibleReason.NOT_PASSED),
        # Inconsistent stored facts fail closed: a pass is not enough on its own.
        (AssessmentStatus.PASSED, False, SCORES, NotEligibleReason.INTERVIEW_NOT_FINISHED),
        (AssessmentStatus.PASSED, True, None, NotEligibleReason.REPORT_MISSING),
    ],
)
def test_policy_refuses_with_the_first_missing_fact(
    status: AssessmentStatus, interview_finished: bool, scores: FinalScores | None, reason: NotEligibleReason
) -> None:
    assert certificate_eligibility(
        status, interview_finished=interview_finished, final_scores=scores
    ) == NotEligible(reason)


def test_policy_treats_a_status_it_does_not_know_as_unfinished() -> None:
    """A later status (generating, submitted, interviewing, pending) must never read as finished or passed."""
    unknown = cast(AssessmentStatus, "interviewing")
    refused = certificate_eligibility(unknown, interview_finished=True, final_scores=SCORES)
    assert refused == NotEligible(NotEligibleReason.NOT_FINISHED)


def test_policy_never_decides_a_pass_from_scores() -> None:
    perfect = FinalScores(technical=100, reasoning=100, independence=100)
    status = AssessmentStatus.NOT_PASSED
    refused = certificate_eligibility(status, interview_finished=True, final_scores=perfect)
    assert refused == NotEligible(NotEligibleReason.NOT_PASSED)


# --- The use case -------------------------------------------------------------------------------------------


async def test_issues_from_the_stored_facts_only(sessions: async_sessionmaker[AsyncSession]) -> None:  # noqa: F811
    assessment = _passed(track=Track.AI_ENGINEER)
    result = await _use_case(sessions, FakeAssessments(assessment)).issue(OWNER, assessment.assessment_id)

    assert isinstance(result, CertificateGranted)
    assert result.created is True
    record = result.certificate.record
    assert record.assessment_id == assessment.assessment_id
    assert record.candidate_name == NAME
    assert record.track is Track.AI_ENGINEER
    assert (record.technical_score, record.reasoning_score, record.independence_score) == (88, 80, 76)
    assert record.issued_at == NOW.replace(microsecond=0)
    assert HASHER.matches(record, result.certificate.salt, result.certificate.certificate_hash)
    assert await _count(sessions) == 1


async def test_asking_again_returns_the_same_certificate(sessions: async_sessionmaker[AsyncSession]) -> None:  # noqa: F811
    assessment = _passed()
    names = FakeNames()
    use_case = _use_case(sessions, FakeAssessments(assessment), names)
    first = await use_case.issue(OWNER, assessment.assessment_id)
    second = await use_case.issue(OWNER, assessment.assessment_id)

    assert isinstance(first, CertificateGranted)
    assert isinstance(second, CertificateGranted)
    assert second.created is False
    assert second.certificate == first.certificate
    assert names.calls == 1  # the stored certificate is returned without reading the facts again
    assert await _count(sessions) == 1


async def test_an_issued_certificate_never_changes_with_the_account_or_assessment(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    assessment = _passed()
    assessments = FakeAssessments(assessment)
    names = FakeNames()
    use_case = _use_case(sessions, assessments, names)
    first = await use_case.issue(OWNER, assessment.assessment_id)
    names.names[OWNER] = "Another Name"
    assessments.by_id[assessment.assessment_id] = replace(
        assessment, final_scores=FinalScores(technical=1, reasoning=1, independence=1)
    )
    again = await use_case.issue(OWNER, assessment.assessment_id)

    assert isinstance(first, CertificateGranted)
    assert isinstance(again, CertificateGranted)
    assert again.certificate == first.certificate
    assert again.certificate.record.candidate_name == NAME


async def test_another_accounts_assessment_is_not_found_before_any_certificate_lookup(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    theirs = _passed(account_id=STRANGER)
    names = FakeNames()
    use_case = _use_case(sessions, FakeAssessments(theirs), names)

    assert await use_case.issue(OWNER, theirs.assessment_id) == AssessmentNotFound()
    assert await use_case.issue(OWNER, uuid4()) == AssessmentNotFound()
    assert names.calls == 0
    assert await _count(sessions) == 0


async def test_another_accounts_certificate_is_not_found_even_once_issued(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    theirs = _passed(account_id=STRANGER)
    use_case = _use_case(sessions, FakeAssessments(theirs), FakeNames({STRANGER: "Their Name"}))
    assert isinstance(await use_case.issue(STRANGER, theirs.assessment_id), CertificateGranted)

    assert await use_case.issue(OWNER, theirs.assessment_id) == AssessmentNotFound()


async def test_a_reader_that_ignores_the_owner_still_does_not_leak(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    theirs = _passed(account_id=STRANGER)
    use_case = _use_case(sessions, FakeAssessments(theirs, ignore_owner=True))

    assert await use_case.issue(OWNER, theirs.assessment_id) == AssessmentNotFound()
    assert await _count(sessions) == 0


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"status": AssessmentStatus.IN_PROGRESS}, NotEligibleReason.NOT_FINISHED),
        ({"status": AssessmentStatus.NOT_PASSED}, NotEligibleReason.NOT_PASSED),
        ({"status": AssessmentStatus.ABANDONED}, NotEligibleReason.NOT_PASSED),
        ({"interview_finished": False}, NotEligibleReason.INTERVIEW_NOT_FINISHED),
        ({"final_scores": None}, NotEligibleReason.REPORT_MISSING),
    ],
)
async def test_a_not_eligible_assessment_issues_nothing(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    changes: dict[str, object],
    reason: NotEligibleReason,
) -> None:
    assessment = _passed(**changes)
    names = FakeNames()
    use_case = _use_case(sessions, FakeAssessments(assessment), names)
    result = await use_case.issue(OWNER, assessment.assessment_id)

    assert result == AssessmentNotEligible(reason)
    assert names.calls == 0
    assert await _count(sessions) == 0


async def test_no_stored_name_issues_nothing(sessions: async_sessionmaker[AsyncSession]) -> None:  # noqa: F811
    assessment = _passed()
    result = await _use_case(sessions, FakeAssessments(assessment), FakeNames({})).issue(
        OWNER, assessment.assessment_id
    )
    assert result == CandidateNameMissing()
    assert await _count(sessions) == 0


async def test_a_name_breaking_a_record_rule_issues_nothing_and_is_not_logged(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    assessment = _passed()
    secret_name = "Ana\x07SENTINEL-NAME"
    use_case = _use_case(sessions, FakeAssessments(assessment), FakeNames({OWNER: secret_name}))
    with caplog.at_level(logging.DEBUG):
        result = await use_case.issue(OWNER, assessment.assessment_id)

    assert result == CandidateNameNotCertifiable(RecordRule.CONTROL_CHARACTER)
    assert await _count(sessions) == 0
    assert "SENTINEL" not in caplog.text


async def test_a_reader_failure_propagates_and_issues_nothing(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    assessment = _passed()
    assessments = FakeAssessments(assessment)
    assessments.error = ConnectionError("assessment store down")
    with pytest.raises(ConnectionError):
        await _use_case(sessions, assessments).issue(OWNER, assessment.assessment_id)
    assert await _count(sessions) == 0


async def test_concurrent_requests_issue_one_certificate_and_all_get_it(
    shared_engine: AsyncEngine,  # noqa: F811
) -> None:
    shared = create_session_factory(shared_engine)
    assessment = _passed()
    use_case = _use_case(shared, FakeAssessments(assessment))
    results = await asyncio.gather(*(use_case.issue(OWNER, assessment.assessment_id) for _ in range(8)))

    granted = [r for r in results if isinstance(r, CertificateGranted)]
    assert len(granted) == 8
    assert sum(r.created for r in granted) == 1
    assert len({r.certificate.certificate_hash for r in granted}) == 1
    assert await _count(shared) == 1


# --- The route ----------------------------------------------------------------------------------------------


class IssueApp:
    def __init__(self, client: AsyncClient, assessments: FakeAssessments, names: FakeNames) -> None:
        self.client = client
        self.assessments = assessments
        self.names = names

    async def login(self, outbox: Outbox, email: str) -> UUID:
        await create_verified_account(self.client, outbox, email)
        assert (await self.client.post(f"{AUTH}/login", json=creds(email))).status_code == 200
        return UUID((await self.client.get(f"{AUTH}/session")).json()["id"])


@pytest.fixture
async def issue_app(outbox: Outbox) -> AsyncIterator[IssueApp]:
    """The API on SQLite and fakeredis: real auth, and the issue use case on the real certificate store."""
    db = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with db.begin() as conn:
        await conn.run_sync(create_certificate_tables)
    redis = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    attempts = RedisAttemptCounter(redis)
    sessions_ = create_session_factory(db)
    auth = make_auth(SqlAccountRepository(sessions_), redis, outbox, attempts=attempts)
    assessments, names = FakeAssessments(), FakeNames({})
    issue = _use_case(sessions_, assessments, names)
    app = create_app(make_settings(), auth=auth, attempts=attempts, certificate_issue=issue)
    transport = ASGITransport(app=app, client=("203.0.113.7", 50000))
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield IssueApp(client, assessments, names)
    await redis.aclose()
    await db.dispose()


async def _owned_assessment(issue_app: IssueApp, owner: UUID, **changes: object) -> UUID:
    assessment = _passed(account_id=owner, **changes)
    issue_app.assessments.by_id[assessment.assessment_id] = assessment
    issue_app.names.names[owner] = NAME
    return assessment.assessment_id


async def test_route_needs_a_login(issue_app: IssueApp) -> None:
    response = await issue_app.client.post(GENERATE, json={"assessmentId": str(uuid4())})
    assert response.status_code == 401
    assert error_code(response) == "UNAUTHENTICATED"


async def test_route_issues_then_returns_the_same_certificate(issue_app: IssueApp, outbox: Outbox) -> None:
    owner = await issue_app.login(outbox, "ana@example.com")
    assessment_id = await _owned_assessment(issue_app, owner)

    first = await issue_app.client.post(GENERATE, json={"assessmentId": str(assessment_id)})
    second = await issue_app.client.post(GENERATE, json={"assessmentId": str(assessment_id)})

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json() == second.json()
    body = first.json()
    assert set(body) == {"certificateHash", "certificate"}
    assert set(body["certificate"]) == {
        "candidateName",
        "track",
        "issuedAt",
    }
    assert body["certificate"]["candidateName"] == NAME
    assert body["certificate"]["issuedAt"] == "2026-12-12T14:03:07Z"
    assert len(body["certificateHash"]) == 64
    for response in (first, second):
        assert response.headers["cache-control"] == "no-store"


async def test_route_answers_another_accounts_assessment_as_unknown(
    issue_app: IssueApp, outbox: Outbox
) -> None:
    theirs = await _owned_assessment(issue_app, STRANGER)
    await issue_app.login(outbox, "ana@example.com")

    other = await issue_app.client.post(GENERATE, json={"assessmentId": str(theirs)})
    unknown = await issue_app.client.post(GENERATE, json={"assessmentId": str(uuid4())})

    assert other.status_code == unknown.status_code == 404
    assert other.json() == unknown.json() == {"error": {"code": "NOT_FOUND", "message": "Not found."}}
    assert other.headers["cache-control"] == "no-store"


async def test_route_refuses_a_not_eligible_assessment_with_the_reason(
    issue_app: IssueApp, outbox: Outbox
) -> None:
    owner = await issue_app.login(outbox, "ana@example.com")
    running = await _owned_assessment(
        issue_app, owner, status=AssessmentStatus.IN_PROGRESS, interview_finished=False, final_scores=None
    )
    response = await issue_app.client.post(GENERATE, json={"assessmentId": str(running)})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CERTIFICATE_NOT_ELIGIBLE"
    assert response.json()["error"]["reason"] == "not_finished"
    assert response.headers["cache-control"] == "no-store"


async def test_route_asks_for_a_name_first(issue_app: IssueApp, outbox: Outbox) -> None:
    owner = await issue_app.login(outbox, "ana@example.com")
    assessment_id = await _owned_assessment(issue_app, owner)
    del issue_app.names.names[owner]

    response = await issue_app.client.post(GENERATE, json={"assessmentId": str(assessment_id)})
    assert response.status_code == 409
    assert error_code(response) == "CANDIDATE_NAME_REQUIRED"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"assessmentId": "not-a-uuid"},
        # BR-004: a score, name or track sent by the browser is refused, never used.
        {"assessmentId": str(uuid4()), "technicalScore": 100},
        {"assessmentId": str(uuid4()), "candidateName": "Someone Else"},
        {"assessmentId": str(uuid4()), "track": "ai_engineer"},
    ],
)
async def test_route_takes_only_an_assessment_id(
    issue_app: IssueApp, outbox: Outbox, body: dict[str, object]
) -> None:
    await issue_app.login(outbox, "ana@example.com")
    response = await issue_app.client.post(GENERATE, json=body)
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"


async def test_route_refuses_a_foreign_origin(issue_app: IssueApp, outbox: Outbox) -> None:
    owner = await issue_app.login(outbox, "ana@example.com")
    assessment_id = await _owned_assessment(issue_app, owner)
    response = await issue_app.client.post(
        GENERATE, json={"assessmentId": str(assessment_id)}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
    assert issue_app.assessments.by_id  # untouched, and nothing issued:
    again = await issue_app.client.post(GENERATE, json={"assessmentId": str(assessment_id)})
    assert again.status_code == 201


async def test_route_answers_503_without_an_assessment_store(client: AsyncClient, outbox: Outbox) -> None:
    """The default app wires no issue use case: no assessment store or account name exists yet."""
    await create_verified_account(client, outbox, "ana@example.com")
    assert (await client.post(f"{AUTH}/login", json=creds("ana@example.com"))).status_code == 200
    response = await client.post(GENERATE, json={"assessmentId": str(uuid4())})
    assert response.status_code == 503
    assert error_code(response) == "SERVICE_UNAVAILABLE"
    assert response.headers["cache-control"] == "no-store"


async def test_issue_response_omits_scores_br_009(issue_app: IssueApp, outbox: Outbox) -> None:
    """BR-009: POST /certificate/generate returns the same scoreless summary as public verification."""
    owner = await issue_app.login(outbox, "ana@example.com")
    assessment_id = await _owned_assessment(issue_app, owner)
    response = await issue_app.client.post(GENERATE, json={"assessmentId": str(assessment_id)})
    assert response.status_code == 201
    body = response.json()
    assert set(body["certificate"]) == {"candidateName", "track", "issuedAt"}
    for forbidden in ("technicalScore", "reasoningScore", "independenceScore", "finalScore"):
        assert forbidden not in response.text
