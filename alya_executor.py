"""Runs a task's steps in order. Before every step it checks the task's cancel token; a cancelled task stops there and
says exactly which steps finished and which did not. Each step can be verified; a failed check stops the task."""

from __future__ import annotations

from alya_tasks import Cancelled, Task, TaskManager


def run_steps(task: Task, steps: list, manager: TaskManager) -> dict:
    """steps: list of (label, action, verify). action(token) returns a result string. verify(result) -> bool or None."""
    completed: list[str] = []
    for label, action, verify in steps:
        if task.token.cancelled:
            manager.finish(task, "cancelled", error=f"stopped before: {label}")
            return {"status": "cancelled", "completed": completed, "stopped_before": label}
        try:
            result = action(task.token)
        except Cancelled:
            manager.finish(task, "cancelled", error=f"stopped during: {label}")
            return {"status": "cancelled", "completed": completed, "stopped_during": label}
        except Exception as err:
            manager.finish(task, "failed", error=f"{label}: {err}")
            return {"status": "failed", "completed": completed, "failed_step": label, "error": str(err)}
        if verify is not None and not verify(result):
            manager.finish(task, "failed", error=f"could not confirm: {label}")
            return {"status": "failed", "completed": completed, "failed_step": label,
                    "error": f"I could not confirm that '{label}' worked."}
        completed.append(label)
        task.steps_done += 1
    manager.finish(task, "done", result="; ".join(completed))
    return {"status": "done", "completed": completed}
