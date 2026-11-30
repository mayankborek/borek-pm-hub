"""Shared input checks. Every free-text field and paging parameter goes through these."""

import re
import unicodedata
from datetime import date
from typing import Annotated

import phonenumbers
from fastapi import Query

MAX_PAGE = 100_000
MAX_PAGE_SIZE = 200
MIN_DATE = date(2000, 1, 1)
MAX_DATE = date(2100, 12, 31)

PageParam = Annotated[int, Query(ge=1, le=MAX_PAGE)]
PageSizeParam = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]

_ALLOWED_CONTROL = {"\n", "\r", "\t"}


def has_control_chars(value: str, *, multiline: bool = False) -> bool:
    """True for NUL and other control characters (Postgres rejects NUL with a 500)."""
    for char in value:
        if unicodedata.category(char) in ("Cc", "Cs") and not (
            multiline and char in _ALLOWED_CONTROL
        ):
            return True
    return False


def clean_text(value: str, *, label: str = "Value", multiline: bool = False) -> str:
    """Strip, reject blank text and control characters."""
    value = value.strip()
    if not value:
        raise ValueError(f"{label} is required.")
    if has_control_chars(value, multiline=multiline):
        raise ValueError(f"{label} contains characters that are not allowed.")
    return value


def clean_optional_text(
    value: str | None, *, max_length: int, label: str = "Value", multiline: bool = True
) -> str | None:
    """Like clean_text, but blank becomes None and the length is checked after stripping."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if has_control_chars(value, multiline=multiline):
        raise ValueError(f"{label} contains characters that are not allowed.")
    if len(value) > max_length:
        raise ValueError(f"{label} can have at most {max_length} characters.")
    return value


# Characters people type in a phone number. Checked before parsing, because the parser would
# also accept letters (vanity numbers such as +1 800 FLOWERS) and extensions.
_PHONE_CHARS = re.compile(r"^[0-9+()\-./ ]{3,50}$")
PHONE_EXAMPLE = "+49 151 23456789"


def clean_phone(value: str | None) -> str | None:
    """Blank means no number. Otherwise a real number for its country, written with `+` and the
    country code (no country is guessed), returned in E.164 (`+4915123456789`). Rules per
    country come from Google's libphonenumber (BE-04, Mayank 27.11.2026)."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not _PHONE_CHARS.fullmatch(value):
        raise ValueError("Use digits, spaces and + ( ) - . / in a phone number.")
    if not value.startswith("+"):
        raise ValueError(f"Start with + and the country code, e.g. {PHONE_EXAMPLE}.")
    try:
        number = phonenumbers.parse(value, None)
    except phonenumbers.NumberParseException:
        number = None
    if number is None or number.extension or not phonenumbers.is_valid_number(number):
        raise ValueError(
            f"Enter a valid phone number for its country, with + and the country code, "
            f"e.g. {PHONE_EXAMPLE}."
        )
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")


def clean_email(value: str) -> str:
    """Trim and lower-case an email address, and reject anything that is not plainly one.

    Emails are stored in lower case so two accounts can never differ only by letter case.
    """
    value = value.strip().lower()
    if len(value) > 320 or has_control_chars(value) or not _EMAIL.match(value):
        raise ValueError("Enter a valid email address.")
    return value


def check_date(value: date | None, label: str) -> date | None:
    if value is not None and not MIN_DATE <= value <= MAX_DATE:
        raise ValueError(f"{label} must be between {MIN_DATE.year} and {MAX_DATE.year}.")
    return value


def like_escape(text: str) -> str:
    """Make %, _ and the escape character itself literal in a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
