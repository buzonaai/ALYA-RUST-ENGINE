#!/usr/bin/env python3
"""
alya.py
==========
Alya — an always-listening, hands-free desktop assistant.

Window
------
  She lives as a tiny floating orb.  Drag = move | DOUBLE-CLICK = open the full chat window
  | right-click = menu.  In the chat window: press Esc or "–" to shrink back, "□" to enlarge, "＋" for a new chat.
  Alya is a little face that changes mood: calm, listening, talking, thinking, asleep (muted) or worried (error).
  The chat window is resizable (drag its edges / bottom-right corner); Enter sends, Shift+Enter = new line.

Threads
-------
  main thread      CustomTkinter HUD (the only thread that touches widgets)
  alya-mic         speech_recognition background listener (voice activity loop)
  alya-stt         transcribes captured phrases
  alya-brain       routes commands -> desktop actions / Ollama (text + vision)
  alya-tts         pyttsx3 speech output

Install
-------
  Install with setup.bat (Python 3.12, 64-bit). It installs the packages listed in requirements*.txt.
  .venv\\Scripts\\python.exe -m pip install -U edge-tts   # keep this fresh: old versions get blocked and she falls back to a robot voice
  # optional local backup brain:  .venv\\Scripts\\python.exe -m pip install ollama
  # optional, for fully offline speech-to-text:
  .venv\\Scripts\\python.exe -m pip install faster-whisper numpy
  # optional PC-control extras:
  .venv\\Scripts\\python.exe -m pip install yt-dlp pycaw spotipy screen-brightness-control
  # pygetwindow is no longer needed on Windows (window control uses the Win32 API directly); only Linux fallbacks use it

  ollama pull llama3.2-vision
  ollama serve            # if it isn't already running

Run
---
  python alya.py
  python alya.py --apptest chrome notepad     # no GUI/voice: opens, focuses, minimises and closes each app and
                                                 # prints what she sees (full details in ~/.alya_open_log.txt)
  Say:  "Alya, what's on my screen?"   /   "Alya, how's my RAM?"
"""
from __future__ import annotations

import alya_env                                   # Python version check: Alya needs Python 3.12, 64-bit
alya_env.enforce_python()

import collections
import datetime as dt
import difflib
import io
import os
import platform
import queue
import random
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont
import array
import inspect
import math
import json
import webbrowser
from pathlib import Path
from urllib.parse import quote

import customtkinter as ctk
import mss
try:
    import ollama          # optional: only used as an offline backup
except ImportError:
    ollama = None
import psutil
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
try:
    import pygame
    import pygame.mixer
except Exception:
    pygame = None
import pyautogui
import pyttsx3
import speech_recognition as sr
from PIL import Image, ImageDraw
# Alya's own modules, kept in the same folder as this file.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from alya_memory import MemoryStore, SensitiveDataError, data_dir   # noqa: E402,F401
from alya_resilience import call_with_backoff, is_retryable, is_model_gone                        # noqa: E402
import alya_gmail                                                      # noqa: E402
import alya_notifications                                              # noqa: E402
from alya_log import setup_logging, log_line as _log                 # noqa: E402
import alya_security                                                  # noqa: E402
import alya_modes                                                     # noqa: E402
import alya_assist                                                    # noqa: E402
from alya_memory import SimilarMemoryError                            # noqa: E402,F401
import alya_intents                                                    # noqa: E402
import alya_files                                                      # noqa: E402
import alya_monitor                                                    # noqa: E402
try:
    from alya_timeline import mark as _tl_mark, mark_once as _tl_mark_once
except Exception:  # timing is optional; Alya must start without it
    def _tl_mark(*_a, **_k):
        pass

    def _tl_mark_once(*_a, **_k):
        pass

import alya_guard  # keyboard, window and launch safety (Phase 1 security fixes)
import alya_transcript  # transcript cleanup and merge decision (Phase 1)
import alya_windows  # window focus, restore and file checks
import alya_voice_settings  # user voice settings: pause, speed, cleanup
import alya_plan  # decisions: strict yes, interruption, system-status and current-app requests
import alya_screenshot  # screenshots: known Pictures folder, file verified
import alya_gpu  # GPU information from nvidia-smi (no values invented)
import alya_pc_info  # real PC specifications for memory
import alya_index  # persistent file index (metadata only)
import alya_fsquery  # 'find my file' requests -> search filters
import alya_flow  # conversation commands and persistent conversation history
import alya_routes  # route helpers: window actions, switching, extra routes
import alya_verify  # action verification: an action is done only when its effect is confirmed
import alya_winprobe  # reads the text of a window's edit control (Windows)
import alya_speech_guard  # speech protection: failure cool-down, fallback chain, long-sentence cut
import alya_interpret  # what a message is for: question, action, hypothetical, quoted, cancel...
import alya_tasks  # tasks with IDs and cancellation
import alya_tools  # tool registry: permissions and argument checks
import alya_executor  # runs task steps, checking cancellation before each one
import alya_docs  # reads documents (never runs them)
import alya_research  # web research with sources
VOICE = alya_voice_settings.load()


def _keyboard_refusal_for_text():
    return alya_guard.typing_refusal(alya_guard.foreground_window_info())


def _keyboard_refusal_for_keys(keys):
    return alya_guard.keys_refusal(keys, alya_guard.foreground_window_info())


ALYA_VERSION = "1.0.1"

# ═════════════════════════════════════════════════════════════════════════════
#  CONFIG
# ═════════════════════════════════════════════════════════════════════════════
NAME = "Alya"

# Ollama. Lighter alternatives if the 11B model is slow: "qwen2.5vl:3b", "moondream".
MODEL_VISION = "moondream"          # LOCAL backup models (only used if the cloud is unreachable)
MODEL_TEXT = "qwen2.5:1.5b"
KEEP_ALIVE = "30m"                  # keep the model loaded in memory
NUM_CTX = 4096
MAX_HISTORY_TURNS = 5

# PC control
AGENT_MODE = True                   # cloud LLM understands any phrasing and picks the right PC action
CONFIRM_RISKY = True                # ask "yes/no" before shell commands, deleting/moving files, restart/shutdown
ALLOW_SHELL = False                 # V9: arbitrary shell commands are retired; only the fixed checks in alya_security run
SHELL_TIMEOUT = 20
WORKDIR = Path.home() / "Desktop"   # where new files/folders go when you don't say where
PLAY_DEFAULT = "spotify"            # "spotify" or "youtube" when you just say "play <song>"
# Spotify one-step playback (needs Premium). Make a free app at developer.spotify.com/dashboard,
# add redirect URI http://127.0.0.1:8888/callback, then set these as environment variables.
SPOTIFY_CLIENT_ID = os.environ.get("SPOTIFY_CLIENT_ID", "")
SPOTIFY_CLIENT_SECRET = os.environ.get("SPOTIFY_CLIENT_SECRET", "")
SPOTIFY_REDIRECT = os.environ.get("SPOTIFY_REDIRECT", "http://127.0.0.1:8888/callback")

# Cloud brain (free). Get a key at console.groq.com -> API Keys. setup_alya.bat stores it for you.
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_CHAT_MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]   # tried in order; Alya also checks they still exist
GROQ_VISION_MODEL = "qwen/qwen3.8-27b"                                   # reads your screen (auto-checked)
GROQ_STT_MODEL = "whisper-large-v3"                                      # hears you (most accurate)
STT_PROMPT = "Alya, RAM, CPU, GPU, Task Manager, Notepad, screenshot, minimize, restore, Windows, Spotify, Chrome, YouTube, WhatsApp, File Explorer, volume."   # helps her spell your words
WHISPER_LANG = "en"                 # English only
# Voice. The "robotic" sound is the basic Windows voice; these settings give her a natural neural voice.
TTS_ENGINE = "edge"                 # "edge" = free Microsoft neural voices (best default) | "groq" = Groq Orpheus (see GROQ_TTS_*)
TTS_VOICE = "en-US-AvaMultilingualNeural"   # also lovely: en-US-JennyNeural, en-US-AriaNeural, en-GB-SoniaNeural, en-IN-NeerjaNeural
TTS_VOICE_UR = "ur-PK-UzmaNeural"   # used automatically for sentences written in Urdu script
TTS_RATE_EDGE = f"{VOICE['speech_rate_percent']:+d}%"
GROQ_TTS_MODEL = "canopylabs/orpheus-v1-english"   # accept its terms once at console.groq.com/playground?model=canopylabs/orpheus-v1-english
GROQ_TTS_VOICE = "autumn"          # autumn, diana, hannah (female) | austin, daniel, troy (male)
try:
    from groq import Groq
    groq_client = Groq(api_key=GROQ_API_KEY, timeout=25, max_retries=1) if GROQ_API_KEY else None
except ImportError:
    groq_client = None


def groq_extra(model: str) -> dict:
    """gpt-oss models 'think' first; keep it short so replies stay fast and cheap."""
    return {"extra_body": {"reasoning_effort": "low"}} if "gpt-oss" in model else {}


def discover_groq_models() -> str:
    """Ask Groq which models are live today, so a retired model can never break Alya again."""
    global GROQ_VISION_MODEL, GROQ_STT_MODEL
    try:
        ids = [m.id for m in groq_client.models.list().data]
    except Exception as e:
        return f"(could not list models: {e})"
    skip = re.compile(r"whisper|guard|orpheus|tts|compound|safeguard|embed|playai", re.I)
    chat = [m for m in GROQ_CHAT_MODELS if m in ids]
    if not chat:
        chat = sorted((m for m in ids if not skip.search(m)),
                      key=lambda m: ("gpt-oss-20b" not in m, "gpt-oss" not in m, m))[:3]
    GROQ_CHAT_MODELS[:] = chat
    if GROQ_VISION_MODEL not in ids:
        cands = [m for m in ids if re.search(r"scout|maverick|vision|-vl|qwen", m, re.I) and not skip.search(m)]
        GROQ_VISION_MODEL = cands[0] if cands else ""
    if GROQ_STT_MODEL not in ids:
        whisp = [m for m in ids if "whisper" in m]
        GROQ_STT_MODEL = whisp[0] if whisp else GROQ_STT_MODEL
    return f"chat={chat} vision={GROQ_VISION_MODEL or 'none'} stt={GROQ_STT_MODEL}"

# Listening
WAKE_WORD_REQUIRED = True           # False = react to every phrase you speak
WAKE_WORDS = ("alya", "aliya", "alia", "aaliyah", "allia", "aleah", "elia", "aliyah", "alaya", "aaliya", "alea", "ayla")
SESSION_SECONDS = 180.0             # say her name ONCE, then just talk for this long (no name needed)
SLEEP_PHRASES = {"stop listening", "sleep mode", "that's all", "that is all", "thats all", "i'm done", "im done"}
BARGE_IN = True                     # she stops talking the moment you start talking
BARGE_HOLD = 0.25                   # seconds of your voice needed to interrupt her
BARGE_RATIO = 2.2                   # raise (e.g. 3.0) if she cuts herself off; lower if she won't stop. Headphones are best.
STT_BACKEND = "groq"                # "groq" (best, free) | "google" | "whisper" (offline)
WHISPER_MODEL = "base.en"           # offline model (English only, fast)
LANGUAGE = "en-US"
CALIBRATION_SECONDS = 1.5
INITIAL_ENERGY_FLOOR = 300          # raise if she triggers on background noise
PAUSE_THRESHOLD = VOICE["pause_seconds"]   # silence that ends a phrase; configurable in voice_settings.json
MERGE_WAIT = 0.8                    # extra wait so a sentence split by a long pause is joined back together
PHRASE_TIME_LIMIT = 15
# ---- Phase 1 switches: all False means Alya 1.0 behaviour ----
PROVIDER_LAYER = False           # chat through the alya_providers manager; False = the Groq path of Alya 1.0
CONDITIONAL_MERGE = False         # use the merge window only when the phrase looks unfinished
TRANSCRIPT_CLEANUP = VOICE["transcript_cleanup"]   # remove noise tags and fix RAM/CPU/GPU mishearing
EARLY_FEEDBACK = False            # show 'Working on it.' as soon as an action starts
MIN_PHRASE_SECONDS = 0.45           # ignore clicks/coughs shorter than this

# Speech
TTS_RATE = VOICE["pyttsx3_rate"]
TTS_EDGE_TIMEOUT = float(VOICE["tts_edge_timeout"])
TTS_GROQ_TIMEOUT = float(VOICE["tts_groq_timeout"])
TTS_COOLDOWN = float(VOICE["tts_cooldown_seconds"])
TTS_VOLUME = 1.0

# Screen / files
SCREENSHOT_MAX_WIDTH = 1024
AUTO_SCREEN = "off"                 # privacy default: screen is sent only when you ask about it. "smart" also sends it for screen-like questions; "always" sends it for every chat question
                                    # "smart" = only when you say this/that/here/error...   "off" = never
SCREENSHOT_DIR = Path.home() / "Pictures" / "Alya"

# HUD
HUD_ALPHA = 0.95
HUD_W, HUD_H = 440, 680             # default chat window size (drag the edges / corner to resize, □ to enlarge)
MINI_SIZE = 136                     # size of the see-through box around the small orb (the orb itself is ~45% of it)

IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
FONT = "Segoe UI" if IS_WIN else ("Helvetica Neue" if IS_MAC else "DejaVu Sans")

C = dict(
    bg="#0b0f14", panel="#121821", hover="#1c2633", text="#e6edf3", dim="#7d8a99",
    accent="#4cc9f0", listening="#2ee59d", thinking="#ffb703", speaking="#b388ff",
    muted="#5b6573", error="#ff5d73",
)
STATUS_COLORS = dict(listening=C["listening"], thinking=C["thinking"], speaking=C["speaking"],
                     muted=C["muted"], busy=C["accent"], error=C["error"])

pyautogui.FAILSAFE = True           # slam the mouse into a corner to abort automation
pyautogui.PAUSE = 0.05

SYSTEM_PROMPT = (
    f"You are {NAME}, a warm, sharp, hands-free voice assistant running locally on the user's "
    "computer. Your replies are spoken aloud, so keep them short and conversational: usually one "
    "to three sentences, no markdown, no bullet lists, no emojis. When a screenshot of the user's "
    "screen is attached, use it to answer; say plainly if you can't read something. When asked to "
    "fix or write code, explain the fix in one or two spoken sentences, then give the corrected code "
    "in a fenced code block (the code is shown on screen, not read aloud). Never invent what is on "
    "the screen. A screenshot may be attached automatically; a black rectangle on it is your own window, ignore it, and only mention the screen when it is relevant. You can also control the computer through tools (open apps, play music, manage files); "
    "when asked to do something on the PC, do it instead of explaining how."
)

VISION_RE = re.compile(
    r"\b(?:"
    r"(?:on|at|in|from)\s+(?:my|the|this)\s+screen|my screen|the screen|this screen|on screen"
    r"|(?:look|see|check)\s+(?:at\s+)?(?:this|that|my screen|the screen)"
    r"|what am i (?:looking at|seeing|viewing)|what(?:'s| is) (?:this|that|here)"
    r"|(?:fix|debug|review|explain|summari[sz]e|translate|read|describe|proofread|rewrite|improve)"
    r"\s+(?:this|that|these|those)"
    r"|(?:this|that|the current|the open)\s+(?:code|error|bug|page|article|text|email|document|"
    r"website|image|picture|message|chart|table|function|file|tab|window|post|listing|product|design)"
    r"|why (?:is|does) (?:this|that|it) (?:fail|failing|crash|crashing|broken|not working)"
    r"|any (?:errors|bugs|issues)"
    r")\b",
    re.I,
)
WAKE_RE = re.compile(
    r"\b(?:(?:hey|hi|ok|okay)\s+)?(?:" + "|".join(WAKE_WORDS) + r")\b[,.!?]?", re.I
)
STOP_RE = re.compile(r"^(?:stop|stop talking|be quiet|quiet|shut up|cancel|never mind|enough)$")
SCREEN_HINT_RE = re.compile(
    r"\b(this|that|these|those|here|it says|error|screen|window|page|tab|code|line|button|menu|"
    r"what am i|where am i|what(?:'s| is) wrong)\b", re.I)
SMALLTALK_RE = re.compile(
    r"^(?:hi|hello|hey|hola|how are you|how's it going|thanks|thank you|good (?:morning|night|evening|afternoon)|"
    r"what's up|who are you|what is your name|tell me a joke|tell me a story)\b", re.I)
NOISE = {"uh", "um", "hmm", "mm", "huh", "ah", "oh", "thank you", "thanks for watching", "you", "bye"}

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "github": "https://github.com",
    "reddit": "https://www.reddit.com", "instagram": "https://www.instagram.com",
    "maps": "https://maps.google.com", "shopify": "https://admin.shopify.com",
}
FOLDERS = {
    "home": Path.home(), "downloads": Path.home() / "Downloads", "download": Path.home() / "Downloads",
    "documents": Path.home() / "Documents", "desktop": Path.home() / "Desktop",
    "pictures": Path.home() / "Pictures", "music": Path.home() / "Music",
    "videos": Path.home() / "Videos", "screenshots": SCREENSHOT_DIR,
}
if IS_WIN:
    APPS = {"notepad": "notepad", "calculator": "calc", "paint": "mspaint", "file explorer": "explorer",
            "explorer": "explorer", "task manager": "taskmgr", "command prompt": "cmd",
            "terminal": "wt", "settings": "ms-settings:", "vs code": "code", "word": "winword",
            "excel": "excel", "chrome": "chrome", "edge": "msedge"}
elif IS_MAC:
    APPS = {"calculator": "Calculator", "notes": "Notes", "terminal": "Terminal", "finder": "Finder",
            "safari": "Safari", "chrome": "Google Chrome", "vs code": "Visual Studio Code",
            "settings": "System Settings"}
else:
    APPS = {"calculator": "gnome-calculator", "terminal": "gnome-terminal", "files": "nautilus",
            "settings": "gnome-control-center", "vs code": "code", "chrome": "google-chrome"}
KEYS = {"enter": "enter", "escape": "esc", "tab": "tab", "space": "space", "backspace": "backspace",
        "delete": "delete", "page down": "pagedown", "page up": "pageup", "home": "home", "end": "end",
        "up": "up", "down": "down", "left": "left", "right": "right"}
MOD = "command" if IS_MAC else "ctrl"
HOTKEYS = {"copy": (MOD, "c"), "paste": (MOD, "v"), "select all": (MOD, "a"), "undo": (MOD, "z"),
           "save": (MOD, "s")}


# ═════════════════════════════════════════════════════════════════════════════
#  SHARED STATE + UI BRIDGE
# ═════════════════════════════════════════════════════════════════════════════
class State:
    def __init__(self):
        self.shutdown = threading.Event()
        self.ready = threading.Event()          # mic calibrated and listening
        self.mic_enabled = threading.Event()
        self.mic_enabled.set()
        self.speaking = threading.Event()
        self.thinking = threading.Event()
        self.transcribing = threading.Event()
        self.cancel = threading.Event()         # abort current generation
        self.last_spoke_end = 0.0


class UIBridge:
    """Thread-safe way for worker threads to run a function on the Tk main thread."""
    def __init__(self):
        self.q: queue.Queue = queue.Queue()

    def post(self, fn, *args, **kwargs):
        self.q.put((fn, args, kwargs))


# ═════════════════════════════════════════════════════════════════════════════
#  SPEECH TEXT HELPERS
# ═════════════════════════════════════════════════════════════════════════════
def clean_for_speech(s: str) -> str:
    s = re.sub(r"https?://\S+", "link", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"[*_#>~]+", "", s)
    s = re.sub(r"^\s*[-•]\s+", "", s, flags=re.M)
    s = re.sub(r"\s+", " ", s).strip()
    return s if re.search(r"\w", s) else ""


class SpeechChunker:
    """Turns a token stream into speakable sentences; skips code blocks."""
    FENCE = "```"

    def __init__(self):
        self.buf = ""
        self.in_code = False
        self.announced = False

    def _pull(self) -> list[str]:
        out = []
        while True:
            m = re.search(r"([.!?]+[\"')\]]*)(\s+)|\n", self.buf)
            if not m:
                break
            out.append(self.buf[:m.end()])
            self.buf = self.buf[m.end():]
        piece = alya_speech_guard.cut_long(self.buf)
        while piece is not None:
            out.append(piece[0])
            self.buf = piece[1]
            piece = alya_speech_guard.cut_long(self.buf)
        return out

    def feed(self, chunk: str) -> list[str]:
        self.buf += chunk
        out: list[str] = []
        while True:
            if self.in_code:
                i = self.buf.find(self.FENCE)
                if i == -1:
                    trail = len(self.buf) - len(self.buf.rstrip("`"))
                    self.buf = "`" * min(trail, 2)
                    break
                self.buf = self.buf[i + 3:]
                self.in_code = False
                continue
            i = self.buf.find(self.FENCE)
            if i == -1:
                out += self._pull()
                break
            before, after = self.buf[:i], self.buf[i + 3:]
            self.buf = before
            out += self._pull()
            if self.buf.strip():
                out.append(self.buf)
            if not self.announced:
                out.append("The code is in the chat.")
                self.announced = True
            self.buf, self.in_code = after, True
        return out

    def flush(self) -> list[str]:
        rest = [] if self.in_code or not self.buf.strip() else [self.buf]
        self.buf = ""
        return rest


# ═════════════════════════════════════════════════════════════════════════════
#  TEXT-TO-SPEECH THREAD
# ═════════════════════════════════════════════════════════════════════════════
# ---- typing text into the focused window (special characters go in through the clipboard) -------------------
def type_text(text: str):
    """Type text into the focused window - any language (non-English text goes in through the clipboard)."""
    if text.isascii():
        pyautogui.write(text, interval=0.015)
        return
    try:
        if IS_WIN:
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                           input=text.encode("utf-8"), timeout=10, creationflags=NO_WINDOW)
            pyautogui.hotkey("ctrl", "v")
        elif IS_MAC:
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), timeout=5)
            pyautogui.hotkey("command", "v")
        else:
            tool = (["wl-copy"] if shutil.which("wl-copy") else ["xclip", "-selection", "clipboard"])
            subprocess.run(tool, input=text.encode("utf-8"), timeout=5)
            pyautogui.hotkey("ctrl", "v")
    except Exception as e:
        _log(f"[type] clipboard typing failed: {e}")
        pyautogui.write(text.encode("ascii", "ignore").decode(), interval=0.015)


class Speaker(threading.Thread):
    """Natural neural voice. While one sentence is playing the next one is already being generated, so
    there are no gaps between sentences. The basic offline voice is only a last-resort backup."""
    def __init__(self, state: State, on_change, notify=None):
        super().__init__(daemon=True, name="alya-tts")
        self.state, self.on_change, self.notify = state, on_change, notify
        self.q: queue.Queue = queue.Queue()         # text waiting to be turned into audio
        self.play_q: queue.Queue = queue.Queue()    # audio waiting to be played
        self.gen = 0
        self.pending = 0                            # sentences queued, generating or playing
        self.lock = threading.Lock()
        self.engine = None
        self.mixer = None
        self.loop = None
        self.dead: set = set()                      # engines whose library is missing
        self.breaker = alya_speech_guard.EngineBreaker(cooldown_s=TTS_COOLDOWN)
        self.last_err = ""
        self.warned = False

    def say(self, text: str):
        text = clean_for_speech(text)
        if text:
            with self.lock:
                self.pending += 1
            self.q.put((self.gen, text))
            self.on_change()

    def busy(self) -> bool:
        return self.pending > 0 or self.state.speaking.is_set()

    def _done(self, n: int = 1):
        with self.lock:
            self.pending = max(0, self.pending - n)

    def stop(self):
        self.gen += 1
        dropped = 0
        for q in (self.q, self.play_q):
            try:
                while True:
                    q.get_nowait()
                    dropped += 1
            except queue.Empty:
                pass
        self._done(dropped)
        for stopper in (lambda: self.mixer.music.stop(), lambda: self.engine.stop()):
            try:
                stopper()
            except Exception:
                pass

    # ---- engines ------------------------------------------------------------------
    def _tts_edge(self, text: str):
        import asyncio
        import edge_tts
        async def go():
            buf = bytearray()
            async for ch in edge_tts.Communicate(text, TTS_VOICE, rate=TTS_RATE_EDGE).stream():
                if ch.get("type") == "audio":
                    buf.extend(ch["data"])
            return bytes(buf)
        data = self.loop.run_until_complete(asyncio.wait_for(go(), TTS_EDGE_TIMEOUT))
        if not data:
            raise RuntimeError("no audio returned")
        return data, "mp3"

    def _tts_groq(self, text: str):
        if not groq_client:
            raise ImportError("no Groq key")
        if len(text) > 190:                                  # Orpheus accepts ~200 characters per request
            raise ValueError("sentence too long for Orpheus")
        r = groq_client.with_options(timeout=TTS_GROQ_TIMEOUT, max_retries=0).audio.speech.create(
            model=GROQ_TTS_MODEL, voice=GROQ_TTS_VOICE, input=text,
                                            response_format="wav")
        data = r.read() if hasattr(r, "read") else r.content
        if not data:
            raise RuntimeError("no audio returned")
        return data, "wav"

    def _synthesize(self, text: str):
        _tl_mark("tts_request", chars=len(text))
        engines = [(e, (lambda e=e: self._tts_groq(text) if e == "groq" else self._tts_edge(text)))
                   for e in dict.fromkeys([TTS_ENGINE, "edge"])]         # preferred engine, edge as backup
        audio, self.last_err = alya_speech_guard.run_chain(engines, self.breaker, self.dead, _tl_mark, _log)
        return audio

    def _synth_loop(self):
        import asyncio
        self.loop = asyncio.new_event_loop()
        while not self.state.shutdown.is_set():
            try:
                gen, text = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            if gen != self.gen:
                self._done()
                continue
            self.play_q.put((gen, text, self._synthesize(text)))

    def _play(self, gen: int, data: bytes, fmt: str) -> bool:
        try:
            self.mixer.music.load(io.BytesIO(data), fmt)
            self.mixer.music.play()
            _tl_mark("playback_start")
            while self.mixer.music.get_busy() and gen == self.gen and not self.state.shutdown.is_set():
                time.sleep(0.03)
            self.mixer.music.stop()
            try:
                self.mixer.music.unload()
            except Exception:
                pass
            return True
        except Exception as e:
            self.last_err = f"playback: {e}"
            _log(f"[tts] {self.last_err}")
            return False

    def _speak_offline(self, text: str):
        if self.notify and not self.warned:
            self.warned = True
            self.notify("My natural voice isn't working"
                        + (f" ({self.last_err[:120]})" if self.last_err else "")
                        + ". Run setup.bat again to add the neural voice. Using the basic voice for now.")
        try:
            if self.engine is None:
                self.engine = pyttsx3.init()
                voices = self.engine.getProperty("voices") or []
                pick = next((v for v in voices if any(k in v.name.lower() for k in
                                                      ("zira", "aria", "jenny", "hazel", "susan", "female"))), None)
                if pick is None and voices:
                    pick = voices[1] if len(voices) > 1 else voices[0]
                if pick is not None:
                    self.engine.setProperty("voice", pick.id)
                self.engine.setProperty("rate", TTS_RATE)
                self.engine.setProperty("volume", TTS_VOLUME)
            self.engine.say(text)
            self.engine.runAndWait()
        except Exception as e:
            _log(f"[tts] offline voice error: {e}")

    def run(self):
        try:
            if pygame is None:
                raise ImportError("pygame is not installed")
            pygame.mixer.init()
            self.mixer = pygame.mixer
        except Exception as e:
            self.last_err = f"pygame: {e}"
            _log(f"[tts] pygame unavailable ({e}); using offline voice only")
        threading.Thread(target=self._synth_loop, daemon=True, name="alya-tts-synth").start()
        while not self.state.shutdown.is_set():
            try:
                gen, text, audio = self.play_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if gen != self.gen:
                self._done()
                continue
            self.state.speaking.set()
            self.on_change()
            played = bool(audio) and self.mixer is not None and self._play(gen, *audio)
            _tl_mark("playback_end", ok=bool(played))
            if not played and gen == self.gen:
                self._speak_offline(text)
            self._done()
            if self.pending == 0:
                self.state.speaking.clear()
                self.state.last_spoke_end = time.monotonic()
                self.on_change()


# ═════════════════════════════════════════════════════════════════════════════
#  SPEECH-TO-TEXT THREAD
# ═════════════════════════════════════════════════════════════════════════════
def chunk_rms(buf: bytes) -> float:
    a = array.array("h")
    a.frombytes(buf[: len(buf) // 2 * 2])
    return math.sqrt(sum(x * x for x in a) / len(a)) if a else 0.0


def boost_audio(audio: "sr.AudioData") -> "sr.AudioData":
    """Quiet microphones are the #1 reason Whisper mishears. Raise the phrase to a healthy level."""
    try:
        a = array.array("h")
        a.frombytes(audio.get_raw_data(convert_rate=16000, convert_width=2))
        peak = max((abs(x) for x in a), default=0)
        if peak < 150:
            return audio
        gain = min(10.0, 26000 / peak)
        if gain > 1.25:
            a = array.array("h", (max(-32768, min(32767, int(x * gain))) for x in a))
        return sr.AudioData(a.tobytes(), 16000, 2)
    except Exception:
        return audio


FIX_WORDS = {r"\b(?:crown|chroma|krome|crome|chromes)\b": "chrome", r"\b(?:spotifi|spot if i|spotty fy)\b": "spotify",
             r"\b(?:you tube|u tube)\b": "youtube", r"\bwhats app\b": "whatsapp",
             r"\b(?:chat g p t|chat gbt|chatgbt|chat gpt)\b": "chatgpt", r"\b(?:jiminy|gemany|gemni|jemini|gem and i)\b": "gemini",
             r"\b(?:cloud ai|clawed|claud|clawd)\b": "claude", r"\b(?:in|on) (?:the )?b\.? ?g\.?\b": "in the background"}


class BargeMic(sr.Microphone):
    """Normal microphone that also reports the loudness of every chunk (used to detect you interrupting)."""
    def __init__(self, on_level, **kw):
        super().__init__(**kw)
        self._on_level = on_level

    def __enter__(self):
        super().__enter__()
        inner, cb, rate = self.stream, self._on_level, self.SAMPLE_RATE

        class Tap:
            def read(self, n):
                buf = inner.read(n)
                cb(buf, rate)
                return buf

            def close(self):
                return inner.close()

            def __getattr__(self, k):
                return getattr(inner, k)
        self.stream = Tap()
        return self


class Transcriber(threading.Thread):
    def __init__(self, app: "AlyaApp"):
        super().__init__(daemon=True, name="alya-stt")
        self.app = app
        self.audio_q: queue.Queue = queue.Queue()
        self.recognizer = sr.Recognizer()
        self.whisper = None

    def _load_whisper(self):
        if STT_BACKEND != "whisper":
            return
        try:
            from faster_whisper import WhisperModel
            self.whisper = WhisperModel(WHISPER_MODEL, device="auto", compute_type="int8")
            self.app.notify("Offline speech recognition (Whisper) loaded.")
        except Exception as e:
            self.app.notify(f"Whisper unavailable ({e}). Falling back to Google speech.")

    def _transcribe(self, audio: sr.AudioData) -> str:
        if self.whisper is not None:
            import numpy as np
            raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
            data = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
            segs, _ = self.whisper.transcribe(data, language=WHISPER_LANG, vad_filter=True, beam_size=1)
            return " ".join(s.text for s in segs).strip()
        if STT_BACKEND == "groq" and groq_client:
            try:
                kw = {"language": WHISPER_LANG} if WHISPER_LANG else {}
                audio = boost_audio(audio)
                r = groq_client.audio.transcriptions.create(
                    file=("speech.wav", audio.get_wav_data(convert_rate=16000, convert_width=2)),
                    model=GROQ_STT_MODEL, response_format="verbose_json", temperature=0.0,
                    prompt=STT_PROMPT, **kw)
                segs = getattr(r, "segments", None) or []
                nsp = [(s.get("no_speech_prob") if isinstance(s, dict) else getattr(s, "no_speech_prob", 0)) or 0
                       for s in segs]
                if nsp and min(nsp) > 0.6:                    # it was just noise
                    return ""
                text = (r.text or "").strip()
                if len(text) > 12 and text.lower().strip(" .!?,") in STT_PROMPT.lower():
                    return ""                                 # Whisper repeating my hint on silence
                return text
            except Exception as e:
                _log(f"[stt] Groq failed, using Google: {e}")
        return self.recognizer.recognize_google(audio, language=LANGUAGE)

    def run(self):
        self._load_whisper()
        while not self.app.state.shutdown.is_set():
            try:
                audio = self.audio_q.get(timeout=0.2)
            except queue.Empty:
                continue
            st = self.app.state
            st.transcribing.set()
            self.app.refresh_status()
            try:
                _tl_mark("stt_request")
                text = self._transcribe(audio)
                _tl_mark("stt_response", chars=len(text or ""))
                if TRANSCRIPT_CLEANUP:
                    text = alya_transcript.clean(text or "")
                if text:
                    self.app.on_heard(text)
            except sr.UnknownValueError:
                pass
            except sr.RequestError as e:
                self.app.notify(f"Speech service unreachable ({e}). "
                                "Set STT_BACKEND = 'whisper' for offline recognition.")
            except Exception as e:
                self.app.notify(f"Transcription error: {e}")
            finally:
                st.transcribing.clear()
                self.app.refresh_status()


# ═════════════════════════════════════════════════════════════════════════════
#  DESKTOP ACTIONS / SYSTEM DOCTOR
# ═════════════════════════════════════════════════════════════════════════════
def open_path(path: Path):
    if IS_WIN:
        os.startfile(str(path))                      # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def launch_app(cmd: str) -> bool:
    try:
        if IS_WIN:
            method, target = alya_guard.plan_windows_launch(cmd, os.path.isfile(cmd))
            if method == "refuse":
                return False
            if method == "startfile":
                os.startfile(target)                     # type: ignore[attr-defined]
            else:
                subprocess.Popen(["cmd", "/c", "start", "", target], shell=False, creationflags=NO_WINDOW)
        elif IS_MAC:
            subprocess.Popen(["open", "-a", cmd])
        else:
            if not shutil.which(cmd):
                return False
            subprocess.Popen([cmd])
        return True
    except Exception as e:
        _log_open(f"launch_app('{cmd}') failed: {e!r}", "ERROR")
        return False


# ═════════════════════════════════════════════════════════════════════════════
#  APP INDEX  -  she can see everything installed on the PC and open it (even hidden, in the background)
# ═════════════════════════════════════════════════════════════════════════════
APP_CACHE = Path.home() / ".alya_apps.json"
APP_LOG = Path.home() / ".alya_open_log.txt"      # every open attempt is written here (handy if something misbehaves)
APPS_SCAN_ERRORS: list = []
NO_WINDOW = 0x08000000 if IS_WIN else 0
APP_SKIP_RE = re.compile(r"\b(uninstall|readme|read me|release notes|licen[sc]e|documentation|user guide|manual|"
                         r"web ?site|help|support|changelog|what'?s new)\b", re.I)
APP_STOP = {"google", "microsoft", "windows", "the", "app", "for", "desktop", "new", "pro", "and", "edition", "free"}
BG_RE = re.compile(r"\b(?:in|on|at|into)\s+(?:the\s+)?(?:back\s*ground|b\.?\s*g\.?)\b|\b(?:silently|quietly|minimi[sz]ed|"
                   r"hidden)\b|\bwithout\s+(?:showing|opening|popping\s+up|a\s+window)(?:\s+it)?\b|\bbackground\s+mode\b", re.I)
SITES.update({
    "gemini": "https://gemini.google.com", "google gemini": "https://gemini.google.com",
    "claude": "https://claude.ai", "claude ai": "https://claude.ai", "anthropic": "https://claude.ai",
    "chatgpt": "https://chatgpt.com", "chat gpt": "https://chatgpt.com", "openai": "https://chatgpt.com",
    "perplexity": "https://www.perplexity.ai", "copilot": "https://copilot.microsoft.com",
    "deepseek": "https://chat.deepseek.com", "grok": "https://grok.com",
    "whatsapp": "https://web.whatsapp.com", "whatsapp web": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org", "facebook": "https://www.facebook.com", "x": "https://x.com",
    "twitter": "https://x.com", "linkedin": "https://www.linkedin.com", "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com", "drive": "https://drive.google.com", "google drive": "https://drive.google.com",
    "google docs": "https://docs.google.com", "google sheets": "https://sheets.google.com",
    "calendar": "https://calendar.google.com", "translate": "https://translate.google.com",
    "youtube music": "https://music.youtube.com", "spotify web": "https://open.spotify.com",
    "stack overflow": "https://stackoverflow.com", "notion": "https://www.notion.so", "canva": "https://www.canva.com",
})


APP_ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
               "ms word": "word", "ms excel": "excel", "ppt": "powerpoint", "power point": "powerpoint",
               "cmd": "command prompt", "task manager": "task manager", "terminal": "terminal", "edge browser": "edge",
               "calc": "calculator", "google chrome browser": "google chrome", "ms edge": "edge",
               "microsoft edge": "edge", "store": "microsoft store", "windows store": "microsoft store",
               "snipping": "snipping tool", "powerpoint presentation": "powerpoint", "ms paint": "paint", "windows settings": "settings", "windows setting": "settings", "system settings": "settings"}


def _norm_app(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()


def _dedupe_key(name: str) -> str:
    """Index key: like _norm_app but keeps '+' so 'Notepad' and 'Notepad++' are two different apps."""
    return _norm_app(name) + "+" * name.count("+")


def _app_tokens(name: str, extra: str = "") -> list:
    toks = [t for t in _norm_app(f"{name} {extra}").split() if len(t) >= 3 and t not in APP_STOP]
    return toks or [_norm_app(name).replace(" ", "")]


# ═════════════════════════════════════════════════════════════════════════════
#  APP CONTROL LAYER  (v7.1)
#  Thin Win32 primitives at the bottom; everything above them is plain Python so it can be tested without Windows.
#  Design notes (learned from how open-source JARVIS / AppOpener-style projects fail and recover):
#    * identify an app by what it REALLY is (exe name, Store package path, window class) - not by "name contains word"
#    * Store apps draw their window inside ApplicationFrameHost.exe, so the window's owner is the wrong process
#      until you look at the child window - we resolve that
#    * a closed Store app can leave an invisible "cloaked" ghost window behind; those are ignored
#    * close = WM_CLOSE first (apps may ask to save), force only when explicitly asked or nothing visible is left
# ═════════════════════════════════════════════════════════════════════════════
APP_CACHE_VER = 2                                   # bump = old cached app lists are re-scanned
LAUNCH_PATIENCE = (10.0, 6.0, 6.0)                  # seconds to wait for each launch method (cold starts are slow on old PCs)
CLOSE_GRACE = 6.0                                   # seconds an app gets to close its windows before we say it's stuck
WM_CLOSE = 0x0010
HELPER_RE = re.compile(r"(web ?view|crashpad|helper|updater?|installer|setup|broker|elevat|notif|reporter)", re.I)
GENERIC_EXES = {"update.exe", "launcher.exe", "setup.exe", "install.exe", "uninstall.exe", "squirrel.exe", "start.exe",
                "powershell.exe", "pwsh.exe", "wscript.exe", "rundll32.exe", "msiexec.exe", "javaw.exe", "java.exe",
                "python.exe", "pythonw.exe", "node.exe", "applicationframehost.exe", "dllhost.exe", "wwahost.exe",
                "explorer.exe", "conhost.exe", "svchost.exe"}
# Windows itself (and things ALYA depends on). Matched by exact process name, never by "contains".
PROTECTED_EXACT = {
    "system", "system idle process", "idle", "registry", "memcompression", "smss", "csrss", "wininit", "winlogon",
    "services", "lsass", "lsm", "svchost", "dwm", "explorer", "fontdrvhost", "sihost", "taskhostw", "taskhost",
    "ctfmon", "runtimebroker", "searchhost", "searchapp", "searchui", "startmenuexperiencehost", "shellexperiencehost",
    "applicationframehost", "audiodg", "spoolsv", "securityhealthservice", "securityhealthsystray", "msmpeng",
    "nissrv", "wudfhost", "dllhost", "conhost", "openconsole", "wmiprvse", "lockapp", "logonui", "userinit",
    "vmmem", "sgrmbroker", "unsecapp", "backgroundtaskhost", "textinputhost", "widgets", "smartscreen",
    "wlanext", "dashost", "wermgr", "werfault", "mousocoreworker", "trustedinstaller",
}
PROTECTED_PREFIX = ("python", "ollama")
SHELL_CLASSES = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd"}
# (names you might say, exe names it runs as, window classes, URI that opens it)
KNOWN_APPS = [
    (("chrome", "google chrome"), ("chrome.exe",), (), ""),
    (("edge", "microsoft edge"), ("msedge.exe",), (), ""),
    (("firefox", "mozilla firefox"), ("firefox.exe",), (), ""),
    (("notepad",), ("notepad.exe",), (), ""),
    (("calculator", "calc"), ("calculatorapp.exe", "calculator.exe", "calc.exe"), (), "calculator:"),
    (("paint", "mspaint"), ("mspaint.exe",), (), ""),
    (("wordpad",), ("wordpad.exe",), (), ""),
    (("word", "microsoft word"), ("winword.exe",), (), ""),
    (("excel", "microsoft excel"), ("excel.exe",), (), ""),
    (("powerpoint", "microsoft powerpoint"), ("powerpnt.exe",), (), ""),
    (("outlook", "microsoft outlook"), ("outlook.exe", "olk.exe"), (), ""),
    (("visual studio code", "vs code", "vscode", "code"), ("code.exe",), (), ""),
    (("spotify",), ("spotify.exe",), (), ""),
    (("discord",), ("discord.exe",), (), ""),
    (("whatsapp",), ("whatsapp.exe", "whatsapp.root.exe"), (), ""),
    (("telegram",), ("telegram.exe",), (), ""),
    (("slack",), ("slack.exe",), (), ""),
    (("zoom",), ("zoom.exe",), (), ""),
    (("steam",), ("steam.exe",), (), ""),
    (("teams", "microsoft teams"), ("teams.exe", "ms-teams.exe"), (), ""),
    (("vlc", "vlc media player"), ("vlc.exe",), (), ""),
    (("obs", "obs studio"), ("obs64.exe", "obs32.exe"), (), ""),
    (("task manager",), ("taskmgr.exe",), (), ""),
    (("command prompt", "cmd"), ("cmd.exe",), (), ""),
    (("terminal", "windows terminal"), ("windowsterminal.exe",), (), ""),
    (("settings",), ("systemsettings.exe",), (), "ms-settings:"),
    (("microsoft store", "store"), ("winstore.app.exe",), (), "ms-windows-store:"),
    (("photos",), ("microsoft.photos.exe",), (), "ms-photos:"),
    (("camera",), ("windowscamera.exe",), (), "microsoft.windows.camera:"),
    (("clock", "alarms and clock", "alarms"), ("time.exe",), (), "ms-clock:"),
    (("snipping tool",), ("snippingtool.exe", "screenclippinghost.exe"), (), "ms-screenclip:"),
    (("xbox",), ("xboxpcapp.exe", "xboxapp.exe"), (), "xbox:"),
    (("mail",), ("hxoutlook.exe",), (), "outlookmail:"),
    (("calendar",), ("hxcalendarappimm.exe",), (), "outlookcal:"),
    (("file explorer", "explorer", "windows explorer", "files", "file manager"), (), ("cabinetwclass",), ""),
]


def _known_for(key: str):
    """(exes, window classes, uri) for an app we know by name, else None. Exact match on the normalised name."""
    for keys, exes, cls, uri in KNOWN_APPS:
        if key in keys:
            return exes, cls, uri
    return None


class AppIdentity:
    """What an app really is on this PC. 'precise' identities (known exe / Store package) are matched exactly,
    never by guessing from the display name."""
    __slots__ = ("name", "full", "exes", "pkg", "cls", "tokens", "precise", "source")

    def __init__(self, name, exes=(), pkg="", cls=(), tokens=None, precise=False, source="guess"):
        self.name = name
        self.full = _norm_app(name)
        self.exes = {e.lower() for e in exes if e and e.lower() not in GENERIC_EXES}
        self.pkg = (pkg or "").lower()
        self.cls = {c.lower() for c in cls}
        self.tokens = tokens if tokens is not None else _app_tokens(name)
        self.precise = bool(precise or self.pkg)
        self.source = source


def _lnk_target(path: str) -> str:
    """The program a .lnk shortcut points to, read straight from the file (no COM, no PowerShell). '' if unknown."""
    try:
        import struct
        b = Path(path).read_bytes()
        if len(b) < 0x4C or struct.unpack_from("<I", b, 0)[0] != 0x4C:
            return ""
        flags = struct.unpack_from("<I", b, 0x14)[0]
        pos = 0x4C
        if flags & 1:                                   # has a target ID list: skip it
            pos += 2 + struct.unpack_from("<H", b, pos)[0]
        if not flags & 2:                               # no LinkInfo block (e.g. Store / advertised shortcuts)
            return ""
        hdr, lflags = struct.unpack_from("<II", b, pos + 4)
        if not lflags & 1:
            return ""

        def cstr(off: int, uni: bool) -> str:
            end = off
            if uni:
                while end + 1 < len(b) and b[end:end + 2] != b"\x00\x00":
                    end += 2
                return b[off:end].decode("utf-16-le", "ignore")
            while end < len(b) and b[end] != 0:
                end += 1
            try:
                return b[off:end].decode("mbcs" if IS_WIN else "cp1252", "ignore")
            except LookupError:
                return b[off:end].decode("cp1252", "ignore")
        if hdr >= 0x24:                                 # unicode paths available: prefer them
            base_o, suf_o = struct.unpack_from("<II", b, pos + 28)
            full = cstr(pos + base_o, True) + cstr(pos + suf_o, True)
        else:
            base_o, suf_o = struct.unpack_from("<I", b, pos + 16)[0], struct.unpack_from("<I", b, pos + 24)[0]
            full = cstr(pos + base_o, False) + cstr(pos + suf_o, False)
        return full if full.lower().endswith(".exe") else ""
    except Exception:
        return ""


def _identity_for_app(app: dict) -> "AppIdentity":
    name, kind, ident = app.get("name", ""), app.get("kind", ""), app.get("id", "")
    key = _norm_app(APP_ALIASES.get(_norm_app(name), name))
    exes, cls, pkg, precise, src = [], (), "", False, "guess"
    kn = _known_for(key)
    if kn:
        exes, cls, precise, src = list(kn[0]), kn[1], True, "known"
    if kind == "aumid":
        if "!" in ident:                                # Microsoft Store app: "Package.Name_publisher!App"
            pkg = ident.split("!")[0].split("_")[0]
        m = re.search(r"([^\\/]+\.exe)\s*$", ident, re.I)
        if m:
            exes.append(m.group(1))
    elif kind == "exe":
        exes.append(re.split(r"[\\/]", ident)[-1])
    elif kind == "lnk":
        tgt = app.get("target")
        if tgt is None and IS_WIN:
            tgt = app["target"] = _lnk_target(ident)
        if tgt:
            exes.append(re.split(r"[\\/]", tgt)[-1])
    if src == "guess" and (exes or pkg):
        src = "index"
    return AppIdentity(name, exes, pkg, cls, precise=precise, source=src)


def _ident_from_tokens(toks: list, full: str, name: str = "", cmd: str = "") -> "AppIdentity":
    """Identity when all we have is a label (the old quick-launch names such as 'calc' or 'winword')."""
    exes, cls, precise, src = [], (), False, "guess"
    kn = _known_for(full)
    if kn:
        exes, cls, precise, src = list(kn[0]), kn[1], True, "known"
    stem = Path(cmd.split(":")[0]).stem if cmd and ":" not in cmd[2:] else ""
    if stem and re.fullmatch(r"[\w.+-]+", stem):
        exes.append(stem + ".exe")
    return AppIdentity(name or full, exes, "", cls, tokens=list(toks), precise=precise, source=src)


# ---- Win32 primitives -----------------------------------------------------------------------------------------
_U32 = None
_DWM = None


def _user32():
    """user32 with proper 64-bit-safe argument types, set up once."""
    global _U32
    if _U32 is None and IS_WIN:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        H, I = wintypes.HWND, ctypes.c_int
        u.IsWindowVisible.argtypes = [H]
        u.IsWindow.argtypes = [H]
        u.IsIconic.argtypes = [H]
        u.IsZoomed.argtypes = [H]
        u.GetWindowTextLengthW.argtypes = [H]
        u.GetWindowTextW.argtypes = [H, wintypes.LPWSTR, I]
        u.GetClassNameW.argtypes = [H, wintypes.LPWSTR, I]
        u.GetWindowThreadProcessId.argtypes = [H, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetWindowLongW.argtypes = [H, I]
        u.GetWindowLongW.restype = ctypes.c_long
        u.ShowWindow.argtypes = [H, I]
        u.SetForegroundWindow.argtypes = [H]
        u.BringWindowToTop.argtypes = [H]
        u.SwitchToThisWindow.argtypes = [H, wintypes.BOOL]
        u.GetForegroundWindow.restype = H
        u.PostMessageW.argtypes = [H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        _U32 = u
    return _U32


def _cloaked(hwnd) -> bool:
    """Store apps leave invisible 'cloaked' windows behind; Windows still lists them as visible."""
    global _DWM
    try:
        import ctypes
        from ctypes import wintypes
        if _DWM is None:
            _DWM = ctypes.windll.dwmapi
            _DWM.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            _DWM.DwmGetWindowAttribute.restype = ctypes.c_long
        v = wintypes.DWORD(0)
        return _DWM.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), ctypes.sizeof(v)) == 0 and v.value != 0
    except Exception:
        return False


def _win_windows_ex() -> list:
    """[{hwnd, pid, title, cls}] for every real, visible, titled top-level window, topmost first (Windows only).
    Cloaked ghost windows and tool windows are skipped; a Store app's window reports the app's real process id."""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes
    u, out = _user32(), []
    enum_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cls_of(h) -> str:
        b = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(h, b, 256)
        return b.value

    def pid_of(h) -> int:
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        return int(p.value)

    def real_pid(frame, host_pid: int) -> int:           # ApplicationFrameWindow -> the child that belongs to the app
        found = []

        def child(h, _):
            p = pid_of(h)
            if p != host_pid:
                found.append(p)
                return False
            return True
        cb2 = enum_t(child)
        u.EnumChildWindows.argtypes = [wintypes.HWND, enum_t, wintypes.LPARAM]
        u.EnumChildWindows(frame, cb2, 0)
        return found[0] if found else host_pid

    def cb(hwnd, _):
        try:
            if not u.IsWindowVisible(hwnd) or _cloaked(hwnd):
                return True
            ex = u.GetWindowLongW(hwnd, -20)
            if ex & 0x80 and not ex & 0x40000:           # tool window that isn't an app window
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if not n:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            cls, pid = cls_of(hwnd), pid_of(hwnd)
            if cls == "ApplicationFrameWindow":
                pid = real_pid(hwnd, pid)
            out.append({"hwnd": int(hwnd), "pid": pid, "title": buf.value, "cls": cls.lower()})
        except Exception:
            pass
        return True
    proc = enum_t(cb)                                    # keep a reference alive while EnumWindows runs
    u.EnumWindows.argtypes = [enum_t, wintypes.LPARAM]
    u.EnumWindows(proc, 0)
    return out


def _win_windows() -> list:
    """[(hwnd, pid, title)] - the original shape, now without ghost windows and with correct Store-app pids."""
    return [(w["hwnd"], w["pid"], w["title"]) for w in _win_windows_ex()]


def _fg_hwnd() -> int:
    u = _user32()
    return int(u.GetForegroundWindow() or 0) if u else 0


def _console_hwnd() -> int:
    """The console window ALYA may be running in - never closed or minimised by app commands."""
    try:
        import ctypes
        return int(ctypes.windll.kernel32.GetConsoleWindow() or 0) if IS_WIN else 0
    except Exception:
        return 0


def _show(hwnd, cmd: int) -> bool:
    u = _user32()
    if not u:
        return False
    u.ShowWindow(hwnd, cmd)
    return True


def _post_close(hwnd) -> bool:
    """Ask a window to close the way the X button does (the app may still ask to save)."""
    u = _user32()
    return bool(u and u.PostMessageW(hwnd, WM_CLOSE, 0, 0))


def _focus_hwnd(hwnd) -> bool:
    """Bring a window to the front (restoring it if minimised) and CHECK it really got there."""
    if not IS_WIN:
        return False
    import ctypes
    u = _user32()
    try:
        if not u.IsWindow(hwnd):
            return False
        cur = ctypes.windll.kernel32.GetCurrentThreadId()
        for attempt in range(3):
            u.ShowWindow(hwnd, 9 if u.IsIconic(hwnd) else 5)           # SW_RESTORE / SW_SHOW
            fg = u.GetForegroundWindow()
            fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
            attached = bool(fg_tid and fg_tid != cur and u.AttachThreadInput(cur, fg_tid, True))
            try:
                if attempt:
                    u.keybd_event(0x12, 0, 0, 0)                       # tap Alt: lets us take the foreground
                    u.keybd_event(0x12, 0, 2, 0)
                u.BringWindowToTop(hwnd)
                u.SetForegroundWindow(hwnd)
                if attempt == 2:
                    u.SwitchToThisWindow(hwnd, True)
            finally:
                if attached:
                    u.AttachThreadInput(cur, fg_tid, False)
            time.sleep(0.12)
            if u.GetForegroundWindow() == hwnd:
                return True
        return False
    except Exception as e:
        _log_open(f"focus failed: {e!r}", "ERROR")
        return False


# ---- processes ------------------------------------------------------------------------------------------------
def _procs(with_exe: bool = False) -> list:
    """Snapshot [{pid, name, stem, exe, ppid}] (names lower-case). The exe path is only fetched when asked for."""
    out = []
    for p in psutil.process_iter(["pid", "name", "ppid"] + (["exe"] if with_exe else [])):
        try:
            i = p.info
            nm = (i.get("name") or "").lower()
            out.append({"pid": i["pid"], "name": nm, "stem": re.sub(r"\.exe$", "", nm),
                        "exe": (i.get("exe") or "").lower() if with_exe else "", "ppid": i.get("ppid") or 0})
        except Exception:
            continue
    return out


def _self_tree() -> set:
    """ALYA's own process and everything that started her (terminal, editor...). Never touched by app commands."""
    pids = {os.getpid()}
    try:
        parents = psutil.Process().parents()
    except Exception:
        return pids | {os.getppid()}
    for p in parents:
        try:
            nm = re.sub(r"\.exe$", "", (p.name() or "").lower())
        except Exception:
            nm = ""
        if nm not in PROTECTED_EXACT:                   # started from a folder? explorer.exe is NOT us: its windows are fair game
            pids.add(p.pid)
    return pids


def _is_protected(p: dict) -> bool:
    s = p["stem"]
    return s in PROTECTED_EXACT or s in PROTECTED_PROCS or s.startswith(PROTECTED_PREFIX)


def _pid_alive(pid: int, name: str) -> bool:
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE and p.name().lower() == name
    except Exception:
        return False


def _kill_pid(pid: int, name: str, force: bool = False) -> bool:
    """terminate (or kill) one process, but only if the pid still belongs to the process we meant (pid reuse guard)."""
    try:
        p = psutil.Process(pid)
        if p.name().lower() != name:
            return False
        (p.kill if force else p.terminate)()
        return True
    except psutil.NoSuchProcess:
        return True
    except Exception as e:
        _log_open(f"could not {'kill' if force else 'terminate'} {name} ({pid}): {e!r}", "WARN")
        return False


# ---- matching -------------------------------------------------------------------------------------------------
def _proc_exact(ident: "AppIdentity", p: dict) -> bool:
    if p["name"] in ident.exes:
        return True
    if ident.pkg and p["exe"]:                                   # Store app: lives in ...\WindowsApps\<package>_...
        return any(f"\\{d}\\{ident.pkg}_" in p["exe"] for d in ("windowsapps", "systemapps"))
    return False


def _proc_token(ident: "AppIdentity", p: dict) -> bool:
    """Looser match from the app's name. Equal, or starts with a long word, and never a helper/updater process."""
    s = p["stem"]
    if not s:
        return False
    for t in ident.tokens:
        if s == t or (len(t) >= 5 and s.startswith(t) and not HELPER_RE.search(s)):
            return True
    joined = "".join(ident.tokens)
    return len(joined) >= 4 and s == joined


def _title_hit(ident: "AppIdentity", title: str) -> bool:
    """Window title is 'AppName', 'something - AppName' or 'AppName - something' (not just 'mentions the word')."""
    tl, f = _norm_app(title), ident.full
    return len(f) >= 4 and bool(tl) and (tl == f or tl.endswith(" " + f) or tl.startswith(f + " "))


def _app_snapshot(ident: "AppIdentity", procs=None, wins=None, skip=None) -> dict:
    """What is running for this app right now: {procs, pids, wins, mode}. Exact identity first, name guessing last."""
    procs = procs if procs is not None else _procs(with_exe=bool(ident.pkg))
    wins = wins if wins is not None else _win_windows_ex()
    skip = skip if skip is not None else _self_tree()
    con = _console_hwnd()
    cand = [p for p in procs if p["pid"] not in skip]
    matched, mode = [p for p in cand if _proc_exact(ident, p)], "exact"
    if not matched and not ident.precise:
        matched, mode = [p for p in cand if _proc_token(ident, p)], "token"
    pids = {p["pid"] for p in matched}
    ok_w = [w for w in wins if w["pid"] not in skip and w["hwnd"] != con and w["cls"] not in SHELL_CLASSES]
    mine = [w for w in ok_w if w["pid"] in pids or (ident.cls and w["cls"] in ident.cls)]
    if not mine and not pids and not ident.precise:             # last resort: the window title
        mine, mode = [w for w in ok_w if _title_hit(ident, w["title"])], "title"
    return {"procs": matched, "pids": pids, "wins": mine, "mode": mode if (pids or mine) else ""}


def _await_app(ident: "AppIdentity", before_pids: set, before_w: set, minimize: bool, prev_fg, seconds: float) -> dict:
    """Wait for evidence that an app really started: a NEW window of it ('window') or a new process ('process').
    A window always wins over a bare process. With minimize=True new windows go to the taskbar without stealing
    focus. -> {evidence, hidden, hwnd, new_pids}"""
    out = {"evidence": "", "hidden": set(), "hwnd": 0, "new_pids": set()}
    end, last_hit, skip = time.time() + seconds, 0.0, _self_tree()
    hidden = out["hidden"]
    while True:
        snap = _app_snapshot(ident, _procs(with_exe=bool(ident.pkg)), _win_windows_ex(), skip)
        new_w = [w for w in snap["wins"] if w["hwnd"] not in before_w]
        new_p = snap["pids"] - before_pids
        out["new_pids"] |= new_p
        if new_w:
            out["evidence"], out["hwnd"] = "window", new_w[0]["hwnd"]
            if minimize:
                for w in new_w:
                    if w["hwnd"] not in hidden:
                        _show(w["hwnd"], 7)                      # SW_SHOWMINNOACTIVE: minimised, not activated
                        hidden.add(w["hwnd"])
                        last_hit = time.time()
        elif new_p and not out["evidence"]:
            out["evidence"] = "process"
        if out["evidence"] == "window" and (not minimize or (hidden and time.time() - last_hit > 1.2)):
            break
        if time.time() >= end:
            break
        time.sleep(0.3)
    if hidden and prev_fg and IS_WIN:
        try:
            _user32().SetForegroundWindow(prev_fg)               # give focus back to what you were doing
        except Exception:
            pass
    return out


def _watch_new(toks, full, before_pids, before_w, minimize, prev_fg, seconds, ident=None):
    """Old interface kept: wait for the app to show up -> (appeared, windows_hidden)."""
    ident = ident or _ident_from_tokens(toks, full)
    r = _await_app(ident, set(before_pids), set(before_w), minimize, prev_fg, seconds)
    return bool(r["evidence"]), r["hidden"]


def _app_hit(toks: list, full: str, pid: int, title: str) -> bool:
    """Does this window belong to the app named by toks/full? (exact process first; title only as a last resort)"""
    ident = _ident_from_tokens(toks, full)
    try:
        nm = psutil.Process(pid).name().lower()
    except Exception:
        nm = ""
    p = {"pid": pid, "name": nm, "stem": re.sub(r"\.exe$", "", nm), "exe": ""}
    return (_proc_exact(ident, p) or (not ident.precise and (_proc_token(ident, p) or _title_hit(ident, title))))


class AppIndex:
    """Everything installed on this PC that she can open: Start-menu apps (including Microsoft Store apps such as
    WhatsApp), desktop shortcuts and registered programs. Cached in ~/.alya_apps.json, refreshed in the background."""

    def __init__(self):
        self.apps: list = []
        self.scanned_at = 0.0
        self.last_try = 0.0
        self._lock = threading.Lock()
        self.last_error = ""                           # why the last launch attempt failed (used in spoken errors)
        try:
            d = json.loads(APP_CACHE.read_text(encoding="utf-8"))
            self.apps = [a for a in d.get("apps", []) if a.get("name") and a.get("id")]
            self.scanned_at = float(d.get("at", 0))
            if d.get("v") != APP_CACHE_VER:
                self.scanned_at = 0.0                  # list from an older version: use it now, refresh it right away
            self._prep()
        except Exception:
            pass

    def _prep(self):
        for a in self.apps:
            a["_n"] = _norm_app(a["name"])

    # ---- scanning ---------------------------------------------------------------------------------------------
    def scan(self, force: bool = False) -> int:
        if not force and self.apps and time.time() - self.scanned_at < 6 * 3600:
            return len(self.apps)
        with self._lock:
            found: dict = {}
            self.last_try = time.time()
            APPS_SCAN_ERRORS.clear()
            try:
                (self._scan_windows if IS_WIN else self._scan_mac if IS_MAC else self._scan_linux)(found)
            except Exception as e:
                _log(f"[apps] scan problem: {e}")
            _log(f"[apps] indexed {len(found)} apps" + (f" ({'; '.join(APPS_SCAN_ERRORS)})" if APPS_SCAN_ERRORS else ""))
            if found:
                self.apps = sorted(found.values(), key=lambda a: a["name"].lower())
                self._prep()
                self.scanned_at = time.time()
                try:
                    APP_CACHE.write_text(json.dumps({"v": APP_CACHE_VER, "at": self.scanned_at, "apps": [
                        {k: v for k, v in a.items() if k != "_n"} for a in self.apps]}), encoding="utf-8")
                except Exception:
                    pass
            return len(self.apps)

    @staticmethod
    def _scan_windows(found: dict):
        try:                                           # 1) Start-menu apps, including Microsoft Store (UWP) apps
            ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                                 text=True, encoding="utf-8", errors="ignore", timeout=45,
                                 creationflags=NO_WINDOW).stdout
            out = (out or "").lstrip("\ufeff \r\n\t")          # PowerShell can prefix a hidden BOM
            data = json.loads(out) if out else []
            for d in ([data] if isinstance(data, dict) else data):
                nm, aid = (d.get("Name") or "").strip(), (d.get("AppID") or "").strip()
                if nm and aid and not APP_SKIP_RE.search(nm):
                    found[_dedupe_key(nm)] = {"name": nm, "id": aid, "kind": "aumid"}
        except Exception as e:
            _log(f"[apps] Get-StartApps failed: {e}")
            APPS_SCAN_ERRORS.append(f"Get-StartApps: {e}")
        roots = [Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
                 Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                 Path.home() / "Desktop", Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
        for root in roots:                             # 2) shortcuts (catches anything the first step missed)
            try:
                for lnk in root.rglob("*.lnk"):
                    key = _dedupe_key(lnk.stem)
                    if key and key not in found and not APP_SKIP_RE.search(lnk.stem):
                        found[key] = {"name": lnk.stem, "id": str(lnk), "kind": "lnk", "target": _lnk_target(str(lnk))}
            except Exception:
                continue
        try:                                           # 3) programs registered with Windows (chrome.exe, ...)
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as k:
                        for i in range(winreg.QueryInfoKey(k)[0]):
                            sub = winreg.EnumKey(k, i)
                            try:
                                with winreg.OpenKey(k, sub) as sk:
                                    path = str(winreg.QueryValueEx(sk, "")[0]).strip('"')
                            except OSError:
                                continue
                            key = _dedupe_key(Path(sub).stem)
                            if key and key not in found and path and Path(path).exists():
                                found[key] = {"name": Path(sub).stem, "id": path, "kind": "exe"}
                except OSError:
                    continue
        except Exception:
            pass

    @staticmethod
    def _scan_mac(found: dict):
        for root in ("/Applications", "/System/Applications", "/System/Applications/Utilities",
                     str(Path.home() / "Applications")):
            for p in Path(root).glob("*.app"):
                found[_norm_app(p.stem)] = {"name": p.stem, "id": p.stem, "kind": "app"}

    @staticmethod
    def _scan_linux(found: dict):
        for root in ("/usr/share/applications", "/usr/local/share/applications",
                     str(Path.home() / ".local/share/applications"), "/var/lib/flatpak/exports/share/applications"):
            for p in Path(root).glob("*.desktop"):
                try:
                    txt = p.read_text(encoding="utf-8", errors="ignore")
                    nm = re.search(r"^Name=(.+)$", txt, re.M)
                    ex = re.search(r"^Exec=(.+)$", txt, re.M)
                    if nm and ex and not re.search(r"^(NoDisplay|Hidden)=true", txt, re.M):
                        found[_norm_app(nm.group(1))] = {"name": nm.group(1).strip(), "id": p.stem, "kind": "desktop",
                                                         "exec": ex.group(1).strip()}
                except Exception:
                    continue

    # ---- lookup ------------------------------------------------------------------------------------------------
    def find(self, query: str):
        """Best match for what you said -> (app or None, score 0..1). Scores >= 0.72 are safe to open."""
        query = re.sub(r"\bplus\s+plus\b", "++", query, flags=re.I)       # "notepad plus plus"
        q = _norm_app(query)
        if not q or not self.apps:
            return None, 0.0
        qc, qw = q.replace(" ", ""), set(q.split())
        best, best_s = None, 0.0
        for a in self.apps:
            n = a["_n"]
            nc, nw = n.replace(" ", ""), n.split()
            extra = max(0, len(nw) - len(qw))
            if n == q:
                s = 1.0
            elif nc == qc:
                s = 0.98
            elif n.startswith(q + " ") or q in nw or f" {q} " in f" {n} ":
                s = 0.88 - 0.02 * extra
            elif qw and qw <= set(nw):
                s = 0.80 - 0.02 * extra
            elif len(qc) >= 4 and qc in nc:
                s = 0.70 - 0.01 * extra
            else:
                s = difflib.SequenceMatcher(None, qc, nc).ratio() * 0.9
            if a["kind"] == "aumid":
                s += 0.005
            if a["name"].strip().lower() == query.strip().lower():
                s += 0.01                              # "Notepad" beats "Notepad++" when you say exactly "notepad"
            if s > best_s:
                best, best_s = a, s
        return best, best_s

    def suggest(self, query: str, n: int = 3) -> list:
        q = _norm_app(query).replace(" ", "")
        scored = sorted(((difflib.SequenceMatcher(None, q, a["_n"].replace(" ", "")).ratio()
                         + (0.4 if q and q in a["_n"].replace(" ", "") else 0), a["name"]) for a in self.apps),
                        reverse=True)
        return [nm for sc, nm in scored[:n] if sc >= 0.55]

    def names(self) -> list:
        return [a["name"] for a in self.apps]

    # ---- launching ----------------------------------------------------------------------------------------------
    def launch(self, app: dict, background: bool = False, method: int = 0) -> bool:
        """method 0 = normal way, 1 = explorer / cmd start, 2 = PowerShell Start-Process (Windows tries them in turn)."""
        kind, ident = app["kind"], app["id"]
        self.last_error = ""
        try:
            if IS_WIN:
                if method == 0:
                    os.startfile(("shell:AppsFolder\\" + ident) if kind == "aumid" else ident)   # type: ignore[attr-defined]
                elif method == 1:
                    cmd = (["explorer.exe", "shell:AppsFolder\\" + ident] if kind == "aumid"
                           else ["cmd", "/c", "start", "", ident])
                    subprocess.Popen(cmd, creationflags=NO_WINDOW)
                else:
                    target = ("shell:AppsFolder\\" + ident) if kind == "aumid" else ident
                    subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                                      "Start-Process '" + target.replace("'", "''") + "'"], creationflags=NO_WINDOW)
            elif IS_MAC:
                subprocess.Popen(["open", *(["-g", "-j"] if background else []), "-a", ident])
            elif kind == "desktop" and shutil.which("gtk-launch"):
                subprocess.Popen(["gtk-launch", ident])
            else:
                subprocess.Popen(shlex.split(re.sub(r"%[A-Za-z]", "", app.get("exec") or ident)))
            return True
        except Exception as e:
            self.last_error = str(e)
            _log_open(f"launch method {method} failed for {app.get('name')}: {e}", "ERROR")
            return False


APPS_INDEX = AppIndex()


def start_app_scan():
    threading.Thread(target=APPS_INDEX.scan, daemon=True, name="alya-app-scan").start()


def _log_open(msg: str, level: str = "INFO"):
    """Everything ALYA does to apps (open, focus, close) is written to ~/.alya_open_log.txt. The file trims itself."""
    _log(f"[open] {msg}")
    try:
        if APP_LOG.exists() and APP_LOG.stat().st_size > 256_000:          # keep it small on an old disk
            tail = APP_LOG.read_bytes()[-100_000:].split(b"\n", 1)[-1]
            APP_LOG.write_bytes(tail)
        with open(APP_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + f"{level:<5} " + msg + "\n")
    except Exception:
        pass


def _focus_app_window(toks: list, full: str) -> bool:
    """Bring an already-open app to the front (restores it if it was minimised). True only if it really got there."""
    if not IS_WIN:
        return False
    wins = _app_snapshot(_ident_from_tokens(toks, full))["wins"]
    return bool(wins) and _focus_hwnd(wins[0]["hwnd"])


def _launch_failure(name: str, tried: list, err: str) -> str:
    _log_open(f"FAILED to open {name}: {'; '.join(tried) or 'no launch method worked'}", "ERROR")
    why = f" Windows said: {err[:110]}." if err else ""
    return (f"I couldn't open {name}. I tried {max(len(tried), 1)} way{'s' if len(tried) != 1 else ''} and never saw it "
            f"start.{why} The details are in ~/.alya_open_log.txt.")


def start_app(app: dict, background: bool = False, force_new: bool = False) -> str:
    """Open an app from the index. If it's already open she brings it forward instead of starting a second copy.
    Up to three launch methods are tried, but only one at a time and only after the previous one showed NOTHING.
    She says 'Opened' only when she actually saw a new window of the app."""
    name, kind = app["name"], app.get("kind", "")
    if IS_WIN and kind in ("lnk", "exe") and not Path(app["id"]).exists():
        _log_open(f"{name}: index entry is stale, file is gone: {app['id']}", "WARN")
        start_app_scan()
        return (f"The shortcut for {name} points to something that isn't there any more (maybe it was uninstalled). "
                f"I'm re-reading your apps. Try again in a moment.")
    ident = _identity_for_app(app)
    procs0, wins0 = _procs(with_exe=bool(ident.pkg)), _win_windows_ex()
    snap0 = _app_snapshot(ident, procs0, wins0)
    before_pids, before_w = set(snap0["pids"]), {w["hwnd"] for w in wins0}
    running = bool(snap0["pids"] or snap0["wins"])
    prev_fg = _fg_hwnd() if (background and IS_WIN) else 0
    if running and not force_new:
        if background:
            _log_open(f"{name}: already running ({len(snap0['pids'])} process(es)) - nothing to launch")
            return f"{name} is already running."
        if snap0["wins"] and IS_WIN:
            ok = _focus_hwnd(snap0["wins"][0]["hwnd"])
            _log_open(f"{name}: already open, focus {'ok' if ok else 'blocked by Windows'}")
            return (f"{name} is already open, so I brought it to the front." if ok else
                    f"{name} is already open, but Windows wouldn't let me bring it forward. Look for it on your taskbar.")
    tried, res, hidden, attempted = [], {"evidence": ""}, set(), False
    for method in range(3 if IS_WIN else 1):
        if not APPS_INDEX.launch(app, background, method):
            tried.append(f"method {method} could not start it")
            continue
        attempted = True
        wait = (12.0 if kind == "aumid" else LAUNCH_PATIENCE[0]) if method == 0 else LAUNCH_PATIENCE[method]
        if running:
            wait = min(wait, 6.0)
        res = _await_app(ident, before_pids, before_w | hidden, background, prev_fg, wait)
        hidden |= res["hidden"]
        tried.append(f"method {method}: {res['evidence'] or 'nothing seen after %.0fs' % wait}")
        _log_open(f"{name} [{kind}] method {method}: {res['evidence'] or 'not seen'}"
                  f"{' (was already running)' if running else ''}")
        if res["evidence"]:
            break
    if background and IS_WIN and attempted:                       # slow starters: keep hiding late windows
        threading.Thread(target=_await_app, args=(ident, before_pids, before_w | hidden, True, 0, 25.0),
                         daemon=True).start()
    if res["evidence"] == "window":
        return f"{name} is running in the background." if background else f"Opened {name}."
    if res["evidence"] == "process":
        return (f"{name} is running in the background." if background else
                f"I started {name}, but its window hasn't appeared yet. It may still be loading.")
    if running and attempted:
        return f"{name} is running, but I couldn't bring up its window. It may be sitting in the system tray."
    return _launch_failure(name, tried, APPS_INDEX.last_error)


def _launch_cmd_and_confirm(cmd: str, label: str, background: bool):
    """For things that aren't in the app list: try the name with Windows itself and confirm it started.
    Returns a message, or None if it never showed up (so the caller can try something else)."""
    ident = _ident_from_tokens(_app_tokens(label, Path(cmd.split(":")[0]).stem), _norm_app(label), label, cmd)
    procs0, wins0 = _procs(with_exe=bool(ident.pkg)), _win_windows_ex()
    snap0 = _app_snapshot(ident, procs0, wins0)
    before_pids, before_w = set(snap0["pids"]), {w["hwnd"] for w in wins0}
    if snap0["wins"] and not background and IS_WIN:
        ok = _focus_hwnd(snap0["wins"][0]["hwnd"])
        _log_open(f"{label}: already open, focus {'ok' if ok else 'blocked'}")
        return (f"{label.title()} is already open, so I brought it to the front." if ok else
                f"{label.title()} is already open. Look for it on your taskbar.")
    for method in range(2 if IS_WIN else 1):
        try:
            if method == 0:
                if not launch_app(cmd):
                    continue
            else:
                argv, env = alya_guard.powershell_start(cmd, os.path.isfile(cmd))
                subprocess.Popen(argv, env=env, creationflags=NO_WINDOW)
        except Exception as e:
            _log_open(f"{label}: {e}", "ERROR")
            continue
        r = _await_app(ident, before_pids, before_w, background, 0, 8.0 if method == 0 else 6.0)
        _log_open(f"{label} via '{cmd}' method {method}: {r['evidence'] or 'not seen'}")
        if r["evidence"] == "window":
            return f"{label.title()} is running in the background." if background else f"Opened {label.title()}."
        if r["evidence"] == "process":
            return (f"{label.title()} is running in the background." if background else
                    f"I started {label.title()}, but its window hasn't appeared yet. It may still be loading.")
    return None


# ═════════════════════════════════════════════════════════════════════════════
#  CLOSE / FOCUS / MINIMISE / RESTORE  by app name
# ═════════════════════════════════════════════════════════════════════════════
def _split_targets(s: str) -> list:
    """'chrome and notepad' -> ['chrome', 'notepad'] (but a real app called 'Tom and Jerry' stays whole)."""
    s = s.strip()
    parts = [p.strip() for p in re.split(r"\s*(?:,|&|\band\b|\bthen\b)\s*", s, flags=re.I) if p.strip()]
    if len(parts) > 1 and APPS_INDEX.find(s)[1] >= 0.72:
        return [s]
    return parts or [s]


def _resolve_identity(query: str):
    """What the person means -> (AppIdentity, indexed app or None). Index first, then built-in knowledge,
    then the old quick-launch names, and only then a guess from the words."""
    name, _ = _clean_app_name(query)
    key = _norm_app(name)
    q = APP_ALIASES.get(key, name)
    app, score = APPS_INDEX.find(q)
    if app and score >= 0.82:
        return _identity_for_app(app), app
    kn = _known_for(_norm_app(q)) or _known_for(key)
    if kn:
        return AppIdentity(name or query, kn[0], "", kn[1], precise=True, source="known"), None
    if app and score >= 0.72:
        return _identity_for_app(app), app
    cmd = APPS.get(key)
    toks = _app_tokens(name)
    return _ident_from_tokens(toks, key, name or query, str(cmd) if cmd else ""), None


def _display(ident: "AppIdentity", app, query: str) -> str:
    return (app["name"] if app else (query.strip().title() if len(query.strip()) > 3 else query.strip().upper())) or ident.name


def _find_app_windows(query: str):
    """-> (identity, app, windows topmost-first). Falls back to 'a window whose title is/has what you said'."""
    ident, app = _resolve_identity(query)
    wins = _app_snapshot(ident)["wins"]
    if not wins:
        q, skip, con = _norm_app(_clean_app_name(query)[0]), _self_tree(), _console_hwnd()
        if len(q) >= 3:
            rx = re.compile(r"\b" + re.escape(q) + r"\b")
            wins = [w for w in _win_windows_ex()
                    if w["pid"] not in skip and w["hwnd"] != con and w["cls"] not in SHELL_CLASSES
                    and rx.search(_norm_app(w["title"]))]
    return ident, app, wins


def _not_open_msg(ident, app, query: str) -> str:
    disp = _display(ident, app, query)
    if _app_snapshot(ident)["pids"]:
        return f"{disp} is running, but it has no window I can reach. It may be in the system tray."
    return f"{disp} isn't open right now. Say open {disp} and I'll start it."


def focus_target(query: str):
    """Switch to an app's window -> (ok, message). Checks the window really came to the front."""
    if not IS_WIN:
        return False, ""
    ident, app, wins = _find_app_windows(query)
    if not wins:
        msg = _not_open_msg(ident, app, query)
        _log_open(f"focus '{query}': {msg}")
        return False, msg
    disp = _display(ident, app, query)
    ok = _focus_hwnd(wins[0]["hwnd"])
    _log_open(f"focus '{query}' -> {wins[0]['title'][:50]!r}: {'ok' if ok else 'blocked by Windows'}")
    if ok:
        return True, f"Switching to {disp}."
    return False, f"I found {disp}, but Windows wouldn't let me bring it to the front. It's flashing on your taskbar."


def window_op_target(action: str, query: str) -> str:
    """minimize / maximize / restore the windows of a named app, and say what actually happened."""
    if not IS_WIN:
        return ""
    ident, app, wins = _find_app_windows(query)
    disp = _display(ident, app, query)
    if not wins:
        return _not_open_msg(ident, app, query)
    u = _user32()
    if action.startswith("min"):
        for w in wins:
            _show(w["hwnd"], 6)                                        # SW_MINIMIZE
        time.sleep(0.15)
        ok = all(u.IsIconic(w["hwnd"]) for w in wins)
        word = "Minimized"
    elif action.startswith("max"):
        h = wins[0]["hwnd"]
        if u.IsIconic(h):
            _show(h, 9)
        _show(h, 3)                                                    # SW_MAXIMIZE
        time.sleep(0.15)
        ok, word = bool(u.IsZoomed(h)), "Maximized"
    else:                                                              # restore
        for w in wins:
            if u.IsIconic(w["hwnd"]):
                _show(w["hwnd"], 9)
        ok, word = _focus_hwnd(wins[0]["hwnd"]), "Restored"
    _log_open(f"{action} '{query}': {'ok' if ok else 'failed'} ({len(wins)} window(s))", "INFO" if ok else "WARN")
    return f"{word} {disp}." if ok else f"I couldn't {action} {disp}. Windows didn't let me."


_LAST_EXTERNAL = {"hwnd": 0}


def remember_external_window() -> None:
    """When the user starts a command, remember the window they are using, before Alya has the focus."""
    if not IS_WIN:
        return
    try:
        found = alya_windows.external_window(_fg_hwnd(), os.getpid(), _win_windows_ex(), SHELL_CLASSES,
                                             {_console_hwnd()})
        if found is not None:
            _LAST_EXTERNAL["hwnd"] = found["hwnd"]
    except Exception:
        pass


def restore_all_windows() -> str:
    """Restore every minimised window of other programs, one by one (no keyboard shortcut involved)."""
    if not IS_WIN:
        return ""
    u = _user32()
    targets = alya_windows.windows_to_restore(_win_windows_ex(), os.getpid(), SHELL_CLASSES,
                                              lambda h: bool(u.IsIconic(h)), {_console_hwnd()})
    if not targets:
        return "There are no minimised windows to restore."
    for h in targets:
        _show(h, 9)
    time.sleep(0.4)
    still = [h for h in targets if u.IsIconic(h)]
    _log_open(f"restore all: {len(targets) - len(still)} of {len(targets)} restored")
    if still:
        return f"I restored {len(targets) - len(still)} window(s), but {len(still)} would not come back."
    return f"Restored {len(targets)} window(s)."


def active_window_op(action: str) -> str:
    """close / minimize / maximize / restore the window you're using - never ALYA's own, never the desktop or taskbar."""
    if not IS_WIN:
        return ""
    me, fg = os.getpid(), _fg_hwnd()
    wins = _win_windows_ex()
    cur = alya_windows.choose_active_window(fg, me, wins, _LAST_EXTERNAL["hwnd"], SHELL_CLASSES, {_console_hwnd()})
    if cur is None:
        return "I can't tell which window you mean. Click it first, or tell me the app's name."
    h, u = cur["hwnd"], _user32()
    _log_open(f"active window {action}: {cur['title'][:50]!r}")
    if action == "close":
        return "Closing it." if _post_close(h) else "I couldn't close that window."
    if action.startswith("min"):
        _show(h, 6)
    elif action.startswith("max"):
        _show(h, 3)
    else:
        _show(h, 9 if u.IsIconic(h) else 1)
    return ""


def _close_posix(query: str) -> str:
    """macOS / Linux: the original behaviour (polite terminate of processes whose name contains the app name)."""
    key = query.lower().strip().replace(" ", "")
    exe = str(APPS.get(query.lower().strip(), key)).lower().replace(".exe", "")
    names, me = set(), {os.getpid(), os.getppid()}
    for p in psutil.process_iter(["pid", "name"]):
        n = (p.info["name"] or "").lower()
        if p.info["pid"] in me or any(n.startswith(x) for x in PROTECTED_PROCS):
            continue
        if key in n.replace(" ", "") or exe in n:
            names.add((p.info["name"], p.info["pid"]))
    if not names:
        return f"{query} isn't running."
    for _pname, pid in names:
        try:
            psutil.Process(pid).terminate()
        except Exception:
            pass
    return f"Closing {query}."


def close_target(query: str, force: bool = False) -> str:
    """Close an app the safe way:
       1. find it exactly (exe / Store package / window class), never by 'name contains word'
       2. ask its windows to close (like clicking X) so it can ask about unsaved work
       3. if it's still open, tell you - don't kill it. Only force-close when you say so
       4. if its windows are gone but background processes linger, end just those
       Windows' own processes, ALYA and whatever started ALYA are never touched.  The answer reflects what really happened."""
    q = _norm_app(query)
    if not q:
        return "Which app should I close?"
    if q in ("all", "everything", "all windows", "all apps", "all programs", "all of them"):
        return "Tell me which app to close. I won't close everything at once."
    if not IS_WIN:
        return _close_posix(query)
    ident, app = _resolve_identity(query)
    disp = _display(ident, app, query)
    procs, skip = _procs(with_exe=bool(ident.pkg)), _self_tree()
    by_pid = {p["pid"]: p for p in procs}
    snap = _app_snapshot(ident, procs, _win_windows_ex(), skip)
    safe = {pid for pid in snap["pids"] if not _is_protected(by_pid[pid])}
    blocked = snap["pids"] - safe
    targets = [w for w in snap["wins"]
               if w["cls"] in ident.cls or not _is_protected(by_pid.get(w["pid"], {"stem": ""}))]
    if not safe and not targets:
        mine = [p for p in procs if p["pid"] in skip and (_proc_exact(ident, p) or
                                                         (not ident.precise and _proc_token(ident, p)))]
        if mine:
            _log_open(f"close '{query}': refused, ALYA runs inside {mine[0]['name']}", "WARN")
            return f"I'm running inside {disp}, so closing it would close me too. Close it yourself when you're ready."
        if blocked:
            _log_open(f"close '{query}': refused, protected process(es) {sorted({by_pid[b]['name'] for b in blocked})}", "WARN")
            return f"I won't close {disp}. It's part of Windows or needed to keep things running."
        _log_open(f"close '{query}': not running")
        return f"{disp} isn't running."
    stems = {by_pid[p]["stem"] for p in safe}
    if snap["mode"] == "token" and len(stems) > 1:
        opts = sorted(stems)
        _log_open(f"close '{query}': ambiguous {opts}", "WARN")
        return f"That could be {', '.join(opts[:-1])} or {opts[-1]}. Which one do you mean?"
    _log_open(f"close '{query}' ({snap['mode']} match): {len(safe)} process(es) {sorted(stems)}, {len(targets)} window(s)"
              f"{', FORCE' if force else ''}")
    open_h = {w["hwnd"] for w in targets}

    def windows_left() -> list:
        now = _app_snapshot(ident, _procs(with_exe=bool(ident.pkg)), _win_windows_ex(), skip)["wins"]
        return [w for w in now if w["cls"] in ident.cls or w["hwnd"] in open_h or w["pid"] in safe]

    if not force:
        for w in targets:
            _post_close(w["hwnd"])
        t_end, left = time.time() + (CLOSE_GRACE if targets else 0), list(targets)
        while left and time.time() < t_end:
            time.sleep(0.25)
            left = windows_left()
        if left:                                       # still open: probably "Do you want to save?"
            _focus_hwnd(left[0]["hwnd"])               # bring the question to the front so you can see it
            _log_open(f"close '{query}': still open after {CLOSE_GRACE:.0f}s, left it alone ({left[0]['title'][:40]!r})", "WARN")
            return (f"I asked {disp} to close, but it's still open. It's probably asking if you want to save. "
                    f"Answer it, or say force close {disp} and I'll end it anyway.")
    live = [pid for pid in safe if _pid_alive(pid, by_pid[pid]["name"])]
    if force:                                          # explicit: end the app and its helper processes
        kids, todo = set(live), list(live)
        while todo:
            cur = todo.pop()
            for p in procs:
                if p["ppid"] == cur and p["pid"] not in kids and p["pid"] not in skip and not _is_protected(p):
                    kids.add(p["pid"])
                    todo.append(p["pid"])
        live = [pid for pid in kids if _pid_alive(pid, by_pid[pid]["name"])]
        for pid in live:
            _kill_pid(pid, by_pid[pid]["name"], force=False)
    else:                                              # windows are closed; end leftover background processes
        for pid in live:
            _kill_pid(pid, by_pid[pid]["name"], force=False)
    t_end = time.time() + 2.0
    while time.time() < t_end and any(_pid_alive(pid, by_pid[pid]["name"]) for pid in live):
        time.sleep(0.2)
    stubborn = [pid for pid in live if _pid_alive(pid, by_pid[pid]["name"])]
    if stubborn and force:
        for pid in stubborn:
            _kill_pid(pid, by_pid[pid]["name"], force=True)
        time.sleep(0.4)
        stubborn = [pid for pid in stubborn if _pid_alive(pid, by_pid[pid]["name"])]
    left = windows_left()
    if not stubborn and not left:
        _log_open(f"close '{query}': closed")
        return f"{'Force closed' if force else 'Closed'} {disp}."
    if left:
        return f"{disp} is still open. It didn't let go, so I stopped there."
    _log_open(f"close '{query}': {len(stubborn)} process(es) refused to end", "ERROR")
    return (f"I closed {disp}'s windows, but {len(stubborn)} background process{'es' if len(stubborn) != 1 else ''} "
            f"wouldn't end. They may need administrator rights.")


def open_explorer(target: str = "") -> bool:
    try:
        if IS_WIN:
            subprocess.Popen(["explorer.exe", *([target] if target else [])], creationflags=NO_WINDOW)
        elif IS_MAC:
            subprocess.Popen(["open", "-a", "Finder"])
        else:
            subprocess.Popen(["xdg-open", str(Path.home())])
        return True
    except Exception:
        return False


POLITE_HEAD_RE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+)?(?:(?:(?:can|could|would|will)\s+you\s+|i\s+(?:want|need|would\s+like)"
                            r"\s+(?:you\s+)?to\s+|please\s+|go\s+ahead\s+and\s+|just\s+)(?:please\s+)?)+", re.I)
POLITE_TAIL_RE = re.compile(r"(?:\s*,)?\s+(?:please|for me|right now|now|thanks|thank you)$", re.I)


def _strip_polite(low: str) -> str:
    """'can you please open chrome for me' -> 'open chrome'"""
    s = POLITE_HEAD_RE.sub("", low.strip()).strip()
    while True:
        t = POLITE_TAIL_RE.sub("", s).strip()
        if t == s:
            return s or low.strip()
        s = t


def _clean_app_name(raw: str):
    name = raw.strip(" .,!?")
    bg = bool(BG_RE.search(name))
    name = BG_RE.sub(" ", name)
    name = re.sub(r"\b(?:and\s+)?(?:keep|run|leave|put)\s+(?:it|that)\b", " ", name)
    name = re.sub(r"\s*\bplus\s+plus\b", "++", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip(" .,!?").replace(" dot ", ".")
    name = POLITE_TAIL_RE.sub("", name).strip()
    name = re.sub(r"^(?:the|my|a|up)\s+", "", name)
    name = re.sub(r"\s+(?:app|application|program|software|folder)$", "", name).strip()
    name = re.sub(r"(?<!web)\s+browser$", "", name).strip()        # "chrome browser" -> "chrome" (but keep "web browser")
    return name, bg


def open_target(raw: str, background: bool | None = None) -> str:
    force_new = False
    if m := (re.match(r"^(?:another|a\s+second|a\s+new|new)\s+(?:window|instance|copy)\s+(?:of|for)\s+(.+)$", raw.strip(), re.I)
             or re.match(r"^another\s+(.+)$", raw.strip(), re.I)):
        raw, force_new = m.group(1), True
    name, bg = _clean_app_name(raw)
    background = bg if background is None else (bool(background) or bg)
    key = _norm_app(name)
    if not key:
        return "Which app would you like me to open?"
    parts = _split_targets(name)
    if len(parts) > 1 and APPS_INDEX.find(APP_ALIASES.get(key, name))[1] < 0.72 and key not in FOLDERS:
        return " ".join(open_target(p, background) for p in parts)     # "open chrome and notepad"
    if key in ("browser", "web browser", "internet"):
        webbrowser.open("https://www.google.com")
        return "Opening your browser."
    if key in ("file explorer", "explorer", "files", "file manager", "this pc", "my computer", "computer",
               "windows explorer", "finder"):
        return "Opening File Explorer." if open_explorer() else "I couldn't open File Explorer."
    if key == "recycle bin" and IS_WIN:
        open_explorer("shell:RecycleBinFolder")
        return "Opening the Recycle Bin."
    if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", name):
        webbrowser.open("https://" + name)
        return f"Opening {name}."
    if key in FOLDERS:
        p = FOLDERS[key]
        if p.exists():
            open_path(p)
            return f"Opening your {key} folder."

    app, score = APPS_INDEX.find(APP_ALIASES.get(key, name))
    if app and score >= 0.82:                      # clear match: it's installed, open the real app
        return start_app(app, background, force_new)
    sites = {_norm_app(k): v for k, v in SITES.items()}
    if key in sites:                               # not installed as an app -> its website
        webbrowser.open(sites[key])
        return f"Opening {name.title() if len(name) > 3 else name.upper()} in your browser."
    if key == "spotify":                           # Spotify not in the list: try its own protocol, then the web player
        try:
            before = {p.pid for p in psutil.process_iter(["name"]) if "spotify" in (p.info["name"] or "").lower()}
            os.startfile("spotify:") if IS_WIN else open_spotify()               # type: ignore[attr-defined]
            if _watch_new(["spotify"], "spotify", before, {h for h, _, _ in _win_windows()}, background, 0, 6.0)[0]:
                return "Spotify is running in the background." if background else "Opened Spotify."
        except Exception as e:
            _log_open(f"spotify protocol failed: {e!r}", "WARN")
        webbrowser.open("https://open.spotify.com")
        return "I couldn't find the Spotify app, so I opened the web player."
    if app and score >= 0.72:                      # close enough (e.g. a slightly different spelling)
        return start_app(app, background, force_new)
    cmds = [APPS.get(key), name if shutil.which(name) else None]
    kn = _known_for(key)
    if IS_WIN and kn and kn[2]:                    # Windows' own apps have a link that opens them (ms-photos:, ...)
        cmds.append(kn[2])
    for cmd in dict.fromkeys(c for c in cmds if c):
        res = _launch_cmd_and_confirm(str(cmd), name, background)     # the old quick tricks, but now verified
        if res:
            return res
    if time.time() - APPS_INDEX.last_try > 60:     # maybe you just installed it (or the first scan hadn't finished)
        APPS_INDEX.scan(force=True)
        app, score = APPS_INDEX.find(APP_ALIASES.get(key, name))
        if app and score >= 0.72:
            return start_app(app, background, force_new)
    if not APPS_INDEX.apps:
        return ("I can't read your list of apps"
                + (f" ({'; '.join(APPS_SCAN_ERRORS)[:120]})" if APPS_SCAN_ERRORS else "")
                + ". I can still open websites and the basics like Chrome or Notepad.")
    near = APPS_INDEX.suggest(name)
    _log_open(f"'{name}' not found among {len(APPS_INDEX.apps)} apps", "WARN")
    return (f"I couldn't find an app called {name}." + (f" Did you mean {' or '.join(near)}?" if near else "")
            + " Say scan my apps if you just installed it.")


def top_processes(n: int = 3) -> list[tuple[str, float]]:
    totals: dict[str, int] = collections.defaultdict(int)
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            mi = p.info["memory_info"]
            if mi and p.info["name"]:
                totals[p.info["name"]] += mi.rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:n]
    return [(name, rss / 2**30) for name, rss in top]


def system_report(low: str) -> str:
    if re.search(r"\b(gpu|graphics card|video card|graphics)\b", low) and not re.search(r"\b(ram|cpu|disk|storage|battery)\b", low):
        return alya_gpu.gpu_summary()
    only_ram = bool(re.search(r"\b(ram|memory)\b", low)) and not re.search(r"cpu|processor|system|doctor|diagnos|health", low)
    only_cpu = bool(re.search(r"\b(cpu|processor)\b", low)) and not re.search(r"ram|memory|system|doctor|diagnos|health", low)
    only_disk = bool(re.search(r"\b(disk|storage)\b", low)) and not re.search(r"system|doctor|diagnos|health", low)
    only_batt = "battery" in low
    cpu = psutil.cpu_percent(interval=0.6)
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(Path.home().anchor or "/")
    batt = psutil.sensors_battery()
    top = top_processes(3)

    ram_s = f"RAM is at {vm.percent:.0f} percent, {vm.used / 2**30:.1f} of {vm.total / 2**30:.1f} gigabytes."
    cpu_s = f"CPU is at {cpu:.0f} percent."
    disk_s = f"Your disk is {disk.percent:.0f} percent full."
    batt_s = (f"Battery is at {batt.percent:.0f} percent, {'charging' if batt.power_plugged else 'on battery'}."
              if batt else "No battery detected.")
    if only_ram:
        parts = [ram_s]
    elif only_cpu:
        parts = [cpu_s]
    elif only_disk:
        parts = [disk_s]
    elif only_batt:
        parts = [batt_s]
    else:
        parts = [cpu_s, ram_s, disk_s] + ([batt_s] if batt else [])
        if top:
            parts.append(f"Heaviest app: {top[0][0].replace('.exe', '')} at {top[0][1]:.1f} gigabytes.")
        warns = []
        if vm.percent >= 85 and top:
            warns.append(f"Memory is tight; closing {top[0][0].replace('.exe', '')} would help.")
        if cpu >= 85:
            warns.append("The CPU is heavily loaded.")
        if disk.percent >= 90:
            warns.append("The disk is nearly full.")
        if batt and not batt.power_plugged and batt.percent < 20:
            warns.append("Battery is low, plug in soon.")
        parts.append(" ".join(warns) if warns else "Everything looks healthy.")
    return " ".join(parts)


# ═════════════════════════════════════════════════════════════════════════════
#  PC CONTROL TOOLS  (what Alya can actually DO)
# ═════════════════════════════════════════════════════════════════════════════
YES = {"yes", "yeah", "yep", "yup", "confirm", "do it", "go ahead", "sure", "proceed", "yes please", "okay do it"}
NO = {"no", "nope", "cancel", "don't", "do not", "never mind", "stop", "abort", "no thanks"}
GENERIC_MUSIC = {"music", "some music", "a song", "something", "songs", "a track", "the music"}
RISKY = set(alya_security.CONFIRM_TOOLS)            # always ask "yes/no" first
PROTECTED_PROCS = ("system", "explorer", "winlogon", "csrss", "svchost", "wininit", "services", "lsass",
                   "python", "pythonw", "ollama", "dwm", "finder", "launchd", "systemd")
COMMAND_RE = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+|would you\s+)?(?:open|launch|start|close|quit|play|pause|resume|skip|"
    r"set|turn|increase|decrease|raise|lower|mute|unmute|create|make|new|delete|remove|move|rename|copy|find|"
    r"locate|search|run|execute|lock|restart|shut(?:\s?down)?|power|minimi[sz]e|maximi[sz]e|switch|show|read|write|type|click|"
    r"press|take|remind|bring|put|go to|list|save|download|check|kill)\b", re.I)


ACTION_ANYWHERE_RE = re.compile(
    r"\b(open|launch|start|run|play|pause|close|quit|exit|mute|unmute|volume|brightness|turn (?:on|off|up|down)|switch|"
    r"type|search|find|go to|screenshot|remind|timer|lock|shut ?down|restart|minimi[sz]e|maximi[sz]e|bring up|get me)\b", re.I)
ACTION_HINT_RE = re.compile(
    r"\b(spotify|youtube|volume|brightness|folder|file|window|tab|clipboard|timer|remind|music|song|"
    r"listen|want to hear|put on|turn (?:on|off|up|down))\b", re.I)


def open_spotify() -> bool:
    try:
        app, score = APPS_INDEX.find("spotify")
        if app and score >= 0.88:
            return APPS_INDEX.launch(app)
        if IS_WIN:
            os.startfile("spotify:")                                    # type: ignore[attr-defined]
            return True
        if IS_MAC:
            subprocess.Popen(["open", "-a", "Spotify"])
            return True
        return launch_app("spotify")
    except Exception:
        return launch_app("spotify")


def parse_play(low: str):
    """'open spotify and search X and play it' / 'play X on youtube' -> (query, service) or None."""
    m = re.match(r"^(?:please\s+)?(?:(?:open|launch|start)\s+(spotify|youtube)\s*(?:and|then)?\s*)?"
                 r"(play|search(?:\s+for)?|find)\s+(.+)$", low)
    if not m:
        return None
    svc, verb, rest = m.group(1), m.group(2), m.group(3)
    for _ in range(2):
        rest = re.sub(r"\s+(?:and|then)\s+(?:play|start|run)(?:\s+(?:it|that|the song|the music))?$", "", rest)
        m2 = re.search(r"\s+(?:on|in|using|with)\s+(spotify|youtube)$", rest)
        if m2:
            svc, rest = svc or m2.group(1), rest[:m2.start()]
    rest = re.sub(r"^(?:the\s+)?(?:song|music|track|songs|playlist)\s+", "", rest).strip(" ,.")
    if not rest or (not verb.startswith("play") and not svc):
        return None
    return rest, (svc or "")


def resolve_path(p: str) -> Path:
    p = p.strip().strip("\"'")
    key = re.sub(r"\s+folder$", "", p.lower())
    if key in FOLDERS:
        return FOLDERS[key]
    path = Path(p).expanduser()
    if path.is_absolute():
        return path
    for base in (WORKDIR, *FOLDERS.values()):
        if (base / p).exists():
            return base / p
    return WORKDIR / p


def _to_minutes(n: str, unit: str) -> float:
    n = float(n)
    return n / 60 if unit.startswith("sec") else n * 60 if unit.startswith(("hour", "hr")) else n


_PROVIDER_RUNTIME: dict = {}


def _provider_manager():
    """The shared provider manager, built once. None if it cannot be built (the Groq path is used then)."""
    if "manager" not in _PROVIDER_RUNTIME:
        manager = None
        try:
            import alya_brain_bridge
            manager, problem = alya_brain_bridge.build_runtime(GROQ_CHAT_MODELS[0])
            if problem:
                _log(f"[providers] {problem}")
        except Exception as e:
            _log(f"[providers] could not start: {e}")
        _PROVIDER_RUNTIME["manager"] = manager
    return _PROVIDER_RUNTIME["manager"]


class ThinkStripper:
    """Removes <think>...</think> blocks some models stream, so they are never shown or spoken."""
    def __init__(self):
        self.buf, self.inside = "", False

    def feed(self, s: str) -> str:
        self.buf += s
        out = ""
        while True:
            if self.inside:
                i = self.buf.find("</think>")
                if i < 0:
                    self.buf = self.buf[-8:]
                    return out
                self.buf, self.inside = self.buf[i + 8:], False
            else:
                i = self.buf.find("<think>")
                if i < 0:
                    if len(self.buf) > 7:
                        out, self.buf = out + self.buf[:-7], self.buf[-7:]
                    return out
                out, self.buf, self.inside = out + self.buf[:i], self.buf[i + 7:], True

    def flush(self) -> str:
        out = "" if self.inside else self.buf
        self.buf = ""
        return out


DEFAULT_ROLES = {
    "Default": "",
    "Historian": "Answer as a thoughtful historian: give context, dates and cause and effect in plain spoken language.",
    "Storyteller": "Answer as a gifted storyteller: vivid and warm, with a clear beginning, middle and end.",
    "Data Scientist": "Answer as a practical data scientist: precise and structured, state assumptions and next steps.",
}
ROLES_FILE = Path.home() / ".alya_roles.json"


def load_custom_roles() -> dict:
    try:
        d = json.loads(ROLES_FILE.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_custom_roles(roles: dict):
    try:
        custom = {k: v for k, v in roles.items() if k not in DEFAULT_ROLES}
        ROLES_FILE.write_text(json.dumps(custom, indent=1), encoding="utf-8")
    except Exception as e:
        _log(f"[roles] {e}")


_MEMORY: MemoryStore | None = None
_MEMORY_LOCK = threading.Lock()


def memory() -> MemoryStore:
    """The one shared memory store (a SQLite file in %APPDATA%\\Alya)."""
    global _MEMORY
    with _MEMORY_LOCK:
        if _MEMORY is None:
            _MEMORY = MemoryStore()
    return _MEMORY


def _human_minutes(m: float) -> str:
    if m >= 1440:
        d = m / 1440
        return f"{d:g} day{'s' if d != 1 else ''}"
    if m >= 60:
        h = m / 60
        return f"{h:g} hour{'s' if h != 1 else ''}"
    return f"{m:g} minute{'s' if m != 1 else ''}"


def memory_block(text: str) -> str:
    """Memories relevant to this question, for the model's instructions. Never raises."""
    try:
        return memory().context_block(text)
    except Exception as e:
        _log("[memory] could not load memories for this question:", e)
        return ""


def language_instruction() -> str:
    """How the reply should be written. The user's chosen language wins over automatic detection."""
    base = ("Reply in the language the user is speaking: English, Urdu, or Roman Urdu. If they mix languages, "
            "reply in the same mix. Keep application and file names exactly as spoken.")
    try:
        chosen = memory().get_pref("language", "auto")
    except Exception:
        chosen = "auto"
    names = {"en": "English", "ur": "Urdu", "roman-ur": "Roman Urdu"}
    if chosen in names:
        return f"The user has chosen {names[chosen]} for replies. " + base
    return base


def protected_roots() -> list:
    """Places file operations must never touch: Windows, program folders, and Alya's own folders."""
    return [Path(os.environ.get("SystemRoot", "C:\\Windows")),
            Path(os.environ.get("ProgramFiles", "C:\\Program Files")),
            Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")),
            Path(os.environ.get("ProgramData", "C:\\ProgramData")),
            Path(__file__).resolve().parent,
            data_dir(),
            Path.home() / "AppData"]


class Tools:
    """Every PC action lives here as t_<name>(...). Used by regex routing AND the LLM agent."""

    def __init__(self, app: "AlyaApp"):
        self.app = app
        self._sp = None

    # ---- dispatch -------------------------------------------------------------
    def call(self, name: str, args: dict) -> str:
        fn = getattr(self, "t_" + name, None)
        _log("[tool]", name)
        if fn is None:
            return f"I don't know how to {name.replace('_', ' ')}."
        params = inspect.signature(fn).parameters
        try:
            return fn(**{k: v for k, v in (args or {}).items() if k in params}) or ""
        except subprocess.TimeoutExpired:
            return "That took too long, so I stopped it."
        except TypeError as e:
            _log(f"[tool:{name}] {e}")
            return "I didn't catch all the details for that."
        except Exception as e:
            _log(f"[tool:{name}] {e!r}")
            return f"That failed: {e}"

    def needs_confirm(self, name: str, args: dict) -> bool:
        if name == "close_all":
            return True
        if name == "system_power":
            return str(args.get("action", "")).lower() in ("restart", "shutdown")
        if name == "forget_memory":
            return True
        if name == "close_app":                        # a polite close needs no confirmation; a force close does
            return str(args.get("force", "")).strip().lower() in ("true", "1", "yes", "y")
        return name in RISKY

    def describe(self, name: str, args: dict) -> str:
        if name == "run_command":
            return f"I'm about to run a command: {str(args.get('command', ''))[:90]}"
        if name == "delete_path":
            return f"I'm about to move {args.get('path', 'that')} to the trash"
        if name == "move_path":
            return f"I'm about to move {args.get('src', 'that')} to {args.get('dst', 'there')}"
        if name == "system_power":
            return f"I'm about to {args.get('action', 'power off')} the computer"
        if name == "update_memory":
            return f"I'm about to change my memory of {args.get('query', 'that')} to: {args.get('new_text', '')}"
        if name == "forget_memory":
            return f"I'm about to forget '{args.get('query', 'that')}' from my memory"
        if name == "close_app":
            return f"I'm about to force close {args.get('name', 'that app')}. Anything unsaved in it will be lost"
        return f"I'm about to {name.replace('_', ' ')}"

    # ---- deterministic voice routes (fast, works even with tiny models) ------------
    def route(self, low: str, raw: str):
        if alya_plan.is_close_all_request(low):
            return "close_all", {}                       # first: 'close all apps' must never be read as an app name
        switched = alya_routes.switch_apps_route(low)
        if switched is not None:
            return switched
        if re.search(r"\b(refresh|rebuild|update) (?:my )?file index\b|\bindex my (?:files|pc|computer)\b", low):
            return "index_refresh", {}
        if re.search(r"\bfile index (?:status|progress)\b|\bhow far is (?:the )?(?:file )?index\b", low):
            return "index_status", {}
        if alya_fsquery.is_file_request(low):
            return "find_file", {"name": raw}
        drive = alya_plan.drive_intent(low)
        if drive is not None:
            return drive
        doc = alya_plan.document_intent(raw)
        if doc is not None:
            return doc
        res = alya_plan.research_intent(low, raw)
        if res is not None:
            return res
        if alya_plan.is_close_all_request(low):
            return "close_all", {}
        mem = alya_plan.memory_intent(low)
        if mem is not None:
            return mem
        rawc = raw.strip(" .!?,")
        low = _strip_polite(low)                       # "can you please close chrome for me" -> "close chrome"
        low = re.sub(r"^(?:clause|clothes)\b", "close", low)      # speech-to-text often hears "close" as "clause"
        # ---- V1.0: files and language ----
        if m := re.match(r"^(?:permanently|forever|completely)\s+(?:delete|remove)\s+(?:the\s+|my\s+)?(?:file\s+|folder\s+)?(.+)$", rawc, re.I):
            return "permanent_delete", {"path": m.group(1)}
        if m := re.match(r"^(?:delete|remove|trash|bin)\s+(?:the\s+|my\s+)?(?:file\s+|folder\s+)?(.+)$", rawc, re.I):
            return "delete_path", {"path": m.group(1)}
        if m := re.match(r"^(?:alya[,\s]+)?(?:use|speak|switch to|talk in)\s+(english|urdu|roman urdu|auto(?:matic)?)(?:\s+(?:language|please))?$", low):
            return "set_language", {"language": m.group(1)}
        if m := re.match(r"^(?:set\s+)?(?:the\s+)?language\s+(?:to\s+)?(english|urdu|roman urdu|auto(?:matic)?)$", low):
            return "set_language", {"language": m.group(1)}
        if alya_plan.is_current_app_request(low):
            return "current_app", {}
        # ---- V9: calculator, to-dos, briefing, status, memory editing, safe checks ----
        if m := re.match(r"^(?:calculate|compute|what(?:'s| is))\s+(?P<expr>(?:\d|[\s\.\+\-\*/\(\)%\^×÷])+)$", low):
            return "calculate", {"expression": m.group("expr")}
        if m := re.match(r"^(?:calculate|compute|what(?:'s| is))\s+(?P<expr>\d+(?:\.\d+)?\s*%\s*of\s*\d+(?:\.\d+)?)$", low):
            return "calculate", {"expression": m.group("expr")}
        if m := re.match(r"^(?:add|put)\s+(.+?)\s+(?:to|on|in)\s+(?:my\s+)?(?:to-?do|todo|task)s?(?:\s+list)?$", rawc, re.I):
            return "add_todo", {"text": m.group(1)}
        if re.match(r"^(?:what(?:'s| is| are)?\s+(?:on\s+)?my\s+(?:to-?do|todo|task)s?(?:\s+list)?"
                    r"|(?:show|read|list|tell me)\s+my\s+(?:to-?do|todo|task)s?(?:\s+list)?"
                    r"|my\s+(?:to-?do|todo)s?(?:\s+list)?)$", low):
            return "list_todos", {}
        if m := re.match(r"^(?:complete|finish|mark|tick off|cross off)\s+(.+?)(?:\s+(?:off\s+)?as\s+done|\s+done|\s+complete|\s+finished)?$", low):
            return "complete_todo", {"text": m.group(1)}
        if re.match(r"^(?:daily|morning|my)\s+briefing$|^brief\s+me$|^what(?:'s| is)\s+my\s+day(?:\s+look\s+like)?$", low):
            return "daily_briefing", {}
        if re.match(r"^(?:are you online|are you offline|what mode are you in|assistant status|ai status|connection status)$", low):
            return "system_status", {}
        if m := re.match(r"^(?:update|correct)\s+(?:my\s+)?memory\s+(?:of\s+|about\s+)?(.+?)\s+(?:to|as)\s+(.+)$", rawc, re.I):
            return "update_memory", {"query": m.group(1), "new_text": m.group(2)}
        if re.match(r"^(?:show|what(?:'s| is))\s+(?:my\s+)?(?:network|ip|ip address|ipconfig)\s*(?:settings|info|details|configuration)?$", low):
            return "run_command", {"command": "ipconfig"}
        if re.match(r"^(?:show|list)\s+(?:the\s+)?(?:running\s+)?processes$", low):
            return "run_command", {"command": "tasklist"}
        if m := re.match(r"^ping\s+(\S+)$", low):
            return "run_command", {"command": "ping " + m.group(1)}
        # ---- memory, reminders, email and WhatsApp: natural phrasing, no special command word ----
        if m := re.match(r"^(?:alya[,\s]+)?(?:please\s+)?(?:remember|don'?t\s+forget|note)(?:\s+that)?\s*[:,]?\s+(.+)$",
                         rawc, re.I):
            return "remember", {"text": m.group(1)}
        if re.match(r"^(?:what\s+do\s+you\s+remember|what\s+have\s+i\s+told\s+you|list\s+(?:my\s+)?memories"
                    r"|what\s+do\s+you\s+know\s+about\s+me)$", low):
            return "list_memories", {}
        if m := re.match(r"^(?:forget|delete\s+(?:the\s+)?memory\s+of)\s+(?!everything\b|that\b)(.+)$", low):
            return "forget_memory", {"query": m.group(1)}
        if m := re.match(r"^remind\s+me\s+(?:to\s+|about\s+)?(.+?)\s+in\s+(\d+(?:\.\d+)?)\s*"
                         r"(minutes?|mins?|hours?|hrs?|days?)$", low):
            unit = m.group(3)
            scale = 1440 if unit.startswith("day") else (60 if unit.startswith(("hour", "hr")) else 1)
            return "remind_me", {"text": m.group(1), "minutes": float(m.group(2)) * scale}
        if re.match(r"^(?:check|any|read|show)\s+(?:my\s+)?(?:new\s+|unread\s+|important\s+)?"
                    r"(?:emails?|e-mails?|gmail|mail|inbox)(?:\s+(?:please|for\s+me))?$", low) \
                or re.match(r"^(?:did\s+i\s+get|have\s+i\s+got)\s+(?:any\s+)?(?:important\s+)?(?:emails?|mail)", low):
            return "check_email", {}
        if re.match(r"^(?:connect|link|sign\s+in\s+to|set\s+up)\s+(?:my\s+)?(?:gmail|google\s+mail|e-?mail)$", low):
            return "connect_gmail", {}
        if re.match(r"^is\s+gmail\s+(?:connected|set\s+up)$", low):
            return "gmail_status", {}
        if m := re.match(r"^(?:turn\s+|switch\s+)?(on|off)\s+whatsapp(?:\s+alerts?)?$|^whatsapp\s+alerts?\s+(on|off)$", low):
            return "whatsapp_alerts", {"action": m.group(1) or m.group(2)}

        # "Alya, shut down" / "quit" / "turn yourself off"  ->  closes ALYA (her name is stripped before we get here).
        # Powering off the computer needs the word pc/computer/laptop: "shut down the computer".
        if re.match(r"^(?:please\s+)?(?:(?:shut\s?down|power\s+off|turn\s+off|switch\s+off|quit|exit|go\s+away)"
                    r"(?:\s+(?:alya|yourself|you|now|please))*|(?:turn|switch|shut)\s+(?:yourself|alya|you)\s+(?:off|down))$", low):
            return "quit_alya", {}

        if re.match(r"^(?:please\s+)?(?:pause|resume|play|(?:pause|stop|resume)\s+(?:the\s+)?(?:music|song|track|spotify)"
                    r"|play\s+(?:the\s+)?music)$", low):
            return "media_control", {"action": "play" if re.match(r"^(?:please\s+)?(?:resume|play)", low) else "pause"}
        if re.match(r"^(?:please\s+)?(?:next(?:\s+(?:song|track))?|skip(?:\s+(?:this\s+)?(?:song|track))?)$", low):
            return "media_control", {"action": "next"}
        if re.match(r"^(?:please\s+)?(?:previous(?:\s+(?:song|track))?|go\s+back\s+a\s+(?:song|track)|last\s+(?:song|track))$", low):
            return "media_control", {"action": "previous"}
        if pp := parse_play(low):
            q, svc = pp
            if q in GENERIC_MUSIC:
                return "media_control", {"action": "play"}
            return "play_music", {"query": q, "service": svc}

        if m := re.match(r"^(?:set\s+)?(?:the\s+)?volume\s+(?:to\s+|at\s+)?(\d{1,3})(?:\s*(?:percent|%))?$", low):
            return "set_volume", {"level": int(m.group(1))}
        if m := re.match(r"^(?:set\s+)?(?:the\s+)?brightness\s+(?:to\s+|at\s+)?(\d{1,3})", low):
            return "set_brightness", {"level": int(m.group(1))}

        if m := re.match(r"^(?:please\s+)?close\s+(?:the\s+)?(?:.*\s)?tab(?:\s+(?:on|in|of)\s+(?:the\s+)?(.+))?$", low):
            return "close_tab", {"app": m.group(1) or ""}
        if m := re.match(r"^(?:please\s+)?(?:force[\s-]+(?:close|quit|exit|stop|kill|end)|kill|terminate|end\s+task(?:\s+on)?)"
                         r"\s+(?:the\s+)?(.+?)(?:\s+(?:app|window|application|process))?$", low):
            if m.group(1) in ("alya", "yourself", "you"):
                return None
            return "close_app", {"name": m.group(1), "force": True}
        if m := re.match(r"^(?:please\s+)?(?:close|quit|exit)\s+(?:the\s+)?(.+?)(?:\s+(?:app|window|application))?$", low):
            t = m.group(1)
            if t in ("this", "it", "that", "window", "this window", "current window", "active window"):
                return "window_action", {"action": "close"}
            if t in ("tab", "this tab", "current tab"):
                return "press_keys", {"keys": "ctrl+w"}
            if t in ("alya", "yourself", "you"):
                return None
            return "close_app", {"name": t}

        if re.match(r"^(?:minimi[sz]e\s+(?:all|everything|all windows)|show\s+(?:the\s+)?desktop)$", low):
            return "window_action", {"action": "minimize_all"}
        if cw := alya_routes.window_current_route(low):
            return "window_action", cw
        if re.match(r"^minimi[sz]e(?:\s+(?:this|the|it)(?:\s+window)?)?$", low):
            return "window_action", {"action": "minimize"}
        if re.match(r"^(?:maximi[sz]e(?:\s+(?:this|the|it)(?:\s+window)?)?|full\s?screen)$", low):
            return "window_action", {"action": "maximize"}
        if re.match(r"^(?:restore|un-?minimi[sz]e)(?:\s+(?:this|the|it)(?:\s+window)?)?$", low):
            return "window_action", {"action": "restore"}
        if m := re.match(r"^(?:please\s+)?(minimi[sz]e|maximi[sz]e|restore|un-?minimi[sz]e)\s+(?:the\s+)?(.+?)(?:\s+window)?$", low):
            a = m.group(1)
            return "window_action", {"action": "minimize" if a.startswith("minim") else "maximize" if a.startswith("maxim") else "restore",
                                     "name": m.group(2)}
        if re.match(r"^(?:switch|go|jump)\s+(?:to\s+)?(?:the\s+)?(?:next|previous|last)(?:\s+(?:window|app))?$", low):
            return "press_keys", {"keys": "alt+shift+tab" if re.search(r"previous|last", low) else "alt+tab"}
        if m := re.match(r"^(?:please\s+)?(?:switch\s+(?:over\s+)?to|focus(?:\s+on)?|bring\s+up|jump\s+to|alt\s*-?\s*tab\s+to)"
                         r"\s+(?:the\s+)?(.+?)(?:\s+window)?$", low):
            return "focus_window", {"name": m.group(1)}
        if m := re.match(r"^(?:please\s+)?bring\s+(?:the\s+)?(.+?)\s+(?:window\s+)?(?:to\s+(?:the\s+)?)?(?:front|foreground|top)$", low):
            return "focus_window", {"name": m.group(1)}

        for pat in (r"^(?:set\s+(?:a\s+)?)?timer\s+(?:for\s+)?(\d+(?:\.\d+)?)\s*(sec|second|min|minute|hour|hr)s?$",
                    r"^(?:set\s+(?:a\s+)?)?(\d+(?:\.\d+)?)\s*(sec|second|min|minute|hour|hr)s?\s+timer$"):
            if m := re.match(pat, low):
                return "set_timer", {"minutes": _to_minutes(m.group(1), m.group(2))}
        if m := re.match(r"^remind\s+me\s+(?:in\s+)?(\d+(?:\.\d+)?)\s*(sec|second|min|minute|hour|hr)s?\s+to\s+(.+)$", low):
            return "set_timer", {"minutes": _to_minutes(m.group(1), m.group(2)), "label": m.group(3)}

        if m := re.match(r"^(?:run|execute)\s+(?:the\s+)?(?:terminal\s+|shell\s+|cmd\s+)?command\s+(.+)$", rawc, re.I):
            return "run_command", {"command": m.group(1)}
        if m := re.match(r"^(?:create|make|new)\s+(?:a\s+|an\s+)?(?:new\s+)?folder\s+(?:called\s+|named\s+)?(.+?)"
                         r"(?:\s+(?:on|in)\s+(?:my\s+|the\s+)?(desktop|documents|downloads))?$", rawc, re.I):
            base = FOLDERS[m.group(2).lower()] if m.group(2) else WORKDIR
            return "create_folder", {"path": str(base / m.group(1))}
        if m := re.match(r"^(?:delete|remove)\s+(?:the\s+)?(?:file|folder)\s+(.+)$", rawc, re.I):
            return "delete_path", {"path": m.group(1)}
        if m := re.match(r"^(?:find|locate)\s+(?:the\s+)?file\s+(?:called\s+|named\s+)?(.+)$", rawc, re.I):
            return "find_file", {"name": m.group(1)}
        if m := re.match(r"^(?:list|show)\s+(?:me\s+)?(?:the\s+)?(?:files|contents)\s+(?:in|of)\s+(?:my\s+)?(.+)$", rawc, re.I):
            return "list_folder", {"path": m.group(1)}

        if re.match(r"^(?:please\s+)?lock(?:\s+(?:the|my))?(?:\s+(?:pc|computer|screen|laptop))?$", low):
            return "system_power", {"action": "lock"}
        if re.match(r"^(?:please\s+)?(?:put\s+(?:the\s+|my\s+)?(?:pc|computer|laptop)\s+to\s+sleep|sleep\s+(?:the\s+|my\s+)?(?:pc|computer|laptop))$", low):
            return "system_power", {"action": "sleep"}
        if (re.search(r"\b(?:shut\s?down|power\s+off|turn\s+off|switch\s+off)\b", low)
                and re.search(r"\b(?:pc|computer|laptop|system|windows|machine)\b", low)
                and not re.search(r"\b(?:alya|yourself)\b", low) and len(low.split()) <= 10):
            return "system_power", {"action": "shutdown"}
        if re.match(r"^(?:please\s+)?(?:restart|reboot)(?:\s+(?:the\s+|my\s+)?(?:pc|computer|laptop|system))?$", low):
            return "system_power", {"action": "restart"}
        if low in ("cancel shutdown", "abort shutdown", "cancel restart"):
            return "system_power", {"action": "cancel"}

        if re.match(r"^(?:read|what(?:'s| is)\s+(?:on|in))\s+(?:my\s+|the\s+)?clipboard$", low):
            return "read_clipboard", {}
        if re.match(r"^(click|double click|right click)$", low):
            return "click", {"kind": low.split()[0] if low != "click" else "left"}
        return None

    # ---- apps / windows ----------------------------------------------------------
    def t_open_app(self, name: str, background: bool = False):
        bg = background if isinstance(background, bool) else str(background).strip().lower() in ("true", "1", "yes", "y")
        return open_target(name, background=bg)

    def t_system_report(self, query: str = ""):
        return system_report((query or "").lower())

    def t_current_app(self):
        if not IS_WIN:
            return "I can only see the active window on Windows."
        me, fg = os.getpid(), _fg_hwnd()
        cur = alya_windows.choose_active_window(fg, me, _win_windows_ex(), _LAST_EXTERNAL["hwnd"],
                                                SHELL_CLASSES, {_console_hwnd()})
        if cur is None:
            return "I can't tell which window is active right now."
        try:
            exe = psutil.Process(cur["pid"]).name()
        except Exception:
            exe = ""
        return f"You're using {cur['title'][:80]}" + (f" ({exe})" if exe else "") + "."

    def t_list_drives(self):
        rows = alya_index.discover_drives()
        if not rows:
            return "I couldn't list the drives."
        parts = []
        for d in rows:
            if d.get("total_bytes"):
                parts.append(f"{d['path']} ({d['type']}): {d['free_bytes'] / 1e9:.1f} GB free of {d['total_bytes'] / 1e9:.1f} GB")
            else:
                parts.append(f"{d['path']} ({d['type']})")
        return "Drives: " + "; ".join(parts) + "."

    def t_disk_space(self, drive: str = ""):
        import shutil
        letter = (drive or "").strip().rstrip(":\\/").upper()
        if len(letter) != 1 or not letter.isalpha():
            return "Tell me a drive letter, such as E."
        path = letter + ":\\" if os.name == "nt" else "/"
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            return f"There is no drive {letter}: that I can read."
        return f"Drive {letter}: {usage.free / 1e9:.1f} GB free of {usage.total / 1e9:.1f} GB."

    def t_read_document(self, path: str = ""):
        try:
            doc = alya_docs.read_document(path)
        except (OSError, ValueError) as err:
            return str(err)
        more = " The document is longer; I showed the start." if doc["truncated"] or len(doc["text"]) > 1500 else ""
        return f"{doc['note']} {doc['text'][:1500]}{more}"

    def t_web_research(self, query: str = ""):
        key = os.environ.get("BRAVE_API_KEY", "")
        return alya_research.format_research(alya_research.research(query, brave_key=key))

    def t_quit_alya(self):
        self.app.say_local("Shutting down. Goodbye!")
        self.app.quit_soon()
        return ""

    def t_close_app(self, name: str, force: bool = False):
        if name.lower().strip() in ("alya", "yourself", "you", "the assistant", "assistant"):
            return self.t_quit_alya()
        if alya_intents.is_bulk_target(name):
            return "Say 'close all apps' and I'll ask you to confirm before closing anything."
        parts = [p for p in re.split(r"\s*(?:,|\band\b|\baur\b)\s*", name.lower()) if p.strip()]
        if any(alya_security.is_protected_name(p) for p in parts):
            return "That's part of Alya or Windows, so I won't close it."
        f = force if isinstance(force, bool) else str(force).strip().lower() in ("true", "1", "yes", "y")
        return " ".join(close_target(p, force=f) for p in _split_targets(name))

    def t_focus_window(self, name: str):
        name = name.strip()
        if IS_WIN:
            return focus_target(name)[1]
        if IS_MAC:
            subprocess.run(["osascript", "-e", f'tell application "{name.replace(chr(34), "")}" to activate'])
            return f"Switching to {name}."
        try:
            import pygetwindow as gw
        except ImportError:
            return "Install pygetwindow so I can switch windows."
        wins = [w for w in gw.getAllWindows() if w.title.strip() and name.lower() in w.title.lower()]
        if not wins:
            return f"I can't find a window for {name}."
        w = wins[0]
        try:
            if w.isMinimized:
                w.restore()
            w.activate()
        except Exception:
            pyautogui.press("alt")           # Windows sometimes needs a nudge before it lets us focus
            try:
                w.activate()
            except Exception:
                pass
        return f"Switching to {name}."

    def t_close_tab(self, app: str = ""):
        if app:
            if IS_WIN:
                ok, msg = focus_target(app)
                if not ok:                       # don't send Ctrl+W to whatever happens to be in front
                    return msg
            else:
                self.t_focus_window(app)
            time.sleep(0.6)
        pyautogui.hotkey("command" if IS_MAC else "ctrl", "w")
        return ""

    def t_window_action(self, action: str, name: str = ""):
        action = action.lower()
        if IS_WIN:
            if action == "minimize_all":
                pyautogui.hotkey("win", "d")
                return ""
            if action == "restore" and name.strip().lower() in {"all", "everything", "all windows", "all apps", "all applications"}:
                return restore_all_windows()
            act = ("minimize" if action.startswith("min") else "maximize" if action.startswith("max")
                   else "close" if action == "close" else "restore")
            return window_op_target(act, name) if name else active_window_op(act)
        if name:
            try:
                import pygetwindow as gw
            except ImportError:
                return "Install pygetwindow so I can control windows."
            wins = [w for w in gw.getAllWindows() if w.title.strip() and name.lower() in w.title.lower()]
            if not wins:
                return f"I can't find a window for {name}."
            w = wins[0]
            try:
                if action.startswith("min"):
                    w.minimize()
                elif action.startswith("max"):
                    if w.isMinimized:
                        w.restore()
                    w.maximize()
                elif action == "close":
                    w.close()
            except Exception:
                return f"I couldn't do that to {name}."
            return ""
        if action == "minimize_all":
            pyautogui.hotkey("fn", "f11")
            return ""
        if action == "close":
            pyautogui.hotkey("command", "w") if IS_MAC else pyautogui.hotkey("alt", "f4")
            return ""
        try:
            import pygetwindow as gw
            w = gw.getActiveWindow()
            (w.minimize if action == "minimize" else w.maximize)()
        except Exception:
            return "Window control needs pygetwindow on this system."
        return ""

    # ---- music -------------------------------------------------------------------
    def t_play_music(self, query: str, service: str = ""):
        svc = (service or PLAY_DEFAULT).lower()
        return self._play_youtube(query) if "you" in svc else self._play_spotify(query)

    def t_media_control(self, action: str):
        key = {"play": "playpause", "pause": "playpause", "resume": "playpause", "toggle": "playpause",
               "next": "nexttrack", "skip": "nexttrack", "previous": "prevtrack", "back": "prevtrack"}.get(action.lower())
        if not key:
            return "I can play, pause, skip, or go back."
        pyautogui.press(key)
        return ""

    def _spotify_api(self):
        if self._sp is not None:
            return self._sp
        if not (SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET):
            return None
        import spotipy
        from spotipy.oauth2 import SpotifyOAuth
        self._sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
            client_id=SPOTIFY_CLIENT_ID, client_secret=SPOTIFY_CLIENT_SECRET, redirect_uri=SPOTIFY_REDIRECT,
            scope="user-modify-playback-state user-read-playback-state",
            cache_path=str(Path.home() / ".alya_spotify_cache")))
        return self._sp

    def _spotify_device(self, sp):
        for attempt in range(14):
            devs = sp.devices().get("devices", [])
            if devs:
                return ([d for d in devs if d.get("is_active")] or devs)[0]["id"]
            if attempt == 0:
                open_spotify()
            time.sleep(1)
        return None

    def _play_spotify(self, q: str):
        try:
            sp = self._spotify_api()
        except ImportError:
            sp = None
            self.app.notify("Tip: run setup.bat again to add Spotify support.")
        if sp:
            try:
                items = sp.search(q=q, type="track", limit=1)["tracks"]["items"]
                if not items:
                    return f"I couldn't find {q} on Spotify."
                tr = items[0]
                dev = self._spotify_device(sp)
                if dev is None:
                    return "I opened Spotify but it has no playback device yet. Press play once, then ask again."
                sp.start_playback(device_id=dev, uris=[tr["uri"]])
                return f"Playing {tr['name']} by {tr['artists'][0]['name']}."
            except Exception as e:
                _log(f"[spotify] {e}")
                if "premium" not in str(e).lower():
                    return "Spotify gave me an error. Details are in the console."
        # No API credentials (or free account): open the search inside the desktop app.
        uri = "spotify:search:" + quote(q)
        try:
            if IS_WIN:
                os.startfile(uri)                                        # type: ignore[attr-defined]
            else:
                subprocess.Popen(["open" if IS_MAC else "xdg-open", uri])
        except Exception:
            webbrowser.open("https://open.spotify.com/search/" + quote(q))
        return (f"I opened Spotify and searched for {q}. Spotify only lets me auto-play with a Premium account "
                f"and API keys. Say play {q} on YouTube for instant playback.")

    def _play_youtube(self, q: str):
        try:
            from yt_dlp import YoutubeDL
            with YoutubeDL({"quiet": True, "skip_download": True, "extract_flat": True, "noplaylist": True}) as y:
                info = y.extract_info(f"ytsearch1:{q}", download=False)
            e = (info.get("entries") or [None])[0]
            if e:
                webbrowser.open(e.get("url") or f"https://www.youtube.com/watch?v={e['id']}")
                return f"Playing {e.get('title', q)} on YouTube."
        except ImportError:
            pass
        except Exception as ex:
            _log(f"[youtube] {ex}")
        webbrowser.open("https://www.youtube.com/results?search_query=" + quote(q))
        return f"I opened YouTube results for {q}. Install yt-dlp and I'll play the first result automatically."

    # ---- sound / screen / power ----------------------------------------------------
    def t_set_volume(self, level):
        level = max(0, min(100, int(float(level))))
        if IS_WIN:
            try:
                from pycaw.pycaw import AudioUtilities
                AudioUtilities.GetSpeakers().EndpointVolume.SetMasterVolumeLevelScalar(level / 100, None)
                return f"Volume {level} percent."
            except Exception:
                pass
        elif IS_MAC:
            subprocess.run(["osascript", "-e", f"set volume output volume {level}"])
            return f"Volume {level} percent."
        else:
            subprocess.run(["amixer", "-D", "pulse", "sset", "Master", f"{level}%"], capture_output=True)
            return f"Volume {level} percent."
        pyautogui.press("volumedown", presses=50, interval=0.004)
        pyautogui.press("volumeup", presses=round(level / 2), interval=0.004)
        return f"Volume about {level} percent."

    def t_set_brightness(self, level):
        try:
            import screen_brightness_control as sbc
            sbc.set_brightness(max(0, min(100, int(float(level)))))
            return f"Brightness {int(float(level))} percent."
        except ImportError:
            return "Install screen-brightness-control so I can change brightness."

    def t_system_power(self, action: str):
        a = action.lower()
        if a == "lock":
            cmd = (["rundll32.exe", "user32.dll,LockWorkStation"] if IS_WIN else
                   ["pmset", "displaysleepnow"] if IS_MAC else ["loginctl", "lock-session"])
        elif a == "sleep":
            cmd = (["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"] if IS_WIN else
                   ["pmset", "sleepnow"] if IS_MAC else ["systemctl", "suspend"])
        elif a in ("restart", "shutdown"):
            if IS_WIN:      # /t 0 = no "you're about to be signed out" countdown; /hybrid = same as Start-menu Shut down
                cmd = ["shutdown", "/r", "/t", "0"] if a == "restart" else ["shutdown", "/s", "/hybrid", "/t", "0"]
            elif IS_MAC:
                cmd = ["osascript", "-e", f'tell app "System Events" to {"restart" if a == "restart" else "shut down"}']
            else:
                cmd = ["systemctl", "reboot" if a == "restart" else "poweroff"]
        elif a == "cancel" and IS_WIN:
            cmd = ["shutdown", "/a"]
        else:
            return "I can lock, sleep, restart, or shut down."
        if a in ("restart", "shutdown"):          # tiny delay so she can say goodbye first
            threading.Timer(2.5, lambda: subprocess.Popen(cmd)).start()
            return "Okay, restarting now." if a == "restart" else "Okay, shutting down. Goodbye."
        subprocess.Popen(cmd)
        return {"lock": "Locking.", "sleep": "Going to sleep.", "cancel": "Cancelled."}.get(a, "Okay.")

    # ---- web ------------------------------------------------------------------------
    def t_web_search(self, query: str):
        webbrowser.open("https://www.google.com/search?q=" + quote(query))
        return f"Searching for {query}."

    def t_open_website(self, url: str):
        webbrowser.open(url if re.match(r"^\w+://", url) else "https://" + url)
        return "Opening it."

    # ---- files + shell ------------------------------------------------------------------
    def t_run_command(self, command: str):
        """Only the fixed, allowlisted checks in alya_security run here. Arbitrary commands are refused."""
        try:
            name, args = alya_security.parse(command)
            output = alya_security.run(name, args)
        except (alya_security.CommandRefused, alya_security.CommandError) as e:
            return str(e)
        self.app.notify(f"{name.replace('_', ' ')}:\n{output}")
        return "Done. The result is in the chat."

    def t_list_folder(self, path: str):
        p = resolve_path(path)
        if not p.is_dir():
            return f"I can't find the folder {path}."
        items = sorted(p.iterdir(), key=lambda x: x.name.lower())
        self.app.notify(f"{p}\n" + "\n".join(("[dir] " if i.is_dir() else "      ") + i.name for i in items[:60]))
        names = ", ".join(i.name for i in items[:6])
        return f"{p.name} has {len(items)} items." + (f" The first few are {names}." if items else "")

    def t_find_file(self, name: str):
        return alya_index.answer_find(name)

    def t_index_refresh(self):
        return alya_index.start_background()

    def t_index_status(self):
        return alya_index.status_text()

    def t_create_folder(self, path: str):
        p = resolve_path(path)
        p.mkdir(parents=True, exist_ok=True)
        return f"Created the folder {p.name}."

    def t_write_file(self, path: str, content: str = ""):
        p = resolve_path(path)
        n = 1
        while p.exists():                                                 # never overwrite
            p, n = p.with_name(f"{Path(path).stem}_{n}{Path(path).suffix}"), n + 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Created {p.name} in {p.parent.name}."

    def t_delete_path(self, path: str):
        if alya_files.is_broad(path):
            return ("I won't delete several files from a description. Name one file or folder at a time, "
                    "and I'll move it to the Recycle Bin.")
        p = resolve_path(path)
        if not p.exists():
            return f"I can't find {path}. Nothing was deleted."
        try:
            return alya_files.move_to_recycle(p, home=Path.home(), protected=protected_roots())
        except alya_files.PathRefused as e:
            return str(e)
        except OSError as e:
            return f"I couldn't move {p.name}: {e}. I haven't confirmed that it was deleted."

    def t_permanent_delete(self, path: str):
        if alya_files.is_broad(path):
            return "I won't permanently delete several files from a description. Name one file or folder."
        p = resolve_path(path)
        if not p.exists():
            return f"I can't find {path}. Nothing was deleted."
        try:
            return alya_files.permanent_delete(p, home=Path.home(), protected=protected_roots())
        except alya_files.PathRefused as e:
            return str(e)
        except OSError as e:
            return f"I couldn't delete {p.name}: {e}. It may still be there."

    def t_volume_step(self, direction: str):
        key = "volumeup" if str(direction).lower().startswith("up") else "volumedown"
        try:
            pyautogui.press(key, presses=5)
        except Exception as e:
            return f"I couldn't change the volume: {e}"
        return "Volume up." if key == "volumeup" else "Volume down."

    def t_set_language(self, language: str) -> str:
        code = alya_intents.LANGUAGE_NAMES.get(str(language or "").strip().lower())
        if not code:
            return "I can reply in English, Urdu, Roman Urdu, or automatic."
        memory().set_pref("language", code)
        names = {"en": "English", "ur": "Urdu", "roman-ur": "Roman Urdu", "auto": "automatic"}
        return f"Okay, I'll reply in {names[code]}."

    def t_move_path(self, src: str, dst: str):
        s, d = resolve_path(src), resolve_path(dst)
        if not s.exists():
            return f"I can't find {src}."
        if d.is_file():
            return "That destination file already exists, so I didn't overwrite it."
        shutil.move(str(s), str(d))
        return f"Moved {s.name}."

    def t_read_clipboard(self):
        cmd = (["powershell", "-command", "Get-Clipboard"] if IS_WIN else ["pbpaste"] if IS_MAC
               else ["xclip", "-selection", "clipboard", "-o"])
        text = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
        if not text:
            return "Your clipboard is empty."
        self.app.notify("Clipboard:\n" + text[:1500])
        return text[:300]

    # ---- keyboard / mouse -------------------------------------------------------------------
    def t_type_text(self, text: str):
        refusal = _keyboard_refusal_for_text()
        if refusal:
            return refusal
        time.sleep(0.8)
        fg = _fg_hwnd()
        before = alya_winprobe.edit_text(fg)
        if before is None:
            type_text(text)
            return "I typed it, but this window doesn't let me read its text, so I can't confirm it arrived."
        out = alya_verify.perform_checked(
            lambda: type_text(text),
            lambda: (alya_verify.typed_text_arrived(before, alya_winprobe.edit_text(fg) or "", text), ""),
            attempts=1, timeout=2.0)                 # typing is never repeated: a retry would duplicate the text
        return "" if out.verified else "I typed it, but I couldn't confirm the text arrived in the window."

    def t_press_keys(self, keys: str):
        refusal = _keyboard_refusal_for_keys(keys)
        if refusal:
            return refusal
        alias = {"control": "ctrl", "windows": "win", "window": "win", "escape": "esc", "return": "enter",
                 "cmd": "command", "super": "win"}
        parts = [alias.get(p, p) for p in re.split(r"[\s+]+", keys.lower()) if p and p != "plus"]
        if not parts or any(p not in pyautogui.KEYBOARD_KEYS for p in parts):
            return "I don't know that key combination."
        pyautogui.hotkey(*parts) if len(parts) > 1 else pyautogui.press(parts[0])
        return ""

    def t_click(self, kind: str = "left"):
        k = kind.lower()
        pyautogui.doubleClick() if "double" in k else pyautogui.rightClick() if "right" in k else pyautogui.click()
        return ""

    # ---- timers ----------------------------------------------------------------------------------
    def t_set_timer(self, minutes, label: str = ""):
        mins = float(minutes)

        def fire():
            self.app.say_local(f"Reminder: {label}." if label else "Time's up!")
        t = threading.Timer(mins * 60, fire)
        t.daemon = True
        t.start()
        pretty = f"{mins * 60:.0f} seconds" if mins < 1 else f"{mins:g} minute{'s' if mins != 1 else ''}"
        return f"Okay, {pretty}" + (f" for {label}." if label else ".")

    # ---- memory, reminders, email and WhatsApp -------------------------------------
    def t_remember(self, text: str) -> str:
        try:
            _id, created = memory().remember(text)
        except ValueError as e:                    # includes SensitiveDataError
            return str(e)
        return "Got it, I'll remember that." if created else "I already had that one."

    def t_recall(self, query: str) -> str:
        hits = memory().recall(query, limit=3)
        if not hits:
            return "I don't have anything saved about that."
        return "From what you've asked me to remember: " + " ".join(h["content"] for h in hits)

    def t_close_all(self):
        if not IS_WIN:
            return "Closing all windows works on Windows only."
        me = os.getpid()
        selves = _self_tree() | {me}
        wins = _win_windows_ex()
        for w in wins:
            try:
                w["exe"] = psutil.Process(w["pid"]).name().lower()
            except Exception:
                w["exe"] = ""
        targets, skipped = alya_windows.plan_close_all(wins, me, selves, SHELL_CLASSES,
                                                       alya_security.is_protected_name, {_console_hwnd()})
        if not targets:
            return alya_windows.close_all_report([], skipped)
        u = _user32()
        results = alya_windows.run_close_all(targets, _post_close, lambda h: bool(u.IsWindow(h)), time.sleep,
                                             should_stop=alya_tasks.TASKS.latest_cancelled)
        _log_open(f"close all: {[(r['exe'], r['status']) for r in results]}")
        return alya_windows.close_all_report(results, skipped)

    def t_recall_project(self) -> str:
        hit = memory().latest_of_kind("project")
        if hit:
            return f"Our project: {hit['content']}"
        return "I don't have a project saved yet. Say 'remember that I am building ...' and I will keep it."

    def t_recall_decision(self, topic: str = "") -> str:
        hits = memory().retrieve(("decided " + (topic or "")).strip(), limit=3)
        hits = [h for h in hits if h["kind"] == "decision"] or hits
        if not hits:
            return "I don't have a decision saved about that."
        return "We decided: " + " ".join(h["content"] for h in hits[:2])

    def t_remember_pc_specs(self) -> str:
        text = alya_pc_info.format_specs(alya_pc_info.collect(alya_gpu.query_gpus()[0]))
        if not text:
            return "I couldn't read your PC specifications right now."
        try:
            _id, created = memory().remember(text, kind="pc_spec")
        except ValueError as err:
            return str(err)
        return "Saved your PC specifications." if created else "Your PC specifications are already saved."

    def t_memory_status(self) -> str:
        st = memory().storage()
        ok = "ok" if memory().integrity_ok() else "NEEDS REPAIR"
        return (f"My memory uses {st['bytes'] / 1048576:.2f} MB of its {st['budget_bytes'] // 1048576} MB budget "
                f"({st['percent']}%). Database check: {ok}.")

    def t_list_memories(self) -> str:
        items = memory().list_memories(limit=5)
        if not items:
            return "I haven't been asked to remember anything yet."
        return "Here's what I've been asked to remember: " + " ".join(m["content"] for m in items)

    def t_forget_memory(self, query: str) -> str:
        hits = memory().recall(query, limit=1)
        if not hits:
            return "I couldn't find anything matching that."
        memory().forget(hits[0]["id"])
        return "Done. I've forgotten that."

    def t_remind_me(self, text: str, minutes: float = 5) -> str:
        try:
            minutes = max(0.5, float(minutes))
        except (TypeError, ValueError):
            minutes = 5.0
        memory().add_reminder(text, due=time.time() + minutes * 60)
        return f"Okay, I'll remind you to {text} in {_human_minutes(minutes)}."

    def t_check_email(self) -> str:
        try:
            items = alya_gmail.check_unread(memory(), limit=15)
        except alya_gmail.GmailError as e:
            return str(e)
        except Exception as e:
            return f"I couldn't check Gmail just now. {e}"
        if not items:
            return "You have no unread email from the last three days."
        important = [m for m in items if m["important"]]
        if not important:
            return f"You have {len(items)} unread emails, and none of them look urgent."
        head = f"{len(important)} of your {len(items)} unread emails look important. "
        body = " ".join(alya_gmail.speak_summary(m) for m in important[:3])
        more = len(important) - 3
        return head + body + (f" And {more} more." if more > 0 else "")

    def t_gmail_status(self) -> str:
        return alya_gmail.status()["message"]

    def t_connect_gmail(self) -> str:
        st = alya_gmail.status()
        if st["signed_in"]:
            return "Gmail is already connected. Say 'check my email' to see what's new."
        if not st["client_file"]:
            return st["message"]

        def finish():
            try:
                msg = alya_gmail.connect()
            except alya_gmail.GmailError as e:
                msg = str(e)
            except Exception as e:
                msg = f"The Gmail sign-in didn't finish. {e}"
            self.app.notify(msg, speak=msg)
            if alya_gmail.status()["signed_in"]:
                self.app.start_gmail_monitor()

        threading.Thread(target=finish, daemon=True, name="alya-gmail-signin").start()
        return ("I've opened the Google sign-in page in your browser. Approve read-only access there, "
                "and I'll tell you once it's done.")

    def t_whatsapp_alerts(self, action: str = "status") -> str:
        want = str(action or "status").strip().lower()
        store = memory()
        if want in ("on", "start", "enable", "turn on"):
            store.set_pref("whatsapp_alerts", True)
            self.app.start_whatsapp_watcher()
            return ("WhatsApp alerts are on. I'll tell you when a WhatsApp message arrives, using the "
                    "notifications Windows shows you.")
        if want in ("off", "stop", "disable", "turn off"):
            store.set_pref("whatsapp_alerts", False)
            return "WhatsApp alerts are off."
        return "WhatsApp alerts are on." if store.get_pref("whatsapp_alerts", False) else "WhatsApp alerts are off."


    # ---- V9: calculator, to-dos, briefing, memory editing, status ------------------------
    def t_calculate(self, expression: str) -> str:
        try:
            value = alya_assist.calculate(expression)
        except alya_assist.CalcError as e:
            return str(e)
        return f"That's {value}."

    def t_add_todo(self, text: str) -> str:
        try:
            memory().add_todo(text)
        except ValueError as e:
            return str(e)
        return f"Added to your list: {text.strip()}."

    def t_list_todos(self) -> str:
        items = memory().open_todos()
        if not items:
            return "Your to-do list is empty."
        return (f"You have {len(items)} open item{'s' if len(items) != 1 else ''}: "
                + "; ".join(i["text"] for i in items[:8]) + ".")

    def t_complete_todo(self, text: str) -> str:
        done = memory().complete_todo_matching(text)
        return f"Marked done: {done}." if done else "I couldn't find that on your list."

    def t_daily_briefing(self) -> str:
        store = memory()
        reminders = [r["text"] for r in store.open_reminders()]
        todos = [t["text"] for t in store.open_todos()]
        email_line = None
        if alya_gmail.status()["signed_in"]:
            try:
                unread = alya_gmail.check_unread(store, limit=15)
                important = [m for m in unread if m["important"]]
                if unread:
                    email_line = (f"{len(important)} important email{'s' if len(important) != 1 else ''} "
                                  f"out of {len(unread)} unread.")
                else:
                    email_line = "No unread email from the last three days."
            except Exception:
                email_line = "I couldn't check your email just now."
        return alya_assist.briefing_text(dt.datetime.now(), reminders, todos, email_line)

    def t_update_memory(self, query: str, new_text: str) -> str:
        hits = memory().recall(query, limit=1)
        if not hits:
            return "I couldn't find a memory like that to update."
        try:
            memory().update_memory(hits[0]["id"], new_text)
        except ValueError as e:
            return str(e)
        return "Updated. I'll remember it that way."

    def t_system_status(self) -> str:
        groq_ok = False
        if groq_client is not None:
            try:
                groq_client.with_options(timeout=5).models.list()
                groq_ok = True
            except Exception as e:
                _log("[status] groq check failed:", e)
        mode, message = alya_modes.choose_mode(bool(GROQ_API_KEY), groq_ok,
                                               alya_modes.ollama_model_ready(ollama, MODEL_TEXT))
        return f"Mode: {alya_modes.LABELS[mode]}. {message}"


def _spec(name: str, desc: str, params: dict | None = None, optional: tuple = ()) -> dict:
    props = {k: {"type": t, **({"description": d} if ("," in d or " or " in d) else {})}
             for k, (t, d) in (params or {}).items()}
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": [k for k in props if k not in optional]}}}


TOOL_SPECS = [
    _spec("open_app", "Open an installed application, folder, or website by name (Gemini, Claude, ChatGPT, WhatsApp, Spotify, "
          "Chrome, File Explorer ...). Set background=true to open it minimised without showing it on screen.",
          {"name": ("string", "app, folder or site name"), "background": ("boolean", "true to run it hidden in the background")},
          ("background",)),
    _spec("close_app", "Close a running application politely (it may ask to save). Set force=true only if the user says "
          "force close, kill or end task.", {"name": ("string", "app name"), "force": ("boolean", "true to force-end a stuck app")},
          ("force",)),
    _spec("play_music", "Search for a song/artist and play it.",
          {"query": ("string", "song or artist"), "service": ("string", "spotify or youtube")}, ("service",)),
    _spec("media_control", "Control media playback.", {"action": ("string", "play, pause, next or previous")}),
    _spec("set_volume", "Set system volume 0-100.", {"level": ("integer", "0 to 100")}),
    _spec("set_brightness", "Set screen brightness 0-100.", {"level": ("integer", "0 to 100")}),
    _spec("focus_window", "Bring an open window to the front.", {"name": ("string", "part of the window title")}),
    _spec("window_action", "Minimize/maximize/close the active window, or a named one.",
          {"action": ("string", "minimize, maximize, restore, close or minimize_all"), "name": ("string", "app name or part of window title")}, ("name",)),
    _spec("close_tab", "Close the current browser tab.", {"app": ("string", "browser to focus first")}, ("app",)),
    _spec("web_search", "Search Google in the browser.", {"query": ("string", "search text")}),
    _spec("open_website", "Open a URL in the browser.", {"url": ("string", "web address")}),
    _spec("run_command", "Run one of a fixed list of safe checks: ipconfig (network settings), tasklist (running "
          "processes), or ping followed by a website or IP. Arbitrary shell commands are not allowed.",
          {"command": ("string", "ipconfig, tasklist, or ping followed by a website or IP")}),
    _spec("list_folder", "List the files in a folder.", {"path": ("string", "folder name or path")}),
    _spec("find_file", "Find a file by name in the user's folders.", {"name": ("string", "file name or part of it")}),
    _spec("create_folder", "Create a new folder.", {"path": ("string", "folder name or path")}),
    _spec("write_file", "Create a new text file with content.",
          {"path": ("string", "file name or path"), "content": ("string", "file contents")}),
    _spec("delete_path", "Delete a file or folder (moved to trash, user confirms).", {"path": ("string", "file or folder")}),
    _spec("move_path", "Move or rename a file or folder (user confirms).",
          {"src": ("string", "source"), "dst": ("string", "destination")}),
    _spec("read_clipboard", "Read the clipboard text."),
    _spec("type_text", "Type text into the focused window.", {"text": ("string", "text to type")}),
    _spec("press_keys", "Press a key or shortcut such as ctrl+shift+t.", {"keys": ("string", "keys joined by +")}),
    _spec("click", "Click the mouse where it is.", {"kind": ("string", "left, double or right")}),
    _spec("set_timer", "Set a timer or reminder.",
          {"minutes": ("number", "minutes"), "label": ("string", "what to say when it ends")}, ("label",)),
    _spec("quit_alya", "Close this assistant app (Alya herself). Use for 'shut down / quit / turn yourself off'. Does NOT power off the computer."),
    _spec("system_power", "Lock, sleep, restart or power off the COMPUTER itself (only when the user clearly says pc/computer/laptop).",
          {"action": ("string", "lock, sleep, restart, shutdown or cancel")}),
    _spec("remember", "Save something the user asks you to remember. Never for passwords, card numbers or keys.",
          {"text": ("string", "the fact to remember")}),
    _spec("recall", "Look up what the user asked you to remember earlier.", {"query": ("string", "what to look for")}),
    _spec("list_memories", "Say what the user has asked you to remember."),
    _spec("forget_memory", "Forget a remembered fact the user asked you to forget (the user confirms first).",
          {"query": ("string", "the fact to forget")}),
    _spec("remind_me", "Set a reminder that is spoken aloud at the right time. Saved, so it survives restarts.",
          {"text": ("string", "what to remind the user about"), "minutes": ("number", "minutes from now")}),
    _spec("check_email", "Check the user's unread Gmail and report the important emails. Read-only."),
    _spec("connect_gmail", "Connect the user's Gmail. Opens a browser sign-in with read-only access."),
    _spec("gmail_status", "Say whether Gmail is connected."),
    _spec("whatsapp_alerts", "Turn WhatsApp message alerts on or off, or report whether they are on.",
          {"action": ("string", "on, off or status")}),
    _spec("calculate", "Work out a calculation exactly (arithmetic, percentages, square roots).",
          {"expression": ("string", "the calculation, for example 12 * (3 + 4) or 15% of 80")}),
    _spec("add_todo", "Add an item to the user's to-do list.", {"text": ("string", "the task")}),
    _spec("list_todos", "Read out the open to-do list."),
    _spec("complete_todo", "Mark a to-do item as done. Match it by words from the item.", {"text": ("string", "words from the item")}),
    _spec("daily_briefing", "Give the daily briefing: date, reminders, to-dos and important email if Gmail is connected."),
    _spec("update_memory", "Change a remembered fact the user asks you to correct (the user confirms first).",
          {"query": ("string", "words from the fact"), "new_text": ("string", "the corrected fact")}),
    _spec("system_status", "Say whether Alya is using online AI, offline local AI, or basic commands only."),
    _spec("permanent_delete", "Permanently delete a file or folder that cannot be recovered. Only inside the user's "
          "Desktop, Documents, Downloads, Pictures, Music or Videos folders. The user must confirm first.",
          {"path": ("string", "the file or folder name")}),
    _spec("volume_step", "Turn the volume up or down a step.", {"direction": ("string", "up or down")}),
    _spec("set_language", "Choose the reply language: English, Urdu, Roman Urdu, or automatic.",
          {"language": ("string", "english, urdu, roman urdu, or auto")}),
]
TOOL_NAMES = {s["function"]["name"] for s in TOOL_SPECS}
AGENT_PROMPT = (f"You are {NAME}, a voice assistant that controls the user's computer. If the user asks you to DO "
                "something on the PC, call the matching tool. If they are just chatting or asking a question, "
                "do not call any tool.")


# ═════════════════════════════════════════════════════════════════════════════
#  BRAIN THREAD  (routing + Ollama)
# ═════════════════════════════════════════════════════════════════════════════
class Brain(threading.Thread):
    def __init__(self, app: "AlyaApp"):
        super().__init__(daemon=True, name="alya-brain")
        self.app = app
        self.cmd_q: queue.Queue = queue.Queue()
        self.history: list[dict] = []
        self.tools = Tools(app)
        self.last_err = ""
        self.pending = None      # (tool, args, time) waiting for a yes/no
        try:
            self.history = [{"role": r, "content": c} for r, c in memory().recent_turns(MAX_HISTORY_TURNS * 2)]
        except Exception as e:
            _log(f"[memory] could not load chat history: {e}")

    # ---- screen -----------------------------------------------------------
    def grab_screen(self, mask: bool = True) -> Image.Image:
        """Instant screenshot. Alya's own window is painted black (no flicker, no confusion)."""
        with mss.mss() as sct:
            mon = sct.monitors[1]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if mask:
            try:
                x, y, w, h = self.app.hud.rect
                ImageDraw.Draw(img).rectangle([x - mon["left"], y - mon["top"],
                                               x - mon["left"] + w, y - mon["top"] + h], fill=(0, 0, 0))
            except Exception:
                pass
        return img

    def _sys(self, tools: bool = True, memory_text: str = "") -> str:
        role = getattr(self.app, "role_text", "")
        base = SYSTEM_PROMPT if tools else SYSTEM_PROMPT.replace(
            "You can also control the computer through tools (open apps, play music, manage files); "
            "when asked to do something on the PC, do it instead of explaining how.",
            "In this reply you have NO computer-control tools: never say or imply that you opened, closed, played, "
            "typed or changed anything. If the user wants something done on the PC, ask them to say it as a short "
            "command such as \"open Spotify\".")
        return (base + (f" Current role: {role}" if role else "")
                + (f"\n{memory_text}" if memory_text else "") + " " + language_instruction())

    def _auto_screen(self, low: str) -> bool:
        if AUTO_SCREEN == "off":
            return False
        if AUTO_SCREEN == "smart":
            return bool(SCREEN_HINT_RE.search(low))
        return not SMALLTALK_RE.match(low) and (len(low.split()) > 2 or bool(SCREEN_HINT_RE.search(low)))


    @staticmethod
    def to_jpeg(img: Image.Image) -> bytes:
        if img.width > SCREENSHOT_MAX_WIDTH:
            h = int(img.height * SCREENSHOT_MAX_WIDTH / img.width)
            img = img.resize((SCREENSHOT_MAX_WIDTH, h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=78)
        return buf.getvalue()

    # ---- main loop ----------------------------------------------------------
    def run(self):
        self.preflight()
        while not self.app.state.shutdown.is_set():
            try:
                item = self.cmd_q.get(timeout=0.2)
            except queue.Empty:
                continue
            text, attach = item if isinstance(item, tuple) else (item, None)
            st = self.app.state
            st.cancel.clear()
            st.thinking.set()
            self.app.refresh_status()
            try:
                self.handle(text, attach)
            except Exception as e:
                self.app.notify(f"Something went wrong: {e}", speak="Sorry, something went wrong.")
            finally:
                st.thinking.clear()
                self.app.refresh_status()

    def cancel_active(self):
        """'Stop': cancel running tasks, drop queued commands and silence speech. Called from the listening side at once."""
        cancelled = alya_tasks.TASKS.cancel_all("stopped by you")
        while True:
            try:
                self.cmd_q.get_nowait()
            except queue.Empty:
                break
        self.app.state.cancel.set()
        msg = ("Stopped: " + ", ".join(cancelled) + ".") if cancelled else "Nothing was running."
        self.app.notify(msg, speak="Stopped.")

    def preflight(self):
        app = self.app
        if groq_client:
            info = discover_groq_models()
            _log(f"[groq] {info}")
            app.notify("Cloud brain connected (Groq).")
            return
        if not GROQ_API_KEY or ollama is None:
            app.notify("No Groq key found. Run setup_alya.bat, or get a free key at console.groq.com.",
                       speak="I need my Groq key to think. Please run the setup file.")
            if ollama is None:
                return
        try:
            resp = ollama.list()
            models = resp["models"]
            names = []
            for m in models:
                n = getattr(m, "model", None) or (m.get("model") or m.get("name") if hasattr(m, "get") else None)
                if n:
                    names.append(n)
            missing = [m for m in {MODEL_TEXT, MODEL_VISION} if not any(n.startswith(m) for n in names)]
            if missing:
                app.notify(f"Model not found. Run:  ollama pull {missing[0]}",
                           speak=f"I can't find the {missing[0]} model. Please pull it with Ollama.")
                return
            ollama.chat(model=MODEL_VISION, messages=[{"role": "user", "content": "hi"}],
                        options={"num_predict": 1}, keep_alive=KEEP_ALIVE)    # warm-up
        except Exception:
            app.notify("Can't reach Ollama. Start it with:  ollama serve",
                       speak="I can't reach Ollama. Please start it.")

    # ---- routing ------------------------------------------------------------
    def handle(self, text: str, attach: bytes | None = None):
        interp = alya_interpret.interpret(text)
        alya_tasks.TURN.category = interp.category
        if alya_plan.is_close_all_request(text.lower()):
            alya_tasks.TURN.category = "action"          # 'exit all running applications' is an instruction
        managed = alya_flow.conversation_command(text)
        if managed is not None:
            self.say(managed)
            return
        if interp.cancel_requested and not interp.remainder.strip():
            self.cancel_active()
            return
        if interp.has_actions and interp.action_text:
            text = interp.action_text
        elif interp.cancel_requested and interp.remainder:
            text = interp.remainder
        app = self.app
        app.ui.post(app.hud.add_user, text)
        low = text.lower().strip(" .!?,")

        if self.pending is not None and self._resolve_pending(low):
            return
        if alya_intents.is_negated(low):
            app.say_local("Okay, I won't do that.")
            return
        clauses = alya_intents.understand(text)
        if len(clauses) > 1 and self._run_compound(clauses):
            return
        routed = self.tools.route(clauses[0].lower() if clauses else low, clauses[0] if clauses else text)
        _tl_mark("route_tools", hit=bool(routed))
        if routed:
            _tl_mark("tool_start", tool=routed[0])
            self.run_tool(*routed)
            _tl_mark("tool_end", tool=routed[0])
            return
        local = self.try_local(low, text)
        _tl_mark("route_local", hit=local is not None)
        if local is not None:
            app.say_local(local)
            return
        explicit = bool(VISION_RE.search(low))
        if (attach is None and AGENT_MODE and not explicit
                and (COMMAND_RE.search(low) or ACTION_HINT_RE.search(low) or ACTION_ANYWHERE_RE.search(low)) and self.try_agent(text)):
            return
        with_screen = attach is None and (explicit or self._auto_screen(low))
        if with_screen:
            app.notify("Looking at your screen for this question. The screenshot is sent to the AI service.")
        self.ask_llm(text, with_screen=with_screen, jpeg=attach)

    def _plan_clause(self, clause: str):
        """Work out the tool for one part of a compound command.

        Tools.route covers most commands. Open, close and volume steps are handled by older code paths
        that run immediately, so they are mapped here to the same tools, which lets a compound plan them first.
        """
        routed = self.tools.route(clause.lower(), clause)
        if routed is not None:
            return routed
        text = clause.strip()
        if alya_plan.is_system_status_request(text.lower()):
            return "system_report", {"query": text}
        if m := re.match(r"^(?:open|launch|start)\s+(.+)$", text, re.I):
            return "open_app", {"name": m.group(1).strip().lower()}
        if m := re.match(r"^(?:close|quit|exit)\s+(.+)$", text, re.I):
            return "close_app", {"name": m.group(1).strip().lower()}
        low = text.lower()
        if re.match(r"^(?:lower|turn down|decrease|reduce)\s+(?:the\s+)?volume$", low):
            return "volume_step", {"direction": "down"}
        if re.match(r"^(?:raise|turn up|increase)\s+(?:the\s+)?volume$", low):
            return "volume_step", {"direction": "up"}
        return None

    def _known_target(self, name: str) -> bool:
        """True if a spoken name is an installed app, a known folder, or a website. Used before a compound
        command acts, so an unclear name is reported instead of guessed. Same 0.72 threshold open_target uses."""
        raw = str(name or "").strip().lower()
        core = re.sub(r"\b(my|the|folder|app|application)\b", " ", raw).strip()
        if core in FOLDERS or re.search(r"\.(com|net|org|pk|io)\b", raw):
            return True
        key = _norm_app(core or raw)
        try:
            _, score = APPS_INDEX.find(APP_ALIASES.get(key, core or raw))
        except Exception as e:
            _log("[apps] lookup failed:", e)
            return False
        return score >= 0.72

    def _run_compound(self, clauses: list) -> bool:
        """Run "A, B and C" only when every part is understood and none needs its own confirmation.

        If anything is unclear or risky, nothing is run and the user is told which part to say again.
        """
        app = self.app
        plan = []
        for clause in clauses:
            routed = self._plan_clause(clause)
            if routed is None:
                app.say_local(f"I'm not sure what you want me to do with '{clause}'. "
                              "Nothing has been done yet. Please say that part on its own.")
                return True
            name, args = routed
            if name in ("open_app", "close_app") and not self._known_target(str(args.get("name", ""))):
                app.say_local(f"I don't know an app or folder called '{args.get('name', clause)}'. "
                              "Nothing has been done yet. Could you say its name again?")
                return True
            if alya_security.risk_of(name) == "high" or self.tools.needs_confirm(name, args):
                app.say_local(f"'{clause}' needs its own yes, so please say it on its own. "
                              "I haven't done the other parts yet either.")
                return True
            if name == "close_app" and alya_security.is_protected_name(str(args.get("name", ""))):
                app.say_local(f"'{clause}' would close part of Alya or Windows, so I won't do it. "
                              "Nothing has been done yet.")
                return True
            plan.append((clause, name, args))
        results = []
        for clause, name, args in plan:
            try:
                outcome = self.tools.call(name, args)
            except Exception as e:
                outcome = f"That failed: {e}"
            results.append(f"{clause}: {outcome}")
        app.say_local(" ".join(results))
        return True

    def try_local(self, *args, **kwargs):
        low = args[0] if args else kwargs.get("low", "")
        if not alya_tasks.TURN.allows_local(low):
            return None
        return self._try_local_inner(*args, **kwargs)

    def _try_local_inner(self, low: str, raw: str) -> str | None:
        app = self.app
        if STOP_RE.match(low):
            app.stop_speaking()
            return ""
        if re.search(r"\b(goodbye|quit alya|exit alya|shut down alya|go to sleep)\b", low):
            app.say_local("Goodbye!")
            app.quit_soon()
            return ""
        if re.search(r"\b(clear (the )?(chat|history|memory|conversation)|forget (everything|that)|new conversation)\b", low):
            self.history.clear()
            memory().clear_chat_log()
            app.ui.post(app.hud.clear_chat)
            return "Okay, starting fresh."
        if re.search(r"\bwhat(?:'s| is) the time\b|\bwhat time is it\b|\bcurrent time\b", low):
            return dt.datetime.now().strftime("It's %I:%M %p.").replace(" 0", " ")
        if re.search(r"\b(today'?s date|what day is it|what(?:'s| is) the date)\b", low):
            return dt.datetime.now().strftime("It's %A, %B %d.")
        if re.search(r"\b(take|capture|save)\b.*\bscreenshot\b", low):
            try:
                shot = self.grab_screen(mask=False)
            except Exception as e:
                return f"I could not take the screenshot: {e}"
            ok, shot_path, why = alya_screenshot.capture_and_save(shot)
            return f"Screenshot saved: {shot_path}" if ok else f"I could not save the screenshot. {why}"
        if alya_plan.is_system_status_request(low):
            return system_report(low)
        if re.search(r"\b(?:scan|rescan|refresh|reload|update)\b.*\b(?:apps?|applications|programs|software)\b", low):
            n = APPS_INDEX.scan(force=True)
            return f"Done. I can see {n} apps on this PC." if n else "I couldn't read your app list this time."
        if (re.search(r"\b(?:list|show|tell|what|which|how many)\b.*\b(?:apps?|applications|programs|software)\b", low)
                and re.search(r"\b(?:have|installed|on (?:my|this)|see|access|know|can you open|available)\b", low)):
            names = APPS_INDEX.names()
            if not names:
                start_app_scan()
                return "I'm still scanning your apps. Ask me again in a few seconds."
            app.notify(f"{len(names)} apps I can open:\n" + ", ".join(names))
            return (f"I can see {len(names)} apps on this PC, like {', '.join(names[:4])}. "
                    f"I've listed them all in the chat.")
        if m := re.match(r"^(?:open|launch|start)\s+(.+)$", _strip_polite(low)):
            return open_target(m.group(1))
        if m := re.match(r"^(?:please\s+)?(?:search(?: the web)?(?: for)?|google|look up)\s+(.+)$", low):
            webbrowser.open("https://www.google.com/search?q=" + re.sub(r"\s+", "+", m.group(1)))
            return f"Searching for {m.group(1)}."
        if m := re.match(r"^scroll (up|down)(?: a lot)?$", low):
            pyautogui.scroll(700 if m.group(1) == "up" else -700)
            return ""
        if re.match(r"^(volume up|turn it up|louder)$", low):
            pyautogui.press("volumeup", presses=5)
            return ""
        if re.match(r"^(volume down|turn it down|quieter)$", low):
            pyautogui.press("volumedown", presses=5)
            return ""
        if re.match(r"^mute (the )?(sound|volume|audio)$", low):
            pyautogui.press("volumemute")
            return ""
        if m := re.match(r"^type\s+(.+)$", raw.strip(), re.I):
            refusal = _keyboard_refusal_for_text()
            if refusal:
                return refusal
            time.sleep(0.8)
            type_text(m.group(1))
            return ""
        if m := re.match(r"^press\s+(.+)$", low):
            refusal = _keyboard_refusal_for_keys(m.group(1))
            if refusal:
                return refusal
            key = KEYS.get(m.group(1).strip())
            if key:
                pyautogui.press(key)
                return ""
        if m := re.match(r"^(copy|paste|select all|undo|save)(?: that| it| this)?$", low):
            pyautogui.hotkey(*HOTKEYS[m.group(1)])
            return ""
        if re.match(r"^(switch|next) window$", low):
            pyautogui.hotkey("command" if IS_MAC else "alt", "tab")
            return ""
        return None

    # ---- LLM ------------------------------------------------------------------
    # ---- tools + confirmation --------------------------------------------------
    def run_tool(self, name: str, args: dict):
        """Every tool call passes here: the permission for this kind of message, argument types, then a tracked task."""
        app = self.app
        if not alya_tools.permits(name, alya_tasks.TURN.category):
            app.notify("That was a question, so I won't change anything. Tell me directly if you want me to do it.",
                       speak="I won't change anything for a question. Tell me directly if you want that.")
            return
        if name in alya_tools.REGISTRY and alya_tools.validate(name, args or {}):
            problems = alya_tools.validate(name, args or {})
            app.notify("I can't run that: " + "; ".join(problems) + ".", speak="I can't run that.")
            return
        try:
            task = alya_tasks.TASKS.start(name, destructive=alya_tools.is_destructive(name))
        except alya_tasks.TaskConflict as err:
            app.notify(str(err), speak=str(err))
            return
        try:
            return self._run_tool_inner(name, args)
        finally:
            alya_tasks.TASKS.finish(task, "done")

    def _run_tool_inner(self, name: str, args: dict):
        app = self.app
        if CONFIRM_RISKY and self.tools.needs_confirm(name, args):
            self.pending = (name, args, time.monotonic())
            what = self.tools.describe(name, args)
            app.notify(f"Confirm: {what}  ->  say yes or no", speak=f"{what}. Say yes to confirm, or no to cancel.")
            return
        if EARLY_FEEDBACK:
            app.notify("Working on it.")
        app.say_local(self.tools.call(name, args))

    def _resolve_pending(self, low: str) -> bool:
        name, args, t0 = self.pending
        self.pending = None
        if time.monotonic() - t0 > 60:
            return False
        if alya_plan.is_strict_yes(low):
            self.app.say_local(self.tools.call(name, args))
            return True
        if low in NO:
            self.app.say_local("Okay, cancelled.")
            return True
        return False

    def _remember(self, user: str, reply: str):
        self.history += [{"role": "user", "content": user}, {"role": "assistant", "content": reply}]
        self.history = self.history[-MAX_HISTORY_TURNS * 2:]
        try:
            memory().log_turn("user", user)
            alya_flow.log_message("user", user)
            memory().log_turn("assistant", reply)
            alya_flow.log_message("assistant", reply)
        except Exception as e:
            _log(f"[memory] could not save chat turn: {e}")

    def _deliver(self, reply: str):
        app = self.app
        app.ui.post(app.hud.begin_assistant)
        app.ui.post(app.hud.append_assistant, reply)
        app.ui.post(app.hud.end_assistant)
        ch = SpeechChunker()
        for s in ch.feed(reply) + ch.flush():
            app.speaker.say(s)

    def try_agent(self, *args, **kwargs):
        if not alya_tasks.TURN.allows_agent():
            return False
        return self._try_agent_inner(*args, **kwargs)

    def _try_agent_inner(self, text: str) -> bool:
        """One cloud call that either runs PC actions or just answers. False = cloud unavailable."""
        if not groq_client:
            return False
        _tl_mark("agent_start")
        sysmsg = (self._sys(memory_text=memory_block(text)) + " If the user asks you to DO something on the computer, call the matching "
                  "tool(s) (several if needed) and say nothing else. NEVER say you did something (opening, closing, "
                  "shutting down...) unless you called the tool. Never answer with JSON. If they are just chatting "
                  "or asking a question, answer without tools. You CAN shut down, restart, lock or sleep the computer with the "
                  "system_power tool, so never say you lack that ability.")
        msgs = [{"role": "system", "content": sysmsg}, *self.history, {"role": "user", "content": text}]
        r = None
        for model in GROQ_CHAT_MODELS:
            try:
                r = call_with_backoff(lambda m=model: groq_client.chat.completions.create(
                    model=m, messages=msgs, tools=TOOL_SPECS, tool_choice="auto", temperature=0.3,
                    max_tokens=900, **groq_extra(m)), tries=3, base=1.5)
                break
            except Exception as e:
                self.last_err = str(e)
                _log(f"[groq:{model}] {e}")
                if not (is_retryable(e) or is_model_gone(e)):
                    break
        if r is None:
            return False
        msg = r.choices[0].message
        calls = msg.tool_calls or []
        _tl_mark("agent_response", tool_calls=len(calls))
        if calls:
            done = []
            for c in calls[:4]:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except ValueError:
                    args = {}
                if c.function.name in TOOL_NAMES:
                    _tl_mark("tool_start", tool=c.function.name)
                    self.run_tool(c.function.name, args)
                    _tl_mark("tool_end", tool=c.function.name)
                    done.append(c.function.name.replace("_", " "))
            if done:
                self._remember(text, "(did: " + ", ".join(done) + ")")
                return True
        reply = re.sub(r"<think>.*?</think>", "", msg.content or "", flags=re.S).strip()
        if not reply:
            return False
        if reply[:1] in "{[":                                  # model wrote a tool call as text
            call = self._text_tool_call(reply)
            if call:
                self.run_tool(*call)
                self._remember(text, f"(did: {call[0].replace('_', ' ')})")
                return True
            self._deliver("Sorry, I didn't understand how to do that. Could you say it another way?")
            return True
        if re.match(r"^(?:ok(?:ay)?,?\s+)?(?:shutting down|restarting|opening|closing|playing|turning|setting|locking|"
                    r"minimi[sz]ing|maxi[sz]ing|done)\b", reply, re.I) and len(reply) < 90:
            self._deliver("Sorry, I didn't catch that properly. Please say it again.")   # claimed an action, ran nothing
            return True
        self._deliver(reply)
        self._remember(text, reply)
        return True

    @staticmethod
    def _text_tool_call(reply: str):
        try:
            obj = json.loads(reply)
        except ValueError:
            return None
        if isinstance(obj, list) and obj:
            obj = obj[0]
        if not isinstance(obj, dict):
            return None
        name = str(obj.get("tool") or obj.get("name") or obj.get("action") or obj.get("function") or "")
        name = name.lower().replace(" ", "_")
        args = obj.get("arguments") or obj.get("args") or obj.get("parameters") or {
            k: v for k, v in obj.items() if k not in ("tool", "name", "action", "function")}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        alias = {"open": "open_app", "launch": "open_app", "start": "open_app", "close": "close_app",
                 "quit": "close_app", "play": "play_music", "volume": "set_volume", "search": "web_search"}
        if name not in TOOL_NAMES:
            name = alias.get(name, name)
        if name not in TOOL_NAMES or not isinstance(args, dict):
            return None
        args = dict(args)
        if "app" in args and "name" not in args:
            args["name"] = args.pop("app")
        return name, args

    def _chat_stream(self, text: str, jpeg: bytes | None):
        """Yield reply pieces: Groq cloud first (fast, free), local Ollama only as an offline backup.
        If the screenshot can't be analysed, it retries without it instead of failing."""
        if PROVIDER_LAYER and jpeg is None:
            started = False
            try:
                manager = _provider_manager()
                if manager is not None:
                    import alya_brain_bridge
                    msgs = alya_brain_bridge.to_messages(self._sys(tools=False, memory_text=memory_block(text)),
                                                         self.history, text)
                    for piece in alya_brain_bridge.stream_reply(manager, msgs, ThinkStripper()):
                        started = True
                        yield piece
                    return
            except Exception as e:
                self.last_err = str(e)
                _log(f"[providers] {e}")
                if started:
                    raise
        if groq_client:
            attempts = []
            if jpeg and GROQ_VISION_MODEL:
                import base64
                content = [{"type": "text", "text": text},
                           {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," +
                                                               base64.b64encode(jpeg).decode()}}]
                attempts.append(([GROQ_VISION_MODEL], content))
            plain = text + ("\n[The screenshot could not be analysed this time; answer without it.]" if jpeg else "")
            attempts.append((GROQ_CHAT_MODELS, plain))
            for models, content in attempts:
                msgs = [{"role": "system", "content": self._sys(tools=False, memory_text=memory_block(text))}, *self.history, {"role": "user", "content": content}]
                for model in models:
                    got, strip = False, ThinkStripper()
                    try:
                        _tl_mark("llm_request", model=model)
                        stream = call_with_backoff(lambda m=model: groq_client.chat.completions.create(
                            model=m, messages=msgs, stream=True, temperature=0.6, max_tokens=1000,
                            **groq_extra(m)), tries=3, base=1.5)
                        for chunk in stream:
                            d = chunk.choices[0].delta.content if chunk.choices else None
                            vis = strip.feed(d) if d else ""
                            if vis:
                                got = True
                                _tl_mark_once("llm_first_token")
                                yield vis
                        tail = strip.flush()
                        if tail:
                            yield tail
                            got = True
                        if got:
                            return
                    except Exception as e:
                        self.last_err = str(e)
                        _log(f"[groq:{model}] {e}")
                        if got:
                            return
                        if not (is_retryable(e) or is_model_gone(e)):
                            raise
        if ollama is None:
            raise RuntimeError(self.last_err or "no AI backend available")
        local_model = MODEL_VISION if jpeg else MODEL_TEXT
        if not alya_modes.ollama_model_ready(ollama, local_model):
            raise RuntimeError(f"offline model not installed: {local_model}")
        if time.monotonic() - getattr(self, "_local_notice_at", -1e9) > 300:
            self._local_notice_at = time.monotonic()
            self.app.notify(alya_modes.choose_mode(bool(GROQ_API_KEY), False, True)[1])
        user: dict = {"role": "user", "content": text}
        if jpeg:
            user["images"] = [jpeg]
        try:
            stream = ollama.chat(model=MODEL_VISION if jpeg else MODEL_TEXT, stream=True, keep_alive=KEEP_ALIVE,
                                 messages=[{"role": "system", "content": self._sys(tools=False, memory_text=memory_block(text))}, *self.history, user],
                                 options={"num_ctx": NUM_CTX, "temperature": 0.6})
            for part in stream:
                piece = part["message"]["content"]
                if piece:
                    yield piece
        except Exception as e2:
            raise RuntimeError(self.last_err or str(e2))


    def ask_llm(self, text: str, with_screen: bool, jpeg: bytes | None = None):
        app, st = self.app, self.app.state
        if with_screen and jpeg is None:
            try:
                jpeg = self.to_jpeg(self.grab_screen())
            except Exception as e:
                _log(f"[screen] {e}")
        app.ui.post(app.hud.begin_assistant)
        chunker, full = SpeechChunker(), []
        try:
            for piece in self._chat_stream(text, jpeg):
                if st.cancel.is_set() or st.shutdown.is_set():
                    break
                if not full:
                    _tl_mark("llm_first_token")
                full.append(piece)
                app.ui.post(app.hud.append_assistant, piece)
                for sentence in chunker.feed(piece):
                    _tl_mark("sentence_ready", chars=len(sentence))
                    app.speaker.say(sentence)
            if not st.cancel.is_set():
                for sentence in chunker.flush():
                    app.speaker.say(sentence)
        except Exception as e:
            m = str(e).lower()
            if "offline model" in m:
                say = "My offline model isn't installed yet, so I can't answer right now. Please install it with Ollama."
            elif "screen reading" in m:
                say = "I can't read the screen right now, but everything else works."
            elif "429" in m or "rate" in m or "limit" in m:
                say = "I've hit my free usage limit. Give me a minute and ask again."
            elif "401" in m or "api key" in m or "invalid" in m:
                say = "My Groq key was rejected. Please check the key."
            else:
                say = "I couldn't reach my brain. The black window shows why."
            app.notify(f"AI unavailable: {str(e)[:300]}", speak=say)
        finally:
            app.ui.post(app.hud.end_assistant)
        reply = "".join(full).strip()
        if reply:
            self._remember(text + (" [screenshot attached]" if jpeg is not None else ""), reply)


# ═════════════════════════════════════════════════════════════════════════════
#  CUSTOMTKINTER HUD
# ═════════════════════════════════════════════════════════════════════════════
# ═════════════════════════════════════════════════════════════════════════════
#  ORB INTERFACE
# ═════════════════════════════════════════════════════════════════════════════
ORB_BG, ORB_PANEL, ORB_FIELD = "#f3f0ff", "#ffffff", "#e9e4ff"      # soft lavender / white / pale violet
ORB_TEXT, ORB_DIM, ORB_ACCENT = "#2a2352", "#7d76a8", "#7a5cff"
ORB_STYLE = "face"                  # "face" = Alya's emotional face  |  "glass" = the old glass sphere
ORB_FPS = 24                        # lower (e.g. 15) if your PC feels slow
ORB_H = 210


def _rgb(h: str) -> tuple:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c)


def _mix(a, b, t: float) -> tuple:
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


# rim, ribbon A, ribbon B, glow
ORB_PALETTES = {
    "idle": ("#ff8ff0", "#ff4fd8", "#6a7bff", "#a03cff"),
    "speak": ("#ffd0ff", "#ff6ae6", "#58e0ff", "#e052ff"),
    "think": ("#a8dcff", "#4fb8ff", "#9a6bff", "#3a7bff"),
    "muted": ("#6b6f85", "#555a70", "#3a3e50", "#262938"),
    "error": ("#ff9aa8", "#ff4d6a", "#ff9a4d", "#ff3b5c"),
}
KIND_TO_ORB = {"listening": "idle", "speaking": "speak", "thinking": "think", "busy": "think",
               "muted": "muted", "error": "error"}
HEADLINES = {"listening": "How can I help you today?", "speaking": "Speaking…", "thinking": "Thinking…",
             "busy": "Getting ready…", "muted": "Mic is muted"}


class Orb:
    """Glowing sphere with swirling ribbons. Reacts to your voice, thinking and speaking."""
    RINGS, GLOW, SEG = 11, 13, 40

    def __init__(self, canvas: tk.Canvas, radius: float):
        self.c, self.R = canvas, radius
        self.t = self.rot = self.level = 0.0
        self.cur = [list(_rgb(x)) for x in ORB_PALETTES["idle"]]
        self.tab = [(math.cos(2 * math.pi * s / self.SEG), math.sin(2 * math.pi * s / self.SEG))
                    for s in range(self.SEG + 1)]
        self.glow = {}
        for i in range(self.GLOW - 1, -1, -1):                 # outermost first = drawn underneath
            self.glow[i] = canvas.create_oval(0, 0, 0, 0, outline="", fill=ORB_BG)
        self.body = canvas.create_oval(0, 0, 0, 0, fill="#150c33", outline="#ff8ff0", width=3)
        self.core = canvas.create_oval(0, 0, 0, 0, outline="", fill="#2a1460")
        self.rings = [canvas.create_line(0, 0, 0, 0, fill="#ffffff", width=2) for _ in range(self.RINGS)]
        self.shine = canvas.create_oval(0, 0, 0, 0, outline="#ff8ff0", width=2)

    def step(self, dt: float, state: str, level: float):
        c = self.c
        cx, cy = max(c.winfo_width(), 50) / 2, max(c.winfo_height(), 50) / 2
        for i, goal in enumerate(ORB_PALETTES[state]):
            self.cur[i] = list(_mix(self.cur[i], _rgb(goal), min(1.0, dt * 5)))
        self.t += dt
        self.level = max(level if state == "idle" else 0.0, self.level * 0.86)
        speed = {"idle": 0.55, "speak": 1.5, "think": 3.4, "muted": 0.12, "error": 1.0}[state]
        self.rot += dt * (speed + 2.2 * self.level)
        if state == "speak":
            amp = 0.05 * abs(math.sin(self.t * 6.5)) + 0.03 * math.sin(self.t * 2.3)
        elif state == "think":
            amp = 0.025 * math.sin(self.t * 9)
        elif state == "muted":
            amp = 0.0
        else:
            amp = 0.012 * math.sin(self.t * 1.6) + 0.22 * self.level
        rm = self.R * (1 + amp)
        rim, bg = _hex(self.cur[0]), _rgb(ORB_BG)
        inten = 0.5 + 0.9 * self.level + (0.25 if state == "speak" else 0.0)
        for i in range(self.GLOW):
            r = rm * (1.06 + i * 0.06)
            f = max(0.0, 1 - i / self.GLOW) ** 2.2 * inten
            c.coords(self.glow[i], cx - r, cy - r, cx + r, cy + r)
            c.itemconfigure(self.glow[i], fill=_hex(_mix(bg, self.cur[3], min(1.0, f))))
        c.coords(self.body, cx - rm, cy - rm, cx + rm, cy + rm)
        c.itemconfigure(self.body, outline=rim)
        rc = rm * 0.42
        c.coords(self.core, cx - rc, cy - rc, cx + rc, cy + rc)
        c.itemconfigure(self.core, fill=_hex(_mix(_rgb("#150c33"), self.cur[1], 0.28 + 0.3 * self.level)))
        tilt = -0.4 + 0.12 * math.sin(self.t * 0.7)
        ct, st = math.cos(tilt), math.sin(tilt)
        for k, item in enumerate(self.rings):
            a = self.rot + k * math.pi / self.RINGS
            ax, by = rm * 0.94 * math.cos(a), rm * 0.94
            pts = []
            for cs, sn in self.tab:
                x, y = ax * cs, by * sn
                pts += (cx + x * ct - y * st, cy + x * st + y * ct)
            c.coords(item, *pts)
            c.itemconfigure(item, fill=_hex(_mix(self.cur[1], self.cur[2], k / (self.RINGS - 1))),
                            width=1.5 + 2.2 * abs(math.cos(a)))
        c.coords(self.shine, cx - rm, cy - rm, cx + rm, cy + rm)
        c.itemconfigure(self.shine, outline=rim)


try:
    from PIL import ImageChops, ImageFilter, ImageOps
except Exception:                      # very old Pillow: the flat canvas orb is used instead
    ImageChops = ImageFilter = ImageOps = None
try:
    from PIL import ImageTk
except Exception:
    ImageTk = None


class GlassOrb:
    """A soft, glassy, glowing orb drawn with PIL: anti-aliased, with REAL transparency around it,
    so it floats on the desktop like Gemini Live instead of sitting in a box."""
    SEG, RINGS, REST = 40, 9, 0.22      # REST = sphere radius at rest, as a fraction of the picture size

    def __init__(self):
        self.t = self.rot = self.level = self.amp = 0.0
        self.inten = 0.5
        self.cur = [list(_rgb(x)) for x in ORB_PALETTES["idle"]]
        self.tab = [(math.cos(2 * math.pi * s / self.SEG), math.sin(2 * math.pi * s / self.SEG))
                    for s in range(self.SEG + 1)]

    def step(self, dt: float, state: str, level: float):
        for i, goal in enumerate(ORB_PALETTES[state]):
            self.cur[i] = list(_mix(self.cur[i], _rgb(goal), min(1.0, dt * 5)))
        self.t += dt
        self.level = max(level if state == "idle" else 0.0, self.level * 0.86)
        speed = {"idle": 0.55, "speak": 1.5, "think": 3.4, "muted": 0.12, "error": 1.0}[state]
        self.rot += dt * (speed + 2.2 * self.level)
        if state == "speak":
            self.amp = 0.05 * abs(math.sin(self.t * 6.5)) + 0.03 * math.sin(self.t * 2.3)
        elif state == "think":
            self.amp = 0.025 * math.sin(self.t * 9)
        elif state == "muted":
            self.amp = 0.0
        else:
            self.amp = 0.012 * math.sin(self.t * 1.6) + 0.22 * self.level
        self.inten = 0.5 + 0.9 * self.level + (0.25 if state == "speak" else 0.0)

    def render(self, px: int) -> "Image.Image":
        S = 2                                           # draw the sharp parts at 2x, then shrink = smooth edges
        W = px * S
        c = W / 2
        r = W * self.REST * (1 + self.amp)
        r1 = r / S
        col = lambda i: tuple(int(v) for v in self.cur[i])
        rim, ribA, ribB, glow_c = col(0), self.cur[1], self.cur[2], col(3)

        # ---- sphere body: dark glass with a lit core --------------------------------
        body = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        bd = ImageDraw.Draw(body)
        dark = (12, 7, 34)
        lit = _mix(dark, ribA, 0.38 + 0.25 * self.level)
        N = 18
        for i in range(N):
            t = i / (N - 1)
            rr = r * (1 - 0.92 * t)
            ox, oy = -0.26 * r * t, -0.30 * r * t
            clr = tuple(int(v) for v in _mix(dark, lit, t ** 1.7))
            bd.ellipse([c + ox - rr, c + oy - rr, c + ox + rr, c + oy + rr], fill=clr + (246,))
        mask = Image.new("L", (W, W), 0)
        ImageDraw.Draw(mask).ellipse([c - r, c - r, c + r, c + r], fill=255)

        # ---- swirling ribbons ---------------------------------------------------------
        rib = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rib)
        tilt = -0.4 + 0.12 * math.sin(self.t * 0.7)
        ct, st = math.cos(tilt), math.sin(tilt)
        rr = r * 0.95
        for k in range(self.RINGS):
            a = self.rot + k * math.pi / self.RINGS
            ax, depth = rr * math.cos(a), abs(math.cos(a))
            pts = [(c + ax * cs * ct - rr * sn * st, c + ax * cs * st + rr * sn * ct) for cs, sn in self.tab]
            clr = tuple(int(v) for v in _mix(ribA, ribB, k / (self.RINGS - 1)))
            rd.line(pts, fill=clr + (int(120 + 120 * depth),), width=max(1, int(W * (0.006 + 0.009 * depth))),
                    joint="curve")
        rib.putalpha(ImageChops.multiply(rib.getchannel("A"), mask))

        # ---- thin bright rim ------------------------------------------------------------
        rimL = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        ImageDraw.Draw(rimL).ellipse([c - r, c - r, c + r, c + r], outline=rim + (225,), width=max(2, int(W * 0.007)))

        sm = lambda im: im.reduce(S)                   # box filter: fast and smooth
        body1, rib1, rim1, mask1 = sm(body), sm(rib), sm(rimL), sm(mask)
        h = px / 2

        # ---- soft layers (drawn at 1x, they are blurry anyway) ---------------------------------
        core = Image.new("L", (px, px), 0)
        ImageDraw.Draw(core).ellipse([h - 0.42 * r1, h - 0.42 * r1, h + 0.42 * r1, h + 0.42 * r1], fill=255)
        core = core.filter(ImageFilter.GaussianBlur(0.22 * r1))
        core = ImageChops.multiply(core.point(lambda v: int(v * (0.30 + 0.30 * self.level))), mask1)
        core_l = Image.new("RGBA", (px, px), tuple(int(v) for v in ribA) + (0,))
        core_l.putalpha(core)

        bloom = rib1.filter(ImageFilter.GaussianBlur(max(1.5, 0.05 * r1)))
        bloom.putalpha(bloom.getchannel("A").point(lambda v: int(v * 0.75)))

        hi = Image.new("L", (px, px), 0)
        hx, hy = h - 0.30 * r1, h - 0.40 * r1
        ImageDraw.Draw(hi).ellipse([hx - 0.40 * r1, hy - 0.24 * r1, hx + 0.40 * r1, hy + 0.24 * r1], fill=255)
        hi = hi.filter(ImageFilter.GaussianBlur(0.13 * r1))
        hi = ImageChops.multiply(hi.point(lambda v: int(v * 0.42)), mask1)
        hi_l = Image.new("RGBA", (px, px), (255, 245, 255, 0))
        hi_l.putalpha(hi)

        # ---- outer glow (made small and scaled up: smooth and cheap) ----------------------------
        g = max(8, px // 4)
        k4 = g / px
        gl = Image.new("L", (g, g), 0)
        gr = r1 * k4 * 1.04
        ImageDraw.Draw(gl).ellipse([g / 2 - gr, g / 2 - gr, g / 2 + gr, g / 2 + gr], fill=255)
        gl = gl.filter(ImageFilter.GaussianBlur(gr * 0.6))
        win = Image.new("L", (g, g), 0)                     # fades the glow to nothing before the picture's edge
        wr = g * 0.34
        ImageDraw.Draw(win).ellipse([g / 2 - wr, g / 2 - wr, g / 2 + wr, g / 2 + wr], fill=255)
        win = win.filter(ImageFilter.GaussianBlur(g * 0.07))
        gl = ImageChops.multiply(gl, win).point(lambda v: int(min(255, v * min(1.3, self.inten) * 1.0)))
        gl = gl.resize((px, px), Image.BICUBIC)
        out = Image.new("RGBA", (px, px), glow_c + (0,))
        out.putalpha(gl)

        for layer in (body1, core_l, bloom, rib1, hi_l, rim1):
            out = Image.alpha_composite(out, layer)
        return out


# ═════════════════════════════════════════════════════════════════════════════
#  ALYA'S FACE  -  a glossy little companion with big pill eyes that shows emotions
# ═════════════════════════════════════════════════════════════════════════════
# eh/ew = eye half-height/half-width, gap = eye offset from centre, ey = eye height, mc = mouth curve (+smile / -frown),
# mw = mouth half-width, blush = cheek strength, bob = float amount, tilt = head tilt (deg), etilt = worried-eye angle.
FACE_EMO = {
    "idle":  dict(eh=.215, ew=.095, gap=.250, ey=-.030, mc=.65, mw=.150, blush=.40, bob=.014, tilt=0.0, etilt=0.0,
                  body=((88, 48, 226), (146, 108, 255), (212, 198, 255)), glow=(150, 112, 255)),
    "speak": dict(eh=.205, ew=.098, gap=.255, ey=-.045, mc=.70, mw=.165, blush=.80, bob=.022, tilt=0.0, etilt=0.0,
                  body=((150, 52, 214), (214, 116, 255), (255, 206, 250)), glow=(236, 120, 255)),
    "think": dict(eh=.185, ew=.090, gap=.240, ey=-.065, mc=-.05, mw=.085, blush=.00, bob=.014, tilt=9.0, etilt=0.0,
                  body=((44, 84, 232), (96, 152, 255), (190, 224, 255)), glow=(90, 160, 255)),
    "muted": dict(eh=.150, ew=.095, gap=.245, ey=-.010, mc=.25, mw=.075, blush=.22, bob=.007, tilt=-4.0, etilt=0.0,
                  body=((118, 112, 156), (160, 154, 192), (214, 210, 236)), glow=(170, 164, 210)),
    "error": dict(eh=.190, ew=.090, gap=.250, ey=.000, mc=-.85, mw=.135, blush=.00, bob=.005, tilt=0.0, etilt=.38,
                  body=((220, 58, 100), (255, 108, 132), (255, 198, 204)), glow=(255, 110, 130)),
}
_FACE_NUM = ("eh", "ew", "gap", "ey", "mc", "mw", "blush", "bob", "tilt", "etilt")

# Short-lived feelings that sit on top of the base state. p = tweaks to the face, eyes = eye style, fx = floating extras,
# look = where she looks, mo = mouth openness, body/glow = colour shift, secs = how long it lasts.
FACE_MOODS = {
    "happy":     dict(p=dict(mc=.95, mw=.17, blush=.65, ey=-.04), eyes="happy", secs=2.4),
    "laugh":     dict(p=dict(mc=1.0, mw=.18, blush=.75, bob=.03), eyes="happy", mo="laugh", secs=3.0),
    "love":      dict(p=dict(mc=.85, mw=.14, blush=1.0), eyes="heart", fx="hearts", secs=3.4,
                      body=((214, 52, 140), (255, 112, 186), (255, 206, 232)), glow=(255, 120, 190)),
    "shy":       dict(p=dict(mc=.40, mw=.09, blush=1.0, ey=.01), eyes="open", look=(.10, .07), secs=2.6),
    "surprised": dict(p=dict(eh=.27, ew=.125, ey=-.07, mc=0.0, mw=.06, blush=0.0), eyes="open", mo=.85, tongue=False,
                      fx="exclaim", secs=1.8),
    "sad":       dict(p=dict(eh=.19, ew=.09, etilt=.40, mc=-.95, mw=.12, blush=0.0, ey=.01), eyes="open", fx="tear",
                      look=(0.0, .045), secs=3.2,
                      body=((74, 86, 176), (112, 128, 222), (192, 204, 250)), glow=(112, 128, 222)),
    "angry":     dict(p=dict(eh=.17, ew=.10, etilt=-.42, mc=-.55, mw=.12, blush=0.0), eyes="open", fx="anger", secs=2.4,
                      body=((196, 38, 62), (250, 84, 92), (255, 190, 182)), glow=(255, 90, 90)),
    "confused":  dict(p=dict(eh=.20, mc=-.12, mw=.08, tilt=-13.0, blush=.10), eyes="open", fx="question",
                      look=(.07, -.02), secs=2.6),
    "excited":   dict(p=dict(eh=.235, ew=.105, mc=1.0, mw=.19, blush=.9, bob=.03), eyes="sparkle", mo=.55,
                      fx="sparkles", secs=2.8),
    "wink":      dict(p=dict(mc=.95, mw=.165, blush=.6), eyes="wink", secs=1.5),
    "sleepy":    dict(p=dict(eh=.11, mc=.10, mw=.07, blush=.20, tilt=-5.0, bob=.008), eyes="open", mo="yawn", fx="z",
                      secs=9.0),
}


def _heart_pts(cx, cy, s, n=36):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s / 16.0, cy - y * s / 16.0))
    return pts


def _star_pts(cx, cy, r, k=0.30):
    return [(cx + (r if i % 2 == 0 else r * k) * math.sin(math.pi * i / 4),
             cy - (r if i % 2 == 0 else r * k) * math.cos(math.pi * i / 4)) for i in range(8)]


def _face_fx(d, kind, c, u, t, t0, tint, fa):
    """Floating extras around her (thought bubbles, hearts, tears ...). Coordinates are in body radii."""
    A = lambda v: max(0, min(255, int(v * fa)))
    if kind == "bubbles":
        for i, (dx_, dy_, r_) in enumerate(((0.70, -1.05, 0.055), (0.95, -1.17, 0.075), (1.24, -1.30, 0.10))):
            al = 90 + 165 * max(0.0, math.sin(t * 3.2 - i * 0.9))
            d.ellipse([c + (dx_ - r_) * u, c + (dy_ - r_) * u, c + (dx_ + r_) * u, c + (dy_ + r_) * u],
                      fill=tint + (A(al),))
    elif kind == "z":
        for i in range(2):
            ph = (t * 0.35 + i * 0.5) % 1.0
            s_, x0, y0 = 0.10 + 0.08 * ph, 0.62 + 0.5 * ph, -0.75 - 0.60 * ph
            zp = [(c + x0 * u, c + y0 * u), (c + (x0 + s_) * u, c + y0 * u),
                  (c + x0 * u, c + (y0 + s_) * u), (c + (x0 + s_) * u, c + (y0 + s_) * u)]
            _face_line(d, zp, 0.035 * u, tint + (A(255 * math.sin(math.pi * ph)),))
    elif kind == "sweat":
        ph = (t * 0.8) % 1.0
        x0, y0, al = 0.80, -0.50 + 0.25 * ph, 255 * min(1.0, 2.5 * (1 - ph))
        col = (120, 190, 255, A(al))
        d.polygon([(c + x0 * u, c + (y0 - 0.17) * u), (c + (x0 - 0.075) * u, c + (y0 - 0.02) * u),
                   (c + (x0 + 0.075) * u, c + (y0 - 0.02) * u)], fill=col)
        d.ellipse([c + (x0 - 0.075) * u, c + (y0 - 0.06) * u, c + (x0 + 0.075) * u, c + (y0 + 0.09) * u], fill=col)
    elif kind == "hearts":
        for i in range(3):
            ph = ((t - t0) * 0.55 + i / 3.0) % 1.0
            x0, y0, s_ = 0.80 + 0.28 * math.sin(ph * 6 + i * 2.0), -0.55 - 0.85 * ph, 0.10 + 0.05 * (i % 2)
            d.polygon(_heart_pts(c + x0 * u, c + y0 * u, s_ * u), fill=(255, 92, 158, A(255 * math.sin(math.pi * ph))))
    elif kind == "sparkles":
        for i, (x0, y0, r0) in enumerate(((0.98, -0.52, 0.14), (-1.02, -0.42, 0.11), (0.74, -1.05, 0.10))):
            tw = max(0.0, math.sin(t * 6 + i * 2.1))
            d.polygon(_star_pts(c + x0 * u, c + y0 * u, r0 * (0.4 + 0.6 * tw) * u), fill=(255, 190, 50, A(110 + 145 * tw)))
    elif kind == "tear":
        for sgn in (-1, 1):
            ph = ((t - t0) * 0.7 + (0.0 if sgn < 0 else 0.4)) % 1.0
            x0, y0 = sgn * 0.26, 0.10 + 0.40 * ph
            col = (196, 236, 255, A(255 * min(1.0, 3 * (1 - ph))))
            d.polygon([(c + x0 * u, c + (y0 - 0.12) * u), (c + (x0 - 0.05) * u, c + (y0 - 0.02) * u),
                       (c + (x0 + 0.05) * u, c + (y0 - 0.02) * u)], fill=col)
            d.ellipse([c + (x0 - 0.05) * u, c + (y0 - 0.05) * u, c + (x0 + 0.05) * u, c + (y0 + 0.06) * u], fill=col)
    elif kind == "anger":
        p = 0.12 + 0.02 * math.sin(t * 14)
        x0, y0 = 0.84, -0.66
        col = (255, 72, 72, A(255))
        _face_line(d, [(c + (x0 - p) * u, c + (y0 - p) * u), (c + (x0 + p) * u, c + (y0 + p) * u)], 0.05 * u, col)
        _face_line(d, [(c + (x0 + p) * u, c + (y0 - p) * u), (c + (x0 - p) * u, c + (y0 + p) * u)], 0.05 * u, col)
    elif kind == "question":
        x0, y0, r_ = 0.86, -0.92, 0.095
        col = tint + (A(255),)
        _face_line(d, _face_arc(c + x0 * u, c + y0 * u, r_ * u, r_ * u, 190, 430), 0.04 * u, col)
        ex, ey = x0 + r_ * math.cos(math.radians(70)), y0 + r_ * math.sin(math.radians(70))
        _face_line(d, [(c + ex * u, c + ey * u), (c + x0 * u, c + (y0 + 0.19) * u)], 0.04 * u, col)
        d.ellipse([c + (x0 - 0.028) * u, c + (y0 + 0.25) * u, c + (x0 + 0.028) * u, c + (y0 + 0.31) * u], fill=col)
    elif kind == "exclaim":
        x0, y0 = 0.86, -0.92
        col = (255, 138, 48, A(255))
        _face_line(d, [(c + x0 * u, c + (y0 - 0.12) * u), (c + x0 * u, c + (y0 + 0.07) * u)], 0.06 * u, col)
        d.ellipse([c + (x0 - 0.035) * u, c + (y0 + 0.14) * u, c + (x0 + 0.035) * u, c + (y0 + 0.21) * u], fill=col)


def _ci(c) -> tuple:
    return tuple(max(0, min(255, int(v))) for v in c)


def _blit(dst, src, x, y):
    """alpha_composite that tolerates negative offsets."""
    x, y = int(round(x)), int(round(y))
    sx = sy = 0
    if x < 0:
        sx, x = -x, 0
    if y < 0:
        sy, y = -y, 0
    if sx >= src.width or sy >= src.height:
        return
    if sx or sy:
        src = src.crop((sx, sy, src.width, src.height))
    dst.alpha_composite(src, (x, y))


def _face_line(d, pts, width, fill):
    """Thick polyline with round caps / joints."""
    r = width / 2.0
    if len(pts) > 1:
        d.line(pts, fill=fill, width=max(1, int(round(width))))
    for x, y in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def _face_arc(cx, cy, rx, ry, a0, a1, n=14):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def _face_capsule(d, x, y, hw, hh, a, fill):
    """Vertical pill (eye); tilted by angle a (radians) around its centre."""
    if hh <= hw:
        d.ellipse([x - hw, y - hh, x + hw, y + hh], fill=fill)
        return
    L = hh - hw
    dx, dy = math.sin(a) * L, math.cos(a) * L
    p1, p2 = (x + dx, y - dy), (x - dx, y + dy)
    d.line([p1, p2], fill=fill, width=max(1, int(round(2 * hw))))
    for px_, py_ in (p1, p2):
        d.ellipse([px_ - hw, py_ - hw, px_ + hw, py_ + hw], fill=fill)


class FaceOrb:
    """Alya's face. Same interface as GlassOrb: step(dt, state, level) then render(px) -> RGBA image.

    idle/listening : calm and curious - blinks, glances around, reacts to your voice, giggles now and then
    speak          : talks (mouth moves), rosy cheeks, happy squints, little bounce
    think          : looks up and around, thought bubbles, cool blue
    muted          : asleep with floating z's, soft grey
    error          : worried eyes, small frown, sweat drop
    """
    SIZE = 0.215            # body radius as a fraction of the image size

    def __init__(self):
        e = FACE_EMO["idle"]
        self.t, self.state, self.mode = 0.0, "idle", "open"
        self.cur = {k: float(e[k]) for k in _FACE_NUM}
        self.cb = [[float(v) for v in c] for c in e["body"]]
        self.cg = [float(v) for v in e["glow"]]
        self.lvl = self.mo = self.lid = self.lx = self.ly = 0.0
        self.blink_t, self.next_blink = -1.0, 1.2
        self.gx = self.gy = 0.0
        self.next_glance, self.next_giggle, self.next_squint = 2.5, 16.0, 2.0
        self.happy_until = self.squint_until = self.err_t = 0.0
        self.scale_v, self.bob_v, self.sway, self.shake = 1.0, 0.0, 0.0, 0.0
        self.mood, self.mood_t0, self.mood_until, self._mood = "", 0.0, 0.0, None
        self.tongue, self.idle_since, self.next_sleepy = True, 0.0, 150.0
        self._px = 0

    # ---- one-off sprites for a given image size ---------------------------------------------------------------
    def _build(self, px: int):
        self._px = px
        R0 = self.SIZE * px
        D = max(16, int(2 * R0))
        D2 = D * 2
        self.R0, self.D2 = R0, D2
        big = Image.new("L", (D2 * 3, D2 * 3), 0)
        ImageDraw.Draw(big).ellipse([0, 0, D2 * 3 - 1, D2 * 3 - 1], fill=255)
        self.mask = big.resize((D2, D2), Image.LANCZOS)
        # light comes from the upper left; a soft bounce-light crescent sits along the bottom
        shade = Image.new("L", (D2, D2), 0)
        sd = ImageDraw.Draw(shade)
        steps = 56
        for i in range(steps):
            t = i / (steps - 1)
            r = D2 / 2 * (1 - 0.80 * t)
            ox, oy = D2 / 2 - t * 0.22 * D2 / 2, D2 / 2 - t * 0.30 * D2 / 2
            sd.ellipse([ox - r, oy - r, ox + r, oy + r], fill=int(60 + 195 * t ** 1.25))
        shade = shade.filter(ImageFilter.GaussianBlur(D2 * 0.018))
        rim = Image.new("L", (D2, D2), 0)
        rd = ImageDraw.Draw(rim)
        rd.ellipse([0, 0, D2 - 1, D2 - 1], fill=255)
        rd.ellipse([D2 * 0.04, -D2 * 0.10, D2 * 0.96, D2 * 0.90], fill=0)
        rim = rim.filter(ImageFilter.GaussianBlur(D2 * 0.05)).point(lambda v: int(v * 0.30))
        self.shade = ImageChops.add(shade, rim)
        # glossy highlight
        hl = Image.new("L", (D2, D2), 0)
        ImageDraw.Draw(hl).ellipse([D2 * 0.33, D2 * 0.12, D2 * 0.67, D2 * 0.28], fill=165)
        hl = hl.rotate(34, resample=Image.BICUBIC)
        ImageDraw.Draw(hl).ellipse([D2 * 0.66, D2 * 0.17, D2 * 0.73, D2 * 0.24], fill=130)
        hl = ImageChops.multiply(hl.filter(ImageFilter.GaussianBlur(D2 * 0.012)), self.mask)
        self.gloss = Image.new("RGBA", (D2, D2), (255, 255, 255, 0))
        self.gloss.putalpha(hl)
        # aura + ground shadow
        self.G = int(px * 0.98)
        gm = Image.new("L", (self.G, self.G), 0)
        ImageDraw.Draw(gm).ellipse([self.G / 2 - 0.30 * px, self.G / 2 - 0.30 * px,
                                    self.G / 2 + 0.30 * px, self.G / 2 + 0.30 * px], fill=255)
        self.glow_mask = gm.filter(ImageFilter.GaussianBlur(0.085 * px))
        sw, sh = int(px * 0.60), max(4, int(px * 0.13))
        sm = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(sm).ellipse([sw * 0.14, sh * 0.25, sw * 0.86, sh * 0.75], fill=255)
        self.shadow_mask = sm.filter(ImageFilter.GaussianBlur(sh * 0.16))

    def set_mood(self, name: str, secs: float | None = None):
        """Show a short feeling on top of whatever she is doing (happy, laugh, love, shy, surprised, sad, angry,
        confused, excited, wink, sleepy)."""
        m = FACE_MOODS.get(name)
        if m:
            self.mood, self.mood_t0 = name, self.t
            self.mood_until = self.t + (secs or m["secs"])

    # ---- behaviour -----------------------------------------------------------------------------------------------
    def step(self, dt: float, state: str, level: float):
        st = state if state in FACE_EMO else "idle"
        self.t += dt
        t = self.t
        if st != self.state:
            if self.state == "speak" and st == "idle":
                self.happy_until = t + 1.4                 # a little smile when she finishes talking
            if st == "speak":
                self.next_squint = t + random.uniform(0.8, 2.0)
            if st == "error":
                self.err_t = 0.0
            self.state = st
        # bored for a couple of minutes -> gets sleepy; any activity wakes her up
        if st != "idle" or level > 0.15:
            self.idle_since = t
        elif t - self.idle_since > self.next_sleepy and t >= self.mood_until:
            self.set_mood("sleepy")
            self.next_sleepy = (t - self.idle_since) + 45.0
        mood = FACE_MOODS.get(self.mood) if (self.mood and t < self.mood_until and st in ("idle", "speak", "think")) else None
        self._mood = mood
        e = dict(FACE_EMO[st])
        if mood:
            e.update(mood["p"])
            if "body" in mood:
                e["body"], e["glow"] = mood["body"], mood["glow"]
        k, kc = min(1.0, dt * 6.5), min(1.0, dt * 4.5)
        for key in _FACE_NUM:
            self.cur[key] += (e[key] - self.cur[key]) * k
        for i in range(3):
            for j in range(3):
                self.cb[i][j] += (e["body"][i][j] - self.cb[i][j]) * kc
            self.cg[i] += (e["glow"][i] - self.cg[i]) * kc
        self.lvl = max(level if st == "idle" else 0.0, self.lvl * 0.86)

        # blinking (with the odd double-blink)
        if st == "muted":
            self.lid, self.blink_t = 0.0, -1.0
        else:
            if self.blink_t < 0 and t >= self.next_blink:
                self.blink_t = 0.0
            if self.blink_t >= 0:
                self.blink_t += dt
                p = self.blink_t / 0.17
                self.lid = math.sin(math.pi * min(1.0, p))
                if p >= 1.0:
                    self.blink_t, self.lid = -1.0, 0.0
                    self.next_blink = t + (0.12 if random.random() < 0.18 else random.uniform(2.2, 5.5))

        # where she looks
        if st == "idle" and t >= self.next_glance:
            self.gx = random.choice((-0.08, 0.0, 0.0, 0.08))
            self.gy = random.choice((0.0, 0.0, -0.035))
            self.next_glance = t + random.uniform(2.5, 6.0)
        if mood and "look" in mood:
            tx, ty = mood["look"]
        elif st == "think":
            tx, ty = 0.07 * math.sin(t * 1.6), -0.05
        elif st == "idle":
            tx, ty = self.gx, self.gy - 0.04 * self.lvl
        elif st == "speak":
            tx, ty = 0.025 * math.sin(t * 0.9), 0.0
        elif st == "error":
            tx, ty = 0.0, 0.035
        else:
            tx = ty = 0.0
        kl = min(1.0, dt * 9)
        self.lx += (tx - self.lx) * kl
        self.ly += (ty - self.ly) * kl

        # eye style: open / happy squint / asleep
        if st == "muted":
            self.mode = "sleep"
        elif mood and mood.get("eyes"):
            self.mode = mood["eyes"]
        else:
            if st == "speak" and t >= self.next_squint:
                self.squint_until = t + 0.7
                self.next_squint = t + random.uniform(2.8, 5.0)
            if st == "idle" and t >= self.next_giggle:
                self.happy_until = t + 1.0
                self.next_giggle = t + random.uniform(14.0, 28.0)
            self.mode = "happy" if t < max(self.happy_until, self.squint_until) else "open"

        # mouth moves while she talks
        if st == "speak":
            raw = max(0.0, math.sin(t * 9.0 + 1.7 * math.sin(t * 2.7)))
            raw *= 0.55 + 0.45 * math.sin(t * 1.9 + 0.6) ** 2
            km = min(1.0, dt * 18)
        else:
            raw, km = 0.0, min(1.0, dt * 10)
        mmo, self.tongue = 0.0, True
        if mood:
            spec, self.tongue = mood.get("mo"), mood.get("tongue", True)
            if spec == "laugh":
                mmo = 0.5 + 0.4 * math.sin(t * 15)
            elif spec == "yawn":
                mmo = 0.9 * math.sin(math.pi * min(1.0, max(0.0, (t - self.mood_t0) / 3.0)))
            elif spec:
                mmo = float(spec)
            km = max(km, min(1.0, dt * 14))
        self.mo += (max(raw, mmo) - self.mo) * km

        # body motion
        if st == "speak":
            amp = 0.030 * abs(math.sin(t * 6.5)) + 0.014 * math.sin(t * 2.3)
        elif st == "think":
            amp = 0.016 * math.sin(t * 5.0)
        elif st == "muted":
            amp = 0.014 * math.sin(t * 1.1)
        else:
            amp = 0.012 * math.sin(t * 1.6) + 0.15 * self.lvl
        if self.mood == "laugh" and mood:
            amp += 0.03 * abs(math.sin(t * 12))
        elif self.mood == "excited" and mood:
            amp += 0.025 * abs(math.sin(t * 9))
        self.scale_v = 1.0 + amp
        self.bob_v = self.cur["bob"] * math.sin(t * (4.2 if st == "speak" else 1.7))
        self.sway = 3.0 * math.sin(t * 0.9) + (4.0 * math.sin(t * 3.1) if st == "speak" else 0.0)
        if st == "error":
            self.err_t += dt
            self.shake = 0.008 * math.sin(t * 30) * max(0.0, 1.0 - self.err_t / 1.2)
        else:
            self.shake = 0.0

    # ---- drawing -------------------------------------------------------------------------------------------------
    def render(self, px: int) -> "Image.Image":
        if px != self._px:
            self._build(px)
        st, cur, t, R0 = self.state, self.cur, self.t, self.R0
        cx, cy = px / 2 + self.shake * px, px * 0.49 + self.bob_v * px
        out = Image.new("RGBA", (px, px), (0, 0, 0, 0))

        inten = 0.22 + 0.55 * self.lvl + (0.16 if st == "speak" else 0.0) - (0.12 if st == "muted" else 0.0)
        a = int(255 * max(0.0, min(1.0, inten)))
        glow = Image.new("RGBA", (self.G, self.G), _ci(self.cg) + (0,))
        glow.putalpha(self.glow_mask.point(lambda v: v * a // 255))
        _blit(out, glow, (px - self.G) // 2, (px - self.G) // 2)

        k = 1.0 + 5.0 * self.bob_v                              # shadow grows a little as she floats down
        sa = int(255 * max(0.0, min(0.5, 0.24 * k)))
        shadow = Image.new("RGBA", self.shadow_mask.size, (92, 64, 205, 0))
        shadow.putalpha(self.shadow_mask.point(lambda v: v * sa // 255))
        _blit(out, shadow, cx - shadow.width / 2, px * 0.49 + R0 * 1.0 - shadow.height * 0.35)

        b = self.cb
        body = ImageOps.colorize(self.shade, black=_ci(b[0]), mid=_ci(b[1]), white=_ci(b[2]))
        body.putalpha(self.mask)
        body = Image.alpha_composite(body, self.gloss)
        d_ = max(8, int(2 * R0 * self.scale_v))
        _blit(out, body.resize((d_, d_), Image.LANCZOS), cx - d_ / 2, cy - d_ / 2)

        # ---- face (drawn big, then shrunk for smooth edges) ----
        F = 3 if px <= 320 else 2
        Ls = int(3 * R0)
        side = Ls * F
        im = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        u, c = R0 * self.scale_v * F, side / 2.0
        white, lvl = (255, 255, 255, 255), self.lvl
        ew, eh = cur["ew"] * (1 + 0.10 * lvl), cur["eh"] * (1 + 0.18 * lvl)
        gap, ey = cur["gap"], cur["ey"] + self.ly
        mode, tint = self.mode, _ci(self.cb[1])
        for sgn in (-1, 1):
            x = sgn * gap + self.lx
            ex, eyc = c + x * u, c + ey * u
            if mode == "sleep":
                _face_line(d, _face_arc(ex, c + (ey + 0.015) * u, ew * 1.55 * u, eh * 0.32 * u, 25, 155), 0.062 * u, white)
            elif mode == "happy" or (mode == "wink" and sgn == 1):
                _face_line(d, _face_arc(ex, c + (ey + 0.075) * u, ew * 1.7 * u, eh * 0.60 * u, 205, 335), 0.068 * u, white)
            elif mode == "heart":
                d.polygon(_heart_pts(ex, c + (ey + 0.01) * u, ew * 1.95 * u * (1 + 0.12 * math.sin(t * 9))), fill=white)
            else:
                hh = max(0.012, eh * (1 - 0.9 * self.lid))
                _face_capsule(d, ex, eyc, ew * u, hh * u, -sgn * cur["etilt"], white)
                if mode == "sparkle":
                    d.polygon(_star_pts(ex, c + (ey - eh * 0.30) * u, ew * 0.95 * u * (0.8 + 0.2 * math.sin(t * 8))),
                              fill=tint + (255,))
        if cur["blush"] > 0.03:
            col = (255, 140, 190, int(150 * cur["blush"]))
            for sgn in (-1, 1):
                x = sgn * 0.43 + self.lx * 0.6
                d.ellipse([c + (x - 0.085) * u, c + (0.17 + self.ly * 0.5 - 0.05) * u,
                           c + (x + 0.085) * u, c + (0.17 + self.ly * 0.5 + 0.05) * u], fill=col)
        mx, my = 0.5 * self.lx, 0.285 + 0.4 * self.ly
        mc, mw = cur["mc"], cur["mw"]
        if self.mode == "happy":
            mc, mw = max(mc, 1.0), mw * 1.15
        if self.mo > 0.10:
            w, h = mw * (0.75 + 0.5 * self.mo), 0.03 + 0.15 * self.mo
            d.ellipse([c + (mx - w) * u, c + (my - h * 0.25) * u, c + (mx + w) * u, c + (my + h) * u],
                      fill=(72, 28, 150, 255))
            if self.mo > 0.45 and self.tongue:
                d.ellipse([c + (mx - w * 0.55) * u, c + (my + h * 0.50) * u, c + (mx + w * 0.55) * u, c + (my + h) * u],
                          fill=(255, 124, 172, 235))
        else:
            pts = [(c + (mx + tt * mw) * u, c + (my + mc * 0.09 * (1 - tt * tt)) * u)
                   for tt in [-1 + 2 * i / 12 for i in range(13)]]
            _face_line(d, pts, 0.042 * u, (255, 255, 255, 240))
        face = im.resize((Ls, Ls), Image.LANCZOS)               # shrink first: rotating the small image is far cheaper
        ang = cur["tilt"] + self.sway
        if abs(ang) > 0.3:
            face = face.rotate(ang, resample=Image.BICUBIC)
        _blit(out, face, cx - Ls / 2, cy - Ls / 2)

        mood = self._mood
        kind = (mood.get("fx") if mood else None) or {"think": "bubbles", "muted": "z", "error": "sweat"}.get(st)
        if kind:                                                # little extras float around her, unrotated
            fx = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            fa = max(0.0, min(1.0, (self.mood_until - t) / 0.5)) if (mood and mood.get("fx")) else 1.0
            _face_fx(ImageDraw.Draw(fx), kind, c, u, t, self.mood_t0, tint, fa)
            _blit(out, fx.resize((Ls, Ls), Image.LANCZOS), cx - Ls / 2, cy - Ls / 2)
        return out


def make_orb_art():
    """The picture drawn inside the orb (Alya's face, or the old glass sphere if ORB_STYLE = "glass")."""
    if ORB_STYLE == "face" and ImageOps is not None:
        return FaceOrb()
    return GlassOrb()


class GlassCanvasOrb:
    """Shows a GlassOrb inside a normal Tk canvas (the big chat window)."""
    def __init__(self, canvas: tk.Canvas, px: int):
        self.c, self.px = canvas, px
        self.glass = make_orb_art()
        self.bg = Image.new("RGBA", (px, px), _rgb(ORB_BG) + (255,))
        self.item = canvas.create_image(0, 0, anchor="center")
        self.photo = None

    def step(self, dt: float, state: str, level: float):
        self.glass.step(dt, state, level)
        frame = self.bg.copy()
        frame.alpha_composite(self.glass.render(self.px))
        self.photo = ImageTk.PhotoImage(frame.convert("RGB"))
        self.c.coords(self.item, max(self.c.winfo_width(), 50) / 2, max(self.c.winfo_height(), 50) / 2)
        self.c.itemconfigure(self.item, image=self.photo)


if IS_WIN:
    import ctypes
    from ctypes import wintypes as _wt

    class _POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class _SIZE(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    class _BLEND(ctypes.Structure):
        _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte),
                    ("fmt", ctypes.c_ubyte)]

    class _BMIH(ctypes.Structure):
        _fields_ = [("biSize", _wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", _wt.WORD), ("biBitCount", _wt.WORD), ("biCompression", _wt.DWORD),
                    ("biSizeImage", _wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", _wt.DWORD), ("biClrImportant", _wt.DWORD)]

    class _BMI(ctypes.Structure):
        _fields_ = [("hdr", _BMIH), ("pad", _wt.DWORD * 3)]


class LayeredSurface:
    """Windows only: puts an RGBA picture on screen with per-pixel transparency (soft glowing edges)."""
    def __init__(self, tk_id: int, px: int):
        if not IS_WIN:
            raise RuntimeError("layered windows need Windows")
        u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        H = ctypes.c_void_p
        u.GetAncestor.argtypes, u.GetAncestor.restype = [H, ctypes.c_uint], H
        u.GetDC.argtypes, u.GetDC.restype = [H], H
        u.UpdateLayeredWindow.argtypes = [H, H, ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE), H,
                                          ctypes.POINTER(_POINT), _wt.DWORD, ctypes.POINTER(_BLEND), _wt.DWORD]
        u.UpdateLayeredWindow.restype = _wt.BOOL
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [H], H
        g.CreateDIBSection.argtypes = [H, ctypes.POINTER(_BMI), ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p), H, _wt.DWORD]
        g.CreateDIBSection.restype = H
        g.SelectObject.argtypes, g.SelectObject.restype = [H, H], H
        getl = getattr(u, "GetWindowLongPtrW", None) or u.GetWindowLongW
        setl = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
        getl.argtypes, getl.restype = [H, ctypes.c_int], ctypes.c_ssize_t
        setl.argtypes, setl.restype = [H, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
        self.u, self.px = u, px
        self.hwnd = u.GetAncestor(tk_id, 2) or tk_id           # the real top-level window behind the Tk widget
        # layered + tool window (no taskbar / alt-tab entry) + never steals focus from the app you're using
        setl(self.hwnd, -20, getl(self.hwnd, -20) | 0x00080000 | 0x00000080 | 0x08000000)
        self.hdc_screen = u.GetDC(None)
        self.hdc_mem = g.CreateCompatibleDC(self.hdc_screen)
        bmi = _BMI()
        bmi.hdr.biSize, bmi.hdr.biWidth, bmi.hdr.biHeight = ctypes.sizeof(_BMIH), px, -px      # top-down
        bmi.hdr.biPlanes, bmi.hdr.biBitCount, bmi.hdr.biCompression = 1, 32, 0
        self.bits = ctypes.c_void_p()
        self.bmp = g.CreateDIBSection(self.hdc_screen, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0)
        if not self.bmp or not self.bits.value:
            raise RuntimeError("could not create bitmap")
        g.SelectObject(self.hdc_mem, self.bmp)
        self.blend = _BLEND(0, 0, 255, 1)                         # AC_SRC_OVER, use the picture's own alpha

    def push(self, img: "Image.Image", x: int, y: int):
        data = img.convert("RGBa").tobytes("raw", "BGRa")          # pre-multiplied BGRA, as Windows wants
        if len(data) != self.px * self.px * 4:
            return
        ctypes.memmove(self.bits, data, len(data))
        self.u.UpdateLayeredWindow(self.hwnd, self.hdc_screen, ctypes.byref(_POINT(int(x), int(y))),
                                   ctypes.byref(_SIZE(self.px, self.px)), self.hdc_mem,
                                   ctypes.byref(_POINT(0, 0)), 0, ctypes.byref(self.blend), 2)




def make_canvas_orb(canvas: tk.Canvas, px: int):
    if ImageTk is not None and ImageFilter is not None:
        try:
            return GlassCanvasOrb(canvas, px)
        except Exception as e:
            _log(f"[orb] glass orb unavailable ({e}); using the flat one")
    return Orb(canvas, px * 0.26)


POS_FILE = Path.home() / ".alya_orb_pos.json"


class MiniOrb(tk.Toplevel):
    '''The small floating orb. On Windows it is a see-through layered window, so only the glowing orb is
    visible (no box). Drag = move | double-click = open the chat window | right-click = menu.'''

    def __init__(self, hud: "HUD"):
        super().__init__(hud)
        self.hud = hud
        self.px = int(MINI_SIZE * hud.scale)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.config(bg="#000000")
        self.x = hud.winfo_screenwidth() - self.px - int(10 * hud.scale)
        self.y = hud.winfo_screenheight() - self.px - int(70 * hud.scale)
        try:
            d = json.loads(POS_FILE.read_text())
            self.x, self.y = int(d["x"]), int(d["y"])
        except Exception:
            pass
        self.x, self.y = self._clamp(self.x, self.y)
        self.surface = self.glass = self.canvas = self.cv_orb = None
        self._last, self._ready, self._visible, self._off = None, False, False, (0, 0)
        self.geometry(f"{self.px}x{self.px}+{self.x}+{self.y}")
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", lambda e: self.hud.open_chat())
        self.bind("<Button-3>", self._popup)
        self.withdraw()

    def _clamp(self, x, y):
        return (int(max(0, min(self.hud.sw - self.px, x))), int(max(0, min(self.hud.sh - self.px, y))))

    def _init_surface(self):
        self._ready = True
        if IS_WIN and ImageFilter is not None:
            try:
                self.update_idletasks()
                self.surface = LayeredSurface(self.winfo_id(), self.px)
                self.glass = make_orb_art()
                self.glass.step(0.5, "idle", 0.0)
                return
            except Exception as e:
                _log(f"[orb] see-through orb unavailable ({e}); using the simple one")
                self.surface = self.glass = None
        self.canvas = tk.Canvas(self, width=self.px, height=self.px, bg=ORB_BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack()
        self.cv_orb = make_canvas_orb(self.canvas, self.px)

    def _sync_rect(self):
        if not self.hud.chat_open:         # hide just the orb itself in screenshots
            self.hud.rect = (self.x + int(self.px * 0.27), self.y + int(self.px * 0.27),
                             int(self.px * 0.46), int(self.px * 0.46))

    def show(self, x=None, y=None):
        if x is not None:
            self.x, self.y = self._clamp(x, y)
        self.geometry(f"{self.px}x{self.px}+{self.x}+{self.y}")
        self.deiconify()
        self._visible = True
        if not self._ready:
            self.update_idletasks()
            self._init_surface()
        self.lift()
        self.attributes("-topmost", True)
        self.tick(0.0, "idle", 0.0)
        self._sync_rect()

    def hide(self):
        self._visible = False
        self.withdraw()

    def tick(self, dt: float, state: str, level: float):
        if not (self._ready and self._visible):
            return
        if self.surface is not None:
            self.glass.step(dt, state, level)
            self._last = self.glass.render(self.px)
            self.surface.push(self._last, self.x, self.y)
        elif self.cv_orb is not None:
            self.cv_orb.step(dt, state, level)

    def move_to(self, x, y):
        self.x, self.y = self._clamp(x, y)
        if self.surface is not None and self._last is not None:
            self.surface.push(self._last, self.x, self.y)
        else:
            self.geometry(f"+{self.x}+{self.y}")
        self._sync_rect()

    def _press(self, e):
        self._off = (e.x_root - self.x, e.y_root - self.y)

    def _drag(self, e):
        self.move_to(e.x_root - self._off[0], e.y_root - self._off[1])

    def _release(self, _e):
        try:
            POS_FILE.write_text(json.dumps({"x": self.x, "y": self.y}))
        except Exception:
            pass

    def _popup(self, e):
        m = tk.Menu(self, tearoff=0, bg=ORB_PANEL, fg=ORB_TEXT, activebackground=ORB_ACCENT,
                    activeforeground="#ffffff", bd=0, font=(FONT, 10))
        muted = not self.hud.app_state.mic_enabled.is_set()
        m.add_command(label="Open chat", command=self.hud.open_chat)
        m.add_command(label="Stop talking", command=self.hud.on_stop_cb)
        m.add_command(label="Unmute mic" if muted else "Mute mic", command=self.hud.toggle_mic)
        m.add_separator()
        m.add_command(label="Quit Alya", command=self.hud.on_close_cb)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()


# ═════════════════════════════════════════════════════════════════════════════
#  CHAT WINDOW  -  modern ChatGPT / Claude style
#  welcome screen  ->  centred message column (bubbles + code blocks)  ->  rounded composer
# ═════════════════════════════════════════════════════════════════════════════
CHAT_MAX_W = 760                    # the message column never grows wider than this (logical px)
HUD_MIN_W, HUD_MIN_H = 360, 480     # smallest size you can drag the chat window to
SIZE_FILE = Path.home() / ".alya_chat_size.json"
USER_BUBBLE, CODE_BG, BORDER = "#e6dfff", "#eeeaff", "#ddd5ff"
WELCOME_NOTE = f"Hi, I'm {NAME}. Speak, or type below."
SUGGESTIONS = (("👁", "What's on my screen?", "What's on my screen?"), ("💡", "Give me ideas", "Give me some ideas"),
               ("🎵", "Play some music", "Play some music"), ("🖥", "How's my PC?", "How's my PC doing?"))
MONO = "Consolas" if IS_WIN else ("Menlo" if IS_MAC else "DejaVu Sans Mono")
FENCE_RE = re.compile(r"```[ \t]*([\w+#.\-]*)[ \t]*\n?(.*?)(?:```|\Z)", re.S)


def _md_light(s: str) -> str:
    """Tiny markdown clean-up for plain labels: no stray ** / # / backticks, nicer bullets."""
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s, flags=re.S)
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", s)
    s = re.sub(r"(?m)^(\s*)[-*]\s+", r"\1•  ", s)
    s = re.sub(r"`([^`\n]+)`", r"\1", s)
    return s.strip("\n")


def _split_blocks(text: str) -> list:
    """Split a reply into ("text", str) and ("code", lang, str) pieces."""
    out, pos = [], 0
    for m in FENCE_RE.finditer(text):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()]))
        out.append(("code", m.group(1), m.group(2).strip("\n")))
        pos = m.end()
    if pos < len(text):
        out.append(("text", text[pos:]))
    return [b for b in out if b[0] == "code" or b[1].strip()]


# ---- what she feels, from what you say and what she is about to say --------------------------------------------
MOOD_USER = (
    ("love", r"\b(i love you|love you|luv u|you(?:'re| are) (?:so )?(?:the best|amazing|awesome|sweet|cute|wonderful)|my favou?rite)\b"),
    ("shy", r"\b(you(?:'re| are) (?:pretty|beautiful|gorgeous|cute)|sweetheart|darling|cutie|babe)\b"),
    ("laugh", r"\b(ha(?:ha)+|hehe+|lol|lmao|rofl|that(?:'s| is) funny|so funny)\b"),
    ("sad", r"\b(stupid|idiot|useless|dumb|shut up|hate you|you suck|worst|not working|doesn'?t work|didn'?t work|you failed)\b"),
    ("surprised", r"\b(wow|whoa|no way|oh my god|omg|unbelievable)\b"),
    ("excited", r"\b(let'?s go|yay|woohoo|finally|we did it|i (?:won|passed|got the job))\b"),
    ("happy", r"\b(thank(?:s| you)|thx|appreciate|good job|well done|nice work|great job|you did it|perfect|awesome|brilliant)\b"),
    ("sleepy", r"\b(good ?night|sleep well|i(?:'m| am) (?:so )?tired|time (?:for|to) (?:bed|sleep))\b"),
    ("wink", r"\b(see you (?:later|soon|tomorrow)|bye|goodbye|take care|catch you later)\b"),
    ("confused", r"\b(what do you mean|i don'?t understand|huh)\b"),
    ("happy", r"^(?:hi+|hello|hey+|good (?:morning|afternoon|evening))\b"),
)
MOOD_REPLY = (
    ("laugh", r"\b(ha ?ha+|hehe+|lol|that(?:'s| is) (?:a )?(?:funny|good one)|why did the|knock knock)\b"),
    ("sad", r"\b(sorry|apolog\w*|unfortunately|i can(?:'|no)t|i couldn'?t|couldn'?t find|can'?t find|isn'?t running|"
            r"failed|didn'?t work|something went wrong|that failed)\b"),
    ("love", r"\b(aww+|that(?:'s| is) so sweet|love you too|you(?:'re| are) (?:so )?sweet)\b"),
    ("surprised", r"\b(wow|whoa|oh my|no way|that(?:'s| is) (?:huge|incredible|surprising))\b"),
    ("excited", r"\b(congrat\w*|awesome|amazing|fantastic|wonderful|yay|woohoo|great news|brilliant|excellent|hooray)\b"),
    ("confused", r"\b(not sure|i(?:'m| am) not certain|i don'?t know|unclear|didn'?t catch|could you repeat|what do you mean|hmm+)\b"),
    ("shy", r"\b(you(?:'re| are) welcome|my pleasure|aw shucks)\b"),
    ("wink", r"\b(of course|sure thing|you got it|on it|consider it done|right away)\b"),
    ("happy", r"\b(opened|opening|done|all set|here you go|got it|playing|running in the background)\b"),
)
MOOD_RANK = {"happy": 1, "wink": 1, "sleepy": 1, "shy": 2, "confused": 2, "excited": 3, "surprised": 3, "love": 3,
             "laugh": 4, "sad": 4, "angry": 4}


def detect_mood(text: str, table) -> str:
    low = text.lower()
    for mood, pat in table:
        if re.search(pat, low):
            return mood
    return ""


class HUD(ctk.CTk):
    def __init__(self, ui: UIBridge, state: State, on_close, on_stop, on_mic):
        super().__init__(fg_color=ORB_BG)
        self.ui, self.app_state = ui, state
        self.on_close_cb, self.on_stop_cb, self.on_mic_cb = on_close, on_stop, on_mic
        self.on_text_cb = None            # set by AlyaApp: typed messages
        self.on_role_cb = None            # set by AlyaApp: role changes
        self.on_new_cb = None             # set by AlyaApp: "new chat" button
        self.level, self.kind, self.chat_open = 0.0, "listening", False
        self.rect = (0, 0, 0, 0)          # window position, used to black it out of screenshots
        self._drag, self._last = (0, 0), time.monotonic()
        self.attach_img, self.attach_text, self.attach_name = None, "", ""
        self.roles = dict(DEFAULT_ROLES)
        self.roles.update(load_custom_roles())
        self.current_role = "Default"
        try:
            self.scale = float(self._get_window_scaling())
        except Exception:
            self.scale = 1.0
        s = self.scale

        self.started = False              # False = welcome screen, True = conversation view
        self.msgs_data: list = []         # one dict per message row
        self._cur = None                  # assistant message currently streaming
        self._sys_notes: list = []
        self._typing = None               # (row, label) of the "thinking" dots
        self._fonts: dict = {}
        self._relayout_job = self._scroll_job = self._hint_job = None
        self._expanded, self._saved_geo, self._rs = False, None, None
        self._send_mode, self._chips_on, self._last_size = "", True, (0, 0)
        self._headline = HEADLINES["busy"]
        self._reply_rank = 0

        self.title(NAME)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.0)          # invisible until she shrinks into the little orb
        except tk.TclError:
            pass
        try:
            self.configure(highlightthickness=1, highlightbackground=BORDER)
        except Exception:
            pass
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.sw, self.sh = sw, sh
        self.win_w, self.win_h = HUD_W, int(min(HUD_H, (sh * 0.82) / s))
        try:
            d = json.loads(SIZE_FILE.read_text())
            self.win_w, self.win_h = int(d["w"]), int(d["h"])
        except Exception:
            pass
        self.win_w = int(max(HUD_MIN_W, min(self.win_w, sw / s - 20)))
        self.win_h = int(max(HUD_MIN_H, min(self.win_h, sh / s - 80)))
        self.full_h = self.win_h
        self.geometry(f"{self.win_w}x{self.win_h}+{int(sw - self.win_w * s - 20)}"
                      f"+{max(10, int((sh - self.win_h * s) / 2 - 20))}")
        self.bind("<Configure>", self._on_configure, add="+")
        self.bind("<Escape>", lambda e: self.close_chat(), add="+")

        # ---- header: avatar orb (after the first message) · title + status · window buttons ----------
        bar = tk.Frame(self, bg=ORB_BG)
        bar.pack(side="top", fill="x", padx=int(16 * s), pady=(int(10 * s), int(8 * s)))
        self.avatar = tk.Canvas(bar, width=int(38 * s), height=int(38 * s), bg=ORB_BG, highlightthickness=0)
        self.avatar_orb = make_canvas_orb(self.avatar, int(78 * s))
        self.title_box = tk.Frame(bar, bg=ORB_BG)
        self.title_box.pack(side="left")
        title = tk.Label(self.title_box, text=NAME, font=self._f(17, bold=True), fg=ORB_TEXT, bg=ORB_BG)
        title.pack(anchor="w")
        srow = tk.Frame(self.title_box, bg=ORB_BG)
        srow.pack(anchor="w")
        self.dot = tk.Label(srow, text="●", font=self._f(10), fg=C["muted"], bg=ORB_BG)
        self.dot.pack(side="left")
        self.status = tk.Label(srow, text="Starting…", font=self._f(12), fg=ORB_DIM, bg=ORB_BG)
        self.status.pack(side="left", padx=(int(5 * s), 0))
        for sym, cmd, hov in (("✕", self.on_close_cb, "#ffd9e2"), ("–", self.close_chat, ORB_FIELD),
                              ("□", self.toggle_expand, ORB_FIELD), ("＋", self._new_chat, ORB_FIELD)):
            ctk.CTkButton(bar, text=sym, width=30, height=30, corner_radius=15, fg_color="transparent",
                          hover_color=hov, text_color=ORB_DIM, font=(FONT, 14),
                          command=cmd).pack(side="right", padx=(0, 2))
        for w in (bar, self.title_box, title, srow, self.dot, self.status):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
        tk.Frame(self, bg="#e6e0ff", height=1).pack(side="top", fill="x")

        # ---- composer (packed before the body so it always keeps its space) -----------------------------
        self.composer = tk.Frame(self, bg=ORB_BG)
        self.composer.pack(side="bottom", fill="x", pady=(0, int(8 * s)))
        self.card = ctk.CTkFrame(self.composer, fg_color=ORB_PANEL, corner_radius=24, border_width=1,
                                 border_color=BORDER)
        self.card.pack(fill="x", padx=14, pady=(8, 4))
        self.attach_lbl = ctk.CTkLabel(self.card, text="", font=(FONT, 12), text_color=ORB_ACCENT, anchor="w",
                                       cursor="hand2")
        self.attach_lbl.bind("<Button-1>", lambda e: self._clear_attach())
        self.input_row = ctk.CTkFrame(self.card, fg_color="transparent")
        self.input_row.pack(fill="x", padx=8, pady=(8, 0))
        ctk.CTkButton(self.input_row, text="＋", width=34, height=34, corner_radius=17, font=(FONT, 18),
                      fg_color=ORB_FIELD, hover_color="#ddd5ff", text_color=ORB_ACCENT,
                      command=self._attach).pack(side="left", anchor="s")
        self.send_btn = ctk.CTkButton(self.input_row, text="➤", width=34, height=34, corner_radius=17,
                                      font=(FONT, 14), command=self._send_or_stop)
        self.send_btn.pack(side="right", anchor="s")
        self.entry_wrap = tk.Frame(self.input_row, bg=ORB_PANEL)
        self.entry_wrap.pack(side="left", fill="both", expand=True, padx=(2, 6))
        self.entry = ctk.CTkTextbox(self.entry_wrap, height=34, corner_radius=0, border_width=0,
                                    fg_color=ORB_PANEL, text_color=ORB_TEXT, wrap="word", font=(FONT, 14),
                                    activate_scrollbars=False)
        self.entry.pack(fill="x")
        try:
            self.entry._textbox.configure(padx=int(6 * s), pady=int(7 * s))
        except Exception:
            pass
        self.ph = tk.Label(self.entry_wrap, text=f"Message {NAME}…", bg=ORB_PANEL, fg=ORB_DIM, font=self._f(14),
                           bd=0, padx=0, pady=0, cursor="xterm")
        self.ph.bind("<Button-1>", self._focus_entry)
        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<KeyRelease>", self._on_key)
        self.entry.bind("<Button-1>", self._focus_entry)
        foot = ctk.CTkFrame(self.card, fg_color="transparent")
        foot.pack(fill="x", padx=12, pady=(2, 10))
        self.role_btn = ctk.CTkButton(foot, text="Default  ▾", width=96, height=26, corner_radius=13,
                                      font=(FONT, 12), fg_color=ORB_FIELD, hover_color="#ddd5ff",
                                      text_color=ORB_DIM, command=self._role_menu)
        self.role_btn.pack(side="left")
        self.screen_switch = ctk.CTkSwitch(foot, text="Screen", width=70, switch_width=32, switch_height=16,
                                           progress_color=ORB_ACCENT, font=(FONT, 12), text_color=ORB_DIM,
                                           command=self._screen_toggled)
        if AUTO_SCREEN != "off":
            self.screen_switch.select()
        self.screen_switch.pack(side="right")
        self.mic_switch = ctk.CTkSwitch(foot, text="Mic", width=56, switch_width=32, switch_height=16,
                                        progress_color=C["listening"], font=(FONT, 12), text_color=ORB_DIM,
                                        command=self._mic_toggled)
        self.mic_switch.select()
        self.mic_switch.pack(side="right", padx=(0, 12))
        for sw_ in (self.screen_switch, self.mic_switch):
            sw_.configure(fg_color="#d9d1f7", button_color="#ffffff", button_hover_color="#f3f0ff")
        self._hint_default = (f"Say “{NAME}” once, then just talk" if WAKE_WORD_REQUIRED else "Always listening")
        self.hint = tk.Label(self.composer, text=self._hint_default, font=self._f(11), fg=ORB_DIM, bg=ORB_BG)
        self.hint.pack(pady=(0, 0))

        # ---- body: welcome screen  /  scrolling conversation ---------------------------------------------
        self.body = tk.Frame(self, bg=ORB_BG)
        self.body.pack(side="top", fill="both", expand=True)
        self.body.bind("<Configure>", lambda e: self._schedule_relayout())
        self.welcome = tk.Frame(self.body, bg=ORB_BG)
        self.welcome.pack(fill="both", expand=True)
        self.hero = tk.Frame(self.welcome, bg=ORB_BG)
        self.hero.place(relx=0.5, rely=0.46, anchor="center", relwidth=1.0)
        self.orb_canvas = tk.Canvas(self.hero, height=int(ORB_H * s), bg=ORB_BG, highlightthickness=0)
        self.orb_canvas.pack(fill="x")
        self.orb = make_canvas_orb(self.orb_canvas, int(ORB_H * 1.3 * s))
        self.orb_canvas.bind("<ButtonPress-1>", self._drag_start)       # drag the window by the orb
        self.orb_canvas.bind("<B1-Motion>", self._drag_move)
        self.orb_canvas.bind("<Double-Button-1>", lambda e: self.close_chat())   # double-click = shrink
        self.head = tk.Canvas(self.hero, height=int(44 * s), bg=ORB_BG, highlightthickness=0)
        self.head.pack(fill="x")
        self.head.bind("<ButtonPress-1>", self._drag_start)
        self.head.bind("<B1-Motion>", self._drag_move)
        self.head.bind("<Configure>", lambda e: self._draw_headline(self._headline))
        self.note = tk.Label(self.hero, text=WELCOME_NOTE, font=self._f(13), fg=ORB_DIM, bg=ORB_BG,
                             justify="center", wraplength=int(340 * s))
        self.note.pack(pady=(0, int(12 * s)))
        self.chips = tk.Frame(self.hero, bg=ORB_BG)
        self.chips.pack(fill="x", padx=int(20 * s))
        self.chips.columnconfigure((0, 1), weight=1, uniform="chip")
        for i, (icon, label, prompt) in enumerate(SUGGESTIONS):
            ctk.CTkButton(self.chips, text=f"{icon}  {label}", height=40, corner_radius=16, fg_color=ORB_PANEL,
                          hover_color=ORB_FIELD, border_width=1, border_color=BORDER, text_color=ORB_TEXT,
                          font=(FONT, 12), anchor="w", command=lambda t=prompt: self._suggest(t)
                          ).grid(row=i // 2, column=i % 2, sticky="ew", padx=4, pady=4)
        self.msgs = ctk.CTkScrollableFrame(self.body, fg_color=ORB_BG, corner_radius=0,
                                           scrollbar_button_color="#d3caf7",
                                           scrollbar_button_hover_color=ORB_ACCENT)

        # ---- resize handles (the window has no title bar, so it gets its own edges + corner grip) ----------
        cur = (("size_we", "size_ns", "size_nw_se") if IS_WIN else
               ("resizeleftright", "resizeupdown", "resizebottomright") if IS_MAC else
               ("sb_h_double_arrow", "sb_v_double_arrow", "bottom_right_corner"))
        edge_r = self._edge(cur[0])
        edge_r.place(relx=1.0, rely=0.08, relheight=0.84, anchor="ne", width=5)
        edge_b = self._edge(cur[1])
        edge_b.place(relx=0.08, rely=1.0, relwidth=0.84, anchor="sw", height=5)
        grip = tk.Canvas(self, width=int(16 * s), height=int(16 * s), bg=ORB_BG, highlightthickness=0)
        try:
            grip.configure(cursor=cur[2])
        except tk.TclError:
            pass
        g = int(16 * s)
        for k in (4, 8, 12):
            grip.create_line(g - 2, g - k - 2, g - k - 2, g - 2, fill="#bdb2f0", width=1)
        grip.place(relx=1.0, rely=1.0, anchor="se")
        for wdg, mode in ((edge_r, "x"), (edge_b, "y"), (grip, "xy")):
            wdg.bind("<ButtonPress-1>", lambda e, m=mode: self._rs_start(e, m))
            wdg.bind("<B1-Motion>", self._rs_move)
            wdg.bind("<ButtonRelease-1>", self._rs_end)

        self._update_ph()
        self._refresh_send()
        self._draw_headline(self._headline)
        self.mini = MiniOrb(self)
        self.after(250, self._start_mini)
        self.after(40, self._pump)
        self.after(60, self._animate)

    # ---- small helpers ----------------------------------------------------------------------------------
    def _f(self, n: int, bold: bool = False, mono: bool = False) -> tkfont.Font:
        """Cached pixel-size font (must stay referenced, or Tk deletes it)."""
        key = (n, bold, mono)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(family=MONO if mono else FONT, size=-max(1, int(round(n * self.scale))),
                                           weight="bold" if bold else "normal")
        return self._fonts[key]

    def _edge(self, cursor: str) -> tk.Frame:
        try:
            return tk.Frame(self, bg=ORB_BG, cursor=cursor)
        except tk.TclError:
            return tk.Frame(self, bg=ORB_BG)

    def _round_window(self):
        """Windows 11: ask for softly rounded corners on the borderless window."""
        if not IS_WIN:
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id()
            v = ctypes.c_int(2)                                   # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(v), ctypes.sizeof(v))
        except Exception:
            pass

    # ---- plumbing ---------------------------------------------------------------------------------------
    def _on_configure(self, e):
        if e.widget is not self or not self.chat_open:
            return
        self.rect = (self.winfo_x(), self.winfo_y(), self.winfo_width(), self.winfo_height())
        if (e.width, e.height) != self._last_size and e.width > 200:
            self._last_size = (e.width, e.height)
            self.win_w, self.win_h = int(round(e.width / self.scale)), int(round(e.height / self.scale))

    def _pump(self):
        try:
            while True:
                fn, a, k = self.ui.q.get_nowait()
                try:
                    fn(*a, **k)
                except Exception as e:
                    _log(f"[hud] {e}")
        except queue.Empty:
            pass
        if not self.app_state.shutdown.is_set():
            self.after(40, self._pump)

    def _animate(self):
        if self.app_state.shutdown.is_set():
            return
        now = time.monotonic()
        dt, self._last = min(0.1, now - self._last), now
        try:
            state, lvl = KIND_TO_ORB.get(self.kind, "idle"), min(1.0, self.level)
            if self.chat_open:
                (self.avatar_orb if self.started else self.orb).step(dt, state, lvl)
                if self._typing is not None:
                    self._tick_typing(now)
            else:
                self.mini.tick(dt, state, lvl)
        except Exception as e:
            _log(f"[orb] {e}")
        self.after(int(1000 / ORB_FPS), self._animate)

    def _draw_headline(self, text: str):
        c = self.head
        c.delete("all")
        avail = max(c.winfo_width(), 120) - int(24 * self.scale)
        size = 22
        while size > 13 and sum(self._f(size, bold=True).measure(ch) for ch in text) > avail:
            size -= 1
        f = self._f(size, bold=True)
        total = sum(f.measure(ch) for ch in text)
        x = (max(c.winfo_width(), 100) - total) / 2
        y = max(c.winfo_height(), 20) / 2
        c1, c2, n = _rgb("#8a4dff"), _rgb("#4f6bff"), max(1, len(text) - 1)
        for i, ch in enumerate(text):
            c.create_text(x, y, text=ch, anchor="w", font=f, fill=_hex(_mix(c1, c2, i / n)))
            x += f.measure(ch)

    def _drag_start(self, e):
        self._drag = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _drag_move(self, e):
        self.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _focus_entry(self, _e=None):
        try:
            self.focus_force()
            self.entry.focus_set()
        except Exception:
            pass

    def _mic_toggled(self):
        self.on_mic_cb(bool(self.mic_switch.get()))
        self._refresh_send()

    def _screen_toggled(self):
        global AUTO_SCREEN
        AUTO_SCREEN = "always" if self.screen_switch.get() else "off"

    def _start_mini(self):
        self.withdraw()
        try:
            self.attributes("-alpha", HUD_ALPHA)
        except tk.TclError:
            pass
        self.mini.show()

    # ---- open / close / resize ----------------------------------------------------------------------------
    def open_chat(self):
        '''Double-click on the little orb: open the full window right where the orb is.'''
        if self.chat_open:
            return
        s, m = self.scale, self.mini
        w, h = int(self.win_w * s), int(self.win_h * s)
        x = int(max(8, min(self.sw - w - 8, m.x + m.px * 0.9 - w)))
        y = int(max(8, min(self.sh - h - 48, m.y + m.px * 0.9 - h)))
        self.geometry(f"{self.win_w}x{self.win_h}+{x}+{y}")
        self.deiconify()
        self.attributes("-topmost", True)
        self.lift()
        m.hide()
        self.chat_open = True
        self.rect = (x, y, w, h)
        self.after(150, self._focus_entry)
        self.after(60, self._round_window)
        self._schedule_relayout()

    def close_chat(self):
        '''Shrink back to the little orb (it reappears at the window's bottom-right corner).'''
        if not self.chat_open:
            return
        x, y, w, h = self.winfo_x(), self.winfo_y(), self.winfo_width(), self.winfo_height()
        self.chat_open = False
        self.withdraw()
        self.mini.show(x + w - self.mini.px * 0.9, y + h - self.mini.px * 0.9)

    def toggle_expand(self):
        """□ button: grow the chat to a roomy reading size (anchored bottom-right) and back."""
        s = self.scale
        ow, oh = self.winfo_width(), self.winfo_height()
        if self._expanded and self._saved_geo:
            w, h = self._saved_geo
            self._expanded = False
        else:
            self._saved_geo = (self.win_w, self.win_h)
            w, h = int(min(980, self.sw / s - 40)), int(min(900, self.sh / s - 100))
            self._expanded = True
        nx = int(max(8, min(self.sw - int(w * s) - 8, self.winfo_x() + ow - int(w * s))))
        ny = int(max(8, min(self.sh - int(h * s) - 48, self.winfo_y() + oh - int(h * s))))
        self.win_w, self.win_h = w, h
        self.geometry(f"{w}x{h}+{nx}+{ny}")
        self._schedule_relayout()

    def _rs_start(self, e, mode: str):
        self._rs = (e.x_root, e.y_root, self.winfo_width(), self.winfo_height(), mode)

    def _rs_move(self, e):
        if not self._rs:
            return
        x0, y0, w0, h0, mode = self._rs
        s = self.scale
        w = w0 + (e.x_root - x0) if "x" in mode else w0
        h = h0 + (e.y_root - y0) if "y" in mode else h0
        w = max(int(HUD_MIN_W * s), min(w, self.sw))
        h = max(int(HUD_MIN_H * s), min(h, self.sh))
        self.win_w, self.win_h = int(w / s), int(h / s)
        self._expanded = False
        self.geometry(f"{self.win_w}x{self.win_h}")

    def _rs_end(self, _e):
        self._rs = None
        try:
            SIZE_FILE.write_text(json.dumps({"w": self.win_w, "h": self.win_h}))
        except Exception:
            pass

    def toggle_mic(self):
        on = not self.app_state.mic_enabled.is_set()
        self.set_mic_switch(on)
        self.on_mic_cb(on)

    def hide_for_capture(self, ev: threading.Event):
        ev.set()                      # no longer needed: her window is blacked out of screenshots instead

    def show_after_capture(self):
        pass

    # ---- responsive layout --------------------------------------------------------------------------------
    def _metrics(self):
        """(message column width, side padding) in logical px for the current window width."""
        w = max(self.body.winfo_width(), 240) / self.scale
        col = max(200.0, min(float(CHAT_MAX_W), w - 40))
        return col, max(10.0, (w - col) / 2 - 8)

    def _schedule_relayout(self):
        if self._relayout_job is None:
            self._relayout_job = self.after(40, self._relayout)

    def _relayout(self):
        self._relayout_job = None
        s = self.scale
        bw, bh = self.body.winfo_width() / s, self.body.winfo_height() / s
        if bw < 120:
            return
        try:                                                    # composer stays centred on wide windows
            self.card.pack(fill="x", padx=int(max(14.0, (bw - CHAT_MAX_W) / 2)), pady=(8, 4))
        except Exception:
            pass
        if not self.started:
            self.orb_canvas.configure(height=int(max(70.0, min(float(ORB_H), bh - 230)) * s))
            show_chips = bh >= 330
            if show_chips and not self._chips_on:
                self.chips.pack(fill="x", padx=int(20 * s))
            elif not show_chips and self._chips_on:
                self.chips.pack_forget()
            self._chips_on = show_chips
            self.note.configure(wraplength=int(max(160.0, bw - 60) * s))
            self._draw_headline(self._headline)
            return
        col, pad = self._metrics()
        for m in self.msgs_data:
            self._fit(m, col, pad)
        if self._typing is not None:
            self._typing[0].pack_configure(padx=int(pad * s))

    def _fit(self, m: dict, col: float, pad: float):
        s = self.scale
        try:
            m["row"].pack_configure(padx=int(pad * s))
            for lbl, frac, sub in m["wraps"]:
                lbl.configure(wraplength=max(60, int((col * frac - sub) * s)))
        except tk.TclError:
            pass

    def _at_bottom(self) -> bool:
        if not self.started:
            return True
        try:
            return self.msgs._parent_canvas.yview()[1] >= 0.96
        except Exception:
            return True

    def _scroll_soon(self, stick: bool = True):
        if stick and self._scroll_job is None:
            self._scroll_job = self.after(25, self._scroll_end)

    def _scroll_end(self):
        self._scroll_job = None
        try:
            self.msgs.update_idletasks()
            self.msgs._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    # ---- composer ---------------------------------------------------------------------------------------------
    def _update_ph(self):
        if self.entry.get("1.0", "end-1c"):
            self.ph.place_forget()
        else:
            s = self.scale
            self.ph.place(x=int(8 * s), y=int(8 * s))
            self.ph.lift()

    def _autosize(self):
        try:
            n = self.entry._textbox.count("1.0", "end", "displaylines")
            if isinstance(n, (tuple, list)):
                n = n[0] if n else 1
            lines = int(n) if n else 1
        except Exception:
            lines = int(self.entry.index("end-1c").split(".")[0])
        self.entry.configure(height=14 + 20 * max(1, min(6, lines)))

    def _refresh_send(self):
        has = bool(self.entry.get("1.0", "end-1c").strip()) or bool(self.attach_img or self.attach_text)
        busy = self.kind in ("speaking", "thinking")
        mic_on = bool(self.mic_switch.get())
        mode = "send" if has else ("stop" if busy else ("mic" if mic_on else "mic_off"))
        if mode == self._send_mode:
            return
        self._send_mode = mode
        if mode == "send":
            self.send_btn.configure(text="➤", fg_color=ORB_ACCENT, hover_color="#6a48e8", text_color="#ffffff")
        elif mode == "stop":
            self.send_btn.configure(text="■", fg_color=ORB_FIELD, hover_color="#ddd5ff", text_color=ORB_ACCENT)
        elif mode == "mic":
            self.send_btn.configure(text="🎤", fg_color=ORB_ACCENT, hover_color="#6a48e8", text_color="#ffffff")
        else:
            self.send_btn.configure(text="🎤", fg_color="#cfc8ee", hover_color="#bfb6e6", text_color="#ffffff")

    def _on_key(self, _e=None):
        self._update_ph()
        self._autosize()
        self._refresh_send()

    def _on_return(self, e):
        if e.state & 0x0001:            # Shift+Enter = new line
            return None
        self._send()
        return "break"

    def _send_or_stop(self):
        if self._send_mode == "stop":
            self.on_stop_cb()
        elif self._send_mode in ("mic", "mic_off"):
            self.toggle_mic()
        else:
            self._send()

    def _suggest(self, text: str):
        if self.on_text_cb:
            self.on_text_cb(text, None)

    # ---- roles -----------------------------------------------------------------------------------------------
    def _build_roles(self):
        self.role_btn.configure(text=f"{self.current_role}  ▾")

    def _role_menu(self):
        m = tk.Menu(self, tearoff=0, bg=ORB_PANEL, fg=ORB_TEXT, activebackground=ORB_ACCENT,
                    activeforeground="#ffffff", bd=0, font=(FONT, 10))
        for name in self.roles:
            m.add_command(label=("✓  " if name == self.current_role else "     ") + name,
                          command=lambda n=name: self._pick_role(n))
        m.add_separator()
        m.add_command(label="＋  Add role…", command=self._add_role)
        try:
            m.tk_popup(self.role_btn.winfo_rootx(), self.role_btn.winfo_rooty() + self.role_btn.winfo_height() + 2)
        finally:
            m.grab_release()

    def _pick_role(self, name: str):
        self.current_role = name
        self._build_roles()
        if self.on_role_cb:
            self.on_role_cb(name, self.roles.get(name, ""))

    def _add_role(self):
        self.attributes("-topmost", False)
        try:
            name = (ctk.CTkInputDialog(text="Name of the new role (for example: Chef)", title="Add role").get_input() or "").strip()
            if not name:
                return
            desc = (ctk.CTkInputDialog(text=f"How should {NAME} behave as {name}?", title="Add role").get_input() or "").strip()
        finally:
            self.attributes("-topmost", True)
        self.roles[name] = desc or f"Answer as an expert {name}."
        save_custom_roles(self.roles)
        self._pick_role(name)

    # ---- typing + attachments -------------------------------------------------------------------------------
    def _attach(self):
        self.attributes("-topmost", False)
        try:
            path = filedialog.askopenfilename(parent=self, title="Attach an image or text file")
        finally:
            self.attributes("-topmost", True)
        if not path:
            return
        p = Path(path)
        try:
            self._clear_attach()
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
                self.attach_img = Brain.to_jpeg(Image.open(path).convert("RGB"))
            else:
                self.attach_text = p.read_text(encoding="utf-8", errors="ignore")[:6000]
            self.attach_name = p.name
            self.attach_lbl.configure(text=f"📎 {p.name}   ✕ remove")
            self.attach_lbl.pack(fill="x", padx=18, pady=(8, 0), before=self.input_row)
            self._refresh_send()
        except Exception as e:
            self.add_system(f"Couldn't attach that file: {e}")

    def _clear_attach(self):
        self.attach_img, self.attach_text, self.attach_name = None, "", ""
        self.attach_lbl.pack_forget()
        self._refresh_send()

    def _send(self):
        text = self.entry.get("1.0", "end-1c").strip()
        img, extra, name = self.attach_img, self.attach_text, self.attach_name
        if not (text or img or extra) or not self.on_text_cb:
            return
        if extra:
            text = f"{text}\n\n[Attached file: {name}]\n{extra}".strip()
        self.entry.delete("1.0", "end")
        self._clear_attach()
        self._autosize()
        self._update_ph()
        self._refresh_send()
        self.on_text_cb(text or "What is in this image?", img)

    def _new_chat(self):
        if self.on_new_cb:
            self.on_new_cb()
        else:
            self.clear_chat()

    def _copy(self, text: str, widget: tk.Label):
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()
            old = widget.cget("text")
            widget.configure(text="Copied ✓", fg=C["listening"])
            self.after(1200, lambda: self._uncopy(widget, old))
        except Exception:
            pass

    @staticmethod
    def _uncopy(widget: tk.Label, text: str):
        try:
            widget.configure(text=text, fg=ORB_DIM)
        except Exception:
            pass

    # ---- conversation widgets ---------------------------------------------------------------------------------
    def _start_chat(self):
        """First message: swap the welcome screen for the conversation view."""
        if self.started:
            return
        self.started = True
        self.welcome.pack_forget()
        self.msgs.pack(fill="both", expand=True, padx=(0, 4))
        self.avatar.pack(side="left", padx=(0, int(10 * self.scale)), before=self.title_box)
        notes, self._sys_notes = self._sys_notes, []
        for n in notes:
            self._add_sys_row(n)
        self._schedule_relayout()

    def _new_row(self, kind: str, tight: bool = False) -> dict:
        self._hide_typing()
        s = self.scale
        row = tk.Frame(self.msgs, bg=ORB_BG)
        col, pad = self._metrics()
        row.pack(fill="x", padx=int(pad * s), pady=int((3 if tight else 7) * s))
        m = {"kind": kind, "row": row, "wraps": [], "text": ""}
        self.msgs_data.append(m)
        if len(self.msgs_data) > 250:                           # keep the window light on very long chats
            self.msgs_data.pop(0)["row"].destroy()
        return m

    def _fit_row(self, m: dict):
        col, pad = self._metrics()
        self._fit(m, col, pad)

    def _add_sys_row(self, text: str):
        m = self._new_row("sys", tight=True)
        lbl = tk.Label(m["row"], text=text, font=self._f(12), fg=ORB_DIM, bg=ORB_BG, justify="center")
        lbl.pack()
        m["wraps"].append((lbl, 1.0, 20))
        self._fit_row(m)

    def _code_block(self, parent: tk.Frame, lang: str, code: str, m: dict):
        s = self.scale
        box = ctk.CTkFrame(parent, fg_color=CODE_BG, corner_radius=12, border_width=1, border_color=BORDER)
        box.pack(fill="x", pady=6)
        top = tk.Frame(box, bg=CODE_BG)
        top.pack(fill="x", padx=int(14 * s), pady=(int(8 * s), 0))
        tk.Label(top, text=lang or "code", font=self._f(11), fg=ORB_DIM, bg=CODE_BG).pack(side="left")
        cp = tk.Label(top, text="Copy", font=self._f(11), fg=ORB_DIM, bg=CODE_BG, cursor="hand2")
        cp.pack(side="right")
        cp.bind("<Button-1>", lambda e, c=code, w=cp: self._copy(c, w))
        lbl = tk.Label(box, text=code, font=self._f(13, mono=True), fg="#3a2f7a", bg=CODE_BG, justify="left",
                       anchor="w")
        lbl.pack(fill="x", padx=int(14 * s), pady=(int(4 * s), int(12 * s)))
        m["wraps"].append((lbl, 1.0, 40 + 28))

    def _show_typing(self):
        if self._typing is not None or not self.started:
            return
        s = self.scale
        row = tk.Frame(self.msgs, bg=ORB_BG)
        col, pad = self._metrics()
        row.pack(fill="x", padx=int(pad * s), pady=int(7 * s))
        lbl = tk.Label(row, text="●  ○  ○", font=self._f(13), fg=ORB_ACCENT, bg=ORB_BG)
        lbl.pack(side="left", padx=(int(38 * s), 0))
        self._typing = (row, lbl)
        self._scroll_soon(True)

    def _tick_typing(self, now: float):
        frames = ("●  ○  ○", "○  ●  ○", "○  ○  ●")
        txt = frames[int(now * 3.5) % 3]
        try:
            if self._typing[1].cget("text") != txt:
                self._typing[1].configure(text=txt)
        except Exception:
            pass

    def _hide_typing(self):
        if self._typing is not None:
            try:
                self._typing[0].destroy()
            except Exception:
                pass
            self._typing = None

    # ---- feelings ---------------------------------------------------------------------------------------------
    def _faces(self) -> list:
        """Every face she is drawn with right now (big welcome face, header avatar, little desktop orb)."""
        found = []
        mini = getattr(self, "mini", None)
        for holder in (getattr(self, "orb", None), getattr(self, "avatar_orb", None), getattr(mini, "cv_orb", None), mini):
            g = getattr(holder, "glass", None)
            if g is not None and hasattr(g, "set_mood"):
                found.append(g)
        return found

    def set_mood(self, name: str, secs: float | None = None):
        for g in self._faces():
            g.set_mood(name, secs)

    def _react(self, text: str):
        """She reacts while she answers: laughs at jokes, gets sad when she can't do something, and so on."""
        mood = detect_mood(text, MOOD_REPLY)
        if mood and MOOD_RANK.get(mood, 1) > self._reply_rank:
            self._reply_rank = MOOD_RANK[mood]
            self.set_mood(mood)

    # ---- display API (always called through UIBridge) --------------------------------------------------------
    def set_status(self, text: str, kind: str):
        self.kind = kind
        self.status.configure(text=text)
        self.dot.configure(fg=STATUS_COLORS.get(kind, C["muted"]))
        head = text[:36] if kind == "error" else HEADLINES.get(kind, text)
        if head != self._headline:
            self._headline = head
            self._draw_headline(head)
        if kind == "thinking" and text.lower().startswith("thinking"):
            self._show_typing()
        else:
            self._hide_typing()
        self._refresh_send()

    def log_heard(self, text: str, accepted: bool):
        t = text if len(text) < 40 else text[:39] + "…"
        self.hint.configure(text=("▸ " + t) if accepted else ("· " + t + "  (ignored)"))
        if self._hint_job:
            self.after_cancel(self._hint_job)
        self._hint_job = self.after(8000, lambda: self.hint.configure(text=self._hint_default))

    def add_user(self, text: str):
        self._start_chat()
        mood = detect_mood(text, MOOD_USER)       # she reacts to what you said
        if mood:
            self.set_mood(mood)
        s = self.scale
        m = self._new_row("user")
        bub = ctk.CTkFrame(m["row"], fg_color=USER_BUBBLE, corner_radius=18)
        bub.pack(side="right")
        lbl = tk.Label(bub, text=text if len(text) < 800 else text[:800] + "…", bg=USER_BUBBLE, fg=ORB_TEXT,
                       font=self._f(14), justify="left", anchor="w")
        lbl.pack(padx=int(15 * s), pady=int(10 * s))
        m["wraps"].append((lbl, 0.84, 32))
        self._fit_row(m)
        if self.app_state.thinking.is_set():
            self._show_typing()
        self._scroll_soon(True)

    def begin_assistant(self):
        if self._cur is not None:
            self.end_assistant()
        self._reply_rank = 0
        self._start_chat()
        s = self.scale
        m = self._new_row("alya")
        av = tk.Canvas(m["row"], width=int(28 * s), height=int(28 * s), bg=ORB_BG, highlightthickness=0)
        av.create_oval(1, 1, int(27 * s), int(27 * s), fill="#ece6ff", outline="#cfc3ff")
        av.create_text(int(14 * s), int(14 * s), text="✦", fill="#7a5cff", font=self._f(13))
        av.pack(side="left", anchor="n", padx=(0, int(10 * s)))
        body = tk.Frame(m["row"], bg=ORB_BG)
        body.pack(side="left", fill="x", expand=True, anchor="n")
        lbl = tk.Label(body, text="", bg=ORB_BG, fg=ORB_TEXT, font=self._f(14), justify="left", anchor="w")
        lbl.pack(fill="x", pady=(int(3 * s), 0))
        m["body"], m["stream"] = body, lbl
        m["wraps"].append((lbl, 1.0, 40))
        self._fit_row(m)
        self._cur = m
        self._scroll_soon(True)

    def append_assistant(self, chunk: str):
        if self._cur is None:
            self.begin_assistant()
        m = self._cur
        m["text"] += chunk
        stick = self._at_bottom()
        try:
            m["stream"].configure(text=_md_light(m["text"]))
        except tk.TclError:
            return
        self._react(m["text"])
        self._scroll_soon(stick)

    def end_assistant(self):
        m, self._cur = self._cur, None
        if m is None:
            return
        text = m["text"].strip()
        if not text:                                           # cancelled before any words: drop the empty row
            try:
                m["row"].destroy()
                self.msgs_data.remove(m)
            except Exception:
                pass
            return
        self._react(text)
        stick, s = self._at_bottom(), self.scale
        try:
            blocks = _split_blocks(text)
            if len(blocks) == 1 and blocks[0][0] == "text":
                m["stream"].configure(text=_md_light(text))
            else:                                              # re-render with proper code blocks
                m["stream"].destroy()
                m["wraps"].clear()
                for b in blocks:
                    if b[0] == "code":
                        self._code_block(m["body"], b[1], b[2], m)
                    else:
                        lbl = tk.Label(m["body"], text=_md_light(b[1]), bg=ORB_BG, fg=ORB_TEXT, font=self._f(14),
                                       justify="left", anchor="w")
                        lbl.pack(fill="x", pady=(int(3 * s), 0))
                        m["wraps"].append((lbl, 1.0, 40))
            act = tk.Frame(m["body"], bg=ORB_BG)
            act.pack(fill="x", pady=(int(4 * s), 0))
            cp = tk.Label(act, text="Copy", font=self._f(11), fg=ORB_DIM, bg=ORB_BG, cursor="hand2")
            cp.pack(side="left")
            cp.bind("<Button-1>", lambda e, t=text, w=cp: self._copy(t, w))
            cp.bind("<Enter>", lambda e, w=cp: w.configure(fg=ORB_TEXT))
            cp.bind("<Leave>", lambda e, w=cp: w.configure(fg=ORB_DIM))
            self._fit_row(m)
        except tk.TclError:
            return
        self._scroll_soon(stick)

    def add_system(self, text: str):
        if not self.started:                                   # before the first message: show under the headline
            self._sys_notes = (self._sys_notes + [text])[-3:]
            self.note.configure(text=text)
            return
        stick = self._at_bottom()
        self._add_sys_row(text)
        self._scroll_soon(stick)

    def clear_chat(self):
        self._hide_typing()
        self._cur = None
        for m in self.msgs_data:
            try:
                m["row"].destroy()
            except Exception:
                pass
        self.msgs_data.clear()
        self._sys_notes.clear()
        if self.started:
            self.started = False
            self.msgs.pack_forget()
            self.avatar.pack_forget()
            self.welcome.pack(fill="both", expand=True)
            self.note.configure(text=WELCOME_NOTE)
            self._schedule_relayout()

    def set_mic_switch(self, on: bool):
        self.mic_switch.select() if on else self.mic_switch.deselect()
        self._refresh_send()


# ═════════════════════════════════════════════════════════════════════════════
#  APP CONTROLLER
# ═════════════════════════════════════════════════════════════════════════════
class AlyaApp:
    def __init__(self):
        self.state = State()
        self.ui = UIBridge()
        self.hud = HUD(self.ui, self.state, self.close, self.stop_speaking, self.set_mic)
        self.role_text = ""
        self.hud.on_text_cb = self.submit_text
        self.hud.on_role_cb = self.set_role
        self.hud.on_new_cb = self.new_chat
        self.speaker = Speaker(self.state, self.refresh_status, self.notify)
        self.brain = Brain(self)
        start_app_scan()                  # learn which apps are installed (cached; quick after the first run)
        self.stt = Transcriber(self)
        self.recognizer = sr.Recognizer()
        self.stop_listening = None
        self._ambient, self._echo, self._loud, self._was_speaking = 300.0, 0.0, 0.0, False
        self.barge_t = 0.0
        self.session_on, self.last_cmd_t = False, 0.0
        self._frags, self._frag_timer, self._frag_lock = [], None, threading.Lock()
        self.gmail_monitor = None
        self.whatsapp = None
        self.system_monitor = None

    # ---- helpers used by every thread ----------------------------------------
    def refresh_status(self):
        s = self.state
        if self.speaker.busy():
            st = ("Speaking...", "speaking")
        elif s.thinking.is_set():
            st = ("Thinking...", "thinking")
        elif s.transcribing.is_set():
            st = ("Transcribing...", "thinking")
        elif not s.ready.is_set():
            st = ("Calibrating mic...", "busy")
        elif not s.mic_enabled.is_set():
            st = ("Mic muted", "muted")
        else:
            st = ("Listening...", "listening")
        self.ui.post(self.hud.set_status, *st)

    def notify(self, text: str, speak: str | bool = False):
        self.ui.post(self.hud.add_system, text)
        if speak:
            self.speaker.say(speak if isinstance(speak, str) else text)

    def say_local(self, text: str):
        if not text:
            return
        self.ui.post(self.hud.begin_assistant)
        self.ui.post(self.hud.append_assistant, text)
        self.ui.post(self.hud.end_assistant)
        self.speaker.say(text)

    def submit_text(self, text: str, image: bytes | None = None):
        """Typed message from the input bar (no wake word needed)."""
        self.session_on, self.last_cmd_t = True, time.monotonic()
        if self.speaker.busy():
            self.stop_speaking()
        self._submit((text, image) if image else text)

    def set_role(self, name: str, text: str):
        self.role_text = text

    def new_chat(self):
        """'+' button: wipe the on-screen chat and Alya's short-term memory."""
        self.brain.history.clear()
        self.hud.clear_chat()

    def stop_speaking(self):
        _tl_mark("user_interrupt")
        self.state.cancel.set()
        self.speaker.stop()
        self.state.speaking.clear()
        self.refresh_status()

    def set_mic(self, on: bool):
        (self.state.mic_enabled.set if on else self.state.mic_enabled.clear)()
        self.refresh_status()

    def quit_soon(self):
        deadline = time.monotonic() + 6
        time.sleep(0.4)
        while self.speaker.busy() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.ui.post(self.close)

    def close(self):
        self.state.shutdown.set()
        self.speaker.stop()
        try:
            if self.stop_listening:
                self.stop_listening(wait_for_stop=False)
        except Exception:
            pass
        self.hud.destroy()

    # ---- microphone ---------------------------------------------------------
    def _gated(self) -> bool:
        """True while Alya is busy or talking, so she never hears herself."""
        s = self.state
        return (not s.mic_enabled.is_set() or self.speaker.busy() or s.thinking.is_set()
                or time.monotonic() - s.last_spoke_end < 0.6)

    def _submit(self, item):
        """Every command enters here, from speech or typing. 'Stop' is handled on arrival, not after the running task."""
        text = item[0] if isinstance(item, tuple) else item
        interp = alya_interpret.interpret(text or "")
        if interp.cancel_requested:
            self.brain.cancel_active()
            if not interp.remainder.strip():
                return
            item = interp.remainder
        self.brain.cmd_q.put(item)

    def _dispatch(self, command: str):
        """Hold a command briefly: if you pause mid-sentence, the next piece is glued on before she acts."""
        _tl_mark("dispatch", chars=len(command))
        low = command.lower().strip(" .!?,")
        if (MERGE_WAIT <= 0 or (CONDITIONAL_MERGE and not alya_transcript.needs_merge_wait(command))
                or self.brain.pending is not None or low in YES or low in NO
                or STOP_RE.match(low)):
            self._flush_frags(command)
            return
        with self._frag_lock:
            self._frags.append(command)
            if self._frag_timer:
                self._frag_timer.cancel()
            self._frag_timer = threading.Timer(MERGE_WAIT, self._flush_frags)
            self._frag_timer.daemon = True
            self._frag_timer.start()

    def _flush_frags(self, extra: str = ""):
        with self._frag_lock:
            if self._frag_timer:
                self._frag_timer.cancel()
                self._frag_timer = None
            parts, self._frags = self._frags + ([extra] if extra else []), []
        text = " ".join(parts).strip()
        _tl_mark("command_ready", chars=len(text))
        if text:
            self._submit(text)

    def _on_level(self, buf: bytes, rate: int):
        """Runs on every mic chunk. If you start talking over her, she stops."""
        try:
            s = self.state
            rms = chunk_rms(buf)
            self.hud.level = max(0.0, min(1.0, (rms - self._ambient) / 3500.0))
            if not s.speaking.is_set():
                self._was_speaking, self._loud = False, 0.0
                if not s.thinking.is_set():                     # learn the room's background level
                    self._ambient = 0.97 * self._ambient + 0.03 * min(rms, self._ambient * 3 + 200)
                return
            if not self._was_speaking:
                self._was_speaking, self._echo = True, rms
            if not BARGE_IN or not s.mic_enabled.is_set():
                return
            limit = max(self._ambient * 3.5, self._echo * BARGE_RATIO, 500.0)
            if rms > limit:
                self._loud += len(buf) / (2.0 * rate)
                if self._loud >= BARGE_HOLD:
                    self._loud = 0.0
                    self.barge_t = time.monotonic()
                    _log("[barge] your speech stopped the reply. level", round(rms), "limit", round(limit))
                    self.stop_speaking()
            else:
                self._loud = 0.0
                self._echo = 0.95 * self._echo + 0.05 * rms
        except Exception as e:
            _log(f"[barge] {e}")

    def _on_audio(self, _recognizer, audio: sr.AudioData):
        try:
            remember_external_window()
            seconds = len(audio.frame_data) / (audio.sample_rate * audio.sample_width)
            if seconds < MIN_PHRASE_SECONDS or not alya_plan.allow_capture(time.monotonic(), self.barge_t, self._gated()):
                return
            if self.barge_t and time.monotonic() - self.barge_t < 25:
                keep = time.monotonic() - self.barge_t + 0.5     # only the part after you interrupted her
                if keep < seconds:
                    w = audio.sample_width
                    n = int(keep * audio.sample_rate * w) // w * w
                    audio = sr.AudioData(audio.frame_data[-n:], audio.sample_rate, w)
            self.barge_t = 0.0
            _tl_mark("phrase_captured", seconds=round(seconds, 2))
            self.stt.audio_q.put(audio)
        except Exception as e:
            _log(f"[mic] {e}")

    def _start_listening(self):
        self.refresh_status()
        try:
            mic = BargeMic(self._on_level)
        except Exception as e:
            self.notify(f"No usable microphone ({e}). Is PyAudio installed?", speak=False)
            self.ui.post(self.hud.set_status, "No microphone", "error")
            return
        r = self.recognizer
        r.dynamic_energy_threshold = True
        r.dynamic_energy_ratio = 1.8
        r.pause_threshold = PAUSE_THRESHOLD
        r.non_speaking_duration = min(0.5, PAUSE_THRESHOLD)
        try:
            with mic as source:
                r.adjust_for_ambient_noise(source, duration=CALIBRATION_SECONDS)
            r.energy_threshold = max(r.energy_threshold * 1.15, INITIAL_ENERGY_FLOOR)
            self.stop_listening = r.listen_in_background(mic, self._on_audio, phrase_time_limit=PHRASE_TIME_LIMIT)
        except Exception as e:
            self.notify(f"Microphone error: {e}")
            self.ui.post(self.hud.set_status, "Mic error", "error")
            return
        self.state.ready.set()
        self.refresh_status()
        greeting = (f"{NAME} online. Say my name once, then just talk." if WAKE_WORD_REQUIRED
                    else f"{NAME} online and listening.")
        self.notify(greeting, speak=greeting)

    # ---- heard text -> command ------------------------------------------------
    def on_heard(self, text: str):
        clean = text.strip()
        if len(clean) < 2 or clean.lower().strip(" .!?,") in NOISE:
            return
        now = time.monotonic()
        m = WAKE_RE.search(clean)
        in_session = self.session_on and now - max(self.last_cmd_t, self.state.last_spoke_end) < SESSION_SECONDS
        if WAKE_WORD_REQUIRED and not (m or in_session):
            self.ui.post(self.hud.log_heard, clean, False)
            return
        self.session_on, self.last_cmd_t = True, now
        self.ui.post(self.hud.log_heard, clean, True)
        command = (clean[:m.start()] + " " + clean[m.end():]).strip(" ,.!?") if m else clean
        for pat, fix in FIX_WORDS.items():
            command = re.sub(pat, fix, command, flags=re.I)
        if not command:
            self.say_local("Yes?")
            return
        if command.lower().strip(" .!?,") in SLEEP_PHRASES:
            self.session_on = False
            self.say_local(f"Okay. Say {NAME} when you need me.")
            return
        self._dispatch(command)

    # ---- go ---------------------------------------------------------------------
    # ---- background services: Gmail, WhatsApp, reminders ----------------------------
    def _background_notice(self, text: str, speak=False):
        self.notify(text, speak=speak or False)

    def start_gmail_monitor(self):
        if self.gmail_monitor is not None:
            return
        store = memory()
        if not alya_gmail.status()["signed_in"] or not store.get_pref("gmail_monitor", True):
            return
        self.gmail_monitor = alya_gmail.GmailMonitor(store, self._background_notice,
                                                     interval=store.get_pref("gmail_interval", 300))
        self.gmail_monitor.start()

    def start_whatsapp_watcher(self):
        if self.whatsapp is not None:
            return
        self.whatsapp = alya_notifications.WhatsAppWatcher(memory(), self._background_notice)
        self.whatsapp.start()

    def start_system_monitor(self):
        """Background PC checks (battery, memory, processor). Speaks only when something matters."""
        if self.system_monitor is not None:
            return
        store = memory()
        if not store.get_pref("monitor_enabled", True):
            return
        try:
            self.system_monitor = alya_monitor.SystemMonitor(
                alya_monitor.SystemSampler(), self._background_notice,
                policy=alya_monitor.AlertPolicy(
                    cooldown=float(store.get_pref("monitor_cooldown", 1800)),
                    quiet=(int(store.get_pref("quiet_start", 23)), int(store.get_pref("quiet_end", 7)))),
                interval=float(store.get_pref("monitor_interval", 60)))
            self.system_monitor.start()
        except Exception as e:
            self.system_monitor = None
            _log("[monitor] could not start the system checks:", e)

    def _reminder_loop(self):
        store = memory()
        while not self.state.shutdown.is_set():
            try:
                for r in store.due_reminders():
                    store.complete_reminder(r["id"])
                    msg = f"Reminder: {r['text']}"
                    self.notify(msg, speak=msg)
            except Exception as e:
                _log(f"[reminders] {e}")
            time.sleep(15)

    def run(self):
        self.speaker.start()
        self.stt.start()
        self.brain.start()
        threading.Thread(target=self._start_listening, daemon=True, name="alya-mic").start()
        threading.Thread(target=self._reminder_loop, daemon=True, name="alya-reminders").start()
        self.start_gmail_monitor()
        self.start_system_monitor()
        if memory().get_pref("whatsapp_alerts", False):
            self.start_whatsapp_watcher()
        self.hud.protocol("WM_DELETE_WINDOW", self.close)
        self.hud.mainloop()


def app_selftest(names: list):
    """python alya.py --apptest chrome notepad   (no window, no voice)
    Opens each app, shows what she can see, tries to open it AGAIN (must not start a second copy), minimises,
    focuses and closes it, and prints every step. Full details also go to ~/.alya_open_log.txt."""
    if not IS_WIN:
        print("The app test is meant for Windows.")
        return
    n = APPS_INDEX.scan()
    print(f"[test] {n} apps indexed")
    for nm in names:
        print(f"\n=== {nm} ===")
        ident, _app = _resolve_identity(nm)
        print(f"identity : exes={sorted(ident.exes)} package={ident.pkg!r} classes={sorted(ident.cls)} "
              f"precise={ident.precise} from={ident.source}")
        print("open     :", open_target(nm))
        time.sleep(1.5)
        sn = _app_snapshot(ident)
        print(f"she sees : {len(sn['pids'])} process(es), {len(sn['wins'])} window(s) {[w['title'][:40] for w in sn['wins']]}")
        print("open again:", open_target(nm), "   <- should say it is already open, NOT start a second copy")
        print("minimise :", window_op_target("minimize", nm))
        time.sleep(0.8)
        print("switch to:", focus_target(nm)[1])
        time.sleep(0.8)
        print("close    :", close_target(nm))
        time.sleep(0.5)
        sn = _app_snapshot(ident)
        print("afterwards:", "gone" if not sn["pids"] and not sn["wins"] else
              f"STILL THERE: {len(sn['pids'])} process(es), {len(sn['wins'])} window(s)")
    print(f"\n[test] finished. Details: {APP_LOG}")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--apptest":
        app_selftest(sys.argv[2:] or ["notepad", "calculator"])
        return
    setup_logging(console=True)
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    AlyaApp().run()
    os._exit(0)                      # make sure every background thread dies with the window


if __name__ == "__main__":
    main()
