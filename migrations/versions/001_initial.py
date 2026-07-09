"""initial schema

Revision ID: 001
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tiers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("wcl_zone_id", sa.Integer, nullable=False, unique=True),
        sa.Column("is_current", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("start_date", sa.DateTime, nullable=True),
        sa.Column("end_date", sa.DateTime, nullable=True),
    )

    op.create_table(
        "raiders",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("role", sa.String(20), nullable=True),
        sa.Column("class_name", sa.String(50), nullable=True),
        sa.Column("spec_name", sa.String(50), nullable=True),
    )

    op.create_table(
        "reports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("wcl_code", sa.String(50), nullable=False, unique=True),
        sa.Column("tier_id", sa.Integer, sa.ForeignKey("tiers.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("report_date", sa.DateTime, nullable=True),
        sa.Column("ingested_at", sa.DateTime, nullable=False),
    )

    op.create_table(
        "fights",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("report_id", sa.Integer, sa.ForeignKey("reports.id"), nullable=False),
        sa.Column("wcl_fight_id", sa.Integer, nullable=False),
        sa.Column("boss_name", sa.String(100), nullable=False),
        sa.Column("difficulty", sa.Integer, nullable=True),
        sa.Column("is_kill", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("pull_number", sa.Integer, nullable=True),
        sa.Column("duration_ms", sa.BigInteger, nullable=True),
        sa.Column("start_time_ms", sa.BigInteger, nullable=True),
        sa.Column("end_time_ms", sa.BigInteger, nullable=True),
        sa.UniqueConstraint("report_id", "wcl_fight_id", name="uq_fight_report_wcl"),
    )

    op.create_table(
        "deaths",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("fight_id", sa.Integer, sa.ForeignKey("fights.id"), nullable=False),
        sa.Column("raider_id", sa.Integer, sa.ForeignKey("raiders.id"), nullable=False),
        sa.Column("report_code", sa.String(50), nullable=False),
        sa.Column("death_order", sa.Integer, nullable=False),
        sa.Column("time_ms", sa.BigInteger, nullable=False),
        sa.Column("ability_name", sa.String(200), nullable=True),
        sa.Column("ability_id", sa.Integer, nullable=True),
    )

    op.create_table(
        "cast_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("fight_id", sa.Integer, sa.ForeignKey("fights.id"), nullable=False),
        sa.Column("raider_id", sa.Integer, sa.ForeignKey("raiders.id"), nullable=False),
        sa.Column("report_code", sa.String(50), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("ability_name", sa.String(200), nullable=True),
        sa.Column("ability_id", sa.Integer, nullable=True),
        sa.Column("time_ms", sa.BigInteger, nullable=False),
    )

    op.create_table(
        "tracked_abilities",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ability_id", sa.Integer, nullable=False, unique=True),
        sa.Column("ability_name", sa.String(200), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
    )

    op.create_table(
        "raider_notes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("raider_id", sa.Integer, sa.ForeignKey("raiders.id"), nullable=False),
        sa.Column("boss_name", sa.String(100), nullable=True),
        sa.Column("officer_comment", sa.Text, nullable=True),
        sa.Column("focus_next_tier", sa.Text, nullable=True),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("raider_id", "boss_name", name="uq_note_raider_boss"),
    )

    op.create_table(
        "raider_status",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("raider_id", sa.Integer, sa.ForeignKey("raiders.id"), nullable=False, unique=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="yellow"),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )

    # Indexes for common lookup patterns
    op.create_index("ix_deaths_raider_id", "deaths", ["raider_id"])
    op.create_index("ix_deaths_fight_id", "deaths", ["fight_id"])
    op.create_index("ix_cast_events_raider_id", "cast_events", ["raider_id"])
    op.create_index("ix_cast_events_fight_id", "cast_events", ["fight_id"])
    op.create_index("ix_cast_events_event_type", "cast_events", ["event_type"])
    op.create_index("ix_fights_report_id", "fights", ["report_id"])
    op.create_index("ix_reports_tier_id", "reports", ["tier_id"])


def downgrade() -> None:
    op.drop_table("raider_status")
    op.drop_table("raider_notes")
    op.drop_table("tracked_abilities")
    op.drop_table("cast_events")
    op.drop_table("deaths")
    op.drop_table("fights")
    op.drop_table("reports")
    op.drop_table("raiders")
    op.drop_table("tiers")
