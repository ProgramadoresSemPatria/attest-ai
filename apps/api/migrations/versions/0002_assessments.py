"""Create assessments and interview turns

Revision ID: 0002_assessments
Revises: 0001_accounts

One assessment from its challenge to its feedback, owned by an account, with at most one in progress per
account (BR-014, the partial unique index), and its interview questions, at most 3 (BR-006).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_assessments"
down_revision: str | None = "0001_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("track", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("scenario", sa.Text(), nullable=False),
        sa.Column("challenge_parts", sa.Text(), nullable=False),
        sa.Column("submission_parts", sa.Text(), nullable=True),
        sa.Column("telemetry", sa.Text(), nullable=True),
        sa.Column("tests_passed", sa.SmallInteger(), nullable=True),
        sa.Column("tests_total", sa.SmallInteger(), nullable=True),
        sa.Column("executions", sa.Integer(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("interview_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("technical_score", sa.SmallInteger(), nullable=True),
        sa.Column("reasoning_score", sa.SmallInteger(), nullable=True),
        sa.Column("independence_score", sa.SmallInteger(), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("step_lease", sa.Uuid(), nullable=True),
        sa.Column("step_lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'in_progress') = (ended_at IS NULL)", name="ck_assessments_ended_when_finished"
        ),
        sa.CheckConstraint(
            "status IN ('in_progress', 'passed', 'not_passed', 'abandoned')", name="ck_assessments_status"
        ),
        sa.CheckConstraint(
            "(step_lease IS NULL) = (step_lease_expires_at IS NULL)", name="ck_assessments_step_lease"
        ),
        sa.CheckConstraint(
            "(submitted_at IS NULL) = (submission_parts IS NULL)", name="ck_assessments_submission_whole"
        ),
        sa.CheckConstraint(
            "feedback IS NULL OR technical_score IS NOT NULL", name="ck_assessments_feedback_after_report"
        ),
        sa.CheckConstraint("independence_score BETWEEN 0 AND 100", name="ck_assessments_independence_score"),
        sa.CheckConstraint(
            "interview_ended_at IS NULL OR submitted_at IS NOT NULL",
            name="ck_assessments_interview_after_submit",
        ),
        sa.CheckConstraint("reasoning_score BETWEEN 0 AND 100", name="ck_assessments_reasoning_score"),
        sa.CheckConstraint("technical_score BETWEEN 0 AND 100", name="ck_assessments_technical_score"),
        sa.CheckConstraint(
            "technical_score IS NULL OR interview_ended_at IS NOT NULL",
            name="ck_assessments_report_after_interview",
        ),
        sa.CheckConstraint("tests_passed BETWEEN 0 AND tests_total", name="ck_assessments_tests_passed"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_assessments_account_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessments_account_track", "assessments", ["account_id", "track"], unique=False)
    op.create_index(
        "uq_assessments_one_in_progress",
        "assessments",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("status = 'in_progress'"),
    )
    op.create_table(
        "interview_turns",
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("line_start", sa.Integer(), nullable=False),
        sa.Column("line_end", sa.Integer(), nullable=False),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("line_start >= 1 AND line_end >= line_start", name="ck_interview_turns_lines"),
        sa.CheckConstraint("position BETWEEN 1 AND 3", name="ck_interview_turns_position"),
        sa.ForeignKeyConstraint(
            ["assessment_id"], ["assessments.id"], name="fk_interview_turns_assessment_id"
        ),
        sa.PrimaryKeyConstraint("assessment_id", "position"),
    )


def downgrade() -> None:
    op.drop_table("interview_turns")
    op.drop_index("uq_assessments_one_in_progress", table_name="assessments")
    op.drop_index("ix_assessments_account_track", table_name="assessments")
    op.drop_table("assessments")
