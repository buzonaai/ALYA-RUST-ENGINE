"""Pure routing and selection helpers for Windows commands and speech corrections (repair build).

Plain Python, testable anywhere. alya.py calls these from the real paths: Tools.route, window actions,
folder opening, the transcriber and the save/close tools.
"""

from __future__ import annotations

import re

POLITE_HEAD = re.compile(r"^(?:please\s+|can you\s+|could you\s+|would you\s+)+", re.I)
POLITE_TAIL = re.compile(r"\s+(?:for me|please|thanks|thank you)$", re.I)
ACTIVE = r"(?:current|active|focused|foreground)"
APPS = r"(?:apps?|applications?|programs?|windows?)"
NOT_AN_APP = frozenset({"window", "windows", "app", "apps", "application", "applications", "english", "urdu",
                        "roman urdu", "auto", "automatic", "mode", "tab", "tabs", "voice", "volume", "language"})

# Processes that must never be closed by "close all". Explorer runs the taskbar and desktop.
DEFAULT_PROTECTED = frozenset({
    "explorer.exe", "python.exe", "pythonw.exe", "alya.exe", "ollama.exe", "dwm.exe", "csrss.exe",
    "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "sihost.exe", "startmenuexperiencehost.exe",
    "searchhost.exe", "shellexperiencehost.exe",
})
SHELL_TITLES = frozenset({"Program Manager", "Taskbar", ""})


def _normal(low: str) -> str:
    text = POLITE_HEAD.sub("", (low or "").strip().lower())
    text = POLITE_TAIL.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" .,!?")


def extra_route(low: str, raw: str = "") -> tuple[str, dict] | None:
    """Commands the older router missed. Returns (tool, args) or None to let the old routing continue."""
    text = _normal(low)
    if re.fullmatch(rf"(?:close|quit|exit)\s+(?:the\s+|my\s+)?{ACTIVE}\s+{APPS}", text):
        return "window_action", {"action": "close"}
    if re.fullmatch(r"(?:restore|un-?minimi[sz]e|bring back)\s+(?:all|every|everything)"
                    r"(?:\s+(?:the\s+)?(?:windows?|apps?|applications?|minimi[sz]ed\s+(?:windows?|apps?)))?", text):
        return "window_action", {"action": "restore_all"}
    if re.fullmatch(r"(?:close|quit|exit)\s+(?:all|every)\s+(?:of\s+)?(?:the\s+|my\s+|open\s+)?"
                    r"(?:apps?|applications?|programs?|windows?)", text):
        return "close_all_apps", {}
    m = re.fullmatch(r"save\s+(?:it\s+|this\s+|the\s+(?:document|file|note)\s+)?as\s+(.+)", text)
    if m:
        return "save_document", {"name": m.group(1).strip()}
    if re.fullmatch(r"save(?:\s+(?:it|this|the\s+(?:document|file|note)))?", text):
        return "save_document", {"name": ""}
    if re.fullmatch(r"(?:switch|change)\s+(?:between\s+|to\s+)?(?:the\s+|my\s+|other\s+|next\s+)?"
                    r"(?:apps?|applications?|windows?|tasks?)", text):
        return "press_keys", {"keys": "alt+tab"}
    m = re.fullmatch(r"(?:switch|change)\s+(?:(?:to|app|application)\s+)*(?:the\s+)?(.+)", text)
    if m:
        name = re.sub(r"\s+(?:app|apps|application|applications|window|windows)$", "", m.group(1)).strip()
        if name and name not in NOT_AN_APP and not name.startswith(("language", "mode")):
            return "focus_window", {"name": name}
    return None


def clean_folder_name(name: str) -> str:
    """'folder downloads' -> 'downloads' (the word 'folder' before or after a folder name)."""
    cleaned = re.sub(r"^(?:folder|directory)\s+", "", (name or "").strip(), flags=re.I)
    return re.sub(r"\s+(?:folder|directory)$", "", cleaned, flags=re.I).strip() or name


def valid_file_name(name: str) -> bool:
    """A plain file name only: no folders, no drive letters, no '..'."""
    text = (name or "").strip()
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.\-()]{0,119}", text)) and ".." not in text


def is_save_dialog(title: str) -> bool:
    return bool(re.search(r"\bsave as\b", title or "", re.I))


def windows_to_restore(windows: list[dict], own_pids: set, console_hwnd: int) -> list[int]:
    """Minimised windows that are safe to restore: not Alya's own, not the console, not the shell."""
    picked = []
    for w in windows:
        if not w.get("minimized") or w.get("hwnd") == console_hwnd or w.get("pid") in own_pids:
            continue
        if w.get("title", "") in SHELL_TITLES:
            continue
        picked.append(w["hwnd"])
    return picked


def closeable_windows(windows: list[dict], own_pids: set, protected: frozenset = DEFAULT_PROTECTED) -> list[dict]:
    """Windows 'close all' may ask to close: no Alya, no protected processes, no untitled or shell windows."""
    out = []
    for w in windows:
        process = (w.get("process") or "").lower()
        if w.get("pid") in own_pids or process in protected:
            continue
        if (w.get("title") or "") in SHELL_TITLES:
            continue
        out.append(w)
    return out


_CONTEXT = re.compile(r"\b(usage|memory|ram|space|free|available|consumption|capacity|load|storage|using|used)\b", re.I)


def correct_technical(text: str) -> str:
    """Fix spoken computer words. 'serum' changes only when a computer word is in the same sentence."""
    out = text or ""
    if re.search(r"\bserum\b", out, re.I) and _CONTEXT.search(out):
        out = re.sub(r"\bserum\b", "RAM", out, flags=re.I)
    out = re.sub(r"\b(?:see pee you|c\.?\s?p\.?\s?u)\b", "CPU", out, flags=re.I)
    out = re.sub(r"\b(?:gee pee you|g\.?\s?p\.?\s?u)\b", "GPU", out, flags=re.I)
    out = re.sub(r"\br\.?\s?a\.?\s?m\b", "RAM", out, flags=re.I)
    return out


_CURRENT_WINDOW_ACTION = re.compile(
    r"(minimi[sz]e|maximi[sz]e|restore|un-?minimi[sz]e)\s+(?:the\s+|this\s+|my\s+)?"
    r"(?:current|active|focused|foreground|open)\s+(?:window|app|application)", re.I)


def window_current_route(low: str) -> dict | None:
    """'minimize current window' acts on the window in front. Returns the window_action arguments, or None."""
    m = _CURRENT_WINDOW_ACTION.fullmatch((low or "").strip())
    if not m:
        return None
    verb = m.group(1).lower()
    action = "minimize" if verb.startswith("minim") else "maximize" if verb.startswith("maxim") else "restore"
    return {"action": action}


_SWITCH_APPS = re.compile(r"(?:switch|change)\s+(?:between\s+|to\s+)?(?:the\s+|my\s+|other\s+|next\s+)?"
                          r"(?:apps?|applications?|windows?|tasks?)", re.I)


def switch_apps_route(low: str):
    """'switch applications' has no target, so it means: go to another window (Alt+Tab)."""
    return ("press_keys", {"keys": "alt+tab"}) if _SWITCH_APPS.fullmatch((low or "").strip()) else None
