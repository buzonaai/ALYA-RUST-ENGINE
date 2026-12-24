# Alya V9 - architecture audit

Audited: the V9 ZIP (alya_v9.py, 5,590 lines, plus 9 support modules and 5 test files).
Method: every Python file was read where it matters, and each reported problem was traced to code.
No Windows machine was available, so runtime behaviour on Windows is inferred from code, not observed.

## 1. Structure

| Module | Role | Notes |
|---|---|---|
| alya_v9.py (now alya.py) | Main app: GUI (customtkinter orb and window), voice input and output, command routing, tools, Groq brain | 5,590 lines in one file. Holds most of the logic. |
| alya_memory.py | SQLite memory: facts, reminders, custom commands, app usage, chat log, de-duplication | Thread-safe via a lock. Schema migrates on open. |
| alya_resilience.py | Retry, exponential backoff, model fallback | Used on the Groq calls. |
| alya_gmail.py | Gmail OAuth (read-only), unread check, importance scoring, poller | Token stored with Windows DPAPI. |
| alya_notifications.py | WhatsApp alerts from Windows notifications (WinRT) | Untested on Windows. |
| alya_security.py | Allowlisted checks (ipconfig, tasklist, ping), protected names, permission levels | run_command no longer runs arbitrary shell text. |
| alya_log.py | Log file with secret redaction | Replaces the 28 print calls. |
| alya_modes.py | Online / offline-local / basic mode, Ollama model check | Model presence is checked, never assumed. |
| alya_assist.py | Calculator, daily briefing text | Safe expression evaluator, no eval(). |

## 2. Threads and data flow

- Main thread: the GUI event loop (customtkinter). UI updates go through a post queue.
- Listener thread (mic): records audio; a BargeMic watches the level for barge-in.
- Speaker threads: synthesis and playback (edge-tts/pygame, falling back to pyttsx3).
- Brain thread: receives the recognised text, routes it, calls tools or the LLM.
- Background: Gmail poller, WhatsApp watcher, reminder loop, and (V1.0) system monitor.

Flow for one utterance: wake word -> speech-to-text -> handle(text) -> route to a tool, or
run as an LLM request -> reply is spoken and shown. Before V1.0, handle() routed the whole sentence
as one command, so a compound command could only ever become one (wrong) action.

## 3. Integrations

| Service | Mechanism | Status in V9 |
|---|---|---|
| Groq | Chat and tool calls, model list | Working in code. Retries and fallback added in V9. |
| Ollama | Local chat and vision | Used as fallback when Groq fails. Model presence is now checked. |
| Speech-to-text | Whisper (local), Google (fallback) | English only (WHISPER_LANG = en). Urdu speech is not enabled. |
| Text-to-speech | edge-tts neural voices, pyttsx3 offline fallback | Urdu voice exists for Urdu-script sentences. Not verified on hardware. |
| Gmail | Google OAuth, read-only | Built. Not verified against a real account. |
| WhatsApp | Windows notification listener | Built. Not verified on Windows. |
| Memory | SQLite in %APPDATA%\Alya | Persists. Was not reaching the model (see bug report). |

## 4. Configuration

Environment variable GROQ_API_KEY (set by setup.bat for the user's account).
Preferences live in the memory database and are read at start-up. Settings can now be changed from the
command line with `alya_memory.py set <key> <value>` (added in V1.0).
Constants at the top of alya.py control models, barge-in thresholds, screen capture mode, and voices.

## 5. Security posture found in the audit

- run_command used subprocess with shell=True and a regex blocklist. Replaced in V9 by an allowlist.
- AUTO_SCREEN defaulted to "always": screenshots went to the cloud on most questions. Changed in V9.
- delete_path moved files to a private folder with no check that the move worked.
- Keys are read from the environment; none are hardcoded in the source.
- Protected process names existed for process kills but not for voice-driven close commands.

## 6. Test coverage before V1.0

98 automated tests passed in the build environment. They exercise logic and the app's wiring with
GUI and audio replaced by stand-ins. They do not exercise microphone, speakers, the real Windows
window, live Groq, live Ollama, live Gmail, or WhatsApp notifications. The passing tests did not reveal the
physical failures, because those failures sit in the parts the tests stub out.
