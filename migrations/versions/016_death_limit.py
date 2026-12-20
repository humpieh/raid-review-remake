"""wipe limit 1-5: deaths counted from a limit, defensives' deaths before, trigger's limit (owner, 2026-10-29)

Revision ID: 016
Revises: 015
Create Date: 2026-10-29 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '016'
down_revision: Union[str, None] = '015'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('fights') as batch:
        batch.add_column(sa.Column('lost_from_deaths', sa.Integer(), nullable=True))
    with op.batch_alter_table('deaths') as batch:
        batch.add_column(sa.Column('counts_from', sa.Integer(), nullable=False, server_default='1'))
    with op.batch_alter_table('cast_events') as batch:
        batch.add_column(sa.Column('deaths_before', sa.Integer(), nullable=False, server_default='0'))
    # Until the next re-import: what the stored (2-death) data gives.
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE deaths SET counts_from = death_order WHERE death_order > 0"))
    conn.execute(sa.text("""UPDATE deaths SET counts_from = 1 + (SELECT COUNT(*) FROM deaths d2
                            WHERE d2.fight_id = deaths.fight_id AND d2.death_order > 0 AND d2.time_ms < deaths.time_ms)
                            WHERE death_order = 0"""))
    conn.execute(sa.text("""UPDATE cast_events SET deaths_before = (SELECT COUNT(*) FROM deaths d
                            WHERE d.fight_id = cast_events.fight_id AND d.death_order > 0 AND d.time_ms < cast_events.time_ms)"""))
    # Not MIN(2, ...): SQLite's min() takes mixed types, PostgreSQL's needs one (the count is a bigint).
    # An aggregate always answers, also for a pull with no death yet: 1 + 0, as before.
    conn.execute(sa.text("""UPDATE fights SET lost_from_deaths = (SELECT CASE WHEN 1 + COUNT(*) < 2 THEN 1 + COUNT(*) ELSE 2 END
                            FROM deaths d WHERE d.fight_id = fights.id AND d.death_order > 0 AND d.time_ms <= fights.lost_at_ms)
                            WHERE lost_at_ms IS NOT NULL"""))


def downgrade() -> None:
    with op.batch_alter_table('cast_events') as batch:
        batch.drop_column('deaths_before')
    with op.batch_alter_table('deaths') as batch:
        batch.drop_column('counts_from')
    with op.batch_alter_table('fights') as batch:
        batch.drop_column('lost_from_deaths')
