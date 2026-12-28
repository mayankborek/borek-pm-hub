import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.common.enums import DataCenterRole
from app.common.validation import clean_optional_text

MAX_MESSAGE = 10_000
MAX_ATTACHMENTS = 20


class PersonOut(BaseModel):
    """Name and role only: clients read these lists too, so no email address."""

    id: uuid.UUID
    name: str
    role: DataCenterRole = Field(description="Their role when they added it.")


class DocumentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    size_bytes: int
    uploaded_by: PersonOut
    created_at: datetime
    can_remove: bool = Field(description="You have the uploader's role and the project is open.")


class DocumentListOut(BaseModel):
    items: list[DocumentOut] = Field(description="Newest first.")
    total: int = Field(description="Documents matching the search (all pages).")
    page: int
    page_size: int
    can_upload: bool = Field(description="False on a cancelled or archived project.")


def clean_message(value: str) -> str:
    """Text is optional (a message can be files only), so blank becomes ''."""
    value = value.replace("\r\n", "\n")  # browsers send form fields with CRLF
    return clean_optional_text(value, max_length=MAX_MESSAGE, label="Message") or ""


class MessageAttachmentOut(BaseModel):
    document_id: uuid.UUID
    file_name: str
    content_type: str
    size_bytes: int
    removed: bool = Field(description="The document was removed: it can not be downloaded.")


class MessageOut(BaseModel):
    id: uuid.UUID
    body: str = Field(description="Plain text; '' when the message has only files.")
    sender: PersonOut
    attachments: list[MessageAttachmentOut]
    created_at: datetime


class MessageListOut(BaseModel):
    items: list[MessageOut] = Field(description="Oldest first.")
    has_older: bool = Field(description="Ask again with `before` = the id of the first item.")
    can_send: bool = Field(description="False on a cancelled or archived project.")
