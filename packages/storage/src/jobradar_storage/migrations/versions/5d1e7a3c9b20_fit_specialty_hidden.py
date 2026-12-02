"""fit specialty + hidden (tuning)

Revision ID: 5d1e7a3c9b20
Revises: b2edfb43da33
Create Date: 2026-12-02 09:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "5d1e7a3c9b20"
down_revision = "b2edfb43da33"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("fit_scores", schema=None) as batch_op:
        batch_op.add_column(sa.Column("specialty", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("hidden", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("fit_scores", schema=None) as batch_op:
        batch_op.drop_column("hidden")
        batch_op.drop_column("specialty")
