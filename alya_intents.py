"""
alya_intents.py - understanding spoken commands before they reach the tools.

Pure text functions. No audio, no Windows calls. They:
  * remove the wake word, speech fillers ("um", "uh") and leading "okay / so",
  * translate common Urdu and Roman Urdu command words into English command words,
  * refuse a command that negates a dangerous action ("computer restart mat karna"),
  * split compound commands ("Open Chrome, Discord and Spotify") into clauses,
  * spot bulk targets ("close all applications") that must never run blindly,
  * detect the language of a sentence: English, Urdu script, Roman Urdu, or mixed.

Translation is deliberately small. Words not listed are left alone, so unknown speech is
passed on unchanged and the assistant asks instead of guessing.
"""
from __future__ import annotations

import re

WAKE_RE = re.compile(r"^(?:(?:hey|ok|okay)\s+)?alya[,\s]+(?:hey[,\s]+)?", re.I)


def strip_wake(text: str) -> str:
    """Remove every leading wake word: \"Alya, Alya, open notepad\" -> \"open notepad\"."""
    if re.fullmatch(r"(?:(?:hey|ok|okay)\s+)?alya[\s,.!?]*", text.strip(), re.I):
        return ""                                   # the wake word alone is not a command
    previous = None
    while previous != text:
        previous, text = text, WAKE_RE.sub("", text, count=1).strip()
    return text
FILLER_RE = re.compile(r"(?<![\w'])(?:u+m+|u+h+|e+r+m?|h+m+|a+h+)(?![\w'])[,\s]*", re.I)
LEAD_RE = re.compile(r"^(?:(?:okay|ok|so|well|alright|right|yeah|yes)[,\s]+)+", re.I)
END_CHARS = " .!?,।۔"

VERBS = frozenset({
    "open", "launch", "start", "close", "quit", "exit", "play", "pause", "resume", "skip", "mute",
    "unmute", "lower", "raise", "increase", "decrease", "turn", "set", "minimize", "minimise",
    "maximize", "maximise", "focus", "switch", "show", "find", "delete", "remove", "move", "copy",
    "create", "make", "rename", "remind", "check", "read", "search", "lock", "restart", "shutdown",
})

URDU_SCRIPT = {
    "کھولو": "open", "کھول دو": "open", "کھول": "open",
    "بند کرو": "close", "بند کر دو": "close",
    "کروم": "chrome", "ڈسکارڈ": "discord", "اسپاٹیفائی": "spotify", "نوٹ پیڈ": "notepad",
    "فائر فاکس": "firefox", "فائرفاکس": "firefox",
    "ڈاؤن لوڈز": "downloads", "ڈاؤن لوڈ": "downloads", "فولڈر": "folder",
    "دستاویزات": "documents", "کمپیوٹر": "computer",
    "آج": "today", "اہم": "important", "ای میلز": "emails", "ای میل": "email",
    "بتاؤ": "tell me", "آواز": "volume", "میری": "my", "میرے": "my", "میرا": "my",
    "اور": "and", "ری اسٹارٹ": "restart", "ڈیلیٹ": "delete",
}

# (pattern, English replacement, is this a verb that should move to the front?)
ROMAN_RULES = [
    (r"\b(?:band|bund)\s+(?:kar\s*do|karo|kar\s*dein|karen|krdo|kr\s*do|kardo|kar\s*dijiye)\b", "close", True),
    (r"\b(?:khol\s*do|kholo|kholen|kholna|khol\s*dein|kholiye|khol)\b", "open", True),
    (r"\b(?:awaz|awaaz)\s+(?:kam|kum)\s*(?:karo|kar\s*do|krdo)?\b", "lower volume", True),
    (r"\b(?:awaz|awaaz)\s+(?:barha\w*|zyada|ziyada)\s*(?:karo|kar\s*do|do)?\b", "raise volume", True),
    (r"\b(?:meri|mera|mere)\b", "my", False),
    (r"\bdikhao\b", "show", True),
    (r"\bbatao\b", "tell me", False),
    (r"\bkar\s*do\b|\bkaro\b|\bkar\s*dein\b", "", False),
    (r"\baur\b", "and", False),
]

DANGER_RE = re.compile(
    r"\b(restart|reboot|shut\s?down|power\s+off|delete|remove|format|uninstall|erase|send|buy|purchase|"
    r"sign\s+out|log\s?out|log\s+off)\b|ری\s?اسٹارٹ|ڈیلیٹ|بند\s+کرو", re.I)
NEGATION_RE = re.compile(r"\b(mat|don'?t|do\s+not|never|nahi|na)\b|مت|نہیں", re.I)
BULK_RE = re.compile(r"\b(all|every|everything|everyone)\b|تمام|سب", re.I)
EMAIL_RE = re.compile(r"\bemails?\b", re.I)
EMAIL_ASK_RE = re.compile(r"\b(tell me|show|check|read|any)\b", re.I)
ROMAN_MARKERS = frozenset({"kholo", "kholen", "band", "karo", "karna", "kar", "do", "aur", "mera", "meri",
                           "mere", "mujhe", "batao", "mat", "hai", "kya", "nahi", "awaz", "dikhao", "kholna"})
URDU_RE = re.compile(r"[\u0600-\u06FF]")
LATIN_RE = re.compile(r"[A-Za-z]")


def is_negated(text: str) -> bool:
    """True when a dangerous action is negated: "computer restart mat karna", "don't delete my files"."""
    t = str(text or "")
    return bool(DANGER_RE.search(t)) and bool(NEGATION_RE.search(t))


def is_bulk_target(text: str) -> bool:
    """True for 'all', 'everything' and similar. Bulk closing or deleting must never run blindly."""
    return bool(BULK_RE.search(str(text or "")))


def normalize(text: str) -> str:
    """Return the command in English words the tools understand. Meaning is kept; unknown words stay."""
    t = " ".join(str(text or "").split())
    t = strip_wake(t)
    foreign = False
    for word in sorted(URDU_SCRIPT, key=len, reverse=True):
        if word in t:
            t = t.replace(word, f" {URDU_SCRIPT[word]} ")
            foreign = True
    t = FILLER_RE.sub(" ", t)
    flagged: list[str] = []
    for pattern, english, is_verb in ROMAN_RULES:
        new = re.sub(pattern, (lambda m, e=english: f" {e} " if e else " "), t, flags=re.I)
        if new != t:
            foreign = True
            if is_verb and english:
                flagged.append(english)
            t = new
    t = " ".join(t.split()).strip(END_CHARS)
    if foreign:
        for phrase in flagged:
            low = t.lower()
            if low.endswith(" " + phrase) and not low.startswith(phrase):
                t = f"{phrase} {t[: -len(phrase)].strip()}"
        if EMAIL_RE.search(t) and EMAIL_ASK_RE.search(t):
            t = "check my important email" if re.search(r"\bimportant\b", t, re.I) else "check my email"
    t = LEAD_RE.sub("", t).strip(END_CHARS)
    return " ".join(t.split())


def _split_and_before_verb(part: str) -> list[str]:
    pattern = r"\s+and\s+(?=(?:" + "|".join(sorted(VERBS, key=len, reverse=True)) + r")\b)"
    return [p.strip() for p in re.split(pattern, part, flags=re.I) if p.strip()]


_OPEN_AND_TASK = re.compile(r"^\s*(open|launch|start)\s+(.{2,40}?)\s+and\s+((?:draw|paint|write|type|make|create|"
                            r"save|search|find|research|calculate|add|edit|design)\b.+)$", re.I)


def split_clauses(text: str) -> list[str]:
    m = _OPEN_AND_TASK.match(str(text or ""))
    if m:
        return [f"{m.group(1).lower()} {m.group(2).strip()}", m.group(3).strip()]
    """Split a command into clauses. Returns one item when the sentence is not a compound command.

    Commas, semicolons and "then" always separate clauses. "and" separates clauses when it is
    followed by a verb, or when the sentence is already a comma list ("Chrome, Discord and Spotify").
    In a comma list, a clause without its own verb inherits the last verb: "open Chrome, Discord"
    becomes "open Chrome" and "open Discord".
    """
    t = " ".join(str(text or "").split())
    if not t:
        return []
    parts = [p.strip() for p in re.split(r"\s*(?:,|;|\bthen\b)\s*", t, flags=re.I) if p.strip()]
    list_context = len(parts) > 1
    clauses: list[str] = []
    for part in parts:
        if list_context:
            clauses.extend(p.strip() for p in re.split(r"\s+and\s+", part, flags=re.I) if p.strip())
        else:
            clauses.extend(_split_and_before_verb(part) or [part])
    if not list_context:
        return clauses
    result, verb = [], None
    for clause in clauses:
        words = clause.split()
        first = words[0].lower() if words else ""
        if first in VERBS:
            verb = first
            result.append(clause)
        elif verb:
            result.append(f"{verb} {clause}")
        else:
            result.append(clause)
    return result


def detect_language(text: str) -> str:
    """'ur' (Urdu script), 'roman-ur' (Roman Urdu), 'mixed' (Urdu script with English letters) or 'en'."""
    t = str(text or "")
    has_urdu, has_latin = bool(URDU_RE.search(t)), bool(LATIN_RE.search(t))
    if has_urdu:
        return "mixed" if has_latin else "ur"
    words = {w.lower().strip(END_CHARS) for w in t.split()}
    if words & ROMAN_MARKERS:
        return "roman-ur"
    return "en"


LANGUAGE_NAMES = {"english": "en", "en": "en", "urdu": "ur", "roman urdu": "roman-ur",
                  "auto": "auto", "automatic": "auto"}


def _verb_of(clause: str) -> str | None:
    words = clause.split()
    return words[0].lower() if words and words[0].lower() in VERBS else None


def understand(text: str) -> list[str]:
    t = strip_wake(str(text or "")).strip()
    m = _OPEN_AND_TASK.match(t)
    if m:
        return [f"{m.group(1).lower()} {m.group(2).strip()}", m.group(3).strip()]
    """The main entry point: split first, then translate each part, then fill in missing verbs.

    Splitting happens before translation, so Roman Urdu word order is handled per clause:
      "Chrome kholo aur Discord band karo"  -> ["open Chrome", "close Discord"]
      "Discord aur Spotify band kar do"     -> ["close Discord", "close Spotify"]
      "Open Chrome, Discord and Spotify"    -> ["open Chrome", "open Discord", "open Spotify"]
    A single command comes back as a one-item list.
    """
    t = " ".join(str(text or "").split())
    t = strip_wake(t)
    t = FILLER_RE.sub(" ", t).strip()
    if not t:
        return []
    parts = [p.strip() for p in re.split(r"\s*(?:,|;|\bthen\b)\s*", t, flags=re.I) if p.strip()]
    list_context = len(parts) > 1
    pieces: list[str] = []
    for part in parts:
        if re.search(r"\baur\b", part, re.I):
            list_context = True
            pieces.extend(p.strip() for p in re.split(r"\s+aur\s+", part, flags=re.I) if p.strip())
        elif list_context:
            pieces.extend(p.strip() for p in re.split(r"\s+and\s+", part, flags=re.I) if p.strip())
        else:
            pieces.extend(_split_and_before_verb(part) or [part])
    translated = [normalize(p) for p in pieces]
    translated = [c for c in translated if c]
    if len(translated) < 2 or not list_context:
        return translated
    result = list(translated)
    last_verb = None
    for i, clause in enumerate(result):
        v = _verb_of(clause)
        if v:
            last_verb = v
        elif last_verb:
            result[i] = f"{last_verb} {clause}"
    next_verb = None
    for i in range(len(result) - 1, -1, -1):
        v = _verb_of(result[i])
        if v:
            next_verb = v
        elif next_verb:
            result[i] = f"{next_verb} {result[i]}"
    return result
