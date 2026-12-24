"""Real facts about this PC for 'remember my PC specs'. Only values the system reports are used; missing facts are left out."""

from __future__ import annotations

import platform


def collect(gpu_rows: list | None = None) -> dict:
    facts: dict = {}
    try:
        cpu = platform.processor() or ""
        if cpu:
            facts["cpu"] = cpu
    except Exception:
        pass
    try:
        import psutil
        facts["ram_gb"] = round(psutil.virtual_memory().total / (1024 ** 3))
    except Exception:
        pass
    try:
        facts["os"] = platform.platform(terse=True)
    except Exception:
        pass
    if gpu_rows:
        first = gpu_rows[0]
        facts["gpu"] = first.get("name") or ""
        if first.get("memory_total_mb"):
            facts["gpu_mb"] = first["memory_total_mb"]
    return facts


def format_specs(facts: dict) -> str:
    parts = []
    if facts.get("cpu"):
        parts.append(f"CPU {facts['cpu']}")
    if facts.get("ram_gb"):
        parts.append(f"RAM {facts['ram_gb']} GB")
    if facts.get("gpu"):
        gpu = facts["gpu"]
        if facts.get("gpu_mb"):
            gpu += f" ({facts['gpu_mb']} MB)"
        parts.append(f"GPU {gpu}")
    if facts.get("os"):
        parts.append(facts["os"])
    if not parts:
        return ""
    return "My PC specifications: " + "; ".join(parts) + "."
