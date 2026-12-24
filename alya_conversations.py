"""Persistent conversations, kept apart from personal memory. Each conversation has a stable ID, a title and its
messages in order. Writes are transactional; a repeated identical message within five seconds is not stored twice."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

DEFAULT_TITLE = "New conversation"
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL, ts REAL NOT NULL, UNIQUE (conv_id, seq));
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages (conv_id, seq);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def default_path() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "Alya" / "conversations.sqlite3"


class ConversationStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- conversations -----------------------------------------------------------------------
    def new(self, title: str | None = None) -> str:
        conv_id = uuid.uuid4().hex
        now = time.time()
        with self._lock:
            self._db.execute("INSERT INTO conversations (id, title, created, updated) VALUES (?, ?, ?, ?)",
                             (conv_id, (title or DEFAULT_TITLE)[:120], now, now))
            self._set_meta("current", conv_id)
            self._db.commit()
        return conv_id

    def current(self) -> str:
        with self._lock:
            row = self._db.execute("SELECT value FROM meta WHERE key = 'current'").fetchone()
            if row and self._exists(row["value"]):
                return row["value"]
        return self.new()

    def set_current(self, conv_id: str) -> bool:
        with self._lock:
            if not self._exists(conv_id):
                return False
            self._set_meta("current", conv_id)
            self._db.commit()
            return True

    def exists(self, conv_id: str) -> bool:
        with self._lock:
            return self._exists(conv_id)

    def title(self, conv_id: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT title FROM conversations WHERE id = ?", (conv_id,)).fetchone()
            return row["title"] if row else None

    def list(self, limit: int = 20, offset: int = 0) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT c.id, c.title, c.updated, COUNT(m.id) AS messages FROM conversations c "
                "LEFT JOIN messages m ON m.conv_id = c.id GROUP BY c.id ORDER BY c.updated DESC LIMIT ? OFFSET ?",
                (limit, offset)).fetchall()
        return [dict(r) for r in rows]

    def rename(self, conv_id: str, title: str) -> bool:
        title = (title or "").strip()[:120]
        if not title:
            return False
        with self._lock:
            cur = self._db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, conv_id))
            self._db.commit()
            return cur.rowcount == 1

    def delete(self, conv_id: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            if self._get_meta("current") == conv_id:
                self._db.execute("DELETE FROM meta WHERE key = 'current'")
            self._db.commit()
            return cur.rowcount == 1

    # ---- messages ----------------------------------------------------------------------------
    def append(self, conv_id: str, role: str, content: str) -> bool:
        content = (content or "").strip()
        if not content:
            return False
        now = time.time()
        with self._lock:
            if not self._exists(conv_id):
                return False
            last = self._db.execute("SELECT role, content, ts, seq FROM messages WHERE conv_id = ? "
                                    "ORDER BY seq DESC LIMIT 1", (conv_id,)).fetchone()
            if last and last["role"] == role and last["content"] == content and now - last["ts"] < 5:
                return False                               # duplicate guard
            seq = (last["seq"] if last else 0) + 1
            self._db.execute("INSERT INTO messages (conv_id, seq, role, content, ts) VALUES (?, ?, ?, ?, ?)",
                             (conv_id, seq, role, content, now))
            title_row = self._db.execute("SELECT title FROM conversations WHERE id = ?", (conv_id,)).fetchone()
            new_title = title_row["title"]
            if role == "user" and new_title == DEFAULT_TITLE:
                new_title = (content[:57] + "...") if len(content) > 60 else content
            self._db.execute("UPDATE conversations SET updated = ?, title = ? WHERE id = ?", (now, new_title, conv_id))
            self._db.commit()
            return True

    def messages(self, conv_id: str, offset: int = 0, limit: int = 50) -> list[dict]:
        """Pages through a conversation. Long conversations are never loaded whole."""
        with self._lock:
            rows = self._db.execute("SELECT seq, role, content, ts FROM messages WHERE conv_id = ? "
                                    "ORDER BY seq LIMIT ? OFFSET ?", (conv_id, limit, offset)).fetchall()
        return [dict(r) for r in rows]

    def count(self, conv_id: str) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM messages WHERE conv_id = ?",
                                        (conv_id,)).fetchone()[0])

    def search(self, query: str, limit: int = 20) -> list[dict]:
        like = f"%{(query or '').strip()}%"
        if like == "%%":
            return []
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT c.id, c.title, c.updated FROM conversations c "
                "LEFT JOIN messages m ON m.conv_id = c.id "
                "WHERE c.title LIKE ? OR m.content LIKE ? ORDER BY c.updated DESC LIMIT ?",
                (like, like, limit)).fetchall()
            out = []
            for r in rows:
                hit = self._db.execute("SELECT content FROM messages WHERE conv_id = ? AND content LIKE ? "
                                       "ORDER BY seq LIMIT 1", (r["id"], like)).fetchone()
                out.append({"id": r["id"], "title": r["title"], "updated": r["updated"],
                            "snippet": (hit["content"][:120] if hit else "")})
            return out

    def integrity_ok(self) -> bool:
        with self._lock:
            return self._db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    # ---- helpers (call with the lock held) ---------------------------------------------------
    def _exists(self, conv_id: str) -> bool:
        return self._db.execute("SELECT 1 FROM conversations WHERE id = ?", (conv_id,)).fetchone() is not None

    def _set_meta(self, key: str, value: str) -> None:
        self._db.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (key, value))

    def _get_meta(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None
