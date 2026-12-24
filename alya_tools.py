"""The tool registry: every capability Alya can use, with its permission level and argument schema.

Permission levels: read (answers questions, changes nothing), action (changes something; allowed only when the
user asked for it), destructive (deletes or closes many things; always confirmed). A tool that is not registered is
treated as action, so an unknown name can never run during a question.
"""

from __future__ import annotations

from dataclasses import dataclass, field

READ, ACTION, DESTRUCTIVE = "read", "action", "destructive"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    permission: str
    schema: dict = field(default_factory=lambda: {"type": "object", "properties": {}, "required": []})
    cancellable: bool = False


REGISTRY: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> ToolSpec:
    REGISTRY[spec.name] = spec
    return spec


def permission_of(name: str) -> str:
    spec = REGISTRY.get(name)
    return spec.permission if spec else ACTION


def is_destructive(name: str) -> bool:
    return permission_of(name) == DESTRUCTIVE


def permits(name: str, category: str) -> bool:
    """Whether a tool may run for a message of this category. Only actions may change things."""
    if category == "action":
        return True
    return permission_of(name) == READ


def validate(name: str, args: dict, strict: bool = False) -> list[str]:
    """Problems with a call. Always checks types. strict=True also checks required and unexpected arguments (used for
    calls proposed by a model); live routes use the lenient check so existing commands keep working."""
    spec = REGISTRY.get(name)
    if spec is None:
        return [f"there is no tool called '{name}'"] if strict else []
    problems = []
    props = spec.schema.get("properties", {})
    if strict:
        for key in spec.schema.get("required", []):
            if key not in args:
                problems.append(f"missing '{key}'")
    for key, value in (args or {}).items():
        if key not in props:
            if strict:
                problems.append(f"unexpected '{key}'")
            continue
        expected = props[key].get("type")
        ok = {"string": isinstance(value, str), "integer": isinstance(value, int) and not isinstance(value, bool),
              "number": isinstance(value, (int, float)) and not isinstance(value, bool),
              "boolean": isinstance(value, bool), "object": isinstance(value, dict),
              "array": isinstance(value, list)}.get(expected, True)
        if not ok:
            problems.append(f"'{key}' must be {expected}")
    return problems


def describe_for_model(names: list[str] | None = None) -> list[dict]:
    """Tool descriptions in the standard function-calling format, for the requested tools only."""
    out = []
    for name, spec in REGISTRY.items():
        if names is not None and name not in names:
            continue
        out.append({"type": "function", "function": {"name": name, "description": spec.description,
                                                     "parameters": spec.schema}})
    return out


def _s(desc: str) -> dict:
    return {"type": "string", "description": desc}


BUILTIN = [
    ToolSpec("system_report", "Report this computer's RAM, CPU, battery or storage status.", READ),
    ToolSpec("current_app", "Name the application and window the user is using.", READ),
    ToolSpec("list_memories", "List what Alya has been asked to remember about the user.", READ),
    ToolSpec("recall_project", "Recall the user's most recent saved project.", READ),
    ToolSpec("recall_decision", "Recall decisions saved about a topic.", READ,
             {"type": "object", "properties": {"topic": _s("the topic")}, "required": []}),
    ToolSpec("memory_status", "Report the size and health of Alya's memory.", READ),
    ToolSpec("find_file", "Search the file index by name, type, date, size or content.", READ,
             {"type": "object", "properties": {"name": _s("what the user said about the file")},
              "required": ["name"]}),
    ToolSpec("index_status", "Report the state of the file index.", READ),
    ToolSpec("list_drives", "List the computer's drives with type and free space.", READ),
    ToolSpec("disk_space", "Report total and free space on one drive.", READ,
             {"type": "object", "properties": {"drive": _s("a drive letter such as E:")}, "required": ["drive"]}),
    ToolSpec("read_document", "Read a document file and return its text (never runs it).", READ,
             {"type": "object", "properties": {"path": _s("full path of the file")}, "required": ["path"]}),
    ToolSpec("web_research", "Search Wikipedia and the web and return sources with excerpts.", READ,
             {"type": "object", "properties": {"query": _s("the topic")}, "required": ["query"]}),
    ToolSpec("open_app", "Open an application by name.", ACTION,
             {"type": "object", "properties": {"name": _s("application name")}, "required": ["name"]}, True),
    ToolSpec("close_app", "Close one application's windows, asking it to save first.", ACTION,
             {"type": "object", "properties": {"name": _s("application name")}, "required": ["name"]}, True),
    ToolSpec("close_all", "Ask every eligible application window to close (asks first).", DESTRUCTIVE, cancellable=True),
    ToolSpec("move_path", "Move or rename a file or folder.", DESTRUCTIVE,
             {"type": "object", "properties": {"src": _s("source"), "dst": _s("destination")},
              "required": ["src", "dst"]}),
    ToolSpec("delete_path", "Send a file or folder to the Recycle Bin (asks first).", DESTRUCTIVE,
             {"type": "object", "properties": {"path": _s("path")}, "required": ["path"]}),
    ToolSpec("permanent_delete", "Permanently delete a file (asks first).", DESTRUCTIVE,
             {"type": "object", "properties": {"path": _s("path")}, "required": ["path"]}),
    ToolSpec("create_folder", "Create a folder.", ACTION,
             {"type": "object", "properties": {"path": _s("path")}, "required": ["path"]}),
    ToolSpec("window_action", "Minimize, maximize, restore or close a window.", ACTION),
    ToolSpec("type_text", "Type text into the active window.", ACTION,
             {"type": "object", "properties": {"text": _s("text")}, "required": ["text"]}),
    ToolSpec("press_keys", "Press a keyboard shortcut in the active window.", ACTION,
             {"type": "object", "properties": {"keys": _s("keys")}, "required": ["keys"]}),
    ToolSpec("screenshot", "Take a screenshot and save it.", ACTION),
    ToolSpec("system_power", "Lock, sleep, restart or shut down the computer (asks first).", DESTRUCTIVE),
    ToolSpec("remember", "Save a fact the user asked Alya to remember.", ACTION,
             {"type": "object", "properties": {"text": _s("the fact")}, "required": ["text"]}),
]
for _spec in BUILTIN:
    register(_spec)
