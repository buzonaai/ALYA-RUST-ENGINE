"""Bridge between Alya's chat path and the alya_providers manager (Milestone 1).

Used only when PROVIDER_LAYER is True in alya.py. The default is False, so Alya 1.0's Groq path runs exactly
as before. Plain Python only: nothing here imports Alya's GUI or speech modules, so it is testable anywhere.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from alya_providers import (Message, ProviderManager, Settings, SettingsError, UsageLedger, default_store,
                            load_settings)
from alya_providers.settings import default_data_dir, default_providers

log = logging.getLogger("alya.bridge")


def _defaults(groq_model: str) -> Settings:
    providers = [replace(p, model=groq_model) if p.name == "groq" else p for p in default_providers()]
    settings = Settings(providers=providers)
    settings.validate()
    return settings


def build_runtime(groq_model: str, data_dir: Path | None = None, store: Any = None) -> tuple[ProviderManager | None, str]:
    """Create the manager from providers.json (or safe defaults). Returns (manager, problem_or_empty)."""
    base = data_dir or default_data_dir()
    try:
        settings = load_settings(base / "providers.json") if (base / "providers.json").exists() else _defaults(groq_model)
    except SettingsError as err:
        return None, f"providers.json needs fixing: {err}"
    try:
        ledger = UsageLedger(base / "usage.json")
    except (OSError, ValueError) as err:
        return None, f"the usage file could not be read: {type(err).__name__}"
    return ProviderManager(settings, store or default_store(), ledger), ""


def visible_text(events: Iterable[Any], strip: Any) -> Iterator[str]:
    """Remove <think> blocks from the text events, exactly as the Groq path does, and yield what is shown."""
    for event in events:
        if event.kind == "text" and event.text:
            shown = strip.feed(event.text)
            if shown:
                yield shown
    tail = strip.flush()
    if tail:
        yield tail


def to_messages(system_text: str, history: Iterable[dict], user_text: str) -> list[Message]:
    messages = [Message("system", system_text)]
    for item in history:
        role, content = item.get("role"), item.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            messages.append(Message(role, content))
    messages.append(Message("user", user_text))
    return messages


def stream_reply(manager: ProviderManager, messages: list[Message], strip: Any, *,
                 max_tokens: int = 1000, temperature: float = 0.6) -> Iterator[str]:
    """Yield visible reply pieces. Provider errors propagate, so the caller can fall back if nothing was shown."""
    events = manager.stream(messages, task="chat", max_tokens=max_tokens, temperature=temperature)
    yield from visible_text(events, strip)
