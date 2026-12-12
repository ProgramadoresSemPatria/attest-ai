"""assessments: an account's pass through a track, with its stored challenge (BR-002, BR-014, BR-017).

The partial unique index allows one assessment in progress per account, even under concurrent starts. Also
adds the foreign key that `0002` left for this table: it fails, and the deploy stops, if a stored
certificate names an assessment that does not exist. Nothing issues certificates yet, so none should.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IN_PROGRESS = "status NOT IN ('passed', 'not_passed', 'abandoned')"


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("track", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("challenge", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"({IN_PROGRESS}) = (ended_at IS NULL)", name="ck_assessments_ended_at"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_assessments_account_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessments_account_id", "assessments", ["account_id"])
    op.create_index(
        "uq_assessments_one_in_progress",
        "assessments",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text(IN_PROGRESS),
    )
    op.create_foreign_key(
        "fk_certificates_assessment_id", "certificates", "assessments", ["assessment_id"], ["id"]
    )


def downgrade() -> None:
    op.drop_constraint("fk_certificates_assessment_id", "certificates", type_="foreignkey")
    op.drop_table("assessments")
