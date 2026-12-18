"""account: refusal markers record why they were written (refusal, hold, held_deletion), so hold markers can be cleared
when the minimum age goes back to 13; age holds record whether the member's sign-in e-mail was verified.
Expand-only: two columns with server defaults.

Revision ID: e6a2c9d4f8b1
Revises: d4b7e1a9c3f2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6a2c9d4f8b1"
down_revision = "d4b7e1a9c3f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("account_age_refusals") as batch:
        batch.add_column(sa.Column("origin", sa.String(16), nullable=False, server_default="refusal"))
    with op.batch_alter_table("account_age_holds") as batch:
        batch.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("account_age_holds") as batch:
        batch.drop_column("email_verified")
    with op.batch_alter_table("account_age_refusals") as batch:
        batch.drop_column("origin")
