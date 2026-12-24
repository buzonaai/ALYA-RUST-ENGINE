"""
verify_install.py - proves that every package Alya needs can be imported, before Alya is started.

setup.bat runs this after installing. Each package is imported for real. A failure names the package,
shows the exact error, and says what stops working. Exit code 0 = every CRITICAL check passed.
Exit code 1 = at least one critical check failed. Optional features that are missing are listed
but do not fail the check, because Alya falls back without them.
"""
from __future__ import annotations

import importlib
import importlib.metadata as md
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from alya_env import check_python  # noqa: E402


@dataclass(frozen=True)
class Check:
    label: str     # name shown to the user
    dist: str      # pip distribution name (used for the version and in the reinstall hint)
    module: str    # what Python imports
    why: str       # what stops working without it


CRITICAL = (
    Check("customtkinter", "customtkinter", "customtkinter", "the Alya window and orb"),
    Check("PyAudio", "PyAudio", "pyaudio", "the microphone (voice commands)"),
    Check("pygame-ce", "pygame-ce", "pygame", "neural voice playback"),
    Check("SpeechRecognition", "SpeechRecognition", "speech_recognition", "turning speech into text"),
    Check("pyttsx3", "pyttsx3", "pyttsx3", "the offline voice"),
    Check("psutil", "psutil", "psutil", "battery, memory and processor checks"),
    Check("mss", "mss", "mss", "screen capture for screen questions"),
    Check("Pillow", "pillow", "PIL", "images and the orb"),
    Check("PyAutoGUI", "pyautogui", "pyautogui", "keyboard and mouse control"),
    Check("groq", "groq", "groq", "the Groq AI brain"),
    Check("edge-tts", "edge-tts", "edge_tts", "neural voices"),
    Check("numpy", "numpy", "numpy", "audio processing"),
    Check("faster-whisper", "faster-whisper", "faster_whisper", "local speech recognition"),
    Check("google-auth-oauthlib", "google-auth-oauthlib", "google_auth_oauthlib", "Gmail sign-in"),
    Check("google-api-python-client", "google-api-python-client", "googleapiclient", "Gmail access"),
    Check("google-auth", "google-auth", "google.auth", "Gmail sign-in tokens"),
    Check("send2trash", "send2trash", "send2trash", "moving deleted files to the Recycle Bin"),
    Check("tkinter", "(part of Python)", "tkinter", "the window toolkit (installed with Python)"),
    Check("sqlite3", "(part of Python)", "sqlite3", "Alya's memory database (part of Python)"),
)

OPTIONAL = (
    Check("ollama", "ollama", "ollama", "a local AI model when Groq is unavailable"),
    Check("spotipy", "spotipy", "spotipy", "Spotify playback control"),
    Check("pypdf", "pypdf", "pypdf", "reading PDF documents when you search their contents"),
    Check("python-docx", "python-docx", "docx", "reading Word documents when you search their contents"),
    Check("yt-dlp", "yt-dlp", "yt_dlp", "YouTube playback"),
    Check("pycaw", "pycaw", "pycaw", "precise Windows volume control"),
    Check("screen-brightness-control", "screen-brightness-control", "screen_brightness_control",
          "brightness control"),
    Check("winrt (WhatsApp alerts)", "winrt-runtime", "winrt.windows.foundation",
          "WhatsApp alerts from Windows notifications"),
)


def _version(dist: str, version_fn) -> str:
    if dist.startswith("("):                         # part of Python itself, not a pip package
        return "part of Python 3.12"
    try:
        return version_fn(dist)
    except md.PackageNotFoundError:
        return "version unknown"


def run_checks(import_fn=importlib.import_module, version_fn=md.version,
               version_info=None, pointer_bits: int | None = None):
    """Run every check. Returns (rows, critical_failures, optional_missing). Pure except for the imports."""
    rows: list[tuple[str, str, str]] = []
    critical_failures: list[str] = []
    optional_missing: list[str] = []

    ok, message = check_python(version_info, pointer_bits)
    rows.append(("OK" if ok else "FAIL", "Python", message))
    if not ok:
        critical_failures.append("Python")

    for check in CRITICAL:
        try:
            import_fn(check.module)
        except Exception as e:  # reported below with the exact error; never swallowed
            critical_failures.append(check.label)
            if check.dist.startswith("("):
                fix = "Fix: reinstall Python 3.12 (64-bit) from python.org and keep 'tcl/tk and IDLE' ticked."
            else:
                fix = f"Fix: run setup.bat again (package: {check.dist})."
            rows.append(("FAIL", check.label, f"{type(e).__name__}: {e}. Needed for {check.why}. {fix}"))
        else:
            rows.append(("OK", check.label, _version(check.dist, version_fn)))

    for check in OPTIONAL:
        try:
            import_fn(check.module)
        except Exception as e:
            optional_missing.append(check.label)
            rows.append(("MISSING", check.label,
                         f"{type(e).__name__}: {e}. Feature off: {check.why}. Alya still runs."))
        else:
            rows.append(("OK", check.label, _version(check.dist, version_fn)))

    return rows, critical_failures, optional_missing


def microphone_note(import_fn=importlib.import_module) -> str:
    """Reported as a warning only: Alya still runs in text mode without a microphone."""
    try:
        pyaudio = import_fn("pyaudio")
    except Exception as e:
        return f"skipped ({type(e).__name__}: {e})"
    try:
        audio = pyaudio.PyAudio()
        try:
            inputs = sum(1 for i in range(audio.get_device_count())
                         if audio.get_device_info_by_index(i).get("maxInputChannels", 0) > 0)
        finally:
            audio.terminate()
    except Exception as e:
        return f"could not open the audio system: {type(e).__name__}: {e}"
    return f"{inputs} input device(s) found" if inputs else "no input device found - connect a microphone"


def main() -> int:
    rows, critical_failures, optional_missing = run_checks(
        version_info=sys.version_info, pointer_bits=struct.calcsize("P") * 8)
    print()
    print("Alya package check")
    print("-" * 78)
    for status, label, detail in rows:
        print(f"  [{status:<7}] {label:<30} {detail}")
    print("-" * 78)
    print(f"  Microphone: {microphone_note()}")
    print()
    if critical_failures:
        print("CHECK FAILED. These are required and did not load:")
        for name in critical_failures:
            print(f"   - {name}")
        print("Setup must not continue. Read the lines marked FAIL above.")
        return 1
    print("All required packages load.")
    if optional_missing:
        print("Optional features that are not available yet: " + ", ".join(optional_missing) + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
