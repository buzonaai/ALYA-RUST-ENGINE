"""
alya_files.py - safe file deletion: reversible moves to the Recycle Bin, permanent deletes with
scope checks, and a filesystem check after every operation so Alya never claims success falsely.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
from pathlib import Path

BROAD_RE = re.compile(r"\b(all|every|everything|temporary|these|old|unused|duplicate)\b|[*?]", re.I)
PERMANENT_ROOT_NAMES = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")


class PathRefused(Exception):
    """The target must not be touched. The message is spoken as it is."""


def is_broad(text: str) -> bool:
    """True for descriptions that match many files ("all temporary files", "*.tmp")."""
    return bool(BROAD_RE.search(str(text or "")))


def _resolved(p: Path) -> Path:
    try:
        return Path(p).resolve()
    except OSError:
        return Path(p)


def check_target(target, *, home: Path, protected: list[Path], permanent: bool) -> Path:
    """Return the resolved target if it may be touched; raise PathRefused otherwise."""
    raw = Path(target)
    if any(ch in raw.name for ch in "*?"):
        raise PathRefused("I don't delete files by wildcard pattern. Name the file or folder.")
    resolved = _resolved(raw)
    home_r = _resolved(home)
    if resolved == Path(resolved.anchor) or resolved == home_r:
        raise PathRefused("I won't touch that location.")
    main_folders = [_resolved(home / name) for name in PERMANENT_ROOT_NAMES]
    if resolved in main_folders:
        raise PathRefused(f"{resolved.name} is one of your main folders, so I won't remove it.")
    for guarded in protected:
        g = _resolved(guarded)
        if resolved == g or g in resolved.parents:
            raise PathRefused("That location belongs to Windows or Alya, so I won't touch it.")
    if permanent:
        allowed = [_resolved(home / name) for name in PERMANENT_ROOT_NAMES]
        if not any(root in resolved.parents for root in allowed):
            raise PathRefused("Permanent deletion is only allowed inside your Desktop, Documents, "
                              "Downloads, Pictures, Music or Videos folders.")
    return resolved


def is_gone(p) -> bool:
    return not Path(p).exists() and not Path(p).is_symlink()


def move_to_recycle(target: Path, *, home: Path, protected: list[Path]) -> str:
    """Send to the Recycle Bin when send2trash is installed. Otherwise move to a labelled folder in your home."""
    p = check_target(target, home=home, protected=protected, permanent=False)
    if not p.exists():
        raise FileNotFoundError(str(p))
    try:
        import send2trash  # type: ignore
        send2trash.send2trash(str(p))
        where = "the Recycle Bin"
    except ImportError:
        trash = home / ".alya_trash"
        trash.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(trash / f"{dt.datetime.now():%Y%m%d_%H%M%S}_{p.name}"))
        where = f"{trash.name} in your home folder (the Recycle Bin library is not installed)"
    if not is_gone(p):
        raise OSError(f"{p.name} is still there after the move.")
    return f"Moved {p.name} to {where}."


def permanent_delete(target: Path, *, home: Path, protected: list[Path]) -> str:
    """Irreversible. The caller must have a spoken yes first and must show the exact path."""
    p = check_target(target, home=home, protected=protected, permanent=True)
    if not p.exists():
        raise FileNotFoundError(str(p))
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    else:
        p.unlink()
    if not is_gone(p):
        raise OSError(f"{p.name} is still there after the delete.")
    return f"Permanently deleted {p}."
