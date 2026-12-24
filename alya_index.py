"""Persistent file index for Alya. Stores FILE METADATA only (name, path, size, dates, folder). Never file contents.

Lives in its own SQLite file (files_index.sqlite3), separate from personal memory and chat history, with its own
size budget (ALYA_INDEX_BUDGET_MB, default 512). Scans are incremental and resumable: an interrupted scan keeps its
pending folder list in the database and continues from there.
"""

from __future__ import annotations

import datetime as dt
import os
import sqlite3
import threading
import time
from pathlib import Path

DEFAULT_BUDGET_MB = 512
DEFAULT_EXCLUDES = frozenset({
    "$recycle.bin", "system volume information", "windows", "program files", "program files (x86)",
    "programdata", "appdata", "node_modules", ".git", "__pycache__", "$windows.~bt", "recovery", "perflogs",
})
TEXT_EXT = {"txt", "md", "csv", "log", "py", "json", "html", "htm", "xml", "ini", "cfg", "bat", "ps1", "js", "css"}
KIND_BY_EXT = {
    "image": {"jpg", "jpeg", "png", "gif", "bmp", "webp", "tif", "tiff", "psd", "svg", "ico"},
    "video": {"mp4", "mkv", "avi", "mov", "wmv", "webm"},
    "audio": {"mp3", "wav", "flac", "m4a", "ogg", "aac"},
    "document": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "md", "rtf", "odt", "csv"},
    "archive": {"zip", "rar", "7z", "tar", "gz"},
    "code": {"py", "js", "ts", "html", "css", "json", "xml", "ini", "bat", "ps1", "c", "cpp", "java", "cs"},
    "program": {"exe", "msi", "lnk"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    name_lc TEXT NOT NULL,
    ext TEXT NOT NULL,
    kind TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    ctime REAL NOT NULL,
    parent TEXT NOT NULL,
    drive TEXT NOT NULL,
    first_run INTEGER NOT NULL,
    last_run INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_files_name ON files(name_lc);
CREATE INDEX IF NOT EXISTS idx_files_ext ON files(ext);
CREATE INDEX IF NOT EXISTS idx_files_mtime ON files(mtime);
CREATE INDEX IF NOT EXISTS idx_files_size ON files(size);
CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY, parent TEXT NOT NULL, name TEXT NOT NULL, last_run INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS scan_state (id INTEGER PRIMARY KEY CHECK (id = 1), run INTEGER NOT NULL, status TEXT NOT NULL, roots TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scan_queue (path TEXT PRIMARY KEY);
"""


def index_budget_bytes() -> int:
    try:
        mb = float(os.environ.get("ALYA_INDEX_BUDGET_MB", DEFAULT_BUDGET_MB))
    except ValueError:
        mb = DEFAULT_BUDGET_MB
    return int(max(16.0, min(mb, 8192.0)) * 1024 * 1024)


def default_index_path() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "Alya" / "files_index.sqlite3"


def kind_for(ext: str) -> str:
    for kind, exts in KIND_BY_EXT.items():
        if ext in exts:
            return kind
    return "other"


def discover_drives() -> list[dict]:
    """Every drive with type and space. On Windows this asks the system; elsewhere it reports the root only."""
    if os.name != "nt":
        return [{"path": "/", "type": "root", "free_bytes": None, "total_bytes": None}]
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kinds = {2: "removable", 3: "fixed", 4: "network", 5: "optical", 6: "ram disk"}
    drives = []
    mask = kernel32.GetLogicalDrives()
    for i in range(26):
        if not mask & (1 << i):
            continue
        letter = f"{chr(65 + i)}:\\"
        dtype = kinds.get(kernel32.GetDriveTypeW(letter), "unknown")
        free = ctypes.c_ulonglong(0)
        total = ctypes.c_ulonglong(0)
        ok = kernel32.GetDiskFreeSpaceExW(letter, ctypes.byref(free), ctypes.byref(total), None)
        drives.append({"path": letter, "type": dtype,
                       "free_bytes": free.value if ok else None, "total_bytes": total.value if ok else None})
    return drives


def default_roots() -> list[Path]:
    """The user's folders, plus every fixed drive on Windows (C:, E: and so on). Excluded system folders are
    skipped by the scanner."""
    roots = list(user_folders())
    for d in discover_drives():
        if d.get("type") in ("fixed", "removable") and Path(d["path"]) not in roots:
            roots.append(Path(d["path"]))
    return roots


def user_folders() -> list[Path]:
    home = Path.home()
    return [home / name for name in ("Desktop", "Downloads", "Documents", "Pictures", "Videos", "Music")
            if (home / name).exists()]


class FileIndex:
    def __init__(self, path: Path | str, budget_bytes: int | None = None) -> None:
        self.path = Path(path)
        self.budget_bytes = budget_bytes or index_budget_bytes()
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

    # ---- scanning ----------------------------------------------------------------------------
    def scan(self, roots, *, excludes=DEFAULT_EXCLUDES, stop: threading.Event | None = None,
             pause: threading.Event | None = None, commit_every: int = 200, on_progress=None) -> dict:
        """Index the given folders. Returns counts. Resumes an interrupted scan if one is pending."""
        roots = [str(Path(r)) for r in roots]
        with self._lock:
            state = self._db.execute("SELECT run, status FROM scan_state WHERE id = 1").fetchone()
            pending = [r["path"] for r in self._db.execute("SELECT path FROM scan_queue")]
            if state and state["status"] == "running" and pending:
                run, stack, resumed = state["run"], pending, True
            else:
                run = (state["run"] if state else 0) + 1
                stack, resumed = list(roots), False
                self._db.execute("DELETE FROM scan_queue")
                self._db.execute("INSERT OR REPLACE INTO scan_state (id, run, status, roots) VALUES (1, ?, 'running', ?)",
                                 (run, "|".join(roots)))
                self._persist_queue(stack)
                self._db.commit()
        counts = {"run": run, "resumed": resumed, "folders": 0, "files": 0, "new": 0, "changed": 0,
                  "skipped": 0, "inaccessible": 0, "moved": 0, "deleted": 0, "status": "running"}
        inaccessible: list[str] = []
        since_commit = 0
        while stack:
            if stop is not None and stop.is_set():
                counts["status"] = "paused"
                break
            while pause is not None and pause.is_set() and not (stop and stop.is_set()):
                time.sleep(0.2)
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    entries = list(it)
            except OSError:
                inaccessible.append(current)
                counts["inaccessible"] += 1
                continue
            counts["folders"] += 1
            with self._lock:
                for e in entries:
                    try:
                        if e.is_symlink():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if e.name.lower() in excludes:
                                counts["skipped"] += 1
                                continue
                            stack.append(e.path)
                            self._db.execute("INSERT OR REPLACE INTO folders (path, parent, name, last_run) "
                                             "VALUES (?, ?, ?, ?)", (e.path, current, e.name, run))
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat(follow_symlinks=False)
                            self._upsert_file(e.path, e.name, st.st_size, st.st_mtime, st.st_ctime, current, run, counts)
                            counts["files"] += 1
                    except OSError:
                        counts["skipped"] += 1
                since_commit += 1
                if since_commit >= commit_every:
                    self._persist_queue(stack)
                    self._db.commit()
                    since_commit = 0
                    if on_progress:
                        on_progress(dict(counts))
        with self._lock:
            if counts["status"] == "running":
                self._finalize(run, roots, inaccessible, counts)
            else:
                self._persist_queue(stack)
            self._db.commit()
        return counts

    def _persist_queue(self, stack: list[str]) -> None:
        self._db.execute("DELETE FROM scan_queue")
        self._db.executemany("INSERT OR IGNORE INTO scan_queue (path) VALUES (?)", [(p,) for p in stack])

    def _upsert_file(self, path, name, size, mtime, ctime, parent, run, counts) -> None:
        row = self._db.execute("SELECT size, mtime FROM files WHERE path = ?", (path,)).fetchone()
        ext = os.path.splitext(name)[1].lower().lstrip(".")
        if row is None:
            self._db.execute(
                "INSERT INTO files (path, name, name_lc, ext, kind, size, mtime, ctime, parent, drive, first_run, last_run) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (path, name, name.lower(), ext, kind_for(ext), size, mtime, ctime, parent,
                 os.path.splitdrive(path)[0] or "/", run, run))
            counts["new"] += 1
        elif row["size"] != size or abs(row["mtime"] - mtime) > 1e-3:
            self._db.execute("UPDATE files SET size = ?, mtime = ?, ctime = ?, last_run = ? WHERE path = ?",
                             (size, mtime, ctime, run, path))
            counts["changed"] += 1
        else:
            self._db.execute("UPDATE files SET last_run = ? WHERE path = ?", (run, path))

    def _finalize(self, run, roots, inaccessible, counts) -> None:
        """Remove what is gone. A file that disappeared AND reappeared elsewhere with the same size, date and type is a
        move or rename: the record keeps its identity instead of being deleted and re-added."""
        def under(path: str, bases) -> bool:
            return any(path == b or path.startswith(b.rstrip("\\/") + os.sep) for b in bases)
        gone = [r for r in self._db.execute(
            "SELECT path, size, mtime, ext, first_run FROM files WHERE last_run < ?", (run,))
            if under(r["path"], roots) and not under(r["path"], inaccessible)]
        appeared = [dict(r) for r in self._db.execute(
            "SELECT path, size, mtime, ext FROM files WHERE first_run = ? AND last_run = ?", (run, run))]
        used = set()
        for g in gone:
            matches = [n for n in appeared if n["path"] not in used and n["size"] == g["size"]
                       and abs(n["mtime"] - g["mtime"]) < 1e-3 and n["ext"] == g["ext"]]
            if len(matches) == 1:
                self._db.execute("UPDATE files SET first_run = ? WHERE path = ?", (g["first_run"], matches[0]["path"]))
                used.add(matches[0]["path"])
                counts["moved"] += 1
            else:
                counts["deleted"] += 1
            self._db.execute("DELETE FROM files WHERE path = ?", (g["path"],))
        for folder_row in self._db.execute("SELECT path FROM folders WHERE last_run < ?", (run,)).fetchall():
            if under(folder_row["path"], roots) and not under(folder_row["path"], inaccessible):
                self._db.execute("DELETE FROM folders WHERE path = ?", (folder_row["path"],))
        self._db.execute("DELETE FROM scan_queue")
        self._db.execute("UPDATE scan_state SET status = 'complete' WHERE id = 1")
        counts["status"] = "complete"

    # ---- queries -----------------------------------------------------------------------------
    def search(self, *, tokens=(), exts=(), kind=None, newer_than=None, older_than=None, min_size=None,
               max_size=None, folder_hint=None, latest_first=True, limit: int = 20, drive=None) -> list[dict]:
        where, args = [], []
        tokens = [t.lower() for t in tokens if t]
        if tokens:
            clauses = []
            for t in tokens:
                if len(t) >= 4:
                    clauses.append("(name_lc LIKE ? OR LOWER(path) LIKE ?)")
                    args += [f"%{t}%", f"%{t}%"]
                else:
                    clauses.append("name_lc LIKE ?")          # short words such as 'ai' match names only
                    args.append(f"%{t}%")
            where.append("(" + " OR ".join(clauses) + ")")
        if exts:
            where.append(f"ext IN ({','.join('?' * len(exts))})")
            args += list(exts)
        if kind:
            where.append("kind = ?")
            args.append(kind)
        if newer_than is not None:
            where.append("mtime >= ?")
            args.append(newer_than)
        if older_than is not None:
            where.append("mtime < ?")
            args.append(older_than)
        if min_size is not None:
            where.append("size >= ?")
            args.append(min_size)
        if max_size is not None:
            where.append("size <= ?")
            args.append(max_size)
        if drive:
            where.append("UPPER(path) LIKE ?")
            args.append(drive.upper() + "%")
        if folder_hint:
            where.append("LOWER(path) LIKE ?")
            args.append(f"%{os.sep}{folder_hint.lower()}{os.sep}%")
        sql = "SELECT path, name, ext, kind, size, mtime, parent, drive FROM files"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY mtime " + ("DESC" if latest_first else "ASC")
        if tokens:
            sql += " LIMIT 2000"
        else:
            sql += " LIMIT ?"
            args = args + [limit]
        with self._lock:
            rows = [dict(r) for r in self._db.execute(sql, args)]
        if tokens:
            def score(r):
                name, path = r["name"].lower(), r["path"].lower()
                return sum(2 for t in tokens if t in name) + sum(1 for t in tokens if len(t) >= 4 and t in path)
            rows.sort(key=lambda r: (score(r), r["mtime"]), reverse=True)
            rows = [r for r in rows if score(r) > 0][:limit]
        return rows

    def count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM files").fetchone()[0])

    def parent_of(self, path: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT parent FROM files WHERE path = ?", (path,)).fetchone()
        return row["parent"] if row else None

    def scan_status(self) -> dict:
        with self._lock:
            row = self._db.execute("SELECT run, status FROM scan_state WHERE id = 1").fetchone()
            pending = self._db.execute("SELECT COUNT(*) FROM scan_queue").fetchone()[0]
        return {"run": row["run"] if row else 0, "status": row["status"] if row else "never run",
                "pending_folders": pending, "files": self.count()}

    def duplicates(self, hash_limit_bytes: int = 64 * 1024 * 1024) -> list[list[dict]]:
        """Groups of files that are the same: same name and size (fast), confirmed by content hash when small enough."""
        groups = []
        with self._lock:
            keys = self._db.execute("SELECT name_lc, size FROM files GROUP BY name_lc, size HAVING COUNT(*) > 1").fetchall()
            for k in keys:
                rows = [dict(r) for r in self._db.execute(
                    "SELECT path, name, size, mtime FROM files WHERE name_lc = ? AND size = ?", (k["name_lc"], k["size"]))]
                if k["size"] > hash_limit_bytes:
                    groups.append(rows)
                    continue
                by_hash: dict[str, list[dict]] = {}
                for r in rows:
                    try:
                        by_hash.setdefault(_sha1(r["path"]), []).append(r)
                    except OSError:
                        continue
                groups.extend(v for v in by_hash.values() if len(v) > 1)
        return groups

    def integrity_ok(self) -> bool:
        with self._lock:
            return self._db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def storage_bytes(self) -> int:
        size = 0
        for f in (self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-shm")):
            try:
                size += f.stat().st_size
            except OSError:
                pass
        return size

    def over_budget(self) -> bool:
        return self.storage_bytes() >= self.budget_bytes


def _sha1(path: str) -> str:
    import hashlib
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def content_search(rows: list[dict], terms: list[str], *, max_files: int = 300, max_bytes: int = 1024 * 1024) -> dict:
    """Search inside text documents, on demand, for words the user remembers. Only plain text is read here; PDF and
    Word files are read only when their libraries are installed. Returns matches plus what could not be read."""
    matches, skipped_type, unreadable = [], 0, 0
    lowered = [t.lower() for t in terms if t]
    for row in rows[:max_files]:
        ext = row["ext"]
        if ext not in TEXT_EXT and ext not in ("pdf", "docx"):
            skipped_type += 1
            continue
        try:
            if ext in TEXT_EXT:
                with open(row["path"], "rb") as f:
                    text = f.read(max_bytes).decode("utf-8", "ignore")
            elif ext == "pdf":
                from pypdf import PdfReader  # optional library
                text = "\n".join((p.extract_text() or "") for p in PdfReader(row["path"]).pages[:30])
            else:
                import docx  # optional library
                text = "\n".join(p.text for p in docx.Document(row["path"]).paragraphs)
        except ImportError:
            skipped_type += 1
            continue
        except Exception:
            unreadable += 1
            continue
        low = text.lower()
        if lowered and all(t in low for t in lowered):
            at = low.find(lowered[0])
            snippet = " ".join(text[max(0, at - 80): at + 120].split())
            matches.append({**row, "snippet": snippet})
    return {"matches": matches, "skipped_type": skipped_type, "unreadable": unreadable,
            "checked": min(len(rows), max_files)}


# ---- answering requests from the rest of Alya ---------------------------------------------------

_JOB: dict = {"thread": None, "stop": None, "pause": None, "last": None}


def start_background(roots=None, index_path=None) -> str:
    """Scan the user's folders in a background thread. Pause and stop are available. Never blocks Alya."""
    if _JOB["thread"] is not None and _JOB["thread"].is_alive():
        return "The file index is already being updated."
    stop, pause = threading.Event(), threading.Event()

    def run():
        idx = FileIndex(index_path or default_index_path())
        try:
            _JOB["last"] = idx.scan(roots or default_roots(), stop=stop, pause=pause)
        finally:
            idx.close()

    thread = threading.Thread(target=run, daemon=True, name="alya-file-index")
    _JOB.update(thread=thread, stop=stop, pause=pause)
    thread.start()
    return "Started updating the file index in the background."


def stop_background() -> None:
    if _JOB["stop"] is not None:
        _JOB["stop"].set()


def set_paused(paused: bool) -> None:
    if _JOB["pause"] is not None:
        (_JOB["pause"].set if paused else _JOB["pause"].clear)()


def job_running() -> bool:
    return _JOB["thread"] is not None and _JOB["thread"].is_alive()


def describe(row: dict) -> str:
    when = dt.datetime.fromtimestamp(row["mtime"]).strftime("%d %b %Y")
    size = f"{row['size'] / 1048576:.1f} MB" if row["size"] >= 1048576 else f"{row['size'] / 1024:.0f} KB"
    return f"{row['name']} - {row['parent']} - {when} - {size}"


def answer_find(query: str, *, index_path=None, roots=None, first_scan_seconds: float = 8.0) -> str:
    """The answer Alya gives for 'find my ... file'. Searches the real index, verifies the files still exist,
    and shows several options rather than guessing when more than one matches."""
    from alya_fsquery import parse
    q = parse(query)
    idx = FileIndex(index_path or default_index_path())
    try:
        notes = []
        if idx.scan_status()["status"] != "complete":
            stop = threading.Event()
            timer = threading.Timer(first_scan_seconds, stop.set)
            timer.start()
            try:
                counts = idx.scan(roots or default_roots(), stop=stop)
            finally:
                timer.cancel()
            if counts["status"] != "complete":
                notes.append(f"The index is still being built ({idx.count()} files so far), so this may be incomplete.")
        if not q["tokens"] and not q["exts"] and q["kind"] is None and q["min_size"] is None \
                and q["max_size"] is None and q["newer_than"] is None and q["older_than"] is None:
            return "Tell me part of the file name, or what kind of file it is."
        rows = idx.search(tokens=q["tokens"], exts=q["exts"], kind=q["kind"], newer_than=q["newer_than"],
                          older_than=q["older_than"], min_size=q["min_size"], max_size=q["max_size"],
                          folder_hint=q["folder_hint"], latest_first=q["latest_first"], limit=20,
                          drive=q.get("drive"))
        rows = [r for r in rows if Path(r["path"]).exists()]          # never report a file that has gone
        if q["content_terms"]:
            found = content_search(rows, q["content_terms"])
            rows = found["matches"]
            if found["skipped_type"] or found["unreadable"]:
                notes.append(f"I could not read {found['skipped_type'] + found['unreadable']} file(s) of unsupported "
                             "type, so they were not checked.")
        if not rows:
            return " ".join(notes + [f"I couldn't find a file matching '{query.strip()}' in the places I have indexed."])
        if len(rows) == 1:
            r = rows[0]
            return " ".join(notes + [f"Found it: {describe(r)}. Full path: {r['path']}"])
        lines = [f"{i + 1}. {describe(r)}" for i, r in enumerate(rows[:5])]
        return " ".join(notes + [f"I found {len(rows)} possible matches. The most likely are:"] + lines
                        + ["Tell me which one, or give me more detail."])
    finally:
        idx.close()


def status_text(index_path=None) -> str:
    idx = FileIndex(index_path or default_index_path())
    try:
        st = idx.scan_status()
        state = "updating now" if job_running() else st["status"]
        return (f"The file index has {st['files']} files. Status: {state}. "
                f"Folders still waiting to be scanned: {st['pending_folders']}.")
    finally:
        idx.close()
