import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.common.validation import has_control_chars


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    role: str  # "admin" | "pm" | "developer" (| "manager" | "account_manager" | "client" later)


class MembershipOut(BaseModel):
    project_id: uuid.UUID
    project_code: str
    project_name: str
    project_role: str


class MeOut(UserOut):
    is_active: bool
    # "microsoft": signs in with Microsoft and has no password here (hide password fields).
    sign_in_method: Literal["microsoft", "password"]
    memberships: list[MembershipOut]


class MicrosoftConfigOut(BaseModel):
    """What MSAL needs: PublicClientApplication({auth: {clientId, authority}}), then
    loginPopup / acquireTokenSilent with `scopes`."""

    tenant_id: str
    client_id: str
    authority: str
    scopes: list[str]


class AuthConfigOut(BaseModel):
    dev_user_picker: bool
    password_sign_in: bool
    # "Forgot password" (POST /auth/forgot-password) works: show the link on the sign-in page.
    password_reset: bool
    microsoft_sign_in: bool
    microsoft: MicrosoftConfigOut | None


class ForgotPasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)
    remember_me: bool = Field(
        default=False,
        description='"Keep me signed in on this device": the token lasts 7 days '
        "(REMEMBER_ME_DAYS) instead of 8 hours. The frontend keeps it where it survives closing "
        "the browser only when this is ticked.",
    )

    @field_validator("email")
    @classmethod
    def _plain_email(cls, value: str) -> str:
        if has_control_chars(value) or any(char.isspace() for char in value.strip()):
            raise ValueError("The email contains characters that are not allowed.")
        return value


NewPassword = Annotated[str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)]


class AcceptInviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=200)
    password: NewPassword


class AcceptInviteOut(BaseModel):
    email: str = Field(description="The account's email, so the login page can be pre-filled.")


class InviteInfoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=200)


class InviteInfoOut(BaseModel):
    """What the invite page shows before the person sets a password."""

    purpose: Literal["invite", "reset"] = Field(
        description="reset = the person asked for a new password (forgot password) or already has "
        "one: go straight to the password form. invite = a first link: greet them."
    )
    email: str
    name: str
    role: str
    role_label: str = Field(description="For example Client or Developer.")
    organisation_name: str | None = Field(description="The person's organisation, if any.")
    inviter_name: str | None = Field(description="Who created the link.")
    expires_at: datetime


class ChangePasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=200)
    new_password: NewPassword


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Seconds until the token expires.")
    user: UserOut
