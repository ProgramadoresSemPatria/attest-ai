"""An assessment end to end through the routes: start, submit, interview, report, feedback, abandon.

Real SQLite store, real child-process executor, fakeredis counts; the AI is scripted. Covers BR-002 (no answer
key out), BR-004 (server-side tests), BR-005 (telemetry), BR-006 (2 to 3 questions, pending and resumable),
BR-007 (report once), BR-010 (executions), BR-014 (ownership, abandon, waiting period) and BR-015 (feedback).
"""

import asyncio
import copy
from collections.abc import Callable, Sequence
from datetime import timedelta
from uuid import UUID

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.challenge import Dataset, SqlRun
from src.application.ports.ai import AiUnavailable
from src.application.ports.challenge import ExecutorBusy
from src.application.use_cases.assessment_lifecycle import AssessmentLifecycle
from src.application.use_cases.candidate_name import CandidateNames
from src.domain.policies.assessment_limits import EXECUTIONS_PER_ASSESSMENT
from src.infrastructure.database.candidate_name_store import SqlCandidateNameStore
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.database.models import AssessmentRow
from src.infrastructure.execution.sql_executor import SubprocessSqlExecutor
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.main import build_certificate_issue, build_certificate_verification
from tests.assessment_fakes import (
    ANSWERS,
    CHALLENGE_OUTPUT,
    CORRECT_SOLUTION,
    CORRECT_SOLUTION_2,
    EXPECTED_SOLUTION,
    EXPECTED_SOLUTION_2,
    FIRST_QUESTION,
    NO_QUESTION,
    PREPARED,
    SECOND_QUESTION,
    SOLUTIONS,
    THIRD_QUESTION,
    WRONG_SOLUTIONS,
    as_text,
    feedback,
    grading,
)
from tests.assessment_support import (
    ASSESSMENTS,
    GENERATE,
    QUESTION,
    RESPOND,
    SUBMIT,
    install_lifecycle,
    login,
    no_backoff,
    scripted,
)
from tests.conftest import Outbox
from tests.support import error_code

pytestmark = pytest.mark.anyio

DOWN = AiUnavailable("provider down")
# What the platform tries before giving up: 3 attempts on the one scripted provider.
PROVIDER_DOWN = (DOWN, DOWN, DOWN)


class Flow:
    """The lifecycle's scripted AI, and the client calls of one candidate."""

    def __init__(self, client: AsyncClient, install: Callable[..., AssessmentLifecycle]) -> None:
        self.client = client
        self._install = install
        self.challenge = scripted(as_text(CHALLENGE_OUTPUT))
        self.questions = scripted(as_text(FIRST_QUESTION), as_text(SECOND_QUESTION), as_text(THIRD_QUESTION))
        self.grading = scripted(as_text(grading()))
        self.feedback = scripted(as_text(feedback()))
        self.responses: list[Response] = []
        self.lifecycle = self.reinstall()

    def reinstall(self, **overrides: object) -> AssessmentLifecycle:
        options: dict[str, object] = {
            "challenge": self.challenge,
            "questions": self.questions,
            "grading": self.grading,
            "feedback": self.feedback,
        }
        self.lifecycle = self._install(**(options | overrides))
        return self.lifecycle

    async def post(self, path: str, body: dict[str, object]) -> Response:
        response = await self.client.post(path, json=body)
        self.responses.append(response)
        return response

    async def start(self) -> str:
        response = await self.post(GENERATE, {"track": "data_engineer"})
        assert response.status_code == 201, response.text
        assessment_id: str = response.json()["assessmentId"]
        return assessment_id

    async def submit(
        self, assessment_id: str, solutions: Sequence[str] = SOLUTIONS, **extra: object
    ) -> Response:
        return await self.post(SUBMIT, {"assessmentId": assessment_id, "solutions": list(solutions), **extra})

    async def respond(self, assessment_id: str, turn: int, answer: str | None = None) -> Response:
        text = answer if answer is not None else ANSWERS[turn - 1]
        return await self.post(RESPOND, {"assessmentId": assessment_id, "turn": turn, "answer": text})

    async def view(self, assessment_id: str) -> dict[str, object]:
        response = await self.client.get(f"{ASSESSMENTS}/{assessment_id}")
        self.responses.append(response)
        assert response.status_code == 200, response.text
        body: dict[str, object] = response.json()
        return body

    def answer_key_never_left(self) -> None:
        secrets = (EXPECTED_SOLUTION, EXPECTED_SOLUTION_2, *PREPARED, "NULL amounts and refunds only", "9.00")
        for response in self.responses:
            for secret in secrets:
                assert secret not in response.text
            assert "expected" not in response.text.lower()


@pytest.fixture
def flow(app: FastAPI, db_engine: AsyncEngine, redis_server: FakeServer, client: AsyncClient) -> Flow:
    def install(**options: object) -> AssessmentLifecycle:
        return install_lifecycle(app, db_engine, redis_server, **options)  # type: ignore[arg-type]

    return Flow(client, install)


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    no_backoff(monkeypatch)


async def test_a_whole_assessment_with_three_questions(flow: Flow, outbox: Outbox) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    submitted = await flow.submit(assessment_id)
    assert submitted.status_code == 200, submitted.text
    assert submitted.headers["cache-control"] == "no-store"
    step = submitted.json()
    submission = step["assessment"]["submission"]
    # Two parts, each run on its visible tables and its hidden dataset: 4 tests, one execution.
    assert (submission["testsPassed"], submission["testsTotal"]) == (4, 4)
    assert submission["executions"] == 1
    assert [(part["part"], part["testsPassed"], part["testsTotal"]) for part in submission["parts"]] == [
        (1, 2, 2),
        (2, 2, 2),
    ]
    assert submission["parts"][0]["result"]["outcome"] == "rows"
    assert submission["parts"][1]["result"]["columns"] == ["customer_id", "n"]
    assert step["question"]["turn"] == 1
    # Line 4 of the submission as the AI read it is line 3 of part 1's own query.
    assert step["question"]["citation"] == {
        "part": 1,
        "lineStart": 3,
        "lineEnd": 3,
        "documentLineStart": 4,
        "documentLineEnd": 4,
        "snippet": "status = 'paid'",
    }

    second = (await flow.respond(assessment_id, 1)).json()
    assert second["question"]["turn"] == 2
    third = (await flow.respond(assessment_id, 2)).json()
    assert third["question"]["turn"] == 3
    ended = (await flow.respond(assessment_id, 3)).json()
    assert ended["question"] is None
    assert ended["interviewFinished"] is True

    report = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})
    assert report.status_code == 200, report.text
    assert report.json() == {"technicalScore": 70, "reasoningScore": 70, "independenceScore": 70}
    written = await flow.post(f"{ASSESSMENTS}/feedback", {"assessmentId": assessment_id})
    assert written.status_code == 200, written.text
    assert set(written.json()) == {"strengths", "mistakes", "improvements", "recommendations"}

    view = await flow.view(assessment_id)
    assert view["status"] == "in_progress"  # no pass decided: D-03
    assert [turn["answer"] for turn in view["turns"]] == list(ANSWERS)  # type: ignore[index, union-attr]
    assert view["report"] is not None
    assert view["feedback"] is not None
    flow.answer_key_never_left()
    # ADR 0001: every AI call of the assessment counted toward its own cap.
    for models in (flow.challenge, flow.questions, flow.grading, flow.feedback):
        assert set(models.assessment_ids) == {assessment_id}


async def test_br006_the_interview_ends_after_the_second_answer_when_the_ai_has_nothing_more(
    flow: Flow, outbox: Outbox
) -> None:
    flow.questions = scripted(as_text(FIRST_QUESTION), as_text(SECOND_QUESTION), as_text(NO_QUESTION))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await flow.submit(assessment_id)
    await flow.respond(assessment_id, 1)

    ended = (await flow.respond(assessment_id, 2)).json()

    assert ended["question"] is None
    assert ended["interviewFinished"] is True
    third = await flow.respond(assessment_id, 3)
    assert third.status_code == 409
    assert error_code(third) == "INTERVIEW_OVER"


async def test_br006_a_fourth_answer_is_refused(flow: Flow, outbox: Outbox) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await flow.submit(assessment_id)
    for turn in (1, 2, 3):
        assert (await flow.respond(assessment_id, turn)).status_code == 200

    fourth = await flow.respond(assessment_id, 4, "One more thing.")

    assert fourth.status_code == 409
    assert error_code(fourth) == "INTERVIEW_OVER"


async def test_br004_a_result_claimed_by_the_browser_is_ignored(flow: Flow, outbox: Outbox) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    response = await flow.submit(assessment_id, WRONG_SOLUTIONS, passed=True, testsPassed=4, score=100)

    assert response.status_code == 200, response.text
    submission = response.json()["assessment"]["submission"]
    assert (submission["testsPassed"], submission["testsTotal"]) == (0, 4)


async def test_br003_a_forbidden_query_is_a_failed_execution_with_no_server_detail(
    flow: Flow, outbox: Outbox
) -> None:
    flow.questions = scripted(as_text(question_on_line_one()))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    response = await flow.submit(assessment_id, ["SELECT * FROM read_csv('/etc/passwd')", CORRECT_SOLUTION_2])

    submission = response.json()["assessment"]["submission"]
    assert submission["testsPassed"] == 2  # part 2 only
    assert submission["parts"][0]["testsPassed"] == 0
    assert submission["parts"][0]["result"] == {
        "outcome": "failed",
        "columns": [],
        "rows": [],
        "truncated": False,
        "failure": "forbidden",
        "message": None,
    }


def question_on_line_one() -> dict[str, object]:
    return {
        "question": {
            "text": "Why read from a file here?",
            "line_start": 2,
            "line_end": 2,
            "snippet": "read_csv",
        }
    }


async def test_br006_provider_down_keeps_the_submission_and_the_same_request_resumes(
    flow: Flow, outbox: Outbox
) -> None:
    flow.questions = scripted(*PROVIDER_DOWN, as_text(FIRST_QUESTION))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    down = await flow.submit(assessment_id)
    assert down.status_code == 503
    assert error_code(down) == "SERVICE_UNAVAILABLE"
    pending = await flow.view(assessment_id)
    assert pending["submission"] is not None
    assert pending["turns"] == []

    resumed = await flow.submit(assessment_id)
    assert resumed.status_code == 200
    assert resumed.json()["question"]["turn"] == 1
    # The solution ran once: the retry read what was stored.
    assert resumed.json()["assessment"]["submission"]["executions"] == 1

    other_code = await flow.submit(assessment_id, WRONG_SOLUTIONS)
    assert other_code.status_code == 409
    assert other_code.json()["error"]["reason"] == "already_submitted"


async def test_br006_provider_down_after_an_answer_keeps_it_and_the_interview_resumes(
    flow: Flow, outbox: Outbox
) -> None:
    flow.questions = scripted(as_text(FIRST_QUESTION), *PROVIDER_DOWN, as_text(SECOND_QUESTION))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await flow.submit(assessment_id)

    down = await flow.respond(assessment_id, 1)
    assert down.status_code == 503
    turns = (await flow.view(assessment_id))["turns"]
    assert turns[0]["answer"] == ANSWERS[0]  # type: ignore[index]

    resumed = await flow.post(QUESTION, {"assessmentId": assessment_id})
    assert resumed.status_code == 200
    assert resumed.json()["question"]["turn"] == 2
    # The same answer again is a retry, not a new one; another answer to a closed turn is refused.
    assert (await flow.respond(assessment_id, 1)).json()["question"]["turn"] == 2
    changed = await flow.respond(assessment_id, 1, "Something else entirely.")
    assert changed.status_code == 409
    assert changed.json()["error"]["reason"] == "not_the_open_turn"


async def test_br007_the_report_waits_for_the_interview_and_the_feedback_for_the_report(
    flow: Flow, outbox: Outbox
) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await flow.submit(assessment_id)

    early_report = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})
    early_feedback = await flow.post(f"{ASSESSMENTS}/feedback", {"assessmentId": assessment_id})

    assert early_report.status_code == 409
    assert early_report.json()["error"]["reason"] == "interview_not_finished"
    assert early_feedback.status_code == 409
    assert early_feedback.json()["error"]["reason"] == "report_missing"
    assert flow.grading.assessment_ids == []


async def test_br015_a_failed_feedback_keeps_the_report_which_is_never_graded_again(
    flow: Flow, outbox: Outbox
) -> None:
    flow.feedback = scripted(*PROVIDER_DOWN, as_text(feedback()))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await flow.submit(assessment_id)
    for turn in (1, 2, 3):
        await flow.respond(assessment_id, turn)
    first = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})

    down = await flow.post(f"{ASSESSMENTS}/feedback", {"assessmentId": assessment_id})
    again = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})
    resumed = await flow.post(f"{ASSESSMENTS}/feedback", {"assessmentId": assessment_id})

    assert down.status_code == 503
    assert again.json() == first.json()
    assert len(flow.grading.assessment_ids) == 1  # graded once
    assert resumed.status_code == 200
    stored = await flow.post(f"{ASSESSMENTS}/feedback", {"assessmentId": assessment_id})
    assert stored.json() == resumed.json()


async def test_br005_malformed_telemetry_is_dropped_and_the_submission_goes_on(
    flow: Flow, outbox: Outbox
) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    response = await flow.submit(assessment_id, telemetry={"pasteCount": "many", "tabSwitches": -3})

    assert response.status_code == 200
    record = await flow.lifecycle.view(await account_id(flow), UUID(assessment_id))
    assert record.submission is not None
    assert record.submission.telemetry is None


async def test_br005_the_second_question_covers_a_pasted_snippet_still_in_the_code(
    flow: Flow, outbox: Outbox
) -> None:
    # The 2nd question first cites document line 5, which no paste covers: refused and asked again (BR-005).
    flow.questions = scripted(as_text(FIRST_QUESTION), as_text(THIRD_QUESTION), as_text(SECOND_QUESTION))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    telemetry = {
        "pasteCount": 1,
        "pastedSnippets": ["sum(amount)"],
        "tabSwitches": 0,
        "timeSpentSeconds": 600,
    }
    await flow.submit(assessment_id, telemetry=telemetry)

    second = (await flow.respond(assessment_id, 1)).json()["question"]

    assert second["turn"] == 2
    assert second["citation"]["snippet"] == "sum(amount)"


async def test_br014_an_assessment_is_visible_and_usable_only_by_its_account(
    flow: Flow, outbox: Outbox
) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await login(flow.client, outbox, "someone-else@example.com")

    calls = [
        await flow.client.get(f"{ASSESSMENTS}/{assessment_id}"),
        await flow.submit(assessment_id),
        await flow.respond(assessment_id, 1),
        await flow.post(QUESTION, {"assessmentId": assessment_id}),
        await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id}),
        await flow.post(f"{ASSESSMENTS}/feedback", {"assessmentId": assessment_id}),
        await flow.post(f"{ASSESSMENTS}/abandon", {"assessmentId": assessment_id}),
    ]
    unknown = await flow.client.get(f"{ASSESSMENTS}/{UUID(int=7)}")

    for response in [*calls, unknown]:
        assert response.status_code == 404
        assert error_code(response) == "NOT_FOUND"
        assert response.json() == unknown.json()


async def test_br014_abandoning_a_pending_assessment_ends_it_and_starts_the_waiting_period(
    flow: Flow, outbox: Outbox
) -> None:
    flow.questions = scripted(*PROVIDER_DOWN)
    flow.reinstall(retry_wait=timedelta(days=7))
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    assert (await flow.submit(assessment_id)).status_code == 503  # pending

    abandoned = await flow.post(f"{ASSESSMENTS}/abandon", {"assessmentId": assessment_id})
    again = await flow.post(f"{ASSESSMENTS}/abandon", {"assessmentId": assessment_id})
    after = await flow.submit(assessment_id)
    restart = await flow.post(GENERATE, {"track": "data_engineer"})

    assert abandoned.status_code == 200
    assert abandoned.json()["status"] == "abandoned"
    assert abandoned.json()["endedAt"] is not None
    assert again.json() == abandoned.json()
    assert after.status_code == 409
    assert after.json()["error"]["reason"] == "finished"
    assert restart.status_code == 409
    assert error_code(restart) == "TRACK_WAITING_PERIOD"
    assert restart.json()["error"]["opensAt"] > abandoned.json()["endedAt"]


async def test_br010_the_31st_execution_of_an_assessment_is_refused(
    flow: Flow, outbox: Outbox, redis_server: FakeServer
) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    counter = RedisAttemptCounter(FakeAsyncRedis(server=redis_server, decode_responses=True))
    for _ in range(EXECUTIONS_PER_ASSESSMENT):
        await counter.increment(f"assessment_executions:{assessment_id}", 60)

    response = await flow.submit(assessment_id)

    assert response.status_code == 429
    assert error_code(response) == "TOO_MANY_ATTEMPTS"
    assert (await flow.view(assessment_id))["submission"] is None


async def test_adr0002_a_busy_executor_answers_503_stores_nothing_and_spends_no_execution(
    flow: Flow, outbox: Outbox, redis_server: FakeServer
) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    class Busy:
        async def run(self, **_: object) -> SqlRun:
            raise ExecutorBusy

    flow.reinstall(executor=Busy())
    response = await flow.submit(assessment_id)

    assert response.status_code == 503
    assert (await flow.view(assessment_id))["submission"] is None
    counter = RedisAttemptCounter(FakeAsyncRedis(server=redis_server, decode_responses=True))
    assert await counter.count(f"assessment_executions:{assessment_id}") == 0


async def test_a_generated_challenge_whose_answer_key_fails_is_discarded(flow: Flow, outbox: Outbox) -> None:
    broken = copy.deepcopy(CHALLENGE_OUTPUT)
    broken["parts"][1]["expected_solution"] = "SELECT no_such_column FROM shop_orders"  # type: ignore[index]
    flow.reinstall(challenge=scripted(as_text(broken)))
    await login(flow.client, outbox)

    response = await flow.post(GENERATE, {"track": "data_engineer"})

    assert response.status_code == 503
    flow.reinstall()
    assert (await flow.post(GENERATE, {"track": "data_engineer"})).status_code == 201  # nothing was stored


async def account_id(flow: Flow) -> UUID:
    me = await flow.client.get("/api/v1/auth/session")
    return UUID(me.json()["id"])


async def test_a_generated_challenge_whose_starter_code_already_passes_is_discarded(
    flow: Flow, outbox: Outbox
) -> None:
    trivial = copy.deepcopy(CHALLENGE_OUTPUT)
    trivial["parts"][0]["starter_code"] = EXPECTED_SOLUTION  # type: ignore[index]
    flow.reinstall(challenge=scripted(as_text(trivial)))
    await login(flow.client, outbox)

    response = await flow.post(GENERATE, {"track": "data_engineer"})

    assert response.status_code == 503


@pytest.mark.parametrize("solutions", [[CORRECT_SOLUTION], [*SOLUTIONS, CORRECT_SOLUTION]], ids=["1", "3"])
async def test_a_submission_needs_one_query_per_part(
    flow: Flow, outbox: Outbox, solutions: list[str]
) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    response = await flow.submit(assessment_id, solutions)

    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"
    assert (await flow.view(assessment_id))["submission"] is None


class GatedExecutor:
    """The real executor, held at a gate: the test decides when the first run may finish."""

    def __init__(self) -> None:
        self.runs = 0
        self.entered = asyncio.Event()
        self.gate = asyncio.Event()
        self._real = SubprocessSqlExecutor(max_concurrent=4)

    async def run(
        self, *, datasets: Sequence[Dataset], expected: str, candidate: str, time_limit_seconds: float
    ) -> SqlRun:
        self.runs += 1
        self.entered.set()
        await self.gate.wait()
        return await self._real.run(
            datasets=datasets, expected=expected, candidate=candidate, time_limit_seconds=time_limit_seconds
        )


async def test_two_concurrent_submissions_run_the_solution_once(flow: Flow, outbox: Outbox) -> None:
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    gated = GatedExecutor()
    flow.reinstall(executor=gated)

    first = asyncio.create_task(flow.submit(assessment_id))
    await gated.entered.wait()
    second = await flow.submit(assessment_id)  # while the first holds the step
    gated.gate.set()
    done = await first
    retry = await flow.submit(assessment_id)

    assert second.status_code == 409
    assert second.json()["error"]["reason"] == "step_running"
    assert done.status_code == 200, done.text
    assert retry.json() == done.json()  # the retry reads what the first stored
    assert gated.runs == 2  # the two parts of one submission, nothing more
    assert done.json()["assessment"]["submission"]["executions"] == 1


class GatedModel:
    """A grading model held at a gate, answering a valid grading once released."""

    def __init__(self) -> None:
        self.calls = 0
        self.entered = asyncio.Event()
        self.gate = asyncio.Event()

    async def complete(self, system: str, user: str) -> str:
        self.calls += 1
        self.entered.set()
        await self.gate.wait()
        return as_text(grading())


async def test_two_concurrent_report_requests_grade_once(flow: Flow, outbox: Outbox) -> None:
    gated = GatedModel()
    flow.reinstall(grading=lambda _assessment_id: [gated])
    await login(flow.client, outbox)
    assessment_id = await flow.start()
    await flow.submit(assessment_id)
    for turn in (1, 2, 3):
        await flow.respond(assessment_id, turn)

    first = asyncio.create_task(flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id}))
    await gated.entered.wait()
    second = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})
    gated.gate.set()
    done = await first
    retry = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})

    assert second.status_code == 409
    assert second.json()["error"]["reason"] == "step_running"
    assert done.status_code == 200, done.text
    assert retry.json() == done.json()
    assert gated.calls == 1


async def test_br008_a_stored_assessment_reaches_certificate_issue_only_through_the_eligibility_policy(
    app: FastAPI, db_engine: AsyncEngine, flow: Flow, outbox: Outbox
) -> None:
    sessions = create_session_factory(db_engine)
    app.state.certificate_issue = build_certificate_issue(db_engine)
    app.state.certificate_verification = build_certificate_verification(db_engine)
    app.state.candidate_names = CandidateNames(SqlCandidateNameStore(sessions))
    await login(flow.client, outbox)
    assert (await flow.client.put("/api/v1/account/name", json={"name": "Ana Souza"})).status_code == 200
    assessment_id = await flow.start()
    await flow.submit(assessment_id)
    for turn in (1, 2, 3):
        await flow.respond(assessment_id, turn)
    report = await flow.post(f"{ASSESSMENTS}/report", {"assessmentId": assessment_id})
    issue = "/api/v1/certificate/generate"

    # Reported, but nothing stores a pass yet (D-03): the eligibility policy refuses, nothing is issued.
    refused = await flow.post(issue, {"assessmentId": assessment_id})
    assert refused.status_code == 409
    assert error_code(refused) == "CERTIFICATE_NOT_ELIGIBLE"
    assert refused.json()["error"]["reason"] == "not_finished"

    # Stands in for the pass decision D-03 will store; the test decides nothing about a pass.
    async with sessions.begin() as session:
        await session.execute(
            update(AssessmentRow)
            .where(AssessmentRow.id == UUID(assessment_id))
            .values(status="passed", ended_at=AssessmentRow.reported_at)
        )
    issued = await flow.post(issue, {"assessmentId": assessment_id})
    again = await flow.post(issue, {"assessmentId": assessment_id})

    assert issued.status_code == 201, issued.text
    certificate = issued.json()["certificate"]
    assert certificate["candidateName"] == "Ana Souza"
    assert certificate["track"] == "data_engineer"
    scores = (certificate["technicalScore"], certificate["reasoningScore"], certificate["independenceScore"])
    assert scores == tuple(report.json().values())  # copied from the stored report
    assert again.status_code == 200
    assert again.json() == issued.json()
    verified = await flow.client.get(f"/api/v1/certificate/{issued.json()['certificateHash']}")
    assert verified.status_code == 200
    assert verified.json()["certificate"] == certificate  # valid: the stored record recomputes to the hash
    # BR-008: a finished assessment never changes again, so the certificate's facts stay true.
    abandoned = await flow.post(f"{ASSESSMENTS}/abandon", {"assessmentId": assessment_id})
    assert abandoned.status_code == 409
    assert abandoned.json()["error"]["reason"] == "finished"

    await login(flow.client, outbox, "someone-else@example.com")
    stranger = await flow.post(issue, {"assessmentId": assessment_id})
    assert stranger.status_code == 404
    assert error_code(stranger) == "NOT_FOUND"
