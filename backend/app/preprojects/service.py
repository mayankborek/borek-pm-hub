"""Pre-Projects and their Project Offer (CR 1, CR 2).

Every rule on who sees or changes what lives in `access` (Pre-Projects) and `project_access`
(offers on delivery projects); every endpoint calls them. Everything the spec lists is written to
the audit log: views, edits, PM assignments, document access, offer create / upload / edit /
download and the creation of the project.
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
from app.auth.permissions import PRE_PROJECT_AM_ROLE, PRE_PROJECT_PM_ROLE
from app.common.enums import GlobalRole, OrganisationType, ProjectType
from app.core import storage
from app.core.config import Settings
from app.core.errors import AppError
from app.milestones import service as milestones
from app.milestones.schemas import MilestoneCreate, PhaseCreate
from app.notifications.service import notify
from app.organisations.models import Organisation
from app.organisations.schemas import PersonBrief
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
    OfferForm,
    OfferOut,
    OfferState,
    OfferVersionOut,
    PreProjectBrief,
    PreProjectCreate,
    PreProjectOptions,
    PreProjectOut,
    PreProjectUpdate,
    ProjectFromOffer,
    ProjectFromOfferOut,
)
from app.projects import service as project_service
from app.projects.models import Project
from app.projects.schemas import NewClientIn, ProjectCreate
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
# What may move to what: Draft → Sent → Accepted or Declined.
NEXT_STATUS = {
    OfferStatus.DRAFT: {OfferStatus.SENT},
    OfferStatus.SENT: {OfferStatus.ACCEPTED, OfferStatus.DECLINED},
    OfferStatus.ACCEPTED: set(),
    OfferStatus.DECLINED: set(),
}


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


async def options(session: AsyncSession) -> PreProjectOptions:
    return PreProjectOptions(
        project_types=await picklist(session, PicklistKey.PRE_PROJECT_TYPE),
        size_tiers=await picklist(session, PicklistKey.PRE_PROJECT_SIZE),
        statuses=await picklist(session, PicklistKey.PRE_PROJECT_STATUS),
        project_managers=await _people_with_role(session, PRE_PROJECT_PM_ROLE),
        account_managers=await _people_with_role(session, PRE_PROJECT_AM_ROLE),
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


async def _briefs(session: AsyncSession, records: list[PreProject]) -> list[PreProjectBrief]:
    people = await _users(
        session, {r.account_manager_id for r in records} | {r.project_manager_id for r in records}
    )
    offers = await _offer_statuses(session, [r.id for r in records])

    def who(user_id: uuid.UUID | None) -> PersonBrief | None:
        return _person(people[user_id]) if user_id in people else None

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
            offer_status=offers.get(r.id),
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
    return await _briefs(session, rows), total


async def get_record(session: AsyncSession, record_id: uuid.UUID) -> PreProject:
    record = await session.get(PreProject, record_id)
    if record is None:
        raise not_found()
    return record


async def _out(session: AsyncSession, user: User, record: PreProject) -> PreProjectOut:
    brief = (await _briefs(session, [record]))[0]
    return PreProjectOut(
        **brief.model_dump(),
        client_organisation_id=record.client_organisation_id,
        contact_position=record.contact_position,
        problem_statement=record.problem_statement,
        second_meeting_date=record.second_meeting_date,
        source_ref=record.source_ref,
        version=record.version,
        created_at=record.created_at,
        can_edit=access.can_edit(user, record),
        can_assign=access.can_assign(user),
        can_create_project=access.can_create_project(user, record)
        and brief.offer_status == OfferStatus.ACCEPTED
        and record.project_id is None,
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
    record = await get_record(session, record_id)
    access.require_edit(actor, record)
    if data.version != record.version:
        raise _conflict()
    changes = data.model_dump(exclude={"version"}, exclude_unset=True)
    for required in ("client_name", "status"):
        if required in changes and changes[required] is None:
            raise _invalid(required, "required", "This cannot be empty.")
    assigning = {"project_manager_id", "account_manager_id"} & changes.keys()
    if assigning and not access.can_assign(actor):
        raise access.forbidden()
    if "account_manager_id" in changes:
        await _check_person(
            session,
            changes["account_manager_id"],
            PRE_PROJECT_AM_ROLE,
            "account_manager_id",
        )
    if "project_manager_id" in changes:
        await _check_person(
            session, changes["project_manager_id"], PRE_PROJECT_PM_ROLE, "project_manager_id"
        )
    await _check_value(
        session,
        PicklistKey.PRE_PROJECT_TYPE,
        changes.get("project_type"),
        "project_type",
        record.project_type,
    )
    await _check_value(
        session,
        PicklistKey.PRE_PROJECT_SIZE,
        changes.get("size_tier"),
        "size_tier",
        record.size_tier,
    )
    await _check_value(
        session, PicklistKey.PRE_PROJECT_STATUS, changes.get("status"), "status", record.status
    )
    if changes.get("client_organisation_id") and (
        await session.get(Organisation, changes["client_organisation_id"]) is None
    ):
        raise _invalid("client_organisation_id", "unknown", "Pick an existing client.")

    old_pm, old_am = record.project_manager_id, record.account_manager_id
    before = {k: _plain(getattr(record, k)) for k in changes}
    for field, value in changes.items():
        setattr(record, field, value)
    after = {k: _plain(getattr(record, k)) for k in changes}
    assignment = ("project_manager_id", "account_manager_id")
    content = [k for k in changes if k not in assignment]
    if content:
        record_audit(
            session,
            actor,
            "pre_project.updated",
            "pre_project",
            record.id,
            before={k: before[k] for k in content},
            after={k: after[k] for k in content},
        )
    if old_pm != record.project_manager_id or old_am != record.account_manager_id:
        record_audit(
            session,
            actor,
            "pre_project.pm_assigned",
            "pre_project",
            record.id,
            before={"project_manager_id": _plain(old_pm), "account_manager_id": _plain(old_am)},
            after={
                "project_manager_id": _plain(record.project_manager_id),
                "account_manager_id": _plain(record.account_manager_id),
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
) -> ProjectOffer | None:
    if pre_project_id is not None:
        return await session.scalar(
            select(ProjectOffer).where(ProjectOffer.pre_project_id == pre_project_id)
        )
    return await session.scalar(select(ProjectOffer).where(ProjectOffer.project_id == project_id))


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
    session: AsyncSession, offer: ProjectOffer, *, can_edit: bool, can_create: bool
) -> OfferOut:
    versions = await _versions(session, offer)
    people = await _users(session, {v.created_by for v in versions})
    newest = versions[0] if versions else None

    def author(user_id: uuid.UUID) -> PersonBrief:
        user = people.get(user_id)
        return _person(user) if user else PersonBrief(id=user_id, name="", email="")

    locked = offer.status == OfferStatus.ACCEPTED.value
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
        form=OfferForm.model_validate(newest.form) if newest and newest.form else None,
        extraction=OfferForm.model_validate(newest.extraction)
        if newest and newest.extraction
        else None,
        can_edit=can_edit and not locked,
        can_create_project=can_create and locked,
        updated_at=offer.updated_at,
    )


async def _state(session: AsyncSession, user: User, record: PreProject) -> OfferState:
    offer = await _offer_of(session, pre_project_id=record.id)
    moved = record.project_id is not None
    can_edit = access.can_edit(user, record) and not moved
    if offer is None:
        return OfferState(offer=None, can_edit=can_edit)
    await session.refresh(offer)
    return OfferState(
        offer=await offer_out(
            session,
            offer,
            can_edit=can_edit,
            can_create=access.can_create_project(user, record) and not moved,
        ),
        can_edit=can_edit,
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
    record: PreProject | None,
    project: Project | None,
    version: int | None,
) -> tuple[ProjectOffer, bool]:
    """The offer a version is added to (a new one when there is none yet), and whether it is new."""
    offer = await _offer_of(
        session,
        pre_project_id=record.id if record else None,
        project_id=project.id if project else None,
    )
    if offer is None:
        offer = ProjectOffer(
            pre_project_id=record.id if record else None,
            project_id=project.id if project else None,
            status=OfferStatus.DRAFT.value,
            created_by=actor.id,
        )
        session.add(offer)
        await session.flush()
        return offer, True
    if version is not None and version != offer.version:
        raise _conflict()
    if offer.status == OfferStatus.ACCEPTED.value:
        raise AppError(
            409,
            "OFFER_ACCEPTED",
            "An accepted offer cannot change: it is the basis of the project.",
        )
    return offer, False


async def _add_version(
    session: AsyncSession,
    actor: User,
    offer: ProjectOffer,
    *,
    source: OfferSource,
    form: OfferForm | None = None,
    file: tuple[str, str, int] | None = None,
    extraction: OfferForm | None = None,
) -> ProjectOfferVersion:
    """Every save is a new version; the older ones stay. New content makes the offer a draft."""
    number = offer.current_version + 1
    version = ProjectOfferVersion(
        offer_id=offer.id,
        number=number,
        source=source.value,
        form=form.model_dump(mode="json") if form else None,
        extraction=extraction.model_dump(mode="json") if extraction else None,
        created_by=actor.id,
    )
    if file:
        version.file_name, version.storage_key, version.size_bytes = file
        version.content_type = content_type_for(file[0])
    session.add(version)
    offer.current_version = number
    offer.status = OfferStatus.DRAFT.value
    await session.flush()
    return version


async def save_offer(
    session: AsyncSession, actor: User, record_id: uuid.UUID, form: OfferForm, version: int | None
) -> OfferState:
    """Create offer / save: the form as a new version (draft)."""
    record = await get_record(session, record_id)
    access.require_edit(actor, record)
    if record.project_id is not None:
        raise AppError(409, "OFFER_MOVED", "The offer belongs to the project now.")
    offer, created = await _writable_offer(
        session, actor, record=record, project=None, version=version
    )
    saved = await _add_version(session, actor, offer, source=OfferSource.CREATED, form=form)
    record_audit(
        session,
        actor,
        "offer.created" if created else "offer.updated",
        "offer",
        offer.id,
        after={"pre_project": record.code, "version": saved.number, "source": "created"},
    )
    await _commit(session)
    return await _state(session, actor, record)


async def _store_offer_file(
    session: AsyncSession,
    actor: User,
    offer: ProjectOffer,
    upload: UploadFile,
    client: str,
) -> ProjectOfferVersion:
    """Keep the file as the offer's next version and read the phases and milestones in it."""
    stored = await store_upload(upload)
    data = storage.path_for(stored[1]).read_bytes()
    found = extract.parse(extract.lines_of(stored[0], data), client=client)
    return await _add_version(
        session, actor, offer, source=OfferSource.UPLOADED, file=stored, extraction=found
    )


def _check_file_type(upload: UploadFile) -> None:
    if PurePath(upload.filename or "").suffix.lower() not in OFFER_EXTENSIONS:
        raise AppError(415, "UNSUPPORTED_FILE_TYPE", "Upload a PDF or a Word file.")


async def upload_to_record(
    session: AsyncSession,
    actor: User,
    record_id: uuid.UUID,
    upload: UploadFile,
    version: int | None,
) -> OfferState:
    record = await get_record(session, record_id)
    access.require_edit(actor, record)
    if record.project_id is not None:
        raise AppError(409, "OFFER_MOVED", "The offer belongs to the project now.")
    _check_file_type(upload)
    offer, created = await _writable_offer(
        session, actor, record=record, project=None, version=version
    )
    saved = await _store_offer_file(session, actor, offer, upload, record.client_name)
    record_audit(
        session,
        actor,
        "offer.uploaded",
        "offer",
        offer.id,
        after={"pre_project": record.code, "version": saved.number, "file": saved.file_name},
    )
    await _commit(session)
    return await _state(session, actor, record)


async def project_offer(session: AsyncSession, user: User, project_id: uuid.UUID) -> OfferState:
    """The Project Offer area of a delivery project (view, upload / replace)."""
    project = await project_access.get_project(session, project_id)
    await project_access.require_view(session, user, project)
    can_upload = await project_access.can_upload(session, user, project)
    offer = await _offer_of(session, project_id=project.id)
    if offer is None:
        return OfferState(offer=None, can_edit=can_upload)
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
    return OfferState(
        offer=await offer_out(session, offer, can_edit=can_upload, can_create=False),
        can_edit=can_upload,
    )


async def upload_to_project(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    upload: UploadFile,
    version: int | None,
) -> OfferState:
    project = await project_access.get_project(session, project_id)
    await project_access.require_upload(session, actor, project)
    _check_file_type(upload)
    offer, created = await _writable_offer(
        session, actor, record=None, project=project, version=version
    )
    saved = await _store_offer_file(session, actor, offer, upload, "")
    record_audit(
        session,
        actor,
        "offer.uploaded",
        "offer",
        offer.id,
        project_id=project.id,
        after={"project": project.code, "version": saved.number, "file": saved.file_name},
    )
    await _commit(session)
    return await project_offer(session, actor, project.id)


async def change_status(
    session: AsyncSession, actor: User, record_id: uuid.UUID, version: int, status: OfferStatus
) -> OfferState:
    """Draft → Sent → Accepted or Declined."""
    record = await get_record(session, record_id)
    access.require_edit(actor, record)
    offer = await _offer_of(session, pre_project_id=record.id)
    if offer is None:
        raise _offer_not_found()
    if version != offer.version:
        raise _conflict()
    current = OfferStatus(offer.status)
    if status not in NEXT_STATUS[current] or offer.current_version < 1:
        raise AppError(
            409, "OFFER_STATUS", f"An offer that is {current.value} cannot become {status.value}."
        )
    offer.status = status.value
    record_audit(
        session,
        actor,
        "offer.status_changed",
        "offer",
        offer.id,
        before={"status": current.value},
        after={"status": status.value},
    )
    await _commit(session)
    return await _state(session, actor, record)


async def get_version(
    session: AsyncSession, user: User, offer_id: uuid.UUID, number: int, *, action: str
) -> tuple[ProjectOffer, ProjectOfferVersion, PreProject | None, Project | None]:
    """A version of an offer for reading (download, PDF): same access as the offer; logged."""
    offer = await session.get(ProjectOffer, offer_id)
    if offer is None:
        raise _offer_not_found()
    record, project = await authorize_offer(session, user, offer, write=False)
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
    session: AsyncSession, user: User, offer: ProjectOffer, *, write: bool
) -> tuple[PreProject | None, Project | None]:
    """Who may read or change an offer: while it sits on a Pre-Project, that record's rules; once
    there is a delivery project, the project's (Manager, its lead PM, the client's AM)."""
    record = await session.get(PreProject, offer.pre_project_id) if offer.pre_project_id else None
    if offer.project_id is not None:
        project = await project_access.get_project(session, offer.project_id)
        if write:
            await project_access.require_upload(session, user, project)
        else:
            await project_access.require_view(session, user, project)
        return record, project
    assert record is not None
    if write:
        access.require_edit(user, record)
    else:
        access.require_view(user, record)
    return record, None


# --- create the project from an accepted offer ------------------------------------------------


async def _accepted_offer(session: AsyncSession, actor: User, record: PreProject) -> ProjectOffer:
    if not access.can_create_project(actor, record):
        raise access.forbidden()
    offer = await _offer_of(session, pre_project_id=record.id)
    if offer is None or offer.status != OfferStatus.ACCEPTED.value:
        raise AppError(409, "OFFER_NOT_ACCEPTED", "The offer must be accepted first.")
    if record.project_id is not None:
        raise AppError(409, "ALREADY_CREATED", "The project was already created from this offer.")
    return offer


async def project_preview(
    session: AsyncSession, actor: User, record_id: uuid.UUID
) -> ProjectFromOffer:
    """The editable preview: what the project would get, from the form or from the file."""
    record = await get_record(session, record_id)
    offer = await _accepted_offer(session, actor, record)
    newest = (await _versions(session, offer))[0]
    source = newest.form or newest.extraction
    plan = OfferForm.model_validate(source) if source else None
    phases = plan.phases if plan else []
    milestone_list = plan.milestones if plan else []
    days = [d for p in phases for d in (p.start_date, p.end_date)]
    days += [m.due_date for m in milestone_list]
    return ProjectFromOffer(
        offer_version=offer.version,
        code="",
        name=record.client_name,
        description=record.problem_statement,
        start_date=min(days) if days else None,
        target_end_date=max(days) if days else None,
        client_organisation_id=record.client_organisation_id,
        phases=phases,
        milestones=milestone_list,
    )


async def create_project_from_offer(
    session: AsyncSession,
    actor: User,
    record_id: uuid.UUID,
    data: ProjectFromOffer,
    settings: Settings,
) -> ProjectFromOfferOut:
    """One transaction: the project with its phases and milestones, the offer and the link both
    ways. When anything fails nothing is left behind."""
    record = await get_record(session, record_id)
    offer = await _accepted_offer(session, actor, record)
    if data.offer_version != offer.version:
        raise _conflict()
    # A Pre-Project is a client deal: the project is an external one for that client. An existing
    # client of the same name is reused; otherwise the client is made together with the project.
    organisation_id = data.client_organisation_id or record.client_organisation_id
    if organisation_id is None:
        organisation_id = await session.scalar(
            select(Organisation.id)
            .where(
                func.lower(Organisation.name) == record.client_name.strip().lower(),
                Organisation.type == OrganisationType.CLIENT.value,
            )
            .order_by(Organisation.created_at, Organisation.id)  # the oldest, always the same
            .limit(1)
        )
    try:
        project, _ = await project_service.create_project(
            session,
            actor,
            ProjectCreate(
                code=data.code,
                name=data.name,
                description=data.description,
                start_date=data.start_date,
                target_end_date=data.target_end_date,
                type=ProjectType.EXTERNAL,
                client_organisation_id=organisation_id,
                new_client=(
                    None if organisation_id else NewClientIn(name=record.client_name, contact=None)
                ),
            ),
            settings,
            commit=False,
        )
        record.client_organisation_id = project.client_organisation_id
        phase_ids: dict[str, uuid.UUID] = {}
        for phase in data.phases:
            created = await milestones.create_phase(
                session,
                actor,
                project.id,
                PhaseCreate(name=phase.name, start_date=phase.start_date, end_date=phase.end_date),
                commit=False,
            )
            phase_ids[phase.name.lower()] = created.id
        for ms in data.milestones:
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
        offer.project_id = project.id  # the offer moves to the project; the Pre-Project link stays
        record.project_id = project.id
        record_audit(
            session,
            actor,
            "offer.project_created",
            "offer",
            offer.id,
            project_id=project.id,
            after={
                "pre_project": record.code,
                "project": project.code,
                "phases": len(data.phases),
                "milestones": len(data.milestones),
            },
        )
        created_id, created_code = project.id, project.code  # read before the commit expires them
        await session.commit()
    except ValidationError as error:  # a code or date the project itself refuses
        await session.rollback()
        raise _invalid(
            "code", "invalid", "The project data is not valid: check code and dates."
        ) from error
    except BaseException:
        await session.rollback()
        raise
    return ProjectFromOfferOut(
        project_id=created_id,
        code=created_code,
        phases=len(data.phases),
        milestones=len(data.milestones),
    )
