"""The rule tester's kept reads: a pull read straight from Warcraft Logs stays in the guild's database until
an admin removes it from the page (owner, 2026-12-30). Until now such a read lived 15 minutes in the memory
of one server process.

Revision ID: 021
Revises: 020
Create Date: 2026-12-30 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '021'
down_revision: Union[str, None] = '020'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'tester_pulls',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('report_code', sa.String(length=32), nullable=False),
        sa.Column('wcl_fight_id', sa.Integer(), nullable=False),
        sa.Column('boss', sa.String(length=100), nullable=True),
        sa.Column('difficulty', sa.Integer(), nullable=True),
        sa.Column('events', sa.Integer(), nullable=False),
        sa.Column('data', sa.Text(), nullable=False),
        sa.Column('read_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('report_code', 'wcl_fight_id', name='uq_tester_pull'),
    )


def downgrade() -> None:
    op.drop_table('tester_pulls')
