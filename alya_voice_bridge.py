"""Python side of the voice-engine bridge (Round 10). NOT wired into playback yet.

Protocol: one JSON object per line. Python writes commands to the engine's stdin; the engine writes events to its
stdout. The engine must send {"ev": "ready", "version": 1} first. If the engine is missing, does not become ready in
time, reports a different protocol version, or exits, the bridge reports itself unavailable and Alya keeps using the
existing Python audio. Nothing here changes Alya's behaviour unless a caller chooses to use the bridge.

Commands Python sends:  {"op": "play", "gen": N, "path": "..."}  {"op": "stop", "gen": N}  {"op": "quit"}
Events the engine sends: {"ev": "ready", "version": 1}  {"ev": "played", "gen": N}  {"ev": "stopped", "gen": N}
                         {"ev": "utterance", "path": "...", "ms": 1234}  {"ev": "level", "rms": 0.12}
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time

PROTOCOL_VERSION = 1
NO_WINDOW = 0x08000000


class VoiceBridge:
    def __init__(self, startup_timeout: float = 5.0) -> None:
        self.startup_timeout = startup_timeout
        self.proc = None
        self.available = False
        self.reason = "not started"
        self.events: queue.Queue = queue.Queue()
        self.gen = 0
        self._send_lock = threading.Lock()

    # ---- lifecycle ---------------------------------------------------------------------------
    def start(self, argv: list[str]) -> bool:
        if not argv or not (os.path.exists(argv[0]) or shutil.which(argv[0])):
            self.reason = "engine not found"
            return False
        kwargs = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL,
                  "text": True, "bufsize": 1}
        if os.name == "nt":
            kwargs["creationflags"] = NO_WINDOW
        try:
            self.proc = subprocess.Popen(argv, **kwargs)
        except OSError as err:
            self.reason = f"could not start the engine ({type(err).__name__})"
            return False
        threading.Thread(target=self._reader, daemon=True, name="alya-voice-bridge").start()
        ready = self._wait_for("ready", self.startup_timeout)
        if ready is None:
            self.close()
            self.reason = "the engine did not report ready in time"
            return False
        if ready.get("version") != PROTOCOL_VERSION:
            self.close()
            self.reason = "the engine speaks a different protocol version"
            return False
        self.available = True
        self.reason = "ready"
        return True

    def close(self) -> None:
        if self.proc is not None:
            try:
                self._write({"op": "quit"})
                self.proc.wait(timeout=1.0)
            except Exception:                                  # noqa: BLE001
                pass
            if self.proc.poll() is None:
                self.proc.kill()
                try:
                    self.proc.wait(timeout=2.0)          # reap it: a killed engine must not linger
                except subprocess.TimeoutExpired:
                    pass
        self.available = False
        self.reason = "closed"

    # ---- commands ----------------------------------------------------------------------------
    def play(self, path: str) -> int | None:
        """Ask the engine to play a file. Returns the generation number, or None when unavailable."""
        if not self._alive():
            return None
        self.gen += 1
        return self.gen if self._write({"op": "play", "gen": self.gen, "path": path}) else None

    def stop(self) -> int:
        """Stop whatever is playing. Anything the engine reports for an older generation is ignored."""
        self.gen += 1
        if self._alive():
            self._write({"op": "stop", "gen": self.gen})
        return self.gen

    def drain(self) -> list[dict]:
        """Engine events for the current generation only. Events from before a stop are dropped here."""
        self._refresh()
        out = []
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                break
            if ev.get("ev") == "exited":
                self.available = False
                self.reason = "the engine stopped unexpectedly"
                continue
            if "gen" not in ev or ev["gen"] == self.gen:
                out.append(ev)
        return out

    # ---- internals ---------------------------------------------------------------------------
    def _alive(self) -> bool:
        self._refresh()
        return self.available

    def _refresh(self) -> None:
        if self.proc is not None and self.available and self.proc.poll() is not None:
            self.available = False
            self.reason = "the engine stopped unexpectedly"

    def _write(self, obj: dict) -> bool:
        try:
            with self._send_lock:
                self.proc.stdin.write(json.dumps(obj) + "\n")
                self.proc.stdin.flush()
            return True
        except (OSError, ValueError, AttributeError):
            self.available = False
            self.reason = "could not reach the engine"
            return False

    def _reader(self) -> None:
        try:
            for line in self.proc.stdout:
                try:
                    self.events.put(json.loads(line))
                except json.JSONDecodeError:
                    continue
        finally:
            self.events.put({"ev": "exited"})

    def _wait_for(self, name: str, timeout: float) -> dict | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                ev = self.events.get(timeout=max(0.01, deadline - time.monotonic()))
            except queue.Empty:
                break
            if ev.get("ev") == name:
                return ev
            if ev.get("ev") == "exited":
                break
        return None


def engine_executable() -> str | None:
    """Where the Rust voice engine sits after installation, or None when it is not there (Python audio is used)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "alya_voice_engine.exe"),
                      os.path.join(here, "engine", "alya_voice_engine.exe")):
        if os.path.isfile(candidate):
            return candidate
    return None
