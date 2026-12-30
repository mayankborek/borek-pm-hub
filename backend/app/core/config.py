"""Application settings, loaded from environment variables (and a local .env file)."""

import uuid
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["local", "test", "staging", "production"] = "local"
    # "dev" = pick a seeded user (local only). "local" = email + password, signed bearer token.
    # "entra" = Microsoft sign-in for Borek staff AND email + password for everyone else (clients,
    # outside people, the break-glass admin), side by side (Mayank 30.11.2026).
    auth_mode: Literal["dev", "local", "entra"] = "dev"
    # Signs the access tokens of the password sign-in (AUTH_MODE=local and entra). At least 32
    # characters; keep it secret.
    secret_key: str = ""

    # Microsoft Entra ID (AUTH_MODE=entra). None of these are secrets: the backend only checks
    # Microsoft's signature with Microsoft's public keys.
    # Directory (tenant) ID of Borek's Microsoft 365. Only accounts of this tenant can sign in.
    entra_tenant_id: str = ""
    # Application (client) ID of the "Borek Flow API" app registration: the token audience.
    entra_api_client_id: str = ""
    # Application (client) ID of the "Borek Flow Web" app registration (the frontend's MSAL).
    entra_spa_client_id: str = ""
    # Scope the frontend asks for. Empty = api://<entra_api_client_id>/access_as_user.
    entra_api_scope: str = ""
    # Only changed by tests.
    entra_authority_host: str = "https://login.microsoftonline.com"

    # Email (invite links, password reset). "log" writes emails to the log instead of sending
    # them (local development and tests; outside those only recipient + subject are logged).
    # "graph" sends through Microsoft 365 (Graph API) from a shared mailbox.
    mail_mode: Literal["log", "graph"] = "log"
    # The shared mailbox that sends, e.g. no-reply@boreksolutions.com.
    mail_sender: str = ""
    # App registration "Borek Flow Mailer": allowed to send as mail_sender only (Exchange RBAC
    # for Applications). The secret goes into the server's env file only, never into git.
    mail_client_id: str = ""
    mail_client_secret: str = ""
    # Empty = entra_tenant_id.
    mail_tenant_id: str = ""
    # How long a "forgot password" link works.
    password_reset_minutes: int = 60
    access_token_minutes: int = 480
    # "Keep me signed in on this device" ticked at password sign-in (Mayank 14.12.2026): the token
    # lasts this many days instead of access_token_minutes. Signing out, a new password or a
    # deactivated account still ends it at once.
    remember_me_days: int = 7
    # Sign-in is blocked for `lockout_minutes` after `max_failed_logins` wrong passwords in a row.
    # 15 (Mayank 11.12.2026, was 5): people mistype; the per-IP sign-in limit still slows guessing.
    max_failed_logins: int = 15
    lockout_minutes: int = 15
    # Sign-in attempts per client IP per minute (per worker process); 0 turns the limit off.
    login_rate_limit_per_minute: int = 10
    # True only when the API is reachable through a reverse proxy alone (prod compose): then the
    # client IP is read from X-Forwarded-For instead of the proxy's own address.
    trust_proxy_headers: bool = False

    database_url: str = "postgresql+asyncpg://pmhub:change-me@localhost:5432/pmhub"
    # Optional PostgreSQL CA bundle (for verified Supabase TLS connections).
    db_ssl_ca_path: str = "certs/supabase-ca.crt"
    db_pool_size: int = 10
    db_max_overflow: int = 5
    # Queries running longer than this are cancelled by PostgreSQL (protects the pool).
    db_statement_timeout_ms: int = 30000

    # Task attachments (files) are stored in this folder; a Docker volume keeps them.
    upload_dir: str = "uploads"
    max_upload_mb: int = 25
    # All files of one Data Management Center message together: they travel in one request, so
    # this stays under the 50 MB that nginx lets through.
    max_message_upload_mb: int = 45

    # Reports of the type "Other (AI)" are written by Claude. Empty = the type stays a report of
    # free notes and nothing is sent to Anthropic. The key is secret: server env file only.
    anthropic_api_key: str = ""
    # AI reports one person can generate in 24 hours (each one costs money).
    ai_reports_per_day: int = 30

    # Project Offers of Pre-Projects are read by OpenAI (app/preprojects/ai_extract.py). Empty key =
    # off, and nothing is sent. The key is secret: server env file only. Not related to AI_* above
    # and below, which are for the reports.
    openai_api_key: str = ""
    offer_extraction_model: str = "gpt-6-luna"

    # Comma-separated list of allowed frontend origins.
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    log_level: str = "INFO"

    # Address of the web app, used to build invite links. Empty = the first CORS origin.
    frontend_url: str = ""
    # How long an invite link works (days). 30 decided by Mayank 25.11.2026: people may open it
    # late; the PM / admin can always send a new link (the old one then stops working).
    invite_valid_days: int = 30

    # AI-written "Other" reports (app/core/ai.py). "off" = not set up: generating one from a prompt
    # answers 503 AI_NOT_CONFIGURED and everything else works as before. "openai" = the OpenAI
    # format (OpenAI or Azure OpenAI), "anthropic" = the Anthropic format.
    ai_provider: Literal["off", "openai", "anthropic"] = "off"
    # The provider's key. Goes into the server's env file only, never into git.
    ai_api_key: str = ""
    # Model (Azure OpenAI: deployment) name. No default on purpose: someone has to choose it.
    ai_model: str = ""
    # Empty = the provider's public address. Azure: https://<resource>.openai.azure.com/openai/v1
    ai_base_url: str = ""
    # Whole call. Below the 60 s after which nginx gives up on the API.
    ai_timeout_seconds: float = Field(default=50, gt=0, le=300)
    # Longest answer, including the model's own reasoning where it has any.
    ai_max_output_tokens: int = Field(default=8000, ge=500, le=64_000)
    # Project data sent with one request, in characters (about 4 per token).
    ai_max_context_chars: int = Field(default=40_000, ge=5_000, le=400_000)
    # Paid calls one person can start per hour, and calls running at the same time (both per worker
    # process, like the sign-in limit); 0 turns a limit off.
    ai_reports_per_hour: int = Field(default=10, ge=0)
    ai_max_concurrent: int = Field(default=3, ge=0)

    @property
    def ai_configured(self) -> bool:
        return self.ai_provider != "off"

    @property
    def ai_url(self) -> str:
        public = {
            "openai": "https://api.openai.com/v1",
            "anthropic": "https://api.anthropic.com/v1",
        }
        return (self.ai_base_url.strip() or public.get(self.ai_provider, "")).rstrip("/")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def invite_base_url(self) -> str:
        base = self.frontend_url.strip() or (
            self.cors_origin_list[0] if self.cors_origin_list else ""
        )
        return base.rstrip("/")

    @property
    def password_sign_in(self) -> bool:
        """Email + password sign-in, invite links and change password are available."""
        return self.auth_mode in ("local", "entra")

    @property
    def microsoft_sign_in(self) -> bool:
        return self.auth_mode == "entra"

    @property
    def entra_scope(self) -> str:
        return self.entra_api_scope.strip() or f"api://{self.entra_api_client_id}/access_as_user"

    @property
    def entra_authority(self) -> str:
        return f"{self.entra_authority_host.rstrip('/')}/{self.entra_tenant_id}"

    @property
    def entra_issuer(self) -> str:
        """Issuer of v2.0 access tokens (the API app registration must ask for version 2)."""
        return f"{self.entra_authority}/v2.0"

    @property
    def entra_jwks_url(self) -> str:
        return f"{self.entra_authority}/discovery/v2.0/keys"

    @property
    def entra_audiences(self) -> list[str]:
        """Microsoft writes either the client ID or the Application ID URI into `aud`."""
        return [self.entra_api_client_id, f"api://{self.entra_api_client_id}"]

    @property
    def mail_tenant(self) -> str:
        return self.mail_tenant_id.strip() or self.entra_tenant_id.strip()

    @property
    def sends_real_email(self) -> bool:
        return self.mail_mode == "graph"

    @property
    def password_reset_available(self) -> bool:
        """Self-service "forgot password": needs password sign-in and a way to deliver the link
        (real email, or the log while developing locally)."""
        return self.password_sign_in and (
            self.sends_real_email or self.environment in ("local", "test")
        )

    @model_validator(mode="after")
    def _forbid_dev_auth_in_production(self) -> Self:
        if self.environment == "production" and self.auth_mode == "dev":
            raise ValueError("AUTH_MODE=dev is not allowed when ENVIRONMENT=production")
        return self

    @model_validator(mode="after")
    def _require_secret_for_local_auth(self) -> Self:
        if self.password_sign_in and len(self.secret_key) < 32:
            raise ValueError(
                f"AUTH_MODE={self.auth_mode} needs SECRET_KEY with at least 32 characters"
            )
        return self

    @model_validator(mode="after")
    def _require_entra_settings(self) -> Self:
        if not self.microsoft_sign_in:
            return self
        missing = [
            name.upper()
            for name in ("entra_tenant_id", "entra_api_client_id", "entra_spa_client_id")
            if not _is_uuid(getattr(self, name))
        ]
        if missing:
            raise ValueError(
                "AUTH_MODE=entra needs these set to the IDs from the Entra admin center: "
                + ", ".join(missing)
            )
        return self

    @model_validator(mode="after")
    def _require_mail_settings(self) -> Self:
        if self.mail_mode != "graph":
            return self
        problems = []
        if "@" not in self.mail_sender:
            problems.append("MAIL_SENDER")
        if not _is_uuid(self.mail_client_id):
            problems.append("MAIL_CLIENT_ID")
        if not self.mail_client_secret.strip():
            problems.append("MAIL_CLIENT_SECRET")
        if not _is_uuid(self.mail_tenant):
            problems.append("MAIL_TENANT_ID (or ENTRA_TENANT_ID)")
        if problems:
            raise ValueError("MAIL_MODE=graph needs these set: " + ", ".join(problems))
        return self

    @model_validator(mode="after")
    def _require_ai_settings(self) -> Self:
        if not self.ai_configured:
            return self
        problems = [n.upper() for n in ("ai_api_key", "ai_model") if not getattr(self, n).strip()]
        if not self.ai_url.startswith("https://"):
            problems.append("AI_BASE_URL (must start with https://)")
        if problems:
            raise ValueError(
                f"AI_PROVIDER={self.ai_provider} needs these set: " + ", ".join(problems)
            )
        return self


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value.strip())
    except ValueError:
        return False
    return True


@lru_cache
def get_settings() -> Settings:
    return Settings()
