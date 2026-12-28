"""The Data Management Center of a client project: its documents and its one conversation.

Staff use /projects/{id}/documents and /messages, clients the same under /client, like change
requests. Both call the same services, which decide who gets in (app.data_center.access). Documents
are uploaded one per request, so each succeeds or fails on its own; a message brings all its files
in one request, so it is saved as a whole or not at all.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import AfterValidator

from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action, is_client, require
from app.common.validation import PageParam, PageSizeParam
from app.core.database import SessionDep
from app.core.errors import AppError
from app.data_center import documents, messages
from app.data_center.schemas import (
    DocumentListOut,
    DocumentOut,
    MessageListOut,
    MessageOut,
    clean_message,
)


def _staff_only(user: CurrentUser) -> None:
    if is_client(user):  # they have their own routes; the same answer as on every staff route
        raise AppError(404, "NOT_FOUND", "Project not found.")


def _clients_only(user: CurrentUser) -> None:
    require(user, Action.CLIENT_PORTAL)


router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["data management center"],
    dependencies=[Depends(_staff_only)],
)
client_router = APIRouter(
    prefix="/client/projects/{project_id}",
    tags=["client"],
    dependencies=[Depends(_clients_only)],
)

SearchParam = Annotated[
    str | None, Query(max_length=200, description="File name or name of who added it.")
]
FileParam = Annotated[UploadFile, File(description="multipart/form-data field 'file'")]


@client_router.get("/documents", response_model=DocumentListOut, name="list_client_documents")
@router.get("/documents", response_model=DocumentListOut)
async def list_documents(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    q: SearchParam = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
) -> DocumentListOut:
    """Newest first. `q` searches all of the project's documents, not only one page. 409
    NOT_A_CLIENT_PROJECT on an internal project."""
    return await documents.list_documents(
        session, user, project_id, q=q, page=page, page_size=page_size
    )


@client_router.post(
    "/documents", response_model=DocumentOut, status_code=201, name="upload_client_document"
)
@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    project_id: uuid.UUID, file: FileParam, user: CurrentUser, session: SessionDep
) -> DocumentOut:
    """One file per request. Allowed: documents, spreadsheets, images, PDFs, text, audio; at most
    MAX_UPLOAD_MB."""
    return await documents.add_document(session, user, project_id, file)


@client_router.get("/documents/{document_id}/download", name="download_client_document")
@router.get("/documents/{document_id}/download")
async def download_document(
    project_id: uuid.UUID, document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> FileResponse:
    """The file itself, always as a download (logged). 404 for a removed document."""
    return await documents.download_document(session, user, project_id, document_id)


@client_router.delete("/documents/{document_id}", status_code=204, name="remove_client_document")
@router.delete("/documents/{document_id}", status_code=204)
async def remove_document(
    project_id: uuid.UUID, document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    """Only people with the uploader's role (`can_remove` in the list)."""
    await documents.remove_document(session, user, project_id, document_id)


@client_router.get("/messages", response_model=MessageListOut, name="list_client_messages")
@router.get("/messages", response_model=MessageListOut)
async def list_messages(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    before: Annotated[
        uuid.UUID | None, Query(description="Only messages older than this one.")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessageListOut:
    """The newest messages, oldest first. For older ones send the first id as `before`."""
    return await messages.list_messages(session, user, project_id, before=before, limit=limit)


@client_router.post(
    "/messages", response_model=MessageOut, status_code=201, name="post_client_message"
)
@router.post("/messages", response_model=MessageOut, status_code=201)
async def post_message(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    id: Annotated[
        uuid.UUID | None,
        Form(description="Chosen by the sender. Sending it again returns the saved message."),
    ] = None,
    body: Annotated[
        str, Form(description="At most 10,000 characters."), AfterValidator(clean_message)
    ] = "",
    document_ids: Annotated[
        list[uuid.UUID] | None, Form(description="Documents of this project to attach.")
    ] = None,
    files: Annotated[
        list[UploadFile] | None, File(description="New files; they become project documents.")
    ] = None,
) -> MessageOut:
    """Text, files, or both. At most 20 files, MAX_UPLOAD_MB each and MAX_MESSAGE_UPLOAD_MB
    together. The sender is the signed-in user."""
    return await messages.post_message(
        session,
        user,
        project_id,
        message_id=id or uuid.uuid4(),
        body=body,
        document_ids=document_ids,
        files=files,
    )
