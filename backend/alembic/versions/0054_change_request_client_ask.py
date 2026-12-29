"""change requests of client projects: keep the milestone and date the client asked for

The Account Manager's assessment writes the same two fields as the request itself (milestone_id,
requested_date). These columns keep the request's own values from the moment the review starts, so
the client is shown their own date until the assessment is sent.

Existing requests are not filled in: where a review already started, the original date may have been
replaced and can not be known.

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MILESTONE = "fk_change_requests_client_milestone_id_milestones"


def upgrade() -> None:
    op.add_column("change_requests", sa.Column("client_milestone_id", sa.Uuid(), nullable=True))
    op.add_column("change_requests", sa.Column("client_requested_date", sa.Date(), nullable=True))
    op.create_foreign_key(
        op.f(MILESTONE),
        "change_requests",
        "milestones",
        ["client_milestone_id", "project_id"],
        ["id", "project_id"],
    )


def downgrade() -> None:
    op.drop_constraint(op.f(MILESTONE), "change_requests", type_="foreignkey")
    op.drop_column("change_requests", "client_requested_date")
    op.drop_column("change_requests", "client_milestone_id")
