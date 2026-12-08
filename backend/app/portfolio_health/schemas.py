import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.common.enums import ProjectRole
from app.common.validation import clean_optional_text
from app.organisations.schemas import PersonBrief
from app.portfolio_health.models import (
    MAX_BLOCKER_NOTE,
    MAX_CLIENT_REASON,
    BlockerStatus,
    ClientStatus,
)

VERSION_HELP = (
    "The `version` from the last GET. 0 while the board was never saved (the first save "
    "creates it). Another version: 409 VERSION_CONFLICT, reload."
)


class PartStamp(BaseModel):
    """Who saved this part last and when; both null = never saved."""

    updated_at: datetime | None
    updated_by: PersonBrief | None
    stale: bool = Field(
        description="True when this part was never saved or not saved for 14 days or more."
    )


class ClientStatusOut(PartStamp):
    project_id: uuid.UUID
    client_status: ClientStatus
    client_reason: str | None
    version: int = Field(description="Shared by both parts of the board; send it back to save.")
    can_edit: bool = Field(description="True only for a PM who leads this project.")


class ClientStatusUpdate(BaseModel):
    """Replaces the client part: status and reason (blank or null clears the reason)."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0, description=VERSION_HELP)
    client_status: ClientStatus
    client_reason: str | None = None

    @field_validator("client_reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=MAX_CLIENT_REASON, label="Reason")


class BoardMember(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    project_role: ProjectRole


class TeamBlockerOut(PartStamp):
    project_id: uuid.UUID
    members: list[BoardMember] = Field(description="Project members, by name.")
    no_developer: bool = Field(description="True when no member has the project role developer.")
    blocker_status: BlockerStatus
    blocker_note: str | None
    version: int = Field(description="Shared by both parts of the board; send it back to save.")
    can_edit: bool = Field(description="True only for a PM who leads this project.")


class TeamBlockerUpdate(BaseModel):
    """Send `version` plus the fields that change. Null or blank `blocker_note` clears it."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0, description=VERSION_HELP)
    blocker_status: BlockerStatus | None = None
    blocker_note: str | None = None

    @field_validator("blocker_note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_optional_text(value, max_length=MAX_BLOCKER_NOTE, label="Note")

    @model_validator(mode="after")
    def _status_not_null(self) -> "TeamBlockerUpdate":
        if "blocker_status" in self.model_fields_set and self.blocker_status is None:
            raise ValueError("blocker_status cannot be null.")
        return self
