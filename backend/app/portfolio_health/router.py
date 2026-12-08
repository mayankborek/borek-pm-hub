"""Status board of a project (BE-03), for the Portfolio overview tab.

- Client status: `GET` / `PUT /projects/{id}/client-status` (status + reason).
- Team and blockers: `GET` / `PATCH /projects/{id}/team-blocker` (members, "no developer",
  blocker status + note).

Read: Managers, the client's Account Manager and the project's lead PM (STATUS_BOARD_VIEW).
Write: only the PM who leads the project (STATUS_BOARD_EDIT); Managers and Account Managers get
403, others who cannot see the project 404. Archived and cancelled projects are read-only.
"""

import uuid

from fastapi import APIRouter

from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action
from app.core.database import SessionDep
from app.portfolio_health import service
from app.portfolio_health.schemas import (
    ClientStatusOut,
    ClientStatusUpdate,
    TeamBlockerOut,
    TeamBlockerUpdate,
)
from app.projects.models import Project
from app.projects.service import allowed_in, authorize
from app.users.models import User

router = APIRouter(prefix="/projects/{project_id}", tags=["portfolio-health"])


async def _can_edit(session: SessionDep, user: User, project: Project) -> bool:
    writable = project.archived_at is None and project.status != "cancelled"
    return writable and await allowed_in(session, user, project, Action.STATUS_BOARD_EDIT)


@router.get("/client-status", response_model=ClientStatusOut)
async def get_client_status(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ClientStatusOut:
    """The client part of the board. Never saved: `unknown`, version 0, stale."""
    project = await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    can_edit = await _can_edit(session, user, project)
    return await service.client_status_out(session, project_id, can_edit=can_edit)


@router.put("/client-status", response_model=ClientStatusOut)
async def put_client_status(
    project_id: uuid.UUID, body: ClientStatusUpdate, user: CurrentUser, session: SessionDep
) -> ClientStatusOut:
    """Lead PM only. Saves status and reason (max 200 characters) and stamps this part with
    you and now, even when nothing changed (clears "stale"). Audited with old and new values."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    changes = {"client_status": body.client_status, "client_reason": body.client_reason}
    await service.save_part(session, user, project_id, "client", body.version, changes)
    return await service.client_status_out(session, project_id, can_edit=True)


@router.get("/team-blocker", response_model=TeamBlockerOut)
async def get_team_blocker(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> TeamBlockerOut:
    """Members with their project role, the "no developer" flag and the blocker part. Never
    saved: `no_blockers`, version 0, stale."""
    project = await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    can_edit = await _can_edit(session, user, project)
    return await service.team_blocker_out(session, project_id, can_edit=can_edit)


@router.patch("/team-blocker", response_model=TeamBlockerOut)
async def patch_team_blocker(
    project_id: uuid.UUID, body: TeamBlockerUpdate, user: CurrentUser, session: SessionDep
) -> TeamBlockerOut:
    """Lead PM only. Send `version` plus the fields that change (note max 1,000 characters).
    Stamps this part with you and now; audited with old and new values."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    changes = body.model_dump(include={"blocker_status", "blocker_note"}, exclude_unset=True)
    await service.save_part(session, user, project_id, "blocker", body.version, changes)
    return await service.team_blocker_out(session, project_id, can_edit=True)
