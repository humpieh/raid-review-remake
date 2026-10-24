"""wipe blames: several players per lost pull, and the cause

Revision ID: 011
Revises: 010
Create Date: 2026-10-24 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '011'
down_revision: Union[str, None] = '010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'wipe_blames',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('fight_id', sa.Integer(), nullable=False),
        sa.Column('raider_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['fight_id'], ['fights.id']),
        sa.ForeignKeyConstraint(['raider_id'], ['raiders.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('fight_id', 'raider_id', name='uq_wipe_blame'),
    )
    op.create_index('ix_wipe_blames_fight_id', 'wipe_blames', ['fight_id'])
    op.create_index('ix_wipe_blames_raider_id', 'wipe_blames', ['raider_id'])
    with op.batch_alter_table('fights') as batch:
        batch.add_column(sa.Column('lost_cause', sa.String(length=30), nullable=True))
    op.execute("INSERT INTO wipe_blames (fight_id, raider_id) SELECT id, lost_by_raider_id FROM fights WHERE lost_by_raider_id IS NOT NULL")
    op.execute("UPDATE fights SET lost_cause = 'caustic' WHERE lost_by_raider_id IS NOT NULL")
    with op.batch_alter_table('fights') as batch:
        batch.drop_index('ix_fights_lost_by_raider_id')
        batch.drop_constraint('fk_fights_lost_by_raider', type_='foreignkey')
        batch.drop_column('lost_by_raider_id')
        batch.drop_column('lost_detail')


def downgrade() -> None:
    with op.batch_alter_table('fights') as batch:
        batch.add_column(sa.Column('lost_detail', sa.String(length=200), nullable=True))
        batch.add_column(sa.Column('lost_by_raider_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_fights_lost_by_raider', 'raiders', ['lost_by_raider_id'], ['id'])
        batch.create_index('ix_fights_lost_by_raider_id', ['lost_by_raider_id'])
    op.execute("UPDATE fights SET lost_by_raider_id = (SELECT MIN(raider_id) FROM wipe_blames WHERE fight_id = fights.id)")
    with op.batch_alter_table('fights') as batch:
        batch.drop_column('lost_cause')
    op.drop_index('ix_wipe_blames_raider_id', 'wipe_blames')
    op.drop_index('ix_wipe_blames_fight_id', 'wipe_blames')
    op.drop_table('wipe_blames')
