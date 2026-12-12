"""An assessment end to end through the routes: start, submit, interview, report, feedback, abandon.

Real SQLite store, real child-process executor, fakeredis counts; the AI is scripted. Covers BR-002 (no answer
key out), BR-004 (server-side tests), BR-005 (telemetry), BR-006 (2 to 3 questions, pending and resumable),
BR-007 (report once), BR-010 (executions), BR-014 (ownership, abandon, waiting period) and BR-015 (feedback).
"""

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.challenge import SqlRun
from src.application.ports.ai import AiUnavailable
from src.application.ports.challenge import ExecutorBusy
from src.application.use_cases.assessment_lifecycle import AssessmentLifecycle
from src.domain.policies.assessment_limits import EXECUTIONS_PER_ASSESSMENT
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from tests.assessment_fakes import (
    ANSWERS,
    CHALLENGE_OUTPUT,
    CORRECT_SOLUTION,
    EXPECTED_SOLUTION,
    FIRST_QUESTION,
    HIDDEN_CASE,
    NO_QUESTION,
    SECOND_QUESTION,
    THIRD_QUESTION,
    WRONG_SOLUTION,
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

    async def submit(self, assessment_id: str, code: str = CORRECT_SOLUTION, **extra: object) -> Response:
        return await self.post(SUBMIT, {"assessmentId": assessment_id, "code": code, **extra})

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
        hidden_rows = HIDDEN_CASE.split("VALUES")[1]
        for response in self.responses:
            assert EXPECTED_SOLUTION not in response.text
            assert hidden_rows not in response.text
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
    assert (submission["testsPassed"], submission["testsTotal"]) == (2, 2)
    assert submission["executions"] == 1
    assert submission["result"]["outcome"] == "rows"
    assert step["question"]["turn"] == 1
    assert step["question"]["citation"] == {"lineStart": 3, "lineEnd": 3, "snippet": "status = 'paid'"}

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

    response = await flow.submit(assessment_id, WRONG_SOLUTION, passed=True, testsPassed=2, score=100)

    assert response.status_code == 200, response.text
    submission = response.json()["assessment"]["submission"]
    assert (submission["testsPassed"], submission["testsTotal"]) == (0, 2)


async def test_br003_a_forbidden_query_is_a_failed_execution_with_no_server_detail(
    flow: Flow, outbox: Outbox
) -> None:
    flow.questions = scripted(as_text(question_on_line_one()))
    flow.reinstall()
    await login(flow.client, outbox)
    assessment_id = await flow.start()

    response = await flow.submit(assessment_id, "SELECT * FROM read_csv('/etc/passwd')")

    submission = response.json()["assessment"]["submission"]
    assert submission["testsPassed"] == 0
    assert submission["result"] == {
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
            "line_start": 1,
            "line_end": 1,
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

    other_code = await flow.submit(assessment_id, WRONG_SOLUTION)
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
    # The 2nd question first cites line 4, which no paste covers: refused and asked again (BR-005).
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
    broken = dict(CHALLENGE_OUTPUT, expected_solution="SELECT no_such_column FROM shop_orders")
    flow.reinstall(challenge=scripted(as_text(broken)))
    await login(flow.client, outbox)

    response = await flow.post(GENERATE, {"track": "data_engineer"})

    assert response.status_code == 503
    flow.reinstall()
    assert (await flow.post(GENERATE, {"track": "data_engineer"})).status_code == 201  # nothing was stored


async def account_id(flow: Flow) -> UUID:
    me = await flow.client.get("/api/v1/auth/session")
    return UUID(me.json()["id"])
