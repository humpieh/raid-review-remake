"""add spec_filter to tracked_abilities

Revision ID: 003
Revises: 002
Create Date: 2024-01-03 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tracked_abilities",
        sa.Column("spec_filter", sa.String(50), nullable=True))


def downgrade() -> None:
    op.drop_column("tracked_abilities", "spec_filter")
