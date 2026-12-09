"""Management attention items of a project (BE-04), for the Portfolio overview tab.

`/projects/{id}/attention-items`: list (Managers, the client's Account Manager, the lead PM:
STATUS_BOARD_VIEW) and add, change, resolve, remove (only the PM who leads the project:
STATUS_BOARD_EDIT). At most 5 open + communicated items per project (409 ATTENTION_LIMIT).
Resolved items are final (409 ITEM_RESOLVED on change) and listed for 14 days, then only with
`include_resolved=all`. Every change is in the item's history.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.attention import service
from app.attention.schemas import (
    AttentionCreate,
    AttentionHistoryOut,
    AttentionItemOut,
    AttentionListOut,
    AttentionUpdate,
    VersionBody,
)
from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action
from app.core.database import SessionDep
from app.projects.service import allowed_in, authorize

router = APIRouter(prefix="/projects/{project_id}/attention-items", tags=["portfolio-health"])

IncludeResolved = Annotated[
    service.Include,
    Query(description="recent: open items + resolved in the last 14 days. all: the history."),
]


@router.get("", response_model=AttentionListOut)
async def list_items(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    include_resolved: IncludeResolved = "recent",
) -> AttentionListOut:
    project = await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    writable = project.archived_at is None and project.status != "cancelled"
    items = await service.list_items(session, project_id, include_resolved)
    return AttentionListOut(
        items=await service.items_out(session, items),
        open_count=await service.open_count(session, project_id),
        can_edit=writable and await allowed_in(session, user, project, Action.STATUS_BOARD_EDIT),
    )


@router.post("", response_model=AttentionItemOut, status_code=201)
async def create_item(
    project_id: uuid.UUID,
    body: AttentionCreate,
    user: CurrentUser,
    session: SessionDep,
    response: Response,
) -> AttentionItemOut:
    """Lead PM only. Managers are notified (attention_item.added)."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    item = await service.create_item(session, user, project_id, body)
    response.headers["Location"] = f"/api/v1/projects/{project_id}/attention-items/{item.id}"
    return (await service.items_out(session, [item]))[0]


@router.get("/{item_id}", response_model=AttentionItemOut)
async def get_item(
    project_id: uuid.UUID, item_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> AttentionItemOut:
    await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    item = await service.get_item(session, project_id, item_id)
    return (await service.items_out(session, [item]))[0]


@router.patch("/{item_id}", response_model=AttentionItemOut)
async def update_item(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    body: AttentionUpdate,
    user: CurrentUser,
    session: SessionDep,
) -> AttentionItemOut:
    """Lead PM only: text, type, state (open or communicated)."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    item = await service.update_item(session, user, project_id, item_id, body)
    return (await service.items_out(session, [item]))[0]


@router.post("/{item_id}/resolve", response_model=AttentionItemOut)
async def resolve_item(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    body: VersionBody,
    user: CurrentUser,
    session: SessionDep,
) -> AttentionItemOut:
    """Lead PM only. Final: no reopening, no changes afterwards."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    item = await service.resolve_item(session, user, project_id, item_id, body.version)
    return (await service.items_out(session, [item]))[0]


@router.delete("/{item_id}", status_code=204)
async def archive_item(
    project_id: uuid.UUID, item_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    """Lead PM only: removes a mistaken open or communicated item (archived, kept in the
    audit log). Resolved items cannot be removed."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    await service.archive_item(session, user, project_id, item_id)


@router.get("/{item_id}/history", response_model=AttentionHistoryOut)
async def item_history(
    project_id: uuid.UUID, item_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> AttentionHistoryOut:
    """Every change of the item, oldest first: who, when, old and new values."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    return AttentionHistoryOut(items=await service.history(session, project_id, item_id))
