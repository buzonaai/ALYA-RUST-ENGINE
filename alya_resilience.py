"""
alya_resilience.py - retry, exponential backoff and model fallback for AI API calls.

Standard library only. Works with any SDK whose errors expose `status_code` or
`response.status_code` (the Groq SDK does).
"""
from __future__ import annotations

import random
import re
import time

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
_MODEL_GONE = re.compile(r"model[_ ]not[_ ]found|does not exist|decommission", re.I)
_NETWORK_NAMES = ("timeout", "connection", "ratelimit", "rate_limit", "internalserver")


def status_of(exc: BaseException) -> int | None:
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(getattr(exc, "response", None), "status_code", None)
    try:
        return int(code) if code is not None else None
    except (TypeError, ValueError):
        return None


def retry_after(exc: BaseException) -> float | None:
    """Seconds the server asked us to wait (Retry-After header), capped at 60."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        value = headers.get("retry-after")
    except Exception:
        return None
    if value is None:
        return None
    try:
        return min(float(value), 60.0)
    except ValueError:
        return None


def is_retryable(exc: BaseException) -> bool:
    """Rate limits, server errors and network drops are worth retrying. Bad keys and bad requests are not."""
    code = status_of(exc)
    if code is not None:
        return code in RETRY_STATUS
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True
    name = type(exc).__name__.lower()
    return any(k in name for k in _NETWORK_NAMES)


def is_model_gone(exc: BaseException) -> bool:
    """True when the provider says this model ID no longer exists, so another model should be tried."""
    return status_of(exc) == 404 or bool(_MODEL_GONE.search(str(exc)))


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 20.0, rng=random.random) -> float:
    """Exponential delay for attempt 0,1,2... with up to 25% random jitter."""
    delay = min(cap, base * (2 ** attempt))
    return delay + rng() * delay * 0.25


def call_with_backoff(fn, *, tries: int = 4, base: float = 1.0, cap: float = 20.0,
                      sleep=time.sleep, on_retry=None):
    """Call fn(). Retry retryable failures with backoff; raise anything else immediately."""
    last: BaseException | None = None
    for attempt in range(max(1, tries)):
        try:
            return fn()
        except Exception as e:
            last = e
            if attempt == max(1, tries) - 1 or not is_retryable(e):
                raise
            delay = retry_after(e) or backoff_delay(attempt, base, cap)
            if on_retry:
                on_retry(attempt + 1, delay, e)
            sleep(delay)
    raise last  # pragma: no cover - loop always returns or raises


def call_with_fallback(models, make_call, **backoff_kwargs):
    """Try each model in order (each with backoff). Returns (result, model_used).

    Moves on to the next model when a model is gone or still failing after retries.
    Stops immediately on errors that no other model would fix (for example a rejected API key).
    """
    if not models:
        raise RuntimeError("No models are configured.")
    last: BaseException | None = None
    for model in models:
        try:
            return call_with_backoff(lambda m=model: make_call(m), **backoff_kwargs), model
        except Exception as e:
            last = e
            if is_model_gone(e) or is_retryable(e):
                continue
            raise
    raise last  # type: ignore[misc]
