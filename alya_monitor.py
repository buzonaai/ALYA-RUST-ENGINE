"""
alya_monitor.py - background PC checks that speak up only when something matters.

Every alert says what was measured and why it was raised. Alerts respect a cooldown per topic and
quiet hours. Only urgent alerts (critically low battery) are spoken during quiet hours.
Nothing is invented: a check that cannot read a value (for example no battery sensor) stays silent.
"""
from __future__ import annotations

import importlib
import threading
import time
from dataclasses import dataclass

LOW_BATTERY = 20
CRITICAL_BATTERY = 10
HIGH_RAM = 90
HIGH_CPU = 90
STREAK_NEEDED = 3


@dataclass(frozen=True)
class Observation:
    key: str
    text: str
    reason: str
    urgent: bool = False


def in_quiet_hours(hour: int, start: int, end: int) -> bool:
    """True inside the quiet window. The window may cross midnight (23 to 7)."""
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


class Streaks:
    """Counts how many checks in a row a condition has held."""

    def __init__(self):
        self._counts: dict[str, int] = {}

    def update(self, key: str, holds: bool) -> int:
        self._counts[key] = self._counts.get(key, 0) + 1 if holds else 0
        return self._counts[key]


def evaluate(sample: dict, streaks: Streaks) -> list[Observation]:
    """Turn one sample of measurements into observations. Pure: no Windows calls."""
    found: list[Observation] = []
    battery = sample.get("battery")
    if battery and not battery.get("plugged") and battery.get("percent") is not None:
        pct = float(battery["percent"])
        if pct <= LOW_BATTERY:
            found.append(Observation(
                "battery", f"Your battery is at {pct:.0f} percent and not charging.",
                f"I read the battery at {pct:.0f} percent, which is {LOW_BATTERY} percent or lower, "
                "and the charger is not connected.",
                urgent=pct <= CRITICAL_BATTERY))
    ram = sample.get("ram_percent")
    if streaks.update("ram", ram is not None and ram >= HIGH_RAM) >= STREAK_NEEDED:
        top = sample.get("top_memory_process")
        extra = f" The biggest user right now is {top}." if top else ""
        found.append(Observation(
            "ram", f"Memory is at {ram:.0f} percent.{extra}",
            f"Memory stayed at {HIGH_RAM} percent or higher for {STREAK_NEEDED} checks in a row."))
    cpu = sample.get("cpu_percent")
    if streaks.update("cpu", cpu is not None and cpu >= HIGH_CPU) >= STREAK_NEEDED:
        found.append(Observation(
            "cpu", f"The processor is at {cpu:.0f} percent.",
            f"Processor use stayed at {HIGH_CPU} percent or higher for {STREAK_NEEDED} checks in a row."))
    return found


class AlertPolicy:
    """Decides whether an observation may be announced now."""

    def __init__(self, cooldown: float = 1800.0, quiet: tuple[int, int] = (23, 7)):
        self.cooldown = cooldown
        self.quiet = quiet
        self._last: dict[str, float] = {}

    def allow(self, obs: Observation, now: float, hour: int) -> bool:
        if not obs.urgent and in_quiet_hours(hour, *self.quiet):
            return False
        last = self._last.get(obs.key)
        if last is not None and now - last < self.cooldown:
            return False
        self._last[obs.key] = now
        return True


class SystemSampler:
    """Reads CPU, memory and battery with psutil. Only reads; never changes anything."""

    def __init__(self, psutil_module=None):
        self._ps = psutil_module or importlib.import_module("psutil")

    def sample(self) -> dict:
        ps = self._ps
        data = {"cpu_percent": ps.cpu_percent(interval=None), "ram_percent": ps.virtual_memory().percent}
        try:
            battery = ps.sensors_battery()
        except Exception:
            battery = None
        data["battery"] = None if battery is None else {
            "percent": battery.percent, "plugged": bool(battery.power_plugged)}
        return data

    def top_memory_process(self) -> str | None:
        """The process using the most memory. Costs a process scan, so call it only when needed."""
        best, best_rss = None, -1
        for proc in self._ps.process_iter(["name", "memory_info"]):
            try:
                rss = proc.info["memory_info"].rss
                if rss > best_rss:
                    best, best_rss = proc.info["name"], rss
            except Exception:
                continue
        return best


class SystemMonitor(threading.Thread):
    def __init__(self, sampler, notify, policy: AlertPolicy | None = None, interval: float = 60.0,
                 clock=time.time, hour_fn=lambda: time.localtime().tm_hour):
        super().__init__(daemon=True, name="alya-monitor")
        self.sampler = sampler
        self.notify = notify              # notify(text, speak)
        self.policy = policy or AlertPolicy()
        self.interval = max(15.0, float(interval))
        self.clock = clock
        self.hour_fn = hour_fn
        self.streaks = Streaks()
        self._stop = threading.Event()
        self.last_error = ""

    def stop(self):
        self._stop.set()

    def tick(self) -> list[Observation]:
        sample = self.sampler.sample()
        if (sample.get("ram_percent") or 0) >= HIGH_RAM:
            sample["top_memory_process"] = self.sampler.top_memory_process()
        now, hour = self.clock(), self.hour_fn()
        announced = []
        for obs in evaluate(sample, self.streaks):
            if not self.policy.allow(obs, now, hour):
                continue
            self.notify(f"{obs.text} Why I'm telling you: {obs.reason}", obs.text if obs.urgent else False)
            announced.append(obs)
        return announced

    def run(self):
        while not self._stop.wait(self.interval):
            try:
                self.tick()
                self.last_error = ""
            except Exception as e:
                self.last_error = f"System check failed: {e}"
