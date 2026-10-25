"""manual blames: players the owner put on the record for a lost pull by hand

Revision ID: 014
Revises: 013
Create Date: 2026-10-25 19:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '014'
down_revision: Union[str, None] = '013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'manual_blames',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('report_code', sa.String(length=32), nullable=False),
        sa.Column('wcl_fight_id', sa.Integer(), nullable=False),
        sa.Column('raider_name', sa.String(length=100), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('report_code', 'wcl_fight_id', 'raider_name', name='uq_manual_blame'),
    )
    with op.batch_alter_table('wipe_blames') as batch:
        batch.add_column(sa.Column('manual', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column('note', sa.String(length=200), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('wipe_blames') as batch:
        batch.drop_column('note')
        batch.drop_column('manual')
    op.drop_table('manual_blames')
