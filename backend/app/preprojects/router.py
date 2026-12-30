"""Pre-Projects (CR 1) and the Project Offer (CR 2).

Every rule is enforced here: what is outside a person's access is 403, also by direct URL (see
`access` and `project_access`). Views, edits, PM assignments, offer uploads, downloads and the
creation of the project are in the audit log.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.auth.dependencies import CurrentUser
from app.common.validation import PageParam, PageSizeParam
from app.core import storage
from app.core.config import get_settings
from app.core.database import SessionDep
from app.core.errors import AppError
from app.preprojects import access, documents, offer_pdf, offer_reading, service
from app.preprojects.models import OfferSource, OfferStatus
from app.preprojects.schemas import (
    DocumentList,
    DocumentOut,
    OfferEdit,
    OfferForm,
    OfferInput,
    OfferPlan,
    OfferSave,
    OfferSend,
    OfferState,
    OfferStep,
    PreProjectCreate,
    PreProjectListOut,
    PreProjectOptions,
    PreProjectOut,
    PreProjectUpdate,
    ProjectFromOfferOut,
    ProjectOfferInput,
    ProjectOfferSave,
    WaitingOffersOut,
)
from app.tasks.details import content_type_for
from app.users.models import User

router = APIRouter(prefix="/pre-projects", tags=["pre-projects"])
offers_router = APIRouter(prefix="/offers", tags=["project-offers"])
project_offer_router = APIRouter(prefix="/projects/{project_id}/offer", tags=["project-offers"])

VersionField = Annotated[
    int | None,
    Form(ge=1, description="The offer's current `version`, when it already exists."),
]


def _form[T: ProjectOfferInput](model: type[T], value: str) -> T:
    """The completed form next to an uploaded file; mistakes in it are the usual 422."""
    try:
        return model.model_validate_json(value)
    except ValidationError as error:
        raise RequestValidationError(error.errors()) from error


def _require_tab(user: User) -> None:
    if not access.can_open_tab(user):
        raise access.forbidden()


@router.get("", response_model=PreProjectListOut)
async def list_pre_projects(
    user: CurrentUser,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100, description="Client, code or contact.")] = None,
    status: Annotated[
        str | None, Query(max_length=100, description="Status of the Pre-Project (picklist).")
    ] = None,
    offer_status: Annotated[
        OfferStatus | None,
        Query(description="Where the offer is. `sent` for a PM: the offers waiting for them."),
    ] = None,
    without_offer: Annotated[
        bool,
        Query(
            description="Only records without an offer the user sees. With `status`: the records "
            "whose own status is the one that counts, as an offer has its own."
        ),
    ] = False,
    page: PageParam = 1,
    page_size: PageSizeParam = 25,
) -> PreProjectListOut:
    """The Pre-Projects the user sees: the Manager, the Account Manager and the Administrator all,
    a PM the ones they are the PM of. 403 for the other roles. Newest first; with `offer_status`
    `sent` or `accepted` the last one sent first. `offer` in each item is enough for a card or a
    row, without asking for the offer itself."""
    _require_tab(user)
    items, total = await service.list_records(
        session,
        user,
        q=q,
        status=status,
        offer_status=offer_status,
        without_offer=without_offer,
        page=page,
        page_size=page_size,
    )
    return PreProjectListOut(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        can_create=access.can_assign(user),
    )


@router.get("/waiting-offers", response_model=WaitingOffersOut)
async def waiting_offers(user: CurrentUser, session: SessionDep) -> WaitingOffersOut:
    """For the badge on Pre-Projects in the sidebar: how many offers wait for the signed-in PM to
    accept them. 0 for the other roles with the tab. Cheap and not in the audit log: poll it."""
    _require_tab(user)
    return WaitingOffersOut(waiting=await service.waiting_offers(session, user))


@router.get("/options", response_model=PreProjectOptions)
async def pre_project_options(user: CurrentUser, session: SessionDep) -> PreProjectOptions:
    """The picklists (type, size tier, status) and who can be PM or AM."""
    _require_tab(user)
    return await service.options(session)


@router.post("", response_model=PreProjectOut, status_code=201)
async def create_pre_project(
    data: PreProjectCreate, user: CurrentUser, session: SessionDep
) -> PreProjectOut:
    """The Manager adds a Pre-Project (Pitch will fill the same fields through the integration)."""
    return await service.create_record(session, user, data)


@router.post(
    "/from-offer",
    response_model=PreProjectOut,
    status_code=201,
    responses={
        200: {
            "model": PreProjectOut,
            "description": "The same file again while its offer is not sent: the existing record. "
            "A failed offer is read again.",
        }
    },
)
async def create_from_offer(
    file: Annotated[UploadFile, File(description="The offer as a PDF.")],
    user: CurrentUser,
    session: SessionDep,
    background: BackgroundTasks,
    response: Response,
) -> PreProjectOut:
    """Upload an offer; the Pre-Project is created from it (Manager, Account Manager). Answers at
    once with `offer_status` `reading`; AI reads the file afterwards. Poll
    `GET …/{id}/offer?poll=true` until the status is `draft` (see `draft`) or `failed` (see
    `reading.message`)."""
    record, created, job = await service.create_from_offer(session, user, file)
    if job is not None:
        background.add_task(offer_reading.read_in_background, *job)
    if not created:
        response.status_code = 200
    return record


@router.get("/{record_id}", response_model=PreProjectOut)
async def get_pre_project(
    record_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> PreProjectOut:
    """Detail header: client, contact and position, AM, PM, problem statement, type, size tier,
    the client's decision date, the 2nd meeting and the status. Logged as a view."""
    return await service.view_record(session, user, record_id)


@router.patch("/{record_id}", response_model=PreProjectOut)
async def update_pre_project(
    record_id: uuid.UUID, data: PreProjectUpdate, user: CurrentUser, session: SessionDep
) -> PreProjectOut:
    """The Manager assigns the PM (who is notified, like the AM). 409 OFFER_SENT while an offer
    waits for the PM it was sent to. The other details are locked: 422
    for any of them, 403 for every other role."""
    return await service.update_record(session, user, record_id, data)


# --- documents on a Pre-Project ---------------------------------------------------------------


@router.get("/{record_id}/documents", response_model=DocumentList)
async def list_documents(
    record_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> DocumentList:
    """The documents of a Pre-Project: the Manager, the Administrator, the record's PM and Account
    Manager (logged)."""
    return await documents.list_documents(session, user, record_id)


@router.post("/{record_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    record_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="Same file types and size limit as tasks.")],
    user: CurrentUser,
    session: SessionDep,
) -> DocumentOut:
    """Upload a document: the Manager and the record's PM (logged)."""
    return await documents.upload_document(session, user, record_id, file)


@router.get("/{record_id}/documents/{document_id}/file")
async def download_document(
    record_id: uuid.UUID, document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> FileResponse:
    """Download a document: whoever may list them (logged as a download)."""
    doc = await documents.get_for_download(session, user, record_id, document_id)
    path = storage.path_for(doc.storage_key)
    if not path.is_file():
        raise AppError(404, "FILE_MISSING", "The stored file is missing.")
    return FileResponse(
        path,
        media_type=doc.content_type,
        filename=doc.file_name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


# --- the offer on a Pre-Project ---------------------------------------------------------------


@router.get("/{record_id}/offer", response_model=OfferState)
async def get_offer(
    record_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    poll: Annotated[
        bool,
        Query(
            description="Set when the page asks by itself whether AI has finished. Same answer and "
            "access; not logged as a view while the offer is `reading` or `failed`."
        ),
    ] = False,
) -> OfferState:
    """The Project Offer section: the offer with every version, newest first. Views are logged."""
    return await service.view_offer(session, user, record_id, poll=poll)


@router.put("/{record_id}/offer", response_model=OfferState)
async def save_offer(
    record_id: uuid.UUID, data: OfferSave, user: CurrentUser, session: SessionDep
) -> OfferState:
    """Create offer, save and lock (Manager, Account Manager). 409 OFFER_LOCKED when there is one
    already."""
    return await service.save_offer(session, user, record_id, data.form, data.version)


@router.patch("/{record_id}/offer", response_model=OfferState)
async def edit_offer(
    record_id: uuid.UUID, data: OfferEdit, user: CurrentUser, session: SessionDep
) -> OfferState:
    """Edit what AI read, until the offer is sent (Manager, Account Manager). 422 with one entry per
    field, and nothing saved, while the draft would have no project name, a phase without its dates
    or a milestone without its due date, also when AI left the gap and the edit is about something
    else. `send_check` lists what else the sending needs. An existing client can be selected, and
    a Manager chooses the Account Manager; see `assignment`. 409 VERSION_CONFLICT when somebody
    else saved in the meantime, OFFER_NOT_READ while it is read or could not be
    read, OFFER_LOCKED afterwards."""
    return await service.edit_offer(session, user, record_id, data)


@router.post("/{record_id}/offer/read-file", response_model=OfferPlan)
async def read_offer_file(
    record_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A PDF or Word file.")],
    user: CurrentUser,
    session: SessionDep,
) -> OfferPlan:
    """The phases and milestones found in a file, to complete before saving. Saves nothing."""
    return await service.read_file(session, user, record_id, file, get_settings().max_upload_mb)


@router.post(
    "/{record_id}/offer/from-file",
    response_model=PreProjectOut,
    status_code=201,
    responses={
        200: {
            "model": PreProjectOut,
            "description": "The same file again while the offer is not sent, or another one after "
            "a failure: nothing is added twice, and a failed offer is read again.",
        }
    },
)
async def upload_offer_file(
    record_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="The offer as a PDF.")],
    user: CurrentUser,
    session: SessionDep,
    background: BackgroundTasks,
    response: Response,
) -> PreProjectOut:
    """Upload the offer of a Pre-Project that has none (Manager, Account Manager). AI reads it as
    after `POST /pre-projects/from-offer`; the record stays the same, with its client, people,
    details and documents. When the offer could not be read, the same file is read again and
    another one becomes the next version. 409 OFFER_EXISTS when there is an offer already,
    OFFER_LOCKED when nobody can change it any more."""
    record, created, job = await service.upload_offer_file(session, user, record_id, file)
    if job is not None:
        background.add_task(offer_reading.read_in_background, *job)
    if not created:
        response.status_code = 200
    return record


@router.post("/{record_id}/offer/upload", response_model=OfferState, status_code=201)
async def upload_offer(
    record_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A PDF or Word file.")],
    form: Annotated[str, Form(description="The completed form: `OfferInput` as JSON.")],
    user: CurrentUser,
    session: SessionDep,
    version: VersionField = None,
) -> OfferState:
    """Upload offer, save and lock: the file together with the completed form (see `read-file`).
    Same rules as creating an offer."""
    data = _form(OfferInput, form)
    return await service.save_offer(session, user, record_id, data, version, file)


@router.post("/{record_id}/offer/send", response_model=OfferState)
async def send_offer(
    record_id: uuid.UUID, data: OfferSend, user: CurrentUser, session: SessionDep
) -> OfferState:
    """Send to Project Manager (Manager, Account Manager), who is chosen here. The PM is notified
    and sees the offer from now on; nobody edits it any more. 422 OFFER_NOT_READY with everything
    that is missing (warnings do not count), 409 NO_PROJECT_MANAGER when nobody was chosen,
    VERSION_CONFLICT when it was edited in the meantime, OFFER_STATUS when it was sent already."""
    return await service.send_offer(session, user, record_id, data)


@router.post("/{record_id}/offer/accept", response_model=ProjectFromOfferOut, status_code=201)
async def accept_offer(
    record_id: uuid.UUID, data: OfferStep, user: CurrentUser, session: SessionDep
) -> ProjectFromOfferOut:
    """Accept offer (the record's PM): creates the project with its client, dates, phases,
    milestones, team and stakeholders in one transaction. The code of an offer read by AI is made
    from the project name. 409 ALREADY_CREATED the second time, OFFER_OUTDATED when the client or
    a team member is not active any more (see `accept_issues`)."""
    return await service.accept_offer(session, user, record_id, data.version, get_settings())


# --- one version ------------------------------------------------------------------------------


@offers_router.get("/{offer_id}/versions/{number}/file")
async def download_version(
    offer_id: uuid.UUID, number: int, user: CurrentUser, session: SessionDep
) -> FileResponse:
    """The uploaded file of a version (logged as a download)."""
    _, version, _, _ = await service.get_version(
        session, user, offer_id, number, action="offer.downloaded"
    )
    if version.source != OfferSource.UPLOADED.value or version.storage_key is None:
        raise AppError(404, "NOT_FOUND", "This version has no file.")
    path = storage.path_for(version.storage_key)
    if not path.is_file():
        raise AppError(404, "FILE_MISSING", "The stored file is missing.")
    name = version.file_name or "offer"
    return FileResponse(
        path,
        media_type=content_type_for(name),
        filename=name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@offers_router.get(
    "/{offer_id}/versions/{number}/pdf",
    response_class=Response,
    responses={
        200: {
            "description": "The created offer as a PDF in the Borek CI",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def export_version_pdf(
    offer_id: uuid.UUID, number: int, user: CurrentUser, session: SessionDep
) -> Response:
    """Export PDF: a version made with the form (logged as a download)."""
    offer, version, record, project = await service.get_version(
        session, user, offer_id, number, action="offer.exported"
    )
    if version.form is None or version.source != OfferSource.CREATED.value:
        raise AppError(404, "NOT_FOUND", "Only a created offer can be exported; download the file.")
    author = await session.get(User, version.created_by)
    source = record or project
    reference = source.code if source else str(offer.id)[:8]
    form = OfferForm.model_validate(version.form)
    data = offer_pdf.build_offer_pdf(
        form,
        number=version.number,
        reference=reference,
        prepared_by=author.name if author else "",
        saved_at=version.created_at,
        team=await service.names_of(session, form.team),
    )
    name = f"offer-{reference.lower()}-v{version.number}.pdf"
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


# --- the offer on a delivery project ----------------------------------------------------------


@project_offer_router.get("", response_model=OfferState)
async def get_project_offer(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> OfferState:
    """The Project Offer area of a delivery project: the Manager, the lead PM and the client's
    Account Manager. 403 for everyone else."""
    return await service.project_offer(session, user, project_id)


@project_offer_router.put("", response_model=OfferState)
async def save_project_offer(
    project_id: uuid.UUID, data: ProjectOfferSave, user: CurrentUser, session: SessionDep
) -> OfferState:
    """Create the offer of a delivery project that has none, save and lock (Manager, the client's
    Account Manager). 409 OFFER_LOCKED when there is one."""
    return await service.save_project_offer(session, user, project_id, data.form)


@project_offer_router.post("/read-file", response_model=OfferPlan)
async def read_project_offer_file(
    project_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A PDF or Word file.")],
    user: CurrentUser,
    session: SessionDep,
) -> OfferPlan:
    """The phases and milestones found in a file, to complete before saving. Saves nothing."""
    limit = get_settings().max_upload_mb
    return await service.read_project_file(session, user, project_id, file, limit)


@project_offer_router.post("/upload", response_model=OfferState, status_code=201)
async def upload_project_offer(
    project_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A PDF or Word file.")],
    form: Annotated[str, Form(description="The completed form: `ProjectOfferInput` as JSON.")],
    user: CurrentUser,
    session: SessionDep,
) -> OfferState:
    """Upload the offer together with the completed form (see `read-file`), save and lock."""
    data = _form(ProjectOfferInput, form)
    return await service.save_project_offer(session, user, project_id, data, file)
