"""fit_scores.dealbreakers: contract, on-site only, on-call ... found in the job

Revision ID: e5a7c9d1f3b2
Revises: d4f6a8c0e2b1
Create Date: 2026-12-05 08:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "e5a7c9d1f3b2"
down_revision = "d4f6a8c0e2b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("fit_scores", schema=None) as batch_op:
        batch_op.add_column(sa.Column("dealbreakers", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("fit_scores", schema=None) as batch_op:
        batch_op.drop_column("dealbreakers")
