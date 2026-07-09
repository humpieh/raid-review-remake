"""add missing indexes for common query patterns

Revision ID: 007
Revises: 006
Create Date: 2026-07-07 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_fights_boss_name",        "fights",       ["boss_name"])
    op.create_index("ix_reports_report_date",      "reports",      ["report_date"])
    op.create_index("ix_deaths_is_wipe_wipe",      "deaths",       ["is_wipe_wipe"])
    op.create_index("ix_raider_notes_raider_id",   "raider_notes", ["raider_id"])


def downgrade() -> None:
    op.drop_index("ix_raider_notes_raider_id", table_name="raider_notes")
    op.drop_index("ix_deaths_is_wipe_wipe",    table_name="deaths")
    op.drop_index("ix_reports_report_date",    table_name="reports")
    op.drop_index("ix_fights_boss_name",       table_name="fights")
