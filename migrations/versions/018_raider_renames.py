"""raider renames: one player under an old and a new character name, per guild database (owner, 2026-11-09)

Was a dict in app/services/raider_names.py; with a database per guild it moves into each one. MyGuild's
one rename (Bramwick -> Fenwick) comes along: only into a database that has either name, i.e. MyGuild's.

Revision ID: 018
Revises: 017
Create Date: 2026-11-09 12:00:00

"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '018'
down_revision: Union[str, None] = '017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    renames = op.create_table(
        'raider_renames',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('old_name', sa.String(length=100), nullable=False),
        sa.Column('new_name', sa.String(length=100), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('old_name', name='uq_raider_rename_old'),
    )
    has = op.get_bind().execute(sa.text("select count(*) from raiders where name in ('Bramwick', 'Fenwick')")).scalar()
    if has:
        op.bulk_insert(renames, [{"old_name": "Bramwick", "new_name": "Fenwick", "created_at": datetime.utcnow()}])


def downgrade() -> None:
    op.drop_table('raider_renames')
