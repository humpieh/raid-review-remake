"""a single egg ending where the viper appeared is "cause unknown", not "ran out" (owner, 2026-10-27)

Revision ID: 015
Revises: 014
Create Date: 2026-10-27 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '015'
down_revision: Union[str, None] = '014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Same as pull_lost + merge_losses now give: "ran-out" -> "unknown", repeats dropped, all unknown -> null.
    conn = op.get_bind()
    for fid, cause in conn.execute(sa.text("SELECT id, lost_cause FROM fights WHERE lost_cause LIKE '%ran-out%'")).fetchall():
        keys = list(dict.fromkeys("unknown" if k == "ran-out" else k for k in cause.split(",")))
        conn.execute(sa.text("UPDATE fights SET lost_cause = :c WHERE id = :id"),
                     {"c": None if keys == ["unknown"] else ",".join(keys), "id": fid})


def downgrade() -> None:
    pass
