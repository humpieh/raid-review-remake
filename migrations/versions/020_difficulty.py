"""Heroic pulls next to Mythic ones (app/difficulty.py). Fights have always stored their difficulty (5 for
every pull imported so far). The Improve tab's reference group becomes one per difficulty: the groups fetched
so far were Mythic's.

Revision ID: 020
Revises: 019
Create Date: 2026-12-20 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '020'
down_revision: Union[str, None] = '019'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("improve_references") as batch:
        batch.add_column(sa.Column("difficulty", sa.Integer(), nullable=False, server_default="5"))
        batch.drop_constraint("uq_improve_reference", type_="unique")
        batch.create_unique_constraint(
            "uq_improve_reference", ["encounter_id", "class_name", "spec", "metric", "bracket", "difficulty"])


def downgrade() -> None:
    with op.batch_alter_table("improve_references") as batch:
        batch.drop_constraint("uq_improve_reference", type_="unique")
        batch.create_unique_constraint(
            "uq_improve_reference", ["encounter_id", "class_name", "spec", "metric", "bracket"])
        batch.drop_column("difficulty")
