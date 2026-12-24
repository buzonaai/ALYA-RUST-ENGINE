"""Reads documents so Alya can answer about them. Reading never runs anything: no script, macro, installer or archive
member is executed or extracted. ZIP files are listed only, with unsafe paths flagged."""

from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024          # refuse files larger than this
MAX_CHARS = 40000                     # text returned to the caller (the rest is reported as truncated)
TEXT_EXT = {"txt", "md", "markdown", "log", "py", "js", "ts", "html", "htm", "css", "bat", "ps1", "ini", "cfg",
            "c", "cpp", "h", "java", "cs", "go", "rs", "sql", "yml", "yaml", "toml"}
STRUCTURED_EXT = {"json", "xml", "csv"}


def _too_big(path: Path) -> bool:
    return path.stat().st_size > MAX_BYTES


def read_document(path: str | Path) -> dict:
    """Returns {'kind', 'text', 'truncated', 'note'} or raises FileNotFoundError / ValueError with a plain reason."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"I can't find a file at {p}.")
    if _too_big(p):
        raise ValueError(f"{p.name} is larger than 50 MB, so I won't read it in one go.")
    ext = p.suffix.lower().lstrip(".")
    if ext in TEXT_EXT:
        text = p.read_bytes().decode("utf-8", "ignore")
        return _result("text", text, f"Plain text ({ext}).")
    if ext == "json":
        data = json.loads(p.read_text(encoding="utf-8", errors="ignore") or "null")
        return _result("json", json.dumps(data, indent=2, ensure_ascii=False)[:MAX_CHARS], "JSON document.")
    if ext == "csv":
        rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8", errors="ignore"))))
        head = "\n".join(", ".join(r) for r in rows[:200])
        return _result("csv", head, f"CSV with {len(rows)} rows; showing the first 200.")
    if ext == "xml":
        import xml.etree.ElementTree as ET
        root = ET.parse(p).getroot()
        return _result("xml", "\n".join(t.strip() for t in root.itertext() if t.strip()), f"XML rooted at <{root.tag}>.")
    if ext == "pdf":
        try:
            from pypdf import PdfReader  # optional library
        except ImportError:
            raise ValueError("Reading PDF files needs the optional pypdf package. Install it, or export the PDF as text.")
        reader = PdfReader(str(p))
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:60])
        return _result("pdf", text, f"PDF with {len(reader.pages)} pages (first 60 read).")
    if ext == "docx":
        try:
            import docx  # optional library
        except ImportError:
            raise ValueError("Reading Word files needs the optional python-docx package. Install it, or save as text.")
        text = "\n".join(par.text for par in docx.Document(str(p)).paragraphs)
        return _result("docx", text, "Word document.")
    if ext == "zip":
        return _result("zip", inspect_zip(p), "ZIP archive: listed only. Nothing was extracted or run.")
    if ext in ("png", "jpg", "jpeg", "gif", "bmp", "webp"):
        raise ValueError("I can't read the pixels of an image file yet. Describe it, or ask me about the screen.")
    raise ValueError(f"I don't know how to read .{ext} files yet. You can export it as text or PDF.")


def _result(kind: str, text: str, note: str) -> dict:
    truncated = len(text) > MAX_CHARS
    return {"kind": kind, "text": text[:MAX_CHARS], "truncated": truncated, "note": note}


def unsafe_member(name: str) -> str | None:
    """Why a ZIP member name is unsafe to trust (absolute path, drive letter, or climbing out of the folder)."""
    if name.startswith(("/", "\\")) or (len(name) > 1 and name[1] == ":"):
        return "absolute path"
    parts = name.replace("\\", "/").split("/")
    if ".." in parts:
        return "climbs out of the folder"
    return None


def inspect_zip(path: Path, limit: int = 300) -> str:
    lines = []
    with zipfile.ZipFile(path) as zf:
        members = zf.infolist()
        unsafe = []
        for info in members[:limit]:
            flag = unsafe_member(info.filename)
            if flag:
                unsafe.append(f"{info.filename} ({flag})")
            lines.append(f"{info.file_size:>12,}  {info.filename}")
        for info in members[limit:]:
            if unsafe_member(info.filename):
                unsafe.append(f"{info.filename} ({unsafe_member(info.filename)})")
    header = [f"{len(members)} entries."]
    if unsafe:
        header.append("WARNING, unsafe entries (not extracted): " + "; ".join(unsafe[:20]))
    return "\n".join(header + lines)
