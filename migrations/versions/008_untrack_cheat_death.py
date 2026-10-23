"""untrack Cheat Death

Revision ID: 008
Revises: 007
Create Date: 2026-10-23 20:00:00

"""
from typing import Sequence, Union

from alembic import op


revision: str = '008'
down_revision: Union[str, None] = '007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Cheat Death (45182) is a passive proc, not a rogue defensive the owner wants counted.
    op.execute("DELETE FROM cast_events WHERE ability_id = 45182")
    op.execute("DELETE FROM tracked_abilities WHERE ability_id = 45182")


def downgrade() -> None:
    pass   # re-add it to _DEFAULT_ABILITIES and re-import instead
