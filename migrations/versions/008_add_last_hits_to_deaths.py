"""add last_hits to deaths for last-3-hits display

Revision ID: 008
Revises: 007
Create Date: 2026-07-07 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("deaths", sa.Column("last_hits", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("deaths", "last_hits")
