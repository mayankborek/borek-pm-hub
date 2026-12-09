"""tasks.blocked_category (BE-05): why a blocked task waits

waiting_on_client / no_resource / access_or_dependency / other, set together with the blocked
reason and cleared with it. Tasks that are blocked now (they have a reason) get `other`.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("blocked_category", sa.String(length=30), nullable=True))
    op.execute("UPDATE tasks SET blocked_category = 'other' WHERE blocked_reason IS NOT NULL")
    op.create_check_constraint(
        op.f("ck_tasks_blocked_category"),
        "tasks",
        "blocked_category IN ('waiting_on_client', 'no_resource', 'access_or_dependency', "
        "'other')",
    )
    op.create_check_constraint(
        op.f("ck_tasks_blocked_category_with_reason"),
        "tasks",
        "blocked_category IS NULL OR blocked_reason IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tasks_blocked_category_with_reason"), "tasks", type_="check")
    op.drop_constraint(op.f("ck_tasks_blocked_category"), "tasks", type_="check")
    op.drop_column("tasks", "blocked_category")
