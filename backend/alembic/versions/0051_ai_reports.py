"""Reports written by AI from a description ("Other (AI)")

`project_reports.ai`: what the person asked for and whether only data the client may see was used.
Empty for every other report.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_reports",
        sa.Column("ai", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("project_reports", "ai")
