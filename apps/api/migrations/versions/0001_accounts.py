"""Create accounts

Revision ID: 0001_accounts
Revises:

The accounts of every sign-in method (BR-011, BR-016): e-mail and password, Google or GitHub, and the
candidate's name copied into a certificate at issue (ADR 0004). First of the sequence: accounts, then
assessments and their interview turns, then certificates, each table after the one its foreign key names.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_accounts"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=True),
        sa.Column("password_hash", sa.String(length=100), nullable=True),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("google_sub", sa.String(length=255), nullable=True),
        sa.Column("github_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "password_hash IS NOT NULL OR google_sub IS NOT NULL OR github_id IS NOT NULL",
            name="ck_accounts_sign_in_method",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_accounts_email"),
        sa.UniqueConstraint("github_id", name="uq_accounts_github_id"),
        sa.UniqueConstraint("google_sub", name="uq_accounts_google_sub"),
    )


def downgrade() -> None:
    op.drop_table("accounts")
