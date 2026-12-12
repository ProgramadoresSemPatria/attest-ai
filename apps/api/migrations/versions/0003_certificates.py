"""Create certificates

Revision ID: 0003_certificates
Revises: 0002_assessments

Issued certificates (ADR 0004), one per assessment, never updated (BR-008). The foreign key to
`assessments` makes every certificate name a stored assessment and keeps an assessment with a certificate
from being deleted; it adds nothing to the sealed record.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_certificates"
down_revision: str | None = "0002_assessments"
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
        sa.CheckConstraint("independence_score BETWEEN 0 AND 100", name="ck_certificates_independence_score"),
        sa.CheckConstraint("length(certificate_hash) = 64", name="ck_certificates_hash_length"),
        sa.CheckConstraint("length(salt) = 32", name="ck_certificates_salt_length"),
        sa.CheckConstraint("reasoning_score BETWEEN 0 AND 100", name="ck_certificates_reasoning_score"),
        sa.CheckConstraint("technical_score BETWEEN 0 AND 100", name="ck_certificates_technical_score"),
        sa.ForeignKeyConstraint(["assessment_id"], ["assessments.id"], name="fk_certificates_assessment_id"),
        sa.PrimaryKeyConstraint("certificate_hash"),
        sa.UniqueConstraint("assessment_id", name="uq_certificates_assessment_id"),
    )


def downgrade() -> None:
    op.drop_table("certificates")
