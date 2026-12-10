import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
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


class CertificateRow(Base):
    """One issued certificate (ADR 0004), written once and never updated.

    The hash is the key. The assessment id is unique, so an assessment has one certificate even under
    concurrent requests (BR-008). Its foreign key to `assessments` waits for that table; the account is
    reached through the assessment, so there is no account column. The CHECKs use only `length` and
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
    assessment_id: Mapped[uuid.UUID] = mapped_column(Uuid)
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


class ChallengeRow(Base):
    __tablename__ = "challenges"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    track: Mapped[str] = mapped_column(String(32))
    seed: Mapped[int] = mapped_column(Integer)
    scenario: Mapped[str] = mapped_column(Text)
    dataset_payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AttemptRow(Base):
    __tablename__ = "attempts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    challenge_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    solution_code: Mapped[str] = mapped_column(Text)
    paste_count: Mapped[int] = mapped_column(Integer, default=0)
    tab_switches: Mapped[int] = mapped_column(Integer, default=0)
    time_spent_seconds: Mapped[int] = mapped_column(Integer, default=0)
    technical_score: Mapped[int] = mapped_column(SmallInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InterviewRow(Base):
    __tablename__ = "interviews"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    attempt_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    round_number: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(Text)
    candidate_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
