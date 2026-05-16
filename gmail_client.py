"""
Gmail OAuth 2.0 client.

Auth flow (installed-app / "loopback" OAuth):
  1. First run: google_auth_oauthlib opens a local browser tab.
     You approve access → Google redirects to localhost with a code.
     The library exchanges the code for access + refresh tokens and
     writes them to token.json.
  2. Later runs: google.oauth2.credentials.Credentials loads token.json
     and calls refresh() automatically when the access token expires
     (access tokens last ~1 hour; refresh tokens last until revoked).

credentials.json  ← your app's OAuth client ID/secret (from Google Cloud Console)
token.json        ← your personal access + refresh tokens (auto-generated)
"""

import os
import base64
import email as email_lib
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# The scopes define exactly what permissions we ask for.
# gmail.readonly is the principle of least privilege — we never need to send/delete.
# If you change this list after token.json exists, delete token.json and re-auth.
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

BASE_DIR = Path(__file__).parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"


def get_gmail_service():
    """
    Returns an authenticated Gmail API service object.

    The Credentials object is a state machine:
      - valid=True, expired=False  → use as-is
      - valid=False, expired=True, refresh_token exists → call .refresh()
      - no token.json at all → run the full InstalledAppFlow browser dance
    """
    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            # Silent refresh — no browser needed
            creds.refresh(Request())
        else:
            # First-time auth — opens browser tab, blocks until user approves
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE), SCOPES
            )
            # port=0 lets the OS pick a free port for the loopback redirect
            creds = flow.run_local_server(port=0)

        # Persist so we don't re-auth on every run
        TOKEN_FILE.write_text(creds.to_json())

    # build() calls the Gmail Discovery API to get the service schema,
    # then returns a Resource object with methods like .users().messages().list()
    return build("gmail", "v1", credentials=creds)


def fetch_unread_emails(max_results: int = 10) -> list[dict]:
    """
    Returns a list of unread emails, each with:
      id, subject, sender, snippet, date

    Gmail's API is two-step:
      1. messages.list() → just a list of {id, threadId} — no content
      2. messages.get(id) → full message with headers + payload
    We batch the gets but keep it simple here with a loop.
    """
    service = get_gmail_service()

    try:
        # labelIds=["UNREAD"] filters server-side — much faster than fetching all
        result = (
            service.users()
            .messages()
            .list(userId="me", labelIds=["UNREAD"], maxResults=max_results)
            .execute()
        )
    except HttpError as e:
        raise RuntimeError(f"Gmail API error listing messages: {e}") from e

    messages = result.get("messages", [])
    if not messages:
        return []

    emails = []
    for msg_ref in messages:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=msg_ref["id"], format="metadata",
                 metadataHeaders=["Subject", "From", "Date"])
            .execute()
        )
        headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
        emails.append({
            "id": msg["id"],
            "subject": headers.get("Subject", "(no subject)"),
            "sender": headers.get("From", "(unknown)"),
            "date": headers.get("Date", ""),
            "snippet": msg.get("snippet", ""),
        })

    return emails


def fetch_email_by_id(email_id: str) -> dict:
    """
    Returns the full plain-text body of a specific email.

    Gmail stores messages as a MIME tree. The payload has a mimeType and
    optionally nested parts. We walk the tree looking for text/plain parts.
    If none exist (HTML-only email) we fall back to text/html.

    Body data is base64url-encoded — we decode with urlsafe_b64decode.
    """
    service = get_gmail_service()

    try:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=email_id, format="full")
            .execute()
        )
    except HttpError as e:
        raise RuntimeError(f"Gmail API error fetching message {email_id}: {e}") from e

    headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}

    body = _extract_body(msg["payload"])

    return {
        "id": email_id,
        "subject": headers.get("Subject", "(no subject)"),
        "sender": headers.get("From", "(unknown)"),
        "date": headers.get("Date", ""),
        "body": body,
    }


def _extract_body(payload: dict) -> str:
    """Walk the MIME tree and return decoded text content."""
    mime_type = payload.get("mimeType", "")

    # Leaf node with data
    if "data" in payload.get("body", {}):
        raw = payload["body"]["data"]
        decoded = base64.urlsafe_b64decode(raw + "==").decode("utf-8", errors="replace")
        if "html" in mime_type:
            return f"[HTML content — {len(decoded)} chars]\n" + decoded[:2000]
        return decoded

    # Multipart — recurse into parts, prefer text/plain
    parts = payload.get("parts", [])
    plain = next((p for p in parts if p.get("mimeType") == "text/plain"), None)
    if plain:
        return _extract_body(plain)

    # Fallback: first part that has a body
    for part in parts:
        result = _extract_body(part)
        if result:
            return result

    return "(no readable body)"
