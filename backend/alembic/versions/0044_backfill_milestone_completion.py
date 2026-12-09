"""one-time backfill: complete milestones whose linked tasks are already all done

Mayank 09.12.2026, with 0043 (auto-complete): milestones that are open but whose linked tasks
(not archived) are all in a done status are completed now, as if the last task had just been
done: `auto_completed = true`, `completed_at` = when the last of those tasks was done (now if
unknown), `completed_by` = that task's assignee (else its creator, else the milestone's
creator). Each one gets an audit event (`milestone.completed`, `automatic` + `backfill`).
No notifications are sent. Milestones without linked tasks, archived ones and those already
reached are not touched. Downgrade reopens exactly the milestones this backfill completed.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-09
"""

import json
import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

# Open milestones with at least one linked task and every linked task done; the last done task
# (latest completed_at) gives the time and the person.
_READY = sa.text(
    """
    WITH linked AS (
        SELECT t.milestone_id, t.completed_at, COALESCE(t.assignee_id, t.created_by) AS person,
               s.category = 'done' AS is_done
        FROM tasks t
        JOIN project_statuses s ON s.id = t.status_id
        WHERE t.milestone_id IS NOT NULL AND t.archived_at IS NULL
    ),
    ready AS (
        SELECT milestone_id, count(*) AS total
        FROM linked
        GROUP BY milestone_id
        HAVING bool_and(is_done)
    )
    SELECT m.id, m.project_id, r.total,
           COALESCE(last.completed_at, now()) AS completed_at,
           COALESCE(last.person, m.created_by) AS completed_by
    FROM milestones m
    JOIN ready r ON r.milestone_id = m.id
    LEFT JOIN LATERAL (
        SELECT l.completed_at, l.person
        FROM linked l
        WHERE l.milestone_id = m.id
        ORDER BY l.completed_at DESC NULLS LAST
        LIMIT 1
    ) last ON true
    WHERE m.completed_at IS NULL AND m.archived_at IS NULL
    """
)


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(_READY).all()
    for milestone_id, project_id, total, completed_at, completed_by in rows:
        bind.execute(
            sa.text(
                "UPDATE milestones SET completed_at = :at, completed_by = :by, "
                "auto_completed = true, version = version + 1, updated_at = now() "
                "WHERE id = :id"
            ),
            {"at": completed_at, "by": completed_by, "id": milestone_id},
        )
        bind.execute(
            sa.text(
                "INSERT INTO audit_events (action, entity_type, entity_id, project_id, after) "
                "VALUES ('milestone.completed', 'milestone', :id, :project_id, "
                "CAST(:after AS jsonb))"
            ),
            {
                "id": milestone_id,
                "project_id": project_id,
                "after": json.dumps(
                    {"automatic": True, "backfill": True, "tasks_done": total, "tasks_total": total}
                ),
            },
        )
    log.info("milestones completed by the backfill: %d", len(rows))


def downgrade() -> None:
    # Reopen a milestone only while its current completion is still the backfill's own (still
    # automatic, and its latest `milestone.completed` event is the backfill one).
    op.execute(
        """
        UPDATE milestones m
        SET completed_at = NULL, completed_by = NULL, auto_completed = false,
            version = m.version + 1, updated_at = now()
        WHERE m.auto_completed
          AND (
              SELECT a.after ->> 'backfill' FROM audit_events a
              WHERE a.entity_type = 'milestone' AND a.entity_id = m.id
                AND a.action = 'milestone.completed'
              ORDER BY a.at DESC, a.id DESC
              LIMIT 1
          ) = 'true'
        """
    )
