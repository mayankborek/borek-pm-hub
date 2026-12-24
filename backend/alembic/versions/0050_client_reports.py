"""Clients make their own reports and send them to the project team

- `project_reports.from_client`: made by a client contact in the portal. Existing reports were all
  made by the team, so they get false.
- `project_manager` becomes a possible recipient.

Rolling back removes the reports clients made: the earlier code would show them, drafts included,
to the whole team.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "ck_project_reports_shared_with"


def upgrade() -> None:
    op.add_column(
        "project_reports",
        sa.Column("from_client", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.drop_constraint(op.f(CHECK), "project_reports", type_="check")
    op.create_check_constraint(
        op.f(CHECK),
        "project_reports",
        "shared_with <@ "
        "ARRAY['account_manager', 'client', 'manager', 'project_manager']::varchar[]",
    )


def downgrade() -> None:
    op.execute("DELETE FROM project_reports WHERE from_client")
    op.drop_constraint(op.f(CHECK), "project_reports", type_="check")
    op.create_check_constraint(
        op.f(CHECK),
        "project_reports",
        "shared_with <@ ARRAY['account_manager', 'client', 'manager']::varchar[]",
    )
    op.drop_column("project_reports", "from_client")
