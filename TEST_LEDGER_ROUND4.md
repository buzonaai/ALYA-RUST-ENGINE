# Test ledger — Round 4 (close all windows, persistent memory)

Labels: REAL-SQLITE = a real database file, closed and reopened to simulate a restart (runs here).
FAKE-WINDOWS = close-all logic with fake window lists (runs here, touches no real windows).
WINDOWS = needs your PC (skipped here). Nothing marked WINDOWS has run.

## Close all windows
| ID | Test | Status |
|---|---|---|
| W01 | Close all eligible windows | Logic: FAKE-WINDOWS passes. WINDOWS: NEEDS YOUR TEST — say "Alya, close all windows", confirm with yes |
| W02 | Unsaved documents are protected | Design: a close request lets the app show its own "save?" dialog. If the window is still open afterwards it is reported as "may be waiting for you to save". NEEDS YOUR TEST with an unsaved Notepad |
| W03 | Windows system components stay open | Logic: FAKE-WINDOWS passes (desktop, taskbar, system processes excluded). NEEDS YOUR TEST |
| W04 | Alya stays running | Logic: Alya's own windows excluded. NEEDS YOUR TEST |
| W05 | Minimized apps not confused with closed apps | Each app is checked after its close request; a minimized window still in the list is reported as still open. NEEDS YOUR TEST |

Not done: close-all does not force-kill anything, by design. Windows Store (UWP) apps are closed through their window, but this is not verified.

## Persistent memory
| ID | Test | Status |
|---|---|---|
| M01 | Save a memory | REAL-SQLITE passes |
| M02 | Restart Alya and retrieve it | REAL-SQLITE passes (database reopened). NEEDS YOUR TEST: quit Alya, start it, ask "what do you remember about me" |
| M03 | Related question uses memory | REAL-SQLITE passes (the memory text is in the prompt block). The answer from Groq NOT verified live |
| M04 | Update an existing memory | REAL-SQLITE passes |
| M05 | Delete a selected memory | REAL-SQLITE passes |
| M06 | Project information from a previous session | REAL-SQLITE passes ("what was our last project") |
| M07 | Duplicate handling | REAL-SQLITE passes: exact repeat reported as already saved; near repeat asks you to confirm an update |
| M08 | Database survives restart and passes integrity check | REAL-SQLITE passes |

## Existing tests
All 390 tests in tests/ run: 387 pass, 3 skipped (live Groq test; Windows credential test; W01 Windows placeholder).
The older memory tests (test_v9_memory_security, test_v1_app) still pass, including "unrelated questions get no memory".

## Where the 1 GB is configured
- File: alya_memory.py, constant MEMORY_BUDGET_MB_DEFAULT = 1024 (megabytes).
- Override without editing code: set environment variable ALYA_MEMORY_BUDGET_MB (for example 200).
- It is a ceiling, not reserved space. Current usage is shown by saying "Alya memory status".
- The database is at %APPDATA%\Alya\memory.sqlite. Chat history is kept to the last 200 turns.
- The 1 GB allocation you mentioned was NOT found anywhere in the code before this round; the budget is new.

## Your Windows checklist (round 4)
1. Open Notepad and Chrome. Say "Alya, close all windows", then "yes". Expect both closed, Alya still running.
2. Open Notepad, type something unsaved. Say "Alya, close all windows". Expect the save prompt, not a silent close.
3. Say "Alya, remember that I prefer dark themes", then quit Alya and start it. Ask "what do you remember about me".
4. Say "Alya, remember my PC specifications". Then ask "what are my PC specifications?"
5. Say "Alya, memory status". Expect the MB used and "Database check: ok".
