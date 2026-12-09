"""Attention items (BE-04): list, add, change, resolve, archive, history.

Every write is audited (`attention_item.created / updated / resolved / archived`) with the old
and new values; the item's history is read back from the audit log. Managers get an in-app
notification when an item is added.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.attention.models import (
    MAX_OPEN,
    RESOLVED_VISIBLE_DAYS,
    AttentionItem,
    AttentionState,
)
from app.attention.schemas import (
    AttentionCreate,
    AttentionHistoryEntry,
    AttentionItemOut,
    AttentionUpdate,
)
from app.audit.models import AuditEvent
from app.audit.service import record_audit
from app.core.errors import AppError
from app.notifications import events as notifications
from app.organisations.schemas import PersonBrief
from app.projects.models import Project
from app.users.models import User

ENTITY = "attention_item"
_OPEN = (AttentionState.OPEN.value, AttentionState.COMMUNICATED.value)
Include = Literal["recent", "all"]


def _values(item: AttentionItem) -> dict[str, Any]:
    return {"text": item.text, "type": item.item_type, "state": item.state}


def _conflict() -> AppError:
    return AppError(409, "VERSION_CONFLICT", "The item was changed by someone else. Reload.")


async def _people(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, PersonBrief]:
    if not ids:
        return {}
    rows = await session.execute(select(User.id, User.name, User.email).where(User.id.in_(ids)))
    return {uid: PersonBrief(id=uid, name=name, email=email) for uid, name, email in rows.all()}


async def items_out(session: AsyncSession, items: list[AttentionItem]) -> list[AttentionItemOut]:
    people = await _people(
        session,
        {i.created_by for i in items} | {i.resolved_by for i in items if i.resolved_by},
    )
    return [
        AttentionItemOut(
            id=i.id,
            project_id=i.project_id,
            text=i.text,
            type=i.item_type,
            state=i.state,
            created_by=people.get(i.created_by),
            created_at=i.created_at,
            updated_at=i.updated_at,
            resolved_at=i.resolved_at,
            resolved_by=people.get(i.resolved_by) if i.resolved_by else None,
            version=i.version,
        )
        for i in items
    ]


def _live(project_id: uuid.UUID) -> Select[tuple[AttentionItem]]:
    return select(AttentionItem).where(
        AttentionItem.project_id == project_id, AttentionItem.archived_at.is_(None)
    )


async def open_count(session: AsyncSession, project_id: uuid.UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(AttentionItem)
        .where(
            AttentionItem.project_id == project_id,
            AttentionItem.archived_at.is_(None),
            AttentionItem.state.in_(_OPEN),
        )
    )
    return count or 0


async def list_items(
    session: AsyncSession, project_id: uuid.UUID, include: Include
) -> list[AttentionItem]:
    """`recent`: open + communicated, and items resolved in the last 14 days. `all`: every
    item that is not archived (the history view)."""
    query = _live(project_id)
    if include == "recent":
        since = datetime.now(UTC) - timedelta(days=RESOLVED_VISIBLE_DAYS)
        query = query.where(or_(AttentionItem.state.in_(_OPEN), AttentionItem.resolved_at >= since))
    items = list((await session.scalars(query)).all())
    open_items = sorted((i for i in items if i.state in _OPEN), key=lambda i: i.created_at)
    resolved = sorted(
        (i for i in items if i.state not in _OPEN),
        key=lambda i: i.resolved_at or i.created_at,
        reverse=True,
    )
    return open_items + resolved


async def get_item(
    session: AsyncSession, project_id: uuid.UUID, item_id: uuid.UUID
) -> AttentionItem:
    item = await session.scalar(_live(project_id).where(AttentionItem.id == item_id))
    if item is None:
        raise AppError(404, "NOT_FOUND", "Attention item not found.")
    return item


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except StaleDataError:
        await session.rollback()
        raise _conflict() from None


def _limit_error() -> AppError:
    return AppError(
        409,
        "ATTENTION_LIMIT",
        f"A project can have at most {MAX_OPEN} open items. Resolve one first.",
    )


async def create_item(
    session: AsyncSession, actor: User, project_id: uuid.UUID, data: AttentionCreate
) -> AttentionItem:
    # Lock the project row so two adds at once cannot both pass the limit.
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    if await open_count(session, project_id) >= MAX_OPEN:
        raise _limit_error()
    item = AttentionItem(
        project_id=project_id,
        text=data.text,
        item_type=data.type.value,
        state=data.state,
        created_by=actor.id,
    )
    session.add(item)
    await session.flush()
    record_audit(
        session,
        actor,
        f"{ENTITY}.created",
        ENTITY,
        item.id,
        project_id=project_id,
        after=_values(item),
    )
    await notifications.attention_item_added(session, actor, item)
    await session.commit()
    await session.refresh(item)
    return item


def _ensure_changeable(item: AttentionItem, version: int) -> None:
    if version != item.version:
        raise _conflict()
    if item.state == AttentionState.RESOLVED.value:
        raise AppError(409, "ITEM_RESOLVED", "A resolved item cannot be changed.")


async def update_item(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    data: AttentionUpdate,
) -> AttentionItem:
    item = await get_item(session, project_id, item_id)
    _ensure_changeable(item, data.version)
    before = _values(item)
    changes = data.model_dump(exclude={"version"}, exclude_unset=True)
    if "text" in changes:
        item.text = changes["text"]
    if "type" in changes:
        item.item_type = changes["type"].value
    if "state" in changes:
        item.state = changes["state"]
    after = _values(item)
    if after != before:
        record_audit(
            session,
            actor,
            f"{ENTITY}.updated",
            ENTITY,
            item.id,
            project_id=project_id,
            before={k: v for k, v in before.items() if after[k] != v},
            after={k: v for k, v in after.items() if before[k] != v},
        )
        await _commit(session)
        await session.refresh(item)
    return item


async def resolve_item(
    session: AsyncSession, actor: User, project_id: uuid.UUID, item_id: uuid.UUID, version: int
) -> AttentionItem:
    item = await get_item(session, project_id, item_id)
    _ensure_changeable(item, version)
    old_state = item.state
    item.state = AttentionState.RESOLVED.value
    item.resolved_at = datetime.now(UTC)
    item.resolved_by = actor.id
    record_audit(
        session,
        actor,
        f"{ENTITY}.resolved",
        ENTITY,
        item.id,
        project_id=project_id,
        before={"state": old_state},
        after={"state": item.state},
    )
    await _commit(session)
    await session.refresh(item)
    return item


async def archive_item(
    session: AsyncSession, actor: User, project_id: uuid.UUID, item_id: uuid.UUID
) -> None:
    """Remove a mistaken item (open or communicated). Resolved items stay for the history."""
    item = await get_item(session, project_id, item_id)
    if item.state == AttentionState.RESOLVED.value:
        raise AppError(409, "ITEM_RESOLVED", "A resolved item stays in the history.")
    item.archived_at = datetime.now(UTC)
    record_audit(
        session,
        actor,
        f"{ENTITY}.archived",
        ENTITY,
        item.id,
        project_id=project_id,
        before=_values(item),
    )
    await _commit(session)


async def history(
    session: AsyncSession, project_id: uuid.UUID, item_id: uuid.UUID
) -> list[AttentionHistoryEntry]:
    await get_item(session, project_id, item_id)
    events = (
        await session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_type == ENTITY, AuditEvent.entity_id == item_id)
            .order_by(AuditEvent.at, AuditEvent.id)
        )
    ).all()
    people = await _people(session, {e.actor_id for e in events if e.actor_id})
    return [
        AttentionHistoryEntry(
            at=e.at,
            actor=people.get(e.actor_id) if e.actor_id else None,
            action=e.action.removeprefix(f"{ENTITY}."),
            before=e.before,
            after=e.after,
        )
        for e in events
    ]
