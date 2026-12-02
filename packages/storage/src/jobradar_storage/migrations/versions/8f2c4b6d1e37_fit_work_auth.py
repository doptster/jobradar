"""fit work_auth (citizens/PR only, no sponsorship, prefers local)

Revision ID: 8f2c4b6d1e37
Revises: 5d1e7a3c9b20
Create Date: 2026-12-02 13:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "8f2c4b6d1e37"
down_revision = "5d1e7a3c9b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("fit_scores", schema=None) as batch_op:
        batch_op.add_column(sa.Column("work_auth", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("fit_scores", schema=None) as batch_op:
        batch_op.drop_column("work_auth")
