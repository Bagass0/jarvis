"""Conversations épinglées en haut de la liste

Revision ID: a3f19b7c2e04
Revises: 8d2a4c6e1f57
Create Date: 2026-12-08 19:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a3f19b7c2e04'
down_revision: str | None = '8d2a4c6e1f57'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('conversations', sa.Column('pinned_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('conversations', 'pinned_at')
