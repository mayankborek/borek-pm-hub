"""Change requests. Routers check permissions; rules live here.

Internal projects: a request starts pending, the project lead starts the review, then decides
(approved or declined). It can change while pending or in review.

Client projects: a request starts pending, the client's Account Manager starts the review, fills in
the impact and sends it to the client (waiting_for_client). From then on nobody can change it: the
client approves or declines exactly what was sent.

A decision is final. Approving a request with a milestone and a requested date moves that
milestone's due date and keeps the date it had before, which makes the milestone "revised".
"""

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Literal

from fastapi import UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.auth.permissions import is_client
from app.change_requests.models import (
    OPEN_STATUSES,
    ChangeRequest,
    ChangeRequestAttachment,
    ChangeRequestComment,
    ChangeRequestSize,
    ChangeRequestStatus,
)
from app.change_requests.schemas import (
    AttachmentOut,
    ChangeRequestCreate,
    ChangeRequestDecision,
    ChangeRequestOut,
    ChangeRequestUpdate,
    CommentOut,
    MilestoneBrief,
)
from app.common.enums import ProjectType, StatusCategory
from app.core import storage
from app.core.errors import AppError
from app.milestones.models import Milestone
from app.notifications import events as notifications
from app.organisations.schemas import PersonBrief
from app.projects.membership import overview_project_ids
from app.projects.models import Project
from app.projects.scope import move_end
from app.tasks.details import content_type_for, store_upload
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User


def _not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Change request not found.")


def _version_conflict() -> AppError:
    return AppError(
        409, "VERSION_CONFLICT", "The change request was changed by someone else. Reload."
    )


def _closed() -> AppError:
    return AppError(
        409, "CHANGE_REQUEST_CLOSED", "The change request is already decided and cannot change."
    )


def _waiting_for_client() -> AppError:
    return AppError(
        409,
        "WAITING_FOR_CLIENT",
        "The assessment was sent to the client and cannot change while they decide.",
    )


# What the Account Manager may change on a client project: the client's own words stay as sent.
ASSESSMENT_FIELDS = frozenset(
    {
        "impact_schedule_value",
        "impact_schedule_unit",
        "impact_effort_value",
        "impact_effort_unit",
        "impact_scope",
        "milestone_id",
        "requested_date",
        "size",
    }
)


def _invalid(field: str, issue: str, message: str) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        "The request is not valid.",
        [{"field": field, "issue": issue, "message": message}],
    )


def _text(value: object | None) -> str | None:
    return None if value is None else str(value)


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except StaleDataError:
        await session.rollback()
        raise _version_conflict() from None


# --- reading ------------------------------------------------------------------------------------


async def requests_out(
    session: AsyncSession, requests: list[ChangeRequest]
) -> list[ChangeRequestOut]:
    user_ids = {r.submitted_by for r in requests} | {r.decided_by for r in requests if r.decided_by}
    users = (
        {u.id: u for u in await session.scalars(select(User).where(User.id.in_(user_ids)))}
        if user_ids
        else {}
    )
    milestone_ids = {
        m for r in requests for m in (r.milestone_id, r.client_milestone_id) if m is not None
    }
    milestones = (
        {
            m.id: m
            for m in await session.scalars(select(Milestone).where(Milestone.id.in_(milestone_ids)))
        }
        if milestone_ids
        else {}
    )

    def milestone(milestone_id: uuid.UUID | None) -> MilestoneBrief | None:
        m = milestones.get(milestone_id) if milestone_id else None
        return MilestoneBrief(id=m.id, code=m.code, name=m.name, due_date=m.due_date) if m else None

    def person(user_id: uuid.UUID | None) -> PersonBrief | None:
        user = users.get(user_id) if user_id else None
        return PersonBrief(id=user.id, name=user.name, email=user.email) if user else None

    started = await _milestones_with_started_work(
        session,
        [
            r.milestone_id
            for r in requests
            if r.milestone_id and r.status == ChangeRequestStatus.APPROVED.value
        ],
    )

    def delivery(r: ChangeRequest) -> Literal["not_started", "in_progress", "done"] | None:
        if r.status != ChangeRequestStatus.APPROVED.value or r.milestone_id is None:
            return None
        m = milestones.get(r.milestone_id)
        if m is not None and m.completed_at is not None:
            return "done"
        return "in_progress" if r.milestone_id in started else "not_started"

    out = []
    for r in requests:
        submitter = person(r.submitted_by)
        assert submitter is not None
        out.append(
            ChangeRequestOut(
                id=r.id,
                project_id=r.project_id,
                code=r.code,
                title=r.title,
                description=r.description,
                reason=r.reason,
                milestone=milestone(r.milestone_id),
                requested_date=r.requested_date,
                client_milestone=milestone(r.client_milestone_id),
                client_requested_date=r.client_requested_date,
                assessed_due_date=r.assessed_due_date,
                status=ChangeRequestStatus(r.status),
                review_started_at=r.review_started_at,
                sent_to_client_at=r.sent_to_client_at,
                impact_schedule_value=r.impact_schedule_value,
                impact_schedule_unit=r.impact_schedule_unit,
                impact_effort_value=r.impact_effort_value,
                impact_effort_unit=r.impact_effort_unit,
                impact_scope=r.impact_scope,
                size=ChangeRequestSize(r.size) if r.size else None,
                decision_note=r.decision_note,
                decided_by=person(r.decided_by),
                decided_at=r.decided_at,
                submitted_by=submitter,
                submitted_by_client=is_client(users[r.submitted_by]),
                delivery=delivery(r),
                version=r.version,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return out


async def _milestones_with_started_work(
    session: AsyncSession, milestone_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Milestones with at least one active linked task in progress, blocked or done."""
    if not milestone_ids:
        return set()
    started = (
        StatusCategory.IN_PROGRESS.value,
        StatusCategory.BLOCKED.value,
        StatusCategory.DONE.value,
    )
    return set(
        await session.scalars(
            select(Task.milestone_id)
            .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
            .where(
                Task.milestone_id.in_(milestone_ids),
                Task.archived_at.is_(None),
                WorkflowStatus.category.in_(started),
            )
            .distinct()
        )
    )


async def list_requests(
    session: AsyncSession,
    project_id: uuid.UUID,
    status: ChangeRequestStatus | None = None,
    q: str | None = None,
) -> tuple[list[ChangeRequest], dict[str, int]]:
    """Newest first, and counts per status over all of the project's requests. `q` matches the
    code or title (case-insensitive)."""
    rows = list(
        await session.scalars(
            select(ChangeRequest)
            .where(ChangeRequest.project_id == project_id)
            .order_by(ChangeRequest.created_at.desc(), ChangeRequest.code.desc())
        )
    )
    per_status: Counter[str] = Counter(r.status for r in rows)
    counts = {
        "total": len(rows),
        **{s.value: per_status.get(s.value, 0) for s in ChangeRequestStatus},
    }
    if status is not None:
        rows = [r for r in rows if r.status == status.value]
    if q and q.strip():
        needle = q.strip().casefold()
        rows = [r for r in rows if needle in r.code.casefold() or needle in r.title.casefold()]
    return rows, counts


async def list_all(
    session: AsyncSession,
    user: User,
    *,
    status: ChangeRequestStatus | None,
    size: ChangeRequestSize | None,
    project_id: uuid.UUID | None,
    q: str | None,
) -> tuple[list[tuple[ChangeRequest, Project]], dict[str, int]]:
    """Change requests of the user's overview projects (Manager: all; Account Manager: their
    clients'; PM: the projects they lead), not archived, newest first; counts are over all of
    them, before the filters."""
    query = (
        select(ChangeRequest, Project)
        .join(Project, Project.id == ChangeRequest.project_id)
        .where(Project.archived_at.is_(None))
        .order_by(ChangeRequest.created_at.desc(), Project.code, ChangeRequest.code.desc())
    )
    scope = overview_project_ids(user)
    if scope is not None:
        query = query.where(Project.id.in_(scope))
    rows = [(r, p) for r, p in (await session.execute(query)).all()]
    per_status: Counter[str] = Counter(r.status for r, _ in rows)
    counts = {
        "total": len(rows),
        **{s.value: per_status.get(s.value, 0) for s in ChangeRequestStatus},
    }
    if status is not None:
        rows = [(r, p) for r, p in rows if r.status == status.value]
    if size is not None:
        rows = [(r, p) for r, p in rows if r.size == size.value]
    if project_id is not None:
        rows = [(r, p) for r, p in rows if p.id == project_id]
    if q and q.strip():
        needle = q.strip().casefold()
        rows = [
            (r, p)
            for r, p in rows
            if needle in r.code.casefold()
            or needle in r.title.casefold()
            or needle in p.name.casefold()
            or needle in p.code.casefold()
        ]
    return rows, counts


async def get_request(
    session: AsyncSession, project_id: uuid.UUID, request_id: uuid.UUID
) -> ChangeRequest:
    found = await session.get(ChangeRequest, request_id)
    if found is None or found.project_id != project_id:
        raise _not_found()
    return found


async def awaiting_client_by_project(
    session: AsyncSession, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """Requests waiting for the client's approval ("Awaiting your input")."""
    if not project_ids:
        return {}
    rows = await session.execute(
        select(ChangeRequest.project_id, func.count(ChangeRequest.id))
        .where(
            ChangeRequest.project_id.in_(project_ids),
            ChangeRequest.status == ChangeRequestStatus.WAITING_FOR_CLIENT.value,
        )
        .group_by(ChangeRequest.project_id)
    )
    return {pid: count for pid, count in rows.all()}


# --- writing ------------------------------------------------------------------------------------


async def lock_project(session: AsyncSession, project_id: uuid.UUID) -> Project | None:
    """The project as it is now; its type, client and status can not change until the commit."""
    project: Project | None = await session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    return project


async def _lock_request(
    session: AsyncSession, project_id: uuid.UUID, request_id: uuid.UUID
) -> tuple[ChangeRequest, bool]:
    """The request as it is now, and whether its project is a client project. Both rows stay locked
    until the commit, so two people acting at once are handled one after the other."""
    project = await lock_project(session, project_id)
    request = await session.scalar(
        select(ChangeRequest)
        .where(ChangeRequest.id == request_id, ChangeRequest.project_id == project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None or request is None:
        raise _not_found()
    return request, project.project_type == ProjectType.EXTERNAL.value


async def _check_milestone(
    session: AsyncSession, project_id: uuid.UUID, milestone_id: uuid.UUID, *, for_client: bool
) -> None:
    """An active milestone of the project; a client may only pick one shown to them."""
    m = await session.get(Milestone, milestone_id)
    if (
        m is None
        or m.project_id != project_id
        or m.archived_at is not None
        or (for_client and not m.client_visible)
    ):
        raise _invalid("milestone_id", "unknown_milestone", "Pick a milestone of this project.")


async def _next_code(session: AsyncSession, project_id: uuid.UUID) -> str:
    # Lock the project row so two requests raised at once never get the same code.
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    used = await session.scalar(
        select(func.count(ChangeRequest.id)).where(ChangeRequest.project_id == project_id)
    )
    return f"CR-{(used or 0) + 1:02d}"


async def create_request(
    session: AsyncSession, actor: User, project_id: uuid.UUID, data: ChangeRequestCreate
) -> ChangeRequest:
    if data.milestone_id:
        await _check_milestone(session, project_id, data.milestone_id, for_client=is_client(actor))
    request = ChangeRequest(
        project_id=project_id,
        code=await _next_code(session, project_id),
        submitted_by=actor.id,
        **data.model_dump(),
    )
    session.add(request)
    await session.flush()
    record_audit(
        session,
        actor,
        "change_request.submitted",
        "change_request",
        request.id,
        project_id=project_id,
        after={"code": request.code, "title": request.title},
    )
    await notifications.change_request_submitted(session, actor, request)
    await session.commit()
    await session.refresh(request)
    return request


async def update_request(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    data: ChangeRequestUpdate,
) -> ChangeRequest:
    request, client_project = await _lock_request(session, project_id, request_id)
    changes = data.model_dump(exclude={"version"}, exclude_unset=True)
    # Once decided only the size may still change (it classifies the request, Rina 09.12.2026).
    if request.status not in OPEN_STATUSES and set(changes) - {"size"}:
        raise _closed()
    if request.status == ChangeRequestStatus.WAITING_FOR_CLIENT.value:
        raise _waiting_for_client()
    if client_project:
        if request.status == ChangeRequestStatus.PENDING.value:
            raise AppError(409, "REVIEW_NOT_STARTED", "Start the review before assessing.")
        for field in sorted(set(changes) - ASSESSMENT_FIELDS):
            raise _invalid(field, "not_editable", "On a client project only the impact can change.")
    if data.version != request.version:
        raise _version_conflict()
    if changes.get("milestone_id"):
        await _check_milestone(session, project_id, changes["milestone_id"], for_client=False)
    milestone_id = changes.get("milestone_id", request.milestone_id)
    requested_date = changes.get("requested_date", request.requested_date)
    if requested_date is not None and milestone_id is None:
        raise _invalid("requested_date", "needs_milestone", "A requested date needs a milestone.")
    for kind in ("schedule", "effort"):  # checked on the merged values, like task estimates
        value_field, unit_field = f"impact_{kind}_value", f"impact_{kind}_unit"
        value = changes.get(value_field, getattr(request, value_field))
        unit = changes.get(unit_field, getattr(request, unit_field))
        if (value is None) != (unit is None):
            raise _invalid(
                unit_field,
                "pair_required",
                f"{value_field} and {unit_field} must be set or cleared together.",
            )
    # The date is what an approval applies, so a change of it is on the record with the old value.
    dates = [f for f in ("milestone_id", "requested_date") if f in changes]
    before = {f: _text(getattr(request, f)) for f in dates}
    for field, value in changes.items():
        setattr(request, field, value)
    record_audit(
        session,
        actor,
        "change_request.updated",
        "change_request",
        request.id,
        project_id=project_id,
        before=before or None,
        after={"changed": sorted(changes), **{f: _text(changes[f]) for f in dates}},
    )
    await _commit(session)
    await session.refresh(request)
    return request


async def start_review(
    session: AsyncSession, actor: User, project_id: uuid.UUID, request_id: uuid.UUID, version: int
) -> ChangeRequest:
    """pending -> in_review."""
    request, client_project = await _lock_request(session, project_id, request_id)
    if request.status != ChangeRequestStatus.PENDING.value:
        raise AppError(409, "NOT_PENDING", "The review of this request has already started.")
    if version != request.version:
        raise _version_conflict()
    request.status = ChangeRequestStatus.IN_REVIEW.value
    request.review_started_at = datetime.now(UTC)
    if client_project:  # the assessment writes the two fields these keep
        request.client_milestone_id = request.milestone_id
        request.client_requested_date = request.requested_date
    record_audit(
        session,
        actor,
        "change_request.review_started",
        "change_request",
        request.id,
        project_id=project_id,
        after={"code": request.code},
    )
    await notifications.change_request_review_started(session, actor, request)
    await _commit(session)
    await session.refresh(request)
    return request


def _check_assessed(request: ChangeRequest) -> None:
    """Everything the client needs to decide is filled in and says one thing."""
    missing = [
        field
        for field in ("impact_schedule_value", "impact_effort_value", "impact_scope")
        if getattr(request, field) is None
    ]
    if missing:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [
                {
                    "field": field,
                    "issue": "required",
                    "message": "Fill in the impact on schedule, effort and scope first "
                    "(0 = no impact).",
                }
                for field in missing
            ],
        )
    if request.milestone_id is None:
        return
    if request.impact_schedule_value and request.requested_date is None:
        raise _invalid(
            "requested_date",
            "needs_new_date",
            "Set the milestone's new date, or clear the milestone.",
        )
    if request.impact_schedule_value == 0 and request.requested_date is not None:
        raise _invalid(
            "requested_date",
            "date_without_impact",
            "There is a new date but no schedule impact. Clear the date or fill in the impact.",
        )


async def _locked_milestone(session: AsyncSession, request: ChangeRequest) -> Milestone | None:
    """The milestone of the request (the database keeps it in the same project), as it is now."""
    found: Milestone | None = await session.scalar(
        select(Milestone)
        .where(Milestone.id == request.milestone_id, Milestone.project_id == request.project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return found


async def send_to_client(
    session: AsyncSession, actor: User, project_id: uuid.UUID, request_id: uuid.UUID, version: int
) -> ChangeRequest:
    """in_review -> waiting_for_client, on client projects. No date moves."""
    request, client_project = await _lock_request(session, project_id, request_id)
    if not client_project:
        raise AppError(
            409, "NOT_A_CLIENT_PROJECT", "On an internal project the project lead decides."
        )
    if request.status == ChangeRequestStatus.PENDING.value:
        raise AppError(409, "REVIEW_NOT_STARTED", "Start the review before sending it.")
    if request.status == ChangeRequestStatus.WAITING_FOR_CLIENT.value:
        raise _waiting_for_client()
    if request.status not in OPEN_STATUSES:
        raise _closed()
    if version != request.version:
        raise _version_conflict()
    _check_assessed(request)
    milestone = await _locked_milestone(session, request) if request.requested_date else None
    if request.requested_date and (
        milestone is None
        or milestone.archived_at is not None
        or milestone.completed_at is not None
        or not milestone.client_visible
    ):
        raise _invalid(
            "milestone_id",
            "milestone_not_open",
            "The milestone must be open and visible to the client. Pick another one or clear it.",
        )
    request.status = ChangeRequestStatus.WAITING_FOR_CLIENT.value
    request.sent_to_client_at = datetime.now(UTC)
    request.assessed_due_date = milestone.due_date if milestone else None
    record_audit(
        session,
        actor,
        "change_request.sent_to_client",
        "change_request",
        request.id,
        project_id=project_id,
        after={
            "code": request.code,
            "schedule": f"{request.impact_schedule_value} {request.impact_schedule_unit}",
            "effort": f"{request.impact_effort_value} {request.impact_effort_unit}",
            "scope": request.impact_scope,
            "milestone": milestone.code if milestone else None,
            "from": _text(request.assessed_due_date),
            "to": _text(request.requested_date),
        },
    )
    await notifications.change_request_sent_to_client(session, actor, request)
    await _commit(session)
    await session.refresh(request)
    return request


async def client_decide(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    data: ChangeRequestDecision,
) -> ChangeRequest:
    """waiting_for_client -> approved | declined, by the client. The caller checked that the
    project is theirs."""
    request, _ = await _lock_request(session, project_id, request_id)
    if request.status not in OPEN_STATUSES:
        raise _closed()
    if request.status != ChangeRequestStatus.WAITING_FOR_CLIENT.value:
        raise AppError(
            409, "NOT_WAITING_FOR_CLIENT", "This request is not waiting for your approval yet."
        )
    if data.version != request.version:
        raise _version_conflict()
    if data.decision == ChangeRequestStatus.APPROVED.value and request.requested_date:
        milestone = await _locked_milestone(session, request)
        if (
            milestone is None
            or milestone.archived_at is not None
            or milestone.completed_at is not None
            or not milestone.client_visible
            or milestone.due_date != request.assessed_due_date
        ):
            raise AppError(
                409,
                "MILESTONE_CHANGED",
                "The milestone changed after this assessment was sent, so it can not be approved "
                "as it is. Please contact your Account Manager.",
            )
    return await _close(session, actor, request, data)


async def decide(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    request_id: uuid.UUID,
    data: ChangeRequestDecision,
) -> ChangeRequest:
    """in_review -> approved | declined, by the project lead of an internal project."""
    request, client_project = await _lock_request(session, project_id, request_id)
    if client_project:
        raise AppError(
            409, "CLIENT_DECIDES", "On a client project the client approves or declines."
        )
    if request.status == ChangeRequestStatus.PENDING.value:
        raise AppError(
            409, "REVIEW_NOT_STARTED", "Start the review before deciding on the request."
        )
    if request.status not in OPEN_STATUSES:
        raise _closed()
    if data.version != request.version:
        raise _version_conflict()
    return await _close(session, actor, request, data)


async def _close(
    session: AsyncSession, actor: User, request: ChangeRequest, data: ChangeRequestDecision
) -> ChangeRequest:
    """Save the decision and, when approved, the milestone's new date with their audit record and
    notifications: all in one transaction, or none of it."""
    moved: dict[str, str] | None = None
    if data.decision == ChangeRequestStatus.APPROVED.value and request.requested_date:
        assert request.milestone_id is not None  # the database guarantees it
        milestone = await _locked_milestone(session, request)
        if milestone is None or milestone.archived_at is not None:
            raise AppError(
                409,
                "MILESTONE_ARCHIVED",
                "The milestone was archived. Clear the milestone and date, then approve.",
            )
        if milestone.completed_at is not None:
            raise AppError(
                409,
                "MILESTONE_DONE",
                "The milestone is already reached. Clear the milestone and date, then approve.",
            )
        moved = {
            "milestone": milestone.code,
            "from": milestone.due_date.isoformat(),
            "to": request.requested_date.isoformat(),
        }
        if milestone.original_due_date is None:
            milestone.original_due_date = milestone.due_date
        old_due = milestone.due_date
        milestone.due_date = request.requested_date
        end = await move_end(session, request.project_id, request.requested_date)
        if end:
            moved |= end
        await notifications.milestone_changed(
            session,
            actor,
            milestone,
            was_visible=milestone.client_visible,
            old_due=old_due,
            was_done=False,  # a reached milestone is refused above (MILESTONE_DONE)
        )
    request.status = data.decision
    request.decision_note = data.note
    request.decided_by = actor.id
    request.decided_at = datetime.now(UTC)
    after: dict[str, object] = {"code": request.code, "decision": data.decision}
    if moved:
        after["moved"] = moved
    record_audit(
        session,
        actor,
        f"change_request.{data.decision}",
        "change_request",
        request.id,
        project_id=request.project_id,
        after=after,
    )
    await notifications.change_request_decided(session, actor, request)
    await _commit(session)
    await session.refresh(request)
    return request


# --- conversation: comments and attachments -------------------------------------------------------

MAX_LIST_ITEMS = 500  # at most the newest this many, so a runaway thread stays bounded


def _person(user: User) -> PersonBrief:
    return PersonBrief(id=user.id, name=user.name, email=user.email)


async def comments_out(
    session: AsyncSession, request_id: uuid.UUID, *, include_internal: bool
) -> list[CommentOut]:
    """Oldest first. Without `include_internal` (clients) the team's internal notes stay out."""
    query = (
        select(ChangeRequestComment, User)
        .join(User, User.id == ChangeRequestComment.author_id)
        .where(ChangeRequestComment.change_request_id == request_id)
    )
    if not include_internal:
        query = query.where(ChangeRequestComment.internal.is_(False))
    rows = await session.execute(
        query.order_by(ChangeRequestComment.created_at.desc(), ChangeRequestComment.id).limit(
            MAX_LIST_ITEMS
        )
    )
    return [
        CommentOut(
            id=comment.id,
            body=comment.body,
            internal=comment.internal,
            author=_person(author),
            author_is_client=is_client(author),
            created_at=comment.created_at,
        )
        for comment, author in reversed(rows.all())
    ]


async def add_comment(
    session: AsyncSession, actor: User, request: ChangeRequest, body: str, *, internal: bool
) -> CommentOut:
    """Clients can only write to the shared conversation (the router never passes internal)."""
    if internal and is_client(actor):
        raise AppError(403, "FORBIDDEN", "You do not have permission to do this.")
    comment = ChangeRequestComment(
        change_request_id=request.id, author_id=actor.id, body=body, internal=internal
    )
    session.add(comment)
    await notifications.change_request_commented(session, actor, request, internal=internal)
    await session.commit()
    await session.refresh(comment)
    return CommentOut(
        id=comment.id,
        body=comment.body,
        internal=comment.internal,
        author=_person(actor),
        author_is_client=is_client(actor),
        created_at=comment.created_at,
    )


async def attachments_out(session: AsyncSession, request_id: uuid.UUID) -> list[AttachmentOut]:
    """Oldest first."""
    rows = await session.execute(
        select(ChangeRequestAttachment, User)
        .join(User, User.id == ChangeRequestAttachment.uploaded_by)
        .where(ChangeRequestAttachment.change_request_id == request_id)
        .order_by(ChangeRequestAttachment.created_at.desc(), ChangeRequestAttachment.id)
        .limit(MAX_LIST_ITEMS)
    )
    return [
        AttachmentOut(
            id=item.id,
            name=item.name,
            content_type=item.content_type,
            size_bytes=item.size_bytes,
            uploaded_by=_person(uploader),
            created_at=item.created_at,
        )
        for item, uploader in reversed(rows.all())
    ]


async def add_attachment(
    session: AsyncSession, actor: User, request: ChangeRequest, upload: UploadFile
) -> AttachmentOut:
    """Same rules as task files: allowed types only, MAX_UPLOAD_MB, not empty."""
    name, storage_key, size = await store_upload(upload)
    item = ChangeRequestAttachment(
        change_request_id=request.id,
        name=name,
        storage_key=storage_key,
        content_type=content_type_for(name),
        size_bytes=size,
        uploaded_by=actor.id,
    )
    session.add(item)
    record_audit(
        session,
        actor,
        "change_request.file_added",
        "change_request",
        request.id,
        project_id=request.project_id,
        after={"file": name},
    )
    await session.commit()
    await session.refresh(item)
    return AttachmentOut(
        id=item.id,
        name=item.name,
        content_type=item.content_type,
        size_bytes=item.size_bytes,
        uploaded_by=_person(actor),
        created_at=item.created_at,
    )


async def get_attachment(
    session: AsyncSession, request_id: uuid.UUID, attachment_id: uuid.UUID
) -> ChangeRequestAttachment:
    item = await session.get(ChangeRequestAttachment, attachment_id)
    if item is None or item.change_request_id != request_id:
        raise AppError(404, "NOT_FOUND", "Attachment not found.")
    return item


def file_response(item: ChangeRequestAttachment) -> FileResponse:
    path = storage.path_for(item.storage_key)
    if not path.is_file():
        raise AppError(404, "FILE_MISSING", "The stored file is missing.")
    return FileResponse(
        path,
        media_type=content_type_for(item.name),  # never the type the uploader claimed
        filename=item.name,  # always a download, never shown inline
        headers={"X-Content-Type-Options": "nosniff"},
    )
