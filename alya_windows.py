"""Window focus, restore and file checks (pure logic, tested anywhere; the Windows calls stay in alya.py)."""

from __future__ import annotations

from pathlib import Path


def is_external(window: dict | None, me_pid: int, shell_classes, excluded=()) -> bool:
    """A window that belongs to another program, is not the desktop or taskbar, and is not excluded."""
    if not window or not window.get("hwnd"):
        return False
    shell = {str(c).lower() for c in shell_classes}
    if window.get("pid") == me_pid or str(window.get("cls", "")).lower() in shell:
        return False
    return window.get("hwnd") not in excluded


def external_window(fg_hwnd: int, me_pid: int, windows, shell_classes, excluded=()) -> dict | None:
    current = next((w for w in windows if w.get("hwnd") == fg_hwnd), None)
    return current if is_external(current, me_pid, shell_classes, excluded) else None


def choose_active_window(fg_hwnd: int, me_pid: int, windows, last_hwnd: int, shell_classes, excluded=()) -> dict | None:
    """The window the user means. If Alya's own window has focus, use the last external window instead."""
    found = external_window(fg_hwnd, me_pid, windows, shell_classes, excluded)
    if found is not None:
        return found
    if last_hwnd:
        last = next((w for w in windows if w.get("hwnd") == last_hwnd), None)
        if is_external(last, me_pid, shell_classes, excluded):
            return last
    return None


def windows_to_restore(windows, me_pid: int, shell_classes, is_minimised, excluded=()) -> list[int]:
    return [w["hwnd"] for w in windows
            if is_external(w, me_pid, shell_classes, excluded) and is_minimised(w["hwnd"])]


def verify_saved_file(path) -> bool:
    """True only if the file really exists and has content."""
    try:
        target = Path(path)
        return target.is_file() and target.stat().st_size > 0
    except OSError:
        return False


# ---- Close all: plan which windows are eligible, then ask each one to close politely -------------------

def plan_close_all(windows, me_pid: int, self_pids, shell_classes, is_protected, excluded=()):
    """Split the open windows into (targets, skipped). Never includes Alya, the desktop, the taskbar, Windows
    system processes, or windows with no title. File Explorer WINDOWS are included; explorer.exe itself is not."""
    shell = {str(c).lower() for c in shell_classes}
    targets, skipped = [], []
    for w in windows:
        title = (w.get("title") or "").strip()
        exe = (w.get("exe") or "").lower()
        cls = str(w.get("cls", "")).lower()
        label = title or exe or "a window"
        if w.get("pid") == me_pid or w.get("pid") in self_pids:
            skipped.append((label, "Alya itself"))
        elif w.get("hwnd") in excluded:
            skipped.append((label, "console"))
        elif cls in shell:
            skipped.append((label, "desktop or taskbar"))
        elif cls == "cabinetwclass":
            targets.append(w)                       # a File Explorer window: allowed, its process is not touched
        elif exe in ("explorer", "explorer.exe") or is_protected(exe.removesuffix(".exe")):
            skipped.append((label, "Windows system process"))
        elif not title:
            skipped.append((label, "no visible title"))
        else:
            targets.append(w)
    return targets, skipped


def run_close_all(targets, post_close, is_alive, sleep, timeout: float = 4.0, step: float = 0.25,
                  should_stop=None) -> list[dict]:
    """Send each target a normal close request, then watch for it to actually go. Nothing is killed here.
    A window that is still open after the wait is reported, not forced (it may be asking you to save)."""
    results = []
    for w in targets:
        if should_stop and should_stop():
            results.append({"hwnd": w["hwnd"], "title": w.get("title") or w.get("exe") or "window",
                            "exe": w.get("exe", ""), "requested": False, "status": "cancelled"})
            continue
        try:
            requested = bool(post_close(w["hwnd"]))
        except Exception:
            requested = False
        results.append({"hwnd": w["hwnd"], "title": w.get("title") or w.get("exe") or "window",
                        "exe": w.get("exe", ""), "requested": requested, "status": "requested" if requested else "failed"})
    waited = 0.0
    while waited < timeout:
        pending = [r for r in results if r["status"] in ("requested",)]
        if not pending:
            break
        for r in pending:
            if not is_alive(r["hwnd"]):
                r["status"] = "closed"
        if not any(r["status"] == "requested" for r in results):
            break
        sleep(step)
        waited += step
    for r in results:
        if r["status"] == "requested":
            r["status"] = "still_open"
    return results


def close_all_report(results: list[dict], skipped: list[tuple[str, str]]) -> str:
    closed = [r["title"] for r in results if r["status"] == "closed"]
    stopped = [r["title"] for r in results if r["status"] == "cancelled"]
    still = [r["title"] for r in results if r["status"] == "still_open"]
    failed = [r["title"] for r in results if r["status"] == "failed"]
    parts = []
    if closed:
        parts.append(f"Closed {len(closed)}: " + ", ".join(closed[:8]) + ("..." if len(closed) > 8 else "") + ".")
    if still:
        parts.append(f"{len(still)} still open and may be waiting for you to save: " + ", ".join(still[:8]) + ".")
    if stopped:
        parts.append(f"Stopped before closing {len(stopped)}: " + ", ".join(stopped[:8]) + ".")
    if failed:
        parts.append(f"{len(failed)} would not take the close request: " + ", ".join(failed[:8]) + ".")
    if skipped:
        parts.append("Left alone: " + ", ".join(sorted({reason for _, reason in skipped})) + ".")
    if not parts:
        return "There was nothing I could close."
    parts.append("I did not force anything shut.")
    return " ".join(parts)
