"""pull lost to a wipe trigger

Revision ID: 010
Revises: 009
Create Date: 2026-10-24 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '010'
down_revision: Union[str, None] = '009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('fights') as batch:
        batch.add_column(sa.Column('lost_at_ms', sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column('lost_to', sa.String(length=50), nullable=True))
        batch.add_column(sa.Column('lost_by_raider_id', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('lost_detail', sa.String(length=200), nullable=True))
        batch.create_foreign_key('fk_fights_lost_by_raider', 'raiders', ['lost_by_raider_id'], ['id'])
        batch.create_index('ix_fights_lost_by_raider_id', ['lost_by_raider_id'])


def downgrade() -> None:
    with op.batch_alter_table('fights') as batch:
        batch.drop_index('ix_fights_lost_by_raider_id')
        batch.drop_constraint('fk_fights_lost_by_raider', type_='foreignkey')
        batch.drop_column('lost_detail')
        batch.drop_column('lost_by_raider_id')
        batch.drop_column('lost_to')
        batch.drop_column('lost_at_ms')
