"""manual overrides from the VOD (owner, 2026-11-19: 10-25 pull 27, the viper came from Isolde dying with an
egg, nobody's fault): manual_blames.removed takes an automatic blame off; manual_causes sets a pull's cause

Revision ID: 019
Revises: 018
Create Date: 2026-11-19 12:00:00

"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '019'
down_revision: Union[str, None] = '018'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("manual_blames") as batch:
        batch.add_column(sa.Column("removed", sa.Boolean(), nullable=False, server_default=sa.false()))
    t = op.create_table(
        "manual_causes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("report_code", sa.String(32), nullable=False),
        sa.Column("wcl_fight_id", sa.Integer(), nullable=False),
        sa.Column("cause", sa.String(30), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("report_code", "wcl_fight_id", name="uq_manual_cause"),
    )
    # MyGuild's 10-25 pull 27 (only in a database that has that log).
    bind = op.get_bind()
    if bind.execute(sa.text("select 1 from reports where wcl_code = 'KPRm6dj9DqHN1xWh'")).first():
        note = "VOD: Isolde died with an egg"
        op.bulk_insert(t, [{"report_code": "KPRm6dj9DqHN1xWh", "wcl_fight_id": 27, "cause": "carrier-died",
                            "note": note, "created_at": datetime.utcnow()}])
        for name in ("Lunavar", "Dellaris"):
            bind.execute(sa.text("insert into manual_blames (report_code, wcl_fight_id, raider_name, note, removed, created_at) "
                                 "values ('KPRm6dj9DqHN1xWh', 27, :n, :note, 1, :t)"), {"n": name, "note": note, "t": datetime.utcnow()})


def downgrade() -> None:
    op.drop_table("manual_causes")
    with op.batch_alter_table("manual_blames") as batch:
        batch.drop_column("removed")
