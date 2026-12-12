"""certificates: issued certificates, as the model on main declares them (ADR 0004, BR-008, BR-009).

Written once and never updated: the hash is the key, and the unique assessment id keeps one certificate per
assessment under concurrent requests. Read by the public verification route already on main. No foreign key
to `assessments` yet: that table does not exist; the migration that creates it, or the one after it, adds
the key (AGENTS.md, "Migrations"). PostgreSQL stores `LargeBinary(32)` as `bytea`: the CHECK on `length(salt)`
is what keeps the salt at 32 bytes.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "certificates",
        sa.Column("certificate_hash", sa.String(length=64), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.String(length=64), nullable=False),
        sa.Column("candidate_name", sa.String(length=120), nullable=False),
        sa.Column("track", sa.String(length=32), nullable=False),
        sa.Column("technical_score", sa.SmallInteger(), nullable=False),
        sa.Column("reasoning_score", sa.SmallInteger(), nullable=False),
        sa.Column("independence_score", sa.SmallInteger(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("salt", sa.LargeBinary(length=32), nullable=False),
        sa.CheckConstraint("length(certificate_hash) = 64", name="ck_certificates_hash_length"),
        sa.CheckConstraint("length(salt) = 32", name="ck_certificates_salt_length"),
        sa.CheckConstraint("technical_score BETWEEN 0 AND 100", name="ck_certificates_technical_score"),
        sa.CheckConstraint("reasoning_score BETWEEN 0 AND 100", name="ck_certificates_reasoning_score"),
        sa.CheckConstraint("independence_score BETWEEN 0 AND 100", name="ck_certificates_independence_score"),
        sa.PrimaryKeyConstraint("certificate_hash"),
        sa.UniqueConstraint("assessment_id", name="uq_certificates_assessment_id"),
    )


def downgrade() -> None:
    op.drop_table("certificates")
