"""project status board (BE-02): client status + reason and blocker status + note, one row per
project, written by the project's lead PM

No rows are created for existing projects: a project without a row shows "unknown" / "no
blockers" and counts as stale until its PM saves the board for the first time.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_status_board",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("client_status", sa.String(length=20), server_default="unknown", nullable=False),
        sa.Column("client_reason", sa.Text(), nullable=True),
        sa.Column(
            "blocker_status", sa.String(length=20), server_default="no_blockers", nullable=False
        ),
        sa.Column("blocker_note", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "client_status IN ('happy', 'neutral', 'at_risk', 'unknown')",
            name=op.f("ck_project_status_board_client_status_valid"),
        ),
        sa.CheckConstraint(
            "blocker_status IN ('no_blockers', 'to_discuss', 'blocker', 'resolved')",
            name=op.f("ck_project_status_board_blocker_status_valid"),
        ),
        sa.CheckConstraint(
            "char_length(client_reason) <= 200",
            name=op.f("ck_project_status_board_client_reason_length"),
        ),
        sa.CheckConstraint(
            "char_length(blocker_note) <= 1000",
            name=op.f("ck_project_status_board_blocker_note_length"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_status_board_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_project_status_board_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("project_id", name=op.f("pk_project_status_board")),
    )


def downgrade() -> None:
    op.drop_table("project_status_board")
