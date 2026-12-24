"""Alya timing instrumentation (Phase 0).

Off unless the environment variable ALYA_TIMELINE is set to 1. When on, every event is one JSON
line in timeline.jsonl in Alya's data folder (or the path in ALYA_TIMELINE_PATH).

Privacy: only stage names, numbers, booleans and short route or tool names are written.
Transcripts, typed text, tool arguments, file paths and screen content are never passed in, and
any field outside the allow-list is dropped.

A voice turn starts at 'phrase_captured'. Every other stage is measured in milliseconds from it.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

MAX_BYTES = 5 * 1024 * 1024
ALLOWED_FIELDS = frozenset({"seconds", "chars", "hit", "tool", "tool_calls", "model"})
SHORT_TEXT_FIELDS = frozenset({"tool", "model"})
SHORT_TEXT_LIMIT = 40


def enabled_from_env() -> bool:
    return os.environ.get("ALYA_TIMELINE", "").strip().lower() in {"1", "on", "yes", "true"}


def default_path() -> Path:
    override = os.environ.get("ALYA_TIMELINE_PATH", "").strip()
    if override:
        return Path(override)
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / "Alya" / "timeline.jsonl"


def clean_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Keep only allow-listed fields with safe types. Anything else (text, paths, args) is dropped."""
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if key not in ALLOWED_FIELDS:
            continue
        if isinstance(value, bool):
            out[key] = value
        elif isinstance(value, int):
            out[key] = value
        elif isinstance(value, float):
            out[key] = round(value, 2)
        elif isinstance(value, str) and key in SHORT_TEXT_FIELDS and len(value) <= SHORT_TEXT_LIMIT:
            out[key] = value
    return out


class Timeline:
    def __init__(self, path: Path, *, enabled: bool,
                 clock: Callable[[], float] = time.perf_counter,
                 wall: Callable[[], float] = time.time,
                 max_bytes: int = MAX_BYTES) -> None:
        self.path = path
        self.enabled = enabled
        self._clock = clock
        self._wall = wall
        self._max_bytes = max_bytes
        self._lock = threading.Lock()
        self.turn = 0
        self._t0 = 0.0
        self._once: set[str] = set()

    def begin_turn(self) -> None:
        with self._lock:
            self.turn += 1
            self._t0 = self._clock()
            self._once = set()

    def mark(self, stage: str, **fields: Any) -> None:
        if not self.enabled:
            return
        try:
            if stage == "phrase_captured":
                self.begin_turn()
            with self._lock:
                ms = (self._clock() - self._t0) * 1000.0
                record: dict[str, Any] = {"ts": round(self._wall(), 3), "turn": self.turn,
                                          "stage": stage, "ms": round(ms, 1)}
            record.update(clean_fields(fields))
            self._write(record)
        except Exception:
            # Instrumentation must never break the assistant.
            pass

    def mark_once(self, stage: str, **fields: Any) -> None:
        with self._lock:
            if stage in self._once:
                return
            self._once.add(stage)
        self.mark(stage, **fields)

    def _write(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, separators=(",", ":")) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > self._max_bytes:
                self.path.replace(self.path.with_suffix(".1.jsonl"))
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)


TIMELINE = Timeline(default_path(), enabled=enabled_from_env())
mark = TIMELINE.mark
mark_once = TIMELINE.mark_once


# ---- analysis ------------------------------------------------------------------------------

def percentile(values: list[float], pct: float) -> float:
    if not values:
        raise ValueError("no samples")
    ordered = sorted(values)
    rank = max(1, -(-int(pct * len(ordered)) // 100))
    return ordered[min(rank, len(ordered)) - 1]


def _per_turn(lines: Iterable[str]) -> dict[int, dict[str, list[float]]]:
    turns: dict[int, dict[str, list[float]]] = {}
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        turn, stage, ms = rec.get("turn"), rec.get("stage"), rec.get("ms")
        if turn is None or stage is None or ms is None:
            continue
        turns.setdefault(int(turn), {}).setdefault(str(stage), []).append(float(ms))
    return turns


def _first(stages: dict[str, list[float]], name: str) -> float | None:
    values = stages.get(name)
    return values[0] if values else None


def _turn_metrics(stages: dict[str, list[float]]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}

    def add(metric: str, value: float | None) -> None:
        if value is not None and value >= 0:
            out.setdefault(metric, []).append(value)

    def diff(a: str, b: str) -> float | None:
        x, y = _first(stages, a), _first(stages, b)
        return None if x is None or y is None else y - x

    add("speech_to_command_ms", _first(stages, "command_ready"))
    add("stt_ms", diff("stt_request", "stt_response"))
    add("agent_ms", diff("agent_start", "agent_response"))
    add("llm_first_token_ms", diff("llm_request", "llm_first_token"))
    add("tts_to_playback_ms", diff("tts_request", "playback_start"))
    add("first_audio_ms", _first(stages, "playback_start"))
    starts, ends = stages.get("tool_start", []), stages.get("tool_end", [])
    for start, end in zip(starts, ends):
        add("tool_ms", end - start)
    return out


def summarize(lines: Iterable[str]) -> dict[str, dict[str, float]]:
    """Median and 95th percentile per metric, across voice turns that reached that stage."""
    collected: dict[str, list[float]] = {}
    for stages in _per_turn(lines).values():
        for metric, values in _turn_metrics(stages).items():
            collected.setdefault(metric, []).extend(values)
    result: dict[str, dict[str, float]] = {}
    for metric in sorted(collected):
        values = collected[metric]
        median = sorted(values)[len(values) // 2] if len(values) % 2 else (
            sum(sorted(values)[len(values) // 2 - 1: len(values) // 2 + 1]) / 2)
        result[metric] = {"n": len(values), "median_ms": round(median, 1),
                          "p95_ms": round(percentile(values, 95), 1)}
    return result


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "summarize":
        print("usage: python alya_timeline.py summarize <timeline.jsonl>")
        return 2
    lines = Path(argv[1]).read_text(encoding="utf-8").splitlines()
    summary = summarize(lines)
    if not summary:
        print("No voice turns with timing data found.")
        return 1
    print(f"{'metric':<24}{'n':>6}{'median ms':>12}{'p95 ms':>10}")
    for metric, row in summary.items():
        print(f"{metric:<24}{row['n']:>6}{row['median_ms']:>12}{row['p95_ms']:>10}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
