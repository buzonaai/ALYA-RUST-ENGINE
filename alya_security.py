"""
alya_security.py - the only way Alya runs PC commands that aren't normal app actions.

Alya no longer runs arbitrary shell text. A request must match one of the fixed operations
below. Each operation runs WITHOUT a shell (fixed argument list), with a timeout, and with
keys, tokens and passwords removed from the environment the command sees.

Tools that change or delete things are listed in CONFIRM_TOOLS. Alya asks you to say yes first.
"""
from __future__ import annotations

import ipaddress
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

OUTPUT_LIMIT = 1500
SECRET_ENV_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE)", re.I)

# Every tool that deletes, overwrites, moves or changes memory asks for a spoken yes first.
CONFIRM_TOOLS = frozenset({"delete_path", "permanent_delete", "move_path", "update_memory", "forget_memory",
                          "system_power"})

ALLOWED_HELP = ("I only run a fixed list of safe checks: network settings, running processes, and ping. "
                "I don't run arbitrary commands.")


class CommandRefused(Exception):
    """Alya will not run this. The message can be spoken as it is."""


class CommandError(Exception):
    """An allowed check failed. The message can be spoken as it is."""


def safe_environment(env=None) -> dict:
    """The environment a child process gets: everything except keys, tokens and passwords."""
    base = os.environ if env is None else env
    return {k: v for k, v in base.items() if not SECRET_ENV_RE.search(k)}


_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


def valid_host(text) -> str | None:
    """A plain website name (example.com) or an IP address. Anything else returns None."""
    host = str(text or "").strip().lower().rstrip(".")
    if not host or len(host) > 253:
        return None
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    labels = host.split(".")
    if len(labels) >= 2 and all(_LABEL.match(label) for label in labels):
        return host
    return None


@dataclass(frozen=True)
class Operation:
    name: str
    description: str
    argv: tuple
    timeout: int


OPERATIONS = {
    "network_config": Operation("network_config", "Reading the network settings", ("ipconfig",), 10),
    "process_list": Operation("process_list", "Listing running processes", ("tasklist",), 15),
    "ping": Operation("ping", "The ping check", ("ping", "-n", "4", "{host}"), 25),
}


def parse(command) -> tuple[str, dict]:
    """Match a request against the allowlist. Anything that doesn't match exactly is refused."""
    parts = str(command or "").strip().split()
    if not parts:
        raise CommandRefused("Tell me which check to run.")
    head = parts[0].lower()
    if head == "ipconfig" and len(parts) == 1:
        return "network_config", {}
    if head == "tasklist" and len(parts) == 1:
        return "process_list", {}
    if head == "ping" and len(parts) == 2:
        host = valid_host(parts[1])
        if host is None:
            raise CommandRefused("That isn't a website name or IP address I can ping.")
        return "ping", {"host": host}
    raise CommandRefused(ALLOWED_HELP)


def run(name: str, args: dict | None = None, runner=subprocess.run, which=shutil.which) -> str:
    """Run one allowlisted operation and return its output (trimmed)."""
    op = OPERATIONS.get(name)
    if op is None:
        raise CommandRefused(ALLOWED_HELP)
    args = dict(args or {})
    if name == "ping" and valid_host(args.get("host")) is None:
        raise CommandRefused("That isn't a website name or IP address I can ping.")
    argv = [part.format(**args) if "{" in part else part for part in op.argv]
    if which(argv[0]) is None:
        raise CommandError(f"{argv[0]} isn't available on this PC.")
    try:
        result = runner(argv, capture_output=True, text=True, timeout=op.timeout, shell=False,
                        cwd=str(Path.home()), env=safe_environment())
    except subprocess.TimeoutExpired:
        raise CommandError(f"{op.description} took too long, so I stopped it.")
    if result.returncode != 0:
        raise CommandError(f"{op.description} failed with code {result.returncode}.")
    text = ((result.stdout or "") + (result.stderr or "")).strip()
    return text[:OUTPUT_LIMIT] if text else "(no output)"


# ---- permission model -----------------------------------------------------------------
# LOW: read or report information. MEDIUM: change something reversible (open, volume, move).
# HIGH: delete, power off, and anything that could lose data or leave the PC.
# A tool that is not listed here is treated as HIGH, so a forgotten entry fails safe.
RISK_LEVELS = {
    "open_app": "medium", "close_app": "medium", "play_music": "medium", "media_control": "medium",
    "set_volume": "medium", "volume_step": "medium", "set_brightness": "medium", "focus_window": "medium", "window_action": "medium",
    "close_tab": "medium", "web_search": "medium", "open_website": "medium", "create_folder": "medium",
    "write_file": "medium", "move_path": "medium", "type_text": "medium", "press_keys": "medium",
    "click": "medium", "quit_alya": "high", "forget_memory": "medium", "update_memory": "medium",
    "connect_gmail": "medium", "whatsapp_alerts": "medium", "set_language": "low",
    "run_command": "low", "list_folder": "low", "find_file": "low", "read_clipboard": "low",
    "set_timer": "low", "remember": "low", "recall": "low", "list_memories": "low", "remind_me": "low",
    "check_email": "low", "gmail_status": "low", "calculate": "low", "add_todo": "low",
    "list_todos": "low", "complete_todo": "low", "daily_briefing": "low", "system_status": "low",
    "delete_path": "high", "permanent_delete": "high", "system_power": "high",
}


def risk_of(tool: str) -> str:
    return RISK_LEVELS.get(tool, "high")


# ---- protected processes: Alya itself and Windows essentials are never closed by a voice command ----
PROTECTED_PROCESS_NAMES = frozenset({
    "alya", "python", "pythonw", "explorer", "system", "winlogon", "csrss", "svchost", "wininit",
    "services", "lsass", "dwm", "smss", "ollama", "taskmgr", "fontdrvhost", "searchhost", "sihost",
    "startmenuexperiencehost", "shellexperiencehost", "runtimebroker", "finder", "launchd", "systemd",
})


EXPLORER_WINDOW_NAMES = frozenset({"file explorer", "windows explorer", "file manager"})   # bare "explorer" stays protected


def is_protected_name(name: str) -> bool:
    """True if a spoken app name refers to Alya or to a Windows essential. Checked on every part of a list."""
    base = str(name or "").strip().lower()
    if base.endswith(".exe"):
        base = base[:-4]
    if base in EXPLORER_WINDOW_NAMES:
        return False      # closes Explorer windows only; explorer.exe is never terminated (close_target)
    words = base.replace("-", " ").split()
    return base in PROTECTED_PROCESS_NAMES or any(w in PROTECTED_PROCESS_NAMES for w in words) \
        or base.startswith("windows")
