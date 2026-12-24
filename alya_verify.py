"""Action verification (Milestone 1). An action is reported as done only when a check of the real state confirms it.

Rules built into this module:
- A check reads the real state (a window, a file, the text in a control). It never assumes the action worked.
- Actions that change content (typing, saving) are attempted ONCE. A failed check is reported, never repeated, because
  a repeat would duplicate the text or the change.
- Cancellation is checked before every action and every poll, so Stop ends waiting immediately.
"""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Outcome:
    ok: bool
    verified: bool
    attempts: int
    evidence: str = ""
    elapsed: float = 0.0
    note: str = ""


def _norm(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def typed_text_arrived(before: str, after: str, typed: str) -> bool:
    """True when the typed text appears in the window's text now, and did not already have that many copies before."""
    needle = _norm(typed).strip()
    if not needle:
        return False
    return _norm(after).count(needle) > _norm(before).count(needle)


def wait_until(check, timeout: float = 3.0, interval: float = 0.15, token=None,
               clock=time.monotonic, sleep=time.sleep) -> tuple[bool, str]:
    """Poll check() -> (ok, evidence) until it passes or the timeout ends. Honours cancellation on every poll."""
    start = clock()
    last = ""
    while True:
        if token is not None:
            token.raise_if_cancelled()
        ok, last = check()
        if ok:
            return True, last
        if clock() - start >= timeout:
            return False, last
        sleep(interval)


def perform_checked(action, check, *, attempts: int = 2, timeout: float = 3.0, interval: float = 0.15,
                    token=None, clock=time.monotonic, sleep=time.sleep) -> Outcome:
    """Run action(), then confirm with check(). Retries only when attempts > 1; use attempts=1 for content changes."""
    start = clock()
    last = ""
    tries = max(1, attempts)
    for n in range(1, tries + 1):
        if token is not None:
            token.raise_if_cancelled()
        action()
        ok, last = wait_until(check, timeout, interval, token, clock, sleep)
        if ok:
            return Outcome(True, True, n, last, clock() - start, "")
    return Outcome(False, False, tries, last, clock() - start, f"could not confirm after {tries} attempt(s)")
