"""Understands what a message is FOR before Alya decides to act on it.

Rules are conservative on purpose. When unsure, a sentence is treated as conversation, and conversation never runs
a PC action. A message is split into sentences, so 'Stop. Don't delete it. Research it instead.' yields a
cancellation, a negated (blocked) instruction, and a real research request.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import alya_plan

ACTION_VERBS = frozenset({
    "open", "close", "launch", "start", "run", "find", "locate", "search", "show", "list", "create", "make", "new",
    "rename", "copy", "move", "delete", "remove", "erase", "trash", "take", "switch", "minimize", "minimise",
    "maximize", "maximise", "restore", "lock", "play", "pause", "skip", "write", "type", "press", "click", "save",
    "remember", "forget", "update", "set", "turn", "increase", "decrease", "mute", "unmute", "shut", "restart",
    "reboot", "read", "summarize", "summarise", "translate", "draft", "send", "email", "research", "look", "check",
    "refresh", "index", "reveal", "fetch", "download", "install", "uninstall", "go", "take",
})
QUESTION_WORDS = frozenset({
    "what", "why", "how", "which", "who", "whom", "whose", "where", "when", "is", "are", "was", "were", "does", "do",
    "did", "can", "could", "should", "would", "will", "shall", "may", "might",
})
FILLERS = re.compile(
    r"^(?:(?:hey|hi|ok|okay|so|well|alya|please|just|now|right|then|and)\b[,\s]*"
    r"|(?:can|could|would|will|can u|could u)\s+(?:you|u)\s+(?:please\s+)?"
    r"|(?:i want to|i'd like to|i would like to|i need you to|let'?s|let us|go ahead and)\s+)+", re.I)
CANCEL_RE = re.compile(
    r"^(?:stop(?: it| that| now)?|cancel(?: that| it| this| everything)?|never ?mind|don'?t continue|"
    r"leave it(?: for now| alone)?|hold on|wait|abort|enough)\b[.!,]*\s*", re.I)
CORRECTION_RE = re.compile(r"^(?:no,?\s+(?=\w)|actually,?\s+|i meant\b|i said\b|not that\b)", re.I)
NEG_RE = re.compile(r"\b(?:don'?t|do not|never|no need to|shouldn'?t|should not|without|not to)\b", re.I)
HYPO_RE = re.compile(
    r"\b(?:what if|suppose|imagine|hypothetically|what happens if|what would happen|would it|"
    r"would (?:that|this|deleting|moving|closing)|if i (?:were to|had to)|is it possible)\b", re.I)
QUOTED_RE = re.compile(
    r"\b(?:told me|tells me|said (?:i|to|that)|says (?:to|i|that)|according to|asked me to|suggested (?:i|that)|"
    r"(?:friend|colleague|brother|sister|boss|teacher|someone|somebody) (?:said|told|says|asked|suggested)|"
    r"the (?:tutorial|article|website|video|guide|forum|post|docs|manual) (?:says|said|asks|told|suggests))\b", re.I)
FUTURE_RE = re.compile(
    r"\b(?:i'?m thinking (?:about|of)|i was thinking|i might|i may|maybe i|someday|one day|i'?m considering|"
    r"i should probably|i think i should|i need to|i have to|i'?ll probably)\b", re.I)
STYLE_RE = re.compile(
    r"\b(?:shorter|simpler|simple words|more detail|in urdu|in roman urdu|be brief|formal|casual|bullet points|"
    r"speak slower|speak faster|slower|faster|less words|more words)\b", re.I)
CONFIRM_WORDS = frozenset(alya_plan.STRICT_YES)


@dataclass
class Interpretation:
    parts: list = field(default_factory=list)       # (category, sentence) in the order spoken
    cancel_requested: bool = False
    remainder: str = ""                             # what is left after a cancellation phrase

    @property
    def action_text(self) -> str:
        return " ".join(s for c, s in self.parts if c == "action")

    @property
    def has_actions(self) -> bool:
        return any(c == "action" for c, _ in self.parts)

    @property
    def category(self) -> str:
        """The category that governs what tools may run for this whole message."""
        if self.has_actions:
            return "action"
        for c, _ in self.parts:
            if c not in ("cancellation", "confirmation"):
                return c
        return "confirmation" if any(c == "confirmation" for c, _ in self.parts) else "conversation"


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def _imperative_verb(low: str) -> str | None:
    stripped = FILLERS.sub("", low, count=1).strip(" .!?,")
    first = re.match(r"[a-z']+", stripped)
    if first and first.group(0) in ACTION_VERBS:
        return first.group(0)
    return None


def _is_question(low: str) -> bool:
    if low.rstrip().endswith("?"):
        return True
    first = re.match(r"[a-z']+", low)
    return bool(first and first.group(0) in QUESTION_WORDS)


def classify_sentence(sentence: str) -> str:
    low = sentence.lower().strip()
    norm = low.strip(" .!?,")
    if not norm:
        return "conversation"
    if norm in CONFIRM_WORDS:
        return "confirmation"
    if CANCEL_RE.match(low):
        return "cancellation"
    if STYLE_RE.search(low) and not _imperative_verb(low):
        return "style"
    if HYPO_RE.search(low):
        return "hypothetical"
    if QUOTED_RE.search(low):
        return "quoted"
    if NEG_RE.search(low):
        return "negated"
    if _imperative_verb(low):
        return "action"
    if FUTURE_RE.search(low):
        return "future"
    if _is_question(low):
        return "question"
    return "conversation"


def interpret(text: str) -> Interpretation:
    result = Interpretation()
    sentences = _sentences(text)
    for index, sentence in enumerate(sentences):
        category = classify_sentence(sentence)
        if category == "cancellation" and index == 0:
            result.cancel_requested = True
            rest = CANCEL_RE.sub("", sentence, count=1).strip()
            if rest:
                result.parts.append(("cancellation", sentence))
                result.remainder = " ".join([rest] + sentences[1:])
                return _reclassify(result)
            continue
        if CORRECTION_RE.match(sentence.strip()) and index == 0:
            body = CORRECTION_RE.sub("", sentence.strip(), count=1).strip()
            if body:
                result.parts.append(("correction", sentence))
                category = classify_sentence(body)
                result.parts.append((category, body))
                continue
        result.parts.append((category, sentence))
    if result.cancel_requested:
        result.remainder = " ".join(s for c, s in result.parts if c not in ("cancellation",))
    return result


def _reclassify(result: Interpretation) -> Interpretation:
    """After a cancellation, the rest of the message is interpreted on its own (for example 'Research it instead')."""
    rest_parts = []
    for sentence in _sentences(result.remainder):
        rest_parts.append((classify_sentence(sentence), sentence))
    result.parts = [p for p in result.parts if p[0] == "cancellation"] + rest_parts
    result.remainder = " ".join(s for c, s in rest_parts)
    return result


def is_cancel_only(text: str) -> bool:
    """True when the message is nothing but a stop or cancel (no remaining instruction)."""
    it = interpret(text)
    return it.cancel_requested and not it.remainder.strip()
