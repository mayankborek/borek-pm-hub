"""change_requests.size: major / medium / minor (Rina 09.12.2026)

Nullable: existing change requests stay unsized until a lead or Manager sets it.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("change_requests", sa.Column("size", sa.String(length=10), nullable=True))
    op.create_check_constraint(
        op.f("ck_change_requests_size"),
        "change_requests",
        "size IN ('major', 'medium', 'minor')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_change_requests_size"), "change_requests", type_="check")
    op.drop_column("change_requests", "size")
