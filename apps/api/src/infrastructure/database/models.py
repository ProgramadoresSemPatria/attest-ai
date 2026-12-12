import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class AccountRow(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("email", name="uq_accounts_email"),
        UniqueConstraint("google_sub", name="uq_accounts_google_sub"),
        UniqueConstraint("github_id", name="uq_accounts_github_id"),
        CheckConstraint(
            "password_hash IS NOT NULL OR google_sub IS NOT NULL OR github_id IS NOT NULL",
            name="ck_accounts_sign_in_method",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str | None] = mapped_column(String(100))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    google_sub: Mapped[str | None] = mapped_column(String(255))
    github_id: Mapped[int | None] = mapped_column(BigInteger)
    # The candidate's name as they gave it, copied into a certificate at issue (ADR 0004); NULL until given.
    # PostgreSQL counts varchar length in characters: the 120 code points of ADR 0004.
    name: Mapped[str | None] = mapped_column(String(120))


# An unknown status counts as in progress, so it blocks a new start instead of allowing a second one.
_IN_PROGRESS = "status NOT IN ('passed', 'not_passed', 'abandoned')"


class AssessmentRow(Base):
    """One pass of an account through a track, with its whole challenge (BR-002, BR-014, BR-017).

    The partial unique index allows one assessment in progress per account, even under concurrent starts.
    The CHECK keeps the end date in step with the status: the waiting period counts from it. Deleting an
    account that has assessments is refused until what its deletion keeps is decided.
    """

    __tablename__ = "assessments"
    __table_args__ = (
        Index(
            "uq_assessments_one_in_progress",
            "account_id",
            unique=True,
            postgresql_where=text(_IN_PROGRESS),
            sqlite_where=text(_IN_PROGRESS),
        ),
        Index("ix_assessments_account_id", "account_id"),
        CheckConstraint(f"({_IN_PROGRESS}) = (ended_at IS NULL)", name="ck_assessments_ended_at"),
        # A pass exists only with its stored grade and a finished interview: what a certificate copies.
        CheckConstraint(
            "status <> 'passed' OR (technical_score IS NOT NULL AND reasoning_score IS NOT NULL"
            " AND independence_score IS NOT NULL AND final_score IS NOT NULL AND graded_at IS NOT NULL"
            " AND interview_ended_at IS NOT NULL)",
            name="ck_assessments_passed_graded",
        ),
        # Pending waits for the grade (BR-018): never a score while it waits.
        CheckConstraint(
            "status <> 'pending' OR (graded_at IS NULL AND interview_ended_at IS NOT NULL)",
            name="ck_assessments_pending_ungraded",
        ),
        CheckConstraint("(graded_at IS NULL) = (final_score IS NULL)", name="ck_assessments_grade_whole"),
        CheckConstraint(
            "(submitted_at IS NULL) = (submission IS NULL)", name="ck_assessments_submission_whole"
        ),
        CheckConstraint(
            "interview_ended_at IS NULL OR submitted_at IS NOT NULL",
            name="ck_assessments_interview_after_submit",
        ),
        CheckConstraint(
            "feedback IS NULL OR graded_at IS NOT NULL", name="ck_assessments_feedback_after_grade"
        ),
        CheckConstraint("technical_score BETWEEN 0 AND 100", name="ck_assessments_technical_score"),
        CheckConstraint("reasoning_score BETWEEN 0 AND 100", name="ck_assessments_reasoning_score"),
        CheckConstraint("independence_score BETWEEN 0 AND 100", name="ck_assessments_independence_score"),
        CheckConstraint("final_score BETWEEN 0 AND 100", name="ck_assessments_final_score"),
        CheckConstraint(
            "(step_lease IS NULL) = (step_lease_expires_at IS NULL)", name="ck_assessments_step_lease"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("accounts.id", name="fk_assessments_account_id")
    )
    # Plain text, not database enums, as in `certificates`.
    track: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    # The answer key is in here: it never leaves the server (BR-002). Read and written whole, never queried
    # inside, so JSON and not JSONB, which refuses some text the AI may write (a NUL character).
    challenge: Mapped[dict[str, object] | None] = mapped_column(JSON(none_as_null=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The submission (BR-004): each part's code and the server's own test counts, as JSON this server wrote,
    # and the telemetry the browser sent (BR-005). Written once, with the status, never replaced.
    submission: Mapped[dict[str, object] | None] = mapped_column(JSON(none_as_null=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interview_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The BR-007 grade, rounded down as shown, stored once with the end of the assessment.
    technical_score: Mapped[int | None] = mapped_column(SmallInteger)
    reasoning_score: Mapped[int | None] = mapped_column(SmallInteger)
    independence_score: Mapped[int | None] = mapped_column(SmallInteger)
    final_score: Mapped[int | None] = mapped_column(SmallInteger)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The private feedback (BR-015), as JSON this server wrote.
    feedback: Mapped[dict[str, object] | None] = mapped_column(JSON(none_as_null=True))
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The step lease: one request at a time runs the tests or waits on the AI for this assessment, so two
    # concurrent requests never run or grade twice. It expires on its own if its holder dies.
    step_lease: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    step_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InterviewTurnRow(Base):
    """One interview question about one answered part, and the candidate's answer (BR-006).

    The key is the assessment and the position, so a question is stored at its position once, whoever asks
    first; the CHECK caps the interview at 3 questions in the database too. An AI question cites lines of the
    submitted code; a prepared one cites none, so the three citation columns are all set or all NULL.
    """

    __tablename__ = "interview_turns"
    __table_args__ = (
        CheckConstraint("position BETWEEN 1 AND 3", name="ck_interview_turns_position"),
        CheckConstraint("part BETWEEN 1 AND 3", name="ck_interview_turns_part"),
        CheckConstraint("source IN ('ai', 'prepared')", name="ck_interview_turns_source"),
        CheckConstraint(
            "(source = 'ai') = (line_start IS NOT NULL AND line_end IS NOT NULL AND snippet IS NOT NULL)",
            name="ck_interview_turns_citation",
        ),
        CheckConstraint(
            "line_start IS NULL OR (line_start >= 1 AND line_end >= line_start)",
            name="ck_interview_turns_lines",
        ),
    )

    assessment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assessments.id", name="fk_interview_turns_assessment_id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16))
    part: Mapped[int] = mapped_column(SmallInteger)
    line_start: Mapped[int | None] = mapped_column(Integer)
    line_end: Mapped[int | None] = mapped_column(Integer)
    snippet: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CertificateRow(Base):
    """One issued certificate (ADR 0004), written once and never updated.

    The hash is the key. The assessment id is unique, so an assessment has one certificate even under
    concurrent requests (BR-008). The account is reached through the assessment, so there is no account
    column. The CHECKs use only `length` and `BETWEEN`, which SQLite and PostgreSQL both run.
    """

    __tablename__ = "certificates"
    __table_args__ = (
        UniqueConstraint("assessment_id", name="uq_certificates_assessment_id"),
        CheckConstraint("length(certificate_hash) = 64", name="ck_certificates_hash_length"),
        CheckConstraint("length(salt) = 32", name="ck_certificates_salt_length"),
        CheckConstraint("technical_score BETWEEN 0 AND 100", name="ck_certificates_technical_score"),
        CheckConstraint("reasoning_score BETWEEN 0 AND 100", name="ck_certificates_reasoning_score"),
        CheckConstraint("independence_score BETWEEN 0 AND 100", name="ck_certificates_independence_score"),
    )

    certificate_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assessments.id", name="fk_certificates_assessment_id")
    )
    format: Mapped[str] = mapped_column(String(64))
    # PostgreSQL counts varchar length in characters: the 120 code points of ADR 0004.
    candidate_name: Mapped[str] = mapped_column(String(120))
    # Plain text, not a database enum: a track added by an ADR amendment needs no ALTER TYPE.
    track: Mapped[str] = mapped_column(String(32))
    technical_score: Mapped[int] = mapped_column(SmallInteger)
    reasoning_score: Mapped[int] = mapped_column(SmallInteger)
    independence_score: Mapped[int] = mapped_column(SmallInteger)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    salt: Mapped[bytes] = mapped_column(LargeBinary(32))
