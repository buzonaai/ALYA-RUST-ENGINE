# Test ledger — Round 8 (close all apps)

AUTOMATED = routing decisions and wiring (sandbox). WINDOWS = your PC; not run.

| Item | Status |
|---|---|
| "close all apps", "close all windows", "close everything", "exit all running applications" are recognised | AUTOMATED passed |
| Close-all is checked before the close-app path | AUTOMATED passed (wiring) |
| Close-all always asks for a yes first | AUTOMATED passed (wiring). WINDOWS: NOT RUN |
| Switch applications = Alt+Tab (route now reachable) | AUTOMATED passed. WINDOWS: NOT RUN |
| Windows actually close after "yes" | WINDOWS: NOT RUN |
| Unsaved documents stay open and are reported, not force-closed | WINDOWS: NOT RUN |

Full suite: 476 tests run, skips are Windows-only or need a live key.

Your Windows checklist:
1. Open Notepad and Calculator. Say: close all apps. Expect a question. Say: no. Expect both still open.
2. Say: close all apps again. Say: yes. Expect Calculator to close; Notepad closes if it has no unsaved text.
3. Open Notepad, type something, leave it unsaved. Say: close all apps, then yes. Expect Notepad's save prompt to stay, and Alya to report it still open.
4. Say: switch applications. Expect the next window to come to the front.
