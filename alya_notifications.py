"""
alya_notifications.py - WhatsApp alerts from Windows notifications (official Windows API).

What this does:
  * Reads the toast notifications Windows is already showing you, through the
    Windows UserNotificationListener API, and picks out the ones from WhatsApp.
  * Announces each new one once, with the sender and a short preview if Windows exposes them.

What this does NOT do:
  * It never logs in to WhatsApp, reads WhatsApp's files or database, uses browser cookies,
    or automates your account. A notification usually shows only the sender and a short preview,
    so Alya cannot read whole conversations this way.

Requirements (checked on your PC, not assumed):
  * Windows 10 version 1809 or newer.
  * Notification access turned on for apps in Windows Settings.
  * The 'winrt' packages from requirements.txt. Whether an unpackaged Python script is allowed
    to use this API depends on your Windows build; if it isn't, Alya says so and the feature stays off.
"""
from __future__ import annotations

import asyncio
import re
import threading
import time

from alya_memory import MemoryStore

WHATSAPP_RE = re.compile(r"whatsapp", re.I)
PREVIEW_CHARS = 200


class NotificationAccessError(RuntimeError):
    """Windows did not allow Alya to read notifications. Message is safe to show or speak."""


def extract_whatsapp(record: dict) -> dict | None:
    """Return a tidy WhatsApp alert from one raw notification record, or None for other apps."""
    app = str(record.get("app") or "")
    if not WHATSAPP_RE.search(app):
        return None
    texts = [str(t).strip() for t in (record.get("texts") or []) if t and str(t).strip()]
    sender = texts[0] if texts else "someone"
    preview = " ".join(texts[1:])[:PREVIEW_CHARS] if len(texts) > 1 else ""
    key = str(record.get("id") or f"{sender}|{preview}")
    return {"key": key, "sender": sender, "preview": preview}


def fetch_windows_notifications() -> list[dict]:
    """Read the toast notifications currently visible to this app. Windows only.

    Raises NotificationAccessError if Windows refuses access, or ImportError if the winrt packages are missing.
    """
    from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
    from winrt.windows.ui.notifications.management import (
        UserNotificationListener,
        UserNotificationListenerAccessStatus,
    )

    async def _read():
        listener = UserNotificationListener.current
        status = await listener.request_access_async()
        if status != UserNotificationListenerAccessStatus.ALLOWED:
            raise NotificationAccessError(
                "Windows isn't letting Alya read notifications. Turn on notification access for apps "
                "in Windows Settings, then turn WhatsApp alerts on again.")
        notes = await listener.get_notifications_async(NotificationKinds.TOAST)
        binding_key = getattr(KnownNotificationBindings, "TOAST_GENERIC", None) or \
            KnownNotificationBindings.toast_generic
        out = []
        for note in notes:
            try:
                app_name = note.app_info.display_info.display_name or ""
                binding = note.notification.visual.get_binding(binding_key)
                texts = [t.text for t in binding.get_text_elements()] if binding is not None else []
                out.append({"id": str(note.id), "app": app_name, "texts": texts})
            except Exception:
                continue                             # one odd notification must not stop the rest
        return out

    return asyncio.run(_read())


class WhatsAppWatcher(threading.Thread):
    """Polls Windows notifications and announces new WhatsApp ones. Off unless you turn it on."""

    def __init__(self, store: MemoryStore, notify, fetch=fetch_windows_notifications, interval: float = 8.0):
        super().__init__(daemon=True, name="alya-whatsapp")
        self.store = store
        self.notify = notify                          # notify(text, speak)
        self.fetch = fetch
        self.interval = interval
        self._stop = threading.Event()
        self._baselined = False
        self.last_error = ""

    def stop(self):
        self._stop.set()

    def enabled(self) -> bool:
        return bool(self.store.get_pref("whatsapp_alerts", False))

    def run(self):
        while not self._stop.wait(self.interval):
            if not self.enabled():
                continue
            try:
                self.poll_once()
                self.last_error = ""
            except NotificationAccessError as e:
                self.last_error = str(e)
                self.store.set_pref("whatsapp_alerts", False)   # stop retrying until you turn it back on
                self.notify(str(e), str(e))
            except ImportError:
                self.last_error = "The WhatsApp alert libraries aren't installed. Run setup again."
                self.store.set_pref("whatsapp_alerts", False)
                self.notify(self.last_error, self.last_error)
            except Exception as e:
                self.last_error = f"Notification check failed: {e}"

    def poll_once(self) -> list[dict]:
        records = self.fetch()
        alerts = []
        for record in records:
            alert = extract_whatsapp(record)
            if alert is None:
                continue
            if not self.store.mark_seen("whatsapp", alert["key"]):
                continue
            alerts.append(alert)
        if not self._baselined:
            # First look: whatever is already on screen was seen before Alya started. Don't read it out.
            self._baselined = True
            return []
        for alert in alerts:
            text = f"WhatsApp from {alert['sender']}" + (f": {alert['preview']}" if alert["preview"] else "")
            self.notify(text, f"WhatsApp message from {alert['sender']}.")
        self.store.prune_seen("whatsapp")
        return alerts
