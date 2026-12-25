"""grantshelf: salted commitment and encrypted meta per document, lender anonymity choice, loan key and text version,
private thank-you note, requests that are held back, the borrower's card as it was when asking. vault: which vault key
a backup opens, earlier backups, which key a recovery piece was made for. Expand-only: every column is nullable or has a server default.

Revision ID: c3f7a1d9e5c4
Revises: c3a7f1d5e9b2
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

import agora.core.db

revision = "c3f7a1d9e5c4"
down_revision = "c3a7f1d5e9b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("grantshelf_applications",
                  sa.Column("show_lender", sa.String(length=16), nullable=False, server_default="anonymous"))
    op.add_column("grantshelf_docs", sa.Column("commit_alg", sa.String(length=40), nullable=False, server_default="sha256"))
    op.add_column("grantshelf_docs", sa.Column("encrypted_meta", agora.core.db.JSONType(), nullable=True))
    op.add_column("grantshelf_loans", sa.Column("thanks_note", sa.Text(), nullable=False, server_default=""))
    op.add_column("grantshelf_loans", sa.Column("borrower_fingerprint", sa.String(length=64), nullable=True))
    op.add_column("grantshelf_loans", sa.Column("doc_sha256", sa.String(length=64), nullable=True))
    op.add_column("grantshelf_loans", sa.Column("held", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("grantshelf_loans", sa.Column("borrower_card", agora.core.db.JSONType(), nullable=True))
    op.add_column("vault_backups", sa.Column("key_fingerprint", sa.String(length=64), nullable=True))
    op.add_column("vault_backups", sa.Column("previous", agora.core.db.JSONType(), nullable=True))
    op.add_column("vault_recovery_shares", sa.Column("recipient_fingerprint", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("vault_recovery_shares", "recipient_fingerprint")
    op.drop_column("vault_backups", "previous")
    op.drop_column("vault_backups", "key_fingerprint")
    op.drop_column("grantshelf_loans", "borrower_card")
    op.drop_column("grantshelf_loans", "held")
    op.drop_column("grantshelf_loans", "doc_sha256")
    op.drop_column("grantshelf_loans", "borrower_fingerprint")
    op.drop_column("grantshelf_loans", "thanks_note")
    op.drop_column("grantshelf_docs", "encrypted_meta")
    op.drop_column("grantshelf_docs", "commit_alg")
    op.drop_column("grantshelf_applications", "show_lender")
