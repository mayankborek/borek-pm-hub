"""Pre-Projects (CR 1) and the Project Offer (CR 2).

Every rule is enforced here: what is outside a person's access is 403, also by direct URL (see
`access` and `project_access`). Views, edits, PM assignments, offer uploads, downloads and the
creation of the project are in the audit log.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.auth.dependencies import CurrentUser
from app.common.validation import PageParam, PageSizeParam
from app.core import storage
from app.core.config import get_settings
from app.core.database import SessionDep
from app.core.errors import AppError
from app.preprojects import access, documents, offer_pdf, service
from app.preprojects.models import OfferSource
from app.preprojects.schemas import (
    DocumentList,
    DocumentOut,
    OfferForm,
    OfferSave,
    OfferState,
    OfferStatusChange,
    PreProjectCreate,
    PreProjectListOut,
    PreProjectOptions,
    PreProjectOut,
    PreProjectUpdate,
    ProjectFromOffer,
    ProjectFromOfferOut,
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


def _require_tab(user: User) -> None:
    if not access.can_open_tab(user):
        raise access.forbidden()


@router.get("", response_model=PreProjectListOut)
async def list_pre_projects(
    user: CurrentUser,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100, description="Client, code or contact.")] = None,
    status: Annotated[str | None, Query(max_length=100)] = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 25,
) -> PreProjectListOut:
    """The Pre-Projects the user sees: the Manager and the Administrator all, a PM the ones they
    are the PM of, an Account Manager the ones they are the AM of. 403 for the other roles."""
    _require_tab(user)
    items, total = await service.list_records(
        session, user, q=q, status=status, page=page, page_size=page_size
    )
    return PreProjectListOut(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        can_create=access.can_assign(user),
    )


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
    """Edit (Manager, or the record's PM). Changing the PM or the AM is the Manager's: the AM and
    the PM then get an in-app notification."""
    return await service.update_record(session, user, record_id, data)


# --- documents on a Pre-Project ---------------------------------------------------------------


@router.get("/{record_id}/documents", response_model=DocumentList)
async def list_documents(
    record_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> DocumentList:
    """The documents of a Pre-Project: whoever may view it (logged)."""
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
    """Download a document: whoever may view the Pre-Project (logged as a download)."""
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
async def get_offer(record_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> OfferState:
    """The Project Offer section: the offer with every version, newest first."""
    return await service.view_offer(session, user, record_id)


@router.put("/{record_id}/offer", response_model=OfferState)
async def save_offer(
    record_id: uuid.UUID, data: OfferSave, user: CurrentUser, session: SessionDep
) -> OfferState:
    """Create offer / save as draft: every save is a new version, older ones stay available."""
    return await service.save_offer(session, user, record_id, data.form, data.version)


@router.post("/{record_id}/offer/upload", response_model=OfferState, status_code=201)
async def upload_offer(
    record_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A PDF or Word file.")],
    user: CurrentUser,
    session: SessionDep,
    version: VersionField = None,
) -> OfferState:
    """Upload offer: a PDF or Word file, as the next version. Phases and milestones found in it
    come back as `extraction` (to review; empty = fill them in by hand)."""
    return await service.upload_to_record(session, user, record_id, file, version)


@router.post("/{record_id}/offer/status", response_model=OfferState)
async def change_offer_status(
    record_id: uuid.UUID, data: OfferStatusChange, user: CurrentUser, session: SessionDep
) -> OfferState:
    """Draft → Sent → Accepted or Declined (409 for any other move)."""
    return await service.change_status(session, user, record_id, data.version, data.status)


@router.get("/{record_id}/create-project", response_model=ProjectFromOffer)
async def project_preview(
    record_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProjectFromOffer:
    """The editable preview for "Create project from offer": the phases and milestones of the
    form, or those found in the file. Only the record's PM, only for an Accepted offer."""
    return await service.project_preview(session, user, record_id)


@router.post("/{record_id}/create-project", response_model=ProjectFromOfferOut, status_code=201)
async def create_project(
    record_id: uuid.UUID, data: ProjectFromOffer, user: CurrentUser, session: SessionDep
) -> ProjectFromOfferOut:
    """Confirm the reviewed preview: the project, its phases and milestones are created in one
    transaction; the offer moves to the project and both link to each other."""
    return await service.create_project_from_offer(session, user, record_id, data, get_settings())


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
    offer, version, record, _ = await service.get_version(
        session, user, offer_id, number, action="offer.exported"
    )
    if version.form is None:
        raise AppError(404, "NOT_FOUND", "Only a created offer can be exported; download the file.")
    author = await session.get(User, version.created_by)
    reference = record.code if record else str(offer.id)[:8]
    data = offer_pdf.build_offer_pdf(
        OfferForm.model_validate(version.form),
        number=version.number,
        reference=reference,
        prepared_by=author.name if author else "",
        saved_at=version.created_at,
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
    """The Project Offer area of a delivery project: the Manager and the lead PM view and upload,
    the client's Account Manager views. 403 for everyone else."""
    return await service.project_offer(session, user, project_id)


@project_offer_router.post("/upload", response_model=OfferState, status_code=201)
async def upload_project_offer(
    project_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="A PDF or Word file.")],
    user: CurrentUser,
    session: SessionDep,
    version: VersionField = None,
) -> OfferState:
    """Upload or replace the offer of a delivery project (a new version; older ones stay)."""
    return await service.upload_to_project(session, user, project_id, file, version)
