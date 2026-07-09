"""add is_wipe_wipe to fights

Revision ID: 004
Revises: 003
Create Date: 2024-01-04 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("fights",
        sa.Column("is_wipe_wipe", sa.Boolean, nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("fights", "is_wipe_wipe")
