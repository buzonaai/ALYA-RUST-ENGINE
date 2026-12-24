"""Decisions that were buried in alya.py, pulled out so they can be tested anywhere (pure logic)."""

from __future__ import annotations

import re

# Only these exact words confirm a risky action. A prefix such as "ok, tell me..." never confirms.
STRICT_YES = {"yes", "yeah", "yep", "yup", "sure", "confirm", "confirmed", "do it", "go ahead", "yes please",
              "yes do it", "yes go ahead", "okay do it", "ok do it", "proceed"}


def is_strict_yes(low: str) -> bool:
    return (low or "").strip(" .!?,").lower() in STRICT_YES


def allow_capture(now: float, barge_t: float, gated: bool, window: float = 30.0) -> bool:
    """A phrase is kept when Alya is not busy, OR when you interrupted her just now (so your request isn't lost)."""
    if barge_t and now - barge_t < window:
        return True
    return not gated


_TOPIC = re.compile(r"\b(ram|memory|cpu|processor|disk|storage|battery|gpu|graphics card|video card|graphics)\b", re.I)
_ASK = re.compile(r"\b(how much|how is|how's|hows|show|check|status|usage|use|used|free|left|available|percent|full|"
                  r"running|load|temperature|temp|health|doctor|diagnos\w*)\b", re.I)
_EXPLAIN = re.compile(
    r"\b(explain|difference|define|meaning|why|how does|how do|compare|versus|vs\.?|between|tell me about)\b"
    r"|\bwhat (?:is|are|does)\s+(?!my\b|the (?:current|amount|usage|percent)\b)"
    r"|\bwhat's\s+(?!my\b|the (?:current|amount|usage|percent)\b)", re.I)
_SYSTEM_PHRASES = re.compile(r"\b(system (?:status|health|check|doctor)|system doctor|diagnos\w*|"
                             r"how(?:'s| is) my (?:pc|computer|system)|battery)\b", re.I)


def is_system_status_request(low: str) -> bool:
    """True only when the user asks about THIS computer's status. Explanations of concepts are not status requests."""
    s = (low or "").strip()
    if not s or _EXPLAIN.search(s):
        return False
    return bool(_SYSTEM_PHRASES.search(s)) or bool(_TOPIC.search(s) and _ASK.search(s))


_CURRENT_APP = (
    r"\b(?:which|what)\s+(?:app|application|program|window)\b.*\b(?:am i|is|are)\s+(?:in|using|open|running|active|"
    r"on top|in front|front)\b"
    r"|\bwhat(?:'s| is) (?:the )?(?:active|current|open|front|top) (?:app|application|window|program)\b"
    r"|\bwhich (?:app|window) (?:is )?(?:active|open|in front|on top)\b"
    r"|\bwhat app am i (?:in|using)\b"
)


def is_current_app_request(low: str) -> bool:
    return bool(re.search(_CURRENT_APP, (low or "").lower()))


_CLOSE_ALL = re.compile(
    r"^(?:please\s+)?(?:alya[, ]+)?(?:close|exit|quit)\s+(?:all|every|everything)"
    r"(?:\s+(?:of\s+)?(?:the\s+|my\s+|open\s+|running\s+)*(?:windows|applications|apps|programs|them|everything))?"
    r"\s*[.!?]*$", re.I)


def is_close_all_request(low: str) -> bool:
    return bool(_CLOSE_ALL.match((low or "").strip()))


def memory_intent(low: str):
    """Natural memory questions and commands -> (tool, args), or None when this is not a memory request."""
    s = (low or "").strip()
    if re.search(r"\b(?:what(?:'s| is| was)?\s+(?:our|my)\s+(?:last\s+|latest\s+|current\s+)?project"
                 r"|what\s+project\s+(?:are|were)\s+we|our\s+(?:last\s+|latest\s+)?project)\b", s, re.I):
        return "recall_project", {}
    m = re.search(r"\bwhat\s+did\s+we\s+(?:decide|agree|choose)\b(?:\s+(?:about|on|for))?\s*(.*)$", s, re.I)
    if m:
        return "recall_decision", {"topic": m.group(1).strip(" ?.!")}
    if re.search(r"\bremember\s+(?:my|the|this)\s+(?:pc|computer|system|laptop|machine)\b", s, re.I):
        return "remember_pc_specs", {}
    if re.match(r"^(?:what\s+do\s+you\s+remember|what\s+do\s+you\s+know\s+about\s+me|what\s+have\s+i\s+told\s+you"
                r"|show\s+(?:me\s+)?(?:my\s+|the\s+)?(?:stored\s+|saved\s+)?memor(?:y|ies)"
                r"|list\s+(?:my\s+|the\s+)?(?:stored\s+|saved\s+)?memor(?:y|ies))\b", s, re.I):
        return "list_memories", {}
    if re.search(r"\balya'?s?\s+(?:memory|storage)\b|\bmemory\s+(?:database|storage|file|size)\b", s, re.I):
        return "memory_status", {}
    return None


_DRIVE_LIST = re.compile(r"\b(?:list|show|what|which)\s+(?:me\s+)?(?:all\s+)?(?:my\s+|the\s+|available\s+)?drives\b")
_DRIVE_SPACE = re.compile(
    r"\b(?:free|left|space|storage|room)\b.*?\b(?:on|in)\s+(?:the\s+)?([a-z])\s*(?:drive|:)\b"
    r"|\b(?:on|in)\s+(?:the\s+)?([a-z])\s*(?:drive|:)\b.*?\b(?:free|left|space|storage)\b")


def drive_intent(low: str):
    s = (low or "").lower()
    m = _DRIVE_SPACE.search(s)
    if m:
        return "disk_space", {"drive": (m.group(1) or m.group(2)).upper() + ":"}
    if _DRIVE_LIST.search(s):
        return "list_drives", {}
    return None


_DOC_PATH = re.compile(r"([A-Za-z]:\\[^\"'\r\n]+?)(?=\s+(?:and|please|then)\b|\s*$)")
_DOC_VERB = re.compile(r"\b(read|summari[sz]e|open|explain|analy[sz]e|look at|check)\b", re.I)


def document_intent(raw: str):
    text = raw or ""
    m = _DOC_PATH.search(text)
    if m and _DOC_VERB.search(text[:m.start() + 1] or text):
        return "read_document", {"path": m.group(1).strip()}
    return None


_RESEARCH = re.compile(r"^(?:please\s+)?(?:research|look up|investigate|look into|find out about)\s+(.+?)[.!?]*$", re.I)
_PRONOUN = {"this", "that", "it", "these", "those", "them", "this file", "that file", "this project", "that project"}


def research_intent(low: str, raw: str):
    m = _RESEARCH.match((raw or "").strip())
    if not m:
        return None
    topic = m.group(1).strip()
    if topic.lower() in _PRONOUN or topic.lower().startswith(("this ", "that ")):
        return None                       # 'research this file' needs the file: let the conversation ask which one
    return "web_research", {"query": topic}
