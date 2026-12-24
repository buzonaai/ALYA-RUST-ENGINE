"""GPU information from NVIDIA's own tool (nvidia-smi, installed with the NVIDIA driver).

Nothing is estimated: a value the driver does not report is shown as 'not reported'.
Runs a fixed command with no shell. Windows behaviour is NOT yet tested on Windows.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

QUERY = "name,memory.total,memory.used,utilization.gpu,temperature.gpu"
UNREPORTED = {"", "[n/a]", "n/a", "[not supported]", "[unknown error]", "[insufficient permissions]"}
NO_WINDOW = 0x08000000


def _num(text: str):
    t = (text or "").strip().rstrip("%").replace("MiB", "").replace("C", "").strip()
    if t.lower() in UNREPORTED:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def parse_nvidia_smi(output: str) -> list[dict]:
    rows = []
    for line in (output or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 5 or not parts[0]:
            continue
        name, total, used, util, temp = parts
        mem_total, mem_used = _num(total), _num(used)
        rows.append({
            "name": name,
            "memory_total_mb": None if mem_total is None else int(mem_total),
            "memory_used_mb": None if mem_used is None else int(mem_used),
            "utilization_percent": _num(util),
            "temperature_c": _num(temp),
        })
    return rows


def _default_run(argv: list[str], timeout: float) -> str:
    kwargs = {"capture_output": True, "text": True, "timeout": timeout, "check": True}
    if os.name == "nt":
        kwargs["creationflags"] = NO_WINDOW
    return subprocess.run(argv, **kwargs).stdout



def query_gpus(run=None) -> tuple[list[dict], str]:
    exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    if run is None and not (Path(exe).exists() or shutil.which(exe)):
        return [], "the NVIDIA driver tools (nvidia-smi) were not found, so I can't read the GPU"
    argv = [exe, f"--query-gpu={QUERY}", "--format=csv,noheader,nounits"]
    try:
        out = (run or _default_run)(argv, 5.0)
    except subprocess.CalledProcessError as err:
        first = (err.stderr or err.stdout or "").strip().splitlines()[:1]
        return [], "nvidia-smi reported an error" + (f": {first[0][:120]}" if first else "")
    except Exception as err:
        return [], f"nvidia-smi could not run ({type(err).__name__})"
    rows = parse_nvidia_smi(out)
    if not rows:
        return [], "nvidia-smi returned no GPU"
    return rows, ""


def gpu_summary(run=None) -> str:
    rows, why = query_gpus(run)
    if not rows:
        return f"I can't read the GPU: {why}."
    parts = []
    for r in rows[:2]:
        mem = f"{r['memory_total_mb']} MB total" if r["memory_total_mb"] is not None else "total memory not reported"
        used = f", {r['memory_used_mb']} MB in use" if r["memory_used_mb"] is not None else ""
        util = (f"{r['utilization_percent']:.0f} percent" if r["utilization_percent"] is not None
                else "not reported by this driver")
        temp = (f"{r['temperature_c']:.0f} degrees C" if r["temperature_c"] is not None else "not reported")
        parts.append(f"GPU: {r['name']}. Memory: {mem}{used}. Utilization: {util}. Temperature: {temp}.")
    return " ".join(parts)
