"""Pre-Projects and their Project Offer (CR 1, CR 2).

Every rule on who sees or changes what lives in `access` (Pre-Projects) and `project_access`
(offers on delivery projects); every endpoint calls them. Everything the spec lists is written to
the audit log: views, edits, PM assignments, document access, offer create / upload / send /
download and the creation of the project.

An offer is locked the moment it is saved: `_lock_new_version` is the only place that writes its
content, and `_writable_offer` lets nobody there once an offer exists. The one exception are offers
from before the lock that hold too little to make a project from (status `incomplete`).
"""

import asyncio
import hashlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Any

from fastapi import UploadFile
from pydantic import ValidationError
from sqlalchemy import Integer, and_, case, cast, false, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.auth.permissions import (
    PRE_PROJECT_AM_ROLE,
    PRE_PROJECT_PM_ROLE,
    Action,
    account_manager_condition,
    can,
    is_account_manager,
    is_project_manager,
    works_on_tasks_condition,
)
from app.common.enums import GlobalRole, OrganisationType, ProjectRole, ProjectType
from app.core import storage
from app.core.config import Settings
from app.core.errors import AppError
from app.milestones import service as milestones
from app.milestones.schemas import MilestoneCreate, PhaseCreate
from app.notifications.service import managers, notify
from app.organisations import service as organisations
from app.organisations.models import Organisation
from app.organisations.schemas import OrganisationBrief, OrganisationCreate, PersonBrief
from app.picklists.models import PicklistKey, PicklistValue
from app.preprojects import (
    access,
    ai_extract,
    extract,
    offer_editing,
    offer_reading,
    project_access,
)
from app.preprojects.models import (
    SENT_TO_PM,
    UNFINISHED,
    OfferSource,
    OfferStatus,
    PreProject,
    ProjectOffer,
    ProjectOfferVersion,
)
from app.preprojects.schemas import (
    MAX_TEAM,
    OfferAssignment,
    OfferCard,
    OfferDraft,
    OfferEdit,
    OfferForm,
    OfferInput,
    OfferIssue,
    OfferOut,
    OfferPlan,
    OfferReadingOut,
    OfferSend,
    OfferSendCheck,
    OfferState,
    OfferVersionOut,
    PreProjectCreate,
    PreProjectListItem,
    PreProjectOptions,
    PreProjectOut,
    PreProjectUpdate,
    ProjectFromOfferOut,
    ProjectOfferInput,
)
from app.projects import service as project_service
from app.projects.models import Project, ProjectMember
from app.projects.schemas import MemberIn, ProjectCreate
from app.reporting import service as reporting
from app.reporting.schemas import StakeholderCreate
from app.tasks.details import content_type_for, store_upload
from app.users.models import User

# Used while the administrator has not saved a list of their own (see migration 0047).
DEFAULT_VALUES: dict[PicklistKey, list[str]] = {
    PicklistKey.PRE_PROJECT_TYPE: ["Fixed price", "Time and material", "Retainer"],
    PicklistKey.PRE_PROJECT_SIZE: ["S", "M", "L", "XL"],
    PicklistKey.PRE_PROJECT_STATUS: [
        "New",
        "Qualified",
        "Offer in preparation",
        "Offer sent",
        "Won",
        "Lost",
    ],
}
OFFER_EXTENSIONS = frozenset({".pdf", ".docx", ".doc"})
NOTIFICATION_SETTING = "projects"
SENDABLE = frozenset({OfferStatus.DRAFT, OfferStatus.LOCKED})


def not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Pre-Project not found.")


def _offer_not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Offer not found.")


def _conflict() -> AppError:
    return AppError(
        409, "VERSION_CONFLICT", "This was changed by someone else. Reload and try again."
    )


def _invalid(field: str, issue: str, message: str) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        "The request is not valid.",
        [{"field": field, "issue": issue, "message": message}],
    )


def _person(user: User) -> PersonBrief:
    return PersonBrief(id=user.id, name=user.name, email=user.email)


def _hidden_from(user: User, status: str) -> bool:
    """The PM sees an offer only once it was sent to them."""
    return is_project_manager(user) and status not in SENT_TO_PM


def _plain(value: Any) -> Any:
    """A value as the audit log keeps it (JSON)."""
    if isinstance(value, uuid.UUID):
        return str(value)
    return value.isoformat() if hasattr(value, "isoformat") else value


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except (StaleDataError, IntegrityError):
        await session.rollback()
        raise _conflict() from None


# --- picklists and people ---------------------------------------------------------------------


async def picklist(session: AsyncSession, key: PicklistKey) -> list[str]:
    """The administrator's active values; the built-in start list while none is saved."""
    rows = list(
        await session.scalars(
            select(PicklistValue)
            .where(PicklistValue.list_key == key.value)
            .order_by(PicklistValue.position, PicklistValue.value)
        )
    )
    if not rows:
        return DEFAULT_VALUES[key]
    return [r.value for r in rows if r.is_active]


async def _check_value(
    session: AsyncSession, key: PicklistKey, value: str | None, field: str, keep: str | None = None
) -> None:
    """A value must be on the list (one already on the record may stay, even when the
    administrator has switched it off since)."""
    if value is None or value == keep:
        return
    if value not in await picklist(session, key):
        raise _invalid(field, "unknown_value", f"“{value}” is not in the list for {field}.")


async def _people_with_role(session: AsyncSession, role: GlobalRole) -> list[PersonBrief]:
    users = await session.scalars(
        select(User)
        .where(User.global_role == role.value, User.is_active.is_(True))
        .order_by(User.name, User.email)
    )
    return [_person(u) for u in users]


async def _team_candidates(session: AsyncSession, ids: list[uuid.UUID] | None = None) -> list[User]:
    """Active people who can be team members in an offer: the roles that do project work."""
    query = select(User).where(User.is_active.is_(True), works_on_tasks_condition())
    if ids is not None:
        query = query.where(User.id.in_(ids))
    return list(await session.scalars(query.order_by(User.name, User.email)))


async def options(session: AsyncSession) -> PreProjectOptions:
    return PreProjectOptions(
        project_types=await picklist(session, PicklistKey.PRE_PROJECT_TYPE),
        size_tiers=await picklist(session, PicklistKey.PRE_PROJECT_SIZE),
        statuses=await picklist(session, PicklistKey.PRE_PROJECT_STATUS),
        project_managers=await _people_with_role(session, PRE_PROJECT_PM_ROLE),
        account_managers=await _people_with_role(session, PRE_PROJECT_AM_ROLE),
        team=[_person(u) for u in await _team_candidates(session)],
    )


async def _check_person(
    session: AsyncSession, user_id: uuid.UUID | None, role: GlobalRole, field: str
) -> None:
    if user_id is None:
        return
    user = await session.get(User, user_id)
    if user is None or not user.is_active or user.global_role != role.value:
        label = "Project Manager" if role == PRE_PROJECT_PM_ROLE else "Account Manager"
        raise _invalid(field, "wrong_role", f"Pick an active {label}.")


async def _users(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, User]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {u.id: u for u in await session.scalars(select(User).where(User.id.in_(wanted)))}


async def names_of(session: AsyncSession, ids: list[uuid.UUID]) -> list[str]:
    people = await _users(session, set(ids))
    return [people[i].name for i in ids if i in people]


# --- reading ----------------------------------------------------------------------------------

CARD_SUMMARY = 300  # characters: a card shows two or three lines
_CURRENT_VERSION = and_(
    ProjectOfferVersion.offer_id == ProjectOffer.id,
    ProjectOfferVersion.number == ProjectOffer.current_version,
)


async def _offer_rows(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Any]:
    """Status and card of the offers of these records in one query. Only the few values a card
    needs leave the database, not the whole offer."""
    if not ids:
        return {}
    form = ProjectOfferVersion.form
    reading = ProjectOfferVersion.extraction[offer_reading.READING]

    def how_many(name: str) -> Any:
        items = form[name]
        return case((func.jsonb_typeof(items) == "array", func.jsonb_array_length(items)), else_=0)

    rows = await session.execute(
        select(
            ProjectOffer.pre_project_id,
            ProjectOffer.status,
            ProjectOfferVersion.file_name,
            ProjectOfferVersion.created_by,
            ProjectOfferVersion.created_at,
            ProjectOfferVersion.sent_by,
            ProjectOfferVersion.sent_at,
            form["client"].astext.label("client"),
            form["project_name"].astext.label("project_name"),
            func.left(form["summary"].astext, CARD_SUMMARY).label("summary"),
            form["start_date"].astext.label("start_date"),
            form["end_date"].astext.label("end_date"),
            how_many("phases").label("phases"),
            how_many("milestones").label("milestones"),
            reading.is_not(None).label("read_by_ai"),
            reading[offer_reading.EXISTING_RECORD].astext.label("existing_record"),
        )
        .outerjoin(ProjectOfferVersion, _CURRENT_VERSION)
        .where(ProjectOffer.pre_project_id.in_(ids))
    )
    return {row.pre_project_id: row for row in rows.all()}


async def _briefs(
    session: AsyncSession, user: User, records: list[PreProject]
) -> list[PreProjectListItem]:
    offers = await _offer_rows(session, [r.id for r in records])
    people = await _users(
        session,
        {i for r in records for i in (r.account_manager_id, r.project_manager_id)}
        | {i for o in offers.values() for i in (o.created_by, o.sent_by)},
    )

    def who(user_id: uuid.UUID | None) -> PersonBrief | None:
        return _person(people[user_id]) if user_id in people else None

    # What the PM may not see yet stays out of the answer, status and card alike.
    shown = {i: o for i, o in offers.items() if not _hidden_from(user, o.status)}

    def card(record_id: uuid.UUID) -> OfferCard | None:
        o = shown.get(record_id)
        if o is None or o.created_at is None:  # an offer without a version has nothing to show
            return None
        return OfferCard(
            file_name=o.file_name,
            created_by=who(o.created_by),
            created_at=o.created_at,
            client=o.client or None,
            project_name=o.project_name,
            summary=o.summary,
            start_date=o.start_date,
            end_date=o.end_date,
            phases=o.phases,
            milestones=o.milestones,
            sent_by=who(o.sent_by),
            sent_at=o.sent_at,
        )

    return [
        PreProjectListItem(
            id=r.id,
            code=r.code,
            client_name=r.client_name,
            contact_name=r.contact_name,
            account_manager=who(r.account_manager_id),
            project_manager=who(r.project_manager_id),
            project_type=r.project_type,
            size_tier=r.size_tier,
            status=r.status,
            decision_date=r.decision_date,
            offer_status=OfferStatus(shown[r.id].status) if r.id in shown else None,
            offer=card(r.id),
            offer_missing=r.id not in offers,
            made_from_offer=(o := offers.get(r.id)) is not None
            and bool(o.read_by_ai and not o.existing_record),
            project_id=r.project_id,
            updated_at=r.updated_at,
        )
        for r in records
    ]


async def waiting_offers(session: AsyncSession, user: User) -> int:
    """Offers sent to this PM that they have not accepted yet."""
    if not is_project_manager(user):
        return 0  # the others see offers too, but none waits for them
    return (
        await session.scalar(
            select(func.count(ProjectOffer.id))
            .join(PreProject, PreProject.id == ProjectOffer.pre_project_id)
            .where(access.scope(user), ProjectOffer.status == OfferStatus.SENT.value)
        )
        or 0
    )


async def list_records(
    session: AsyncSession,
    user: User,
    *,
    q: str | None,
    status: str | None,
    offer_status: OfferStatus | None = None,
    without_offer: bool = False,
    page: int,
    page_size: int,
) -> tuple[list[PreProjectListItem], int]:
    await offer_reading.fail_interrupted(session)
    conditions: list[Any] = [access.scope(user)]
    if status:
        conditions.append(PreProject.status == status)
    order: list[Any] = [PreProject.created_at.desc(), PreProject.code.desc()]
    if offer_status:
        # A status that is hidden from the PM matches nothing, so the filter tells them nothing.
        conditions.append(
            false()
            if _hidden_from(user, offer_status)
            else PreProject.id.in_(
                select(ProjectOffer.pre_project_id).where(ProjectOffer.status == offer_status.value)
            )
        )
        if offer_status in SENT_TO_PM:  # the last one sent first
            sent_at = (
                select(ProjectOfferVersion.sent_at)
                .join(ProjectOffer, _CURRENT_VERSION)
                .where(ProjectOffer.pre_project_id == PreProject.id)
                .scalar_subquery()
            )
            order.insert(0, sent_at.desc().nulls_last())
    if without_offer:
        # For the PM an offer that was not sent yet is not there, as in the answer.
        offers = select(ProjectOffer.id).where(ProjectOffer.pre_project_id == PreProject.id)
        if is_project_manager(user):
            offers = offers.where(ProjectOffer.status.in_([s.value for s in SENT_TO_PM]))
        conditions.append(~offers.exists())
    if q and q.strip():
        like = f"%{q.strip()}%"
        conditions.append(
            or_(
                PreProject.client_name.ilike(like),
                PreProject.code.ilike(like),
                PreProject.contact_name.ilike(like),
            )
        )
    total = await session.scalar(select(func.count(PreProject.id)).where(*conditions)) or 0
    rows = list(
        await session.scalars(
            select(PreProject)
            .where(*conditions)
            .order_by(*order)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    # Looking at the list is a view too: one entry, naming how many records were shown.
    record_audit(
        session, user, "pre_project.listed", "pre_project", user.id, after={"shown": len(rows)}
    )
    await session.commit()
    return await _briefs(session, user, rows), total


async def get_record(session: AsyncSession, record_id: uuid.UUID) -> PreProject:
    record = await session.get(PreProject, record_id)
    if record is None:
        raise not_found()
    return record


async def _out(session: AsyncSession, user: User, record: PreProject) -> PreProjectOut:
    brief = (await _briefs(session, user, [record]))[0]
    return PreProjectOut(
        **brief.model_dump(exclude={"offer"}),
        client_organisation_id=record.client_organisation_id,
        contact_position=record.contact_position,
        problem_statement=record.problem_statement,
        second_meeting_date=record.second_meeting_date,
        source_ref=record.source_ref,
        version=record.version,
        created_at=record.created_at,
        can_assign=access.can_assign(user),
    )


async def view_record(session: AsyncSession, user: User, record_id: uuid.UUID) -> PreProjectOut:
    """403 for anything outside the user's access, whatever the URL. Every view is logged."""
    record = await get_record(session, record_id)
    access.require_view(user, record)
    await offer_reading.fail_interrupted(session)
    record_audit(
        session, user, "pre_project.viewed", "pre_project", record.id, after={"code": record.code}
    )
    await session.commit()
    return await _out(session, user, record)


# --- writing ----------------------------------------------------------------------------------


async def _next_code(session: AsyncSession) -> str:
    last = await session.scalar(select(func.max(cast(func.substr(PreProject.code, 4), Integer))))
    return f"PP-{(last or 0) + 1:04d}"


async def _first_status(session: AsyncSession) -> str:
    statuses = await picklist(session, PicklistKey.PRE_PROJECT_STATUS)
    return statuses[0] if statuses else "New"


async def _add_record(session: AsyncSession, actor: User, **values: Any) -> PreProject:
    """The record with the next free code, and its audit entry. The caller commits."""
    for _ in range(3):
        record = PreProject(code=await _next_code(session), created_by=actor.id, **values)
        try:
            async with session.begin_nested():
                session.add(record)
                await session.flush()
        except IntegrityError:  # two records made at once: the code was taken, try the next
            continue
        record_audit(
            session,
            actor,
            "pre_project.created",
            "pre_project",
            record.id,
            after={"code": record.code, "client": record.client_name},
        )
        return record
    raise _conflict()


async def create_record(
    session: AsyncSession, actor: User, data: PreProjectCreate
) -> PreProjectOut:
    """The Manager adds a Pre-Project (Pitch will do this through the integration later)."""
    if not access.can_assign(actor):
        raise access.forbidden()
    await _check_person(session, data.account_manager_id, PRE_PROJECT_AM_ROLE, "account_manager_id")
    await _check_person(session, data.project_manager_id, PRE_PROJECT_PM_ROLE, "project_manager_id")
    await _check_value(session, PicklistKey.PRE_PROJECT_TYPE, data.project_type, "project_type")
    await _check_value(session, PicklistKey.PRE_PROJECT_SIZE, data.size_tier, "size_tier")
    status = data.status or await _first_status(session)
    await _check_value(session, PicklistKey.PRE_PROJECT_STATUS, status, "status")
    if data.client_organisation_id and (
        await session.get(Organisation, data.client_organisation_id) is None
    ):
        raise _invalid("client_organisation_id", "unknown", "Pick an existing client.")
    if data.source_ref and await session.scalar(
        select(PreProject.id).where(PreProject.source_ref == data.source_ref)
    ):
        raise AppError(409, "DUPLICATE", "This Pre-Project already exists (same Pitch id).")
    record = await _add_record(session, actor, status=status, **data.model_dump(exclude={"status"}))
    if record.project_manager_id or record.account_manager_id:
        await _notify_assignment(session, actor, record, None)
    await session.commit()
    await session.refresh(record)
    return await _out(session, actor, record)


async def _set_project_manager(
    session: AsyncSession,
    actor: User,
    record: PreProject,
    user_id: uuid.UUID | None,
    *,
    sending: bool = False,
) -> None:
    """Assign the PM: audit log and notifications (not committed)."""
    old_pm = record.project_manager_id
    if user_id == old_pm:
        return
    record.project_manager_id = user_id
    am = _plain(record.account_manager_id)
    record_audit(
        session,
        actor,
        "pre_project.pm_assigned",
        "pre_project",
        record.id,
        before={"project_manager_id": _plain(old_pm), "account_manager_id": am},
        after={"project_manager_id": _plain(user_id), "account_manager_id": am},
    )
    await _notify_assignment(session, actor, record, old_pm, tell_pm=not sending)


async def _notify_assignment(
    session: AsyncSession,
    actor: User,
    record: PreProject,
    old_pm: uuid.UUID | None,
    *,
    tell_pm: bool = True,
) -> None:
    """The AM and the PM hear when the PM is assigned or changed (CR 1, point 4); a PM who was
    taken off the record is told as well. A PM who is sent the offer hears that instead."""
    people = [record.account_manager_id]
    if tell_pm:
        people.insert(0, record.project_manager_id)
    recipients = [(i, NOTIFICATION_SETTING) for i in people if i is not None]
    if old_pm and old_pm != record.project_manager_id:
        recipients.append((old_pm, NOTIFICATION_SETTING))
    if recipients:
        await notify(
            session,
            actor,
            "pre_project.assigned",
            entity_type="pre_project",
            entity_id=record.id,
            project_id=None,
            params={"code": record.code, "client": record.client_name},
            recipients=recipients,
        )


async def update_record(
    session: AsyncSession, actor: User, record_id: uuid.UUID, data: PreProjectUpdate
) -> PreProjectOut:
    """The details are locked. Only the PM is still assigned, by the Manager."""
    record = await get_record(session, record_id)
    access.require_view(actor, record)
    if not access.can_assign(actor):
        raise access.forbidden()
    # The offer is held first, as when it is sent, so the two can not cross.
    offer = await _offer_of(session, pre_project_id=record.id, lock=True)
    await session.refresh(record, with_for_update=True)
    if data.version != record.version:
        raise _conflict()
    if data.project_manager_id != record.project_manager_id:
        if offer is not None and offer.status == OfferStatus.SENT.value:
            raise AppError(
                409,
                "OFFER_SENT",
                "The offer was already sent to the Project Manager, who has to accept it. The "
                "Project Manager can't be changed now.",
            )
        await _check_person(
            session, data.project_manager_id, PRE_PROJECT_PM_ROLE, "project_manager_id"
        )
        await _set_project_manager(session, actor, record, data.project_manager_id)
    await _commit(session)
    await session.refresh(record)
    return await _out(session, actor, record)


# --- the Project Offer ------------------------------------------------------------------------


async def _offer_of(
    session: AsyncSession,
    *,
    pre_project_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    lock: bool = False,
) -> ProjectOffer | None:
    """With `lock` the row is held until the commit, so two people acting at the same moment are
    handled one after the other and the second one sees what the first one did."""
    where = (
        ProjectOffer.pre_project_id == pre_project_id
        if pre_project_id is not None
        else ProjectOffer.project_id == project_id
    )
    query = select(ProjectOffer).where(where)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return await session.scalar(query)


async def _versions(session: AsyncSession, offer: ProjectOffer) -> list[ProjectOfferVersion]:
    return list(
        await session.scalars(
            select(ProjectOfferVersion)
            .where(ProjectOfferVersion.offer_id == offer.id)
            .order_by(ProjectOfferVersion.number.desc())
        )
    )


def _has_plan(plan: dict[str, Any] | None) -> bool:
    return bool(plan and (plan.get("phases") or plan.get("milestones")))


def _reading_out(version: ProjectOfferVersion) -> OfferReadingOut | None:
    facts = offer_reading.facts(version)
    if not facts:
        return None
    failure = facts.get("failure")
    return OfferReadingOut(
        page_count=facts.get("page_count"),
        pages_without_text=facts.get("pages_without_text") or [],
        failure=failure,
        message=ai_extract.failure_message(failure) if failure else None,
        client=(version.extraction or {}).get("client"),
    )


def _other_client(version: ProjectOfferVersion | None, draft: OfferDraft) -> list[OfferIssue]:
    """The Pre-Project had its client before the offer came; a different name in the offer is
    shown and not taken over."""
    if version is None or not offer_reading.facts(version).get(offer_reading.EXISTING_RECORD):
        return []
    read = ((version.extraction or {}).get("client") or "").strip()
    if not read or read.casefold() == (draft.client or "").strip().casefold():
        return []
    return [
        OfferIssue(
            field="client",
            issue="client_differs",
            message=f"The offer names the client “{read}”. The client of this Pre-Project was "
            "kept.",
        )
    ]


async def offer_out(
    session: AsyncSession, offer: ProjectOffer, *, can_send: bool = False, can_accept: bool = False
) -> OfferOut:
    versions = await _versions(session, offer)
    newest = versions[0] if versions else None
    content = newest.form if newest else None
    unfinished = offer.status in UNFINISHED
    draft = OfferDraft.model_validate(content) if content and unfinished else None
    issues = offer_editing.issues(draft) if draft else []
    form = OfferForm.model_validate(content) if content and not unfinished else None
    shown: set[uuid.UUID | None] = {
        i for v in versions for i in (v.created_by, v.edited_by, v.sent_by)
    }
    people = await _users(session, shown.union(form.team if form else []))

    def author(user_id: uuid.UUID) -> PersonBrief:
        user = people.get(user_id)
        return _person(user) if user else PersonBrief(id=user_id, name="", email="")

    return OfferOut(
        id=offer.id,
        pre_project_id=offer.pre_project_id,
        project_id=offer.project_id,
        status=OfferStatus(offer.status),
        current_version=offer.current_version,
        version=offer.version,
        versions=[
            OfferVersionOut(
                id=v.id,
                number=v.number,
                source=OfferSource(v.source),
                file_name=v.file_name,
                size_bytes=v.size_bytes,
                created_by=author(v.created_by),
                created_at=v.created_at,
                edited_by=author(v.edited_by) if v.edited_by else None,
                edited_at=v.edited_at,
                sent_by=author(v.sent_by) if v.sent_by else None,
                sent_at=v.sent_at,
                has_phases=_has_plan(v.form) or _has_plan(v.extraction),
            )
            for v in versions
        ],
        form=form,
        draft=draft,
        reading=_reading_out(newest) if newest else None,
        send_check=OfferSendCheck(
            ready=not issues,
            issues=issues,
            warnings=_other_client(newest, draft) + offer_editing.warnings(draft),
        )
        if draft
        else None,
        can_edit=can_send and offer.status == OfferStatus.DRAFT.value,
        team=[_person(people[i]) for i in form.team if i in people] if form else [],
        can_send=can_send
        and (offer.status == OfferStatus.LOCKED.value or (draft is not None and not issues)),
        can_accept=can_accept and offer.status == OfferStatus.SENT.value,
        updated_at=offer.updated_at,
    )


async def _on_existing_record(session: AsyncSession, offer: ProjectOffer) -> bool:
    newest = (await _versions(session, offer))[0]
    return bool(offer_reading.facts(newest).get(offer_reading.EXISTING_RECORD))


async def _state(session: AsyncSession, user: User, record: PreProject) -> OfferState:
    offer = await _offer_of(session, pre_project_id=record.id)
    can_add = access.can_add_offer(user, record)
    if offer is None:
        return OfferState(offer=None, can_add=can_add, missing=True)
    await session.refresh(offer)
    if _hidden_from(user, offer.status):
        return OfferState(offer=None, can_add=False, missing=False, not_sent=True)
    shown = await offer_out(
        session,
        offer,
        can_send=can_add,
        can_accept=access.can_accept_offer(user, record),
    )
    await _add_assignment(session, user, record, shown)
    if shown.can_accept:
        shown.accept_issues = await _accept_issues(session, user, record, offer, shown.form)
        shown.can_accept = not shown.accept_issues
    again = offer.status == OfferStatus.FAILED.value and await _on_existing_record(session, offer)
    return OfferState(
        offer=shown,
        can_add=can_add and (offer.status == OfferStatus.INCOMPLETE.value or again),
        missing=False,
    )


def _client_issue(client: Organisation) -> OfferIssue | None:
    if client.archived_at is None and client.type == OrganisationType.CLIENT.value:
        return None
    return OfferIssue(
        field="client_organisation_id",
        issue="unknown_client",
        message=f"“{client.name}” is not an active client any more. Select another one.",
    )


async def _suggested_pm(session: AsyncSession, client: Organisation | None) -> PersonBrief | None:
    """CR 1 suggests who “leads the most similar projects”. What the data says for certain is who
    leads the most projects of this client; with nobody, or a tie, nobody is suggested."""
    if client is None:
        return None
    led = func.count(ProjectMember.id)
    rows = (
        await session.execute(
            select(User, led)
            .join(ProjectMember, ProjectMember.user_id == User.id)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(
                Project.client_organisation_id == client.id,
                ProjectMember.project_role == ProjectRole.PROJECT_LEAD.value,
                User.is_active.is_(True),
                User.global_role == PRE_PROJECT_PM_ROLE.value,
            )
            .group_by(User.id)
            .order_by(led.desc())
            .limit(2)
        )
    ).all()
    if not rows or (len(rows) == 2 and rows[0][1] == rows[1][1]):
        return None
    return _person(rows[0][0])


async def _add_assignment(
    session: AsyncSession, user: User, record: PreProject, offer: OfferOut
) -> None:
    """The client and the Account Manager, and for a draft what does not fit between them. Only
    reported: who follows a client is changed on the client, by whoever may do that."""
    client = (
        await session.get(Organisation, record.client_organisation_id)
        if record.client_organisation_id
        else None
    )
    manager = (
        await session.get(User, record.account_manager_id) if record.account_manager_id else None
    )
    offer.assignment = OfferAssignment(
        client_organisation=OrganisationBrief(id=client.id, name=client.name) if client else None,
        account_manager=_person(manager) if manager else None,
    )
    if record.project_manager_id:
        pm = await session.get(User, record.project_manager_id)
        offer.assignment.project_manager = _person(pm) if pm else None
    elif offer.status in SENDABLE and access.can_add_offer(user, record):
        offer.assignment.suggested_project_manager = await _suggested_pm(
            session, client or await _client_named(session, record.client_name)
        )
    if offer.draft is None or offer.send_check is None:
        return
    assigned = (await organisations.account_managers(session, [client.id])) if client else {}
    active = {p.id for p in await _people_with_role(session, PRE_PROJECT_AM_ROLE)}
    of_client = [p for p in (assigned.get(client.id, []) if client else []) if p.id in active]
    offer.assignment.client_account_managers = of_client
    offer.assignment.can_assign_account_manager = offer.can_edit and access.can_assign(user)
    if manager is None and len(of_client) == 1:
        offer.assignment.suggested_account_manager = of_client[0]

    def warn(field: str, issue: str, message: str) -> None:
        assert offer.send_check is not None
        offer.send_check.warnings.append(OfferIssue(field=field, issue=issue, message=message))

    if client is None:
        if offer.draft.client and (same := await _client_named(session, offer.draft.client)):
            archived = same.archived_at is not None
            warn(
                "client_organisation_id",
                "client_archived" if archived else "client_exists",
                f"The client “{same.name}” is archived. The project can’t be created for it."
                if archived
                else f"There is a client “{same.name}” already. Accepting the offer uses it; "
                "select it to check its Account Manager.",
            )
    elif issue := _client_issue(client):
        offer.send_check.ready = offer.can_send = False
        offer.send_check.issues.append(issue)
    if manager is None:
        warn(
            "account_manager_id",
            "no_account_manager",
            "This client has several Account Managers. A Manager has to choose one."
            if len(of_client) > 1
            else "No Account Manager is assigned. A Manager can choose one.",
        )
    elif manager.id not in active:
        warn(
            "account_manager_id",
            "inactive_account_manager",
            f"{manager.name} is not an active Account Manager any more. A Manager can choose "
            "another one.",
        )
    elif client is not None and manager.id not in {p.id for p in of_client}:
        offer.send_check.warnings.append(_not_their_client(manager, client))


def _not_their_client(manager: User, client: Organisation) -> OfferIssue:
    return OfferIssue(
        field="account_manager_id",
        issue="not_their_client",
        message=f"{manager.name} is not an Account Manager of “{client.name}” and will not see the "
        "project. This is changed on the client.",
    )


async def view_offer(
    session: AsyncSession, user: User, record_id: uuid.UUID, *, poll: bool = False
) -> OfferState:
    """Every view is logged. `poll`: the page asks by itself whether AI has finished, which is not a
    view while there is nothing to see. An answer with the content is logged whoever asks."""
    record = await get_record(session, record_id)
    access.require_view(user, record)
    await offer_reading.fail_interrupted(session)
    state = await _state(session, user, record)
    if state.offer is not None:
        if not (poll and state.offer.status in (OfferStatus.READING, OfferStatus.FAILED)):
            record_audit(
                session,
                user,
                "offer.viewed",
                "offer",
                state.offer.id,
                after={"pre_project": record.code},
            )
        await session.commit()
    return state


async def _writable_offer(
    session: AsyncSession,
    actor: User,
    *,
    record: PreProject | None = None,
    project: Project | None = None,
    version: int | None,
) -> ProjectOffer:
    """The offer to write to: a new one when there is none yet, or one from before the lock that
    has to be completed. Every other offer is locked, for every role."""
    offer = await _offer_of(
        session,
        pre_project_id=record.id if record else None,
        project_id=project.id if project else None,
        lock=True,
    )
    if offer is None:
        offer = ProjectOffer(
            pre_project_id=record.id if record else None,
            project_id=project.id if project else None,
            status=OfferStatus.LOCKED.value,
            created_by=actor.id,
        )
        session.add(offer)
        try:
            await session.flush()
        except IntegrityError:  # someone else added the offer at the same moment
            await session.rollback()
            raise _conflict() from None
        return offer
    if offer.status != OfferStatus.INCOMPLETE.value:
        raise _locked()
    if version is not None and version != offer.version:
        raise _conflict()
    return offer


async def _lock_new_version(
    session: AsyncSession,
    actor: User,
    offer: ProjectOffer,
    *,
    form: OfferForm | None = None,
    file: tuple[str, str, int] | None = None,
    extraction: OfferForm | None = None,
) -> ProjectOfferVersion:
    """Save the content as the next version and lock the offer. Older versions stay."""
    number = offer.current_version + 1
    version = ProjectOfferVersion(
        offer_id=offer.id,
        number=number,
        source=(OfferSource.UPLOADED if file else OfferSource.CREATED).value,
        # Without the empty fields: a backend from before CR 1 refuses fields it does not know.
        form=form.model_dump(mode="json", exclude_defaults=True) if form else None,
        extraction=extraction.model_dump(mode="json", exclude_defaults=True)
        if extraction
        else None,
        created_by=actor.id,
    )
    if file:
        version.file_name, version.storage_key, version.size_bytes = file
        version.content_type = content_type_for(file[0])
    session.add(version)
    offer.current_version = number
    offer.status = OfferStatus.LOCKED.value
    await session.flush()
    return version


async def _check_code_is_free(session: AsyncSession, code: str, offer: ProjectOffer) -> None:
    """The project is created with this code later, so it must be free now."""
    if await project_service.code_taken(session, code, offer_id=offer.id):
        raise AppError(
            409,
            "DUPLICATE_CODE",
            f"The project code {code} is already used by a project or another offer.",
            [{"field": "project_code", "issue": "duplicate", "message": "Already used."}],
        )


async def _check_team(session: AsyncSession, ids: list[uuid.UUID]) -> None:
    if len(await _team_candidates(session, ids)) != len(set(ids)):
        raise _invalid("team", "unknown_user", "Pick active people who can work on projects.")


async def save_offer(
    session: AsyncSession,
    actor: User,
    record_id: uuid.UUID,
    data: OfferInput,
    version: int | None,
    upload: UploadFile | None = None,
) -> OfferState:
    """Save and lock: the completed form, and with `upload` the file it was made from."""
    record = await get_record(session, record_id)
    access.require_add_offer(actor, record)
    if upload is not None:
        _check_file_type(upload)
    offer = await _writable_offer(session, actor, record=record, version=version)
    await _check_code_is_free(session, data.project_code, offer)
    await _check_team(session, data.team)
    # Stored last: a refused form leaves no file behind.
    file, found = await _store_offer_file(upload, record.client_name)
    saved = await _lock_new_version(
        session,
        actor,
        offer,
        form=OfferForm(client=record.client_name, **data.model_dump()),
        file=file,
        extraction=found,
    )
    record_audit(
        session,
        actor,
        "offer.uploaded" if file else "offer.created",
        "offer",
        offer.id,
        after={"pre_project": record.code, "version": saved.number, "file": saved.file_name},
    )
    await _commit(session)
    return await _state(session, actor, record)


def _unknown_client(file_name: str) -> str:
    return PurePath(file_name).stem[:200]


def _locked() -> AppError:
    return AppError(
        409,
        "OFFER_LOCKED",
        "This offer can't be changed. Changes to scope or dates go through a change request.",
    )


async def edit_offer(
    session: AsyncSession, actor: User, record_id: uuid.UUID, data: OfferEdit
) -> OfferState:
    """Save an edit of the draft in `form`. The file and what AI read (`extraction`) stay as they
    are, and so does the version number: a version is one uploaded or written offer."""
    record = await get_record(session, record_id)
    access.require_add_offer(actor, record)
    offer = await _offer_of(session, pre_project_id=record.id, lock=True)
    if offer is None:
        raise _offer_not_found()
    if offer.status in (OfferStatus.READING, OfferStatus.FAILED):
        raise AppError(409, "OFFER_NOT_READ", "This offer can be edited once AI has read it.")
    if offer.status != OfferStatus.DRAFT.value:
        raise _locked()
    if data.version != offer.version:
        raise _conflict()
    await session.refresh(record, with_for_update=True)
    version = (await _versions(session, offer))[0]
    old = OfferDraft.model_validate(version.form or {})
    new = offer_editing.apply(old, data)
    assigned = await _assign(session, actor, record, data)
    before, after = old.model_dump(mode="json"), new.model_dump(mode="json")
    changed = [name for name in after if after[name] != before[name]]
    now = datetime.now(UTC)
    if changed or assigned:
        offer.updated_at = now  # also counts `offer.version` up, which stops a parallel edit
    if changed:
        version.form = after
        version.edited_by, version.edited_at = actor.id, now
        if "client" in changed:  # the list and the header show the client of the offer
            existing = offer_reading.facts(version).get(offer_reading.EXISTING_RECORD)
            record.client_name = new.client or (
                record.client_name
                if existing
                else _unknown_client(version.file_name or record.code)
            )
        record_audit(
            session,
            actor,
            "offer.edited",
            "offer",
            offer.id,
            before={name: before[name] for name in changed},
            after={name: after[name] for name in changed},
        )
    await _commit(session)
    return await _state(session, actor, record)


async def _assign(session: AsyncSession, actor: User, record: PreProject, data: OfferEdit) -> bool:
    """Select the client and the Account Manager on the record. The client's own Account Managers
    and everybody's access stay as they are."""
    fields = ("client_organisation_id", "account_manager_id")
    changes = {
        name: getattr(data, name)
        for name in fields
        if name in data.model_fields_set and getattr(data, name) != getattr(record, name)
    }
    if not changes:
        return False
    if "client_organisation_id" in changes:
        if not can(actor, Action.ORGANISATION_VIEW):
            raise AppError(403, "FORBIDDEN", "You can't select a client.")
        if data.client_organisation_id:
            await project_service.check_client_organisation(session, data.client_organisation_id)
    if "account_manager_id" in changes:
        if not access.can_assign(actor):
            raise AppError(403, "FORBIDDEN", "Only a Manager can change the Account Manager.")
        await _check_person(
            session, data.account_manager_id, PRE_PROJECT_AM_ROLE, "account_manager_id"
        )
    before = {name: _plain(getattr(record, name)) for name in changes}
    for name, value in changes.items():
        setattr(record, name, value)
    record_audit(
        session,
        actor,
        "pre_project.assignment_changed",
        "pre_project",
        record.id,
        before=before,
        after={name: _plain(value) for name, value in changes.items()},
    )
    return True


@dataclass
class _Pdf:
    """An uploaded offer in the storage. Discarded unless a version `keeps` it."""

    name: str
    key: str
    size: int
    facts: dict[str, Any]
    kept: bool = False

    def version(self, offer: ProjectOffer, actor: User, **facts: Any) -> ProjectOfferVersion:
        """The next version, to be read by AI. Older ones stay."""
        self.kept = True
        offer.current_version += 1
        offer.status = OfferStatus.READING.value
        return ProjectOfferVersion(
            offer_id=offer.id,
            number=offer.current_version,
            source=OfferSource.UPLOADED.value,
            file_name=self.name,
            storage_key=self.key,
            content_type=content_type_for(self.name),
            size_bytes=self.size,
            extraction={offer_reading.READING: self.facts | facts},
            created_by=actor.id,
        )

    def read_again(self, offer: ProjectOffer, version: ProjectOfferVersion) -> None:
        """The same file after a failure: the version keeps its own copy, unless that was lost."""
        existing = offer_reading.EXISTING_RECORD
        old = {k: v for k, v in offer_reading.facts(version).items() if k == existing}
        offer.status = OfferStatus.READING.value
        version.extraction = {offer_reading.READING: self.facts | old}
        if not storage.path_for(version.storage_key or "").is_file():
            version.storage_key, self.kept = self.key, True


@asynccontextmanager
async def _stored_pdf(upload: UploadFile) -> AsyncIterator[_Pdf]:
    """Commit inside: whatever fails before the end leaves no file behind."""
    if PurePath(upload.filename or "").suffix.lower() != ".pdf":
        raise AppError(415, "UNSUPPORTED_FILE_TYPE", "Upload the offer as a PDF.")
    name, key, size = await store_upload(upload)
    try:
        content = await asyncio.to_thread(storage.path_for(key).read_bytes)
        digest = hashlib.sha256(content).hexdigest()
        pages = await ai_extract.page_count(content)
        pdf = _Pdf(name, key, size, {"file_sha256": digest, "page_count": pages})
        yield pdf
    except BaseException:
        storage.discard(key)
        raise
    if not pdf.kept:
        storage.discard(key)


async def _one_at_a_time(session: AsyncSession, what: str) -> None:
    """Until the commit, a second upload waits here and then finds the offer of the first."""
    lock = f"offer-upload:{what}"
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock, 0))))


# The record, whether its offer is new, and what `offer_reading.read_in_background` has to read
# (nothing for a repeated upload).
Uploaded = tuple[PreProjectOut, bool, tuple[uuid.UUID, int] | None]


async def _save_upload(
    session: AsyncSession, actor: User, record: PreProject, offer: ProjectOffer, *, again: bool
) -> None:
    await session.flush()
    record_audit(
        session,
        actor,
        "offer.uploaded",
        "offer",
        offer.id,
        after={
            "pre_project": record.code,
            "version": offer.current_version,
            "file": (await _versions(session, offer))[0].file_name,
            "status": offer.status,
            "again": again,
        },
    )


async def _uploaded(
    session: AsyncSession,
    actor: User,
    record: PreProject,
    offer: ProjectOffer,
    *,
    created: bool,
    start: bool,
) -> Uploaded:
    await session.refresh(record)
    await session.refresh(offer)
    out = await _out(session, actor, record)
    job = (offer.id, offer.version) if start else None
    # The request keeps its session until the background work is done: give the connection back.
    await session.commit()
    return out, created, job


async def create_from_offer(session: AsyncSession, actor: User, upload: UploadFile) -> Uploaded:
    """A Pre-Project from nothing but its offer.

    The same file from the same person while that offer is not sent yet is a repeated submission:
    it gives the existing record. After a failure it is read again."""
    access.require_upload_offer(actor)
    async with _stored_pdf(upload) as pdf:
        await _one_at_a_time(session, f"{actor.id}:{pdf.facts['file_sha256']}")
        await offer_reading.fail_interrupted(session)
        offer = await _same_upload(session, actor, pdf.facts["file_sha256"])
        created = offer is None
        start = offer is None or offer.status == OfferStatus.FAILED.value
        if offer is None:
            record = await _add_record(
                session,
                actor,
                status=await _first_status(session),
                # The client is known once the offer is read; until then the file name tells the
                # record apart in the list.
                client_name=_unknown_client(pdf.name),
                account_manager_id=actor.id if is_account_manager(actor) else None,
            )
            offer = await _new_offer(session, actor, record)
            session.add(pdf.version(offer, actor))
        else:
            assert offer.pre_project_id is not None  # see `_same_upload`
            record = await get_record(session, offer.pre_project_id)
            if start:
                pdf.read_again(offer, (await _versions(session, offer))[0])
        if start:
            await _save_upload(session, actor, record, offer, again=not created)
        await _commit(session)
    return await _uploaded(session, actor, record, offer, created=created, start=start)


async def upload_offer_file(
    session: AsyncSession, actor: User, record_id: uuid.UUID, upload: UploadFile
) -> Uploaded:
    """The offer of a Pre-Project that is there already (made by hand or by Borek Pitch). Only the
    offer is added: the record keeps its client, people, details and documents.

    The same file while that offer is not sent is a repeated submission, whoever repeats it. After
    a failure the same file is read again, and another one becomes the next version. Any other
    offer is never replaced."""
    record = await get_record(session, record_id)
    access.require_add_offer(actor, record)
    async with _stored_pdf(upload) as pdf:
        await _one_at_a_time(session, str(record.id))
        await offer_reading.fail_interrupted(session)
        offer = await _offer_of(session, pre_project_id=record.id, lock=True)
        created = offer is None
        start = offer is None or offer.status == OfferStatus.FAILED.value
        if offer is None:
            offer = await _new_offer(session, actor, record)
            session.add(pdf.version(offer, actor, **{offer_reading.EXISTING_RECORD: True}))
        elif offer.status not in UNFINISHED:
            raise _has_offer() if offer.status == OfferStatus.INCOMPLETE.value else _locked()
        else:
            version = (await _versions(session, offer))[0]
            facts = offer_reading.facts(version)
            if facts.get("file_sha256") == pdf.facts["file_sha256"]:
                if start:
                    pdf.read_again(offer, version)
            elif start and facts.get(offer_reading.EXISTING_RECORD):
                session.add(pdf.version(offer, actor, **{offer_reading.EXISTING_RECORD: True}))
            else:
                raise _has_offer()
        if start:
            await _save_upload(session, actor, record, offer, again=not created)
        await _commit(session)
    return await _uploaded(session, actor, record, offer, created=created, start=start)


def _has_offer() -> AppError:
    return AppError(409, "OFFER_EXISTS", "This Pre-Project has an offer already.")


async def _new_offer(session: AsyncSession, actor: User, record: PreProject) -> ProjectOffer:
    offer = ProjectOffer(
        pre_project_id=record.id,
        status=OfferStatus.READING.value,
        current_version=0,
        created_by=actor.id,
    )
    session.add(offer)
    try:
        await session.flush()
    except IntegrityError:  # an offer was saved with the form at the same moment
        await session.rollback()
        raise _conflict() from None
    return offer


async def _same_upload(session: AsyncSession, actor: User, digest: str) -> ProjectOffer | None:
    return await session.scalar(
        select(ProjectOffer)
        .join(ProjectOfferVersion, ProjectOfferVersion.offer_id == ProjectOffer.id)
        .where(
            ProjectOffer.created_by == actor.id,
            ProjectOffer.pre_project_id.is_not(None),
            ProjectOffer.status.in_([s.value for s in UNFINISHED]),
            ProjectOfferVersion.number == ProjectOffer.current_version,
            ProjectOfferVersion.extraction[offer_reading.READING]["file_sha256"].astext == digest,
        )
        .order_by(ProjectOffer.created_at.desc())
        .limit(1)
        .with_for_update(of=ProjectOffer)
        .execution_options(populate_existing=True)
    )


def _check_file_type(upload: UploadFile) -> None:
    if PurePath(upload.filename or "").suffix.lower() not in OFFER_EXTENSIONS:
        raise AppError(415, "UNSUPPORTED_FILE_TYPE", "Upload a PDF or a Word file.")


async def _store_offer_file(
    upload: UploadFile | None, client: str
) -> tuple[tuple[str, str, int] | None, OfferForm | None]:
    if upload is None:
        return None, None
    file = await store_upload(upload)
    content = storage.path_for(file[1]).read_bytes()
    return file, extract.parse(extract.lines_of(file[0], content), client=client)


async def read_file(
    session: AsyncSession, actor: User, record_id: uuid.UUID, upload: UploadFile, max_mb: int
) -> OfferPlan:
    record = await get_record(session, record_id)
    access.require_add_offer(actor, record)
    return await _found_in(upload, max_mb)


async def read_project_file(
    session: AsyncSession, actor: User, project_id: uuid.UUID, upload: UploadFile, max_mb: int
) -> OfferPlan:
    project = await project_access.get_project(session, project_id)
    await project_access.require_upload(session, actor, project)
    return await _found_in(upload, max_mb)


async def _found_in(upload: UploadFile, max_mb: int) -> OfferPlan:
    """The phases and milestones found in a file, for the form. Nothing is saved."""
    _check_file_type(upload)
    data = await upload.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise AppError(413, "FILE_TOO_LARGE", f"Files can be at most {max_mb} MB.")
    found = extract.parse(extract.lines_of(upload.filename or "", data))
    return OfferPlan(
        phases=found.phases if found else [], milestones=found.milestones if found else []
    )


async def project_offer(session: AsyncSession, user: User, project_id: uuid.UUID) -> OfferState:
    """The Project Offer area of a delivery project (view; upload while there is none)."""
    project = await project_access.get_project(session, project_id)
    await project_access.require_view(session, user, project)
    offer = await _offer_of(session, project_id=project.id)
    if offer is None:
        return OfferState(
            offer=None,
            can_add=await project_access.can_upload(session, user, project),
            missing=project.project_type == ProjectType.EXTERNAL.value,
        )
    record_audit(
        session,
        user,
        "offer.viewed",
        "offer",
        offer.id,
        project_id=project.id,
        after={"project": project.code},
    )
    await session.commit()
    return OfferState(offer=await offer_out(session, offer), can_add=False, missing=False)


async def save_project_offer(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    data: ProjectOfferInput,
    upload: UploadFile | None = None,
) -> OfferState:
    """Save and lock the offer of a project that exists already. The project stays as it is; its
    name, code, client and team are copied into the offer."""
    project = await project_access.get_project(session, project_id)
    await project_access.require_upload(session, actor, project)
    if upload is not None:
        _check_file_type(upload)
    offer = await _writable_offer(session, actor, project=project, version=None)
    client = (
        await session.get(Organisation, project.client_organisation_id)
        if project.client_organisation_id
        else None
    )
    client_name = client.name if client else ""
    team = await session.scalars(
        select(ProjectMember.user_id)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project.id, works_on_tasks_condition())
        .order_by(User.name, User.email)
        .limit(MAX_TEAM)
    )
    form = OfferForm(
        client=client_name,
        project_name=project.name,
        project_code=project.code,
        team=list(team),
        **data.model_dump(),
    )
    file, found = await _store_offer_file(upload, client_name)
    saved = await _lock_new_version(session, actor, offer, form=form, file=file, extraction=found)
    record_audit(
        session,
        actor,
        "offer.uploaded" if file else "offer.created",
        "offer",
        offer.id,
        project_id=project.id,
        after={"project": project.code, "version": saved.number, "file": saved.file_name},
    )
    await _commit(session)
    return await project_offer(session, actor, project.id)


async def _step(
    session: AsyncSession,
    actor: User,
    record: PreProject,
    offer: ProjectOffer,
    status: OfferStatus,
    recipients: list[uuid.UUID | None],
    audited: dict[str, str] | None = None,
    told: dict[str, str] | None = None,
    **params: str,
) -> None:
    """Move the offer to its next status: audit log and notifications (not committed). `params` go
    to both, `audited` and `told` only to one of them."""
    before, offer.status = offer.status, status.value
    record_audit(
        session,
        actor,
        "offer.status_changed",
        "offer",
        offer.id,
        before={"status": before},
        after={"status": status.value} | (audited or {}) | params,
    )
    # Linked to the Pre-Project and without a project: the Account Manager of a Pre-Project does
    # not always follow the client's projects, and would then never see the notification.
    await notify(
        session,
        actor,
        f"offer.{status.value}",
        entity_type="pre_project",
        entity_id=record.id,
        project_id=None,
        params={"code": record.code, "client": record.client_name} | params | (told or {}),
        recipients=[(i, NOTIFICATION_SETTING) for i in recipients if i is not None],
    )


async def send_offer(
    session: AsyncSession, actor: User, record_id: uuid.UUID, data: OfferSend
) -> OfferState:
    """Draft or locked → sent: from now on the chosen PM sees the offer and nobody edits it. All of
    it is one transaction, and the locks are those of `edit_offer` and `update_record`: whoever
    comes second finds the offer as the first one left it."""
    record = await get_record(session, record_id)
    access.require_add_offer(actor, record)
    offer = await _offer_of(session, pre_project_id=record.id, lock=True)
    if offer is None:
        raise _offer_not_found()
    if offer.status not in SENDABLE:
        raise AppError(
            409,
            "OFFER_STATUS",
            "The offer was already sent."
            if offer.status in SENT_TO_PM
            else "This offer can't be sent yet.",
        )
    if data.version != offer.version:
        raise _conflict()
    await session.refresh(record, with_for_update=True)
    version = (await _versions(session, offer))[0]
    if offer.status == OfferStatus.DRAFT.value:
        await _require_ready(session, record, version)
    pm_id = data.project_manager_id or record.project_manager_id
    if pm_id is None:
        raise AppError(409, "NO_PROJECT_MANAGER", "Choose the Project Manager who gets the offer.")
    await _check_person(session, pm_id, PRE_PROJECT_PM_ROLE, "project_manager_id")
    await _set_project_manager(session, actor, record, pm_id, sending=True)
    version.sent_by, version.sent_at = actor.id, datetime.now(UTC)
    await _step(
        session,
        actor,
        record,
        offer,
        OfferStatus.SENT,
        [pm_id],
        audited={"project_manager_id": str(pm_id)},
    )
    await _commit(session)
    return await _state(session, actor, record)


def _refuse_unready(issues: list[OfferIssue]) -> None:
    if issues:
        raise AppError(
            422,
            "OFFER_NOT_READY",
            "The offer is not complete yet.",
            [i.model_dump() for i in issues],
        )


async def _require_ready(
    session: AsyncSession, record: PreProject, version: ProjectOfferVersion
) -> None:
    """The blocking part of `send_check`, once more with the offer held."""
    issues = offer_editing.issues(OfferDraft.model_validate(version.form or {}))
    if record.client_organisation_id:
        client = await session.get(Organisation, record.client_organisation_id)
        issue = _client_issue(client) if client else None
        issues += [issue] if issue else []
    _refuse_unready(issues)
    OfferForm.model_validate(version.form)  # what it is read as from now on


async def _sent_offer(
    session: AsyncSession, actor: User, record: PreProject, version: int
) -> ProjectOffer:
    """The offer the PM accepts, its row held so that a second click waits."""
    access.require_accept_offer(actor, record)
    offer = await _offer_of(session, pre_project_id=record.id, lock=True)
    # Again with the offer held: it may just have been sent to another PM.
    await session.refresh(record, with_for_update=True)
    access.require_accept_offer(actor, record)
    if offer is not None and offer.status == OfferStatus.ACCEPTED.value:
        raise AppError(409, "ALREADY_CREATED", "The project was already created from this offer.")
    if offer is None or offer.status != OfferStatus.SENT.value:
        raise AppError(409, "OFFER_NOT_SENT", "There is no offer to accept.")
    if version != offer.version:
        raise _conflict()
    return offer


async def get_version(
    session: AsyncSession, user: User, offer_id: uuid.UUID, number: int, *, action: str
) -> tuple[ProjectOffer, ProjectOfferVersion, PreProject | None, Project | None]:
    """A version of an offer for reading (download, PDF): same access as the offer; logged."""
    offer = await session.get(ProjectOffer, offer_id)
    if offer is None:
        raise _offer_not_found()
    record, project = await authorize_offer(session, user, offer)
    version = await session.scalar(
        select(ProjectOfferVersion).where(
            ProjectOfferVersion.offer_id == offer.id, ProjectOfferVersion.number == number
        )
    )
    if version is None:
        raise _offer_not_found()
    record_audit(
        session,
        user,
        action,
        "offer",
        offer.id,
        project_id=offer.project_id,
        after={"version": number, "file": version.file_name},
    )
    await session.commit()
    return offer, version, record, project


async def authorize_offer(
    session: AsyncSession, user: User, offer: ProjectOffer
) -> tuple[PreProject | None, Project | None]:
    """Who may read an offer: while it sits on a Pre-Project, that record's rules (the PM once it
    was sent); once there is a delivery project, the project's (Manager, its lead PM, the client's
    AM), and still every Account Manager when it came from a Pre-Project: the offer, not the
    project."""
    record = await session.get(PreProject, offer.pre_project_id) if offer.pre_project_id else None
    if offer.project_id is not None:
        project = await project_access.get_project(session, offer.project_id)
        if not (record and is_account_manager(user) and access.can_view(user, record)):
            await project_access.require_view(session, user, project)
        return record, project
    assert record is not None
    access.require_view(user, record)
    if _hidden_from(user, offer.status):
        raise access.forbidden()
    return record, None


# --- the PM accepts: the project is created -----------------------------------------------------

# Between saving an offer and accepting it someone in it can be deactivated. The offer is locked, so
# the message says what to do instead.
_OUTDATED = (
    "The project cannot be created from this offer: a team member or the client is no longer "
    "active. An Administrator has to activate them again."
)


async def _client_named(session: AsyncSession, name: str) -> Organisation | None:
    """The client with exactly this name (upper and lower case do not matter)."""
    return await session.scalar(
        select(Organisation)
        .where(
            func.lower(Organisation.name) == name.strip().lower(),
            Organisation.type == OrganisationType.CLIENT.value,
        )
        .order_by(Organisation.created_at, Organisation.id)  # the oldest, always the same
        .limit(1)
    )


async def _client_of(session: AsyncSession, actor: User, record: PreProject) -> uuid.UUID:
    """A Pre-Project is a client deal. An existing client of the same name is reused; otherwise
    the client is made together with the project and gets the record's Account Manager, who could
    not open the new project otherwise."""
    if record.client_organisation_id is not None:
        return record.client_organisation_id
    existing = await _client_named(session, record.client_name)
    if existing is not None:
        return existing.id
    followers = await session.scalars(
        select(User.id).where(
            User.id == record.account_manager_id,
            User.is_active.is_(True),
            account_manager_condition(),
        )
    )
    made = await organisations.insert_organisation(
        session,
        actor,
        OrganisationCreate(name=record.client_name, account_manager_ids=list(followers)),
    )
    return made.id


async def _access_conflict(session: AsyncSession, record: PreProject) -> list[OfferIssue]:
    """An existing client keeps its own Account Managers; when the record's is not one of them,
    the PM is told (nobody gets access by accepting an offer)."""
    if not record.account_manager_id or not record.client_organisation_id:
        return []
    manager = await session.get(User, record.account_manager_id)
    client = await session.get(Organisation, record.client_organisation_id)
    if manager is None or client is None:
        return []
    followers = (await organisations.account_managers(session, [client.id]))[client.id]
    if any(p.id == manager.id for p in followers):
        return []
    return [_not_their_client(manager, client)]


def _as_draft(form: OfferForm) -> OfferDraft:
    """To check a sent offer once more with the rules of `send_check`."""
    return OfferDraft.model_validate(form.model_dump(include=set(OfferDraft.model_fields)))


async def _accept_issues(
    session: AsyncSession,
    actor: User,
    record: PreProject,
    offer: ProjectOffer,
    form: OfferForm | None,
) -> list[OfferIssue]:
    """What accepting would run into now. Only for the page: `accept_offer` checks by itself."""
    if form is None:
        return []
    found = [] if form.project_code else offer_editing.issues(_as_draft(form))
    client = (
        await session.get(Organisation, record.client_organisation_id)
        if record.client_organisation_id
        else await _client_named(session, record.client_name)
    )
    if client is not None and _client_issue(client):
        found.append(
            OfferIssue(
                field="client_organisation_id",
                issue="unknown_client",
                message=f"“{client.name}” is not an active client any more. An Administrator has "
                "to activate it again.",
            )
        )
    try:
        await project_service.check_member_users(session, _members(form, actor))
    except AppError:
        found.append(
            OfferIssue(
                field="team",
                issue="unknown_user",
                message="A team member is no longer active. An Administrator has to activate them "
                "again.",
            )
        )
    if form.project_code and await project_service.code_taken(
        session, form.project_code, offer_id=offer.id
    ):
        found.append(
            OfferIssue(
                field="project_code",
                issue="duplicate",
                message=f"The project code {form.project_code} is already used.",
            )
        )
    return found


def _members(form: OfferForm, lead: User) -> list[MemberIn]:
    return [
        MemberIn(user_id=i, project_role=ProjectRole.DEVELOPER) for i in form.team if i != lead.id
    ]


async def _plan_of(
    session: AsyncSession, record: PreProject, offer: ProjectOffer, form: OfferForm
) -> dict[str, Any]:
    """Code, name, description and dates of the project."""
    if form.project_code:  # written with the form, which has no dates or text of the project
        days = [d for p in form.phases for d in (p.start_date, p.end_date)]
        days += [m.due_date for m in form.milestones]
        return {
            "code": form.project_code,
            "name": form.project_name,
            "description": record.problem_statement,
            "start_date": min(days, default=None),
            "target_end_date": max(days, default=None),
        }
    return {
        "code": await project_service.free_code(
            session, form.project_name or "", offer_id=offer.id
        ),
        "name": form.project_name,
        "description": offer_editing.project_description(form),
        "start_date": form.start_date,
        "target_end_date": form.end_date,
    }


# Lost against somebody who created a project or a client at the same moment.
_TAKEN_MEANWHILE = frozenset({"DUPLICATE_CODE", "DUPLICATE_ORGANISATION"})


async def accept_offer(
    session: AsyncSession, actor: User, record_id: uuid.UUID, version: int, settings: Settings
) -> ProjectFromOfferOut:
    """The PM accepts: the project with its client, dates, phases, milestones, team and
    stakeholders is made from the offer in one transaction. When any part fails nothing is created
    and the offer stays unaccepted. The row lock in `_sent_offer` makes a second click wait and
    then get a 409."""
    for _ in range(2):
        try:
            return await _accept(session, actor, record_id, version, settings)
        except AppError as error:
            if error.code not in _TAKEN_MEANWHILE:
                raise
        # Everything was rolled back: once more, now that the other one is saved.
        await session.refresh(actor)
    return await _accept(session, actor, record_id, version, settings)


async def _accept(
    session: AsyncSession, actor: User, record_id: uuid.UUID, version: int, settings: Settings
) -> ProjectFromOfferOut:
    record = await get_record(session, record_id)
    offer = await _sent_offer(session, actor, record, version)
    saved = (await _versions(session, offer))[0]
    form = OfferForm.model_validate(saved.form)
    if not form.project_code:
        _refuse_unready(offer_editing.issues(_as_draft(form)))
    try:
        # One acceptance at a time: two offers of a new client make one client, and two projects
        # with the same first letters get different codes.
        await session.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended("offer-accept", 0)))
        )
        project, _ = await project_service.create_project(
            session,
            actor,  # leads the project
            ProjectCreate(
                **await _plan_of(session, record, offer, form),
                type=ProjectType.EXTERNAL,
                client_organisation_id=await _client_of(session, actor, record),
                members=_members(form, actor),
            ),
            settings,
            commit=False,
            offer_id=offer.id,
        )
        phase_ids: dict[str, uuid.UUID] = {}
        for phase in form.phases:
            created = await milestones.create_phase(
                session,
                actor,
                project.id,
                PhaseCreate(
                    name=phase.name,
                    description=phase.description,
                    start_date=phase.start_date,
                    end_date=phase.end_date,
                ),
                commit=False,
            )
            phase_ids[phase.name.lower()] = created.id
        for ms in form.milestones:
            await milestones.create_milestone(
                session,
                actor,
                project.id,
                MilestoneCreate(
                    name=ms.title,
                    due_date=ms.due_date,
                    phase_id=phase_ids.get(ms.phase.lower()) if ms.phase else None,
                    deliverable=ms.deliverable,
                ),
                commit=False,
            )
        for contact in form.client_contacts:  # people to know, without an account or an invitation
            await reporting.create_stakeholder(
                session,
                actor,
                project.id,
                StakeholderCreate(
                    name=contact.name, role_title=contact.role, organisation=form.client
                ),
                commit=False,
            )
        record.client_organisation_id = project.client_organisation_id
        record.project_id = project.id
        offer.project_id = project.id  # the offer moves to the project; the Pre-Project link stays
        await _step(
            session,
            actor,
            record,
            offer,
            OfferStatus.ACCEPTED,
            [saved.sent_by, record.account_manager_id, *await managers(session)],
            # Everybody gets the same notification; for this person it is "your" offer.
            told={"sent_by": str(saved.sent_by)} if saved.sent_by else None,
            project=project.code,
            name=project.name,
        )
        out = ProjectFromOfferOut(
            project_id=project.id,
            code=project.code,
            phases=len(form.phases),
            milestones=len(form.milestones),
            team=len(_members(form, actor)),
            stakeholders=len(form.client_contacts),
            warnings=await _access_conflict(session, record),
        )
        record_audit(
            session,
            actor,
            "offer.project_created",
            "offer",
            offer.id,
            project_id=project.id,
            after={"pre_project": record.code, "project": out.code}
            | out.model_dump(include={"phases", "milestones", "team", "stakeholders"}),
        )
        await session.commit()
    except (AppError, ValidationError) as error:
        await session.rollback()
        if isinstance(error, AppError) and error.code != "VALIDATION_ERROR":
            raise
        raise AppError(409, "OFFER_OUTDATED", _OUTDATED) from error
    except BaseException:
        await session.rollback()
        raise
    return out
