"""The conversation of a client project: one per project, text plus attached project documents.

A message arrives with its new files in one request and is saved in one transaction: message, file
rows, links, audit and notifications, or nothing. The sender's app picks the message id and repeats
it when it tries again, so a message whose answer got lost is never saved twice.
"""

import uuid

from fastapi import UploadFile
from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import DataCenterRole
from app.core import storage
from app.core.errors import AppError
from app.data_center.access import resolve_access
from app.data_center.documents import save_file
from app.data_center.models import (
    ProjectDocument,
    ProjectMessage,
    ProjectMessageAttachment,
)
from app.data_center.schemas import (
    MAX_ATTACHMENTS,
    MessageAttachmentOut,
    MessageListOut,
    MessageOut,
    PersonOut,
)
from app.notifications import events as notifications
from app.users.models import User


async def _attached(
    session: AsyncSession, message_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[MessageAttachmentOut]]:
    found: dict[uuid.UUID, list[MessageAttachmentOut]] = {i: [] for i in message_ids}
    if not message_ids:
        return found
    rows = await session.execute(
        select(ProjectMessageAttachment.message_id, ProjectDocument)
        .join(ProjectDocument, ProjectDocument.id == ProjectMessageAttachment.document_id)
        .where(ProjectMessageAttachment.message_id.in_(message_ids))
        .order_by(ProjectDocument.created_at, ProjectDocument.file_name, ProjectDocument.id)
    )
    for message_id, document in rows.all():
        found[message_id].append(
            MessageAttachmentOut(
                document_id=document.id,
                file_name=document.file_name,
                content_type=document.content_type,
                size_bytes=document.size_bytes,
                removed=document.archived_at is not None,
            )
        )
    return found


def _out(
    message: ProjectMessage, sender: User, attachments: list[MessageAttachmentOut]
) -> MessageOut:
    return MessageOut(
        id=message.id,
        body=message.body,
        sender=PersonOut(id=sender.id, name=sender.name, role=DataCenterRole(message.sender_role)),
        attachments=attachments,
        created_at=message.created_at,
    )


async def list_messages(
    session: AsyncSession,
    user: User,
    project_id: uuid.UUID,
    *,
    before: uuid.UUID | None = None,
    limit: int = 50,
) -> MessageListOut:
    """The newest `limit` messages, or the newest before the message `before`; oldest first."""
    access = await resolve_access(session, user, project_id)
    found = (
        select(ProjectMessage, User)
        .join(User, User.id == ProjectMessage.sender_id)
        .where(ProjectMessage.project_id == access.project.id)
        .order_by(ProjectMessage.created_at.desc(), ProjectMessage.id.desc())
        .limit(limit + 1)  # one more, to know whether there are older ones
    )
    if before is not None:
        mark = await session.get(ProjectMessage, before)
        if mark is None or mark.project_id != access.project.id:
            raise AppError(404, "NOT_FOUND", "Message not found.")
        found = found.where(
            tuple_(ProjectMessage.created_at, ProjectMessage.id) < tuple_(mark.created_at, mark.id)  # type: ignore[arg-type]
        )
    newest_first = (await session.execute(found)).all()
    rows = newest_first[:limit][::-1]
    attached = await _attached(session, [message.id for message, _ in rows])
    return MessageListOut(
        items=[_out(message, sender, attached[message.id]) for message, sender in rows],
        has_older=len(newest_first) > limit,
        can_send=access.is_open,
    )


def _invalid(field: str, issue: str, message: str) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        "The request is not valid.",
        [{"field": field, "issue": issue, "message": message}],
    )


async def _attachable(
    session: AsyncSession, project_id: uuid.UUID, document_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """The documents to attach; 422 when one is unknown, removed or of another project."""
    wanted = set(document_ids)
    if not wanted:
        return wanted
    usable = set(
        await session.scalars(
            select(ProjectDocument.id)
            .where(
                ProjectDocument.id.in_(wanted),
                ProjectDocument.project_id == project_id,
                ProjectDocument.archived_at.is_(None),
            )
            .with_for_update(read=True)  # nobody removes it while we attach it
        )
    )
    if usable != wanted:
        raise _invalid(
            "document_ids", "unknown_document", "Only documents of this project can be attached."
        )
    return wanted


async def _already_sent(
    session: AsyncSession, user: User, project_id: uuid.UUID, message_id: uuid.UUID
) -> MessageOut | None:
    message = await session.get(ProjectMessage, message_id)
    if message is None:
        return None
    if message.project_id != project_id or message.sender_id != user.id:
        raise AppError(409, "MESSAGE_ID_TAKEN", "This message id is already in use.")
    return _out(message, user, (await _attached(session, [message.id]))[message.id])


async def post_message(
    session: AsyncSession,
    user: User,
    project_id: uuid.UUID,
    *,
    message_id: uuid.UUID,
    body: str = "",
    document_ids: list[uuid.UUID] | None = None,
    files: list[UploadFile] | None = None,
) -> MessageOut:
    """`files` are new and become project documents; `document_ids` are there already."""
    files = files or []
    access = await resolve_access(session, user, project_id, writable=True)
    if sent := await _already_sent(session, user, project_id, message_id):
        return sent
    if not (body or files or document_ids):
        raise _invalid("body", "empty", "Write a message or attach a file.")
    if len(files) + len(set(document_ids or [])) > MAX_ATTACHMENTS:
        raise _invalid("files", "too_many", f"Attach at most {MAX_ATTACHMENTS} files.")
    attached = await _attachable(session, project_id, document_ids or [])

    message = ProjectMessage(
        id=message_id,
        project_id=project_id,
        sender_id=user.id,
        sender_role=access.role.value,
        body=body,
    )
    session.add(message)
    try:
        await session.flush()
    except IntegrityError:
        # The same message arrived twice at once: this one waited for the other to be saved.
        await session.rollback()
        await session.refresh(user)
        if sent := await _already_sent(session, user, project_id, message_id):
            return sent
        raise

    stored: list[str] = []
    try:
        for file in files:
            try:
                document = await save_file(session, user, access, file)
            except AppError as refused:  # say which of the files it was
                refused.details = [
                    *(refused.details or []),
                    {"field": "files", "issue": "refused_file", "message": file.filename or ""},
                ]
                raise
            stored.append(document.storage_key)
            attached.add(document.id)
        session.add_all(
            ProjectMessageAttachment(
                message_id=message.id, document_id=document_id, project_id=project_id
            )
            for document_id in attached
        )
        await session.flush()
        attachments = (await _attached(session, [message.id]))[message.id]
        await notifications.project_message_posted(
            session, user, message, [a.file_name for a in attachments]
        )
        await session.commit()
    except BaseException:
        for storage_key in stored:
            storage.discard(storage_key)
        raise
    await session.refresh(message)
    return _out(message, user, attachments)
