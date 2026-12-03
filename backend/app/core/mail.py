"""Sending email: invite links and password reset links.

MAIL_MODE=graph sends through Microsoft 365 with the Graph API, from one shared mailbox
(MAIL_SENDER), as the app registration "Borek Flow Mailer" (client credentials). Exchange limits
that app to the one mailbox, so it cannot send as anyone else (Mayank 30.11.2026).

MAIL_MODE=log only writes the email to the log: locally and in tests the whole email, elsewhere
just recipient and subject (a link in a log would work like a password).

`send()` never raises: a failed email is logged and the request that caused it still succeeds
(the link is also shown to the administrator in the API response). Call it after the database
commit, e.g. as a FastAPI background task, so nobody gets an email about something undone.
"""

import logging
import time
from dataclasses import dataclass

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

GRAPH_URL = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str  # plain-text version, also what the log shows
    html: str


class MailError(Exception):
    pass


# (tenant, client ID) -> (access token, monotonic time it stops being used)
_tokens: dict[tuple[str, str], tuple[str, float]] = {}


async def _graph_token(client: httpx.AsyncClient, settings: Settings) -> str:
    key = (settings.mail_tenant, settings.mail_client_id)
    cached = _tokens.get(key)
    if cached and cached[1] > time.monotonic():
        return cached[0]
    response = await client.post(
        f"{settings.entra_authority_host.rstrip('/')}/{settings.mail_tenant}/oauth2/v2.0/token",
        data={
            "client_id": settings.mail_client_id,
            "client_secret": settings.mail_client_secret,
            "scope": GRAPH_SCOPE,
            "grant_type": "client_credentials",
        },
    )
    if response.status_code != 200:
        raise MailError(f"token request failed with HTTP {response.status_code}")
    body = response.json()
    token = str(body["access_token"])
    # Renew a few minutes early.
    _tokens[key] = (token, time.monotonic() + max(int(body.get("expires_in", 3600)) - 300, 60))
    return token


async def _send_graph(email: Email, settings: Settings) -> None:
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        token = await _graph_token(client, settings)
        response = await client.post(
            f"{GRAPH_URL}/users/{settings.mail_sender}/sendMail",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "message": {
                    "subject": email.subject,
                    "body": {"contentType": "HTML", "content": email.html},
                    "toRecipients": [{"emailAddress": {"address": email.to}}],
                },
                "saveToSentItems": False,
            },
        )
        if response.status_code == 401:
            _tokens.pop((settings.mail_tenant, settings.mail_client_id), None)
        if response.status_code != 202:
            raise MailError(f"sendMail failed with HTTP {response.status_code}")


def _send_log(email: Email, settings: Settings) -> None:
    if settings.environment in ("local", "test"):
        logger.info(
            "Email (not sent, MAIL_MODE=log) to %s: %s\n%s", email.to, email.subject, email.text
        )
    else:
        logger.info("Email (not sent, MAIL_MODE=log) to %s: %s", email.to, email.subject)


async def deliver(email: Email, settings: Settings) -> None:
    """Send one email or raise. Tests replace this function."""
    if settings.mail_mode == "graph":
        await _send_graph(email, settings)
    else:
        _send_log(email, settings)


async def send(email: Email, settings: Settings) -> bool:
    """Send one email; False (and a log line) when it failed. Never raises."""
    try:
        await deliver(email, settings)
    except Exception:
        logger.exception("Email %r to %s could not be sent", email.subject, email.to)
        return False
    return True
