"""project status board: separate "updated by / at" for the client part and the blocker part

The two parts are edited in separate dialogs (Mayank, 08.12.2026): a blocker edit must not make
the client status look fresh. Replaces the single `updated_by` (0039). Rows that exist already
(there should be none: no API wrote to the table yet) get their old stamp on both parts.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "project_status_board"
_PARTS = ("client", "blocker")


def upgrade() -> None:
    for part in _PARTS:
        op.add_column(_TABLE, sa.Column(f"{part}_updated_by", sa.Uuid(), nullable=True))
        op.add_column(
            _TABLE, sa.Column(f"{part}_updated_at", sa.DateTime(timezone=True), nullable=True)
        )
        op.create_foreign_key(
            op.f(f"fk_{_TABLE}_{part}_updated_by_users"),
            _TABLE,
            "users",
            [f"{part}_updated_by"],
            ["id"],
        )
    op.execute(
        f"UPDATE {_TABLE} SET client_updated_by = updated_by, client_updated_at = updated_at, "
        "blocker_updated_by = updated_by, blocker_updated_at = updated_at"
    )
    for part in _PARTS:
        op.create_check_constraint(
            op.f(f"ck_{_TABLE}_{part}_stamp_pair"),
            _TABLE,
            f"({part}_updated_by IS NULL) = ({part}_updated_at IS NULL)",
        )
    op.drop_constraint(op.f(f"fk_{_TABLE}_updated_by_users"), _TABLE, type_="foreignkey")
    op.drop_column(_TABLE, "updated_by")


def downgrade() -> None:
    op.add_column(_TABLE, sa.Column("updated_by", sa.Uuid(), nullable=True))
    op.execute(f"UPDATE {_TABLE} SET updated_by = COALESCE(client_updated_by, blocker_updated_by)")
    # 0039 needs a saver: a row where neither part was ever saved holds only defaults.
    op.execute(f"DELETE FROM {_TABLE} WHERE updated_by IS NULL")
    op.alter_column(_TABLE, "updated_by", nullable=False)
    op.create_foreign_key(
        op.f(f"fk_{_TABLE}_updated_by_users"), _TABLE, "users", ["updated_by"], ["id"]
    )
    for part in reversed(_PARTS):
        op.drop_constraint(op.f(f"ck_{_TABLE}_{part}_stamp_pair"), _TABLE, type_="check")
        op.drop_constraint(op.f(f"fk_{_TABLE}_{part}_updated_by_users"), _TABLE, type_="foreignkey")
        op.drop_column(_TABLE, f"{part}_updated_at")
        op.drop_column(_TABLE, f"{part}_updated_by")
