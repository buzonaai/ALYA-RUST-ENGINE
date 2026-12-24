"""
alya_modes.py - which kind of AI Alya is using right now. Alya never claims cloud AI is offline AI.

  online        Groq answers (needs a key and a working connection)
  offline-local Ollama answers with a model you have installed
  offline-basic no AI; only local commands work (open apps, volume, files, memory, safe checks)
"""
from __future__ import annotations

ONLINE = "online"
LOCAL = "offline-local"
BASIC = "offline-basic"
LABELS = {ONLINE: "Online AI (Groq)", LOCAL: "Offline local AI (Ollama)", BASIC: "Basic commands only"}


def choose_mode(groq_key_set: bool, groq_reachable: bool, ollama_ready: bool) -> tuple[str, str]:
    """Return (mode, sentence to tell the user)."""
    if groq_key_set and groq_reachable:
        return ONLINE, "Online AI is ready."
    if not groq_key_set:
        why = "no Groq key is set"
    else:
        why = "Groq can't be reached right now"
    if ollama_ready:
        return LOCAL, (f"{why}, so answers come from your local model. "
                       "Local answers can be less capable.")
    return BASIC, (f"{why}, and no local model is ready. I can still open apps, control volume, "
                   "manage files and memory, and run the safe checks.")


def _model_names(resp) -> list[str]:
    items = resp.get("models", []) if isinstance(resp, dict) else (getattr(resp, "models", None) or [])
    names = []
    for item in items:
        if isinstance(item, dict):
            name = item.get("model") or item.get("name")
        else:
            name = getattr(item, "model", None) or getattr(item, "name", None)
        if name:
            names.append(str(name))
    return names


def ollama_model_ready(client, model: str) -> bool:
    """True only if Ollama is running AND this model is installed. Never assumes a download."""
    if client is None or not model:
        return False
    try:
        names = _model_names(client.list())
    except Exception:
        return False
    wanted = model if ":" in model else model + ":latest"
    return any(n == model or n == wanted for n in names)
