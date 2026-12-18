"""raider renames: one player under an old and a new character name, per guild database

Was a dict in app/services/raider_names.py; with a database per guild it moves into each one.

Revision ID: 018
Revises: 017
Create Date: 2026-11-09 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '018'
down_revision: Union[str, None] = '017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'raider_renames',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('old_name', sa.String(length=100), nullable=False),
        sa.Column('new_name', sa.String(length=100), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('old_name', name='uq_raider_rename_old'),
    )


def downgrade() -> None:
    op.drop_table('raider_renames')
