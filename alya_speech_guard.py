"""Speech protection (Round 9). Pure logic: no audio, no network.

- EngineBreaker: after a voice provider fails, it is skipped for a cool-down, so the next sentence does not wait
  through the same timeout again. It is tried again automatically once the cool-down has passed.
- run_chain: tries the voice engines in order and returns the first audio. Records timing marks and failure kinds.
- cut_long: splits an overlong sentence at a comma or word boundary, so the first audio is not held back.
"""

from __future__ import annotations

import socket
import time


def classify_failure(exc: BaseException) -> str:
    if isinstance(exc, (TimeoutError, socket.timeout)) or "timeout" in type(exc).__name__.lower():
        return "timeout"
    if "timed out" in str(exc).lower():
        return "timeout"
    if isinstance(exc, (ConnectionError, OSError)):
        return "unavailable"
    return "error"


class EngineBreaker:
    def __init__(self, cooldown_s: float = 60.0, clock=time.monotonic) -> None:
        self.cooldown_s = max(0.0, float(cooldown_s))
        self._clock = clock
        self._until: dict[str, float] = {}
        self.reasons: dict[str, str] = {}

    def available(self, name: str) -> bool:
        return self._clock() >= self._until.get(name, 0.0)

    def record_failure(self, name: str, reason: str) -> None:
        self._until[name] = self._clock() + self.cooldown_s
        self.reasons[name] = reason

    def record_success(self, name: str) -> None:
        self._until.pop(name, None)
        self.reasons.pop(name, None)

    def seconds_left(self, name: str) -> float:
        return max(0.0, self._until.get(name, 0.0) - self._clock())


def run_chain(engines, breaker: EngineBreaker, dead: set, mark=None, log=None):
    """engines: list of (name, zero-argument function returning audio). Returns (audio or None, last error text)."""
    mark = mark or (lambda *a, **k: None)
    log = log or (lambda m: None)
    last_err = ""
    for name, fn in engines:
        if name in dead:
            continue
        if not breaker.available(name):
            mark("tts_skipped", engine=name)
            continue
        try:
            audio = fn()
            breaker.record_success(name)
            mark("tts_first_audio", engine=name)
            return audio, ""
        except ImportError as err:
            dead.add(name)
            last_err = f"{name}: {err}"
        except Exception as err:                                  # noqa: BLE001 - reported, then the next engine runs
            kind = classify_failure(err)
            breaker.record_failure(name, kind)
            mark("tts_failed", engine=name, kind=kind)
            mark("tts_fallback", engine=name)
            last_err = f"{name}: {err}"
        log(f"[tts] {last_err}")
    return None, last_err


def cut_long(buf: str, limit: int = 160, minimum: int = 60):
    """If buf is longer than limit with no sentence end, return (piece, rest) cut at the last comma or space."""
    if len(buf) <= limit:
        return None
    k = max(buf.rfind(", ", 0, limit), buf.rfind(" ", 0, limit))
    if k < minimum:
        return None
    return buf[:k + 1].rstrip(), buf[k + 1:].lstrip()
