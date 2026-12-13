"""assessment progress: the candidate's name, the submission, the interview, the grade and the feedback.

Adds `accounts.name` (copied into a certificate at issue, ADR 0004; NULL until the candidate gives one), the
`assessments` columns each later step fills once (submission, end of the interview, the BR-007 grade, the
BR-015 feedback, the step lease) and `interview_turns` (BR-006). Every new column is nullable, so existing
rows stay valid: an assessment stored before this has no submission yet. `fk_certificates_assessment_id`
from `0003` is kept as it is, without cascade: an assessment with a certificate cannot be deleted.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = {
    "ck_assessments_passed_graded": (
        "status <> 'passed' OR (technical_score IS NOT NULL AND reasoning_score IS NOT NULL"
        " AND independence_score IS NOT NULL AND final_score IS NOT NULL AND graded_at IS NOT NULL"
        " AND interview_ended_at IS NOT NULL)"
    ),
    "ck_assessments_pending_ungraded": (
        "status <> 'pending' OR (graded_at IS NULL AND interview_ended_at IS NOT NULL)"
    ),
    "ck_assessments_grade_whole": "(graded_at IS NULL) = (final_score IS NULL)",
    "ck_assessments_submission_whole": "(submitted_at IS NULL) = (submission IS NULL)",
    "ck_assessments_interview_after_submit": "interview_ended_at IS NULL OR submitted_at IS NOT NULL",
    "ck_assessments_feedback_after_grade": "feedback IS NULL OR graded_at IS NOT NULL",
    "ck_assessments_technical_score": "technical_score BETWEEN 0 AND 100",
    "ck_assessments_reasoning_score": "reasoning_score BETWEEN 0 AND 100",
    "ck_assessments_independence_score": "independence_score BETWEEN 0 AND 100",
    "ck_assessments_final_score": "final_score BETWEEN 0 AND 100",
    "ck_assessments_step_lease": "(step_lease IS NULL) = (step_lease_expires_at IS NULL)",
}


def upgrade() -> None:
    op.add_column("accounts", sa.Column("name", sa.String(length=120), nullable=True))
    with op.batch_alter_table("assessments") as batch:
        batch.add_column(sa.Column("submission", sa.JSON(none_as_null=True), nullable=True))
        batch.add_column(sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("interview_ended_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("technical_score", sa.SmallInteger(), nullable=True))
        batch.add_column(sa.Column("reasoning_score", sa.SmallInteger(), nullable=True))
        batch.add_column(sa.Column("independence_score", sa.SmallInteger(), nullable=True))
        batch.add_column(sa.Column("final_score", sa.SmallInteger(), nullable=True))
        batch.add_column(sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("feedback", sa.JSON(none_as_null=True), nullable=True))
        batch.add_column(sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("step_lease", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("step_lease_expires_at", sa.DateTime(timezone=True), nullable=True))
        for name, condition in _CHECKS.items():
            batch.create_check_constraint(name, condition)
    op.create_table(
        "interview_turns",
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("part", sa.SmallInteger(), nullable=False),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("position BETWEEN 1 AND 3", name="ck_interview_turns_position"),
        sa.CheckConstraint("part BETWEEN 1 AND 3", name="ck_interview_turns_part"),
        sa.CheckConstraint("source IN ('ai', 'prepared')", name="ck_interview_turns_source"),
        sa.CheckConstraint(
            "(source = 'ai') = (line_start IS NOT NULL AND line_end IS NOT NULL AND snippet IS NOT NULL)",
            name="ck_interview_turns_citation",
        ),
        sa.CheckConstraint(
            "line_start IS NULL OR (line_start >= 1 AND line_end >= line_start)",
            name="ck_interview_turns_lines",
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id"], ["assessments.id"], name="fk_interview_turns_assessment_id"
        ),
        sa.PrimaryKeyConstraint("assessment_id", "position"),
    )


def downgrade() -> None:
    op.drop_table("interview_turns")
    with op.batch_alter_table("assessments") as batch:
        for name in reversed(list(_CHECKS)):
            batch.drop_constraint(name, type_="check")
        for column in (
            "step_lease_expires_at",
            "step_lease",
            "feedback_at",
            "feedback",
            "graded_at",
            "final_score",
            "independence_score",
            "reasoning_score",
            "technical_score",
            "interview_ended_at",
            "submitted_at",
            "submission",
        ):
            batch.drop_column(column)
    op.drop_column("accounts", "name")
