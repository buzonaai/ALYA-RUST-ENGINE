# Alya 2.0 changelog

## Milestone 1 (partial) — provider layer connected to Alya's chat path
- alya.py: PROVIDER_LAYER switch (default False). When True, text chat tries the alya_providers manager first.
  If the provider layer fails before any text is shown, the existing Groq path runs unchanged. If it fails after text
  is shown, the error is raised (no second answer).
- alya_brain_bridge.py (new): builds the manager from providers.json (or safe Groq defaults), converts Alya's
  history into provider messages, and removes <think> blocks the same way the Groq path does.
- alya_providers/credentials.py: an unreadable primary credential store now falls back to the environment
  variable instead of stopping the assistant.
- Screenshot questions still use the Groq vision path (the provider layer does not handle images yet).

NOT yet connected: agent tool calls (try_agent), speech-to-text, text-to-speech, vision, reasoning-effort options.
The frontend, the agent loop, the memory redesign, and the Windows control engine have NOT been started.
FreeFall (RandoTechNerd), OpenSky and Leon were NOT inspected in this round.

## Provider system — alya_providers package
Settings (providers.json, no keys), credential storage (Windows Credential Manager via ctypes, read-only environment
fallback, migration), usage ledger (token counts and costs, no message text), OpenAI-compatible adapter (chat,
streaming, complete-only tool calls, model listing), provider manager (manual and automatic selection, fallback,
cooldowns, spending limits, unmeasured-usage block), command-line tool.

## Phase 1 build A
- Keyboard and launch security fixes (critical bypass closed).
- Transcript cleanup, conditional merge wait, early feedback: behind switches, default off.
- Adaptive voice detector: built and tested, not connected to the microphone.

## Rollback
- PROVIDER_LAYER = False (the default) restores the Alya 1.0 chat path exactly.
- Delete alya_brain_bridge.py and the alya_providers folder, and remove the branch from _chat_stream, to remove the layer.

## Repair round (19 December) — Windows control and voice
- Focus: closing or minimising "the current application" now uses the app you were using when you started speaking,
  not Alya's own window (alya_windows.py, remember_external_window, choose_active_window).
- Keyboard guard: Alya's own floating window (pythonw.exe) is no longer treated as a terminal. Real terminals
  (cmd, PowerShell, Windows Terminal, WSL) and the Run box are still refused. The Windows key is still never pressed.
- Restore all windows: "restore all windows" restores every minimised window of other programs (no keyboard shortcut).
- Screenshots: the reply gives the full path, and the file is checked to exist and not be empty.
- Voice: pause before a sentence is submitted 2.5 s (was 1.1 s); speech slower (-10%, was +3%); offline voice 150 (was 168).
  All set in voice_settings.json (see voice_settings.example.json); bad values are reported and clamped.
- Recognition: transcript cleanup on by default; RAM/CPU/GPU spelling corrections in computer requests; computer terms
  added to the recognition hint.

## Not changed in this round
Save As completion, closing many apps at once, the voice name, interruption, speech speed of the neural voice, and
any failure whose cause is not yet in the logs (see TEST_LEDGER.md).

## Rollback
- Previous build: Alya_2.0_milestone1.zip (kept untouched).
- Single-file rollback: alya.py before this round is in the alya_before_repairs.py copy inside the outputs zip (if included) — or
  restore from Alya_2.0_milestone1.zip. Delete voice_settings.json to return to the new defaults.

## Round 2 (after Windows 10 testing)
- Explorer: "file explorer", "windows explorer", "file manager" close File Explorer windows; bare "explorer" and explorer.exe stay protected.
- Active application: new query "which app am I using" (current_app), ignoring Alya's own window.
- Screenshots: saved under the real Pictures folder in Alya\Screenshots, read back and checked, exact path reported; failures reported.
- Compound requests: "open X, then tell me <RAM/CPU/GPU question>" runs both steps.
- Interruption: a phrase you start while Alya is speaking is kept after you interrupted her.
- Status vs explanation: status reports only for requests about this computer; explanations go to the AI.
- GPU: nvidia-smi name, memory and reported values; "not reported" when the driver does not report.
- Confirmations: only exact yes words confirm a pending action (shutdown, delete, force close).
- Added modules: alya_plan.py, alya_screenshot.py, alya_gpu.py. Changed: alya.py, alya_security.py (narrow exemption).
- Not done: typing into Notepad as a step; echo protection beyond the existing gate; live Groq verification.
- Rollback: alya.py.before_round2_rollback in this zip is the alya.py from before round 2 (restore it as alya.py and
  delete alya_plan.py, alya_screenshot.py, alya_gpu.py to return to the round-1 build).

## Round 4 — close all windows and persistent memory
- Close all: "close all windows", "close all applications", "close everything", "close all open apps", "exit all running
  applications" share one action. It asks for a yes first, plans which windows are eligible (never Alya, desktop, taskbar,
  Windows system processes, or untitled windows; File Explorer windows are included), asks each window to close normally,
  watches whether it closes, and reports what closed, what is still open (may be asking you to save), and what was left
  alone. It never force-kills anything. Minimize all and restore all are separate, unchanged actions.
- Memory: categories (preference, project, decision, fact, pc_spec) inferred when a memory is saved; questions ask for the
  category they mean; recency only ranks memories that already matched; natural questions ("what was our last project",
  "what did we decide about X", "what do you remember about me", "remember my PC specifications", "alya memory status")
  now route to memory. PC specifications are read from the system (CPU, RAM, GPU, Windows), never invented.
- Storage: a memory budget (1024 MB by default, env ALYA_MEMORY_BUDGET_MB); saving is refused with a clear message if the
  budget is reached; database integrity check; existing database upgraded in place without losing rows.
- Added: alya_pc_info.py. Changed: alya.py, alya_memory.py, alya_windows.py, alya_plan.py, alya_security.py (round 2).
- Rollback: the *.before_round4 files in this zip are the versions from before round 4. Restore them under their normal
  names (alya.py, alya_memory.py, alya_windows.py, alya_plan.py) and delete alya_pc_info.py to return to round 3.

## Round 5 — file index and file search (partial)
Audit (before changes): conversations are ONE rolling log of the last 200 turns, with about ten restored at start-up.
There are no separate conversations, IDs, titles, sidebar or search. "Find file" walked six folders for six seconds,
matched filenames only and returned at most eight results. There was no index, no extension, date or size search and
no content search. Alya could close File Explorer windows but could not read the current Explorer folder.

Added:
- alya_index.py: persistent file index in its own SQLite file (files_index.sqlite3, metadata only, no contents).
  Incremental and resumable scans; new, changed, moved, renamed and deleted detection; inaccessible folders and
  exclusions (AppData, Windows, Program Files, ProgramData, .git, node_modules and similar); duplicate detection;
  integrity check; separate size budget ALYA_INDEX_BUDGET_MB (default 512; memory keeps its own 1024).
  Background updates with pause and stop. Drive discovery (Windows API; root only elsewhere).
- alya_fsquery.py: turns "find my notepad file about AI", "PDF I downloaded yesterday", "larger than 500 MB" and
  "containing graphic design" into search filters.
- alya.py: "find ... file" requests route to the index; answers give real paths, check the file still exists, and
  list several matches instead of guessing. New commands: "refresh my file index" and "file index status".
- verify_install.py and requirements-optional.txt: pypdf and python-docx declared as optional (used only for content search).

Not done: Explorer current-folder detection; Explorer open, rename, copy, move and delete; reveal in Explorer;
conversation history (persistent, multiple, sidebar, rename, delete, search); sending passages to Groq; interface changes.

Rollback: alya.py.before_round5 in this zip is the previous alya.py. Restore it as alya.py and delete alya_index.py and
alya_fsquery.py. Also restore verify_install.py by removing the pypdf and python-docx lines.

## Alya 3.0 build — conversation persistence and corrected audit
Audit correction: earlier audit reports said several features were missing. The project already contains an intent
interpreter with safety categories, a task manager with cancellation and supersede rules, tool permissions by message
category, a research module with source safety, a document reader, drive and disk-space tools, a web research tool,
personal memory and the file index. Those are unchanged in this build.

Mistake corrected during this release: three existing modules (alya_tasks.py, alya_tools.py, alya_research.py) were
overwritten by new versions during development. They were restored from the Round 5 backup before this build was
packaged. The new versions were NOT delivered; they are kept in the development folder only. Also not delivered:
duplicate intent classifier, duplicate provider gateway and duplicate document reader, which duplicated existing modules.

Added:
- alya_conversations.py: conversations and messages in their own SQLite file (conversations.sqlite3, in the Alya data
  folder). Stable IDs, titles, ordered messages, paging, search, rename, delete, restart recovery, duplicate guard.
- alya_flow.py: conversation commands (new chat, list, open by number, search, rename, delete with confirmation) and
  the turn recorder used by the chat.
- alya.py: three hooks: conversation commands at the start of each turn; user and assistant turns recorded.
- tests/test_round3_conversations.py: 18 automated tests.

Rollback: restore the Round 5 build (Alya_2.0_round5.zip in the outputs folder). In this build, remove the two
conversation hooks and the import of alya_flow from alya.py, and delete alya_flow.py and alya_conversations.py.

## Alya 3.0 — regression round (D05-D11)
Root causes found in the code and fixed (not by changing any test expectation):
- D09 repeated wake word: the stripper removed only the first "Alya", so "Alya, Alya, open notepad" became "open Alya"
  plus "open notepad". Every leading wake word is now removed, and a bare wake word is no command.
- D08 Paint: "Open Paint and draw the Mona Lisa" was one clause, so "Paint and draw the Mona Lisa" was looked up as an
  app. "open <app> and <task>" now splits into the app and the task. The app opens. The drawing itself is NOT built.
- D10 switch applications: "switch applications" has no target, so the switch route returned nothing. It now sends
  Alt+Tab to switch windows.
- D11 minimize current window: only "this" and "the" were accepted, so "current" was looked up as an app name. A
  pure function (alya_routes.window_current_route) now handles minimize, maximize and restore of the current window.
- D05 Windows Settings: added the aliases "windows settings", "windows setting" and "system settings".
- D06 download folder: the singular "download" now names the Downloads folder.
- D07 late announcement: NOT CONFIRMED. The launch waits are at most 12 seconds, which does not explain 30 seconds.
  Needs a timing log from your PC before any change.

Tests: tests/test_round6_regressions.py (automated, decision logic and wiring only; not Windows results).
Windows checks still to run: open Paint; switch applications; minimize current window; open download folder;
open Windows Settings; repeat the wake word then a command.

## Round 7 — Milestone 1: reliable desktop control and action verification (partial)
- alya_verify.py: shared action verifier. Waits for real evidence, honours cancellation on every poll, and never
  repeats an action that changes content.
- alya_winprobe.py: reads the text of a window's edit control with WM_GETTEXT (Windows only; changes nothing).
- alya.py: typing now confirms the text arrived in the window; if the text cannot be read, the reply says so.
- tests/test_round7_verify.py: 13 automated tests and skipped Windows placeholders.

NOT DONE in this milestone: click verification, key-press verification, retry of clicks, UI Automation (needs a
library decision), and any Windows test of the new code.

## Round 8 — close all apps
Requirement change: closing all applications at once is now allowed, after a yes. Previously it was refused by design.
Root causes found and fixed:
- The router sent "close all apps" to the close-app path, which read "all apps" as an app name and refused it.
  Close-all is now checked first in the router.
- "Exit all running applications" was classified as talk, so the permission check blocked it. Explicit close-all
  requests are now treated as actions.
- The switch-applications route (Round 6) was never called, because the helper that held it was not wired in. The
  switch case is now wired directly. The other routes in that helper are NOT wired (one returns a tool that does not exist).
Flow: "close all apps" -> Alya asks for confirmation -> "yes" -> windows are asked to close. Apps with unsaved work show
their own save prompt and stay open; Alya reports them. Nothing is force-closed.
Tests: tests/test_round8_closeall.py (automated routing and wiring). One old test was updated to the new requirement.

## Round 9 — voice latency (Python fixes)
Root causes found in the code:
- A voice provider that fails by timeout or network error was not remembered. Every sentence tried it again and waited
  out its timeout before the fallback voice played. Only a missing library marked a provider as dead.
- Timeouts were long and fixed: the neural voice waited 15 seconds; the Groq speech call waited 25 seconds with one retry.
- A sentence without punctuation had no length limit, so a long first sentence delayed the first audio.

Changes:
- alya_speech_guard.py (new): a per-provider cool-down after a failure (EngineBreaker), automatic recovery after the
  cool-down, a fallback chain (run_chain), failure classification (timeout, unavailable, error), and a cut for overlong
  sentences at a word boundary (cut_long).
- alya.py: the speaker uses the guarded chain; the neural voice timeout and the Groq speech timeout come from settings;
  the Groq speech call makes no internal retry; timing marks added: llm_first_token, sentence_ready, tts_first_audio,
  tts_failed, tts_fallback, tts_skipped, playback_end, user_interrupt (marks record counts and names, never text).
- alya_voice_settings.py: new settings tts_edge_timeout (6 s), tts_groq_timeout (8 s), tts_cooldown_seconds (60 s),
  each clamped to a safe range.

Not changed: provider selection, voice identity, Urdu and English voices, stop/cancel logic (already generation-based).
Rust: not implemented. The measured cause is in Python failure handling; no profiling showed Rust would help; and it
would add a Windows toolchain install, which was ruled out.

## Round 10 — voice-engine bridge (Python side). Rust engine NOT built.
- alya_voice_bridge.py (new): Python side of a line-based JSON protocol to a separate voice engine process. Startup
  timeout, protocol version check, crash detection, generation numbers so events from before a stop are dropped, and
  a safe "unavailable" state so Alya keeps the existing Python audio. NOT wired into playback or capture.
- tests/test_round10_voice_bridge.py (new): 9 tests against a fake engine process written in Python.
- Rust voice engine: NOT built. This sandbox has no Rust toolchain and no access to crate or PyPI registries, so the
  engine could not be compiled or tested here.

## Round 11 — Rust voice engine SOURCE (not compiled)
- engine/: Rust crate alya_voice_engine (Cargo.toml, src/main.rs, src/engine.rs, README.md). Microphone capture with
  cpal, voice activity detection with a hangover, barge-in detection, generation-based playback cancellation, WAV
  playback and writing, JSON-lines protocol matching alya_voice_bridge.py, Rust unit tests.
- .github/workflows/build-voice-engine.yml: builds alya_voice_engine.exe on a Windows runner and uploads it as an artifact.
- alya_voice_bridge.engine_executable(): finds the built executable next to Alya; returns None when absent.
- tests/test_round11_engine_source.py: static checks of the source and protocol (not compilation).

NOT DONE: compilation, any microphone or speaker test, and integration into the Python speaker and capture paths.
Integration waits for a successful build log, because wiring uncompiled audio code into the main path could break voice.
Edge TTS MP3 is not played by the engine yet.
