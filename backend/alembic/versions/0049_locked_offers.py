"""Locked Project Offers: saved = locked, sent to the PM, accepted (creates the project)

What happens to offers that exist already:
- on a Pre-Project whose project was created: stays accepted, nothing changes;
- uploaded directly to a delivery project: locked as it is;
- on a Pre-Project without a project (draft, sent, accepted or declined): `incomplete`. These have
  no project name, code or team, so no project could be made from them. The Account Manager or the
  Manager completes them once, as a new version, and they are locked from then on; the old versions
  stay, and the audit log keeps the old status.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "ck_project_offers_status"


def upgrade() -> None:
    op.drop_constraint(op.f(CHECK), "project_offers", type_="check")
    op.execute(
        "INSERT INTO audit_events (action, entity_type, entity_id, project_id, before, after) "
        "SELECT 'offer.status_changed', 'offer', id, project_id, "
        "jsonb_build_object('status', status), "
        "jsonb_build_object('status', CASE WHEN project_id IS NULL THEN 'incomplete' "
        "ELSE 'locked' END, 'by', 'migration 0049') "
        "FROM project_offers WHERE project_id IS NULL OR pre_project_id IS NULL"
    )
    op.execute(
        "UPDATE project_offers SET version = version + 1, "
        "status = CASE WHEN project_id IS NULL THEN 'incomplete' ELSE 'locked' END "
        "WHERE project_id IS NULL OR pre_project_id IS NULL"
    )
    op.create_check_constraint(
        op.f(CHECK), "project_offers", "status IN ('locked', 'sent', 'accepted', 'incomplete')"
    )


def downgrade() -> None:
    """The earlier statuses of converted offers are not restored: they go back to draft."""
    op.drop_constraint(op.f(CHECK), "project_offers", type_="check")
    op.execute(
        "UPDATE project_offers SET version = version + 1, status = 'draft' "
        "WHERE status IN ('locked', 'incomplete')"
    )
    op.create_check_constraint(
        op.f(CHECK), "project_offers", "status IN ('draft', 'sent', 'accepted', 'declined')"
    )
