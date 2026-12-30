"""Documents on a Pre-Project (BF-AT-06): upload, list, download.

The Manager, the Administrator and the record's PM and AM list and download (other Account Managers
see the record and its offer, not these files); whoever may edit it uploads (Manager, the record's
PM). Developers and clients never get here (403). Files use the shared upload checks and storage of
tasks and change requests (`store_upload`: allowed types, MAX_UPLOAD_MB, not empty; random storage
key). Upload, list and download are in the audit log. Nothing here touches the Project Offer or its
versions.
"""

import uuid

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.core.errors import AppError
from app.organisations.schemas import PersonBrief
from app.preprojects import access
from app.preprojects.models import PreProject, PreProjectDocument
from app.preprojects.schemas import DocumentList, DocumentOut
from app.tasks.details import content_type_for, store_upload
from app.users.models import User

MAX_LIST_ITEMS = 500


async def _record(session: AsyncSession, record_id: uuid.UUID) -> PreProject:
    record = await session.get(PreProject, record_id)
    if record is None:
        raise AppError(404, "NOT_FOUND", "This Pre-Project does not exist.")
    return record


async def _out(session: AsyncSession, docs: list[PreProjectDocument]) -> list[DocumentOut]:
    ids = {d.uploaded_by for d in docs}
    users = (
        {u.id: u for u in (await session.scalars(select(User).where(User.id.in_(ids)))).all()}
        if ids
        else {}
    )
    return [
        DocumentOut(
            id=d.id,
            file_name=d.file_name,
            content_type=d.content_type,
            size_bytes=d.size_bytes,
            uploaded_by=(
                PersonBrief(id=u.id, name=u.name, email=u.email)
                if (u := users.get(d.uploaded_by))
                else None
            ),
            created_at=d.created_at,
        )
        for d in docs
    ]


async def list_documents(session: AsyncSession, user: User, record_id: uuid.UUID) -> DocumentList:
    record = await _record(session, record_id)
    access.require_view_documents(user, record)
    docs = (
        await session.scalars(
            select(PreProjectDocument)
            .where(PreProjectDocument.pre_project_id == record.id)
            .order_by(PreProjectDocument.created_at.desc(), PreProjectDocument.id)
            .limit(MAX_LIST_ITEMS)
        )
    ).all()
    record_audit(
        session, user, "pre_project.documents_viewed", "pre_project", record.id,
        after={"code": record.code},
    )  # fmt: skip
    can_upload = access.can_edit(user, record)
    items = await _out(session, list(docs))
    await session.commit()
    return DocumentList(items=items, can_upload=can_upload)


async def upload_document(
    session: AsyncSession, user: User, record_id: uuid.UUID, upload: UploadFile
) -> DocumentOut:
    record = await _record(session, record_id)
    access.require_edit(user, record)
    name, key, size = await store_upload(upload)
    doc = PreProjectDocument(
        pre_project_id=record.id,
        file_name=name,
        storage_key=key,
        content_type=content_type_for(name),
        size_bytes=size,
        uploaded_by=user.id,
    )
    session.add(doc)
    await session.flush()
    record_audit(
        session, user, "pre_project.document_uploaded", "pre_project", record.id,
        after={"code": record.code, "document": str(doc.id), "file": name, "size": size},
    )  # fmt: skip
    await session.commit()
    await session.refresh(doc)
    return (await _out(session, [doc]))[0]


async def get_for_download(
    session: AsyncSession, user: User, record_id: uuid.UUID, document_id: uuid.UUID
) -> PreProjectDocument:
    """Same access as listing the documents; the download is logged with user and time."""
    record = await _record(session, record_id)
    access.require_view_documents(user, record)
    doc = await session.get(PreProjectDocument, document_id)
    if doc is None or doc.pre_project_id != record.id:
        raise AppError(404, "NOT_FOUND", "This document does not exist.")
    record_audit(
        session, user, "pre_project.document_downloaded", "pre_project", record.id,
        after={"code": record.code, "document": str(doc.id), "file": doc.file_name},
    )  # fmt: skip
    await session.commit()
    return doc
