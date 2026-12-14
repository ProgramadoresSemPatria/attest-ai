"""An assessment from submission to its grade, feedback and certificate through the API (BR-004 to BR-008,
BR-010, BR-015, BR-017 to BR-019).

The challenge runs for real in DuckDB; the AI is scripted (`tests.assessment_support`). The concurrent writes
on real connections are in `test_migrations.py`, on PostgreSQL.
"""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.execution import ExecutionBusy
from src.application.services import ai_output
from src.domain.policies.assessment_limits import EXECUTIONS_PER_ASSESSMENT
from src.domain.value_objects.track import Track
from tests.assessment_support import (
    ASSESSMENTS,
    EXECUTE,
    GENERATE,
    QUESTION,
    RESPOND,
    SUBMIT,
    Down,
    Recording,
    feedback_reply,
    grading_reply,
    install_assessments,
    question_reply,
    scripted,
)
from tests.conftest import Outbox
from tests.evaluation_fakes import ScriptedTextModel
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_challenge_generation import PART

pytestmark = pytest.mark.anyio

RIGHT = "SELECT count(*) FROM orders"  # the expected solution: passes the visible and the hidden test
WRONG = "SELECT 7"  # runs, and passes nothing
PART_2 = replace(PART, prepared_questions=("Part 2: why this query?", "Part 2: what if it grows?"))
NAME = "Ana Souza"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 12, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class TwoParts:
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        return GeneratedChallenge(track=track, seed=1, scenario="Orders per day", parts=(PART, PART_2))


class SlowGrader:
    """Holds its grade until the test lets it go, so another request arrives while the step runs."""

    def __init__(self) -> None:
        self.asked = asyncio.Event()
        self.release = asyncio.Event()

    async def complete(self, system: str, user: str) -> str:
        self.asked.set()
        await self.release.wait()
        return grading_reply(80, 80, "count(*)")


class BusyExecutor:
    async def run(self, tables: object, query: str) -> object:
        raise ExecutionBusy


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))


@pytest.fixture(autouse=True)
async def _logged_in(app: FastAPI, client: AsyncClient, outbox: Outbox) -> None:
    app.state.challenge_generator = TwoParts()
    await create_verified_account(client, outbox, "candidate@example.com")
    assert (await client.post(f"{AUTH}/login", json=creds("candidate@example.com"))).status_code == 200


def ai(
    app: FastAPI,
    engine: AsyncEngine,
    clock: Clock,
    *,
    questions: Recording | None = None,
    grading: Recording | None = None,
    feedback: Recording | None = None,
) -> None:
    install_assessments(
        app,
        engine,
        clock,
        questions=questions or Recording(Down()),
        grading=grading or Recording(Down()),
        feedback=feedback or Recording(Down()),
    )


async def start(client: AsyncClient) -> str:
    response = await client.post(GENERATE, json={"track": "data_engineer"})
    assert response.status_code == 201, response.text
    started: str = response.json()["id"]
    return started


async def submit(client: AsyncClient, assessment: str, *parts: str, **extra: object) -> Response:
    return await client.post(SUBMIT, json={"assessment_id": assessment, "parts": list(parts), **extra})


async def answer(
    client: AsyncClient, assessment: str, turn: int, text: str = "Because each row is one order."
) -> Response:
    return await client.post(RESPOND, json={"assessment_id": assessment, "turn": turn, "answer": text})


async def report(client: AsyncClient, assessment: str) -> Response:
    """Ask for the grade, as the results page does."""
    return await client.post(f"{ASSESSMENTS}/{assessment}/report")


async def read(client: AsyncClient, assessment: str) -> dict[str, object]:
    response = await client.get(f"{ASSESSMENTS}/{assessment}")
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def three_questions() -> Recording:
    return scripted(
        question_reply("Why count(*) and not count(id) here?", 2, "count(*)"),
        question_reply("Why read from orders in part 2?", 4, "orders"),
        question_reply("What would change for a day with no orders?", 2, "FROM orders"),
    )


# --- Passed and not passed ---------------------------------------------------------------------------------


async def test_br007_both_parts_solved_a_good_defense_passes_and_the_certificate_issues(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(
        app,
        db_engine,
        clock,
        questions=three_questions(),
        grading=scripted(grading_reply(80, 80, "count(*)")),
        feedback=scripted(feedback_reply("count(*)")),
    )
    assessment = await start(client)

    submitted = await submit(client, assessment, RIGHT, RIGHT)
    assert submitted.status_code == 200, submitted.text
    step = submitted.json()
    assert step["assessment"]["status"] == "interviewing"
    assert step["assessment"]["questions_total"] == 3
    assert step["question"] == {
        "turn": 1,
        "part": 1,
        "question": "Why count(*) and not count(id) here?",
        "source": "ai",
        "citation": {"line_start": 1, "line_end": 1, "snippet": "count(*)"},
        "answer": None,
    }
    assert [part["hidden_passed"] for part in step["assessment"]["submission"]["parts"]] == [1, 1]

    second = (await answer(client, assessment, 1)).json()
    assert second["question"]["turn"] == 2
    assert second["question"]["part"] == 2
    await answer(client, assessment, 2)
    last = await answer(client, assessment, 3)

    assert last.status_code == 200, last.text
    ended = last.json()
    assert ended["question"] is None
    assert ended["interview_finished"] is True
    assert ended["assessment"]["status"] == "pending"
    graded = await report(client, assessment)
    assert graded.status_code == 200, graded.text
    stored = await read(client, assessment)
    assert stored["status"] == "passed"
    assert stored["not_passed_reasons"] == []
    assert stored["ended_at"] == "2026-12-12T12:00:00Z"
    # Technical 100 from the tests, 80 and 80 from the AI: 30 + 36 + 20.
    assert stored["report"] == {
        "technical_score": 100,
        "reasoning_score": 80,
        "independence_score": 80,
        "final_score": 86,
        "passed": True,
    }

    # Passed without a name: no certificate yet, and the assessment stays passed.
    issue = {"assessmentId": assessment}
    refused = await client.post("/api/v1/certificate/generate", json=issue)
    assert error_code(refused) == "CANDIDATE_NAME_REQUIRED"
    assert (await read(client, assessment))["status"] == "passed"
    assert (await client.put("/api/v1/account/name", json={"name": NAME})).status_code == 200
    issued = await client.post("/api/v1/certificate/generate", json=issue)
    assert issued.status_code == 201, issued.text
    assert set(issued.json()["certificate"]) == {"candidateName", "track", "issuedAt"}
    assert issued.json()["certificate"]["candidateName"] == NAME

    # Feedback after the end, on a finished assessment (BR-015).
    written = await client.post(f"{ASSESSMENTS}/{assessment}/feedback")
    assert written.status_code == 200, written.text
    assert written.json()["recommendations"] == ["Aggregate functions over empty groups"]


async def test_br007_reasoning_below_60_does_not_pass_and_no_certificate_issues(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(
        app,
        db_engine,
        clock,
        questions=three_questions(),
        grading=scripted(grading_reply(59, 100, "count(*)")),
    )
    assessment = await start(client)
    await submit(client, assessment, RIGHT, RIGHT)
    for turn in (1, 2, 3):
        await answer(client, assessment, turn)
    assert (await report(client, assessment)).status_code == 200

    stored = await read(client, assessment)

    assert stored["status"] == "not_passed"
    assert stored["report"] == {
        "technical_score": 100,
        "reasoning_score": 59,
        "independence_score": 100,
        "final_score": 81,
        "passed": False,
    }
    assert stored["not_passed_reasons"] == ["low_reasoning"]
    await client.put("/api/v1/account/name", json={"name": NAME})
    refused = await client.post("/api/v1/certificate/generate", json={"assessmentId": assessment})
    assert error_code(refused) == "CERTIFICATE_NOT_ELIGIBLE"
    assert refused.json()["error"]["reason"] == "not_passed"


# --- Blank parts -------------------------------------------------------------------------------------------


async def test_br006_a_blank_part_is_unanswered_and_one_answered_part_gets_two_questions(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(
        app,
        db_engine,
        clock,
        questions=scripted(
            question_reply("Why count(*) and not count(id) here?", 2, "count(*)"),
            question_reply("What would change for a day with no orders?", 2, "FROM orders"),
        ),
        grading=scripted(grading_reply(80, 80, "count(*)")),
    )
    assessment = await start(client)

    step = (await submit(client, assessment, RIGHT, "   ")).json()

    assert step["assessment"]["questions_total"] == 2
    assert [
        (part["answered"], part["hidden_passed"], part["hidden_total"])
        for part in step["assessment"]["submission"]["parts"]
    ] == [(True, 1, 1), (False, 0, 1)]
    await answer(client, assessment, 1)
    ended = (await answer(client, assessment, 2)).json()
    assert ended["question"] is None
    assert [turn["part"] for turn in ended["assessment"]["turns"]] == [1, 1]
    # BR-007: one Data Engineer part solved, 80 and 80: technical 50, final 71, passed.
    graded = (await report(client, assessment)).json()
    assert graded["technical_score"] == 50
    assert graded["final_score"] == 71
    assert (await read(client, assessment))["status"] == "passed"
    assert error_code(await answer(client, assessment, 3)) == "INTERVIEW_OVER"


async def test_br006_the_starter_code_counts_as_unanswered(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock, questions=three_questions())
    assessment = await start(client)

    step = (await submit(client, assessment, RIGHT, f"  {PART.starter_code}\n")).json()

    assert [part["answered"] for part in step["assessment"]["submission"]["parts"]] == [True, False]
    assert step["assessment"]["questions_total"] == 2


async def test_br006_no_part_answered_ends_not_passed_with_no_interview(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    questions = three_questions()
    ai(app, db_engine, clock, questions=questions)
    assessment = await start(client)
    clock.now += timedelta(minutes=10)

    submitted = await submit(client, assessment, "", PART.starter_code)

    assert submitted.status_code == 200, submitted.text
    step = submitted.json()
    assert step["question"] is None
    assert step["interview_finished"] is True
    assert step["assessment"]["status"] == "not_passed"
    assert step["assessment"]["not_passed_reasons"] == ["nothing_answered"]
    assert step["assessment"]["ended_at"] == "2026-12-12T12:10:00Z"
    assert step["assessment"]["turns"] == []
    assert step["assessment"]["report"] is None
    assert questions.assessment_ids == []  # no AI was asked anything
    report = await client.post(f"{ASSESSMENTS}/{assessment}/report")
    assert report.json()["error"]["reason"] == "report_missing"
    assert error_code(await answer(client, assessment, 1)) == "INTERVIEW_OVER"


# --- Deadline (BR-017) -------------------------------------------------------------------------------------


async def test_br017_a_submission_30_seconds_after_the_deadline_is_accepted(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock, questions=three_questions())
    assessment = await start(client)
    clock.now += timedelta(minutes=60, seconds=30)

    submitted = await submit(client, assessment, RIGHT, RIGHT)

    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["assessment"]["status"] == "interviewing"


async def test_br017_a_late_submission_is_refused_and_the_assessment_ended_at_its_deadline(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock)
    assessment = await start(client)
    clock.now += timedelta(minutes=60, seconds=31)

    late = await submit(client, assessment, RIGHT, RIGHT)

    assert error_code(late) == "ASSESSMENT_FINISHED"
    stored = await read(client, assessment)
    assert stored["status"] == "not_passed"
    assert stored["ended_at"] == "2026-12-12T13:00:00Z"
    assert stored["submission"] is None


# --- Both AIs down (BR-006, BR-018) ------------------------------------------------------------------------


async def test_br006_br018_with_both_ais_down_prepared_questions_then_pending_then_graded_on_request(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    gemini, groq = Down(), Down()
    grading = Recording(gemini, groq)
    ai(app, db_engine, clock, questions=Recording(Down(), Down()), grading=grading)
    assessment = await start(client)

    first = (await submit(client, assessment, RIGHT, WRONG)).json()
    second = (await answer(client, assessment, 1)).json()
    third = (await answer(client, assessment, 2)).json()

    # One prepared question for each answered part before a second one for any; none cites code.
    asked = [step["question"] for step in (first, second, third)]
    assert [(q["part"], q["question"], q["source"], q["citation"]) for q in asked] == [
        (1, "Why count(*)?", "prepared", None),
        (2, "Part 2: why this query?", "prepared", None),
        (1, "What if a day has no orders?", "prepared", None),
    ]
    pending = (await answer(client, assessment, 3)).json()
    assert pending["assessment"]["status"] == "pending"
    assert pending["assessment"]["report"] is None
    assert pending["interview_finished"] is True

    # Neither the last answer nor a read asks an AI for the grade: only the report request does.
    assert (await read(client, assessment))["status"] == "pending"
    assert grading.assessment_ids == []

    # Still down: the report answers 503 and the assessment shows no score.
    assert (await report(client, assessment)).status_code == 503
    assert (await read(client, assessment))["report"] is None
    await client.put("/api/v1/account/name", json={"name": NAME})
    refused = await client.post("/api/v1/certificate/generate", json={"assessmentId": assessment})
    assert refused.json()["error"]["reason"] == "not_finished"

    # An AI answers again: asking for the report grades it, with nothing to answer again.
    grading.models = [*scripted(grading_reply(80, 80, "count(*)")).models]
    assert (await report(client, assessment)).status_code == 200
    graded = await read(client, assessment)
    assert graded["status"] == "passed"
    assert graded["report"] == {
        "technical_score": 50,
        "reasoning_score": 80,
        "independence_score": 80,
        "final_score": 71,
        "passed": True,
    }


async def test_br018_the_assessment_reads_as_pending_while_its_grade_runs(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    """The results page reads the assessment again (window focus) while its own report request waits."""
    grading = Recording(Down())
    ai(app, db_engine, clock, grading=grading)
    assessment = await start(client)
    await submit(client, assessment, RIGHT, "")
    await answer(client, assessment, 1)
    assert (await answer(client, assessment, 2)).json()["interview_finished"] is True
    grader = SlowGrader()
    grading.models = [grader]

    running = asyncio.create_task(report(client, assessment))
    try:
        await asyncio.wait_for(grader.asked.wait(), timeout=5)
        during = await client.get(f"{ASSESSMENTS}/{assessment}")
    finally:
        grader.release.set()
        graded = await running

    assert during.status_code == 200, during.text
    assert during.json()["status"] == "pending"
    assert graded.status_code == 200, graded.text
    assert (await read(client, assessment))["status"] == "passed"


async def test_br018_a_pending_assessment_blocks_a_new_start_and_can_be_abandoned(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock)
    assessment = await start(client)
    await submit(client, assessment, RIGHT, "")
    await answer(client, assessment, 1)
    await answer(client, assessment, 2)
    assert (await read(client, assessment))["status"] == "pending"

    blocked = await client.post(GENERATE, json={"track": "data_engineer"})
    assert error_code(blocked) == "ASSESSMENT_IN_PROGRESS"
    abandoned = await client.post(f"{ASSESSMENTS}/{assessment}/abandon")
    assert abandoned.json()["status"] == "abandoned"


# --- Execution (BR-004, BR-010, BR-019) --------------------------------------------------------------------


async def test_br004_a_test_that_could_not_run_answers_503_and_stores_nothing(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock, questions=three_questions())
    assessment = await start(client)
    executor = app.state.sql_executor
    app.state.sql_executor = BusyExecutor()

    busy = await submit(client, assessment, RIGHT, RIGHT)

    assert busy.status_code == 503
    assert (await read(client, assessment))["submission"] is None
    app.state.sql_executor = executor
    assert (await submit(client, assessment, RIGHT, RIGHT)).status_code == 200


async def test_br019_executions_count_as_evidence_and_their_limit_never_blocks_the_submission(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock, questions=three_questions())
    assessment = await start(client)
    run = {"assessment_id": assessment, "part": 1, "code": RIGHT}
    for _ in range(EXECUTIONS_PER_ASSESSMENT):
        assert (await client.post(EXECUTE, json=run)).status_code == 200
    assert (await client.post(EXECUTE, json=run)).status_code == 429

    submitted = await submit(client, assessment, RIGHT, RIGHT)

    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["assessment"]["submission"]["executions"] == EXECUTIONS_PER_ASSESSMENT + 1


async def test_br004_a_claimed_result_is_ignored_and_the_same_codes_again_answer_what_is_stored(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock, questions=three_questions())
    assessment = await start(client)

    first = await submit(client, assessment, WRONG, WRONG, hidden_passed=99, report={"final_score": 100})
    again = await submit(client, assessment, WRONG, WRONG)
    other = await submit(client, assessment, RIGHT, RIGHT)

    assert [part["hidden_passed"] for part in first.json()["assessment"]["submission"]["parts"]] == [0, 0]
    assert again.json() == first.json()
    assert other.json()["error"]["reason"] == "already_submitted"


# --- Ownership and the answer key --------------------------------------------------------------------------


async def test_br002_no_response_carries_the_answer_key(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(
        app,
        db_engine,
        clock,
        questions=three_questions(),
        grading=scripted(grading_reply(80, 80, "count(*)")),
    )
    assessment = await start(client)
    bodies = [(await submit(client, assessment, WRONG, WRONG)).text]
    bodies.extend([(await answer(client, assessment, turn)).text for turn in (1, 2, 3)])
    bodies.append((await client.get(f"{ASSESSMENTS}/{assessment}")).text)

    for body in bodies:
        assert PART.expected_solution not in body
        assert "What if a day has no orders?" not in body  # a prepared question never asked
        assert "no orders" not in body  # the hidden dataset's edge case


async def test_br018_the_points_of_a_good_answer_reach_grading_and_nothing_else(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    class Filled:
        """Both parts have the same questions, so only the part tells whose points are whose."""

        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            parts = tuple(
                replace(PART, answer_points=((f"point {n}A",), (f"point {n}B", f"point {n}C")))
                for n in (1, 2)
            )
            return GeneratedChallenge(track=track, seed=1, scenario="Orders per day", parts=parts)

    app.state.challenge_generator = Filled()
    asking = ScriptedTextModel(question_reply("Why count(*) and not count(id) here?", 2, "count(*)"))
    grader = ScriptedTextModel(grading_reply(80, 80, "count(*)"))
    writer = ScriptedTextModel(feedback_reply("count(*)"))
    questions = Recording(asking)
    ai(
        app,
        db_engine,
        clock,
        questions=questions,
        grading=Recording(grader),
        feedback=Recording(writer),
    )

    assessment = await start(client)
    bodies = [await submit(client, assessment, RIGHT, RIGHT)]
    questions.models = [Down()]  # the first question was the AI's; the other two are prepared
    bodies.extend([await answer(client, assessment, turn) for turn in (1, 2, 3)])
    bodies.append(await report(client, assessment))
    bodies.append(await client.post(f"{ASSESSMENTS}/{assessment}/feedback"))
    bodies.append(await client.get(f"{ASSESSMENTS}/{assessment}"))
    bodies.append(await client.get(ASSESSMENTS))

    assert [(turn["part"], turn["source"]) for turn in bodies[-2].json()["turns"]] == [
        (1, "ai"),
        (2, "prepared"),
        (1, "prepared"),
    ]
    [(_, graded)] = grader.calls
    assert json.loads(graded)["server_facts"]["good_answer_points"] == [
        {"question": "Why count(*)?", "points": ["point 2A"]},
        {"question": "Why count(*)?", "points": ["point 1A"]},
    ]
    [(_, asked)], [(_, written)] = asking.calls, writer.calls
    for text in (asked, written, *(body.text for body in bodies)):
        assert "point 1" not in text
        assert "point 2" not in text
    assert all(body.status_code == 200 for body in bodies)


async def test_br014_another_account_gets_404_on_every_step(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock, outbox: Outbox
) -> None:
    ai(app, db_engine, clock, questions=three_questions())
    assessment = await start(client)
    await submit(client, assessment, RIGHT, RIGHT)
    await create_verified_account(client, outbox, "other@example.com")
    assert (await client.post(f"{AUTH}/login", json=creds("other@example.com"))).status_code == 200

    for response in (
        await submit(client, assessment, RIGHT, RIGHT),
        await answer(client, assessment, 1),
        await client.post(QUESTION, json={"assessment_id": assessment}),
        await client.post(f"{ASSESSMENTS}/{assessment}/report"),
        await client.post(f"{ASSESSMENTS}/{assessment}/feedback"),
        await client.get(f"{ASSESSMENTS}/{assessment}"),
    ):
        assert error_code(response) == "NOT_FOUND"


# --- The account's assessments -----------------------------------------------------------------------------


async def test_the_overview_lists_the_current_assessment_the_history_and_each_track(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, clock: Clock
) -> None:
    ai(app, db_engine, clock)
    first = await start(client)
    await client.post(f"{ASSESSMENTS}/{first}/abandon")
    clock.now += timedelta(days=31)
    second = await start(client)

    overview = (await client.get(ASSESSMENTS)).json()

    assert overview["current"]["id"] == second
    assert overview["wait_days"] == {"same_track": 7, "other_tracks": 7}
    assert overview["current"]["deadline"] == "2027-01-12T13:00:00Z"
    assert [(item["id"], item["status"], item["has_report"]) for item in overview["history"]] == [
        (first, "abandoned", False)
    ]
    assert {item["track"]: item["availability"] for item in overview["tracks"]} == {
        "data_engineer": "in_progress",
        "ai_engineer": "unavailable",
        "full_stack_engineer": "unavailable",
    }
    assert (
        next(item for item in overview["tracks"] if item["track"] == "data_engineer")["assessment_id"]
        == second
    )
    await client.post(f"{ASSESSMENTS}/{second}/abandon")
    waiting = (await client.get(ASSESSMENTS)).json()["tracks"]
    data = next(item for item in waiting if item["track"] == "data_engineer")
    assert data["availability"] == "waiting"
    assert data["opens_at"] == "2027-01-19T12:00:00Z"
    assert UUID(second)
