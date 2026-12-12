import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    SmallInteger,
    String,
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
