"""
alya_gmail.py - read-only Gmail for Alya (Google Gmail API, OAuth 2.0 installed-app flow).

ONE-TIME SETUP (Google requires this; Alya cannot do it for you):
  1. Google Cloud Console -> create a project -> enable the "Gmail API".
  2. Configure the OAuth consent screen, and add your own Google address as a test user.
  3. Credentials -> Create credentials -> OAuth client ID -> type "Desktop app" -> download the JSON.
  4. Save that file as  gmail_client_secret.json  in Alya's data folder (%APPDATA%\\Alya).
Then say "Alya, connect my Gmail". A browser opens; approve READ-ONLY access.

Alya asks for gmail.readonly only. She cannot send, delete or change email.
Your password is never requested. The sign-in token is encrypted with Windows DPAPI
(tied to your Windows user account) when running on Windows.
"""
from __future__ import annotations

import ctypes
import html
import json
import os
import re
import sys
import threading
import time
from ctypes import wintypes
from email.utils import parseaddr

from alya_memory import MemoryStore, data_dir
from alya_resilience import call_with_backoff

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CLIENT_FILE = "gmail_client_secret.json"
TOKEN_FILE = "gmail_token.bin"
IMPORTANT_THRESHOLD = 3
SEARCH_QUERY = "is:unread newer_than:3d"

URGENT_WORDS = (
    "urgent", "asap", "action required", "deadline", "due today", "due tomorrow", "overdue",
    "final notice", "past due", "security alert", "suspicious", "password reset", "verify your",
    "invoice", "payment", "interview", "offer letter", "contract", "confirm your", "expires today",
)
LOW_SIGNAL_SENDERS = ("no-reply", "noreply", "donotreply", "newsletter", "marketing", "promo", "digest")


class GmailError(Exception):
    """Message is written to be spoken or shown to you as-is."""


# ---- secret storage (Windows DPAPI; owner-only file permissions elsewhere) -------------
class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()
    func = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    if not func(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("Windows could not protect or unprotect Alya's Gmail token.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def _save_secret(name: str, text: str) -> None:
    raw = text.encode("utf-8")
    if sys.platform == "win32":
        raw = _dpapi(raw, encrypt=True)
    path = data_dir() / name
    path.write_bytes(raw)
    if sys.platform != "win32":
        os.chmod(path, 0o600)


def _load_secret(name: str) -> str | None:
    path = data_dir() / name
    if not path.exists():
        return None
    raw = path.read_bytes()
    if sys.platform == "win32":
        raw = _dpapi(raw, encrypt=False)
    return raw.decode("utf-8")


def disconnect() -> bool:
    """Forget the saved Gmail sign-in on this PC. Does not change anything in your Google account."""
    path = data_dir() / TOKEN_FILE
    if path.exists():
        path.unlink()
        return True
    return False


# ---- status ----------------------------------------------------------------------------
def status() -> dict:
    client_ready = (data_dir() / CLIENT_FILE).exists()
    signed_in = (data_dir() / TOKEN_FILE).exists()
    if signed_in:
        message = "Signed in with read-only access. It's verified the first time Alya checks your mail."
    elif client_ready:
        message = "Setup file found. Say 'connect my Gmail' to sign in."
    else:
        message = f"Not set up yet. Save {CLIENT_FILE} in {data_dir()} (see the README)."
    return {"client_file": client_ready, "signed_in": signed_in, "message": message}


# ---- sign-in ----------------------------------------------------------------------------
def connect() -> str:
    """Run the browser sign-in. Blocks until you approve or cancel. Only reports success after the token is saved."""
    client_path = data_dir() / CLIENT_FILE
    if not client_path.exists():
        raise GmailError(f"I can't connect Gmail yet. Save {CLIENT_FILE} in {data_dir()} first.")
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as e:
        raise GmailError("The Gmail libraries aren't installed. Run setup again.") from e
    flow = InstalledAppFlow.from_client_secrets_file(str(client_path), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    if not creds or not creds.refresh_token:
        raise GmailError("Google didn't give Alya a long-term sign-in. Remove Alya from your Google "
                         "account's connected apps, then connect again.")
    _save_secret(TOKEN_FILE, creds.to_json())
    return "Gmail is connected. I can read your email, but I can't send, delete or change it."


def _service():
    text = _load_secret(TOKEN_FILE)
    if not text:
        raise GmailError("Gmail isn't connected yet. Say 'connect my Gmail'.")
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as e:
        raise GmailError("The Gmail libraries aren't installed. Run setup again.") from e
    creds = Credentials.from_authorized_user_info(json.loads(text), SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise GmailError("Gmail sign-in has expired. Say 'connect my Gmail' again.")
        try:
            creds.refresh(Request())
        except Exception as e:
            raise GmailError("Gmail access was revoked or expired. Say 'connect my Gmail' again.") from e
        _save_secret(TOKEN_FILE, creds.to_json())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


# ---- importance -------------------------------------------------------------------------
def score_message(item: dict, vip_senders=()) -> tuple[int, list[str]]:
    """Heuristic importance score. Gmail's own IMPORTANT/STARRED flags count most."""
    labels = set(item.get("labels") or [])
    sender = (item.get("from") or "").lower()
    text = f"{item.get('subject', '')} {item.get('snippet', '')}".lower()
    score, reasons = 0, []
    if "IMPORTANT" in labels:
        score += 2
        reasons.append("Gmail marked it important")
    if "STARRED" in labels:
        score += 2
        reasons.append("you starred it")
    if any(v and v.lower() in sender for v in vip_senders):
        score += 3
        reasons.append("from someone you flagged")
    hits = [w for w in URGENT_WORDS if w in text][:2]
    for w in hits:
        score += 2
        reasons.append(f"mentions '{w}'")
    if any(s in sender for s in LOW_SIGNAL_SENDERS):
        score -= 2
    if "CATEGORY_PROMOTIONS" in labels or "CATEGORY_SOCIAL" in labels:
        score -= 2
    return score, reasons


def sender_name(from_header: str) -> str:
    name, address = parseaddr(from_header or "")
    return name or address or "Unknown sender"


def _headers(payload: dict) -> dict:
    return {h.get("name", "").lower(): h.get("value", "") for h in payload.get("headers", [])}


def check_unread(store: MemoryStore, limit: int = 15, service=None) -> list[dict]:
    """Unread recent mail, most important first. Read-only: uses metadata and Gmail's preview text."""
    svc = service or _service()
    vip = store.get_pref("gmail_vip_senders", []) or []
    listing = call_with_backoff(lambda: svc.users().messages().list(
        userId="me", q=SEARCH_QUERY, maxResults=limit).execute(), tries=3, base=1.5)
    items = []
    for ref in listing.get("messages", []) or []:
        msg = call_with_backoff(lambda ref=ref: svc.users().messages().get(
            userId="me", id=ref["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"]).execute(), tries=3, base=1.5)
        headers = _headers(msg.get("payload", {}))
        item = {
            "id": msg.get("id", ref["id"]),
            "from": headers.get("from", ""),
            "sender": sender_name(headers.get("from", "")),
            "subject": headers.get("subject", "") or "(no subject)",
            "date": headers.get("date", ""),
            "snippet": html.unescape(msg.get("snippet", "")),
            "labels": msg.get("labelIds", []),
        }
        item["score"], item["reasons"] = score_message(item, vip)
        item["important"] = item["score"] >= IMPORTANT_THRESHOLD
        items.append(item)
    items.sort(key=lambda m: m["score"], reverse=True)
    return items


def speak_summary(item: dict) -> str:
    """One short spoken line about an email."""
    preview = item["snippet"][:140].rstrip()
    line = f"Email from {item['sender']}: {item['subject']}."
    return f"{line} {preview}" if preview else line


class GmailMonitor(threading.Thread):
    """Background poller. Announces only NEW important mail, once per message.

    The first run quietly records what is already unread, so starting Alya doesn't read
    out days of old email.
    """

    def __init__(self, store: MemoryStore, notify, interval: int = 300, min_interval: int = 60):
        super().__init__(daemon=True, name="alya-gmail")
        self.store = store
        self.notify = notify                       # notify(text, speak)
        self.interval = max(min_interval, int(interval))
        self.min_interval = min_interval
        self._stop = threading.Event()
        self.last_check: float | None = None
        self.last_error = ""

    def stop(self):
        self._stop.set()

    def run(self):
        delay = 20                                  # let the rest of Alya start first
        while not self._stop.wait(delay):
            try:
                self.poll_once()
                self.last_error = ""
                delay = self.interval
            except GmailError as e:
                self.last_error = str(e)
                delay = min(self.interval * 2, 1800)
            except Exception as e:                  # never let the monitor die silently
                self.last_error = f"Gmail check failed: {e}"
                delay = min(self.interval * 2, 1800)

    def poll_once(self, service=None) -> list[dict]:
        baseline = not self.store.get_pref("gmail_baseline_done", False)
        items = check_unread(self.store, limit=25, service=service)
        self.last_check = time.time()
        announce = []
        for item in items:
            if not self.store.mark_seen("gmail", item["id"]):
                continue                            # already handled earlier
            if item["important"] and not baseline:
                announce.append(item)
        if baseline:
            self.store.set_pref("gmail_baseline_done", True)
        self.store.prune_seen("gmail")
        for item in announce:
            self.notify(f"Important email from {item['sender']}: {item['subject']}", speak_summary(item))
        return announce
