"""
alya_memory.py - Alya's persistent local memory (SQLite, Python standard library only).

Alya only keeps what you ask her to keep ("remember that ..."), your app-usage counts,
your reminders and custom commands, and a short rolling chat log (200 turns, then older
turns are deleted). Passwords, card-like numbers, ID-like numbers and API keys are refused
or redacted and are never written to disk.

Everything lives in one file on this PC:  %APPDATA%\\Alya\\memory.sqlite
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

CHAT_LOG_LIMIT = 200          # rolling window; older chat turns are deleted automatically
MAX_MEMORY_CHARS = 500
WIPE_CONFIRMATION = "DELETE EVERYTHING"


def data_dir() -> Path:
    """Folder for everything Alya stores about you. Created on first use."""
    appdata = os.environ.get("APPDATA")
    path = Path(appdata) / "Alya" if appdata else Path.home() / ".alya"
    path.mkdir(parents=True, exist_ok=True)
    return path


class SensitiveDataError(ValueError):
    """Raised when text looks like a secret that must not be stored."""


class SimilarMemoryError(ValueError):
    """Raised when a new fact is almost the same as one already stored (so nothing is silently replaced)."""


SIMILAR_AT = 0.9


_SENSITIVE = [
    (re.compile(r"\b(?:password|passcode|passwd|one[- ]time code|otp|pin code)\b", re.I), "a password or code"),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "a card-like number"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "an ID-number-like value"),
    (re.compile(r"\b(?:sk|gsk|ghp|xox[bp])[-_][A-Za-z0-9_\-]{10,}\b"), "an API key or token"),
    (re.compile(r"\b(?:api[_ -]?key|secret|token)\s*[:=]\s*\S{8,}", re.I), "an API key or token"),
]


def check_sensitive(text: str) -> str | None:
    """Return a short label if the text looks secret, otherwise None."""
    for pattern, label in _SENSITIVE:
        if pattern.search(text or ""):
            return label
    return None


SCHEMA = """
CREATE TABLE IF NOT EXISTS prefs (
    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
    content TEXT NOT NULL UNIQUE, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,
    due REAL, done INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS commands (
    phrase TEXT PRIMARY KEY, action TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS app_usage (
    name TEXT PRIMARY KEY, uses INTEGER NOT NULL, last REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, content TEXT NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS seen (
    source TEXT NOT NULL, item_id TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY (source, item_id));
"""


MEMORY_BUDGET_MB_DEFAULT = 1024      # the storage ceiling for Alya's memory file; override with ALYA_MEMORY_BUDGET_MB


def storage_budget_bytes() -> int:
    try:
        mb = float(os.environ.get("ALYA_MEMORY_BUDGET_MB", MEMORY_BUDGET_MB_DEFAULT))
    except ValueError:
        mb = MEMORY_BUDGET_MB_DEFAULT
    return int(max(16.0, min(mb, 8192.0)) * 1024 * 1024)


def storage_status(path) -> dict:
    """How much of the memory budget the database files use (database plus its write-ahead files)."""
    base = Path(path)
    size = 0
    for f in (base, Path(str(base) + "-wal"), Path(str(base) + "-shm")):
        try:
            size += f.stat().st_size
        except OSError:
            pass
    budget = storage_budget_bytes()
    return {"bytes": size, "budget_bytes": budget, "percent": round(size / budget * 100, 2) if budget else 0.0,
            "over": size >= budget}


_KIND_RULES = [
    ("preference", r"\b(prefer|preference|favou?rite|i like|i love|i hate|i dislike|i don'?t like|always|never)\b"),
    ("project", r"\b(project|building|working on|startup|brand|website|app i am making|app i'm making)\b"),
    ("decision", r"\b(decided|decision|we will|we'll|agreed|we chose|we choose)\b"),
]


def infer_kind(text: str) -> str:
    """A category from the wording, so later questions can find projects, decisions and preferences."""
    t = (text or "").lower()
    for kind, pattern in _KIND_RULES:
        if re.search(pattern, t):
            return kind
    return "fact"


def intent_kinds(query: str) -> set:
    """Which categories a question is asking about."""
    q = (query or "").lower()
    kinds = set()
    if re.search(r"\bproject", q):
        kinds.add("project")
    if re.search(r"\bdecid|\bdecision|\bagreed|\bchose|\bchoose", q):
        kinds.add("decision")
    if re.search(r"\bprefer|\blike|\bfavou?rite|\btheme|\bme\b|\bmy\b", q):
        kinds |= {"preference", "pc_spec"}
    return kinds


class MemoryStore:
    """Thread-safe wrapper around one SQLite file. Safe to share between Alya's threads."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else data_dir() / "memory.sqlite"
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            cols = {r["name"] for r in self._db.execute("PRAGMA table_info(memories)")}
            if "source" not in cols:
                self._db.execute("ALTER TABLE memories ADD COLUMN source TEXT NOT NULL DEFAULT 'user'")
            if "importance" not in cols:
                self._db.execute("ALTER TABLE memories ADD COLUMN importance REAL NOT NULL DEFAULT 0.5")
            if "updated" not in cols:
                self._db.execute("ALTER TABLE memories ADD COLUMN updated REAL NOT NULL DEFAULT 0")
            self._db.commit()

    def backup_to(self, path) -> Path:
        """Write a full, consistent copy of the database file (SQLite backup API)."""
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._db.backup(target)
            finally:
                target.close()
        return dest

    def close(self):
        with self._lock:
            self._db.close()

    # ---- preferences -----------------------------------------------------------
    def set_pref(self, key: str, value) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO prefs (key, value, updated) VALUES (?, ?, ?)",
                             (key, json.dumps(value), time.time()))
            self._db.commit()

    def get_pref(self, key: str, default=None):
        with self._lock:
            row = self._db.execute("SELECT value FROM prefs WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def all_prefs(self) -> dict:
        with self._lock:
            rows = self._db.execute("SELECT key, value FROM prefs ORDER BY key").fetchall()
        return {r["key"]: json.loads(r["value"]) for r in rows}

    # ---- long-term memories (only what the user asked to keep) ------------------
    def remember(self, text: str, kind: str | None = None) -> tuple[int, bool]:
        """Store one fact. Returns (id, created). Refuses secrets and oversized text."""
        text = " ".join((text or "").split())
        if not text:
            raise ValueError("There's nothing to remember.")
        if len(text) > MAX_MEMORY_CHARS:
            raise ValueError(f"That's too long to remember ({MAX_MEMORY_CHARS} characters at most).")
        reason = check_sensitive(text)
        if reason:
            raise SensitiveDataError(f"I won't store {reason}.")
        if storage_status(self.path)["over"]:
            raise ValueError("My memory storage is full. Forget some memories, or raise ALYA_MEMORY_BUDGET_MB.")
        kind = kind or infer_kind(text)
        with self._lock:
            row = self._db.execute("SELECT id FROM memories WHERE content = ?", (text,)).fetchone()
            if row:
                return row["id"], False
            for other in self.list_memories(limit=2000):
                ratio = difflib.SequenceMatcher(None, text.lower(), other["content"].lower()).ratio()
                if ratio >= SIMILAR_AT:
                    raise SimilarMemoryError(
                        f"I already have something very similar: '{other['content']}'. "
                        "If you want it changed, tell me the new version and I'll update it.")
            cur = self._db.execute("INSERT INTO memories (kind, content, created) VALUES (?, ?, ?)",
                                   (kind, text, time.time()))
            self._db.commit()
            return cur.lastrowid, True

    def recall(self, query: str, limit: int = 5) -> list[dict]:
        """Word-overlap search over stored memories, best match first. Empty list if nothing fits."""
        words = {w for w in re.findall(r"[a-z0-9']+", (query or "").lower()) if len(w) > 2}
        if not words:
            return []
        scored = []
        for m in self.list_memories(limit=2000):
            hay = m["content"].lower()
            score = sum(1 for w in words if w in hay)
            if score:
                scored.append((score, m["created"], m))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [m for _, _, m in scored[:limit]]

    def retrieve(self, query: str, limit: int = 5) -> list[dict]:
        """Best memories for a question: word overlap, the category the question asks about, and recency."""
        words = {w for w in re.findall(r"[a-z0-9']+", (query or "").lower()) if len(w) > 2}
        wanted = intent_kinds(query)
        now = time.time()
        scored = []
        for m in self.list_memories(limit=2000):
            overlap = sum(1 for w in words if w in m["content"].lower())
            boost = 2.0 if m["kind"] in wanted else 0.0
            base = overlap * 2 + boost
            if base <= 0:
                continue                      # recency only ranks memories that already matched something
            recent = 0.5 if (now - m["created"]) < 30 * 86400 else 0.0
            scored.append((base + recent, m["created"], m))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [m for _, _, m in scored[:limit]]

    def latest_of_kind(self, kind: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT id, kind, content, created FROM memories WHERE kind = ? "
                                   "ORDER BY created DESC LIMIT 1", (kind,)).fetchone()
        return dict(row) if row else None

    def integrity_ok(self) -> bool:
        with self._lock:
            return self._db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def storage(self) -> dict:
        return storage_status(self.path)

    def context_block(self, query: str, limit: int = 5) -> str:
        """Memories relevant to a question, ready to add to the model's instructions. Empty if none fit."""
        hits = self.retrieve(query, limit=limit)
        if not hits:
            return ""
        lines = "\n".join(f"- {h['content']}" for h in hits)
        return ("Things the user asked you to remember that may be relevant (use them only where they help, "
                "and say if you are unsure they still apply):\n" + lines)

    def list_memories(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, kind, content, created FROM memories "
                                    "ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def forget(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),))
            self._db.commit()
            return cur.rowcount == 1

    def update_memory(self, memory_id: int, new_text: str) -> None:
        """Replace the wording of one stored fact. Refuses secrets and duplicates."""
        text = " ".join((new_text or "").split())
        if not text:
            raise ValueError("The new version is empty.")
        if len(text) > MAX_MEMORY_CHARS:
            raise ValueError(f"That's too long to remember ({MAX_MEMORY_CHARS} characters at most).")
        reason = check_sensitive(text)
        if reason:
            raise SensitiveDataError(f"I won't store {reason}.")
        with self._lock:
            clash = self._db.execute("SELECT id FROM memories WHERE content = ? AND id != ?",
                                     (text, int(memory_id))).fetchone()
            if clash:
                raise ValueError("I already have that exact fact.")
            cur = self._db.execute("UPDATE memories SET content = ? WHERE id = ?", (text, int(memory_id)))
            self._db.commit()
            if cur.rowcount != 1:
                raise ValueError("I couldn't find that memory any more.")

    def forget_all_memories(self) -> int:
        with self._lock:
            cur = self._db.execute("DELETE FROM memories")
            self._db.commit()
            return cur.rowcount

    # ---- to-do list ----------------------------------------------------------------
    def add_todo(self, text: str) -> int:
        text = " ".join((text or "").split())
        if not text:
            raise ValueError("What should go on the list?")
        if len(text) > MAX_MEMORY_CHARS:
            raise ValueError("That item is too long for the list.")
        with self._lock:
            cur = self._db.execute("INSERT INTO todos (text, done, created) VALUES (?, 0, ?)", (text, time.time()))
            self._db.commit()
            return cur.lastrowid

    def open_todos(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, text FROM todos WHERE done = 0 ORDER BY created").fetchall()
        return [dict(r) for r in rows]

    def complete_todo_matching(self, query: str) -> str | None:
        """Mark the open item that best matches the words given. Returns its text, or None if nothing fits."""
        q = (query or "").lower().strip()
        best, score = None, 0.0
        for item in self.open_todos():
            wanted = item["text"].lower()
            ratio = difflib.SequenceMatcher(None, q, wanted).ratio()
            if q and q in wanted:
                ratio = max(ratio, 0.95)
            if ratio > score:
                best, score = item, ratio
        if best is None or score < 0.6:
            return None
        with self._lock:
            self._db.execute("UPDATE todos SET done = 1 WHERE id = ?", (best["id"],))
            self._db.commit()
        return best["text"]

    # ---- reminders -------------------------------------------------------------
    def add_reminder(self, text: str, due: float | None = None) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO reminders (text, due, done, created) VALUES (?, ?, 0, ?)",
                                   (text.strip(), due, time.time()))
            self._db.commit()
            return cur.lastrowid

    def due_reminders(self, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        with self._lock:
            rows = self._db.execute("SELECT id, text, due FROM reminders WHERE done = 0 "
                                    "AND due IS NOT NULL AND due <= ? ORDER BY due", (now,)).fetchall()
        return [dict(r) for r in rows]

    def complete_reminder(self, reminder_id: int) -> None:
        with self._lock:
            self._db.execute("UPDATE reminders SET done = 1 WHERE id = ?", (int(reminder_id),))
            self._db.commit()

    def open_reminders(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, text, due FROM reminders WHERE done = 0 "
                                    "ORDER BY COALESCE(due, created)").fetchall()
        return [dict(r) for r in rows]

    # ---- custom commands ("when I say X, do Y") ----------------------------------
    def set_command(self, phrase: str, action: str) -> None:
        key = " ".join(phrase.lower().split())
        if not key or not action.strip():
            raise ValueError("A custom command needs a phrase and an action.")
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO commands (phrase, action, created) VALUES (?, ?, ?)",
                             (key, action.strip(), time.time()))
            self._db.commit()

    def get_command(self, phrase: str) -> str | None:
        key = " ".join(phrase.lower().split())
        with self._lock:
            row = self._db.execute("SELECT action FROM commands WHERE phrase = ?", (key,)).fetchone()
        return row["action"] if row else None

    def delete_command(self, phrase: str) -> bool:
        key = " ".join(phrase.lower().split())
        with self._lock:
            cur = self._db.execute("DELETE FROM commands WHERE phrase = ?", (key,))
            self._db.commit()
            return cur.rowcount == 1

    def list_commands(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT phrase, action FROM commands ORDER BY phrase").fetchall()
        return [dict(r) for r in rows]

    # ---- app usage --------------------------------------------------------------
    def bump_app(self, name: str) -> None:
        name = (name or "").strip().lower()
        if not name:
            return
        with self._lock:
            self._db.execute("INSERT INTO app_usage (name, uses, last) VALUES (?, 1, ?) "
                             "ON CONFLICT(name) DO UPDATE SET uses = uses + 1, last = excluded.last",
                             (name, time.time()))
            self._db.commit()

    def top_apps(self, n: int = 5) -> list[tuple[str, int]]:
        with self._lock:
            rows = self._db.execute("SELECT name, uses FROM app_usage ORDER BY uses DESC, last DESC "
                                    "LIMIT ?", (n,)).fetchall()
        return [(r["name"], r["uses"]) for r in rows]

    # ---- rolling chat log --------------------------------------------------------
    def log_turn(self, role: str, content: str) -> None:
        if check_sensitive(content):
            content = "[redacted: sensitive text]"
        with self._lock:
            self._db.execute("INSERT INTO chat_log (role, content, ts) VALUES (?, ?, ?)",
                             (role, content[:4000], time.time()))
            self._db.execute("DELETE FROM chat_log WHERE id NOT IN "
                             "(SELECT id FROM chat_log ORDER BY id DESC LIMIT ?)", (CHAT_LOG_LIMIT,))
            self._db.commit()

    def recent_turns(self, n: int = 20) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._db.execute("SELECT role, content FROM chat_log ORDER BY id DESC LIMIT ?",
                                    (n,)).fetchall()
        return [(r["role"], r["content"]) for r in reversed(rows)]

    def clear_chat_log(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM chat_log")
            self._db.commit()

    # ---- de-duplication for background sources (email, notifications) -------------
    def mark_seen(self, source: str, item_id: str) -> bool:
        """True if this item is new (and is now recorded), False if it was already handled."""
        with self._lock:
            cur = self._db.execute("INSERT OR IGNORE INTO seen (source, item_id, ts) VALUES (?, ?, ?)",
                                   (source, str(item_id), time.time()))
            self._db.commit()
            return cur.rowcount == 1

    def prune_seen(self, source: str, keep: int = 500) -> None:
        with self._lock:
            self._db.execute("DELETE FROM seen WHERE source = ? AND rowid NOT IN "
                             "(SELECT rowid FROM seen WHERE source = ? ORDER BY ts DESC LIMIT ?)",
                             (source, source, keep))
            self._db.commit()

    # ---- inspection and deletion ----------------------------------------------------
    def export_json(self, path: str | Path) -> Path:
        """Write everything Alya knows about you to a readable JSON file (chat log excluded)."""
        data = {
            "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "preferences": self.all_prefs(),
            "memories": self.list_memories(limit=10_000),
            "reminders": self.open_reminders(),
            "custom_commands": self.list_commands(),
            "top_apps": self.top_apps(50),
            "todos": self.open_todos(),
        }
        out = Path(path)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return out

    def wipe(self, confirm: str) -> None:
        """Delete all of Alya's stored data. Requires the exact confirmation phrase."""
        if confirm != WIPE_CONFIRMATION:
            raise ValueError(f"Type exactly '{WIPE_CONFIRMATION}' to wipe Alya's memory.")
        with self._lock:
            for table in ("prefs", "memories", "reminders", "commands", "app_usage", "chat_log", "seen", "todos"):
                self._db.execute(f"DELETE FROM {table}")
            self._db.commit()


def _cli(argv: list[str]) -> int:
    """Inspect, export or wipe Alya's memory from a terminal:
        python alya_memory.py show
        python alya_memory.py export C:\\path\\alya_memory.json
        python alya_memory.py wipe
    """
    import argparse
    parser = argparse.ArgumentParser(prog="alya_memory", description="Inspect or manage Alya's memory.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="list what Alya remembers")
    p_export = sub.add_parser("export", help="save everything to a JSON file")
    p_export.add_argument("path")
    sub.add_parser("wipe", help="delete all of Alya's stored data (asks you to type a confirmation)")
    p_set = sub.add_parser("set", help="change a setting, e.g. set monitor_cooldown 900 (value is read as JSON)")
    p_set.add_argument("key")
    p_set.add_argument("value")
    p_get = sub.add_parser("get", help="show one setting")
    p_get.add_argument("key")
    sub.add_parser("prefs", help="show all settings")
    args = parser.parse_args(argv)
    store = MemoryStore()
    try:
        if args.cmd == "show":
            items = store.list_memories(limit=10_000)
            print(f"{len(items)} remembered fact(s) in {store.path}")
            for m in items:
                print(f"  [{m['id']}] {m['content']}")
            for r in store.open_reminders():
                print(f"  reminder: {r['text']}")
            for phrase, action in ((c["phrase"], c["action"]) for c in store.list_commands()):
                print(f"  command: '{phrase}' -> {action}")
        elif args.cmd == "set":
            try:
                value = json.loads(args.value)
            except ValueError:
                value = args.value                      # plain text such as "auto" or "ur"
            store.set_pref(args.key, value)
            print(f"{args.key} = {json.dumps(value)}")
        elif args.cmd == "get":
            print(f"{args.key} = {json.dumps(store.get_pref(args.key))}")
        elif args.cmd == "prefs":
            for key, value in store.all_prefs().items():
                print(f"{key} = {json.dumps(value)}")
        elif args.cmd == "export":
            print(f"Exported to {store.export_json(args.path)}")
        elif args.cmd == "wipe":
            typed = input(f"This deletes ALL of Alya's stored data. Type {WIPE_CONFIRMATION} to continue: ")
            store.wipe(typed.strip())
            print("Alya's stored data has been deleted.")
    except ValueError as e:
        print(e)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(_cli(sys.argv[1:]))
