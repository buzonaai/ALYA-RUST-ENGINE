"""Conversation commands and persistence for Alya 3.0.

Conversations are stored in their own SQLite file, separate from personal memory. This module only handles the
conversation commands (new, list, open, search, rename, delete) and records each turn. Safety gating and tool
permissions already live in alya_interpret, alya_tasks and alya_tools, and are not duplicated here.
"""

from __future__ import annotations

import re
import threading

import alya_conversations

_STORE = None
_LOCK = threading.Lock()
_STATE = {"listed": [], "pending_delete": None}

_COMMANDS = (
    (re.compile(r"^\s*(?:start|open|create|make) (?:a )?new (?:chat|conversation)\b|^\s*new chat\s*[.!]?\s*$", re.I), "new"),
    (re.compile(r"^\s*(?:list|show) (?:my )?(?:conversations|chats)\b", re.I), "list"),
    (re.compile(r"^\s*(?:search|find) (?:my )?(?:conversations|chats) (?:for|about) (.+?)[.!?]*\s*$", re.I), "search"),
    (re.compile(r"^\s*(?:rename|retitle) (?:this|the current) (?:conversation|chat) (?:to|as) (.+?)[.!?]*\s*$", re.I), "rename"),
    (re.compile(r"^\s*delete (?:this|the current) (?:conversation|chat)\s*[.!?]*\s*$", re.I), "delete_current"),
    (re.compile(r"^\s*delete (?:conversation|chat) (\d+)\s*[.!?]*\s*$", re.I), "delete_num"),
    (re.compile(r"^\s*(?:open|continue|go back to|resume) (?:conversation|chat) (\d+)\s*[.!?]*\s*$", re.I), "open_num"),
)
_CONFIRM = {"yes", "yeah", "yep", "yes please", "confirm", "do it"}


def store() -> alya_conversations.ConversationStore:
    global _STORE
    with _LOCK:
        if _STORE is None:
            _STORE = alya_conversations.ConversationStore(alya_conversations.default_path())
        return _STORE


def use_store(s) -> None:
    """Replace the store (tests, or another data location)."""
    global _STORE
    _STORE = s


def log_message(role: str, text: str) -> bool:
    """Record one turn in the current conversation. Never raises into the chat loop."""
    try:
        s = store()
        return s.append(s.current(), role, text)
    except Exception:                                  # noqa: BLE001
        return False


def conversation_command(text: str) -> str | None:
    """Returns a reply when the message is a conversation command or a confirmation of a pending delete."""
    try:
        low = (text or "").strip().lower().strip(" .!?")
        if _STATE["pending_delete"]:
            if low in _CONFIRM:
                cid = _STATE["pending_delete"]
                _STATE["pending_delete"] = None
                title = store().title(cid)
                return f"Deleted '{title}'." if store().delete(cid) else "That conversation no longer exists."
            _STATE["pending_delete"] = None            # any other reply cancels the pending delete
        for pattern, kind in _COMMANDS:
            m = pattern.match(text or "")
            if m:
                return _run(kind, m)
    except Exception:                                  # noqa: BLE001
        return None
    return None


def _listed(n: int):
    listed = _STATE["listed"]
    return listed[n - 1] if 1 <= n <= len(listed) else None


def _run(kind: str, m) -> str:
    s = store()
    if kind == "new":
        s.new()
        return "Started a new conversation."
    if kind == "list":
        rows = s.list(10)
        _STATE["listed"] = [r["id"] for r in rows]
        if not rows:
            return "You have no saved conversations yet."
        return "Your recent conversations: " + " ".join(
            f"{i}. {r['title']} ({r['messages']} messages)." for i, r in enumerate(rows, 1))
    if kind == "search":
        hits = s.search(m.group(1))
        if not hits:
            return f"I found no conversations mentioning '{m.group(1).strip()}'."
        return "I found: " + " ".join(f"{h['title']}." for h in hits[:5])
    if kind == "rename":
        return "Renamed this conversation." if s.rename(s.current(), m.group(1)) else "That title is empty."
    if kind == "delete_current":
        cid = s.current()
        _STATE["pending_delete"] = cid
        return f"Delete '{s.title(cid)}'? Say yes to confirm. Nothing is deleted until you do."
    if kind == "delete_num":
        cid = _listed(int(m.group(1)))
        if cid is None:
            return "List your conversations first, then pick a number."
        _STATE["pending_delete"] = cid
        return f"Delete '{s.title(cid)}'? Say yes to confirm. Nothing is deleted until you do."
    if kind == "open_num":
        cid = _listed(int(m.group(1)))
        if cid is None:
            return "List your conversations first, then pick a number."
        s.set_current(cid)
        recent = s.messages(cid, offset=max(0, s.count(cid) - 3), limit=3)
        preview = " ".join(f"{r['role']}: {r['content'][:120]}" for r in recent)
        return f"Opened '{s.title(cid)}'. Last messages: {preview}"
    return ""
