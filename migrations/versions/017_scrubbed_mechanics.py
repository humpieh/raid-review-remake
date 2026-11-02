"""scrubbed mechanics: a mechanic the owner took off one pull by hand (owner, 2026-11-02)

Revision ID: 017
Revises: 016
Create Date: 2026-11-02 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '017'
down_revision: Union[str, None] = '016'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'scrubbed_mechanics',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('report_code', sa.String(length=32), nullable=False),
        sa.Column('wcl_fight_id', sa.Integer(), nullable=False),
        sa.Column('mechanic', sa.String(length=50), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('report_code', 'wcl_fight_id', 'mechanic', name='uq_scrubbed_mechanic'),
    )


def downgrade() -> None:
    op.drop_table('scrubbed_mechanics')
