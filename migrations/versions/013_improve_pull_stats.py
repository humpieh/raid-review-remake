"""improve tab: per pull + phase rotation stats

Revision ID: 013
Revises: 012
Create Date: 2026-10-25 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '013'
down_revision: Union[str, None] = '012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'improve_pull_stats',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('raider_id', sa.Integer(), nullable=False),
        sa.Column('fight_id', sa.Integer(), nullable=False),
        sa.Column('phase', sa.Integer(), nullable=False),
        sa.Column('stats', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['raider_id'], ['raiders.id']),
        sa.ForeignKeyConstraint(['fight_id'], ['fights.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('raider_id', 'fight_id', 'phase', name='uq_improve_pull_stats'),
    )
    op.create_index('ix_improve_pull_stats_raider_id', 'improve_pull_stats', ['raider_id'])
    op.create_index('ix_improve_pull_stats_fight_id', 'improve_pull_stats', ['fight_id'])


def downgrade() -> None:
    op.drop_index('ix_improve_pull_stats_fight_id', 'improve_pull_stats')
    op.drop_index('ix_improve_pull_stats_raider_id', 'improve_pull_stats')
    op.drop_table('improve_pull_stats')
