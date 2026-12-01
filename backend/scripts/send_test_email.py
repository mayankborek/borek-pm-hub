"""Send one test email with the server's mail settings, to check MAIL_MODE=graph works.

Run on the server (inside the api container) or locally from the backend folder:
    python -m scripts.send_test_email you@boreksolutions.com
Prints "sent" or the reason it failed (the details are in the log above it).
"""

import argparse
import asyncio
import sys

from app.core import mail
from app.core.config import get_settings


async def main(to: str) -> int:
    settings = get_settings()
    email = mail.Email(
        to=to,
        subject="Borek Flow test email",
        text="This is a test email from Borek Flow. Email sending works.",
        html="<p>This is a test email from Borek Flow. Email sending works.</p>",
    )
    print(f"MAIL_MODE={settings.mail_mode}, sender={settings.mail_sender or '-'}")
    if await mail.send(email, settings):
        print("sent" if settings.sends_real_email else "written to the log (MAIL_MODE=log)")
        return 0
    print("FAILED: see the log lines above")
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("to", help="Recipient email address")
    sys.exit(asyncio.run(main(parser.parse_args().to)))
