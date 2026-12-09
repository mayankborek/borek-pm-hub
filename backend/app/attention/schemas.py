import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.attention.models import MAX_OPEN, MAX_TEXT, AttentionState, AttentionType
from app.common.validation import clean_optional_text
from app.organisations.schemas import PersonBrief

# Set by PATCH: a resolved item is final, so resolving has its own call.
OpenState = Literal["open", "communicated"]


def _clean(value: str | None) -> str | None:
    cleaned = clean_optional_text(value, max_length=MAX_TEXT, label="Text")
    if value is not None and cleaned is None:
        raise ValueError("Text cannot be empty.")
    return cleaned


class AttentionItemOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    text: str
    type: AttentionType
    state: AttentionState
    created_by: PersonBrief | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    resolved_by: PersonBrief | None
    version: int


class AttentionListOut(BaseModel):
    items: list[AttentionItemOut] = Field(
        description="Open and communicated first (oldest first), then resolved (newest first)."
    )
    open_count: int = Field(description="Open + communicated items (the limit counts these).")
    limit: int = Field(default=MAX_OPEN, description="Most open + communicated items allowed.")
    can_edit: bool = Field(description="True only for a PM who leads this project.")


class AttentionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_TEXT + 100)
    type: AttentionType
    state: OpenState = "open"

    _clean_text = field_validator("text")(_clean)


class AttentionUpdate(BaseModel):
    """Send `version` plus only what changes. Resolved items cannot be changed (409)."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    text: str | None = Field(default=None, max_length=MAX_TEXT + 100)
    type: AttentionType | None = None
    state: OpenState | None = Field(
        default=None, description="open or communicated; resolve with POST .../resolve."
    )

    _clean_text = field_validator("text")(_clean)

    @model_validator(mode="after")
    def _not_null(self) -> "AttentionUpdate":
        for name in ("text", "type", "state"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null.")
        return self


class VersionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class AttentionHistoryEntry(BaseModel):
    at: datetime
    actor: PersonBrief | None
    action: str = Field(description="created, updated, resolved or archived.")
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class AttentionHistoryOut(BaseModel):
    items: list[AttentionHistoryEntry] = Field(description="Oldest first.")
