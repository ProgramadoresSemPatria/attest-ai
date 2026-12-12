import uuid
from datetime import datetime

from sqlalchemy import (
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
    # The candidate's name, copied into a certificate at issue (ADR 0004); None until the candidate gives one.
    # Same column as `feat/heberty/data-engineer-assessment-api`. No migration yet: none exists (AGENTS.md).
    name: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(100))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    google_sub: Mapped[str | None] = mapped_column(String(255))
    github_id: Mapped[int | None] = mapped_column(BigInteger)


class CertificateRow(Base):
    """One issued certificate (ADR 0004), written once and never updated.

    The hash is the key. The assessment id is unique, so an assessment has one certificate even under
    concurrent requests (BR-008). Its foreign key to `assessments` (no cascade: an assessment with a
    certificate cannot be deleted) makes every certificate name a stored assessment; the account is reached
    through the assessment, so there is no account column. The foreign key adds nothing to the sealed record
    (ADR 0004): the hash, the record and its format are unchanged. The CHECKs use only `length` and
    `BETWEEN`, which SQLite and PostgreSQL both run.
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


class AssessmentRow(Base):
    """One assessment (BR-001, BR-002, BR-004, BR-007, BR-014, BR-015), from its challenge to its feedback.

    The challenge, answer key included (each part's expected solution, hidden datasets and prepared
    questions), lives here as JSON and is read only by the server: no response lists it (BR-002). Each later
    step fills its columns once, through a conditional UPDATE, and
    never replaces them. At most one assessment per account is in progress: the partial unique index enforces
    it in the database itself, so two concurrent starts create one (BR-014). The JSON columns hold text the
    server wrote, parsed back with strict schemas.
    """

    __tablename__ = "assessments"
    __table_args__ = (
        Index(
            "uq_assessments_one_in_progress",
            "account_id",
            unique=True,
            sqlite_where=text("status = 'in_progress'"),
            postgresql_where=text("status = 'in_progress'"),
        ),
        Index("ix_assessments_account_track", "account_id", "track"),
        CheckConstraint(
            "status IN ('in_progress', 'passed', 'not_passed', 'abandoned')", name="ck_assessments_status"
        ),
        CheckConstraint(
            "(status = 'in_progress') = (ended_at IS NULL)", name="ck_assessments_ended_when_finished"
        ),
        CheckConstraint(
            "interview_ended_at IS NULL OR submitted_at IS NOT NULL",
            name="ck_assessments_interview_after_submit",
        ),
        CheckConstraint(
            "technical_score IS NULL OR interview_ended_at IS NOT NULL",
            name="ck_assessments_report_after_interview",
        ),
        CheckConstraint(
            "feedback IS NULL OR technical_score IS NOT NULL", name="ck_assessments_feedback_after_report"
        ),
        CheckConstraint("technical_score BETWEEN 0 AND 100", name="ck_assessments_technical_score"),
        CheckConstraint("reasoning_score BETWEEN 0 AND 100", name="ck_assessments_reasoning_score"),
        CheckConstraint("independence_score BETWEEN 0 AND 100", name="ck_assessments_independence_score"),
        CheckConstraint("tests_passed BETWEEN 0 AND tests_total", name="ck_assessments_tests_passed"),
        CheckConstraint(
            "(submitted_at IS NULL) = (submission_parts IS NULL)", name="ck_assessments_submission_whole"
        ),
        CheckConstraint(
            "(step_lease IS NULL) = (step_lease_expires_at IS NULL)", name="ck_assessments_step_lease"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("accounts.id", name="fk_assessments_account_id")
    )
    # Plain text, not a database enum, as in `certificates`.
    track: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The challenge (BR-002), kept for audit.
    seed: Mapped[int] = mapped_column(BigInteger)
    scenario: Mapped[str] = mapped_column(Text)
    challenge_parts: Mapped[str] = mapped_column(Text)
    # The submission, one entry per part, and the server's own execution of it (BR-004); the test counts are
    # every part's together, kept as columns so the CHECK below holds them.
    submission_parts: Mapped[str | None] = mapped_column(Text)
    telemetry: Mapped[str | None] = mapped_column(Text)
    tests_passed: Mapped[int | None] = mapped_column(SmallInteger)
    tests_total: Mapped[int | None] = mapped_column(SmallInteger)
    executions: Mapped[int | None] = mapped_column(Integer)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interview_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The report (BR-007): three validated whole numbers, no weights and no pass (D-03).
    technical_score: Mapped[int | None] = mapped_column(SmallInteger)
    reasoning_score: Mapped[int | None] = mapped_column(SmallInteger)
    independence_score: Mapped[int | None] = mapped_column(SmallInteger)
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The private feedback (BR-015).
    feedback: Mapped[str | None] = mapped_column(Text)
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The step lease: one request at a time runs the solution or waits on the AI for this assessment, so two
    # concurrent requests never execute or grade twice. It expires on its own if its holder dies.
    step_lease: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    step_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InterviewTurnRow(Base):
    """One interview question, the code lines it cites, and the candidate's answer (BR-006).

    The key is the assessment and the position, so a question is stored at its position once, whoever asks
    first; the CHECK caps the interview at 3 questions in the database too.
    """

    __tablename__ = "interview_turns"
    __table_args__ = (
        CheckConstraint("position BETWEEN 1 AND 3", name="ck_interview_turns_position"),
        CheckConstraint("line_start >= 1 AND line_end >= line_start", name="ck_interview_turns_lines"),
    )

    assessment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assessments.id", name="fk_interview_turns_assessment_id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    line_start: Mapped[int] = mapped_column(Integer)
    line_end: Mapped[int] = mapped_column(Integer)
    snippet: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
