"""The emails the sign-in flow sends: invite link and password reset link.

English for now. Links are the same `/set-password#token=...` links the administrator sees, so
the frontend needs no new page. Sent after the commit as background tasks (app.core.mail).
"""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from fastapi import BackgroundTasks

from app.auth.invites import invite_url
from app.core import mail
from app.core.config import Settings
from app.users.models import User

PRODUCT = "Borek Flow"


@dataclass(frozen=True)
class SentLink:
    # Only when the link was not emailed: then the inviter hands it over. An emailed link goes to
    # the person alone, so the inviter cannot open it first (security review S2, 14.12.2026).
    url: str | None
    expires_at: datetime
    emailed: bool  # an email with the link was queued to a real mailbox (MAIL_MODE=graph)


def _date(value: datetime) -> str:
    return value.strftime("%d.%m.%Y")


def _html(greeting: str, paragraphs: list[str], url: str, button: str, footer: str) -> str:
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (
        '<div style="font-family:Segoe UI,Arial,sans-serif;font-size:15px;color:#1f2937;'
        'max-width:560px">'
        f"<p>{greeting}</p>{body}"
        f'<p><a href="{escape(url, quote=True)}" style="display:inline-block;padding:10px 18px;'
        'background:#1d4ed8;color:#ffffff;text-decoration:none;border-radius:6px">'
        f"{escape(button)}</a></p>"
        f'<p style="font-size:13px;color:#6b7280">If the button does not work, copy this address '
        f"into your browser:<br>{escape(url)}</p>"
        f'<p style="font-size:13px;color:#6b7280">{footer}</p></div>'
    )


def invite_email(person: User, url: str, expires_at: datetime, inviter: User | None) -> mail.Email:
    who = f"{inviter.name} has" if inviter else "You have been"
    lead = f"{who} invited you to {PRODUCT}." if inviter else f"You have been invited to {PRODUCT}."
    until = _date(expires_at)
    text = (
        f"Hello {person.name},\n\n{lead}\nSign in with this email address ({person.email}). "
        f"Choose your password here (the link works once, until {until}):\n{url}\n\n"
        f"If you did not expect this email, you can ignore it."
    )
    html = _html(
        f"Hello {escape(person.name)},",
        [
            escape(lead),
            f"You sign in with this email address (<b>{escape(person.email)}</b>). Choose your "
            f"password with the button below. The link works once, until {until}.",
        ],
        url,
        "Choose my password",
        "If you did not expect this email, you can ignore it.",
    )
    return mail.Email(to=person.email, subject=f"Your {PRODUCT} account", text=text, html=html)


def reset_email(person: User, url: str, minutes: int) -> mail.Email:
    text = (
        f"Hello {person.name},\n\nSomeone (hopefully you) asked to reset the password of your "
        f"{PRODUCT} account. Choose a new password here (the link works once, for {minutes} "
        f"minutes):\n{url}\n\nIf you did not ask for this, ignore this email: your password "
        f"stays the same."
    )
    html = _html(
        f"Hello {escape(person.name)},",
        [
            f"Someone (hopefully you) asked to reset the password of your {PRODUCT} account. "
            f"Choose a new password with the button below. The link works once, for {minutes} "
            "minutes."
        ],
        url,
        "Choose a new password",
        "If you did not ask for this, ignore this email: your password stays the same.",
    )
    return mail.Email(
        to=person.email, subject=f"Reset your {PRODUCT} password", text=text, html=html
    )


def send_invite(
    background: BackgroundTasks,
    settings: Settings,
    person: User,
    token: str,
    expires_at: datetime,
    inviter: User | None,
) -> SentLink:
    """Queue the invite email (sent after the response) and return what the API answer shows:
    the link itself only when no real email goes out. Call only after the invite is committed."""
    url = invite_url(token, settings)
    background.add_task(mail.send, invite_email(person, url, expires_at, inviter), settings)
    emailed = settings.sends_real_email
    return SentLink(url=None if emailed else url, expires_at=expires_at, emailed=emailed)
