"""User voice settings in voice_settings.json (in the Alya data folder). Bad values fall back to safe defaults
and are reported, never silently ignored."""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS = {"pause_seconds": 2.5, "speech_rate_percent": -10, "pyttsx3_rate": 150, "transcript_cleanup": True,
            "tts_edge_timeout": 6.0, "tts_groq_timeout": 8.0, "tts_cooldown_seconds": 60}
RANGES = {"pause_seconds": (1.0, 4.0), "speech_rate_percent": (-40, 10), "pyttsx3_rate": (100, 220),
          "tts_edge_timeout": (2.0, 30.0), "tts_groq_timeout": (2.0, 30.0), "tts_cooldown_seconds": (10, 600)}


def default_path() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "Alya" / "voice_settings.json"


def load_with_report(path: Path | None = None) -> tuple[dict, list[str]]:
    target = path or default_path()
    values = dict(DEFAULTS)
    problems: list[str] = []
    if not target.exists():
        return values, problems
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        return values, [f"voice_settings.json could not be read ({type(err).__name__}); using defaults"]
    if not isinstance(raw, dict):
        return values, ["voice_settings.json must contain a JSON object; using defaults"]
    for key, value in raw.items():
        if key not in DEFAULTS:
            problems.append(f"unknown voice setting '{key}' was ignored")
            continue
        if key == "transcript_cleanup":
            if isinstance(value, bool):
                values[key] = value
            else:
                problems.append("transcript_cleanup must be true or false; using the default")
            continue
        low, high = RANGES[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            problems.append(f"{key} must be a number; using the default")
            continue
        clamped = min(max(value, low), high)
        if clamped != value:
            problems.append(f"{key} must be between {low} and {high}; using {clamped}")
        values[key] = type(DEFAULTS[key])(clamped)
    return values, problems


def load(path: Path | None = None) -> dict:
    values, _ = load_with_report(path)
    return values
