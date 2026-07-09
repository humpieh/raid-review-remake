"""add heal_amount to cast_events and wcl_data_type to tracked_abilities

Revision ID: 002
Revises: 001
Create Date: 2024-01-02 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cast_events",
        sa.Column("heal_amount", sa.Integer, nullable=True))
    op.add_column("tracked_abilities",
        sa.Column("wcl_data_type", sa.String(10), nullable=False, server_default="cast"))


def downgrade() -> None:
    op.drop_column("cast_events", "heal_amount")
    op.drop_column("tracked_abilities", "wcl_data_type")
