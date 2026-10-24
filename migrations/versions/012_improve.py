"""improve tab: reference groups and analyses

Revision ID: 012
Revises: 011
Create Date: 2026-10-25 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '012'
down_revision: Union[str, None] = '011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'improve_references',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('encounter_id', sa.Integer(), nullable=False),
        sa.Column('class_name', sa.String(length=50), nullable=False),
        sa.Column('spec', sa.String(length=50), nullable=False),
        sa.Column('metric', sa.String(length=3), nullable=False),
        sa.Column('bracket', sa.Integer(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.Column('refs', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('encounter_id', 'class_name', 'spec', 'metric', 'bracket', name='uq_improve_reference'),
    )
    op.create_table(
        'improve_analyses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('raider_id', sa.Integer(), nullable=False),
        sa.Column('boss_name', sa.String(length=100), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('message', sa.String(length=300), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('last_fight_id', sa.Integer(), nullable=True),
        sa.Column('result', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['raider_id'], ['raiders.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('raider_id', 'boss_name', name='uq_improve_analysis'),
    )
    op.create_index('ix_improve_analyses_raider_id', 'improve_analyses', ['raider_id'])


def downgrade() -> None:
    op.drop_index('ix_improve_analyses_raider_id', 'improve_analyses')
    op.drop_table('improve_analyses')
    op.drop_table('improve_references')
