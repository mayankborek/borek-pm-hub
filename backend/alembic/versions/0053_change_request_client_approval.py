"""change requests of client projects: the status waiting_for_client (Final Changes 6)

Adds the status, when the assessment was sent to the client, and the milestone's due date at that
moment. Existing requests are not changed: pending and in-review ones go on under the new workflow,
accepted and declined ones stay as they are.

Downgrade: requests waiting for the client go back to in_review, because the old version does not
know the status. Their assessment is kept, but not that it was sent.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS = "ck_change_requests_status"
DECIDED = "ck_change_requests_decided_when_closed"
WAITING = "ck_change_requests_waiting_after_sent"


def _replace_checks(statuses: str, open_statuses: str) -> None:
    op.drop_constraint(op.f(STATUS), "change_requests", type_="check")
    op.drop_constraint(op.f(DECIDED), "change_requests", type_="check")
    op.create_check_constraint(op.f(STATUS), "change_requests", f"status IN ({statuses})")
    op.create_check_constraint(
        op.f(DECIDED), "change_requests", f"(status IN ({open_statuses})) = (decided_at IS NULL)"
    )


def upgrade() -> None:
    op.add_column(
        "change_requests",
        sa.Column("sent_to_client_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("change_requests", sa.Column("assessed_due_date", sa.Date(), nullable=True))
    _replace_checks(
        "'pending', 'in_review', 'waiting_for_client', 'approved', 'declined'",
        "'pending', 'in_review', 'waiting_for_client'",
    )
    op.create_check_constraint(
        op.f(WAITING),
        "change_requests",
        "status <> 'waiting_for_client' OR sent_to_client_at IS NOT NULL",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE change_requests SET status = 'in_review', version = version + 1 "
        "WHERE status = 'waiting_for_client'"
    )
    op.drop_constraint(op.f(WAITING), "change_requests", type_="check")
    _replace_checks("'pending', 'in_review', 'approved', 'declined'", "'pending', 'in_review'")
    op.drop_column("change_requests", "assessed_due_date")
    op.drop_column("change_requests", "sent_to_client_at")
