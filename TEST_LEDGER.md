# Test ledger — reported failures (Alya 2.0, 19 December)

Status key:
- FIXED IN CODE — root cause found by reading the code and fixed; logic tested here; NOT run on Windows yet.
- NEEDS YOUR TEST — no code change proves it; a Windows run is needed.
- ROOT CAUSE UNKNOWN — the logs are needed (see the note in each row).
- DESIGN DECISION — the current behaviour is deliberate; you decide.
- NOT FIXED — known, not changed in this round.

"Confirmed pass/fail" is NOT claimed for any row: nothing here has run on Windows.

| # | Test (your report) | Reported | Finding (from code) | Status |
|---|---|---|---|---|
| W1 | Open Notepad | Failed / approval problem | The open path does not ask for approval. Root cause not identified. | ROOT CAUSE UNKNOWN — send the last lines of ~/.alya_open_log.txt |
| W2 | Open browser | Failed / approval problem | Same as W1. | ROOT CAUSE UNKNOWN — same log |
| W3 | Close current application | "no current application" | Alya's own window had focus, so the command refused to act. Now the app you were using is remembered when you start speaking. | FIXED IN CODE — NEEDS YOUR TEST |
| W4 | Close all applications | Failed | Refused on purpose: Alya won't close everything at once. | DESIGN DECISION — keep the refusal, or allow it with a single yes? |
| W5 | Save Notepad | Save As opens, nothing saved | Ctrl+S opens Save As; no step types a name or presses Enter. | NOT FIXED — decision needed: save to Desktop with a timestamp name? |
| W6 | Close frozen application | Status unclear | Polite close, then it says it's still open and offers "force close X". | NEEDS YOUR TEST — say "force close <app>" |
| W7 | Minimize all windows | Worked earlier | Unchanged (Win+D). | NEEDS YOUR TEST — confirm still works |
| W8 | Restore all windows | Failed badly | "restore all windows" was read as an app called "all". Now a restore-all path restores every minimised window. | FIXED IN CODE — NEEDS YOUR TEST |
| W9 | Switch applications | Not implemented correctly | Alt+Tab was refused because Alya's own window counted as a terminal. That is fixed; real terminals are still refused. | FIXED IN CODE — NEEDS YOUR TEST |
| W10 | Open folder | Failed | Phrase not diagnosed. | ROOT CAUSE UNKNOWN — send the exact phrase and the log line |
| W11 | Screenshot | Saved to no usable place | The reply showed only the file name. Now it shows the full path and checks the file exists. | FIXED IN CODE — NEEDS YOUR TEST |
| W12 | Lock Windows | Worked | Unchanged. | Reported pass — NEEDS YOUR TEST to confirm |
| V1 | "Show RAM usage" heard as "serum" | Wrong topic | Correction added for computer words in a computer request; plain "serum" left alone. Cleanup is on by default. | FIXED IN CODE — NEEDS YOUR TEST with your voice |
| V2 | Slow recognition | Very slow | Network speech call per phrase; not measured. | NOT FIXED — use the timeline (ALYA_TIMELINE=1) to measure |
| V3 | Pakistani English / technical words | Misheard | Computer words added to the recognition hint; no accent test possible here. | PARTLY ADDRESSED — NEEDS YOUR TEST |
| V4 | Submits after 1 second of pause | Cut off | Pause raised to 2.5 s by default; set in voice_settings.json (1.0–4.0). | FIXED IN CODE — NEEDS YOUR TEST |
| V5 | Speech too fast | Too fast | Slower speed by default (-10%); set in voice_settings.json (-40 to +10). | FIXED IN CODE — NEEDS YOUR TEST |
| V6 | Voice sounds irritating | Unnatural | Voice name not changed. | NOT FIXED — decision needed: which voice? |
| V7 | Interruption while Alya speaks | — | Unchanged in this round. | NEEDS YOUR TEST |

## Automated tests in this round (all mocked or static — none ran on Windows)
- 320 tests run; 318 pass; 2 skipped (live Groq test and Windows credential test).
- New in this round: focus choice (6), restore choice (2), file verification (2), terminal fix (3), vocabulary correction (5),
  voice settings (5), wiring checks that the fixes are used by the running app (7).

## Windows checklist for you (in this order)
1. Voice: say "Alya, show RAM usage". Expect the RAM reply. Then say a long sentence with a 2-second pause; it should not cut off.
2. Close current application: open Notepad, click into it, say "Alya, close current application". Expect Notepad to close.
3. Switch applications: open two apps, say "Alya, switch to next window".
4. Restore all windows: minimise two windows, say "Alya, restore all windows".
5. Screenshot: say "Alya, take a screenshot". Expect a full path; open that file.
6. If anything fails, send the last 20 lines of %USERPROFILE%\.alya_open_log.txt and say which number above failed.
