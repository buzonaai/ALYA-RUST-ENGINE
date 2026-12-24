"""Tasks with IDs, states and cancellation. A running operation checks its CancelToken between steps, so 'stop' reaches
the work itself and not only the chat reply. Blocking Windows calls cannot be stopped mid-call; they finish, then the
task stops before its next step."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field


class Cancelled(RuntimeError):
    """Raised inside an executor when its task has been cancelled."""


class TaskConflict(RuntimeError):
    """A new destructive task cannot start while another destructive task is still running."""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise Cancelled("cancelled")


@dataclass
class Task:
    id: str
    title: str
    destructive: bool
    token: CancelToken = field(default_factory=CancelToken)
    state: str = "running"          # running, done, failed, cancelled, superseded
    created: float = field(default_factory=time.monotonic)
    finished: float | None = None
    steps_done: int = 0
    result: str = ""
    error: str = ""


class TaskManager:
    def __init__(self, history: int = 200) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, Task] = {}
        self._order: deque[str] = deque(maxlen=history)

    def _active(self) -> list[Task]:
        return [t for t in self._tasks.values() if t.state == "running"]

    def start(self, title: str, destructive: bool = False) -> Task:
        with self._lock:
            busy = [t for t in self._active() if t.destructive]
            if destructive and busy:
                raise TaskConflict(f"'{busy[0].title}' is still running. Stop it first, or wait for it to finish.")
            task = Task(id=uuid.uuid4().hex[:8], title=title, destructive=destructive)
            self._tasks[task.id] = task
            self._order.append(task.id)
            self._forget_old()
            return task

    def _forget_old(self) -> None:
        for tid in [k for k in self._tasks if k not in self._order]:
            del self._tasks[tid]

    def finish(self, task: Task, state: str, result: str = "", error: str = "") -> None:
        with self._lock:
            if task.state == "running":
                task.state = state
                task.finished = time.monotonic()
                task.result = result
                task.error = error

    def cancel_all(self, reason: str = "stopped by you") -> list[str]:
        with self._lock:
            cancelled = []
            for t in self._active():
                t.token.cancel()
                t.state = "cancelled"
                t.finished = time.monotonic()
                t.error = reason
                cancelled.append(t.title)
            return cancelled

    def cancel_latest(self, reason: str = "cancelled by you") -> str | None:
        with self._lock:
            active = self._active()
            if not active:
                return None
            t = max(active, key=lambda x: x.created)
            t.token.cancel()
            t.state = "cancelled"
            t.finished = time.monotonic()
            t.error = reason
            return t.title

    def supersede(self, title: str, destructive: bool = False) -> Task:
        """A new instruction that conflicts with running work stops that work first, then starts."""
        with self._lock:
            for t in self._active():
                t.token.cancel()
                t.state = "superseded"
                t.finished = time.monotonic()
                t.error = f"replaced by: {title}"
        return self.start(title, destructive)

    def latest_cancelled(self) -> bool:
        """True when the most recent task has been cancelled (for executors that poll between steps)."""
        with self._lock:
            if not self._order:
                return False
            last = self._tasks.get(self._order[-1])
            return bool(last and last.token.cancelled)

    def active(self) -> list[Task]:
        with self._lock:
            return list(self._active())

    def get(self, task_id: str) -> Task | None:
        with self._lock:
            return self._tasks.get(task_id)


TASKS = TaskManager()


class Turn:
    """What the current user message is for. Brain.handle sets it once per message. It defaults to action so that
    internal calls made while handling an action are not blocked."""

    def __init__(self) -> None:
        self.category = "action"

    def allows_agent(self) -> bool:
        return self.category == "action"

    def allows_local(self, low: str) -> bool:
        if self.category == "action":
            return True
        import alya_fsquery
        import alya_plan
        s = low or ""
        return bool(alya_plan.is_system_status_request(s) or alya_plan.is_current_app_request(s)
                    or alya_plan.memory_intent(s) or alya_fsquery.is_file_request(s) or alya_plan.drive_intent(s))


TURN = Turn()
