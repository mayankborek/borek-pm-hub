"""milestones.auto_completed: a milestone completes by itself when all its linked tasks are done

Rina 09.12.2026. Existing milestones keep their state: every one starts with
`auto_completed = false` (reached ones count as marked by the PM and never reopen by themselves).

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "milestones",
        sa.Column("auto_completed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_milestones_auto_when_done"),
        "milestones",
        "NOT auto_completed OR completed_at IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_milestones_auto_when_done"), "milestones", type_="check")
    op.drop_column("milestones", "auto_completed")
