"""add is_wipe_wipe to deaths

Revision ID: 005
Revises: 004
Create Date: 2024-01-05 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("deaths",
        sa.Column("is_wipe_wipe", sa.Boolean, nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("deaths", "is_wipe_wipe")
