"""Status board of a project (BE-03): read for the Portfolio overview, saved by the lead PM.

The board has two parts with their own dialogs and their own "updated on ... by ...": the
client part (status + reason) and the blocker part (status + note). Both share one `version`.
A project without a row shows the defaults with version 0; the first save creates the row.
Every save goes to the audit log with the part's old and new values.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.common.enums import ProjectRole, ProjectType
from app.core.errors import AppError
from app.notifications import events as notifications
from app.organisations.schemas import PersonBrief
from app.portfolio_health.models import BlockerStatus, ClientStatus, ProjectStatusBoard
from app.portfolio_health.schemas import BoardMember, ClientStatusOut, TeamBlockerOut
from app.projects.models import Project, ProjectMember
from app.users.models import User

# A part not saved for this long is shown as stale (ticket BE-06: 14+ days).
STALE_AFTER = timedelta(days=14)

Part = Literal["client", "blocker"]
_FIELDS: dict[Part, tuple[str, str]] = {
    "client": ("client_status", "client_reason"),
    "blocker": ("blocker_status", "blocker_note"),
}
_DEFAULTS: dict[str, Any] = {
    "client_status": ClientStatus.UNKNOWN.value,
    "client_reason": None,
    "blocker_status": BlockerStatus.NO_BLOCKERS.value,
    "blocker_note": None,
}


def _conflict() -> AppError:
    return AppError(
        409, "VERSION_CONFLICT", "The status board was changed by someone else. Reload."
    )


def is_stale(updated_at: datetime | None, now: datetime | None = None) -> bool:
    if updated_at is None:
        return True
    return (now or datetime.now(UTC)) - updated_at >= STALE_AFTER


def has_client(project: Project) -> bool:
    """Only external projects have a client (DB rule: external <=> client organisation). On an
    internal project the client part of the board does not apply: never stale, no client risk."""
    return project.project_type == ProjectType.EXTERNAL.value


async def _board(session: AsyncSession, project_id: uuid.UUID) -> ProjectStatusBoard | None:
    return await session.get(ProjectStatusBoard, project_id, populate_existing=True)


async def _person(session: AsyncSession, user_id: uuid.UUID | None) -> PersonBrief | None:
    if user_id is None:
        return None
    user = await session.get(User, user_id)
    return None if user is None else PersonBrief(id=user.id, name=user.name, email=user.email)


def _value(board: ProjectStatusBoard | None, field: str) -> Any:
    return _DEFAULTS[field] if board is None else getattr(board, field)


async def _stamp(
    session: AsyncSession, board: ProjectStatusBoard | None, part: Part, *, applies: bool = True
) -> dict[str, Any]:
    at = None if board is None else getattr(board, f"{part}_updated_at")
    by = None if board is None else getattr(board, f"{part}_updated_by")
    stale = applies and is_stale(at)
    return {"updated_at": at, "updated_by": await _person(session, by), "stale": stale}


async def client_status_out(
    session: AsyncSession, project: Project, *, can_edit: bool
) -> ClientStatusOut:
    board = await _board(session, project.id)
    return ClientStatusOut(
        project_id=project.id,
        client_status=_value(board, "client_status"),
        client_reason=_value(board, "client_reason"),
        version=0 if board is None else board.version,
        can_edit=can_edit,
        **await _stamp(session, board, "client", applies=has_client(project)),
    )


async def team_members(session: AsyncSession, project_id: uuid.UUID) -> list[BoardMember]:
    rows = await session.execute(
        select(User.id, User.name, User.email, ProjectMember.project_role)
        .join(ProjectMember, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project_id)
        .order_by(User.name, User.email)
    )
    return [
        BoardMember(id=uid, name=name, email=email, project_role=ProjectRole(role))
        for uid, name, email, role in rows.all()
    ]


async def team_blocker_out(
    session: AsyncSession, project_id: uuid.UUID, *, can_edit: bool
) -> TeamBlockerOut:
    board = await _board(session, project_id)
    members = await team_members(session, project_id)
    return TeamBlockerOut(
        project_id=project_id,
        members=members,
        no_developer=not any(m.project_role == ProjectRole.DEVELOPER for m in members),
        blocker_status=_value(board, "blocker_status"),
        blocker_note=_value(board, "blocker_note"),
        version=0 if board is None else board.version,
        can_edit=can_edit,
        **await _stamp(session, board, "blocker"),
    )


async def save_part(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    part: Part,
    version: int,
    changes: dict[str, Any],
) -> None:
    """Apply `changes` (fields of this part only) and stamp the part with the actor and now,
    even when nothing changed: saving confirms the assessment and clears "stale"."""
    board = await _board(session, project_id)
    if board is None:
        if version != 0:
            raise _conflict()
        board = ProjectStatusBoard(project_id=project_id, **_DEFAULTS)
        session.add(board)
    elif version != board.version:
        raise _conflict()
    fields = _FIELDS[part]
    before = {field: _value(board, field) for field in fields}
    for field, value in changes.items():
        if field not in fields:
            raise ValueError(f"{field} is not part of the {part} board")
        setattr(board, field, getattr(value, "value", value))
    setattr(board, f"{part}_updated_by", actor.id)
    setattr(board, f"{part}_updated_at", datetime.now(UTC))
    after = {field: _value(board, field) for field in fields}
    raised = (BlockerStatus.BLOCKER.value, BlockerStatus.TO_DISCUSS.value)
    if part == "blocker" and after != before and after["blocker_status"] in raised:
        await notifications.blocker_raised(
            session, actor, project_id, after["blocker_status"], after["blocker_note"]
        )
    record_audit(
        session,
        actor,
        f"status_board.{part}_updated",
        "project_status_board",
        project_id,
        project_id=project_id,
        before=before,
        after={field: getattr(board, field) for field in fields},
    )
    try:
        await session.commit()
    except (StaleDataError, IntegrityError):
        # Someone else saved first (also: two first saves at once hit the primary key).
        await session.rollback()
        raise _conflict() from None
