"""Sending email from the team Gmail (an action: only called after the human approves).

Why the Gmail API and not the usual mail port (SMTP): hosting services like Hugging Face
Spaces block the mail ports (25, 465, 587), and some home and university networks do too.
The Gmail API works over HTTPS (port 443), like every other tool we use, so it works anywhere.

How it works: Google gives our app a long-lived "refresh token" once (scripts/gmail_authorize.py).
Each time we send, we swap it for a short-lived "access token" (valid ~1 hour, kept in memory),
then hand Gmail the finished message. The app can ONLY send mail (scope gmail.send): it cannot
read the inbox. There is NO automatic retry of a send: if a send fails halfway, trying again
could deliver the same alert twice. The caller decides whether to try again.
"""
from __future__ import annotations

import base64
import html as html_lib
import mimetypes
import re
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from app import config
from app.tools.common import ToolError, http_json, tool

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
FROM_NAME = "Flood-Guardian (visionZ)"
TIMEOUT_S = 30
MAX_RECIPIENTS = 5
MAX_ATTACHMENTS_MB = 5           # our PDFs are tiny; this keeps one request small
EMAIL_PATTERN = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}$")


def _recipients(to) -> list[str]:
    addresses = [to] if isinstance(to, str) else list(to or [])
    addresses = [a.strip() for a in addresses if a and a.strip()]
    if not addresses:
        raise ToolError("no recipient")
    if len(addresses) > MAX_RECIPIENTS:
        raise ToolError(f"too many recipients ({len(addresses)}), the limit is {MAX_RECIPIENTS}")
    for a in addresses:
        if not EMAIL_PATTERN.match(a):
            raise ToolError(f"not an email address: {a!r}")
    return addresses


def _plain_text(html: str) -> str:
    """A readable text version of the HTML, for email apps that don't show HTML."""
    text = re.sub(r"(?i)<br\s*/?>|</p>|</h\d>|</li>|</tr>", "\n", html)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _build_message(sender: str, to: list[str], subject: str, html: str, attachments) -> EmailMessage:
    if not subject or "\n" in subject or "\r" in subject:
        raise ToolError("the subject must be one line and not empty")
    msg = EmailMessage()
    msg["From"] = formataddr((FROM_NAME, sender))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain="flood-guardian.local")
    msg.set_content(_plain_text(html))           # part 1: plain text
    msg.add_alternative(html, subtype="html")    # part 2: the same message as HTML (shown by most apps)

    total = 0
    for item in attachments or []:
        path = Path(item)
        if not path.is_file():
            raise ToolError(f"attachment not found: {path.name}")
        data = path.read_bytes()
        total += len(data)
        if total > MAX_ATTACHMENTS_MB * 1024 * 1024:
            raise ToolError(f"attachments are bigger than {MAX_ATTACHMENTS_MB} MB")
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        maintype, subtype = kind.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=path.name)
    return msg


_token = {"value": "", "expires": 0.0}     # the short-lived access token, kept in memory


def _access_token() -> str:
    """Swap the refresh token from .env for an access token (or reuse the one we have)."""
    if _token["value"] and time.time() < _token["expires"]:
        return _token["value"]
    settings = {k: config.get(k).strip() for k in ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN")}
    missing = [k for k, v in settings.items() if not v]
    if missing:
        raise ToolError(f"empty in .env: {', '.join(missing)} (see scripts/gmail_authorize.py)")
    try:
        answer = http_json("POST", TOKEN_URL, data={
            "client_id": settings["GMAIL_CLIENT_ID"], "client_secret": settings["GMAIL_CLIENT_SECRET"],
            "refresh_token": settings["GMAIL_REFRESH_TOKEN"], "grant_type": "refresh_token"})
    except ToolError as e:
        if "invalid_grant" in str(e):
            raise ToolError("Google refused the refresh token (expired or cancelled): "
                            "run  python scripts/gmail_authorize.py  again")
        raise ToolError(f"could not get a Google access token: {e}")
    _token["value"] = answer["access_token"]
    _token["expires"] = time.time() + int(answer.get("expires_in", 3600)) - 60   # renew a minute early
    return _token["value"]


@tool("gmail api")
def send_email(to, subject: str, html: str, attachments=None) -> dict:
    """Send one email from the team Gmail. `to` is one address or a list; `attachments` are file paths."""
    recipients = _recipients(to)
    sender = config.get("EMAIL_FROM").strip()
    if not sender:
        raise ToolError("EMAIL_FROM is empty in .env")
    msg = _build_message(sender, recipients, subject, html, attachments)
    token = _access_token()

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()      # Gmail wants the whole message in base64url
    try:
        sent = http_json("POST", SEND_URL, headers={"Authorization": f"Bearer {token}"},
                         json={"raw": raw}, timeout=TIMEOUT_S, retries=0)   # never resend automatically
    except ToolError as e:
        raise ToolError(f"Gmail did not send it: {e}")

    return {"to": recipients, "subject": subject, "gmail_id": sent.get("id"),
            "attachments": [Path(a).name for a in attachments or []]}
