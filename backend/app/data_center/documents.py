"""Documents of a client project: add, list, download, remove.

Files use the shared upload checks and storage of tasks and change requests (`store_upload`:
allowed types, MAX_UPLOAD_MB, not empty; random storage key). Uploads, downloads and removals are
in the audit log.
"""

import uuid
from datetime import UTC, datetime

from fastapi import UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.common.enums import DataCenterRole
from app.common.validation import like_escape
from app.core import storage
from app.core.errors import AppError
from app.data_center.access import DataCenterAccess, resolve_access
from app.data_center.models import ProjectDocument
from app.data_center.schemas import DocumentListOut, DocumentOut, PersonOut
from app.notifications import events as notifications
from app.projects.models import Project
from app.tasks.details import content_type_for, store_upload
from app.users.models import User


def _out(document: ProjectDocument, uploader: User, access: DataCenterAccess) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        file_name=document.file_name,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        uploaded_by=PersonOut(
            id=uploader.id, name=uploader.name, role=DataCenterRole(document.uploader_role)
        ),
        created_at=document.created_at,
        can_remove=access.may_remove(document) and access.is_open,
    )


def _audit(session: AsyncSession, user: User, action: str, document: ProjectDocument) -> None:
    record_audit(
        session,
        user,
        f"project_document.{action}",
        "project_document",
        document.id,
        project_id=document.project_id,
        after={"file": document.file_name, "size": document.size_bytes},
    )


async def _get(session: AsyncSession, project: Project, document_id: uuid.UUID) -> ProjectDocument:
    document = await session.get(ProjectDocument, document_id)
    if document is None or document.project_id != project.id or document.archived_at is not None:
        raise AppError(404, "NOT_FOUND", "Document not found.")
    return document


async def list_documents(
    session: AsyncSession,
    user: User,
    project_id: uuid.UUID,
    *,
    q: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> DocumentListOut:
    """Newest first, files attached to messages included. `q` matches the file name or the name of
    the person who added it, over all of the project's documents."""
    access = await resolve_access(session, user, project_id)
    found = (
        select(ProjectDocument, User)
        .join(User, User.id == ProjectDocument.uploaded_by)
        .where(
            ProjectDocument.project_id == access.project.id, ProjectDocument.archived_at.is_(None)
        )
    )
    if q and q.strip():
        pattern = f"%{like_escape(q.strip())}%"
        found = found.where(
            or_(
                ProjectDocument.file_name.ilike(pattern, escape="\\"),
                User.name.ilike(pattern, escape="\\"),
            )
        )
    total = await session.scalar(
        select(func.count()).select_from(found.with_only_columns(ProjectDocument.id).subquery())
    )
    rows = await session.execute(
        found.order_by(ProjectDocument.created_at.desc(), ProjectDocument.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return DocumentListOut(
        items=[_out(document, uploader, access) for document, uploader in rows.all()],
        total=total or 0,
        page=page,
        page_size=page_size,
        can_upload=access.is_open,
    )


async def add_document(
    session: AsyncSession, user: User, project_id: uuid.UUID, upload: UploadFile
) -> DocumentOut:
    """One file per call. When anything fails after the file is stored, the file goes too."""
    access = await resolve_access(session, user, project_id, writable=True)
    document = await save_file(session, user, access, upload)
    try:
        await notifications.project_document_added(session, user, document)
        await session.commit()
    except BaseException:
        storage.discard(document.storage_key)
        raise
    await session.refresh(document)
    return _out(document, user, access)


async def save_file(
    session: AsyncSession, user: User, access: DataCenterAccess, upload: UploadFile
) -> ProjectDocument:
    """Check and store one file with its document row and audit entry. Nothing is committed: until
    then the caller discards the stored file when a later step fails."""
    name, storage_key, size = await store_upload(upload)
    try:
        document = ProjectDocument(
            project_id=access.project.id,
            file_name=name,
            storage_key=storage_key,
            content_type=content_type_for(name),
            size_bytes=size,
            uploaded_by=user.id,
            uploader_role=access.role.value,
        )
        session.add(document)
        await session.flush()
        _audit(session, user, "uploaded", document)
    except BaseException:
        storage.discard(storage_key)
        raise
    return document


async def download_document(
    session: AsyncSession, user: User, project_id: uuid.UUID, document_id: uuid.UUID
) -> FileResponse:
    """Access is checked again on every download, and the download is logged."""
    access = await resolve_access(session, user, project_id)
    document = await _get(session, access.project, document_id)
    path = storage.path_for(document.storage_key)
    if not path.is_file():
        raise AppError(404, "FILE_MISSING", "The stored file is missing.")
    _audit(session, user, "downloaded", document)
    await session.commit()
    return FileResponse(
        path,
        media_type=document.content_type,
        filename=document.file_name,  # always a download, never shown inline
        headers={"X-Content-Type-Options": "nosniff"},
    )


async def remove_document(
    session: AsyncSession, user: User, project_id: uuid.UUID, document_id: uuid.UUID
) -> None:
    """Hide the document from the list. The stored file and the messages it is attached to stay."""
    access = await resolve_access(session, user, project_id, writable=True)
    document = await _get(session, access.project, document_id)
    if not access.may_remove(document):
        raise AppError(
            403, "FORBIDDEN", "Only people with the role of the uploader can remove this document."
        )
    document.archived_at = datetime.now(UTC)
    _audit(session, user, "removed", document)
    await session.commit()
