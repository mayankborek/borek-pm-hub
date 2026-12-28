"""Pre-Projects and their Project Offer (CR 1, CR 2).

Every rule on who sees or changes what lives in `access` (Pre-Projects) and `project_access`
(offers on delivery projects); every endpoint calls them. Everything the spec lists is written to
the audit log: views, edits, PM assignments, document access, offer create / upload / send /
download and the creation of the project.

An offer is locked the moment it is saved: `_lock_new_version` is the only place that writes its
content, and `_writable_offer` lets nobody there once an offer exists. The one exception are offers
from before the lock that hold too little to make a project from (status `incomplete`).
"""

import uuid
from pathlib import PurePath
from typing import Any

from fastapi import UploadFile
from pydantic import ValidationError
from sqlalchemy import Integer, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.auth.permissions import (
    PRE_PROJECT_AM_ROLE,
    PRE_PROJECT_PM_ROLE,
    account_manager_condition,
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
from app.organisations.schemas import OrganisationCreate, PersonBrief
from app.picklists.models import PicklistKey, PicklistValue
from app.preprojects import access, extract, project_access
from app.preprojects.models import (
    OfferSource,
    OfferStatus,
    PreProject,
    ProjectOffer,
    ProjectOfferVersion,
)
from app.preprojects.schemas import (
    MAX_TEAM,
    OfferForm,
    OfferInput,
    OfferOut,
    OfferPlan,
    OfferState,
    OfferVersionOut,
    PreProjectBrief,
    PreProjectCreate,
    PreProjectOptions,
    PreProjectOut,
    PreProjectUpdate,
    ProjectFromOfferOut,
    ProjectOfferInput,
)
from app.projects import service as project_service
from app.projects.models import Project, ProjectMember
from app.projects.schemas import MemberIn, ProjectCreate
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
    return is_project_manager(user) and status == OfferStatus.LOCKED.value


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


async def _offer_statuses(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, OfferStatus]:
    if not ids:
        return {}
    rows = await session.execute(
        select(ProjectOffer.pre_project_id, ProjectOffer.status).where(
            ProjectOffer.pre_project_id.in_(ids)
        )
    )
    return {pid: OfferStatus(status) for pid, status in rows.all() if pid is not None}


async def _briefs(
    session: AsyncSession, user: User, records: list[PreProject]
) -> list[PreProjectBrief]:
    people = await _users(
        session, {r.account_manager_id for r in records} | {r.project_manager_id for r in records}
    )
    offers = await _offer_statuses(session, [r.id for r in records])

    def who(user_id: uuid.UUID | None) -> PersonBrief | None:
        return _person(people[user_id]) if user_id in people else None

    def shown(record_id: uuid.UUID) -> OfferStatus | None:
        status = offers.get(record_id)
        return None if status is None or _hidden_from(user, status) else status

    return [
        PreProjectBrief(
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
            offer_status=shown(r.id),
            offer_missing=r.id not in offers,
            project_id=r.project_id,
            updated_at=r.updated_at,
        )
        for r in records
    ]


async def list_records(
    session: AsyncSession,
    user: User,
    *,
    q: str | None,
    status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[PreProjectBrief], int]:
    conditions: list[Any] = [access.scope(user)]
    if status:
        conditions.append(PreProject.status == status)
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
            .order_by(PreProject.created_at.desc(), PreProject.code.desc())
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
        **brief.model_dump(),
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
    record_audit(
        session, user, "pre_project.viewed", "pre_project", record.id, after={"code": record.code}
    )
    await session.commit()
    return await _out(session, user, record)


# --- writing ----------------------------------------------------------------------------------


async def _next_code(session: AsyncSession) -> str:
    last = await session.scalar(select(func.max(cast(func.substr(PreProject.code, 4), Integer))))
    return f"PP-{(last or 0) + 1:04d}"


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
    statuses = await picklist(session, PicklistKey.PRE_PROJECT_STATUS)
    status = data.status or (statuses[0] if statuses else "New")
    await _check_value(session, PicklistKey.PRE_PROJECT_STATUS, status, "status")
    if data.client_organisation_id and (
        await session.get(Organisation, data.client_organisation_id) is None
    ):
        raise _invalid("client_organisation_id", "unknown", "Pick an existing client.")
    if data.source_ref and await session.scalar(
        select(PreProject.id).where(PreProject.source_ref == data.source_ref)
    ):
        raise AppError(409, "DUPLICATE", "This Pre-Project already exists (same Pitch id).")
    record: PreProject | None = None
    actor_id = actor.id  # read now: a rollback below expires the actor
    for _ in range(3):
        candidate = PreProject(
            code=await _next_code(session),
            created_by=actor_id,
            status=status,
            **data.model_dump(exclude={"status"}),
        )
        session.add(candidate)
        try:
            await session.flush()
            record = candidate
            break
        except IntegrityError:  # two records made at once: the code was taken, try the next
            await session.rollback()
    if record is None:
        raise _conflict()
    record_audit(
        session,
        actor,
        "pre_project.created",
        "pre_project",
        record.id,
        after={"code": record.code, "client": record.client_name},
    )
    if record.project_manager_id or record.account_manager_id:
        await _notify_assignment(session, actor, record, None)
    await session.commit()
    await session.refresh(record)
    return await _out(session, actor, record)


async def _notify_assignment(
    session: AsyncSession, actor: User, record: PreProject, old_pm: uuid.UUID | None
) -> None:
    """The AM and the PM hear when the Manager assigns or changes the PM (CR 1, point 4); a PM
    who was taken off the record is told as well."""
    recipients = [
        (i, NOTIFICATION_SETTING)
        for i in (record.project_manager_id, record.account_manager_id)
        if i is not None
    ]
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
    if data.version != record.version:
        raise _conflict()
    old_pm = record.project_manager_id
    if data.project_manager_id != old_pm:
        await _check_person(
            session, data.project_manager_id, PRE_PROJECT_PM_ROLE, "project_manager_id"
        )
        record.project_manager_id = data.project_manager_id
        am = _plain(record.account_manager_id)
        record_audit(
            session,
            actor,
            "pre_project.pm_assigned",
            "pre_project",
            record.id,
            before={"project_manager_id": _plain(old_pm), "account_manager_id": am},
            after={
                "project_manager_id": _plain(record.project_manager_id),
                "account_manager_id": am,
            },
        )
        await _notify_assignment(session, actor, record, old_pm)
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


async def offer_out(
    session: AsyncSession, offer: ProjectOffer, *, can_send: bool = False, can_accept: bool = False
) -> OfferOut:
    versions = await _versions(session, offer)
    newest = versions[0] if versions else None
    form = OfferForm.model_validate(newest.form) if newest and newest.form else None
    shown: set[uuid.UUID | None] = {v.created_by for v in versions}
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
                has_phases=_has_plan(v.form) or _has_plan(v.extraction),
            )
            for v in versions
        ],
        form=form,
        team=[_person(people[i]) for i in form.team if i in people] if form else [],
        can_send=can_send and offer.status == OfferStatus.LOCKED.value,
        can_accept=can_accept and offer.status == OfferStatus.SENT.value,
        updated_at=offer.updated_at,
    )


async def _state(session: AsyncSession, user: User, record: PreProject) -> OfferState:
    offer = await _offer_of(session, pre_project_id=record.id)
    can_add = access.can_add_offer(user, record)
    if offer is None:
        return OfferState(offer=None, can_add=can_add, missing=True)
    await session.refresh(offer)
    if _hidden_from(user, offer.status):
        return OfferState(offer=None, can_add=False, missing=False, not_sent=True)
    return OfferState(
        offer=await offer_out(
            session,
            offer,
            can_send=can_add,
            can_accept=access.can_accept_offer(user, record),
        ),
        can_add=can_add and offer.status == OfferStatus.INCOMPLETE.value,
        missing=False,
    )


async def view_offer(session: AsyncSession, user: User, record_id: uuid.UUID) -> OfferState:
    record = await get_record(session, record_id)
    access.require_view(user, record)
    state = await _state(session, user, record)
    if state.offer is not None:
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
        raise AppError(
            409,
            "OFFER_LOCKED",
            "This offer can't be changed. Changes to scope or dates go through a change request.",
        )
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
        form=form.model_dump(mode="json") if form else None,
        extraction=extraction.model_dump(mode="json") if extraction else None,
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
    **params: str,
) -> None:
    """Move the offer to its next status: audit log and notifications (not committed)."""
    before, offer.status = offer.status, status.value
    record_audit(
        session,
        actor,
        "offer.status_changed",
        "offer",
        offer.id,
        before={"status": before},
        after={"status": status.value} | params,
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
        params={"code": record.code, "client": record.client_name} | params,
        recipients=[(i, NOTIFICATION_SETTING) for i in recipients if i is not None],
    )


async def send_offer(
    session: AsyncSession, actor: User, record_id: uuid.UUID, version: int
) -> OfferState:
    """Locked → sent: from now on the PM sees the offer."""
    record = await get_record(session, record_id)
    access.require_add_offer(actor, record)
    offer = await _offer_of(session, pre_project_id=record.id, lock=True)
    if offer is None:
        raise _offer_not_found()
    if offer.status != OfferStatus.LOCKED.value:
        raise AppError(409, "OFFER_STATUS", "The offer was already sent.")
    if version != offer.version:
        raise _conflict()
    if record.project_manager_id is None:
        raise AppError(
            409, "NO_PROJECT_MANAGER", "A Manager has to assign a Project Manager first."
        )
    await _step(session, actor, record, offer, OfferStatus.SENT, [record.project_manager_id])
    await _commit(session)
    return await _state(session, actor, record)


async def _sent_offer(
    session: AsyncSession, actor: User, record: PreProject, version: int
) -> ProjectOffer:
    """The offer the PM accepts, its row held so that a second click waits."""
    access.require_accept_offer(actor, record)
    offer = await _offer_of(session, pre_project_id=record.id, lock=True)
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
    AM), and still the Account Manager of the Pre-Project."""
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


async def _client_of(session: AsyncSession, actor: User, record: PreProject) -> uuid.UUID:
    """A Pre-Project is a client deal. An existing client of the same name is reused; otherwise
    the client is made together with the project and gets the record's Account Manager, who could
    not open the new project otherwise."""
    if record.client_organisation_id is not None:
        return record.client_organisation_id
    existing = await session.scalar(
        select(Organisation.id)
        .where(
            func.lower(Organisation.name) == record.client_name.strip().lower(),
            Organisation.type == OrganisationType.CLIENT.value,
        )
        .order_by(Organisation.created_at, Organisation.id)  # the oldest, always the same
        .limit(1)
    )
    if existing is not None:
        return existing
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


async def accept_offer(
    session: AsyncSession, actor: User, record_id: uuid.UUID, version: int, settings: Settings
) -> ProjectFromOfferOut:
    """The PM accepts: the project with its client, dates, phases, milestones and team is made from
    the offer in one transaction. When any part fails nothing is created and the offer stays
    unaccepted. The row lock in `_sent_offer` makes a second click wait and then get a 409."""
    record = await get_record(session, record_id)
    offer = await _sent_offer(session, actor, record, version)
    form = OfferForm.model_validate((await _versions(session, offer))[0].form)
    assert form.project_name and form.project_code  # only complete offers can be sent
    days = [d for p in form.phases for d in (p.start_date, p.end_date)]
    days += [m.due_date for m in form.milestones]
    team = [i for i in form.team if i != actor.id]
    try:
        project, _ = await project_service.create_project(
            session,
            actor,  # leads the project
            ProjectCreate(
                code=form.project_code,
                name=form.project_name,
                description=record.problem_statement,
                start_date=min(days),
                target_end_date=max(days),
                type=ProjectType.EXTERNAL,
                client_organisation_id=await _client_of(session, actor, record),
                members=[MemberIn(user_id=i, project_role=ProjectRole.DEVELOPER) for i in team],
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
                PhaseCreate(name=phase.name, start_date=phase.start_date, end_date=phase.end_date),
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
        record.client_organisation_id = project.client_organisation_id
        record.project_id = project.id
        offer.project_id = project.id  # the offer moves to the project; the Pre-Project link stays
        await _step(
            session,
            actor,
            record,
            offer,
            OfferStatus.ACCEPTED,
            [record.account_manager_id, *await managers(session)],
            project=project.code,
            name=project.name,
        )
        out = ProjectFromOfferOut(
            project_id=project.id,
            code=project.code,
            phases=len(form.phases),
            milestones=len(form.milestones),
            team=len(team),
        )
        record_audit(
            session,
            actor,
            "offer.project_created",
            "offer",
            offer.id,
            project_id=project.id,
            after={"pre_project": record.code, "project": out.code}
            | out.model_dump(include={"phases", "milestones", "team"}),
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
