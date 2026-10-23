"""kill parses

Revision ID: 009
Revises: 008
Create Date: 2026-10-23 22:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '009'
down_revision: Union[str, None] = '008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'kill_parses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('fight_id', sa.Integer(), nullable=False),
        sa.Column('raider_id', sa.Integer(), nullable=False),
        sa.Column('metric', sa.String(length=3), nullable=False),
        sa.Column('parse_pct', sa.Float(), nullable=False),
        sa.Column('ilvl_parse_pct', sa.Float(), nullable=True),
        sa.Column('amount', sa.Float(), nullable=True),
        sa.Column('spec', sa.String(length=50), nullable=True),
        sa.ForeignKeyConstraint(['fight_id'], ['fights.id']),
        sa.ForeignKeyConstraint(['raider_id'], ['raiders.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('fight_id', 'raider_id', name='uq_kill_parse'),
    )
    op.create_index('ix_kill_parses_fight_id', 'kill_parses', ['fight_id'])
    op.create_index('ix_kill_parses_raider_id', 'kill_parses', ['raider_id'])


def downgrade() -> None:
    op.drop_index('ix_kill_parses_raider_id', table_name='kill_parses')
    op.drop_index('ix_kill_parses_fight_id', table_name='kill_parses')
    op.drop_table('kill_parses')
