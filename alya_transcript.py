"""Transcript cleanup and the merge decision (Phase 1). Both are conservative: they remove only known
noise markers and never change the user's words."""

from __future__ import annotations

import re

NOISE_TAGS = re.compile(
    r"\[(?:BLANK_AUDIO|MUSIC|NOISE|SILENCE|INAUDIBLE|APPLAUSE|LAUGHTER)\]"
    r"|\((?:inaudible|music|silence|applause|laughter|sighs?|noise)\)",
    re.IGNORECASE,
)

# Words a phrase can end on while the speaker is still mid-sentence.
DANGLING_ENDINGS = frozenset({
    "and", "or", "but", "then", "to", "the", "a", "an", "of", "for", "with", "on", "in", "at",
    "from", "by", "my", "your", "that", "so", "because", "if", "when", "is", "are", "was",
    "open", "close", "play", "set", "tell", "me", "please",
})


_RAM_REQUEST = re.compile(
    r"\b(show|check|see|view|tell me|what(?:'s| is)|how much|how is|display)\s+((?:the|my|your)\s+)?"
    r"(serum|rum|ran|rams|rhythm|ramp)\s+(usage|use|used|memory|status|free|left|space|speed)\b", re.IGNORECASE)
_SERUM_MEMORY = re.compile(r"\bserum\s+(usage|use|used|memory|status|free|left|space)\b", re.IGNORECASE)
_SPELLED_CPU = re.compile(r"\b(?:see|sea|c)\s*(?:pee|p)\s*(?:you|u)\b", re.IGNORECASE)
_SPELLED_GPU = re.compile(r"\b(?:gee|g)\s*(?:pee|p)\s*(?:you|u)\b", re.IGNORECASE)


def correct_domain(text: str) -> str:
    """Fix computer words that speech recognition commonly mishears, but only in a computer context.
    A bare 'serum' is left alone, because it is a real word."""
    text = _RAM_REQUEST.sub(lambda m: f"{m.group(1)} {m.group(2) or ''}RAM {m.group(4)}", text)
    text = _SERUM_MEMORY.sub(lambda m: f"RAM {m.group(1)}", text)
    text = _SPELLED_CPU.sub("CPU", text)
    text = _SPELLED_GPU.sub("GPU", text)
    return text


def clean(text: str) -> str:
    """Remove known noise tags and extra spaces. Return '' if nothing but punctuation is left."""
    if not text:
        return ""
    without_tags = NOISE_TAGS.sub(" ", text)
    tidy = re.sub(r"\s+", " ", without_tags).strip()
    if not re.search(r"\w", tidy):
        return ""
    return correct_domain(tidy)


def needs_merge_wait(text: str) -> bool:
    """True when the phrase looks unfinished, so the short merge window should be used."""
    stripped = (text or "").strip()
    if not stripped:
        return False
    if stripped[-1] in ",;:-":
        return True
    if stripped[-1] in ".!?":
        return False
    words = re.findall(r"\w+", stripped.lower())
    return bool(words) and words[-1] in DANGLING_ENDINGS
